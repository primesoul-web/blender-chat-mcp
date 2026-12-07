"""Shared MCP tool descriptions and input validation."""

import math


def number(low=-10000, high=10000):
    return {"type": "number", "minimum": low, "maximum": high}


def integer(low, high):
    return {"type": "integer", "minimum": low, "maximum": high}


def text(limit=100):
    return {"type": "string", "minLength": 1, "maxLength": limit}


def choice(*values):
    return {"type": "string", "enum": list(values)}


def array(items, low, high):
    return {"type": "array", "items": items, "minItems": low, "maxItems": high}


def vector(low=-10000, high=10000):
    return array(number(low, high), 3, 3)


def tool(name, description, properties=None, required=(), read_only=False, destructive=False):
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties or {},
            "required": list(required),
        },
        "annotations": {
            "readOnlyHint": read_only,
            "destructiveHint": destructive,
            "openWorldHint": False,
        },
    }


TRANSFORM = {"location": vector(), "rotation_degrees": vector(), "scale": vector(0.001, 1000)}
OBJECT = {"name": text()}
FLAG = {"type": "boolean"}
RGB = vector(0, 1)
PAGE = {"offset": integer(0, 1000000), "limit": integer(1, 100)}
NAMES = array(text(), 1, 100)
PATH = text(500)
FRAMES = integer(-100000, 100000)
FORMATS = ("GLB", "GLTF", "FBX", "OBJ", "STL", "PLY")
AXES = ("X", "Y", "Z")
MODIFIER_FIELDS = {
    "amount": number(0.001, 10), "levels": integer(1, 3), "count": integer(1, 1000),
    "steps": integer(3, 256), "iterations": integer(1, 32), "segments": integer(1, 32),
    "ratio": number(0.001, 1), "voxel_size": number(0.001, 10), "strength": number(-100, 100),
    "thickness": number(-10, 10), "offset": number(-1000, 1000), "angle": number(-360, 360),
    "factor": number(-100, 100), "axes": array(choice(*AXES), 1, 3), "axis": choice(*AXES),
    "relative_offset": vector(-100, 100), "constant_offset": vector(), "target": text(),
    "method": choice("TWIST", "BEND", "TAPER", "STRETCH"), "show_viewport": FLAG, "show_render": FLAG,
}
MATERIAL_FIELDS = {
    "color": RGB, "roughness": number(0, 1), "metallic": number(0, 1), "transmission": number(0, 1),
    "ior": number(1, 4), "emission": RGB, "emission_strength": number(0, 1000), "alpha": number(0, 1),
}
ANIM_TARGET = {"owner": choice("OBJECT", "LIGHT", "CAMERA", "MATERIAL", "SHAPE_KEY", "WORLD"), **OBJECT}
ANIM_CHANNEL = {"path": text(350), "index": integer(-1, 63)}
OUTPUT_FORMATS = ("PNG", "JPEG", "OPEN_EXR", "TIFF")
NEW_TOOLS = (
    tool("capture_views", "Capture FRONT, RIGHT, TOP or ISO images and restore the viewport.",
         {"views": array(choice("FRONT", "RIGHT", "TOP", "ISO"), 1, 4), "width": integer(64, 1200),
          "frame_object": text()}, read_only=True),
    tool("list_datablocks", "Page datablocks by kind and name.",
         {"kind": choice("materials", "meshes", "images", "cameras", "lights", "collections", "actions",
                         "node_groups", "worlds"), "name_contains": text(), **PAGE}, ("kind",), read_only=True),
    tool("inspect_material", "Page material graph nodes, inputs and links.",
         {**OBJECT, **PAGE}, ("name",), read_only=True),
    tool("analyze_mesh", "Inspect topology, winding, UVs and local bounds.",
         OBJECT, ("name",), read_only=True),
    tool("inspect_animation", "Page animation curves and their keys.",
         {**ANIM_TARGET, **ANIM_CHANNEL, **PAGE, "key_offset": integer(0, 1000000),
          "key_limit": integer(1, 100)}, ("owner", "name"), read_only=True),
    tool("apply_transform", "Bake transform channels into object data.",
         {**OBJECT, "location": FLAG, "rotation": FLAG, "scale": FLAG}, ("name",), destructive=True),
    tool("rename_object", "Rename object and optional data. Returns exact name.",
         {**OBJECT, "new_name": text(), "rename_data": FLAG}, ("name", "new_name")),
    tool("set_object_visibility", "Set view/render visibility, display type or in-front.",
         {**OBJECT, "hide_viewport": FLAG, "hide_render": FLAG, "show_in_front": FLAG,
          "display_type": choice("BOUNDS", "WIRE", "SOLID", "TEXTURED")}, ("name",)),
    tool("create_empty", "Create an empty with display shape and transform.",
         {**OBJECT, **TRANSFORM, "display_size": number(0.01, 100),
          "display_type": choice("PLAIN_AXES", "ARROWS", "SINGLE_ARROW", "CIRCLE", "CUBE", "SPHERE", "CONE")},
         ("name",)),
    tool("look_at", "Aim a local track axis at a world point or object.",
         {**OBJECT, "target": text(), "point": vector(), "track_axis": choice("X", "Y", "Z", "-X", "-Y", "-Z"),
          "up_axis": choice(*AXES)}, ("name",)),
    tool("add_constraint", "Add object constraint with target, influence, axes or limits.",
         {**OBJECT, "kind": choice("TRACK_TO", "DAMPED_TRACK", "COPY_LOCATION", "COPY_ROTATION", "COPY_SCALE",
                                  "LIMIT_LOCATION", "LIMIT_ROTATION", "LIMIT_SCALE", "CHILD_OF"),
          "target": text(), "influence": number(0, 1), "track_axis": choice("X", "Y", "Z", "-X", "-Y", "-Z"),
          "up_axis": choice(*AXES), "minimum": vector(), "maximum": vector()}, ("name", "kind")),
    tool("update_camera", "Edit optics, clipping or focus and optionally activate.",
         {**OBJECT, "lens_mm": number(1, 5000), "sensor_width": number(1, 1000), "sensor_height": number(1, 1000),
          "clip_start": number(.001, 100000), "clip_end": number(.002, 1000000), "ortho_scale": number(.001, 100000),
          "type": choice("PERSP", "ORTHO", "PANO"), "use_dof": FLAG, "focus_object": text(),
          "clear_focus": FLAG, "focus_distance": number(0, 100000), "f_stop": number(.1, 128), "make_active": FLAG},
         ("name",)),
    tool("update_light", "Edit light energy, color, size or beam.",
         {**OBJECT, "type": choice("POINT", "AREA", "SPOT", "SUN"), "energy": number(0, 1000000), "color": RGB,
          "size": number(.001, 10000), "spot_angle": number(1, 179), "spot_blend": number(0, 1),
          "sun_angle": number(0, 180)}, ("name",)),
    tool("update_material", "Edit Principled settings and preserve linked inputs.",
         {**OBJECT, **MATERIAL_FIELDS}, ("name",)),
    tool("assign_material", "Assign existing material to a slot.",
         {**OBJECT, "material": text(), "slot": integer(0, 63)}, ("name", "material")),
    tool("update_modifier", "Edit a modifier by exact name.",
         {**OBJECT, "modifier": text(), **MODIFIER_FIELDS}, ("name", "modifier")),
    tool("remove_modifier", "Remove a named modifier. Requires deletion.",
         {**OBJECT, "modifier": text()}, ("name", "modifier"), destructive=True),
    tool("mesh_edit", "Edit selected source mesh elements from Object Mode.",
         {**OBJECT, "operation": choice("EXTRUDE_FACES", "INSET_FACES", "BEVEL_EDGES", "SUBDIVIDE",
           "MERGE_BY_DISTANCE", "RECALC_NORMALS", "FLIP_NORMALS", "TRIANGULATE", "SMOOTH_VERTICES", "DELETE_FACES"),
          "selector": choice("ALL", "NORMAL", "BOX", "MATERIAL", "INDICES"),
          "normal": vector(-1, 1), "tolerance_degrees": number(0, 180),
          "box_min": vector(), "box_max": vector(), "material_index": integer(0, 32767),
          "indices": array(integer(0, 20000000), 1, 8192), "amount": number(-10, 10),
          "segments": integer(1, 8), "cuts": integer(1, 8)}, ("name", "operation"), destructive=True),
    tool("set_frame_range", "Set start, end or integer FPS.",
         {"start": FRAMES, "end": FRAMES, "fps": integer(1, 240)}),
    tool("keyframe_property", "Key a numeric, Boolean or enum RNA property.",
         {**ANIM_TARGET, **ANIM_CHANNEL, "frame": FRAMES, "group": text()}, ("owner", "name", "path", "frame")),
    tool("set_interpolation", "Set interpolation and easing on matching keys.",
         {**ANIM_TARGET, **ANIM_CHANNEL, "start": FRAMES, "end": FRAMES, "interpolation": choice(
          "CONSTANT", "LINEAR", "BEZIER", "SINE", "QUAD", "CUBIC", "QUART", "QUINT", "EXPO", "CIRC",
          "BACK", "BOUNCE", "ELASTIC"), "easing": choice("AUTO", "EASE_IN", "EASE_OUT", "EASE_IN_OUT")},
         ("owner", "name", "interpolation")),
    tool("delete_keyframes", "Delete channel keys in inclusive interval. Requires deletion.",
         {**ANIM_TARGET, **ANIM_CHANNEL, "start": FRAMES, "end": FRAMES},
         ("owner", "name", "path", "start", "end"), destructive=True),
    tool("save_blend", "Save to Export Folder. Omit file for in-place save.",
         {"file": PATH, "copy": FLAG, "overwrite": FLAG}, destructive=True),
    tool("export_object", "Export named or selected objects to Export Folder.",
         {"file": PATH, "format": choice(*FORMATS), "names": NAMES, "apply_modifiers": FLAG, "overwrite": FLAG},
         ("file", "format"), destructive=True),
    tool("import_file", "Import a mesh from Asset Folder.",
         {"file": PATH}, ("file",)),
    tool("append_from_blend", "Append named object, material, collection or node group.",
         {"file": PATH, "kind": choice("objects", "materials", "collections", "node_groups"), **OBJECT},
         ("file", "kind", "name")),
    tool("set_render_settings", "Set size, samples, denoising, transparency or format.",
         {"width": integer(4, 8192), "height": integer(4, 8192), "percentage": integer(1, 100),
          "samples": integer(1, 4096), "denoise": FLAG, "transparent": FLAG, "format": choice(*OUTPUT_FORMATS)}),
    tool("set_color_management", "Set view transform, look, exposure or gamma.",
         {"view_transform": text(), "look": text(), "exposure": number(-20, 20), "gamma": number(.01, 5)}),
    tool("uv_unwrap", "Unwrap mesh with chosen projection and restores selection and mode.",
         {**OBJECT, "method": choice("SMART_PROJECT", "CUBE", "SPHERE", "CYLINDER", "ANGLE_BASED"),
          "margin": number(0, .25)}, ("name", "method"), destructive=True),
    tool("scatter_objects", "Scatter seeded linked instances in a box or on a surface.",
         {**OBJECT, "count": integer(1, 500), "seed": integer(0, 2147483647), "box_min": vector(),
          "box_max": vector(), "surface": text(), "scale_min": number(.001, 100),
          "scale_max": number(.001, 100), "rotation_min": vector(-360, 360), "rotation_max": vector(-360, 360)},
         ("name", "count", "box_min", "box_max")),
    tool("create_array", "Array linked instances along world step or Z-axis ring.",
         {**OBJECT, "kind": choice("LINEAR", "RADIAL"), "count": integer(1, 500),
          "step": vector(), "center": vector(), "radius": number(.001, 10000), "angle": number(.01, 360)},
         ("name", "kind", "count")),
    tool("drop_to_surface", "Drop evaluated bounds onto a surface.",
         {"names": NAMES, "surface": text()}, ("names", "surface")),
    tool("measure_objects", "Read world bounds, center distances and overlaps.",
         {"names": array(text(), 1, 20), **PAGE}, ("names",), read_only=True),
    tool("render_animation", "Render PNG sequence to Export Folder. Poll the job.",
         {"file": PATH, "start": FRAMES, "end": FRAMES, "overwrite": FLAG}, ("file", "start", "end"), destructive=True),
    tool("convert_object", "Convert text or curve to mesh. Deletion needed if replacing.",
         {**OBJECT, "keep_original": FLAG}, ("name",), destructive=True),
    tool("purge_unused_data", "Delete bounded zero-user local datablocks by kind.",
         {"kind": choice("materials", "meshes", "images", "cameras", "lights", "collections", "actions",
                         "node_groups", "worlds"), "limit": integer(1, 100)}, ("kind",), destructive=True),
    tool("create_node_material", "Build an allowlisted shader graph from bounded JSON.",
         {**OBJECT, "spec": text(40000)}, ("name", "spec")),
    tool("create_armature", "Create named bones with head, tail, parent and roll.",
         {**OBJECT, **TRANSFORM, "bones": array({"type": "object", "properties": {
          **OBJECT, "head": vector(), "tail": vector(), "parent": text(), "roll": number(-360, 360)},
          "required": ["name", "head", "tail"]}, 1, 100)}, ("name", "bones")),
    tool("parent_with_weights", "Bind mesh to armature using explicit per-bone weights.",
         {**OBJECT, "armature": text(), "groups": array({"type": "object", "properties": {
          "bone": text(), "indices": array(integer(0, 20000000), 1, 4096), "weight": number(0, 1)},
          "required": ["bone", "indices", "weight"]}, 1, 100)}, ("name", "armature", "groups")),
    tool("pose_bone", "Set local pose and optionally key channels.",
         {**OBJECT, "bone": text(), **TRANSFORM, "frame": FRAMES}, ("name", "bone")),
    tool("add_bone_constraint", "Constrain a pose bone to an object or bone.",
         {**OBJECT, "bone": text(), "kind": choice("COPY_LOCATION", "COPY_ROTATION", "COPY_SCALE",
          "TRACK_TO", "DAMPED_TRACK", "CHILD_OF"), "target": text(), "target_bone": text(), "influence": number(0, 1)},
         ("name", "bone", "kind", "target")),
)
CAPTURE_SETTINGS = {
    "shading": choice("SOLID", "WIREFRAME", "MATERIAL", "RENDERED"),
    "overlays": array(choice("WIREFRAME", "FACE_ORIENTATION", "STATISTICS", "ORIGINS", "AXES",
                             "HIDE_GRID", "HIDE_OUTLINES"), 0, 7),
    "xray": FLAG,
}
CAPTURE_OPTIONS = {**CAPTURE_SETTINGS, "label_objects": FLAG, "max_labels": integer(1, 30),
                   "isolate": NAMES, "include_screen_positions": FLAG, **PAGE}
PROPERTY_OWNER = {"owner": choice("OBJECT", "OBJECT_DATA", "MATERIAL", "WORLD", "SCENE",
                                   "MODIFIER", "CONSTRAINT", "COLLECTION", "IMAGE"),
                  "name": text(), "sub_name": text()}
BATCH_STEP = {"type": "object", "properties": {"tool": text(), "arguments_json": text(100000)},
              "required": ["tool", "arguments_json"]}
ALIGN = choice("CENTER", "MIN", "MAX", "KEEP")
AXIS = choice(*AXES)
ELEMENT_SELECT = {"indices": array(integer(0, 5000000), 1, 2000), "box_min": vector(), "box_max": vector(),
                  "normal": vector(-1, 1), "tolerance_degrees": number(0, 180),
                  "material_index": integer(0, 32767)}
VERT_SELECT = {**ELEMENT_SELECT, "selector": choice("ALL", "SELECTED", "INDICES", "BOX", "NORMAL", "MATERIAL")}
EDGE_SELECT = {**ELEMENT_SELECT, "selector": choice("ALL", "SELECTED", "INDICES", "BOX", "NORMAL", "MATERIAL",
                                                   "ANGLE", "BOUNDARY"),
               "angle": number(0, 180)}
RIGID_FIELDS = {"collision_shape": choice("BOX", "SPHERE", "CAPSULE", "CYLINDER", "CONE", "CONVEX_HULL", "MESH"),
                "mass": number(.001, 10000), "friction": number(0, 1), "bounciness": number(0, 1)}
PHYSICS_KINDS = choice("RIGID_ACTIVE", "RIGID_PASSIVE", "COLLISION", "CLOTH", "SOFT_BODY")
TOOLS_220 = (
    tool("batch", "Preflight 1–25 calls in one undo step. Reference earlier results as $2.name or $last.name. STOP default. Excludes jobs, file writes or Python.",
         {"steps": array(BATCH_STEP, 1, 25), "on_error": choice("STOP", "CONTINUE"), "dry_run": FLAG}, ("steps",)),
    tool("list_properties", "Page RNA metadata and scalar values with optional nested struct path.",
         {**PROPERTY_OWNER, "path": PATH, "name_contains": text(), **PAGE}, ("owner",), read_only=True),
    tool("get_property", 'Read an RNA value by path, e.g. render.film_transparent or ["custom"].',
         {**PROPERTY_OWNER, "path": PATH}, ("owner", "path"), read_only=True),
    tool("set_property", "Set RNA or custom scalar/array from JSON. ID pointers use exact datablock names. Reports hard limits.",
         {**PROPERTY_OWNER, "path": PATH, "value_json": text(16000)}, ("owner", "path", "value_json")),
    tool("undo", "Undo Chat MCP edits, one by default. Force overrides the manual-change guard.",
         {"steps": integer(1, 10), "force": FLAG}),
    tool("redo", "Redo Chat MCP edits, one by default. Force overrides the manual-change guard.",
         {"steps": integer(1, 10), "force": FLAG}),
    tool("undo_history", "Page the bridge's tracked undo and redo entries.",
         PAGE, read_only=True),
    tool("get_selection", "Page selected object names with active object and mode.", PAGE, read_only=True),
    tool("set_selection", "Replace, add, remove or clear selection and optionally set the active object.",
         {"names": NAMES, "mode": choice("REPLACE", "ADD", "REMOVE", "CLEAR"), "active": text()}),
    tool("scene_tree", "Page collections and objects with parent and visibility. Defaults to a text outline.",
         {"root": text(), "format": choice("TEXT", "JSON"), "max_depth": integer(0, 32),
          "max_items": integer(1, 10000), **PAGE}, read_only=True),
    tool("find_objects", "Page objects by filters. Distance uses world origins.",
         {"types": array(text(32), 1, 16), "name_contains": text(), "collection": text(), "material": text(),
          "modifier_type": text(), "parent": text(), "selected_only": FLAG, "visible_only": FLAG,
          "near_point": vector(), "radius": number(0, 100000), "sort": choice("NAME", "DISTANCE"), **PAGE}, read_only=True),
    tool("scene_diff", "Snapshot or compare a scene. Reuse since and pass snapshot for subsequent pages.",
         {"since": text(40), "snapshot": text(40), **PAGE}, read_only=True),
    tool("place_relative", "Place evaluated group bounds beside target. Z up; FRONT is −Y. Gap is in Blender units.",
         {"names": NAMES, "target": text(), "relation": choice("ON_TOP", "BELOW", "LEFT", "RIGHT", "FRONT", "BEHIND"),
          "gap": number(0, 10000), "align_x": ALIGN, "align_y": ALIGN, "align_z": ALIGN},
         ("names", "target", "relation")),
    tool("align_objects", "Align evaluated min, center or max on a world axis.",
         {"names": NAMES, "axis": AXIS, "mode": choice("MIN", "CENTER", "MAX"),
          "reference": choice("FIRST", "LAST", "ACTIVE", "VALUE"), "value": number(-100000, 100000)}, ("names", "axis", "mode")),
    tool("distribute_objects", "Distribute bounds between first and last spatial endpoints on a world axis.",
         {"names": NAMES, "axis": AXIS, "mode": choice("EVEN_GAP", "EVEN_CENTER")}, ("names", "axis", "mode")),
    tool("transform_objects", "Transform around group, origin, point or object pivot. Skips listed descendants.",
         {"names": NAMES, "translate": vector(), "rotate_degrees": vector(-3600, 3600),
          "scale": vector(0.001, 1000), "pivot": choice("GROUP_CENTER", "WORLD_ORIGIN", "POINT", "OBJECT"),
          "point": vector(), "pivot_object": text(), "space": choice("WORLD", "LOCAL")}, ("names",)),
    tool("camera_frame_objects", "Fit evaluated bounds in perspective or orthographic camera with fractional margin per side.",
         {"names": NAMES, "camera": text(), "margin": number(0, .45), "adjust": choice("MOVE", "LENS")}, ("names",)),
    tool("objects_in_camera_view", "Page projected bounds, frame coverage and optional center-ray occluder.",
         {"names": NAMES, "camera": text(), "check_occlusion": FLAG, **PAGE}, read_only=True),
    tool("create_material_preset", "Build a procedural shader and optionally assign it to mesh objects.",
         {**OBJECT, "kind": choice("WOOD", "METAL_BRUSHED", "METAL_POLISHED", "GOLD", "GLASS", "PLASTIC",
          "RUBBER", "CONCRETE", "BRICK", "MARBLE", "FABRIC", "LEATHER", "GRASS", "WATER", "EMISSIVE"),
          "base_color": RGB, "scale": number(.01, 1000), "roughness": number(0, 1), "assign_to": NAMES}, ("kind",)),
    tool("create_lighting_rig", "Aim preset lights at an object or point. Replace matching bridge rigs with deletion enabled.",
         {"kind": choice("THREE_POINT", "STUDIO_SOFTBOX", "PRODUCT_TOP", "RIM", "SUN_OUTDOOR", "NIGHT"),
          "target": text(), "point": vector(), "distance": number(.1, 1000), "strength": number(.001, 100),
          "name_prefix": text(50), "replace_existing": FLAG}, ("kind",)),
    tool("create_turntable", "Make a seamless camera orbit or object spin, without a duplicated final frame.",
         {"target": text(), "frames": integer(4, 720), "radius": number(.01, 10000), "height": number(-10000, 10000),
          "camera": text(), "rotate": choice("CAMERA", "OBJECT"), "start_frame": FRAMES, "set_frame_range": FLAG}, ("target",)),
    tool("validate_scene", "Run bounded scene checks and page findings.",
         {"checks": array(choice("CAMERA", "LIGHTS", "SCALE", "MATERIALS", "TEXTURES", "UNUSED_DATA",
          "NORMALS", "OVERLAP", "NAMING", "ANIMATION_RANGE", "RENDER_SETTINGS", "POLY_COUNT"), 1, 12),
          "max_issues": integer(1, 100), **PAGE}, read_only=True),
    tool("read_notes", "Read a page of saved Chat MCP Notes.", {"offset": integer(0, 20000), "limit": integer(1, 5000)}, read_only=True),
    tool("write_notes", "Replace or append saved notes. Up to 20,000 characters total.",
         {"body": {"type": "string", "minLength": 0, "maxLength": 20000}, "mode": choice("REPLACE", "APPEND")}, ("body",)),
    tool("settle_physics", "Simulate isolated rigid bodies and apply only their final transforms.",
         {"names": array(text(), 1, 40), "ground_names": array(text(), 1, 20), "frames": integer(2, 300),
          **RIGID_FIELDS}, ("names", "ground_names")),
    tool("add_physics", "Add rigid body, collision, cloth or soft body to a mesh.",
         {**OBJECT, "kind": PHYSICS_KINDS, **RIGID_FIELDS}, ("name", "kind")),
    tool("remove_physics", "Remove the named physics setup. Requires deletion.",
         {**OBJECT, "kind": PHYSICS_KINDS, "modifier": text()}, ("name", "kind"), destructive=True),
    tool("bake_physics", "Bake the scene's rigid-body point cache in memory. Poll or cancel by job ID.",
         {"kind": choice("RIGID_BODY"), "start_frame": integer(1, 100000), "end_frame": integer(1, 100000)}),
    tool("mark_edges", "Mark seam, sharp, crease or bevel weight on selected source edges.",
         {**OBJECT, **EDGE_SELECT, "mark": choice("SEAM", "SHARP", "CREASE", "BEVEL_WEIGHT"),
          "value": number(0, 1), "clear": FLAG}, ("name", "mark")),
    tool("create_shape_key", "Add a relative shape key; creates Basis if needed.",
         {**OBJECT, "key": text(), "from_mix": FLAG}, ("name", "key")),
    tool("set_shape_key", "Set shape-key value, sliders, mute or relative key.",
         {**OBJECT, "key": text(), "value": number(-10, 10), "slider_min": number(-10, 10),
          "slider_max": number(-10, 10), "mute": FLAG, "relative_key": text()}, ("name", "key")),
    tool("displace_shape_key", "Offset source vertices in a shape key, with optional local falloff from selection.",
         {**OBJECT, "key": text(), **VERT_SELECT, "offset": vector(), "falloff_radius": number(.0001, 10000)}, ("name", "key", "offset")),
    tool("remove_shape_key", "Remove a shape key. Requires deletion.",
         {**OBJECT, "key": text()}, ("name", "key"), destructive=True),
    tool("add_geometry_nodes", "Add an editable Geometry Nodes preset.",
         {**OBJECT, "preset": choice("SCATTER_ON_SURFACE", "GRID_ARRAY", "CURVE_TO_PIPE", "NOISE_DISPLACE"),
          "instance": text()}, ("name", "preset")),
    tool("set_geometry_nodes_input", "Set a preset input using JSON.",
         {**OBJECT, "modifier": text(), "input": text(), "value_json": text(1000)}, ("name", "input", "value_json")),
    tool("set_viewport_overlays", "Set viewport shading, overlay flags or X-ray persistently.",
         CAPTURE_SETTINGS),
    tool("setup_studio", "Compose a floor or cyclorama, light rig and framed camera.",
         {"target": text(), "name_prefix": text(40), "floor": choice("PLANE", "CYCLORAMA"),
          "base_color": RGB, "margin": number(.02, .4)}, ("target",)),
)
NEW_TOOLS += TOOLS_220

TOOLS = {
    entry["name"]: entry
    for entry in (
        tool("capture_viewport", "Capture the graphical 3D viewport as an MCP image.",
             {"width": integer(64, 1920)}, read_only=True),
        tool("render_preview", "Render a low-sample camera preview. Default width: 800.",
             {"width": integer(64, 1600), "height": integer(64, 1600), "samples": integer(1, 32)}, read_only=True),
        tool("render_image", "Render camera PNG at scene resolution by default. Maximum 4096 per side.", {
             "width": integer(16, 4096), "height": integer(16, 4096), "samples": integer(1, 4096), "denoise": {"type":"boolean"}}, read_only=True),
        tool("get_job_result", "Poll a render, physics or Python job by ID.",
             {"job_id": text(32), "cancel": FLAG}, ("job_id",), read_only=True),
        tool("set_viewport_camera", "Aim, frame or shade the viewport. Azimuth/elevation use absolute degrees.", {
             "target": vector(), "frame_object": text(), "distance": number(0.01, 100000),
             "azimuth": number(-360, 360), "elevation": number(-89.9, 89.9),
             "view": choice("PERSP", "ORTHO", "CAMERA"),
             "shading": choice("SOLID", "MATERIAL", "RENDERED", "WIREFRAME")}),
        tool("execute_python", "Submit code for local review with Python permission. Poll the job for output.", {
             "code": {**text(60000), "description": "Multiline Blender Python source."}}, ("code",), destructive=True),
        tool("set_material_nodes", "Assign Principled material with linear RGB, transmission, emission or two-color noise.", {
             **OBJECT, "material_name": text(), "color": vector(0, 1), "roughness": number(0, 1),
             "metallic": number(0, 1), "transmission": number(0, 1), "ior": number(1, 4),
             "emission": vector(0, 1), "emission_strength": number(0, 1000),
             "noise_color": vector(0, 1), "noise_scale": number(0.01, 1000)}, ("name",), destructive=True),
        tool("assign_texture", "Assign an image datablock or Asset Folder file using mesh UVs.", {
             **OBJECT, "image": text(), "file": text(500), "material_name": text()}, ("name",), destructive=True),
        tool("list_assets", "List images, collections or Asset Folder files.", {
             "kind": choice("images", "collections", "files"), "folder": text(500), "name_contains": text(), "offset": integer(0, 1000000)},
             ("kind",), read_only=True),
        tool("create_collection", "Create a collection under the root or named parent.",
             {**OBJECT, "parent": text()}, ("name",)),
        tool("move_to_collection", "Move an object into a scene collection.",
             {**OBJECT, "collection": text()}, ("name", "collection"), destructive=True),
        tool("set_parent", "Set or clear parent. Keeps world transform by default.", {**OBJECT, "parent": text(), "keep_world": {"type":"boolean"}},
             ("name",), destructive=True),
        tool("create_curve", "Create a 3D polyline or Bézier curve. Bevel adds thickness.", {
             **OBJECT, "points": array(vector(), 2, 3000), "kind": choice("BEZIER", "POLY"),
             "cyclic": {"type":"boolean"}, "bevel_depth": number(0, 100), **TRANSFORM}, ("name", "points")),
        tool("create_text", "Create editable 3D text.", {**OBJECT, "body": text(4000),
             "size": number(0.001, 100), "extrude": number(0, 100), "bevel_depth": number(0, 10), **TRANSFORM},
             ("name", "body")),
        tool("join_objects", "Join meshes into the first one. Requires deletion.",
             {"names": array(text(), 2, 100)}, ("names",), destructive=True),
        tool("apply_modifier", "Bake a named modifier into the mesh.",
             {**OBJECT, "modifier": text()}, ("name", "modifier"), destructive=True),
        tool("set_origin", "Move origin to geometry, bounds center or cursor.",
             {**OBJECT, "mode": choice("GEOMETRY", "BOUNDS", "CURSOR")}, ("name", "mode"), destructive=True),
        tool("boolean_operation", "Add or apply an exact Boolean and keep the operand.", {
             **OBJECT, "operand": text(), "operation": choice("UNION", "DIFFERENCE", "INTERSECT"),
             "apply": {"type":"boolean"}}, ("name", "operand", "operation")),
        tool("shade_auto_smooth", "Smooth faces and mark sharp edges by angle.", {
             **OBJECT, "angle": number(0, 180)}, ("name",), destructive=True),
        tool("set_world_background", "Set linear RGB, procedural sky or HDRI from Asset Folder/image.",
             {"mode": choice("COLOR", "SKY", "HDRI"), "color": vector(0, 1), "strength": number(0, 1000),
              "image": text(), "file": text(500), "sun_elevation": number(0, 90)}, ("mode",), destructive=True),
        tool("set_render_engine", "Select Cycles or installed EEVEE and optional samples.",
             {"engine": choice("CYCLES", "EEVEE"), "samples": integer(1, 4096)}, ("engine",)),
        tool("scene_info", "Read scene, camera, frame range and permissions.",
             read_only=True),
        tool("list_objects", "Page objects by name or type.", {
            "offset": integer(0, 1000000), "limit": integer(1, 100), "name_contains": text(),
            "object_type": text(30),
        }, read_only=True),
        tool("inspect_object", "Read transforms, mesh counts, materials and modifiers.",
             OBJECT, ("name",), read_only=True),
        tool("create_primitive", "Create a mesh. Default cube width and cylinder/cone height: 2 units.", {
            "kind": choice("cube", "sphere", "cylinder", "cone", "plane", "torus", "monkey", "icosphere", "circle", "grid", "ICOSPHERE", "CIRCLE", "GRID"),
            "segments": integer(3, 256), "rings": integer(3, 256), "radius": number(.001, 1000),
            "depth": number(.001, 1000), "major_radius": number(.001, 1000), "minor_radius": number(.001, 1000),
            "subdivisions": integer(2, 128), "size": number(.001, 1000),
            **OBJECT, **TRANSFORM,
        }, ("kind",)),
        tool("create_mesh", "Create mesh from XYZ vertices and zero-based triangle/quad faces with outward CCW winding.", {
            **OBJECT, "vertices": array(vector(), 3, 3000),
            "faces": array(array(integer(0, 2999), 3, 4), 1, 3000), **TRANSFORM,
        }, ("name", "vertices", "faces")),
        tool("set_object_transform", "Set supplied local transform channels. Rotations use XYZ degrees.", {**OBJECT, **TRANSFORM}, ("name",)),
        tool("duplicate_object", "Copy an object and its data with optional transforms.", {
            **OBJECT, "new_name": text(), **TRANSFORM,
        }, ("name", "new_name")),
        tool("set_material", "Replace mesh slots with one new linear-RGB Principled material.", {
            **OBJECT, "material_name": text(), "color": vector(0, 1),
            "roughness": number(0, 1), "metallic": number(0, 1),
        }, ("name", "color"), destructive=True),
        tool("set_smooth_shading", "Set smooth shading on every mesh face.", {
            **OBJECT, "smooth": {"type": "boolean"},
        }, ("name", "smooth")),
        tool("add_modifier", "Add modifier. Amount controls bevel/solidify; levels controls subdivision.", {
            **OBJECT, "kind": choice("bevel", "subdivision", "solidify", "weighted_normals", "ARRAY", "MIRROR", "DECIMATE", "REMESH",
                "SCREW", "WIREFRAME", "DISPLACE", "SIMPLE_DEFORM", "SHRINKWRAP", "TRIANGULATE", "EDGE_SPLIT", "LATTICE", "CURVE"),
            **MODIFIER_FIELDS,
        }, ("name", "kind")),
        tool("create_light", "Aim a light if target supplied. Power is W except for sun. Area size is side length.", {
            **OBJECT, "kind": choice("point", "sun", "spot", "area"), "energy": number(0, 100000),
            "location": vector(), "target": vector(), "color": vector(0, 1), "size": number(0.01, 100),
        }, ("name", "kind")),
        tool("create_camera", "Create and activate a camera aimed at target.", {
            **OBJECT, "location": vector(), "target": vector(), "lens_mm": number(10, 250),
        }, ("name", "location", "target")),
        tool("keyframe_transform", "Set transform channels and insert keys at a frame.", {**OBJECT, "frame": integer(-100000, 100000), **TRANSFORM}, ("name", "frame"),
             destructive=True),
        tool("set_frame", "Set the timeline frame.", {
            "frame": integer(-100000, 100000),
        }, ("frame",)),
        tool("delete_object", "Delete a scene object. Requires deletion permission.",
             OBJECT, ("name",), destructive=True),
    )
}


TOOLS.update((item["name"], item) for item in NEW_TOOLS)
for capture in ("capture_views", "capture_viewport"):
    TOOLS[capture]["inputSchema"]["properties"].update(CAPTURE_OPTIONS)

LONG_TOOLS = {"set_viewport_camera", "capture_viewport", "render_image", "render_preview",
              "execute_python", "capture_views", "analyze_mesh", "mesh_edit", "save_blend",
              "export_object", "import_file", "append_from_blend", "uv_unwrap", "render_animation", "settle_physics", "bake_physics"}
PROFILES = ("ALL", "CORE", "MODELING", "ANIMATION", "PRESENTATION")
PROFILE_TOOLS = {
    "CORE": set("""create_primitive create_empty duplicate_object delete_object rename_object set_object_transform
        get_selection set_selection find_objects scene_diff undo_history place_relative align_objects
        transform_objects camera_frame_objects objects_in_camera_view validate_scene""".split()),
    "ANIMATION": set("""set_frame set_frame_range keyframe_transform keyframe_property delete_keyframes
        set_interpolation inspect_animation create_turntable create_armature parent_with_weights pose_bone
        add_bone_constraint add_constraint settle_physics add_physics remove_physics bake_physics create_shape_key set_shape_key displace_shape_key remove_shape_key""".split()),
    "PRESENTATION": set("""capture_viewport render_preview render_image set_viewport_camera
        set_viewport_overlays create_camera update_camera create_light update_light set_material assign_material
        update_material inspect_material create_node_material set_material_nodes assign_texture
        set_world_background set_render_engine set_render_settings set_color_management create_material_preset
        create_lighting_rig create_turntable setup_studio camera_frame_objects objects_in_camera_view import_file
        append_from_blend save_blend export_object render_animation list_assets list_datablocks validate_scene""".split()),
}
ALWAYS = set("""scene_info list_objects inspect_object get_job_result batch undo redo capture_views
    get_property set_property list_properties scene_tree""".split())
PROFILE_TOOLS["MODELING"] = (TOOLS.keys() - PROFILE_TOOLS["ANIMATION"] - PROFILE_TOOLS["PRESENTATION"]
    - {"execute_python"}) | set("""create_empty create_primitive assign_material list_datablocks
    list_assets create_shape_key set_shape_key displace_shape_key remove_shape_key add_constraint""".split())
TOOL_GROUPS = {name: frozenset({"ALL"} | {profile for profile, members in PROFILE_TOOLS.items()
                if name in members or name in ALWAYS}) for name in TOOLS}


def tool_is_visible(name, profile):
    return profile in TOOL_GROUPS.get(name, ())


def _compact_schema(value):
    # The dispatcher still enforces nonempty text. The repetitive wire constraint
    # adds no information to a connector discovering which arguments to supply.
    if isinstance(value, dict):
        return {key: _compact_schema(item) for key, item in value.items()
                if not (key == "minLength" and item == 1)}
    if isinstance(value, list):
        return [_compact_schema(item) for item in value]
    return value


def tools_for_profile(profile):
    visible = []
    for name, tool in TOOLS.items():
        if not tool_is_visible(name, profile):
            continue
        entry = {key: value for key, value in tool.items() if key != "annotations"}
        entry["inputSchema"] = _compact_schema(entry["inputSchema"])
        if tool["annotations"]["readOnlyHint"]:
            entry["annotations"] = {"readOnlyHint": True}
        visible.append(entry)
    return visible


TOOLS["execute_python"]["annotations"]["openWorldHint"] = True


def validate(value, schema, path="arguments"):
    kind = schema["type"]
    if kind == "object":
        if not isinstance(value, dict):
            raise ValueError(f"{path} must be an object.")
        properties = schema["properties"]
        unexpected = value.keys() - properties.keys()
        if unexpected:
            raise ValueError(f"Unknown fields in {path}: {', '.join(sorted(unexpected))}.")
        for name in schema["required"]:
            if name not in value:
                raise ValueError(f"{path}.{name} is required.")
        for name, item in value.items():
            validate(item, properties[name], f"{path}.{name}")
    elif kind == "array":
        if not isinstance(value, list) or not schema["minItems"] <= len(value) <= schema["maxItems"]:
            raise ValueError(f"{path} must be an array with {schema['minItems']}–{schema['maxItems']} entries.")
        for index, item in enumerate(value):
            validate(item, schema["items"], f"{path}[{index}]")
    elif kind == "string":
        allow_empty = schema.get("minLength") == 0
        if (not isinstance(value, str) or (not allow_empty and not value.strip())
                or any(ord(char) < 32 and not (path in ("arguments.code", "arguments.body")
                                              and char in "\r\n\t") for char in value)):
            raise ValueError(f"{path} must contain text without control characters.")
        if "enum" in schema and value not in schema["enum"]:
            raise ValueError(f"{path} must be one of {', '.join(schema['enum'])}.")
        if len(value) > schema.get("maxLength", 100):
            raise ValueError(f"{path} is too long.")
    elif kind == "boolean":
        if type(value) is not bool:
            raise ValueError(f"{path} must be true or false.")
    else:
        valid_type = type(value) is int if kind == "integer" else type(value) in (int, float)
        if not valid_type or not schema["minimum"] <= value <= schema["maximum"] or not math.isfinite(value):
            raise ValueError(f"{path} must be a {kind} from {schema['minimum']} to {schema['maximum']}.")


def check_arguments(name, arguments):
    if not isinstance(name, str) or name not in TOOLS:
        raise ValueError("Unknown Blender tool. Call tools/list to discover available tools.")
    validate(arguments, TOOLS[name]["inputSchema"])
    check_combinations(name, arguments)


def check_combinations(name, arguments, check_geometry=True):
    if name in ("set_object_transform", "keyframe_transform") and not TRANSFORM.keys() & arguments.keys():
        raise ValueError("Provide a location, rotation_degrees, or scale.")
    if name == "assign_texture" and ("image" in arguments) == ("file" in arguments):
        raise ValueError("Supply either image or file for the texture.")
    if check_geometry and name == "create_mesh":
        vertex_count = len(arguments["vertices"])
        for index, face in enumerate(arguments["faces"]):
            if max(face) >= vertex_count or len(set(face)) != len(face):
                raise ValueError(f"Face {index} must contain distinct, valid vertex indices.")
