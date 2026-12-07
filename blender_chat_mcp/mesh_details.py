"""Edge marks and shape-key editing on source mesh data."""
import math

import bpy
from mathutils import Vector
from mathutils.kdtree import KDTree

from .meshops import filtered, mesh_copy
from .object_tools import change_fields
from .scene import get_editable_object, object_identity

EDGE_ATTRIBUTES = {"SHARP": ("sharp_edge", "BOOLEAN"), "CREASE": ("crease_edge", "FLOAT"),
                   "BEVEL_WEIGHT": ("bevel_weight_edge", "FLOAT")}
EDGE_LIMIT = 300000
VERTEX_LIMIT = 150000


def _mesh(context, name):
    obj = get_editable_object(context.scene, name)
    if obj.type != "MESH":
        raise ValueError("Choose a mesh object.")
    if obj.data.users > 1 or obj.data.library or obj.data.override_library:
        raise ValueError("Choose a local mesh whose data is used by one object.")
    return obj


def _measure(values):
    return {"marked": sum(bool(value) for value in values), "min": min(values), "max": max(values)}


def _edge_selection(bm, args):
    selector = args.get("selector", "ALL")
    if selector == "SELECTED":
        return [edge for edge in bm.edges if edge.select]
    if selector == "ANGLE":
        threshold = math.radians(args.get("angle", 30))
        return [edge for edge in bm.edges if edge.is_manifold and edge.calc_face_angle() >= threshold]
    if selector == "BOUNDARY":
        return [edge for edge in bm.edges if edge.is_boundary]
    return filtered(bm.edges, args, "edge")


def mark_edges(context, args):
    obj = _mesh(context, args["name"])
    mesh = obj.data
    edges = mesh.edges
    if len(edges) > EDGE_LIMIT:
        raise ValueError(f"mark_edges supports up to {EDGE_LIMIT} edges.")
    mark = args["mark"]
    value = 0 if args.get("clear") else args.get("value", 1)
    if mark in {"SHARP", "SEAM"} and value not in (0, 1):
        raise ValueError("Sharp and seam marks require value 0 or 1.")
    with mesh_copy(mesh) as bm:
        bm.edges.index_update()
        selected = _edge_selection(bm, args)
        if not selected:
            raise ValueError("The selector did not match any edges.")
        indices = [edge.index for edge in selected]
        legacy_layer = getattr(bm.edges.layers, mark.lower(), None)
        if mark == "SEAM" or mark == "SHARP" and hasattr(edges[indices[0]], "use_edge_sharp") and bpy.app.version < (4, 0):
            field = "use_seam" if mark == "SEAM" else "use_edge_sharp"
            previous = [getattr(edges[i], field) for i in indices]
            for i in indices:
                setattr(edges[i], field, bool(value))
        elif mark in {"CREASE", "BEVEL_WEIGHT"} and legacy_layer is not None:
            if mesh.shape_keys:
                raise ValueError("Legacy crease or bevel-weight edits require a mesh without shape keys.")
            layer = legacy_layer.active
            previous = [edge[layer] if layer else 0 for edge in selected]
            if layer or value:
                with mesh_copy(mesh) as bm_write:
                    write_layer = getattr(bm_write.edges.layers, mark.lower()).verify()
                    bm_write.edges.ensure_lookup_table()
                    for i in indices:
                        bm_write.edges[i][write_layer] = value
                    bm_write.to_mesh(mesh)
        else:
            if not hasattr(mesh, "attributes"):
                raise ValueError("mark_edges needs Blender 4.0+ when legacy edge layers are unavailable.")
            name, data_type = EDGE_ATTRIBUTES[mark]
            attr = mesh.attributes.get(name)
            if attr is not None and (attr.domain != "EDGE" or attr.data_type != data_type):
                raise ValueError(f"{name} exists with an incompatible domain or data type.")
            previous = [attr.data[i].value if attr else 0 for i in indices]
            if attr is not None or value:
                attr = attr or mesh.attributes.new(name, data_type, "EDGE")
                for i in indices:
                    attr.data[i].value = bool(value) if data_type == "BOOLEAN" else value
    mesh.update()
    return {**object_identity(obj), "mark": mark, "matched": len(indices),
            "before": _measure(previous), "after": _measure([value] * len(indices))}


def _key(obj, name):
    container = obj.data.shape_keys
    if container is None or not container.use_relative:
        raise ValueError("Choose a mesh with relative shape keys.")
    key = container.key_blocks.get(name)
    if key is None:
        raise ValueError(f"Shape key {name} is absent.")
    return container, key


def create_shape_key(context, args):
    obj = _mesh(context, args["name"])
    if not hasattr(obj, "shape_key_add"):
        raise ValueError("create_shape_key is unavailable for this Blender version.")
    container = obj.data.shape_keys
    if container and not container.use_relative:
        raise ValueError("Choose a mesh with relative shape keys.")
    if len(obj.data.vertices) > VERTEX_LIMIT or container and len(container.key_blocks) >= 150:
        raise ValueError("Shape-key creation exceeds the vertex or key limit.")
    basis = None
    try:
        if container is None:
            basis = obj.shape_key_add(name="Basis", from_mix=False)
        key = obj.shape_key_add(name=args["key"], from_mix=args.get("from_mix", False))
    except Exception:
        if basis:
            obj.shape_key_remove(basis)
        raise
    return {**object_identity(obj), "key": key.name, "basis_created": basis.name if basis else None,
            "key_count": len(obj.data.shape_keys.key_blocks)}


def set_shape_key(context, args):
    obj = _mesh(context, args["name"])
    container, key = _key(obj, args["key"])
    fields = {"slider_min", "slider_max", "value", "mute", "relative_key"} & args.keys()
    if not fields or key == container.reference_key:
        raise ValueError("Choose a non-Basis key and supply a value, slider bound, mute, or relative_key.")
    lower, upper = args.get("slider_min", key.slider_min), args.get("slider_max", key.slider_max)
    if lower >= upper:
        raise ValueError("slider_min must be lower than slider_max.")
    if "value" in fields and not lower <= args["value"] <= upper:
        raise ValueError(f"Shape-key value must fall within {lower} to {upper}.")
    for field in ("slider_min", "slider_max"):
        if field in fields:
            prop = key.bl_rna.properties[field]
            if not prop.hard_min <= args[field] <= prop.hard_max:
                raise ValueError(f"{field} must fall within {prop.hard_min} to {prop.hard_max}.")
    order = ("slider_max", "slider_min") if lower >= key.slider_max else ("slider_min", "slider_max")
    old_slider = key.slider_min, key.slider_max, key.value
    changes = [(key, field, args[field], field) for field in (*order, "value", "mute") if field in fields]
    if "relative_key" in fields:
        base = container.key_blocks.get(args["relative_key"])
        if base is None:
            raise ValueError("The relative key does not exist.")
        related = base
        seen = set()
        while related != container.reference_key:
            if related is None or related == key or related.name in seen:
                raise ValueError("The relative-key relationship would form a cycle.")
            seen.add(related.name)
            related = related.relative_key
        changes.append((key, "relative_key", base, "relative_key"))
    before_relative = key.relative_key.name if key.relative_key else None
    result = change_fields(changes)
    for field, before in zip(("slider_min", "slider_max", "value"), old_slider):
        actual = getattr(key, field)
        if field in result or actual != before:
            result[field] = {"before": before, "after": actual}
    if "relative_key" in result:
        result["relative_key"] = {"before": before_relative, "after": key.relative_key.name}
    return {**object_identity(obj), "key": key.name, "changes": result}


def _vertices(mesh, args):
    selector = args.get("selector", "ALL")
    verts = mesh.vertices
    if selector == "ALL":
        return list(range(len(verts)))
    if selector == "INDICES":
        indices = list(dict.fromkeys(args.get("indices", [])))
        if not indices or max(indices) >= len(verts):
            raise ValueError("Supply valid source vertex indices.")
        return indices
    if selector == "SELECTED":
        return [vert.index for vert in verts if vert.select]
    if selector == "BOX":
        lo, hi = args.get("box_min"), args.get("box_max")
        if lo is None or hi is None or any(a > b for a, b in zip(lo, hi)):
            raise ValueError("Supply ordered box_min and box_max bounds.")
        return [vert.index for vert in verts if all(lo[i] <= vert.co[i] <= hi[i] for i in range(3))]
    if selector == "MATERIAL":
        if "material_index" not in args:
            raise ValueError("The material selector needs material_index.")
        return sorted({index for polygon in mesh.polygons if polygon.material_index == args["material_index"]
                       for index in polygon.vertices})
    direction = Vector(args.get("normal", (0, 0, 0)))
    if direction.length < 1e-7:
        raise ValueError("Supply a nonzero normal direction.")
    direction.normalize()
    threshold = math.cos(math.radians(args.get("tolerance_degrees", 15)))
    return [vert.index for vert in verts if vert.normal.dot(direction) >= threshold - 1e-7]


def displace_shape_key(context, args):
    obj = _mesh(context, args["name"])
    container, key = _key(obj, args["key"])
    if container.reference_key == key or getattr(key, "lock_shape", False):
        raise ValueError("Choose an unlocked, non-Basis shape key.")
    mesh = obj.data
    if len(mesh.vertices) > VERTEX_LIMIT:
        raise ValueError(f"displace_shape_key supports at most {VERTEX_LIMIT} vertices.")
    indices = _vertices(mesh, args)
    if not indices:
        raise ValueError("The selector did not match any vertices.")
    offset = Vector(args["offset"])
    weights = {index: 1 for index in indices}
    radius = args.get("falloff_radius")
    if radius and len(indices) < len(mesh.vertices):
        tree = KDTree(len(indices))
        for index in indices:
            tree.insert(mesh.vertices[index].co, index)
        tree.balance()
        for vertex in mesh.vertices:
            if vertex.index not in weights:
                _, _, distance = tree.find(vertex.co)
                if distance < radius:
                    t = 1 - distance / radius
                    weights[vertex.index] = t * t * (3 - 2 * t)
    for index, weight in weights.items():
        key.data[index].co += offset * weight
    mesh.update()
    return {**object_identity(obj), "key": key.name, "selected": len(indices), "changed_vertices": len(weights),
            "offset": list(offset), "falloff_radius": radius}


def remove_shape_key(context, args):
    obj = _mesh(context, args["name"])
    container, key = _key(obj, args["key"])
    basis = container.reference_key
    if key == basis and len(container.key_blocks) > 1:
        raise ValueError("Remove the other shape keys before removing Basis.")
    name = key.name
    redirected = [item.name for item in container.key_blocks if item != key and item.relative_key == key]
    for other in redirected:
        container.key_blocks[other].relative_key = basis
    if not hasattr(obj, "shape_key_remove"):
        raise ValueError("remove_shape_key is unavailable for this Blender version.")
    obj.shape_key_remove(key)
    return {**object_identity(obj), "key": {"before": name, "after": None}, "redirected_to_basis": redirected}


OPERATIONS = {fn.__name__: fn for fn in (mark_edges, create_shape_key, set_shape_key,
                                        displace_shape_key, remove_shape_key)}
