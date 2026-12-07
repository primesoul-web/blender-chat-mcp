"""Viewport navigation, framebuffer captures and camera renders."""
import base64
import math
import struct
import tempfile
from contextlib import ExitStack
from pathlib import Path

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Vector

from .capture_labels import annotate
from .modeling import sample_setting
from .scene import get_object
from .transactions import bounded_page


def viewport(context):
    if bpy.app.background or context.window is None:
        raise ValueError("Viewport tools need an open graphical Blender window. Use render_preview for a camera image.")
    candidates = [a for a in context.window.screen.areas if a.type == "VIEW_3D"]
    if not candidates:
        raise ValueError("Open a 3D Viewport in the bridge window.")
    area = context.area if context.area in candidates else max(candidates, key=lambda a: a.width * a.height)
    region = next(r for r in area.regions if r.type == "WINDOW")
    return area, region


def set_viewport_camera(context, args):
    area, region = viewport(context)
    space = area.spaces.active
    view = space.region_3d
    if args.get("view") == "CAMERA" and not (space.camera or context.scene.camera):
        raise ValueError("Set a scene camera before switching to camera view.")
    if "frame_object" in args:
        obj = get_object(context.scene, args["frame_object"]).evaluated_get(context.evaluated_depsgraph_get())
        corners = [obj.matrix_world @ Vector(p) for p in obj.bound_box]
        center = sum(corners, Vector((0, 0, 0))) / len(corners)
        radius = max((p - center).length for p in corners)
        view.view_location = center
        aspect = max(region.width, region.height) / max(1, min(region.width, region.height))
        view.view_distance = max(0.15, radius * max(1.5, space.lens / 16) * aspect)
    if "target" in args:
        view.view_location = args["target"]
    if "distance" in args:
        view.view_distance = args["distance"]
    if "azimuth" in args or "elevation" in args:
        axis = view.view_rotation @ Vector((0, 0, 1))
        az = math.radians(args.get("azimuth", math.degrees(math.atan2(axis.y, axis.x))))
        el = math.radians(args.get("elevation", math.degrees(math.asin(max(-1, min(1, axis.z))))))
        outward = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
        view.view_rotation = outward.to_track_quat("Z", "Y")
    if "view" in args:
        view.view_perspective = args["view"]
    elif view.view_perspective == "CAMERA" and set(args) - {"shading"}:
        view.view_perspective = "PERSP"
    if "shading" in args:
        space.shading.type = args["shading"]
    area.tag_redraw()
    return {"view": view.view_perspective, "target": list(view.view_location), "distance": view.view_distance,
            "shading": space.shading.type}


def png_result(path, source):
    if not path.is_file():
        raise ValueError("Blender did not produce an image.")
    if path.stat().st_size > 24 * 1024 * 1024:
        raise ValueError("Image exceeds 24 MiB. Request smaller dimensions.")
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) < 24:
        raise ValueError("Blender returned an invalid PNG.")
    width, height = struct.unpack(">II", data[16:24])
    return {"image_content": {"type": "image", "mimeType": "image/png",
                              "data": base64.b64encode(data).decode("ascii")},
            "width": width, "height": height, "source": source}


def _capture_viewport(context, args, area, region, position_objects=None, label_candidates=()):
    with tempfile.TemporaryDirectory(prefix="blender-chat-view-") as folder:
        path = Path(folder) / "viewport.png"
        width = min(region.width, args.get("width", 800))
        height = max(4, round(width * region.height / max(1, region.width)))
        with context.temp_override(window=context.window, area=area, region=region):
            area.tag_redraw()
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
            screen = _screen_positions(context, args, area, region, position_objects) if position_objects is not None else {}
            # Render the viewport offscreen. Screen grabs can return black pixels on software displays.
            render = context.scene.render
            fields = {key: getattr(render, key) for key in
                      ("filepath", "resolution_x", "resolution_y", "resolution_percentage", "use_multiview",
                       "use_sequencer", "use_compositing", "use_border")}
            fmt = render.image_settings
            original = (fmt.file_format, fmt.color_mode, fmt.color_depth)
            try:
                render.filepath = str(path)
                render.resolution_x, render.resolution_y, render.resolution_percentage = width, height, 100
                render.use_multiview = render.use_sequencer = render.use_compositing = render.use_border = False
                fmt.file_format, fmt.color_mode, fmt.color_depth = "PNG", "RGB", "8"
                result = bpy.ops.render.opengl(write_still=True, view_context=True)
                if "FINISHED" not in result:
                    raise ValueError("Blender could not capture this viewport.")
            finally:
                fmt.file_format, fmt.color_mode, fmt.color_depth = original
                for key, value in fields.items():
                    setattr(render, key, value)
        if args.get("label_objects"):
            try:
                with context.temp_override(window=context.window, area=area, region=region):
                    path, drawn = annotate(path, screen["screen_positions"], label_candidates)
                screen.update(label_mode="ANNOTATED_PNG" if drawn else "NO_LABELS_IN_VIEW", labels_drawn=drawn)
            except (ValueError, RuntimeError, TypeError, AttributeError, OSError, ImportError) as exc:
                screen.update(label_mode="VIEWPORT_OBJECT_NAMES", labels_drawn=[],
                              warnings=[f"Could not annotate the PNG. Screen positions are included. {exc}"])
        result = png_result(path, "viewport_opengl")
        result.update(view=area.spaces.active.region_3d.view_perspective,
                      shading=area.spaces.active.shading.type, **screen)
        return result



OVERLAY_SETTINGS = {
    "WIREFRAME": ("overlay", ("show_wireframes",), True),
    "FACE_ORIENTATION": ("overlay", ("show_face_orientation",), True),
    "STATISTICS": ("overlay", ("show_stats",), True),
    "ORIGINS": ("overlay", ("show_object_origins", "show_object_origins_all"), True),
    "AXES": ("overlay", ("show_axis_x", "show_axis_y", "show_axis_z"), True),
    "HIDE_GRID": ("overlay", ("show_floor", "show_ortho_grid"), False),
    "HIDE_OUTLINES": ("overlay", ("show_outline_selected",), False),
}


def _viewport_settings(space, args):
    changes, warnings = [], []
    shading = args.get("shading", space.shading.type)
    if "shading" in args:
        changes.append((space.shading, "type", shading, "shading"))
    if "overlays" in args:
        options = set(args["overlays"])
        if len(options) != len(args["overlays"]):
            raise ValueError("Use each overlay option at most once.")
        if options.intersection({"WIREFRAME", "FACE_ORIENTATION", "STATISTICS", "ORIGINS", "AXES"}):
            changes.append((space.overlay, "show_overlays", True, "overlay.show_overlays"))
        for name, (owner, properties, value) in OVERLAY_SETTINGS.items():
            for prop in properties:
                target = getattr(space, owner)
                if hasattr(target, prop):
                    changes.append((target, prop, value if name in options else not value, f"{owner}.{prop}"))
                elif name in options:
                    warnings.append(f"{name} does not expose {prop} in this Blender version.")
        if hasattr(space.shading, "show_object_outline"):
            changes.append((space.shading, "show_object_outline", "HIDE_OUTLINES" not in options,
                            "shading.show_object_outline"))
    if "xray" in args:
        prop = "show_xray_wireframe" if shading == "WIREFRAME" else "show_xray"
        if shading not in {"WIREFRAME", "SOLID"} and args["xray"]:
            warnings.append("X-ray is displayed only in SOLID or WIREFRAME shading.")
        if hasattr(space.shading, prop):
            changes.append((space.shading, prop, args["xray"], f"shading.{prop}"))
        else:
            warnings.append("X-ray is unavailable in this Blender version.")
    return changes, warnings


def _change_fields(changes, restore):
    result = {}
    for owner, key, value, label in changes:
        before = getattr(owner, key)
        if before != value:
            restore.callback(setattr, owner, key, before)
            setattr(owner, key, value)
        result[label] = {"before": before, "after": getattr(owner, key)}
    return result


def set_viewport_overlays(context, args):
    if not args:
        raise ValueError("Provide shading, overlays or xray.")
    area, _ = viewport(context)
    changes, warnings = _viewport_settings(area.spaces.active, args)
    with ExitStack() as restore:
        result = _change_fields(changes, restore)
        restore.pop_all()
    area.tag_redraw()
    return {"changes": result, "warnings": warnings}


def _screen_positions(context, args, area, region, objects):
    region_view = area.spaces.active.region_3d
    rows = []
    offset, limit = args.get("offset", 0), args.get("limit", 50)
    for obj in objects[offset:offset + limit]:
        projected = location_3d_to_region_2d(region, region_view, obj.matrix_world.translation)
        screen = None
        if projected is not None:
            screen = (projected.x / max(1, region.width), projected.y / max(1, region.height))
        rows.append({"name": obj.name, "xy": [round(max(-1e6, min(1e6, value)), 6) for value in screen]
                     if screen else None, "in_view": bool(screen and all(0 <= value <= 1 for value in screen))})
    page = bounded_page(rows, args, "positions", 50, total=len(objects), budget=6500)
    return {"screen_positions": {row["name"]: {k: v for k, v in row.items() if k != "name"}
                                 for row in page["positions"]},
            "total_positions": page["total"], "next_offset": page["next_offset"]}


def capture_viewport(context, args):
    area, region = viewport(context)
    space = area.spaces.active
    changes, warnings = _viewport_settings(space, args)
    isolated = {get_object(context.scene, name) for name in args.get("isolate", [])}
    layer = context.view_layer
    if any(obj.name not in layer.objects for obj in isolated):
        raise ValueError("Isolated objects must belong to the active view layer.")
    position_objects = None
    label_candidates = []
    try:
        with ExitStack() as restore:
            _change_fields(changes, restore)
            if isolated:
                if len(layer.objects) > 10000:
                    raise ValueError("Isolation supports at most 10,000 active view-layer objects.")
                for obj in layer.objects:
                    previous = obj.hide_get(view_layer=layer)
                    hidden = obj not in isolated
                    if previous != hidden:
                        restore.callback(obj.hide_set, previous, view_layer=layer)
                        obj.hide_set(hidden, view_layer=layer)
            if args.get("label_objects") or args.get("include_screen_positions"):
                position_objects = sorted((obj for obj in layer.objects if obj.visible_get(view_layer=layer)
                                           and (not isolated or obj in isolated)), key=lambda obj: obj.name)
            if args.get("label_objects"):
                if not space.overlay.show_overlays:
                    _change_fields([(space.overlay, "show_overlays", True, "overlay")], restore)
                offset = args.get("offset", 0)
                name_limit = min(args.get("max_labels", 30), args.get("limit", 50))
                label_set = set(position_objects[offset:offset + name_limit])
                label_candidates = sorted(obj.name for obj in label_set)
                for obj in position_objects:
                    desired = obj in label_set
                    if obj.show_name != desired:
                        restore.callback(setattr, obj, "show_name", obj.show_name)
                        obj.show_name = desired
            result = _capture_viewport(context, args, area, region, position_objects, label_candidates)
            if warnings:
                result.setdefault("warnings", []).extend(warnings)
            return result
    finally:
        area.tag_redraw()

def camera_image(context, args, preview, output_path=None):
    scene = context.scene
    if not scene.camera:
        raise ValueError("Set an active scene camera before rendering.")
    render = scene.render
    aspect = render.resolution_x / max(1, render.resolution_y)
    limit = 1600 if preview else 4096
    width = args.get("width")
    height = args.get("height")
    if width is None and height is None:
        width = 800 if preview else round(render.resolution_x * render.resolution_percentage / 100)
    width = width if width is not None else round(height * aspect)
    height = height if height is not None else round(width / aspect)
    factor = min(1, limit / max(1, width, height))
    width, height = max(4, round(width * factor)), max(4, round(height * factor))
    with ExitStack() as undo:
        path = output_path
        if path is None:
            folder = undo.enter_context(tempfile.TemporaryDirectory(prefix="blender-chat-render-"))
            path = Path(folder) / "camera.png"
        def change(owner, key, value):
            previous = getattr(owner, key)
            if previous != value:
                undo.callback(setattr, owner, key, previous)
                setattr(owner, key, value)

        change(render, "filepath", str(path))
        change(render, "resolution_x", width)
        change(render, "resolution_y", height)
        change(render, "resolution_percentage", 100)
        change(render, "use_multiview", False)
        change(render, "use_sequencer", False)
        change(render, "use_border", False)
        # Keep File Output nodes from writing to the artist's output directories during chat renders.
        tree = getattr(scene, "compositing_node_group", None)
        if tree is None and getattr(scene, "use_nodes", False):
            tree = getattr(scene, "node_tree", None)
        if tree is not None:
            trees = [tree]
            seen = set()
            while trees:
                tree = trees.pop()
                if tree in seen:
                    continue
                seen.add(tree)
                for node in tree.nodes:
                    if node.type == "OUTPUT_FILE":
                        change(node, "mute", True)
                    elif node.type == "GROUP" and node.node_tree:
                        trees.append(node.node_tree)
        image_settings = render.image_settings
        original = (image_settings.file_format, image_settings.color_mode, image_settings.color_depth)
        def restore_format():
            image_settings.file_format, image_settings.color_mode, image_settings.color_depth = original
        undo.callback(restore_format)
        image_settings.file_format = "PNG"
        image_settings.color_depth = "8"
        image_settings.color_mode = "RGBA"
        sample_owner, key = sample_setting(scene)
        if sample_owner:
            current = getattr(sample_owner, key)
            change(sample_owner, key, args.get("samples", min(current or 4, 4) if preview else current))
        if render.engine == "CYCLES" and (preview or "denoise" in args):
            change(scene.cycles, "use_denoising", args.get("denoise", False))
        result = bpy.ops.render.render(write_still=True, scene=scene.name)
        if "FINISHED" not in result:
            raise ValueError("Camera render was cancelled.")
        if output_path is None:
            return png_result(path, "camera_preview" if preview else "camera_render")
        if not path.is_file():
            raise ValueError("Blender did not produce a frame file.")
        return None

def capture_views(context, args):
    area, _ = viewport(context)
    view = area.spaces.active.region_3d
    views = args.get("views", ["FRONT", "RIGHT", "TOP", "ISO"])
    if len(set(views)) != len(views):
        raise ValueError("Choose distinct viewport directions.")
    width = args.get("width", 640)
    old = (view.view_perspective, view.view_rotation.copy(), view.view_location.copy(), view.view_distance,
           tuple(view.view_camera_offset), view.view_camera_zoom)
    directions = {"FRONT": (-90, 0), "RIGHT": (0, 0), "TOP": (-90, 89.9), "ISO": (-45, 35.264)}
    images, results = [], []
    try:
        for name in views:
            azimuth, elevation = directions[name]
            settings = {"azimuth": azimuth, "elevation": elevation, "view": "ORTHO"}
            if "frame_object" in args:
                settings["frame_object"] = args["frame_object"]
            set_viewport_camera(context, settings)
            if name == "TOP":
                view.view_rotation = type(view.view_rotation)((1, 0, 0, 0))
            capture_args = {key: value for key, value in args.items() if key not in {"views", "frame_object"}}
            shot = capture_viewport(context, {**capture_args, "width": width})
            images.append(shot.pop("image_content"))
            shot["direction"] = name
            results.append(shot)
        return {"views": results, "image_contents": images}
    finally:
        view.view_rotation, view.view_location, view.view_distance = old[1:4]
        view.view_camera_offset, view.view_camera_zoom = old[4:]
        view.view_perspective = old[0]
        area.tag_redraw()


OPERATIONS = {fn.__name__: fn for fn in (capture_viewport, capture_views, set_viewport_camera, set_viewport_overlays)}
OPERATIONS["render_preview"] = lambda context, args: camera_image(context, args, True)
OPERATIONS["render_image"] = lambda context, args: camera_image(context, args, False)
