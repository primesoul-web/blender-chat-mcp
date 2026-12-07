"""Allowlisted procedural surfaces, light rigs and looping turntables."""
import math

import bpy
from mathutils import Quaternion, Vector

from .animation import action_curves
from .object_tools import assign_material
from .placement import bounds, camera_frame_objects, points_for
from .scene import direction, edit_tool, get_editable_object, get_object, link, object_identity

# Linear RGB, roughness, metalness, texture family, pitch, bump distance.
MATERIALS = {
    "WOOD": ((.24, .095, .03), .42, 0, "GRAIN", 8, .10),
    "METAL_BRUSHED": ((.52, .55, .60), .31, 1, "GRAIN", 100, .025),
    "METAL_POLISHED": ((.66, .69, .72), .12, 1, None, 1, 0),
    "GOLD": ((.83, .52, .12), .21, 1, None, 1, 0),
    "GLASS": ((.95, .99, 1), .06, 0, None, 1, 0),
    "PLASTIC": ((.09, .25, .48), .28, 0, None, 1, 0),
    "RUBBER": ((.038, .042, .043), .76, 0, "NOISE", 45, .06),
    "CONCRETE": ((.35, .34, .30), .79, 0, "NOISE", 28, .22),
    "BRICK": ((.44, .13, .07), .74, 0, "BRICK", 7, .24),
    "MARBLE": ((.73, .72, .68), .31, 0, "VEIN", 5, .035),
    "FABRIC": ((.24, .12, .085), .64, 0, "WEAVE", 70, .16),
    "LEATHER": ((.24, .079, .042), .52, 0, "CELLS", 32, .12),
    "GRASS": ((.08, .24, .027), .82, 0, "NOISE", 24, .19),
    "WATER": ((.78, .93, .98), .13, 0, "RIPPLE", 14, .12),
    "EMISSIVE": ((.16, .53, 1), .35, 0, None, 1, 0),
}
NODE_TYPES = {"ShaderNodeTexWave", "ShaderNodeTexNoise", "ShaderNodeTexVoronoi",
              "ShaderNodeTexBrick", "ShaderNodeValToRGB", "ShaderNodeBump"}


def _node(tree, kind, location):
    if kind not in NODE_TYPES or not hasattr(bpy.types, kind):
        raise ValueError(f"Shader node {kind} is unavailable.")
    node = tree.nodes.new(kind)
    node.location = location
    return node


def _socket(node, names, value, warnings=None):
    for name in names:
        item = node.inputs.get(name)
        if item is not None and hasattr(item, "default_value"):
            item.default_value = value
            return
    if warnings is None:
        raise ValueError(f"{node.name} has no input named {' or '.join(names)}.")
    warnings.append(f"{node.name} has no {' or '.join(names)} input in this Blender version.")


def _connect(tree, src, outputs, dst, inputs):
    output = next((src.outputs.get(key) for key in outputs if key in src.outputs), None)
    target = next((dst.inputs.get(key) for key in inputs if key in dst.inputs), None)
    if output is None or target is None:
        raise ValueError(f"Unavailable shader socket linking {src.name} to {dst.name}.")
    tree.links.new(output, target)


def _tone(color, factor):
    return tuple(min(1, component * factor) for component in color) + (1,)


def _pattern(tree, shader, pattern, pitch, bump_distance, color, warnings):
    kind = {"GRAIN": "ShaderNodeTexWave", "WEAVE": "ShaderNodeTexWave", "VEIN": "ShaderNodeTexWave",
            "RIPPLE": "ShaderNodeTexWave", "NOISE": "ShaderNodeTexNoise", "CELLS": "ShaderNodeTexVoronoi",
            "BRICK": "ShaderNodeTexBrick"}[pattern]
    if not hasattr(bpy.types, kind):
        warnings.append(f"{kind} unavailable. Used Noise for the surface pattern.")
        kind = "ShaderNodeTexNoise"
        pattern = "NOISE"
    tex = _node(tree, kind, (-820, 130))
    _socket(tex, ("Scale",), pitch)
    fac = ("Fac",)
    if pattern in {"GRAIN", "WEAVE", "VEIN", "RIPPLE"}:
        _socket(tex, ("Distortion",), {"GRAIN": 6, "WEAVE": .55, "VEIN": 18, "RIPPLE": 3}[pattern])
        if hasattr(tex, "bands_direction"):
            tex.bands_direction = "DIAGONAL" if pattern == "VEIN" else "Y" if pattern == "WEAVE" else "X"
    elif pattern == "CELLS":
        fac = ("Distance",)
    elif pattern == "BRICK":
        _socket(tex, ("Color1",), _tone(color, .8))
        _socket(tex, ("Color2",), _tone(color, 1.3))
        _socket(tex, ("Mortar",), (.055, .047, .04, 1))
        _socket(tex, ("Mortar Size",), .025)
        _connect(tree, tex, ("Color",), shader, ("Base Color",))
    if pattern not in {"BRICK", "RIPPLE"}:
        ramp = _node(tree, "ShaderNodeValToRGB", (-560, 180))
        ramp.color_ramp.elements[0].position = .2
        ramp.color_ramp.elements[0].color = _tone(color, .44 if pattern == "VEIN" else .62)
        ramp.color_ramp.elements[1].position = .76
        ramp.color_ramp.elements[1].color = _tone(color, 1.25)
        _connect(tree, tex, fac, ramp, ("Fac",))
        _connect(tree, ramp, ("Color",), shader, ("Base Color",))
    bump = _node(tree, "ShaderNodeBump", (-320, -160))
    _socket(bump, ("Strength",), .28 if pattern in {"VEIN", "RIPPLE"} else .42)
    _socket(bump, ("Distance",), bump_distance)
    if pattern == "BRICK" and hasattr(bump, "invert"):
        bump.invert = True
    _connect(tree, tex, fac, bump, ("Height",))
    _connect(tree, bump, ("Normal",), shader, ("Normal",))


def create_material_preset(context, args):
    kind = args["kind"]
    color, roughness, metal, pattern, pitch, strength = MATERIALS[kind]
    color = tuple(args.get("base_color", color))
    names = list(dict.fromkeys(args.get("assign_to", [])))
    objects = [get_editable_object(context.scene, name) for name in names]
    if any(not obj.data or not hasattr(obj.data, "materials") for obj in objects):
        raise ValueError("All assignment targets must support material slots.")
    mat = bpy.data.materials.new(args.get("name", kind.replace("_", " ").title()))
    prior, warnings = [], []
    try:
        mat.use_nodes = True
        mat.diffuse_color = (*color, 1)
        tree = mat.node_tree
        shader = next((node for node in tree.nodes if node.type == "BSDF_PRINCIPLED"), None)
        if shader is None:
            raise ValueError("create_material_preset requires Principled BSDF.")
        _socket(shader, ("Base Color",), (*color, 1))
        _socket(shader, ("Roughness",), args.get("roughness", roughness))
        _socket(shader, ("Metallic",), metal)
        if kind in {"GLASS", "WATER"}:
            _socket(shader, ("Transmission Weight", "Transmission"), 1, warnings)
            _socket(shader, ("IOR",), 1.45 if kind == "GLASS" else 1.333)
        if kind == "METAL_BRUSHED":
            _socket(shader, ("Anisotropic", "Anisotropic IOR Level"), .76, warnings)
        if kind == "FABRIC":
            _socket(shader, ("Sheen Weight", "Sheen"), .42, warnings)
        if kind == "EMISSIVE":
            _socket(shader, ("Emission Color", "Emission"), (*color, 1), warnings)
            _socket(shader, ("Emission Strength",), 4, warnings)
        if pattern:
            _pattern(tree, shader, pattern, pitch * args.get("scale", 1), strength, color, warnings)
        assignments = []
        for obj in objects:
            slot = obj.material_slots[0] if obj.material_slots else None
            prior.append((obj, obj.data, (slot.link, slot.material) if slot else None))
            assignments.append(assign_material(context, {"name": obj.name, "material": mat.name}))
    except Exception:
        for obj, data, previous in reversed(prior):
            if obj.data != data:
                copied = obj.data
                obj.data = data
                if not copied.users:
                    database = {"Mesh": bpy.data.meshes, "Curve": bpy.data.curves,
                                "Curves": getattr(bpy.data, "hair_curves", None)}.get(copied.bl_rna.identifier)
                    if database is not None:
                        database.remove(copied)
            elif previous is None and obj.material_slots:
                obj.data.materials.pop(index=0)
            elif previous is not None:
                obj.material_slots[0].link, obj.material_slots[0].material = previous
        bpy.data.materials.remove(mat)
        raise
    return {"name": mat.name, "kind": kind, "nodes": len(tree.nodes), "assignments": assignments, "warnings": warnings}


# Role, light kind, direction, energy relative to distance, color, size relative to distance.
RIGS = {
    "THREE_POINT": (("Key", "AREA", (1, -1, 1.25), 36, (1, .85, .72), .8),
                    ("Fill", "AREA", (-1, -1, .55), 13, (.72, .84, 1), 1.1),
                    ("Rim", "AREA", (.1, 1, 1.05), 28, (.90, .95, 1), .65)),
    "STUDIO_SOFTBOX": (("Softbox L", "AREA", (-1, -.85, 1.25), 34, (1, .93, .86), 1.5),
                       ("Softbox R", "AREA", (1, .1, .75), 21, (.87, .94, 1), 1.7)),
    "PRODUCT_TOP": (("Overhead", "AREA", (0, -.25, 1.4), 48, (1, .97, .91), 1.4),
                    ("Front bounce", "AREA", (.35, -1, .30), 13, (1, 1, 1), 1)),
    "RIM": (("Rim L", "AREA", (-1, 1, .65), 35, (.80, .9, 1), .55),
            ("Rim R", "AREA", (1, 1, .85), 42, (1, .86, .69), .55)),
    "SUN_OUTDOOR": (("Sun", "SUN", (-1, -.4, 1), 3.5, (1, .88, .72), .10),),
    "NIGHT": (("Moon", "AREA", (-1, .25, 1.45), 15, (.48, .66, 1), .9),
              ("Practical", "AREA", (.8, -1, .35), 6, (1, .6, .30), .36)),
}
RIG_TAG = "_chat_mcp_rig_prefix"


def create_lighting_rig(context, args):
    if "target" in args and "point" in args:
        raise ValueError("Choose target or point.")
    if "target" in args:
        target = get_object(context.scene, args["target"])
        low, high = bounds(points_for(context, [target]))
        point = (low + high) * .5
    else:
        point = Vector(args.get("point", (0, 0, 0)))
    prefix = args.get("name_prefix", "Chat " + args["kind"].replace("_", " ").title())
    old = [obj for obj in context.scene.objects if obj.type == "LIGHT" and obj.get(RIG_TAG) == prefix] if args.get("replace_existing") else []
    if any(obj.library or obj.override_library or len(obj.users_scene) != 1
           or tuple(obj.users_collection) != (context.scene.collection,) for obj in old):
        raise ValueError("Replacement requires local rig lights linked only to the scene root.")
    if any(obj.children for obj in old):
        raise ValueError("Remove child parenting before replacing this lighting rig.")
    distance, strength = args.get("distance", 5), args.get("strength", 1)
    created, lights = [], []
    try:
        for role, kind, offset, energy, color, size in RIGS[args["kind"]]:
            name = f"{prefix} {role}"
            light = bpy.data.lights.new(name, kind)
            lights.append(light)
            obj = bpy.data.objects.new(name, light)
            created.append(obj)
            context.scene.collection.objects.link(obj)
            obj[RIG_TAG] = prefix
            location = point + Vector(offset).normalized() * distance
            obj.location = location
            obj.rotation_euler = direction(location, point)
            light.color = color
            light.energy = min(1e9, energy * strength * (1 if kind == "SUN" else distance ** 2))
            if kind == "SUN" and hasattr(light, "angle"):
                light.angle = size
            if kind == "AREA":
                light.size = distance * size
    except Exception:
        for obj in created:
            bpy.data.objects.remove(obj, do_unlink=True)
        for light in lights:
            bpy.data.lights.remove(light)
        raise
    removed = [obj.name for obj in old]
    for obj in old:
        light = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if light.users == 0:
            bpy.data.lights.remove(light)
    # Reclaim names after explicitly replacing the old rig.
    if old:
        for obj, definition in zip(created, RIGS[args["kind"]]):
            obj.name = obj.data.name = f"{prefix} {definition[0]}"
    return {"name": prefix, "target": list(point), "lights": [{**object_identity(obj), "energy": obj.data.energy,
            "data": obj.data.name} for obj in created], "removed": removed}


def create_turntable(context, args):
    target = get_object(context.scene, args["target"])
    scene = context.scene
    rotate = args.get("rotate", "CAMERA")
    start, frames = args.get("start_frame", 1), args.get("frames", 120)
    end = start + frames - 1
    if args.get("set_frame_range", True):
        prop = scene.bl_rna.properties["frame_start"]
        if not prop.hard_min <= start <= end <= prop.hard_max:
            raise ValueError(f"The scene frame range must run from {prop.hard_min} to {prop.hard_max}.")
    low, high = bounds(points_for(context, [target]))
    center = (low + high) * .5
    size = max(.1, (high - low).length * .5)
    radius, height = args.get("radius", size * 3), args.get("height", size * .9)
    created = data = None
    old_camera = scene.camera
    old_range = scene.frame_start, scene.frame_end
    frame = scene.frame_current
    subframe = scene.frame_subframe
    if rotate == "OBJECT":
        obj = get_editable_object(scene, target.name)
        if "camera" in args or "radius" in args or "height" in args:
            raise ValueError("camera, radius, and height apply only to CAMERA turntables.")
    elif "camera" in args:
        obj = get_editable_object(scene, args["camera"])
        if obj.type != "CAMERA" or obj == target:
            raise ValueError("Choose a camera separate from the turntable target.")
    else:
        name = f"{target.name} Turntable"
        data = bpy.data.cameras.new(name)
        try:
            obj = created = link(context, name, data)
        except Exception:
            bpy.data.cameras.remove(data)
            raise
    if obj.animation_data or obj.constraints or (rotate == "CAMERA" and obj.parent):
        raise ValueError("Turntables need an unanimated object without constraints, and an unparented camera.")
    parent = target.parent
    while parent and rotate == "CAMERA":
        if parent == obj:
            raise ValueError("The camera cannot be an ancestor of the target.")
        parent = parent.parent
    saved = obj.location.copy(), obj.rotation_mode, obj.rotation_euler.copy(), obj.rotation_quaternion.copy(), tuple(obj.rotation_axis_angle)
    mode = obj.rotation_mode
    if mode == "QUATERNION":
        original = obj.rotation_quaternion.copy()
    elif mode == "AXIS_ANGLE":
        angle, *axis = obj.rotation_axis_angle
        original = Quaternion(axis, angle)
    else:
        original = obj.rotation_euler.to_quaternion()
    previous = original.to_euler("XYZ")
    try:
        obj.rotation_mode = "XYZ"
        for i in range(frames + 1):
            angle = math.tau * i / frames
            if rotate == "CAMERA":
                obj.location = center + Vector((radius * math.cos(angle), radius * math.sin(angle), height))
                rotation = (center - obj.location).to_track_quat("-Z", "Y")
                if not obj.keyframe_insert(data_path="location", frame=start + i, group="Turntable"):
                    raise ValueError("Blender could not keyframe the camera location.")
            else:
                rotation = Quaternion((0, 0, 1), angle) @ original
            previous = rotation.to_euler("XYZ", previous)
            obj.rotation_euler = previous
            if not obj.keyframe_insert(data_path="rotation_euler", frame=start + i, group="Turntable"):
                raise ValueError("Blender could not keyframe the turntable rotation.")
        curves = action_curves(obj, editing=True)
        if not curves:
            raise ValueError("This Blender version does not expose the generated FCurves.")
        for curve in curves:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"
            modifier = curve.modifiers.new("CYCLES")
            if hasattr(modifier, "mode_before") and curve.data_path == "rotation_euler":
                modifier.mode_before = modifier.mode_after = "REPEAT_OFFSET"
        if rotate == "CAMERA":
            scene.camera = obj
        if args.get("set_frame_range", True):
            # Lower first if the requested interval lies entirely before the original start.
            scene.frame_start = min(start, scene.frame_end)
            scene.frame_end = end
            scene.frame_start = start
        scene.frame_set(frame, subframe=subframe)
    except Exception:
        action = obj.animation_data.action if obj.animation_data else None
        obj.animation_data_clear()
        if action is not None and action.users == 0:
            bpy.data.actions.remove(action)
        scene.camera = old_camera
        scene.frame_start, scene.frame_end = old_range
        if created is not None:
            bpy.data.objects.remove(created, do_unlink=True)
            bpy.data.cameras.remove(data)
        else:
            obj.location, obj.rotation_mode, obj.rotation_euler, obj.rotation_quaternion, obj.rotation_axis_angle = saved
        raise
    return {"name": obj.name, "target": target.name, "action": obj.animation_data.action.name,
            "rotate": rotate, "start_frame": start, "end_frame": end, "loop_key": end + 1,
            "frame_range": {"before": list(old_range), "after": [scene.frame_start, scene.frame_end]}}


def setup_studio(context, args):
    from .modeling import world

    scene = context.scene
    target = get_object(scene, args["target"])
    if target.type in {"CAMERA", "LIGHT"}:
        raise ValueError("Choose a subject with visible geometry.")
    low, high = bounds(points_for(context, [target]))
    center = (low + high) * .5
    size = max(.5, (high - low).length * .5)
    prefix = args.get("name_prefix", f"{target.name[:35]} Studio")
    base = args.get("base_color", (.25, .28, .32))
    old_world, old_camera = scene.world, scene.camera
    owned_objects, owned_data = [], []
    floor_mesh = bpy.data.meshes.new(prefix + " Floor")
    owned_data.append((bpy.data.meshes, floor_mesh))
    try:
        base_z = low.z - size * .01
        sections = [(center.y - 8 * size, base_z)]
        cyclorama = args.get("floor", "CYCLORAMA") == "CYCLORAMA"
        if cyclorama:
            start = center.y + 2.4 * size
            radius = size * 2
            for index in range(13):
                angle = math.pi / 2 * index / 12
                sections.append((start + radius * math.sin(angle), base_z + radius * (1 - math.cos(angle))))
            sections.append((start + radius, base_z + 8 * size))
        else:
            sections.append((center.y + 9 * size, base_z))
        vertices = [(center.x + edge * size * 7, y, z) for y, z in sections for edge in (-1, 1)]
        faces = [(2*i, 2*i+1, 2*i+3, 2*i+2) for i in range(len(sections) - 1)]
        floor_mesh.from_pydata(vertices, [], faces)
        floor_mesh.update()
        floor_obj = link(context, prefix + (" Cyclorama" if cyclorama else " Floor"), floor_mesh)
        owned_objects.append(floor_obj)
        if cyclorama:
            for face in floor_mesh.polygons:
                face.use_smooth = True
        material = create_material_preset(context, {"kind": "PLASTIC", "name": prefix + " Matte",
                    "base_color": base, "roughness": .82, "assign_to": [floor_obj.name]})
        owned_data.append((bpy.data.materials, bpy.data.materials[material["name"]]))
        world(context, {"mode": "COLOR", "color": base, "strength": .25})
        owned_data.append((bpy.data.worlds, scene.world))
        scene.world.name = prefix + " Background"
        camera = edit_tool(context, "create_camera", {"name": prefix + " Camera",
                           "location": list(center + Vector((0, -4, 1.9)) * size),
                           "target": list(center), "lens_mm": 52})
        camera_obj = scene.objects[camera["name"]]
        owned_objects.append(camera_obj)
        owned_data.append((bpy.data.cameras, camera_obj.data))
        framing = camera_frame_objects(context, {"names": [target.name], "camera": camera_obj.name,
                                                "margin": args.get("margin", .13)})
        rig = create_lighting_rig(context, {"kind": "STUDIO_SOFTBOX", "target": target.name,
                      "distance": max(.1, min(1000, size * 2.8)), "name_prefix": prefix})
    except Exception:
        scene.world, scene.camera = old_world, old_camera
        for obj in reversed(owned_objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        for database, item in reversed(owned_data):
            if item.users == 0:
                database.remove(item)
        raise
    return {"name": prefix, "target": target.name, "floor": floor_obj.name, "material": material["name"],
            "camera": framing["name"], "lights": [item["name"] for item in rig["lights"]],
            "world": {"before": old_world.name if old_world else None, "after": scene.world.name},
            "active_camera": {"before": old_camera.name if old_camera else None, "after": camera_obj.name}}


OPERATIONS = {fn.__name__: fn for fn in (create_material_preset, create_lighting_rig, create_turntable, setup_studio)}
