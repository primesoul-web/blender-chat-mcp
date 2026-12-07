"""File operations with isolated export destinations."""
import base64
import json
import mimetypes
import os
import shutil
import struct
from contextlib import ExitStack, contextmanager
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory, mkstemp
from urllib.parse import unquote, urlsplit

import bpy

from .modeling import asset_path, finished, selection
from .scene import get_object


def relative_parts(value):
    windows = PureWindowsPath(value)
    raw = value.replace("\\", "/").split("/")
    if windows.drive or windows.root or windows.is_reserved() or any(
        not part or part in (".", "..") or ":" in part or part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved()
        for part in raw
    ):
        raise ValueError("Use a relative path with ordinary names, without drives, UNC paths or parent traversal.")
    return raw


def preferences(context):
    return context.preferences.addons[__package__].preferences


def export_root(context):
    folder = preferences(context).export_folder
    if not folder:
        raise ValueError("Choose an Export Folder in the add-on preferences.")
    root = Path(bpy.path.abspath(folder)).resolve()
    if not root.is_dir():
        raise ValueError("The configured Export Folder must be an existing directory.")
    return root


def export_path(context, value, extension, overwrite):
    root = export_root(context)
    target = root.joinpath(*relative_parts(value))
    if target.suffix.lower() != extension:
        raise ValueError(f"Use the {extension} file extension.")
    resolved = target.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("The resolved output must stay inside the Export Folder.")
    if target.is_symlink() or target.exists() and not target.is_file():
        raise ValueError("Choose a regular output file.")
    if not target.parent.is_dir():
        raise ValueError("Create the destination directory inside the Export Folder first.")
    if target.exists() and not overwrite:
        raise ValueError("The output already exists. Set overwrite=true to replace it.")
    return resolved


def read_asset(context, name, extensions):
    parts = relative_parts(name)
    path = asset_path(context, "/".join(parts))
    if path.suffix.lower() not in extensions or not path.is_file():
        raise ValueError("Choose an existing Asset Folder file with an extension from " + ", ".join(sorted(extensions)))
    return path


def operator(candidates, feature):
    for module, name in candidates:
        op = getattr(getattr(bpy.ops, module), name)
        try:
            return op, op.get_rna_type().properties
        except (AttributeError, KeyError, RuntimeError):
            continue
    raise ValueError(f"{feature} is unavailable. Enable the bundled {feature} importer/exporter if your build uses an add-on.")


def publish(staged, target, overwrite):
    if not staged.is_file():
        raise ValueError("Blender finished without generating the requested output.")
    if overwrite:
        os.replace(staged, target)
        return
    try:
        os.link(staged, target)
    except FileExistsError as exc:
        raise ValueError("The output already exists. Set overwrite=true to replace it.") from exc
    except OSError:
        # Some Windows volumes do not support hard links.
        try:
            with target.open("xb") as output:
                try:
                    with staged.open("rb") as source:
                        shutil.copyfileobj(source, output)
                except BaseException:
                    output.close()
                    target.unlink(missing_ok=True)
                    raise
        except FileExistsError as exc:
            raise ValueError("The output already exists. Set overwrite=true to replace it.") from exc


@contextmanager
def single_output(context, value, extension, overwrite):
    target = export_path(context, value, extension, overwrite)
    with TemporaryDirectory(prefix=".blender-chat-", dir=target.parent) as folder:
        staged = Path(folder) / target.name
        yield staged
        target = export_path(context, value, extension, overwrite)
        publish(staged, target, overwrite)


def save_blend(context, args):
    root = export_root(context)
    copy = args.get("copy", "file" in args)
    overwrite = args.get("overwrite", False)
    value = args.get("file")
    if value is None:
        if copy or not bpy.data.filepath:
            raise ValueError("Specify a relative .blend path for a copy or an unsaved project.")
        current = Path(bpy.data.filepath).absolute()
        if not current.is_relative_to(root):
            raise ValueError("The current blend file must be inside the Export Folder to save in place.")
        value = current.relative_to(root).as_posix()
    target = export_path(context, value, ".blend", overwrite)
    op, props = operator((("wm", "save_as_mainfile"),), "Blend file saving")
    if "copy" not in props:
        raise ValueError("save_blend needs a Blender build with save-copy support.")
    with ExitStack() as restore:
        file_settings = context.preferences.filepaths
        restore.callback(setattr, file_settings, "save_version", file_settings.save_version)
        file_settings.save_version = 0
        if copy:
            fd, temp = mkstemp(prefix=".blender-chat-", suffix=".blend", dir=target.parent)
            os.close(fd)
            staged = Path(temp)
            restore.callback(staged.unlink, missing_ok=True)
            finished(op(filepath=str(staged), copy=True, check_existing=False))
            publish(staged, export_path(context, value, ".blend", overwrite), overwrite)
        else:
            if not overwrite:
                try:
                    with target.open("xb"):
                        pass
                except FileExistsError as exc:
                    raise ValueError("The output already exists. Set overwrite=true to replace it.") from exc
            try:
                finished(op(filepath=str(target), copy=False, check_existing=False))
            except Exception:
                if not overwrite and target.is_file() and not target.stat().st_size:
                    target.unlink()
                raise
    return {"file": value, "copy": copy, "bytes": target.stat().st_size}


EXPORTERS = {
    "GLB": (("export_scene", "gltf"),), "GLTF": (("export_scene", "gltf"),),
    "FBX": (("export_scene", "fbx"),), "OBJ": (("wm", "obj_export"), ("export_scene", "obj")),
    "STL": (("wm", "stl_export"), ("export_mesh", "stl")), "PLY": (("wm", "ply_export"), ("export_mesh", "ply")),
}
IMPORTERS = {
    ".glb": (("import_scene", "gltf"),), ".gltf": (("import_scene", "gltf"),),
    ".stl": (("wm", "stl_import"), ("import_mesh", "stl")),
    ".ply": (("wm", "ply_import"), ("import_mesh", "ply")),
}


def configure_export(kind, props, apply):
    options = {}
    for key in ("export_selected_objects", "use_selection"):
        if key in props:
            options[key] = True
            break
    else:
        raise ValueError(f"{kind} exporter lacks selected-object export support.")
    for key in ("export_apply", "apply_modifiers", "use_mesh_modifiers"):
        if key in props:
            options[key] = apply
            break
    else:
        key = None
    if kind in ("GLTF", "GLB"):
        options["export_format"] = "GLTF_SEPARATE" if kind == "GLTF" else "GLB"
        if "export_texture_dir" in props:
            options["export_texture_dir"] = ""
        if "export_keep_originals" in props:
            options["export_keep_originals"] = False
    if kind == "OBJ":
        for field in ("export_materials", "use_materials"):
            if field in props:
                options[field] = False
    if kind == "FBX":
        options.update(path_mode="STRIP", embed_textures=False)
    return options, key is not None


def gltf_references(data):
    if not isinstance(data, dict):
        raise ValueError("Expected a glTF JSON document.")
    for section in ("buffers", "images"):
        entries = data.get(section, [])
        if not isinstance(entries, list):
            raise ValueError(f"glTF {section} must be an array.")
        for item in entries:
            if not isinstance(item, dict):
                raise ValueError(f"glTF {section} entries must be objects.")
            uri = item.get("uri")
            if uri is not None and not isinstance(uri, str):
                raise ValueError("glTF resource URIs must be strings.")
            if uri and not uri.startswith("data:"):
                yield item, uri


def gltf_dependency(path, uri, root):
    url = urlsplit(uri)
    if url.scheme or url.netloc or url.query or url.fragment:
        raise ValueError("glTF dependencies must be local files inside the configured folder.")
    dependency = path.parent.joinpath(*relative_parts(unquote(url.path))).resolve()
    if not dependency.is_relative_to(root) or not dependency.is_file():
        raise ValueError("A glTF dependency is missing or outside the configured folder.")
    return dependency


def embed_gltf(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    for item, uri in gltf_references(data):
        src = gltf_dependency(path, uri, path.parent.resolve())
        mime = mimetypes.guess_type(src.name)[0] or "application/octet-stream"
        item["uri"] = f"data:{mime};base64," + base64.b64encode(src.read_bytes()).decode("ascii")
    path.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False), encoding="utf-8")


def export_object(context, args):
    kind = args["format"]
    value = args["file"]
    op, props = operator(EXPORTERS[kind], "glTF 2.0" if kind in ("GLB", "GLTF") else kind)
    names = args.get("names")
    objects = list(dict.fromkeys(get_object(context.scene, item) for item in names)) if names else list(context.selected_objects)
    if not objects:
        raise ValueError("Name at least one object or select objects in Blender.")
    if kind in ("STL", "PLY") and not any(o.type == "MESH" for o in objects):
        raise ValueError("Select a mesh for this geometry format.")
    apply = args.get("apply_modifiers", True)
    options, apply_option = configure_export(kind, props, apply)
    with single_output(context, value, "." + kind.lower(), args.get("overwrite", False)) as staged:
        with selection(context, objects), ExitStack() as restore:
            if not apply and not apply_option:
                for obj in objects:
                    for modifier in obj.modifiers:
                        for attr in ("show_render", "show_viewport"):
                            restore.callback(setattr, modifier, attr, getattr(modifier, attr))
                            setattr(modifier, attr, False)
                context.view_layer.update()
            finished(op(filepath=str(staged), **options))
        if kind == "GLTF":
            embed_gltf(staged)
    return {"file": value, "format": kind, "objects": [obj.name for obj in objects], "apply_modifiers": apply,
            "warnings": ["OBJ export writes geometry, normals and UVs without a material sidecar."] if kind == "OBJ" else []}


def check_gltf_source(path, root):
    if path.suffix.lower() == ".glb":
        with path.open("rb") as source:
            header = source.read(20)
            if len(header) != 20:
                raise ValueError("Incomplete GLB header.")
            magic, version, total, length, chunk = struct.unpack("<4sIIII", header)
            if magic != b"glTF" or version != 2 or chunk != 0x4e4f534a or length > min(total - 20, 64 * 1024**2):
                raise ValueError("Invalid or oversized GLB JSON chunk.")
            data = json.loads(source.read(length))
    else:
        if path.stat().st_size > 64 * 1024**2:
            raise ValueError("The glTF JSON file exceeds 64 MiB. Use GLB for larger assets.")
        data = json.loads(path.read_text(encoding="utf-8"))
    for _, uri in gltf_references(data):
        gltf_dependency(path, uri, root)


def import_file(context, args):
    source = read_asset(context, args["file"], IMPORTERS.keys())
    ext = source.suffix.lower()
    if ext in (".glb", ".gltf"):
        check_gltf_source(source, asset_path(context, "."))
    op, _ = operator(IMPORTERS[ext], "glTF 2.0" if ext in (".glb", ".gltf") else ext[1:].upper())
    before = set(context.scene.objects)
    selected = list(context.selected_objects)
    active = context.view_layer.objects.active
    try:
        finished(op(filepath=str(source)))
    finally:
        for obj in list(context.selected_objects):
            obj.select_set(False)
        for obj in selected:
            obj.select_set(True)
        context.view_layer.objects.active = active
    created = sorted(obj.name for obj in context.scene.objects if obj not in before)
    return {"file": args["file"], "objects": created[:100], "total": len(created)}


def append_from_blend(context, args):
    source = read_asset(context, args["file"], {".blend"})
    kind, name = args["kind"], args["name"]
    with bpy.data.libraries.load(str(source), link=False) as (available, requested):
        if name not in getattr(available, kind):
            raise ValueError(f"{name!r} was not found under {kind} in the blend file.")
        setattr(requested, kind, [name])
    item = getattr(requested, kind)[0]
    if item is None:
        raise ValueError("Blender did not load the requested datablock.")
    if kind == "objects":
        context.collection.objects.link(item)
    elif kind == "collections":
        context.scene.collection.children.link(item)
    return {"file": args["file"], "kind": kind, "name": item.name}


class SequenceRender:
    def __init__(self, context, args):
        self.scene = context.scene
        self.request = args
        self.current = args["start"]
        value = args["file"]
        self.prefix = str(Path(value).with_suffix(""))
        self.total = args["end"] - args["start"] + 1
        if not 1 <= self.total <= 120:
            raise ValueError("Choose an ordered range of 1 to 120 frames.")
        if not self.scene.camera:
            raise ValueError("Set an active camera before rendering an animation.")
        export_path(context, value, ".png", True)
        self.files = []
        for frame in range(self.current, args["end"] + 1):
            export_path(context, self.filename(frame), ".png", args.get("overwrite", False))

    def filename(self, frame):
        return f"{self.prefix}_{frame:04d}.png"

    def step(self, context):
        from .vision import camera_image

        if context.scene != self.scene:
            raise ValueError("The active scene changed. The sequence stopped.")
        scene = self.scene
        restore_frame, restore_subframe = scene.frame_current, scene.frame_subframe
        frame = self.current
        filename = self.filename(frame)
        try:
            with single_output(context, filename, ".png", self.request.get("overwrite", False)) as staged:
                scene.frame_set(frame)
                camera_image(context, {}, False, output_path=staged)
        finally:
            scene.frame_set(restore_frame, subframe=restore_subframe)
        self.files.append(filename)
        self.current += 1
        return len(self.files) == self.total

    def progress(self):
        return {"completed_frames": len(self.files), "total_frames": self.total,
                "last_frame": self.current - 1 if self.files else None}


def render_animation(context, args):
    return SequenceRender(context, args)


OPERATIONS = {fn.__name__: fn for fn in (save_blend, export_object, import_file, append_from_blend, render_animation)}
