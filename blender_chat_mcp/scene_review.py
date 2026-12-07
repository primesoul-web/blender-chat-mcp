"""Read-only scene diagnostics and one local notes datablock."""
from pathlib import Path
import re
import time

import bpy

from .meshops import analyze_mesh
from .placement import bounds, bounds_corners, objects_in_camera_view
from .transactions import bounded_page, serialized

NOTES = "Chat MCP Notes"
CHECKS = ("CAMERA", "LIGHTS", "SCALE", "MATERIALS", "TEXTURES", "UNUSED_DATA", "NORMALS", "OVERLAP",
          "NAMING", "ANIMATION_RANGE", "RENDER_SETTINGS", "POLY_COUNT")
DEFAULT_NAMES = re.compile(r"^(Cube|Plane|Sphere|Cylinder|Cone|Suzanne|Camera|Light|Empty|BezierCurve|Mesh|Text|Armature)(\.\d+)?$")


def _notes(edit=False):
    block = bpy.data.texts.get(NOTES)
    if block and (getattr(block, "use_module", False) or block.name.endswith(".py")
                  or edit and (block.library or block.override_library)):
        raise ValueError("The reserved Chat MCP Notes name is used by an incompatible Text datablock.")
    return block


def read_notes(context, args):
    block = _notes()
    body = block.as_string() if block else ""
    offset, limit = args.get("offset", 0), args.get("limit", 4000)
    end = min(len(body), offset + limit)
    item = body[offset:end]
    while len(serialized(item)) > 27000:
        end = offset + (end - offset) // 2
        item = body[offset:end]
    return {"name": NOTES, "exists": block is not None, "body": item, "length": len(body),
            "next_offset": end if end < len(body) else None}


def write_notes(context, args):
    block = _notes(edit=True)
    previous = block.as_string() if block else ""
    body = args["body"]
    if args.get("mode", "REPLACE") == "APPEND":
        body = previous + body
    body = body.replace("\r\n", "\n").replace("\r", "\n")
    if len(body) > 20000:
        raise ValueError("Chat MCP Notes can contain at most 20,000 characters.")
    if block is None:
        block = bpy.data.texts.new(NOTES)
    block.use_fake_user = True
    block.clear()
    if body:
        block.write(body)
    return {"name": block.name, "length": {"before": len(previous), "after": len(block.as_string())}}


class _Budget(Exception):
    pass


def validate_scene(context, args):
    scene = context.scene
    deadline = time.monotonic() + 3
    issues, completed, warnings = [], [], []
    max_issues = args.get("max_issues", 50)
    check = None
    partial = False
    scene_objects = sorted(scene.objects, key=lambda obj: obj.name)
    objects = scene_objects[:2500]
    models = [obj for obj in objects if obj.type in {"MESH", "CURVE", "SURFACE", "FONT", "CURVES", "VOLUME"}
              and not obj.hide_render]
    graph = context.evaluated_depsgraph_get()
    normal_seen = set()

    def ongoing():
        if time.monotonic() > deadline:
            warnings.append("Stopped at the three-second scene inspection budget.")
            raise _Budget
        if len(issues) >= max_issues:
            warnings.append("Reached max_issues.")
            raise _Budget

    def issue(severity, obj, text, suggested):
        ongoing()
        issues.append({"severity": severity, "check": check, "object": obj,
                       "message": text[:230], "suggested_tool": suggested})

    try:
        for check in dict.fromkeys(args.get("checks", CHECKS)):
            ongoing()
            if check == "CAMERA":
                if not scene.camera:
                    issue("ERROR", None, "The scene has no active camera.", "create_camera")
                elif scene.camera.data.type in {"PERSP", "ORTHO"}:
                    names = [obj.name for obj in models]
                    visible = False
                    for offset in range(0, len(names), 100):
                        ongoing()
                        page = objects_in_camera_view(context, {"names": names[offset:offset+100], "limit": 100})
                        if any(item["status"] in {"FULL", "PARTIAL"} for item in page["objects"]):
                            visible = True
                            break
                    if not visible:
                        issue("WARNING", scene.camera.name, "No inspected renderable object is within the camera bounds.",
                              "camera_frame_objects")
                else:
                    warnings.append("Camera bounds check skipped for panoramic cameras.")
            elif check == "LIGHTS":
                if not any(obj.type == "LIGHT" and not obj.hide_render and obj.data.energy > 0 for obj in objects):
                    issue("INFO", None, "No enabled powered light objects found; lighting may come from the world or emission.",
                          "create_lighting_rig")
            elif check in {"SCALE", "MATERIALS", "NORMALS", "NAMING", "POLY_COUNT"}:
                for obj in objects if check == "NAMING" else models:
                    ongoing()
                    if check == "SCALE":
                        scale = obj.scale
                        if any(value < 0 for value in scale):
                            issue("WARNING", obj.name, "Object has negative local scale.", "apply_transform")
                        elif any(abs(value - 1) > .001 for value in scale):
                            issue("INFO", obj.name, "Object scale is unapplied.", "apply_transform")
                    elif check == "MATERIALS" and (not obj.material_slots or any(slot.material is None for slot in obj.material_slots)):
                        issue("WARNING", obj.name, "Object has missing or empty material slots.", "assign_material")
                    elif check == "NORMALS" and obj.type == "MESH" and obj.data.name not in normal_seen:
                        normal_seen.add(obj.data.name)
                        if len(obj.data.polygons) > 30000 or len(obj.data.vertices) > 30000:
                            warnings.append(f"Normals scan skipped on large mesh {obj.name}.")
                        else:
                            report = analyze_mesh(context, {"name": obj.name})
                            if report["inconsistent_winding_edges"] or report["inward_closed_islands"]:
                                issue("WARNING", obj.name, "Mesh has inconsistent winding or inward-facing closed shells.", "mesh_edit")
                    elif check == "NAMING" and DEFAULT_NAMES.fullmatch(obj.name):
                        issue("INFO", obj.name, "Object uses a default name.", "rename_object")
                    elif check == "POLY_COUNT" and obj.type == "MESH" and len(obj.data.polygons) > 100000:
                        issue("INFO", obj.name, f"The source mesh has {len(obj.data.polygons)} polygons.", "analyze_mesh")
            elif check == "TEXTURES":
                for image in bpy.data.images:
                    ongoing()
                    if (image.source in {"FILE", "MOVIE", "SEQUENCE", "TILED"} and not image.packed_file
                            and image.filepath):
                        path = bpy.path.abspath(image.filepath, library=image.library)
                        if image.source in {"TILED", "SEQUENCE"}:
                            warnings.append(f"Texture sequence or tile set {image.name} requires manual verification.")
                        elif not Path(path).is_file():
                            issue("ERROR", image.name, "An unpacked image references a missing file.", "list_assets")
            elif check == "UNUSED_DATA":
                for kind in ("meshes", "materials", "images", "node_groups", "actions"):
                    for block in getattr(bpy.data, kind):
                        ongoing()
                        if block.users == 0 and not block.library:
                            issue("INFO", block.name, f"{kind} datablock has no users.", "purge_unused_data")
            elif check == "OVERLAP":
                if len(models) > 200:
                    warnings.append("Overlap check inspected the first 200 renderable objects.")
                boxes = [(obj, *bounds(bounds_corners(obj, graph))) for obj in models[:200]]
                for i, (a, lo_a, hi_a) in enumerate(boxes):
                    ongoing()
                    for b, lo_b, hi_b in boxes[i+1:]:
                        if all(min(c, d) - max(e, f) > .001 for c, d, e, f in zip(hi_a, hi_b, lo_a, lo_b)):
                            issue("INFO", a.name, f"Evaluated world bounds overlap {b.name}.", "measure_objects")
            elif check == "ANIMATION_RANGE":
                for obj in objects:
                    ongoing()
                    anim = obj.animation_data
                    if anim and anim.action:
                        low, high = anim.action.frame_range
                        # A closure key immediately after an inclusive loop is expected.
                        if low < scene.frame_start or high > scene.frame_end + 1:
                            issue("INFO", obj.name, "Animation action extends outside the scene frame range.", "set_frame_range")
            elif check == "RENDER_SETTINGS":
                render = scene.render
                if render.resolution_percentage < 100:
                    issue("INFO", None, "Render uses a reduced resolution percentage.", "set_render_settings")
                if render.use_border:
                    issue("INFO", None, "Render border is enabled.", "set_property")
            completed.append(check)
    except _Budget:
        partial = True
    if len(scene_objects) > len(objects):
        warnings.append("Object checks inspected the first 2,500 objects by name.")
    return {**bounded_page(issues, args, "issues", max_issues), "completed_checks": completed,
            "partial": partial, "warnings": warnings[:25]}


OPERATIONS = {fn.__name__: fn for fn in (validate_scene, read_notes, write_notes)}
