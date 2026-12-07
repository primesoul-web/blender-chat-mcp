"""Animation of Blender RNA properties and existing action channels."""
import re
from math import isfinite

import bpy

from .object_tools import change_fields, datablock, page, typed_object
from .scene import get_editable_object, get_object


_IDENTIFIER = r"[A-Za-z][A-Za-z0-9_]*"
_INDEX = r'\[(?:[0-9]{1,6}|"(?:[^"\\\x00-\x1f]|\\["\\])+")\]'
_CHAIN = re.compile(rf"(?:{_IDENTIFIER}|{_INDEX})(?:\.{_IDENTIFIER}|{_INDEX})*")
_LEAF = re.compile(rf"(?:^|\.)(?P<property>{_IDENTIFIER})$|(?P<custom>{_INDEX})$")
_ROOTS = {"OBJECT": None, "LIGHT": "lights", "CAMERA": "cameras", "MATERIAL": "materials", "WORLD": "worlds"}


def animation_owner(context, args, editable, path=None):
    kind, name = args["owner"], args["name"]
    if kind == "OBJECT":
        value = (get_editable_object if editable else get_object)(context.scene, name)
    elif kind == "SHAPE_KEY":
        obj = (get_editable_object if editable else get_object)(context.scene, name)
        value = getattr(obj.data, "shape_keys", None)
        if value is None:
            raise ValueError("The named object has no shape keys.")
    else:
        obj = context.scene.objects.get(name)
        if kind in ("CAMERA", "LIGHT") and obj and obj.type == kind:
            value = typed_object(context, name, kind).data if editable else obj.data
        else:
            value = datablock(_ROOTS[kind], name, editable)
    if editable and (value.library or value.override_library):
        raise ValueError("Animation edits require local data.")
    if kind in ("MATERIAL", "WORLD") and (path is None or path.startswith(("nodes[", "node_tree.nodes["))):
        if value.node_tree is None and path:
            raise ValueError("The datablock has no node tree.")
        if value.node_tree is not None:
            value = value.node_tree
            path = path.removeprefix("node_tree.") if path is not None else None
    return value, path


def verified_path(owner, path, index):
    tokens = re.findall(rf"{_INDEX}|{_IDENTIFIER}", path)
    if not _CHAIN.fullmatch(path) or {"rna_type", "id_data", "original", "library"} & set(tokens):
        raise ValueError("Provide a local Blender RNA path such as location or a named modifier input.")
    leaf = _LEAF.search(path)
    if leaf is None:
        raise ValueError("Use the property path and pass an array component separately as index.")
    try:
        value = owner.path_resolve(path)
        name = leaf.group("property")
        if name:
            parent = owner.path_resolve(path[:leaf.start()]) if leaf.start() else owner
            prop = parent.bl_rna.properties.get(name)
            if prop is None or not prop.is_animatable or prop.is_readonly:
                raise ValueError("Choose an animatable property.")
        else:
            prop = None
            if not path.endswith('"]'):
                raise ValueError("Use index for an array component.")
        if isinstance(value, str):
            if prop is None or prop.type != "ENUM":
                raise ValueError("Choose a numeric, Boolean or enum property.")
            length = None
        elif isinstance(value, (int, float, bool)):
            length = None
        else:
            length = len(value)
            if not all(isinstance(part, (int, float, bool)) and isfinite(part) for part in value):
                raise ValueError("Choose a numeric scalar or vector property.")
        if index >= 0 and (index >= length if length is not None else index != 0):
            raise ValueError("Index is outside the property's component range.")
    except (AttributeError, TypeError) as exc:
        raise ValueError(f"Cannot keyframe {path!r}: {exc}") from exc
    return path


def action_curves(owner, editing=False):
    ad = owner.animation_data
    if ad is None or ad.action is None:
        return []
    action = ad.action
    if editing and (action.library or action.override_library):
        raise ValueError("Choose a local animation action.")
    # Blender 4.3 and older use legacy FCurves. Layered actions bind channels to an AnimData slot.
    if getattr(action, "is_action_layered", False):
        layer_list = getattr(action, "layers", None)
        slot = getattr(ad, "action_slot", None)
        if slot is None:
            return []
        curves = []
        for layer in layer_list or ():
            for strip in layer.strips:
                if not hasattr(strip, "channelbag"):
                    raise ValueError("Layered action channels require a Blender version with channelbag access.")
                bag = strip.channelbag(slot)
                if bag is not None:
                    curves.extend(bag.fcurves)
        return curves
    if hasattr(action, "fcurves"):
        return list(action.fcurves)
    raise ValueError("This Blender version does not expose the action's FCurves.")


def selected_curves(owner, path, index, editing=False):
    return [curve for curve in action_curves(owner, editing)
            if (path is None or curve.data_path == path) and (index < 0 or curve.array_index == index)]


def inspect_animation(context, args):
    owner, path = animation_owner(context, args, False, args.get("path"))
    curves = selected_curves(owner, path, args.get("index", -1))
    items, next_offset = page(curves, args, 12)
    key_offset, key_limit = args.get("key_offset", 0), args.get("key_limit", 24)
    return {"name": args["name"], "total_curves": len(curves), "next_offset": next_offset,
            "curves": [{"path": curve.data_path, "index": curve.array_index, "total_keys": len(curve.keyframe_points),
                        "next_key_offset": key_offset + key_limit
                                           if key_offset + key_limit < len(curve.keyframe_points) else None,
                        "keys": [{"frame": float(k.co.x), "value": float(k.co.y),
                                  "interpolation": k.interpolation, "easing": k.easing}
                                 for k in curve.keyframe_points[key_offset:key_offset + key_limit]]}
                       for curve in items]}


def set_frame_range(context, args):
    scene = context.scene
    start, end = args.get("start", scene.frame_start), args.get("end", scene.frame_end)
    props = scene.bl_rna.properties
    if start > end or not props["frame_start"].hard_min <= start <= props["frame_start"].hard_max or not (
            props["frame_end"].hard_min <= end <= props["frame_end"].hard_max):
        raise ValueError("Choose an ordered frame range within Blender's limits.")
    edits = []
    for key in (("end", "start") if start > scene.frame_end else ("start", "end")):
        if key in args:
            edits.append((scene, "frame_" + key, args[key], key))
    if "fps" in args:
        edits.extend([(scene.render, "fps", args["fps"], "fps"), (scene.render, "fps_base", 1.0, "fps_base")])
    return {"changes": change_fields(edits)}


def keyframe_property(context, args):
    owner, path = animation_owner(context, args, True, args["path"])
    index = args.get("index", -1)
    verified_path(owner, path, index)
    try:
        if not owner.keyframe_insert(data_path=path, index=index, frame=args["frame"], group=args.get("group", "")):
            raise ValueError("Blender did not insert a keyframe for this property.")
    except (TypeError, RuntimeError) as exc:
        raise ValueError(f"Cannot keyframe {path!r}: {exc}") from exc
    return {"name": args["name"], "path": path, "index": index, "frame": args["frame"]}


def matching_keys(context, args):
    start, end = args.get("start", -100000), args.get("end", 100000)
    if start > end:
        raise ValueError("Choose an ordered frame range.")
    owner, path = animation_owner(context, args, True, args.get("path"))
    keys = [(curve, point) for curve in selected_curves(owner, path, args.get("index", -1), True)
            for point in curve.keyframe_points if start <= point.co.x <= end]
    if not keys:
        raise ValueError("No matching keyframes.")
    return keys


def set_interpolation(context, args):
    keys = matching_keys(context, args)
    prior = sorted({key.interpolation for _, key in keys})
    prior_easing = sorted({key.easing for _, key in keys})
    for _, key in keys:
        key.interpolation = args["interpolation"]
        if "easing" in args:
            key.easing = args["easing"]
    for curve in {curve for curve, _ in keys}:
        curve.update()
    result = {"name": args["name"], "keys": len(keys),
              "interpolation": {"before": prior, "after": args["interpolation"]}}
    if "easing" in args:
        result["easing"] = {"before": prior_easing, "after": args["easing"]}
    return result


def delete_keyframes(context, args):
    keys = matching_keys(context, args)
    # Removing a key can relocate the RNA array, so keep integer indices rather than key pointers.
    curves = {curve for curve, _ in keys}
    start, end = args["start"], args["end"]
    for curve in curves:
        points = curve.keyframe_points
        for index in range(len(points) - 1, -1, -1):
            if start <= points[index].co.x <= end:
                points.remove(points[index], fast=True)
        curve.update()
    return {"name": args["name"], "curves": len(curves), "deleted": len(keys)}


OPERATIONS = {fn.__name__: fn for fn in (inspect_animation, set_frame_range, keyframe_property,
                                       set_interpolation, delete_keyframes)}
