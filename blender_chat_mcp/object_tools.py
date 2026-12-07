"""Main-thread object, camera, light and material operations."""

from math import radians

import bpy
from mathutils import Matrix, Vector

from .modeling import selection, finished
from .scene import get_editable_object, get_object, link, object_identity, transform


def plain(value):
    if isinstance(value, (str, bool, int, float)) or value is None:
        return value
    if isinstance(value, bpy.types.ID):
        return value.name
    try:
        return [plain(item) for item in value]
    except TypeError:
        return str(value)[:150]


def change_fields(edits):
    """Apply a small group of RNA changes and roll back if Blender rejects any."""
    previous = []
    try:
        for owner, field, value, label in edits:
            if not hasattr(owner, field):
                raise ValueError(f"{label} is unavailable in this Blender version.")
            original = getattr(owner, field)
            if not isinstance(original, bpy.types.ID) and hasattr(original, "copy"):
                original = original.copy()
            elif not isinstance(original, (str, bool, int, float, bpy.types.ID, type(None))):
                original = tuple(original)
            previous.append((owner, field, original, label))
            setattr(owner, field, value)
    except (AttributeError, TypeError, ValueError, RuntimeError) as exc:
        for owner, field, original, _ in reversed(previous):
            setattr(owner, field, original)
        raise ValueError(str(exc)) from exc
    return {label: {"before": plain(original), "after": plain(getattr(owner, field))}
            for owner, field, original, label in previous}


def listed(args, fields, owner):
    return [(owner, field, args[key], key) for key, field in fields.items() if key in args]


def datablock(kind, name, editable=False):
    value = getattr(bpy.data, kind).get(name)
    if value is None:
        raise ValueError(f"Unknown {kind} datablock: {name}")
    if editable and (value.library or value.override_library):
        raise ValueError(f"{name} is a linked or override datablock.")
    return value


def page(values, args, default=25):
    offset, limit = args.get("offset", 0), args.get("limit", default)
    end = offset + limit
    return values[offset:end], end if end < len(values) else None


def list_datablocks(context, args):
    query = args.get("name_contains", "").casefold()
    data = sorted((item for item in getattr(bpy.data, args["kind"]) if query in item.name.casefold()),
                  key=lambda item: item.name)
    items, next_offset = page(data, args)
    return {"kind": args["kind"], "total": len(data), "next_offset": next_offset,
            "items": [{"name": item.name, "users": item.users, "linked": bool(item.library)} for item in items]}


def inspect_material(context, args):
    mat = datablock("materials", args["name"])
    tree = mat.node_tree if mat.use_nodes else None
    nodes, node_next = page(list(tree.nodes) if tree else [], args, 15)
    links, link_next = page(list(tree.links) if tree else [], args, 15)
    return {"name": mat.name, "diffuse_color": plain(mat.diffuse_color), "use_nodes": mat.use_nodes,
            "nodes": [{"name": node.name, "type": node.bl_idname,
                       "inputs": [{"name": socket.name, "linked": socket.is_linked,
                                   "value": plain(getattr(socket, "default_value", None))}
                                  for socket in list(node.inputs)[:48]]} for node in nodes],
            "links": [{"from_node": item.from_node.name, "from_socket": item.from_socket.name,
                       "to_node": item.to_node.name, "to_socket": item.to_socket.name} for item in links],
            "total_nodes": len(tree.nodes) if tree else 0, "total_links": len(tree.links) if tree else 0,
            "next_offset": max(n for n in (node_next, link_next) if n is not None)
                           if node_next is not None or link_next is not None else None}


def apply_transform(context, args):
    obj = get_editable_object(context.scene, args["name"])
    if obj.data is not None and obj.data.library:
        raise ValueError("Choose an object with local data.")
    fields = {key: args.get(key, key in ("rotation", "scale") and not any(
        value in args for value in ("location", "rotation", "scale")))
              for key in ("location", "rotation", "scale")}
    if not any(fields.values()):
        raise ValueError("Enable at least one transform channel.")
    before = plain(obj.matrix_basis)
    with selection(context, [obj]):
        op = bpy.ops.object.transform_apply
        if "isolate_users" in op.get_rna_type().properties:
            fields["isolate_users"] = True
        elif obj.data is not None and obj.data.users > 1:
            obj.data = obj.data.copy()
        finished(op(**fields))
    return {**object_identity(obj), "matrix_basis": {"before": before, "after": plain(obj.matrix_basis)}}


def rename_object(context, args):
    obj = get_editable_object(context.scene, args["name"])
    edits = [(obj, "name", args["new_name"], "object")]
    if args.get("rename_data") and obj.data:
        if obj.data.library or obj.data.override_library or obj.data.users > 1:
            raise ValueError("Choose single-user local object data to rename it.")
        edits.append((obj.data, "name", args["new_name"], "data"))
    changed = change_fields(edits)
    return {**object_identity(obj), "changes": changed}


def set_object_visibility(context, args):
    obj = get_editable_object(context.scene, args["name"])
    changes = change_fields(listed(args, {k: k for k in ("hide_viewport", "hide_render", "show_in_front",
                                                        "display_type")}, obj))
    return {**object_identity(obj), "changes": changes}


def create_empty(context, args):
    obj = link(context, args["name"], None)
    obj.empty_display_type = args.get("display_type", "PLAIN_AXES")
    obj.empty_display_size = args.get("display_size", 1)
    transform(obj, args)
    return object_identity(obj)


def look_at(context, args):
    obj = get_editable_object(context.scene, args["name"])
    if ("point" in args) == ("target" in args):
        raise ValueError("Choose one target object or one world-space point.")
    track = args.get("track_axis", "-Z")
    up = args.get("up_axis", "Y")
    if track.lstrip("-") == up:
        raise ValueError("Track and up axes must differ.")
    context.view_layer.update()
    matrix = obj.matrix_world.copy()
    location, rotation, scale = matrix.decompose()
    point = get_object(context.scene, args["target"]).matrix_world.translation if "target" in args else Vector(args["point"])
    direction = point - location
    if direction.length < 1e-7:
        raise ValueError("Target must differ from the object's position.")
    if not hasattr(Matrix, "LocRotScale"):
        raise ValueError("look_at needs Blender with Matrix.LocRotScale.")
    obj.matrix_world = Matrix.LocRotScale(location, direction.to_track_quat(track, up), scale)
    context.view_layer.update()
    return {**object_identity(obj), "rotation_quaternion": {"before": list(rotation),
            "after": list(obj.matrix_world.to_quaternion())}}


LIMITS = {"LIMIT_LOCATION", "LIMIT_ROTATION", "LIMIT_SCALE"}


def add_constraint(context, args):
    obj = get_editable_object(context.scene, args["name"])
    kind = args["kind"]
    target = get_object(context.scene, args["target"]) if "target" in args else None
    if kind not in LIMITS and (target is None or obj == target):
        raise ValueError("Choose a different target object for this constraint.")
    if kind in LIMITS and target:
        raise ValueError("Limit constraints use minimum and maximum values.")
    lo, hi = args.get("minimum"), args.get("maximum")
    if kind in LIMITS and not (lo or hi):
        raise ValueError("Supply a minimum or maximum for a limit constraint.")
    if lo and hi and any(a > b for a, b in zip(lo, hi)):
        raise ValueError("Minimum must be at most maximum on every axis.")
    track, up = args.get("track_axis", "-Z"), args.get("up_axis", "Y")
    if kind == "TRACK_TO" and track.lstrip("-") == up:
        raise ValueError("Track and up axes must differ.")
    constraint = obj.constraints.new(kind)
    try:
        constraint.influence = args.get("influence", 1)
        if target:
            constraint.target = target
        if kind in ("TRACK_TO", "DAMPED_TRACK"):
            constraint.track_axis = "TRACK_" + track.replace("-", "NEGATIVE_")
        if kind == "TRACK_TO":
            constraint.up_axis = "UP_" + up
        if kind == "CHILD_OF":
            constraint.inverse_matrix = target.matrix_world.inverted_safe()
        if kind in LIMITS:
            for index, axis in enumerate("xyz"):
                if kind == "LIMIT_ROTATION":
                    setattr(constraint, "use_limit_" + axis, True)
                for prefix, values in (("min", lo), ("max", hi)):
                    if values is not None:
                        field = prefix + "_" + axis
                        enable = "use_" + field
                        if hasattr(constraint, enable):
                            setattr(constraint, enable, True)
                        setattr(constraint, field, radians(values[index]) if kind == "LIMIT_ROTATION" else values[index])
                    elif kind == "LIMIT_ROTATION":
                        setattr(constraint, prefix + "_" + axis, radians(-360 if prefix == "min" else 360))
    except (AttributeError, TypeError, ValueError, RuntimeError) as exc:
        obj.constraints.remove(constraint)
        raise ValueError(f"{kind}: {exc}") from exc
    return {**object_identity(obj), "constraint": constraint.name, "target": target.name if target else None}


def typed_object(context, name, kind):
    obj = get_editable_object(context.scene, name)
    if obj.type != kind or obj.data.library or obj.data.override_library:
        raise ValueError(f"Choose a local {kind.lower()} object.")
    return obj


def update_camera(context, args):
    scene = context.scene
    obj = typed_object(context, args["name"], "CAMERA")
    data = obj.data
    start, end = args.get("clip_start", data.clip_start), args.get("clip_end", data.clip_end)
    if start >= end:
        raise ValueError("clip_start must be smaller than clip_end.")
    keys = {k: k for k in ("sensor_width", "sensor_height", "clip_start", "clip_end", "ortho_scale", "type")}
    keys["lens_mm"] = "lens"
    edits = listed(args, keys, data)
    edits += listed(args, {"use_dof": "use_dof", "focus_distance": "focus_distance", "f_stop": "aperture_fstop"},
                    data.dof)
    if "focus_object" in args or args.get("clear_focus"):
        if "focus_object" in args and args.get("clear_focus"):
            raise ValueError("Choose either a focus object or clear_focus.")
        target = get_object(scene, args["focus_object"]) if "focus_object" in args else None
        if target == obj:
            raise ValueError("Choose a focus object other than the camera.")
        edits.append((data.dof, "focus_object", target, "focus_object"))
    if args.get("make_active"):
        edits.append((scene, "camera", obj, "active_camera"))
    return {**object_identity(obj), "changes": change_fields(edits)}


def update_light(context, args):
    obj = typed_object(context, args["name"], "LIGHT")
    data = obj.data
    kind = args.get("type", data.type)
    valid = {"AREA": {"size": "size"}, "POINT": {"size": "shadow_soft_size"},
             "SPOT": {"size": "shadow_soft_size", "spot_angle": "spot_size", "spot_blend": "spot_blend"},
             "SUN": {"sun_angle": "angle"}}[kind]
    if ({"size", "spot_angle", "spot_blend", "sun_angle"} & args.keys()) - valid.keys():
        raise ValueError(f"Unsupported beam setting for {kind} light.")
    old_type = data.type
    try:
        if old_type != kind:
            data.type = kind
            data = obj.data
        edits = listed(args, {"energy": "energy", "color": "color", **valid}, data)
        edits = [(owner, name, radians(value) if key in ("spot_angle", "sun_angle") else value, key)
                 for owner, name, value, key in edits]
        changes = change_fields(edits)
    except (ValueError, TypeError) as exc:
        if obj.data.type != old_type:
            obj.data.type = old_type
        raise ValueError(str(exc)) from exc
    if old_type != kind:
        changes["type"] = {"before": old_type, "after": kind}
    return {**object_identity(obj), "changes": changes}


def update_material(context, args):
    mat = datablock("materials", args["name"], editable=True)
    tree = mat.node_tree if mat.use_nodes else None
    node = next((node for node in tree.nodes if node.type == "BSDF_PRINCIPLED"), None) if tree else None
    if node is None:
        raise ValueError("Choose a material with an existing Principled BSDF node.")
    props = {"color": ("Base Color",), "roughness": ("Roughness",), "metallic": ("Metallic",), "alpha": ("Alpha",),
             "ior": ("IOR",), "transmission": ("Transmission Weight", "Transmission"),
             "emission": ("Emission Color", "Emission"), "emission_strength": ("Emission Strength",)}
    edits, warnings = [], []
    for key, sockets in props.items():
        if key not in args:
            continue
        socket = next((node.inputs.get(name) for name in sockets if name in node.inputs), None)
        if socket is None:
            raise ValueError(f"update_material requires a Principled input for {key}.")
        if socket.is_linked:
            warnings.append(f"{socket.name} is linked. Its default value does not drive the shader.")
        value = (*args[key], 1) if key in ("color", "emission") else args[key]
        edits.append((socket, "default_value", value, key))
    if "color" in args:
        edits.append((mat, "diffuse_color", (*args["color"], 1), "viewport_color"))
    return {"name": mat.name, "changes": change_fields(edits), "warnings": warnings}


def assign_material(context, args):
    obj = get_editable_object(context.scene, args["name"])
    mat = datablock("materials", args["material"])
    index = args.get("slot", 0)
    if not obj.data or not hasattr(obj.data, "materials"):
        raise ValueError("Choose an object with material slots.")
    count = len(obj.data.materials)
    if index > count:
        raise ValueError(f"Choose an existing material slot or the next slot ({count}).")
    if index == count:
        if obj.data.users > 1 or obj.data.library:
            obj.data = obj.data.copy()
        obj.data.materials.append(mat)
        before = None
    else:
        slot = obj.material_slots[index]
        before = slot.material.name if slot.material else None
        slot.link = "OBJECT"
        slot.material = mat
    return {**object_identity(obj), "slot": index, "material": {"before": before, "after": mat.name}}


OPERATIONS = {fn.__name__: fn for fn in (list_datablocks, inspect_material, apply_transform, rename_object,
              set_object_visibility, create_empty, look_at, add_constraint, update_camera, update_light,
              update_material, assign_material)}
