"""Render settings, placement, rigging and bounded shader construction."""
import json
import math
import random
import re

import bpy
from mathutils import Euler, Matrix, Vector

from .modeling import finished, mesh_object, sample_setting, selection, set_parent
from .object_tools import change_fields, listed, page, plain, typed_object
from .scene import get_editable_object, get_object, link, object_identity, transform


def set_render_settings(context, args):
    scene = context.scene
    edits = listed(args, {"width": "resolution_x", "height": "resolution_y", "percentage": "resolution_percentage",
                          "transparent": "film_transparent"}, scene.render)
    if "format" in args:
        edits += listed(args, {"format": "file_format"}, scene.render.image_settings)
    if "samples" in args:
        owner, key = sample_setting(scene)
        if owner is None:
            raise ValueError("The selected engine does not expose a supported sample setting.")
        edits.append((owner, key, args["samples"], "samples"))
    if "denoise" in args:
        if scene.render.engine != "CYCLES" or not hasattr(scene.cycles, "use_denoising"):
            raise ValueError("Denoising needs Cycles in this tool.")
        edits.append((scene.cycles, "use_denoising", args["denoise"], "denoise"))
    return {"changes": change_fields(edits)}


def runtime_enum(owner, field):
    prop = owner.bl_rna.properties[field]
    identifiers = [item.identifier for item in prop.enum_items if item.identifier]
    if identifiers and identifiers != ["NONE"]:
        return identifiers
    # OpenColorIO enum choices are dynamic. Blender reports the active configuration on invalid assignment.
    try:
        setattr(owner, field, "__CHAT_MCP_ENUM_PROBE__")
    except TypeError as exc:
        tail = str(exc).partition("not found in ")[2]
        return re.findall(r"'([^']+)'", tail)
    return []


def set_color_management(context, args):
    settings = context.scene.view_settings
    before = {key: getattr(settings, key) for key in ("view_transform", "look", "exposure", "gamma")}
    applied = []
    try:
        for key in before:
            if key not in args:
                continue
            value = args[key]
            if key in ("view_transform", "look"):
                choices = runtime_enum(settings, key)
                if choices and value not in choices:
                    raise ValueError(f"Invalid {key}. Available values: {', '.join(choices)}")
            setattr(settings, key, value)
            applied.append(key)
    except (ValueError, TypeError) as exc:
        if "view_transform" in applied:
            settings.view_transform = before["view_transform"]
        for key in ("look", "exposure", "gamma"):
            if key in applied or key == "look" and "view_transform" in applied:
                setattr(settings, key, before[key])
        raise ValueError(str(exc)) from exc
    return {"changes": {key: {"before": value, "after": getattr(settings, key)}
                        for key, value in before.items() if key in args or value != getattr(settings, key)},
            "view_transforms": runtime_enum(settings, "view_transform"), "looks": runtime_enum(settings, "look")}


def evaluated_bounds(context, obj):
    evaluated = obj.evaluated_get(context.evaluated_depsgraph_get())
    corners = [evaluated.matrix_world @ Vector(v) for v in evaluated.bound_box]
    if all(tuple(v) == (-1, -1, -1) for v in evaluated.bound_box):
        corners = [evaluated.matrix_world.translation]
    return Vector([min(v[k] for v in corners) for k in range(3)]), Vector([max(v[k] for v in corners) for k in range(3)])


def measure_objects(context, args):
    objects = [get_object(context.scene, name) for name in dict.fromkeys(args["names"])]
    context.view_layer.update()
    bounds = [(obj.name, *evaluated_bounds(context, obj)) for obj in objects]
    pairs = []
    for index, (name_a, lo_a, hi_a) in enumerate(bounds):
        for name_b, lo_b, hi_b in bounds[index + 1:]:
            distance = ((lo_a + hi_a - lo_b - hi_b) * .5).length
            overlap = all(lo_a[k] <= hi_b[k] and lo_b[k] <= hi_a[k] for k in range(3))
            pairs.append({"a": name_a, "b": name_b, "center_distance": distance, "bounds_overlap": overlap})
    items, following = page(pairs, args, 40)
    return {"bounds": [{"name": name, "min": list(lo), "max": list(hi), "dimensions": list(hi - lo)}
                       for name, lo, hi in bounds], "pairs": items, "total_pairs": len(pairs),
            "next_offset": following}


def ray_surface(context, name):
    obj = get_object(context.scene, name)
    if obj.type != "MESH":
        raise ValueError("Choose a mesh as the surface.")
    evaluated = obj.evaluated_get(context.evaluated_depsgraph_get())
    low, high = evaluated_bounds(context, obj)
    matrix = evaluated.matrix_world.copy()
    inverse = matrix.inverted_safe()
    local_direction = (inverse.to_3x3() @ Vector((0, 0, -1))).normalized()

    def hit(x, y):
        origin = inverse @ Vector((x, y, high.z + max(1, (high - low).length)))
        found, location, _, _ = evaluated.ray_cast(origin, local_direction)
        return matrix @ location if found else None

    return hit


def drop_to_surface(context, args):
    objects = [get_editable_object(context.scene, name) for name in dict.fromkeys(args["names"])]
    if any(obj.name == args["surface"] for obj in objects):
        raise ValueError("The surface must be distinct from the moved objects.")
    hit = ray_surface(context, args["surface"])
    positions = []
    for obj in objects:
        old = obj.matrix_world.translation.copy()
        ground = hit(old.x, old.y)
        if ground is None:
            raise ValueError(f"No surface below {obj.name}.")
        minimum, _ = evaluated_bounds(context, obj)
        positions.append((obj, old, old.z + ground.z - minimum.z))
    moves = []
    for obj, old, z in positions:
        matrix = obj.matrix_world.copy()
        matrix.translation = (old.x, old.y, z)
        obj.matrix_world = matrix
        moves.append({"name": obj.name, "location": {"before": list(old), "after": [old.x, old.y, z]}})
    return {"objects": moves}


def instances(context, source, matrices):
    names = []
    for matrix in matrices:
        obj = source.copy()
        context.collection.objects.link(obj)
        obj.parent = None
        obj.animation_data_clear()
        for constraint in list(obj.constraints):
            obj.constraints.remove(constraint)
        obj.matrix_world = matrix
        names.append(obj.name)
    return {"source": source.name, "objects": names, "count": len(names)}


def scatter_objects(context, args):
    obj = get_object(context.scene, args["name"])
    low, high = args["box_min"], args["box_max"]
    low_r, high_r = args.get("rotation_min", [0, 0, 0]), args.get("rotation_max", [0, 0, 360])
    low_s, high_s = args.get("scale_min", 1), args.get("scale_max", 1)
    if any(a > b for a, b in zip(low, high)) or any(a > b for a, b in zip(low_r, high_r)) or low_s > high_s:
        raise ValueError("Scatter minimums must be at most their maximums.")
    if obj.name == args.get("surface"):
        raise ValueError("Choose a surface distinct from the source object.")
    randomizer = random.Random(args.get("seed", 0))
    hit = ray_surface(context, args["surface"]) if "surface" in args else None
    matrices = []
    for _ in range(args["count"] * (8 if hit else 1)):
        location = Vector([randomizer.uniform(a, b) for a, b in zip(low, high)])
        if hit:
            ground = hit(location.x, location.y)
            if ground is None:
                continue
            location.z += ground.z
        rotation = Euler([math.radians(randomizer.uniform(a, b)) for a, b in zip(low_r, high_r)])
        scale = randomizer.uniform(low_s, high_s)
        matrices.append(Matrix.LocRotScale(location, rotation, Vector([scale] * 3)))
        if len(matrices) == args["count"]:
            break
    if not matrices:
        raise ValueError("No sampled point intersects the requested surface.")
    result = instances(context, obj, matrices)
    result["warnings"] = ["Some sampled positions missed the surface."] if len(matrices) < args["count"] else []
    return result


def create_array(context, args):
    obj = get_object(context.scene, args["name"])
    original = obj.matrix_world.copy()
    matrices = []
    if args["kind"] == "LINEAR":
        step = Vector(args.get("step", [2, 0, 0]))
        matrices = [Matrix.Translation(step * i) @ original for i in range(1, args["count"] + 1)]
    else:
        center = Vector(args.get("center", original.translation))
        radius = args.get("radius", 2)
        for i in range(args["count"]):
            angle = math.radians(args.get("angle", 360) * i / args["count"])
            matrix = Matrix.Rotation(angle, 4, "Z") @ original
            matrix.translation = center + Vector((radius * math.cos(angle), radius * math.sin(angle), 0))
            matrices.append(matrix)
    return instances(context, obj, matrices)


def convert_object(context, args):
    obj = get_editable_object(context.scene, args["name"])
    if obj.type not in ("CURVE", "FONT") or len(obj.users_scene) > 1:
        raise ValueError("Choose a local curve or text object in one scene.")
    before = set(context.scene.objects)
    name = obj.name
    keep = args.get("keep_original", False)
    with selection(context, [obj]):
        finished(bpy.ops.object.convert(target="MESH", keep_original=keep))
    if keep:
        converted = next((o for o in context.scene.objects if o not in before and o.type == "MESH"), None)
    else:
        converted = context.scene.objects.get(name)
    if converted is None or converted.type != "MESH":
        raise ValueError("Blender did not produce a mesh object.")
    return {**object_identity(converted), "source": name, "kept_original": keep}


def purge_unused_data(context, args):
    data = getattr(bpy.data, args["kind"])
    candidates = sorted((item for item in data if not item.library and not item.users
                         and not item.use_fake_user), key=lambda item: item.name)[:args.get("limit", 25)]
    names = [item.name for item in candidates]
    for item in candidates:
        data.remove(item)
    return {"kind": args["kind"], "removed": names, "count": len(names)}


SHADER_NODES = {"ShaderNode" + name for name in (
    "BsdfPrincipled", "OutputMaterial", "TexNoise", "TexVoronoi", "TexCoord", "Mapping", "RGB", "Value",
    "MixRGB", "Math", "Bump", "NormalMap", "Emission", "SeparateXYZ", "CombineXYZ", "TexChecker",
    "BsdfGlass", "BsdfDiffuse", "MixShader")}
NODE_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")


def node_spec(args):
    spec = json.loads(args["spec"])
    if not isinstance(spec, dict) or set(spec) - {"nodes", "links"}:
        raise ValueError("Provide a JSON object with nodes and optional links.")
    nodes, links = spec.get("nodes"), spec.get("links", [])
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= 60 or not isinstance(links, list) or len(links) > 120:
        raise ValueError("Provide 1 to 60 shader nodes and at most 120 links.")
    keys = set()
    for node in nodes:
        if (not isinstance(node, dict) or set(node) - {"id", "type", "inputs"} or
            not isinstance(node.get("id"), str) or not NODE_KEY.fullmatch(node["id"]) or node["id"] in keys or
            not isinstance(node.get("type"), str) or node["type"] not in SHADER_NODES):
            raise ValueError("Use unique node IDs and allowlisted shader node types.")
        keys.add(node["id"])
        inputs = node.get("inputs", {})
        if not isinstance(inputs, dict) or len(inputs) > 32:
            raise ValueError("Each node may have at most 32 input values.")
        for socket, value in inputs.items():
            values = value if isinstance(value, list) else [value]
            if (len(socket) > 100 or not 1 <= len(values) <= 4 or
                not all(type(x) in (int, float, bool) and -65000 <= x <= 65000 and math.isfinite(x) for x in values)):
                raise ValueError("Node inputs must be finite scalars or vectors with up to four components.")
    for link_item in links:
        if not isinstance(link_item, list) or len(link_item) != 4 or not all(
            isinstance(str_item, str) and 1 <= len(str_item) <= 100 for str_item in link_item
        ) or link_item[0] not in keys or link_item[2] not in keys or link_item[0] == link_item[2]:
            raise ValueError("Links use [source_id, output, destination_id, input].")
    return nodes, links


def create_node_material(context, args):
    nodes, links = node_spec(args)
    mat = bpy.data.materials.new(args["name"])
    try:
        mat.use_nodes = True
        tree = mat.node_tree
        tree.nodes.clear()
        graph = {}
        for index, item in enumerate(nodes):
            node = tree.nodes.new(item["type"])
            node.location = (220 * (index // 4), -240 * (index % 4))
            node.label = item["id"]
            graph[item["id"]] = node
            for socket_name, value in item.get("inputs", {}).items():
                socket = node.inputs.get(socket_name)
                if socket is None or not hasattr(socket, "default_value"):
                    raise ValueError(f"{item['id']} has no editable input named {socket_name}.")
                socket.default_value = value
        linked = set()
        for source, output, target, entry in links:
            start, end = graph[source].outputs.get(output), graph[target].inputs.get(entry)
            if start is None or end is None or (target, entry) in linked:
                raise ValueError("Choose valid socket names and at most one link for each input.")
            linked.add((target, entry))
            tree.links.new(start, end)
    except (TypeError, RuntimeError, ValueError) as exc:
        bpy.data.materials.remove(mat)
        raise ValueError(str(exc)) from exc
    return {"name": mat.name, "nodes": {key: node.name for key, node in graph.items()}, "links": len(links)}


def create_armature(context, args):
    bones = args["bones"]
    by_name = {bone["name"]: bone for bone in bones}
    if len(by_name) != len(bones) or any(len(name.encode("utf-8")) > 63 for name in by_name):
        raise ValueError("Bone names must be unique and at most 63 UTF-8 bytes.")
    for bone in bones:
        if (Vector(bone["head"]) - Vector(bone["tail"])).length < 1e-6:
            raise ValueError(f"{bone['name']} must have a nonzero length.")
        parents, parent = {bone["name"]}, bone.get("parent")
        while parent:
            if parent not in by_name or parent in parents:
                raise ValueError("Bone parents must exist and must not form a cycle.")
            parents.add(parent)
            parent = by_name[parent].get("parent")
    data = bpy.data.armatures.new(args["name"])
    obj = link(context, args["name"], data)
    transform(obj, args)
    context.view_layer.update()
    try:
        with selection(context, [obj]):
            finished(bpy.ops.object.mode_set(mode="EDIT"))
            try:
                for item in bones:
                    bone = data.edit_bones.new(item["name"])
                    bone.head, bone.tail = item["head"], item["tail"]
                    bone.roll = math.radians(item.get("roll", 0))
                for item in bones:
                    if "parent" in item:
                        data.edit_bones[item["name"]].parent = data.edit_bones[item["parent"]]
            finally:
                finished(bpy.ops.object.mode_set(mode="OBJECT"))
    except Exception:
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.armatures.remove(data)
        raise
    return {**object_identity(obj), "bones": [bone.name for bone in data.bones]}


def parent_with_weights(context, args):
    mesh = mesh_object(context.scene, args["name"])
    rig = typed_object(context, args["armature"], "ARMATURE")
    groups = args["groups"]
    if any(mod.type == "ARMATURE" for mod in mesh.modifiers):
        raise ValueError("The mesh already has an Armature modifier.")
    for entry in groups:
        name = entry["bone"]
        if name not in rig.data.bones or name in mesh.vertex_groups or max(entry["indices"]) >= len(mesh.data.vertices):
            raise ValueError("Use existing bones, fresh vertex-group names and valid mesh vertex indices.")
    set_parent(context, {"name": mesh.name, "parent": rig.name, "keep_world": True})
    for entry in groups:
        group = mesh.vertex_groups.get(entry["bone"]) or mesh.vertex_groups.new(name=entry["bone"])
        group.add(list(dict.fromkeys(entry["indices"])), entry["weight"], "REPLACE")
    mod = mesh.modifiers.new("Chat Armature", "ARMATURE")
    mod.object = rig
    return {**object_identity(mesh), "armature": rig.name, "modifier": mod.name,
            "groups": sorted({entry["bone"] for entry in groups})}


def pose_target(context, args):
    rig = typed_object(context, args["name"], "ARMATURE")
    bone = rig.pose.bones.get(args["bone"])
    if bone is None:
        raise ValueError("Choose an existing pose bone.")
    return rig, bone


def pose_bone(context, args):
    rig, bone = pose_target(context, args)
    values = {"location": list(bone.location), "rotation_euler": list(bone.rotation_euler), "scale": list(bone.scale)}
    paths = transform(bone, args)
    if not paths:
        raise ValueError("Specify at least one pose transform.")
    if "frame" in args:
        for path in paths:
            if not rig.keyframe_insert(data_path=bone.path_from_id(path), frame=args["frame"]):
                raise ValueError(f"Could not keyframe {path} on the pose bone.")
    return {**object_identity(rig), "bone": bone.name, "frame": args.get("frame"),
            "changes": {path: {"before": values[path], "after": list(getattr(bone, path))} for path in paths}}


def add_bone_constraint(context, args):
    rig, bone = pose_target(context, args)
    target = get_object(context.scene, args["target"])
    subtarget = args.get("target_bone")
    if subtarget and (target.type != "ARMATURE" or subtarget not in target.pose.bones):
        raise ValueError("Choose an existing target bone on an armature.")
    if target == rig and (not subtarget or subtarget == bone.name):
        raise ValueError("Choose a different constraint target.")
    constraint = bone.constraints.new(args["kind"])
    try:
        constraint.target = target
        if subtarget:
            constraint.subtarget = subtarget
        constraint.influence = args.get("influence", 1)
    except (RuntimeError, ValueError, TypeError) as exc:
        bone.constraints.remove(constraint)
        raise ValueError(str(exc)) from exc
    return {**object_identity(rig), "bone": bone.name, "constraint": constraint.name, "target": target.name}


OPERATIONS = {fn.__name__: fn for fn in (set_render_settings, set_color_management, measure_objects, drop_to_surface,
    scatter_objects, create_array, convert_object, purge_unused_data, create_node_material,
    create_armature, parent_with_weights, pose_bone, add_bone_constraint)}
