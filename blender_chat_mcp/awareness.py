"""Scene queries, small snapshots, and a state fingerprint for undo."""
from array import array
import hashlib
import math
import time
import uuid
from collections import OrderedDict

import bpy
from mathutils import Vector

from .scene import get_object
from .transactions import bounded_page, serialized

SNAPSHOTS = OrderedDict()
BLOCKS = ("materials", "lights", "cameras", "collections", "images", "node_groups")
SCAN_CAP = 10000


def clear_snapshots():
    SNAPSHOTS.clear()


def _visible(context, obj):
    return obj.name in context.view_layer.objects and obj.visible_get(view_layer=context.view_layer)


def get_selection(context, args):
    active = context.view_layer.objects.active
    selected = sorted(obj.name for obj in context.selected_objects)
    return {**bounded_page(selected, args, "selected", 100),
            "active": active.name if active else None, "mode": context.mode}


def set_selection(context, args):
    mode = args.get("mode", "REPLACE")
    names = args.get("names", [])
    active_name = args.get("active")
    if mode == "CLEAR" and (names or active_name):
        raise ValueError("CLEAR takes no names or active object.")
    if mode in ("ADD", "REMOVE") and not names and not active_name:
        raise ValueError(f"{mode} needs names or active.")
    layer = context.view_layer
    old = get_selection(context, {"limit": 100})
    original = {obj.name for obj in context.selected_objects}
    members = set(names)
    if mode == "ADD":
        desired = original | members
    elif mode == "REMOVE":
        desired = original - members
    else:
        desired = members
    if active_name:
        if mode == "REMOVE" and active_name in members:
            raise ValueError("The active object cannot also be removed.")
        desired.add(active_name)
    for name in members | ({active_name} if active_name else set()):
        obj = get_object(context.scene, name)
        if name not in layer.objects or (name in desired and (obj.hide_select or not _visible(context, obj))):
            raise ValueError(f"{name} is outside this view layer, hidden, or unselectable.")
    for name in original ^ desired:
        layer.objects[name].select_set(name in desired, view_layer=layer)
    # A layer collection can make an otherwise visible object unselectable.
    if {obj.name for obj in layer.objects if obj.select_get(view_layer=layer)} != desired:
        for name in original ^ desired:
            layer.objects[name].select_set(name in original, view_layer=layer)
        raise ValueError("The view layer prevents one or more requested selections.")
    active = active_name or (old["active"] if old["active"] in desired else min(desired, default=None))
    layer.objects.active = layer.objects.get(active) if active else None
    return {"before": old, "after": get_selection(context, {"limit": 100})}


def scene_tree(context, args):
    root = context.scene.collection
    if "root" in args and args["root"] != root.name:
        pending = [root]
        while pending:
            candidate = pending.pop()
            if candidate.name == args["root"]:
                root = candidate
                break
            pending.extend(candidate.children)
        else:
            raise ValueError("Root collection is absent from the active scene.")
    max_depth = args.get("max_depth", 8)
    max_items = args.get("max_items", 1000)
    lines, todo = [], [(root, 0, None, True)]
    while todo and len(lines) < max_items:
        item, depth, collection, is_collection = todo.pop()
        if is_collection:
            lines.append({"kind": "COLLECTION", "name": item.name, "depth": depth, "collection": collection,
                          "hide_viewport": item.hide_viewport, "hide_render": item.hide_render})
            if depth < max_depth:
                todo.extend((c, depth + 1, item.name, True) for c in reversed(sorted(item.children, key=lambda c: c.name)))
                todo.extend((o, depth + 1, item.name, False) for o in reversed(sorted(item.objects, key=lambda o: o.name)))
        else:
            lines.append({"kind": item.type, "name": item.name, "depth": depth, "collection": collection,
                          "parent": item.parent.name if item.parent else None, "visible": _visible(context, item),
                          "hide_render": item.hide_render})
    if args.get("format", "TEXT") == "JSON":
        result = bounded_page(lines, args, default=60)
    else:
        display = []
        for line in lines:
            suffix = ""
            if line.get("parent"):
                suffix += f" parent={line['parent']}"
            if line.get("visible") is False or line.get("hide_viewport"):
                suffix += " hidden"
            if line["hide_render"]:
                suffix += " render-hidden"
            display.append(f"{'  ' * line['depth']}{line['name']} [{line['kind']}]{suffix}")
        result = bounded_page(display, args, default=60)
        result["outline"] = "\n".join(result.pop("items"))
    return {**result, "root": root.name, "item_cap_reached": bool(todo)}


def find_objects(context, args):
    origin = Vector(args["near_point"]) if "near_point" in args else None
    if origin is None and ("radius" in args or args.get("sort") == "DISTANCE"):
        raise ValueError("Supply near_point for radius filtering or distance sorting.")
    filters = (("collection", bpy.data.collections), ("material", bpy.data.materials), ("parent", context.scene.objects))
    for name, database in filters:
        if name in args and database.get(args[name]) is None:
            if name != "collection" or args[name] != context.scene.collection.name:
                raise ValueError(f"Unknown {name}: {args[name]}.")
    types = {value.upper() for value in args.get("types", [])}
    valid_types = {item.identifier for item in bpy.types.Object.bl_rna.properties["type"].enum_items}
    if types - valid_types:
        raise ValueError(f"Unknown object type(s): {', '.join(sorted(types - valid_types))}.")
    if "modifier_type" in args:
        modifier_types = bpy.types.Modifier.bl_rna.properties["type"].enum_items
        if args["modifier_type"].upper() not in modifier_types:
            raise ValueError("Unknown modifier_type.")
    needle = args.get("name_contains", "").casefold()
    layer = context.view_layer
    matches = []
    deadline = time.monotonic() + 4
    for obj in context.scene.objects:
        if time.monotonic() > deadline:
            raise ValueError("This scene is too large for the object query budget. Narrow the active scene.")
        if types and obj.type not in types or needle not in obj.name.casefold():
            continue
        if "parent" in args and (obj.parent is None or obj.parent.name != args["parent"]):
            continue
        if "collection" in args and args["collection"] not in obj.users_collection:
            continue
        if "material" in args and not any(slot.material and slot.material.name == args["material"] for slot in obj.material_slots):
            continue
        if "modifier_type" in args and not any(mod.type == args["modifier_type"].upper() for mod in obj.modifiers):
            continue
        if args.get("selected_only") and (obj.name not in layer.objects or not obj.select_get(view_layer=layer)):
            continue
        if args.get("visible_only") and not _visible(context, obj):
            continue
        distance = (obj.matrix_world.translation - origin).length if origin is not None else None
        if distance is not None and distance > args.get("radius", math.inf):
            continue
        matches.append({"name": obj.name, "type": obj.type,
                        **({"distance": round(distance, 6)} if distance is not None else {})})
    matches.sort(key=lambda row: (row["distance"], row["name"]) if args.get("sort") == "DISTANCE" else row["name"])
    return bounded_page(matches, args, "objects", 50)


def _identity(obj, snapshot=False):
    if hasattr(obj, "session_uid"):
        return str(obj.session_uid)
    # Blender 3.x exposes the live pointer. Clear snapshots whenever native undo can replace IDs.
    return str(obj.as_pointer()) if snapshot else obj.name_full


def _matrix(matrix, digits):
    return [round(float(value), digits) for row in matrix for value in row]


def _modifier_state(modifier):
    settings = {}
    for prop in modifier.bl_rna.properties:
        key = prop.identifier
        if (prop.is_readonly or key in {"name", "show_expanded", "show_render", "show_viewport"}
                or prop.subtype in {"FILE_PATH", "DIR_PATH", "FILE_NAME"}
                or prop.type == "COLLECTION"):
            continue
        try:
            value = modifier.path_resolve(key)
            if prop.type != "POINTER" or isinstance(value, bpy.types.ID) or value is None:
                plain = _fingerprint_value(value)
                if len(serialized(plain)) < 300:
                    settings[key] = plain
        except (ValueError, RuntimeError, TypeError, AttributeError):
            continue
    return [modifier.name, modifier.type, modifier.show_viewport, modifier.show_render, settings]


def _object_state(context, obj, modifier_details=False):
    data = obj.data
    geometry = None
    if obj.type == "MESH":
        geometry = [len(data.vertices), len(data.edges), len(data.polygons)]
    elif obj.type in {"CURVE", "SURFACE", "FONT"} and hasattr(data, "splines"):
        geometry = [len(data.splines)]
    elif obj.type == "ARMATURE":
        geometry = [len(data.bones)]
    in_layer = obj.name in context.view_layer.objects
    return {
        "name": obj.name, "type": obj.type, "world": _matrix(obj.matrix_world, 6),
        "parent": obj.parent.name if obj.parent else None,
        "collections": sorted(c.name for c in obj.users_collection),
        "hidden": [obj.hide_get(view_layer=context.view_layer) if in_layer else None,
                   obj.hide_viewport, obj.hide_render, obj.hide_select],
        "data": data.name if data else None,
        "materials": [slot.material.name if slot.material else None for slot in obj.material_slots],
        "modifiers": [_modifier_state(mod) if modifier_details else
                      [mod.name, mod.type, mod.show_viewport, mod.show_render] for mod in obj.modifiers],
        "geometry": geometry,
    }


def _snapshot(context, detailed=False):
    scene = context.scene
    databases = {name: getattr(bpy.data, name) for name in BLOCKS}
    if len(scene.objects) + sum(map(len, databases.values())) > SCAN_CAP:
        raise ValueError(f"Scene diff supports at most {SCAN_CAP} objects and listed datablocks.")
    deadline = time.monotonic() + (4 if detailed else .75)
    objects = {}
    for obj in scene.objects:
        if time.monotonic() > deadline:
            raise ValueError("Scene snapshot exceeded the time budget.")
        objects[_identity(obj, True)] = _object_state(context, obj, detailed)
    return {"scene": _identity(scene, True),
            "objects": objects,
            "datablocks": {kind: {_identity(block, True): block.name for block in database}
                           for kind, database in databases.items()}}


def scene_diff(context, args):
    since = args.get("since")
    snapshot = args.get("snapshot")
    if snapshot and not since:
        raise ValueError("snapshot requires since.")
    if any(token not in SNAPSHOTS for token in (since, snapshot) if token):
        raise ValueError("Snapshot token expired or is unknown. Take a new scene_diff snapshot.")
    after = SNAPSHOTS[snapshot] if snapshot else _snapshot(context, detailed=True)
    before = SNAPSHOTS.get(since, after)
    if before["scene"] != after["scene"] or after["scene"] != _identity(context.scene, True):
        raise ValueError("Snapshot belongs to a different scene.")
    changes = []
    old, new = before["objects"], after["objects"]
    for key in old.keys() | new.keys():
        if key not in old:
            changes.append({"change": "ADDED", "kind": "objects", "name": new[key]["name"]})
        elif key not in new:
            changes.append({"change": "REMOVED", "kind": "objects", "name": old[key]["name"]})
        elif new[key] != old[key]:
            fields = {field: {"before": value, "after": new[key][field]}
                      for field, value in old[key].items() if value != new[key][field]}
            changes.append({"change": "RENAMED" if "name" in fields else "CHANGED",
                            "kind": "objects", "name": new[key]["name"], "fields": fields})
    for kind in BLOCKS:
        old, new = before["datablocks"][kind], after["datablocks"][kind]
        for key in old.keys() | new.keys():
            if key not in old:
                changes.append({"change": "ADDED", "kind": kind, "name": new[key]})
            elif key not in new:
                changes.append({"change": "REMOVED", "kind": kind, "name": old[key]})
            elif old[key] != new[key]:
                changes.append({"change": "RENAMED", "kind": kind, "before": old[key], "name": new[key]})
    changes.sort(key=lambda item: (item["kind"], item["name"], item["change"]))
    if not snapshot:
        snapshot = uuid.uuid4().hex
        SNAPSHOTS[snapshot] = after
        if len(SNAPSHOTS) > 5:
            SNAPSHOTS.popitem(last=False)
    return {"snapshot": snapshot, "since": since, **bounded_page(changes, args, "changes", 50)}


def _fingerprint_value(value):
    if isinstance(value, bpy.types.ID):
        return value.name_full
    if isinstance(value, (str, bool, int)) or value is None:
        return value
    if isinstance(value, float):
        return round(value, 9) if math.isfinite(value) else str(value)
    if hasattr(value, "items") and type(value).__name__ == "IDPropertyGroup":
        return {key: _fingerprint_value(item) for key, item in sorted(value.items())}
    if isinstance(value, (list, tuple, set)) or type(value).__name__ in {"Vector", "Color", "Quaternion", "Euler", "bpy_prop_array", "IDPropertyArray"}:
        values = sorted(value) if isinstance(value, set) else value
        return [_fingerprint_value(element) for element in values]
    return type(value).__name__


def _settings(owner):
    properties = owner.bl_rna.properties
    fields = {}
    for prop in properties:
        name = prop.identifier
        if name in {"name", "name_full", "users", "is_updated", "rna_type", "session_uid", "is_runtime_data",
                    # Blender toggles use_extra_user as it remaps IDs during undo.
                    "is_evaluated", "is_editable", "tag", "use_extra_user", "is_embedded_data", "is_library_indirect",
                    "is_missing", "is_grease_pencil", "is_active", "active_texture_index", "denoiser"}:
            continue
        if prop.is_readonly or prop.type in {"COLLECTION", "POINTER"}:
            continue
        try:
            fields[name] = _fingerprint_value(owner.path_resolve(name))
        except (ValueError, TypeError, RuntimeError, AttributeError):
            continue
    if hasattr(owner, "items"):
        try:
            fields["custom"] = {name: _fingerprint_value(value) for name, value in sorted(owner.items())
                                if name not in properties}
        except TypeError:
            pass
    return fields


def _scene_signature(context):
    """Return a digest, or None if a complete bounded pass was not possible."""
    scene = context.scene
    try:
        snapshot = _snapshot(context)
    except ValueError:
        return None
    deadline = time.monotonic() + 0.75
    digest = hashlib.sha256()
    def add(value):
        digest.update(serialized(value).encode("ascii"))
        digest.update(b"\0")

    add([scene.name, context.view_layer.name, scene.frame_current,
         scene.camera.name if scene.camera else None, scene.world.name if scene.world else None,
         _settings(scene), _settings(scene.render), _settings(scene.render.image_settings),
         _settings(scene.view_settings), _settings(scene.unit_settings)])
    if hasattr(scene, "cycles"):
        add(_settings(scene.cycles))
    if scene.rigidbody_world:
        world = scene.rigidbody_world
        add([_settings(world), _settings(world.point_cache),
             world.point_cache.is_baked, world.collection.name if world.collection else None])

    layer = context.view_layer
    active = layer.objects.active
    add([active.name if active else None, sorted(o.name for o in context.selected_objects)])
    meshes = {}
    for obj in sorted(scene.objects, key=lambda o: o.name):
        if time.monotonic() > deadline:
            return None
        add([snapshot["objects"][_identity(obj, True)], _matrix(obj.matrix_basis, 9), _settings(obj)])
        for modifier in obj.modifiers:
            add(_settings(modifier))
            for prop in modifier.bl_rna.properties:
                if prop.type == "POINTER" and not prop.is_readonly:
                    value = getattr(modifier, prop.identifier, None)
                    if isinstance(value, bpy.types.ID):
                        add([prop.identifier, value.name_full])
        if obj.rigid_body:
            add(_settings(obj.rigid_body))
        anim = obj.animation_data
        if anim:
            from .animation import action_curves
            curves = action_curves(obj)
            if sum(len(curve.keyframe_points) for curve in curves) > 10000:
                return None
            add([anim.action.name if anim.action else None,
                 [[curve.data_path, curve.array_index, [[list(key.co), key.interpolation]
                    for key in curve.keyframe_points]] for curve in curves],
                 [[curve.data_path, curve.array_index, curve.driver.expression] for curve in anim.drivers]])
        for constraint in obj.constraints:
            add([constraint.name, constraint.type, _settings(constraint),
                 constraint.target.name if getattr(constraint, "target", None) else None])
        if obj.type == "MESH":
            meshes[obj.data.name] = obj.data
        elif obj.data:
            add(_settings(obj.data))
    total_vertices = sum(len(mesh.vertices) for mesh in meshes.values())
    total_elements = sum(len(mesh.edges) + len(mesh.loops) for mesh in meshes.values())
    if total_vertices > 750000 or total_elements > 3000000:
        return None
    for mesh in meshes.values():
        if time.monotonic() > deadline:
            return None
        # Detect same-count manual mesh edits without iterating Python RNA elements.
        for items, key, code, width in ((mesh.vertices, "co", "f", 3),
                                        (mesh.edges, "vertices", "i", 2),
                                        (mesh.loops, "vertex_index", "i", 1),
                                        (mesh.polygons, "material_index", "i", 1),
                                        (mesh.polygons, "use_smooth", "b", 1)):
            buffer = array(code, [0]) * (len(items) * width)
            items.foreach_get(key, buffer)
            digest.update(buffer.tobytes())
        if hasattr(mesh, "attributes"):
            for name in ("sharp_edge", ".uv_seam", "crease_edge", "bevel_weight_edge"):
                attr = mesh.attributes.get(name)
                if attr and attr.domain == "EDGE" and attr.data_type in {"BOOLEAN", "FLOAT"}:
                    buffer = array("b" if attr.data_type == "BOOLEAN" else "f", [0]) * len(attr.data)
                    attr.data.foreach_get("value", buffer)
                    add(name)
                    digest.update(buffer.tobytes())
        if mesh.shape_keys:
            keys = mesh.shape_keys.key_blocks
            if sum(len(key.data) for key in keys) > 750000:
                return None
            for key in keys:
                buffer = array("f", [0]) * (len(key.data) * 3)
                key.data.foreach_get("co", buffer)
                add([key.name, key.relative_key.name if key.relative_key else None, _settings(key)])
                digest.update(buffer.tobytes())
    for kind in BLOCKS:
        add([kind, sorted(snapshot["datablocks"][kind].values())])
    node_trees = list(bpy.data.node_groups)
    for block in (*bpy.data.materials, *bpy.data.worlds, *bpy.data.lights, *bpy.data.cameras, *bpy.data.collections, *bpy.data.images):
        if time.monotonic() > deadline:
            return None
        add([block.name, _settings(block)])
        if getattr(block, "node_tree", None):
            node_trees.append(block.node_tree)
    for tree in node_trees:
        if time.monotonic() > deadline or len(tree.nodes) > 1000 or len(tree.links) > 5000:
            return None
        # Avoid UI-only node selection flags in the fingerprint.
        add([tree.name, [[n.name, n.bl_idname, n.mute, [[s.identifier, _fingerprint_value(getattr(s, "default_value", None))]
              for s in n.inputs]] for n in tree.nodes],
             [[link.from_node.name, link.from_socket.identifier, link.to_node.name, link.to_socket.identifier]
              for link in tree.links]])
    notes = bpy.data.texts.get("Chat MCP Notes")
    if notes:
        add(notes.as_string())
    return digest.hexdigest() if time.monotonic() <= deadline else None


def scene_signature(context):
    try:
        return _scene_signature(context)
    except (ValueError, RuntimeError, TypeError, AttributeError, ReferenceError, OverflowError):
        # Lack of a comparable state must never prevent a legacy edit or authorize an undo.
        return None


OPERATIONS = {fn.__name__: fn for fn in (get_selection, set_selection, scene_tree, find_objects, scene_diff)}
