"""Bounded RNA paths and property editing with permission checks at dispatch."""
import json
import re

import bpy

from .animation import action_curves
from .scene import get_object
from .transactions import bounded_page, load_json, serialized

IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z_0-9]*")
INDEX = re.compile(r'\[(?:"(?:[^"\\\x00-\x1f]|\\["\\])*"|[0-9]{1,7})\]')
DENY = {"animation_data", "drivers", "driver", "rna_type", "bl_rna", "original", "id_data",
        "text", "texts", "filepath", "file_path", "directory", "filename", "file_name",
        "use_module", "script", "script_node", "script_path", "expression", "python_expression",
         "use_scripts", "is_script", "autoexec", "preferences", "blend_data",
        "bytecode", "bytecode_hash", "use_disk_cache", "use_external"}
FILE_SUBTYPES = {"FILE_PATH", "DIR_PATH", "FILE_NAME"}
DATABASES = {"MATERIAL": "materials", "WORLD": "worlds", "COLLECTION": "collections", "IMAGE": "images"}
POINTER_DATA = ("objects", "meshes", "materials", "worlds", "collections", "images", "lights", "cameras",
                "curves", "armatures", "lattices", "node_groups", "textures", "sounds", "fonts", "actions",
                "scenes", "grease_pencils", "pointclouds", "volumes", "hair_curves", "metaballs",
                "movieclips", "speakers", "cache_files", "masks", "particles", "shape_keys")


def _denied(key):
    name = key.casefold()
    return (name.startswith("_") or name in DENY or "library" in name or "override" in name
            or name.startswith("bl_") or name.startswith("driver"))


def _unsafe_struct(value):
    return isinstance(value, bpy.types.Text) or (
        hasattr(value, "bl_rna") and any(word in value.bl_rna.identifier.casefold() for word in ("script", "python"))
    )


def _allowed(prop):
    return (not _denied(prop.identifier) and prop.subtype not in FILE_SUBTYPES
            and not (prop.type in {"POINTER", "COLLECTION"}
                     and prop.fixed_type and prop.fixed_type.identifier == "Text"))


def _editable(owner):
    if isinstance(owner, bpy.types.ID):
        block = owner
    else:
        block = getattr(owner, "id_data", None)
    return (block is None or (getattr(block, "is_editable", True)
                              and not (block.library or block.override_library)))


def _owner(context, args):
    kind, name, sub = args["owner"], args.get("name"), args.get("sub_name")
    if sub and kind not in {"MODIFIER", "CONSTRAINT"}:
        raise ValueError("sub_name is only supported for MODIFIER and CONSTRAINT.")
    if kind == "SCENE":
        obj = context.scene if name is None or name == context.scene.name else None
    elif kind == "WORLD" and name is None:
        obj = context.scene.world
    elif kind in DATABASES:
        obj = getattr(bpy.data, DATABASES[kind]).get(name) if name else None
        if kind == "COLLECTION" and name == context.scene.collection.name:
            obj = context.scene.collection
    else:
        if name is None:
            raise ValueError(f"name is required for {kind}.")
        obj = get_object(context.scene, name)
        if kind == "OBJECT_DATA":
            obj = obj.data
        elif kind in {"MODIFIER", "CONSTRAINT"}:
            if sub is None:
                raise ValueError(f"sub_name is required for {kind}.")
            obj = (obj.modifiers if kind == "MODIFIER" else obj.constraints).get(sub)
    if obj is None or isinstance(obj, bpy.types.Text):
        raise ValueError(f"No available {kind} RNA owner matches the request.")
    return obj


def _tokens(path):
    pos, tokens = 0, []
    while pos < len(path):
        if pos and path[pos] == ".":
            pos += 1
            match = IDENTIFIER.match(path, pos)
        elif path[pos] == "[":
            match = INDEX.match(path, pos)
        elif not pos:
            match = IDENTIFIER.match(path, pos)
        else:
            match = None
        if not match or len(tokens) >= 12:
            raise ValueError("Invalid RNA path. Use identifiers, exact bracketed names, or integer indices.")
        token = match[0]
        bracket = token.startswith("[")
        key = json.loads(token[1:-1]) if bracket else token
        if isinstance(key, str) and _denied(key):
            raise ValueError("This RNA path is denied.")
        tokens.append((key, token, bracket))
        pos = match.end()
    return tokens


def _resolve(owner, path, editing=False, describe=False):
    tokens = _tokens(path)
    current, prefix, previous = owner, "", None
    for index, (key, token, bracket) in enumerate(tokens):
        final = index == len(tokens) - 1
        if editing and hasattr(current, "bl_rna") and not _editable(current):
            raise ValueError("The RNA owner is linked, overridden or read-only.")
        if bracket:
            if previous is not None and previous.type == "COLLECTION":
                prop = None
            elif final and isinstance(key, str) and hasattr(current, "bl_rna") and not describe:
                # Custom properties are only terminal keys. They can never be traversal roots.
                return current, key, None, prefix + token
            else:
                raise ValueError("Numeric and keyed indices require an RNA collection; custom keys must terminate the path.")
        else:
            if not hasattr(current, "bl_rna"):
                raise ValueError("Resolve the RNA collection item by name or index first.")
            prop = current.bl_rna.properties.get(key)
            if prop is None:
                raise ValueError(f"RNA property {key} is unavailable in this Blender version.")
            if not _allowed(prop):
                raise ValueError("This RNA property is denied, including file paths and Text datablocks.")
            if final and not describe:
                return current, key, prop, prefix + ("." if prefix else "") + token
            if prop.type not in {"POINTER", "COLLECTION"}:
                raise ValueError("Only RNA structs and collection entries can be traversed.")
        prefix += ("" if bracket or not prefix else ".") + token
        try:
            current = owner.path_resolve(prefix)
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError(f"Blender could not resolve {prefix}.") from exc
        if current is None or _unsafe_struct(current):
            raise ValueError(f"RNA struct {prefix} is unavailable or denied.")
        previous = prop
    if not hasattr(current, "bl_rna"):
        raise ValueError("Choose a specific RNA struct rather than a collection.")
    return current


def _plain(value):
    if isinstance(value, bpy.types.Text):
        raise ValueError("Text datablocks are denied.")
    if isinstance(value, bpy.types.ID):
        return value.name
    if value is None or isinstance(value, (str, int, float, bool)):
        if type(value) is float and not -1e100 <= value <= 1e100:
            return str(value)
        if isinstance(value, str) and len(value) > 4000:
            raise ValueError("RNA string exceeds the response limit.")
        return value
    if isinstance(value, set):
        return sorted(value)
    if hasattr(value, "bl_rna") or hasattr(value, "keys"):
        raise ValueError("Choose a scalar or array RNA path; use list_properties to inspect a struct.")
    try:
        if len(value) > 256:
            raise ValueError("RNA array exceeds the response limit.")
        return [_plain(item) for item in value]
    except TypeError as exc:
        raise ValueError("RNA value cannot be represented as JSON.") from exc


def _read(owner, current, key, prop, path, default=False):
    if prop is not None and prop.type == "COLLECTION":
        raise ValueError("Choose an RNA collection entry or use list_properties.")
    try:
        return _plain(owner.path_resolve(path))
    except ValueError:
        if default and prop is None and key not in current:
            return None
        raise


def _pointer_type(prop):
    fixed = prop.fixed_type
    cls = getattr(bpy.types, fixed.identifier, None) if fixed else None
    return cls if isinstance(cls, type) and issubclass(cls, bpy.types.ID) and not issubclass(cls, bpy.types.Text) else None


def _property_writable(current, key, prop):
    return (_editable(current) and not prop.is_readonly and not current.is_property_readonly(key)
            and prop.type != "COLLECTION" and (prop.type != "POINTER" or _pointer_type(prop)))


def list_properties(context, args):
    owner = _owner(context, args)
    current = _resolve(owner, args["path"], describe=True) if "path" in args else owner
    needle = args.get("name_contains", "").casefold()
    entries = []
    for prop in current.bl_rna.properties:
        key = prop.identifier
        if needle not in key.casefold() or not _allowed(prop):
            continue
        row = {"identifier": key, "type": prop.type, "subtype": prop.subtype,
               "array_length": getattr(prop, "array_length", 0),
               "editable": bool(_property_writable(current, key, prop)), "description": prop.description[:80]}
        if prop.type in {"INT", "FLOAT"}:
            row.update(min=prop.hard_min, max=prop.hard_max)
        if prop.type == "ENUM":
            row["enum_items"] = [item.identifier for item in prop.enum_items][:200]
        if not row["array_length"] and prop.type not in {"COLLECTION", "POINTER"}:
            try:
                row["value"] = _plain(current.path_resolve(key))
            except (ValueError, TypeError, RuntimeError):
                pass
        entries.append(row)
    try:
        keys = current.keys()
    except (AttributeError, TypeError):
        keys = []
    for key in keys:
        if needle in key.casefold() and not _denied(key):
            path = f'[{json.dumps(key, ensure_ascii=False)}]'
            try:
                value = _plain(current.path_resolve(path))
            except (ValueError, TypeError):
                continue
            entries.append({"identifier": path, "type": "CUSTOM", "subtype": "NONE",
                            "array_length": len(value) if isinstance(value, list) else 0,
                            "editable": _editable(current), "description": "Custom property",
                            **({"value": value} if not isinstance(value, list) else {})})
    return bounded_page(entries, args, "properties", 40)


def get_property(context, args):
    owner = _owner(context, args)
    current, key, prop, path = _resolve(owner, args["path"])
    value = _read(owner, current, key, prop, path)
    if len(serialized(value)) > 27000:
        raise ValueError("RNA value exceeds the response limit.")
    return {"path": path, "value": value}


def _numeric(prop, value):
    choices = (int,) if prop.type == "INT" else (float, int)
    if type(value) not in choices or not prop.hard_min <= value <= prop.hard_max:
        raise ValueError(f"{prop.identifier} accepts {prop.type} values from {prop.hard_min} to {prop.hard_max}.")


def _convert(prop, value):
    if prop.type == "POINTER":
        cls = _pointer_type(prop)
        if cls is None or value is not None and not isinstance(value, str):
            raise ValueError("ID pointers need an exact compatible datablock name or null.")
        if value is None:
            return None
        matches = []
        for database in POINTER_DATA:
            blocks = getattr(bpy.data, database, None)
            block = blocks.get(value) if blocks is not None else None
            if block is not None and isinstance(block, cls):
                matches.append(block)
        if len(matches) != 1:
            raise ValueError(f"Expected one {cls.__name__} named {value}.")
        return matches[0]
    if prop.type in {"FLOAT", "INT", "BOOLEAN"}:
        size = getattr(prop, "array_length", 0)
        values = value if size else [value]
        if size and (not isinstance(values, list) or len(values) != size):
            raise ValueError(f"{prop.identifier} needs an array of {size} values.")
        for item in values:
            if prop.type == "BOOLEAN":
                if type(item) is not bool:
                    raise ValueError(f"{prop.identifier} accepts boolean values.")
            else:
                _numeric(prop, item)
        return value
    if prop.type == "STRING":
        bound = min(4000, getattr(prop, "length_max", 0) or 4000)
        if not isinstance(value, str) or len(value) > bound or "\0" in value:
            raise ValueError(f"{prop.identifier} accepts text up to {bound} characters.")
        return value
    if prop.type == "ENUM":
        allowed = {item.identifier for item in prop.enum_items if item.identifier}
        if prop.is_enum_flag:
            if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
                raise ValueError("Enum flags require an array of item identifiers.")
            value = set(value)
            keys = value
        else:
            if not isinstance(value, str):
                raise ValueError("An enum requires an item identifier.")
            keys = {value}
        if allowed and keys - allowed:
            raise ValueError("Allowed enum items: " + ", ".join(sorted(allowed))[:1000])
        return value
    raise ValueError(f"Unsupported RNA property type {prop.type}.")


def _custom(value):
    if type(value) in (bool, str, int, float):
        values = [value]
    elif isinstance(value, list) and 1 <= len(value) <= 256 and all(type(item) in (int, float) for item in value):
        values = value
    else:
        raise ValueError("Custom properties accept a scalar or 1–256 numeric values.")
    for item in values:
        if type(item) is int and not -(2 ** 31) <= item < 2 ** 31:
            raise ValueError("Custom integers must fit in a signed 32-bit integer.")
        if isinstance(item, str) and (len(item) > 4000 or "\0" in item):
            raise ValueError("Custom text must contain at most 4,000 characters and no NUL.")
    return value


def _animated(current, key, prop):
    block = current if isinstance(current, bpy.types.ID) else current.id_data
    anim = getattr(block, "animation_data", None)
    if anim is None:
        return False
    try:
        base = "" if current == block else current.path_from_id()
        path = (base + (f'[{json.dumps(key, ensure_ascii=False)}]' if prop is None
                        else ("." if base else "") + key))
        return any(curve.data_path == path for curve in (*anim.drivers, *action_curves(block))) or bool(anim.nla_tracks)
    except (ValueError, RuntimeError, TypeError):
        return bool(anim.action or anim.nla_tracks)


def set_property(context, args):
    owner = _owner(context, args)
    current, key, prop, path = _resolve(owner, args["path"], editing=True)
    if not _editable(current) or (prop is not None and not _property_writable(current, key, prop)):
        raise ValueError("RNA property is read-only.")
    if prop is None and len(key) > 63:
        raise ValueError("Custom property names must be at most 63 characters.")
    before = _read(owner, current, key, prop, path, default=True)
    value = load_json(args["value_json"], 2000)
    animated = _animated(current, key, prop)
    try:
        if prop is None:
            current[key] = _custom(value)
        else:
            converted = _convert(prop, value)
            if prop.type == "POINTER" and isinstance(current, bpy.types.Object) and key == "data":
                previous_data = current.data
                if previous_data is None or converted is None or type(converted) is not type(previous_data):
                    raise ValueError("Object data requires an existing datablock of the same data type.")
            if prop.type == "POINTER" and isinstance(converted, bpy.types.Object):
                if isinstance(current, bpy.types.Scene) and key == "camera" and converted.type != "CAMERA":
                    raise ValueError("Scene camera needs a Camera object.")
                if isinstance(current, bpy.types.Object) and key == "parent":
                    parent = converted
                    while parent:
                        if parent == current:
                            raise ValueError("The requested parent would form a cycle.")
                        parent = parent.parent
            setattr(current, key, converted)
        after = _read(owner, current, key, prop, path)
    except (TypeError, RuntimeError, AttributeError, OverflowError) as exc:
        raise ValueError(f"Blender rejected {path}: {exc}") from exc
    return {"path": path, "before": before, "after": after,
            **({"warnings": ["This property is animated or driven. Frame evaluation may overwrite the change."]} if animated else {})}


OPERATIONS = {fn.__name__: fn for fn in (list_properties, get_property, set_property)}
