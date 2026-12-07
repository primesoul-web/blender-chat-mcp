"""Bounded mesh edits and modifier controls."""
from contextlib import contextmanager
from math import cos, radians

import bmesh
import bpy
from mathutils import Vector

from .modeling import selection, mesh_object, finished
from .object_tools import change_fields
from .scene import editable_mesh, get_object, object_identity


PRIMITIVE_OPTIONS = {
    "cube": {"size": "size"}, "plane": {"size": "size"},
    "sphere": {"segments": "segments", "rings": "ring_count", "radius": "radius"},
    "icosphere": {"subdivisions": "subdivisions", "radius": "radius"},
    "circle": {"segments": "vertices", "radius": "radius"},
    "grid": {"segments": "x_subdivisions", "rings": "y_subdivisions", "size": "size"},
    "cylinder": {"segments": "vertices", "radius": "radius", "depth": "depth"},
    "cone": {"segments": "vertices", "radius": "radius1", "depth": "depth"},
    "torus": {"segments": "major_segments", "rings": "minor_segments", "major_radius": "major_radius",
              "minor_radius": "minor_radius"},
    "monkey": {},
}


def primitive_options(op, kind, args):
    keys = PRIMITIVE_OPTIONS[kind]
    extras = (args.keys() & {key for mapping in PRIMITIVE_OPTIONS.values() for key in mapping}) - keys.keys()
    if extras:
        raise ValueError(f"{kind} does not accept {', '.join(sorted(extras))}.")
    properties = op.get_rna_type().properties
    if kind == "icosphere" and args.get("subdivisions", 2) > 6:
        raise ValueError("Icosphere subdivisions must be at most 6.")
    values = {}
    for key, name in keys.items():
        if key not in args:
            continue
        prop = properties.get(name)
        if prop is None:
            raise ValueError(f"This Blender version does not support {key} for {kind}.")
        if not prop.hard_min <= args[key] <= prop.hard_max:
            raise ValueError(f"{key} is outside Blender's range for {kind}.")
        values[name] = args[key]
    return values


MODIFIER_MAP = {
    "BEVEL": {"amount": "width", "segments": "segments"},
    "SUBSURF": {"levels": "levels"}, "SOLIDIFY": {"amount": "thickness", "thickness": "thickness"},
    "ARRAY": {"count": "count", "relative_offset": "relative_offset_displace",
              "constant_offset": "constant_offset_displace", "target": "offset_object"},
    "MIRROR": {"axes": "use_axis", "target": "mirror_object"}, "DECIMATE": {"ratio": "ratio"},
    "REMESH": {"voxel_size": "voxel_size"},
    "SCREW": {"steps": "steps", "iterations": "iterations", "axis": "axis",
              "angle": "angle", "offset": "screw_offset", "target": "object"},
    "WIREFRAME": {"amount": "thickness", "thickness": "thickness", "offset": "offset"},
    "DISPLACE": {"strength": "strength"},
    "SIMPLE_DEFORM": {"method": "deform_method", "axis": "deform_axis", "factor": "factor",
                      "angle": "angle", "target": "origin"},
    "SHRINKWRAP": {"target": "target", "offset": "offset"}, "TRIANGULATE": {},
    "EDGE_SPLIT": {"angle": "split_angle"}, "LATTICE": {"target": "object", "strength": "strength"},
    "CURVE": {"target": "object", "axis": "deform_axis"}, "WEIGHTED_NORMAL": {},
}
TARGET_TYPES = {"LATTICE": "LATTICE", "CURVE": "CURVE", "SHRINKWRAP": "MESH"}


def modifier_settings(context, obj, mod, args):
    mapping = {**MODIFIER_MAP.get(mod.type, {}), "show_viewport": "show_viewport", "show_render": "show_render"}
    unsupported = args.keys() - {"name", "kind", "modifier"} - mapping.keys()
    if unsupported:
        raise ValueError(f"{mod.type} does not accept {', '.join(sorted(unsupported))}.")
    if "amount" in args and "thickness" in args:
        raise ValueError("Supply either amount or thickness.")
    edits = []
    for key, attr in mapping.items():
        if key not in args:
            continue
        value = args[key]
        if key == "target":
            value = get_object(context.scene, value)
            if value == obj or (mod.type in TARGET_TYPES and value.type != TARGET_TYPES[mod.type]):
                raise ValueError(f"Choose a different target of the correct type for {mod.type}.")
        elif key == "angle":
            value = radians(value)
        elif key == "axes":
            value = tuple(axis in value for axis in "XYZ")
        elif key == "axis" and mod.type == "CURVE":
            value = "POS_" + value
        if not hasattr(mod, attr):
            raise ValueError(f"{mod.type} setting {key} requires a newer Blender version.")
        edits.append((mod, attr, value, key))
    if mod.type == "ARRAY":
        if "constant_offset" in args:
            edits.append((mod, "use_constant_offset", True, "use_constant_offset"))
            if "relative_offset" not in args:
                edits.append((mod, "use_relative_offset", False, "use_relative_offset"))
        if "relative_offset" in args:
            edits.append((mod, "use_relative_offset", True, "use_relative_offset"))
        if "target" in args:
            edits.append((mod, "use_object_offset", True, "use_object_offset"))
    if mod.type == "SUBSURF" and "levels" in args:
        edits.append((mod, "render_levels", args["levels"], "render_levels"))
    if mod.type == "SCREW" and "steps" in args:
        edits.append((mod, "render_steps", args["steps"], "render_steps"))
    return change_fields(edits)


def update_modifier(context, args):
    obj = mesh_object(context.scene, args["name"])
    mod = obj.modifiers.get(args["modifier"])
    if mod is None:
        raise ValueError("Choose an existing modifier by its exact name.")
    return {**object_identity(obj), "modifier": mod.name, "changes": modifier_settings(context, obj, mod, args)}


def remove_modifier(context, args):
    obj = mesh_object(context.scene, args["name"])
    mod = obj.modifiers.get(args["modifier"])
    if mod is None:
        raise ValueError("Choose an existing modifier by its exact name.")
    name, kind = mod.name, mod.type
    obj.modifiers.remove(mod)
    return {**object_identity(obj), "modifier": {"before": name, "after": None}, "removed_type": kind}


@contextmanager
def mesh_copy(mesh):
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.normal_update()
        yield bm
    finally:
        bm.free()


def analyze_mesh(context, args):
    obj = get_object(context.scene, args["name"])
    if obj.type != "MESH":
        raise ValueError("Choose a mesh object.")
    mesh = obj.data
    with mesh_copy(mesh) as bm:
        same_winding = sum(edge.is_manifold and not edge.is_contiguous for edge in bm.edges)
        boundary = sum(edge.is_boundary for edge in bm.edges)
        # Per connected shell, signed volume detects globally inward normals on closed, consistent islands.
        pending = set(bm.faces)
        inward, inward_faces = 0, 0
        while pending:
            face = pending.pop()
            visit, volume, count, closed = [face], 0.0, 0, True
            origin = face.verts[0].co
            while visit:
                face = visit.pop()
                count += 1
                vertices = [v.co - origin for v in face.verts]
                a = vertices[0]
                for index in range(1, len(vertices) - 1):
                    volume += a.dot(vertices[index].cross(vertices[index + 1]))
                for edge in face.edges:
                    closed = closed and edge.is_manifold and edge.is_contiguous
                    for neighbor in edge.link_faces:
                        if neighbor in pending:
                            pending.remove(neighbor)
                            visit.append(neighbor)
            if closed and volume < -1e-10:
                inward += 1
                inward_faces += count
        coords = [v.co for v in bm.verts]
        bounds = ({"min": [min(v[i] for v in coords) for i in range(3)],
                   "max": [max(v[i] for v in coords) for i in range(3)]} if coords else None)
        return {**object_identity(obj), "vertices": len(bm.verts), "edges": len(bm.edges), "faces": len(bm.faces),
                "non_manifold_edges": sum(not edge.is_manifold for edge in bm.edges), "boundary_edges": boundary,
                "loose_vertices": sum(not vert.link_edges for vert in bm.verts),
                "zero_area_faces": sum(face.calc_area() <= 1e-12 for face in bm.faces),
                "inconsistent_winding_edges": same_winding, "inward_closed_islands": inward,
                "flipped_normals": inward_faces, "uv_layers": [layer.name for layer in mesh.uv_layers][:100],
                "local_bounds": bounds,
                "warnings": ["Absolute normal direction is only classified on closed, consistently wound islands."]
                            if boundary or same_winding else []}


FACE_OPS = {"EXTRUDE_FACES", "INSET_FACES", "RECALC_NORMALS", "FLIP_NORMALS", "TRIANGULATE", "DELETE_FACES"}
EDGE_OPS = {"BEVEL_EDGES", "SUBDIVIDE"}
DESTRUCTIVE_MESH_OPS = {"MERGE_BY_DISTANCE", "DELETE_FACES"}


def filtered(elements, args, domain):
    selector = args.get("selector", "ALL")
    if selector == "ALL":
        return list(elements)
    if selector == "INDICES":
        indices = args.get("indices", [])
        if not indices or max(indices) >= len(elements):
            raise ValueError("Supply valid indices for the operation's element type.")
        elements.ensure_lookup_table()
        return [elements[index] for index in dict.fromkeys(indices)]
    if selector == "BOX":
        lo, hi = args.get("box_min"), args.get("box_max")
        if lo is None or hi is None or any(a > b for a, b in zip(lo, hi)):
            raise ValueError("Supply ordered box_min and box_max bounds.")
        def inside(element):
            coords = [element.co] if domain == "vertex" else [v.co for v in element.verts]
            center = sum(coords, Vector((0, 0, 0))) / len(coords)
            return all(lo[i] <= center[i] <= hi[i] for i in range(3))
        return [elem for elem in elements if inside(elem)]
    if selector == "NORMAL":
        n = Vector(args.get("normal", (0, 0, 0)))
        if n.length < 1e-7:
            raise ValueError("The normal selector needs a nonzero direction.")
        direction = n.normalized()
        cutoff = cos(radians(args.get("tolerance_degrees", 15)))
        matches = lambda face: face.normal.dot(direction) >= cutoff - 1e-6
    else:
        if "material_index" not in args:
            raise ValueError("The material selector needs material_index.")
        matches = lambda face: face.material_index == args["material_index"]
    return [e for e in elements if (matches(e) if domain == "face" else any(matches(f) for f in e.link_faces))]


def mesh_edit(context, args):
    obj = mesh_object(context.scene, args["name"])
    if obj.data.shape_keys:
        raise ValueError("Choose a mesh without shape keys for mesh_edit.")
    if len(obj.data.vertices) > 300000:
        raise ValueError("mesh_edit supports meshes with up to 300,000 vertices.")
    operation = args["operation"]
    with mesh_copy(obj.data) as bm:
        before = {"vertices": len(bm.verts), "edges": len(bm.edges), "faces": len(bm.faces)}
        if operation in FACE_OPS:
            elements = filtered(bm.faces, args, "face")
        elif operation in EDGE_OPS:
            elements = filtered(bm.edges, args, "edge")
        else:
            elements = filtered(bm.verts, args, "vertex")
        if not elements:
            raise ValueError("The selector did not match any elements.")
        amount = args.get("amount", .001 if operation == "MERGE_BY_DISTANCE" else .1)
        if (operation in {"INSET_FACES", "BEVEL_EDGES", "MERGE_BY_DISTANCE"} and amount <= 0
            or operation == "SMOOTH_VERTICES" and not 0 < amount <= 1
            or operation == "EXTRUDE_FACES" and amount == 0):
            raise ValueError("Choose a nonzero amount in the supported range for this operation.")
        if operation in {"BEVEL_EDGES", "SUBDIVIDE", "INSET_FACES", "EXTRUDE_FACES"}:
            multiplier = max(args.get("cuts", 1), args.get("segments", 1))
            if len(elements) * multiplier * multiplier > 350000:
                raise ValueError("Reduce the selection or cuts before expanding the mesh.")
        if operation == "EXTRUDE_FACES":
            # Use adjacent selected face normals per vertex, so disconnected faces extrude independently.
            normals = {}
            for face in elements:
                for vert in face.verts:
                    normals[tuple(vert.co)] = normals.get(tuple(vert.co), Vector()) + face.normal
            edges = {edge for face in elements for edge in face.edges}
            result = bmesh.ops.extrude_face_region(bm, geom=[*elements, *edges])
            for elem in result["geom"]:
                if isinstance(elem, bmesh.types.BMVert):
                    elem.co += normals.get(tuple(elem.co), Vector((0, 0, 1))).normalized() * amount
        elif operation == "INSET_FACES":
            bmesh.ops.inset_region(bm, faces=elements, use_boundary=True, use_even_offset=True, thickness=amount)
        elif operation == "BEVEL_EDGES":
            bmesh.ops.bevel(bm, geom=elements, offset=amount, segments=args.get("segments", 1),
                           profile=.5, affect="EDGES", clamp_overlap=True)
        elif operation == "SUBDIVIDE":
            bmesh.ops.subdivide_edges(bm, edges=elements, cuts=args.get("cuts", 1), use_grid_fill=True)
        elif operation == "MERGE_BY_DISTANCE":
            bmesh.ops.remove_doubles(bm, verts=elements, dist=amount)
        elif operation == "RECALC_NORMALS":
            bmesh.ops.recalc_face_normals(bm, faces=elements)
        elif operation == "FLIP_NORMALS":
            bmesh.ops.reverse_faces(bm, faces=elements)
        elif operation == "TRIANGULATE":
            bmesh.ops.triangulate(bm, faces=elements)
        elif operation == "SMOOTH_VERTICES":
            bmesh.ops.smooth_vert(bm, verts=elements, factor=amount, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        else:
            bmesh.ops.delete(bm, geom=elements, context="FACES")
        bm.normal_update()
        mesh = editable_mesh(obj)
        bm.to_mesh(mesh)
        mesh.update()
        after = {"vertices": len(bm.verts), "edges": len(bm.edges), "faces": len(bm.faces)}
    return {**object_identity(obj), "matched": len(elements), "counts": {"before": before, "after": after}}


def uv_unwrap(context, args):
    obj = mesh_object(context.scene, args["name"])
    method = args["method"]
    margin = args.get("margin", .02)
    with selection(context, [obj]):
        mesh = editable_mesh(obj)
        if not mesh.polygons:
            raise ValueError("UV unwrapping requires faces.")
        with mesh_copy(mesh) as saved:
            vertex = [v.select for v in saved.verts]
            edges = [e.select for e in saved.edges]
            faces = [f.select for f in saved.faces]
        ops = {"SMART_PROJECT": (bpy.ops.uv.smart_project, {"island_margin": margin}),
               "CUBE": (bpy.ops.uv.cube_project, {}),
               "SPHERE": (bpy.ops.uv.sphere_project, {}),
               "CYLINDER": (bpy.ops.uv.cylinder_project, {}),
               "ANGLE_BASED": (bpy.ops.uv.unwrap, {"method": "ANGLE_BASED", "margin": margin})}
        op, kwargs = ops[method]
        finished(bpy.ops.object.mode_set(mode="EDIT"))
        try:
            live = bmesh.from_edit_mesh(mesh)
            for verts in (live.verts, live.edges, live.faces):
                for elem in verts:
                    elem.select = True
            bmesh.update_edit_mesh(mesh)
            finished(op(**kwargs))
        finally:
            try:
                live = bmesh.from_edit_mesh(mesh)
                for elems, state in ((live.verts, vertex), (live.edges, edges), (live.faces, faces)):
                    for elem, selected in zip(elems, state):
                        elem.select = selected
                bmesh.update_edit_mesh(mesh)
            finally:
                finished(bpy.ops.object.mode_set(mode="OBJECT"))
    return {**object_identity(obj), "uv": mesh.uv_layers.active.name if mesh.uv_layers.active else None, "method": method}


OPERATIONS = {fn.__name__: fn for fn in (analyze_mesh, update_modifier, remove_modifier, mesh_edit, uv_unwrap)}
