"""Install the release, start the actual bridge, and offer local test controls."""
import json
import os
import time
from pathlib import Path
import addon_utils
import bpy

root = Path(os.environ["TEST_ROOT"])
bpy.context.preferences.view.show_splash = False
bpy.context.preferences.edit.use_global_undo = True
for archive in ("TEST_OLD_ZIP", "TEST_NEW_ZIP"):
    if archive not in os.environ:
        continue
    bpy.ops.preferences.addon_install(filepath=os.environ[archive], overwrite=True)
    mod = addon_utils.enable("blender_chat_mcp", default_set=True)
    version = tuple(int(part) for part in os.environ["TEST_RELEASE_VERSION"].split("."))
    assert mod.bl_info["version"] == ((2, 1, 0) if archive == "TEST_OLD_ZIP" else version)
    if archive == "TEST_OLD_ZIP":
        addon_utils.disable("blender_chat_mcp", default_set=True)
from blender_chat_mcp import runtime, tick
from blender_chat_mcp.ipc import read_json, write_json

if trace_path := os.environ.get("MCP_TEST_SIGNATURE_TRACE"):
    import hashlib
    from types import SimpleNamespace
    from blender_chat_mcp import awareness

    class TraceDigest:
        def __init__(self):
            self.digest = hashlib.sha256()
            self.fields = []

        def update(self, chunk):
            self.digest.update(chunk)
            self.fields.append(chunk.hex())

        def hexdigest(self):
            value = self.digest.hexdigest()
            with open(trace_path, "a", encoding="utf-8") as trace:
                print(json.dumps({"digest": value, "fields": self.fields}), file=trace)
            return value

    awareness.hashlib = SimpleNamespace(sha256=TraceDigest)


def view_state():
    context = bpy.context
    area = next(a for a in context.window.screen.areas if a.type == "VIEW_3D")
    space = area.spaces.active
    view, shading, overlay = space.region_3d, space.shading, space.overlay
    keys = ("show_overlays", "show_wireframes", "show_face_orientation", "show_stats", "show_object_origins",
            "show_object_origins_all", "show_axis_x", "show_axis_y", "show_axis_z", "show_floor",
            "show_ortho_grid", "show_outline_selected")
    return {
        "view": [view.view_perspective, list(view.view_rotation), list(view.view_location), view.view_distance,
                 list(view.view_camera_offset), view.view_camera_zoom],
        "overlay": {key: getattr(overlay, key) for key in keys},
        "shading": [shading.type, shading.show_xray, shading.show_xray_wireframe, shading.show_object_outline],
        "objects": {obj.name: [obj.hide_get(), obj.show_name] for obj in context.view_layer.objects},
    }


def start():
    # Keep the GUI smoke test bounded on CPU-backed OpenGL.
    scene = bpy.context.scene
    for settings, field, samples in ((getattr(scene, "eevee", None), "taa_samples", 4),
                                     (getattr(scene, "eevee", None), "taa_render_samples", 8),
                                     (getattr(scene, "cycles", None), "preview_samples", 4)):
        if hasattr(settings, field):
            setattr(settings, field, samples)
    prefs = bpy.context.preferences.addons["blender_chat_mcp"].preferences
    prefs.mode = "local"
    prefs.export_folder = str(root)
    prefs.asset_folder = str(root)
    bpy.ops.blender_chat_mcp.start()
    (root / "pointer").write_text(str(runtime.directory), encoding="utf-8")


def control():
    flag = root / "control.json"
    if not flag.exists():
        return .04
    request = read_json(flag)
    flag.unlink()
    settings = bpy.context.window_manager.blender_chat_mcp
    if "permissions" in request:
        edit, deletion, writes = request["permissions"]
        settings.allow_edits = edit
        settings.allow_deletion = deletion
        settings.allow_file_writes = writes
    if "profile" in request:
        settings.tool_set = request["profile"]
    if "manual" in request:
        op = request["manual"]
        if op == "move":
            bpy.context.scene.objects["Cube"].location.x += 3
        elif op == "batch_budget":
            from blender_chat_mcp import transactions
            transactions.BATCH_SECONDS = request["seconds"]
        elif op == "file_load_event":
            from blender_chat_mcp import lock_on_file_load
            lock_on_file_load(None)
        elif op == "change_modifier":
            bpy.context.scene.objects[request["name"]].modifiers[request["modifier"]].count = request["count"]
        elif op == "rename":
            bpy.context.scene.objects["Cube"].name = "User Renamed"
        elif op == "rename_back":
            bpy.context.scene.objects["User Renamed"].name = "Cube"
        elif op == "ortho":
            bpy.context.scene.camera.data.type = "ORTHO"
        elif op == "perspective":
            bpy.context.scene.camera.data.type = "PERSP"
        elif op == "edit_mode":
            bpy.context.view_layer.objects.active = bpy.context.scene.objects["Cube"]
            bpy.ops.object.mode_set(mode="EDIT")
        elif op == "object_mode":
            bpy.ops.object.mode_set(mode="OBJECT")
        elif op == "animate":
            bpy.context.scene.objects["Cube"].keyframe_insert(data_path="location", frame=1)
        elif op == "capture_error":
            from blender_chat_mcp import vision
            original = vision._capture_viewport
            def fail(*args, **kwargs):
                vision._capture_viewport = original
                raise ValueError("Injected capture failure")
            vision._capture_viewport = fail
        elif op == "geometry":
            obj = bpy.context.scene.objects[request["name"]]
            graph = bpy.context.evaluated_depsgraph_get()
            eval_obj = obj.evaluated_get(graph)
            mesh = bpy.data.meshes.new_from_object(eval_obj, depsgraph=graph)
            try:
                result = {"vertices": len(mesh.vertices), "faces": len(mesh.polygons),
                          "bounds": [list(corner) for corner in eval_obj.bound_box],
                          "instances": sum(it.is_instance and it.parent and it.parent.original == obj
                                           for it in graph.object_instances)}
                write_json(root / "control-result.json", result)
                return .04
            finally:
                bpy.data.meshes.remove(mesh)
        elif op == "physics_state":
            write_json(root / "control-result.json", {
                "world": bool(bpy.context.scene.rigidbody_world), "frame": bpy.context.scene.frame_current,
                "baked": bpy.context.scene.rigidbody_world.point_cache.is_baked if bpy.context.scene.rigidbody_world else None,
                "cache_range": [bpy.context.scene.rigidbody_world.point_cache.frame_start,
                                bpy.context.scene.rigidbody_world.point_cache.frame_end] if bpy.context.scene.rigidbody_world else None,
                "scenes": list(bpy.data.scenes.keys()), "collections": list(bpy.data.collections.keys()),
                "meshes": list(bpy.data.meshes.keys()),
            })
            return .04
        elif op == "curves":
            from blender_chat_mcp.animation import action_curves
            obj = bpy.context.scene.objects[request["name"]]
            write_json(root / "control-result.json", {
                "frames": [[int(item.co.x) for item in curve.keyframe_points] for curve in action_curves(obj)],
                "interpolations": sorted({item.interpolation for curve in action_curves(obj) for item in curve.keyframe_points}),
            })
            return .04
        elif op == "native_push":
            bpy.ops.ed.undo_push(message="Test user step")
        elif op == "frame":
            bpy.context.scene.frame_set(request["frame"])
        bpy.context.view_layer.update()
    if request.get("viewport"):
        write_json(root / "control-result.json", view_state())
    else:
        write_json(root / "control-result.json", {"profile": settings.tool_set, "mode": bpy.context.mode})
    if request.get("stop"):
        bpy.ops.blender_chat_mcp.stop()
        runtime.stop(wait=True)
        bpy.ops.wm.quit_blender()
        return None
    return .04


if bpy.app.background:
    start()
    deadline = time.monotonic() + 420
    while time.monotonic() < deadline:
        tick()
        if control() is None:
            break
        time.sleep(.02)
else:
    bpy.app.timers.register(start, first_interval=.5)
    bpy.app.timers.register(control, first_interval=.8)
