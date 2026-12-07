"""Operations that run on Blender's main thread."""

import math

import bpy
from mathutils import Vector

from .tools import check_arguments


LIGHTS = {"point": "POINT", "sun": "SUN", "spot": "SPOT", "area": "AREA"}
MODIFIERS = {"bevel": "BEVEL", "subdivision": "SUBSURF", "solidify": "SOLIDIFY",
             "weighted_normals": "WEIGHTED_NORMAL"}
PRIMITIVES = {
    "cube": bpy.ops.mesh.primitive_cube_add,
    "sphere": bpy.ops.mesh.primitive_uv_sphere_add,
    "cylinder": bpy.ops.mesh.primitive_cylinder_add,
    "cone": bpy.ops.mesh.primitive_cone_add,
    "plane": bpy.ops.mesh.primitive_plane_add,
    "torus": bpy.ops.mesh.primitive_torus_add,
    "monkey": bpy.ops.mesh.primitive_monkey_add,
}


def get_object(scene, name):
    obj = scene.objects.get(name)
    if obj is None:
        raise ValueError(f"Object '{name}' is absent from the active scene. Use list_objects for exact names.")
    return obj


def get_editable_object(scene, name):
    obj = get_object(scene, name)
    if obj.library or obj.override_library:
        raise ValueError("Library-linked and library-override objects are read-only through this bridge.")
    return obj


def editable_mesh(obj):
    if obj.type != "MESH":
        raise ValueError("This operation needs a mesh object.")
    if obj.data.library or obj.data.users > 1:
        obj.data = obj.data.copy()
    return obj.data


def object_identity(obj):
    return {"name": obj.name, "type": obj.type}


def transform(obj, args):
    paths = []
    if "location" in args:
        obj.location = args["location"]
        paths.append("location")
    if "rotation_degrees" in args:
        obj.rotation_mode = "XYZ"
        obj.rotation_euler = [math.radians(axis) for axis in args["rotation_degrees"]]
        paths.append("rotation_euler")
    if "scale" in args:
        obj.scale = args["scale"]
        paths.append("scale")
    return paths


def direction(location, target):
    delta = Vector(target) - Vector(location)
    if delta.length < 0.0001:
        raise ValueError("Target and location must describe two different points.")
    return delta.to_track_quat("-Z", "Y").to_euler()


def inspect(obj):
    rotation = obj.rotation_euler
    if obj.rotation_mode == "QUATERNION":
        rotation = obj.rotation_quaternion.to_euler("XYZ")
    elif obj.rotation_mode == "AXIS_ANGLE":
        from mathutils import Quaternion
        angle, *axis = obj.rotation_axis_angle
        rotation = Quaternion(axis, angle).to_euler("XYZ")
    result = {
        **object_identity(obj),
        "location": list(obj.location), "scale": list(obj.scale),
        "rotation_degrees": [round(math.degrees(axis), 4) for axis in rotation],
        "dimensions": list(obj.dimensions),
        "parent": obj.parent.name if obj.parent else None,
        "materials": [slot.material.name if slot.material else None for slot in obj.material_slots],
        "modifiers": [{"name": item.name, "type": item.type} for item in obj.modifiers],
    }
    if obj.type == "MESH":
        result.update(vertices=len(obj.data.vertices), faces=len(obj.data.polygons))
    return result


def link(context, name, data):
    obj = bpy.data.objects.new(name, data)
    context.collection.objects.link(obj)
    return obj


def read_tool(context, name, args, edits, deletion):
    scene = context.scene
    if name == "scene_info":
        return {
            "name": scene.name, "object_count": len(scene.objects),
            "blend_file": bpy.path.basename(bpy.data.filepath) or None,
            "camera": scene.camera.name if scene.camera else None,
            "frame": scene.frame_current, "frame_start": scene.frame_start, "frame_end": scene.frame_end,
            "blender_version": bpy.app.version_string, "allow_edits": edits, "allow_deletion": deletion and edits,
        }
    if name == "list_objects":
        text = args.get("name_contains", "").casefold()
        object_type = args.get("object_type", "").upper()
        names = sorted((obj for obj in scene.objects
                        if text in obj.name.casefold() and (not object_type or obj.type == object_type)),
                       key=lambda obj: obj.name)
        offset, limit = args.get("offset", 0), args.get("limit", 50)
        return {"objects": [object_identity(obj) for obj in names[offset:offset + limit]],
                "total": len(names), "next_offset": offset + limit if offset + limit < len(names) else None}
    return inspect(get_object(scene, args["name"]))


def edit_tool(context, name, args):
    scene = context.scene
    if name == "create_primitive":
        kind = args["kind"].lower()
        selected = list(context.selected_objects)
        active = context.view_layer.objects.active
        from .meshops import primitive_options
        extras = {"icosphere": "primitive_ico_sphere_add", "circle": "primitive_circle_add", "grid": "primitive_grid_add"}
        op = PRIMITIVES.get(kind) or getattr(bpy.ops.mesh, extras[kind])
        options = primitive_options(op, kind, args)
        defaults = {"enter_editmode": False, "align": "WORLD", "location": (0, 0, 0), "rotation": (0, 0, 0)}
        # Some packaged add-mesh operators, including torus, omit enter_editmode.
        fields = op.get_rna_type().properties
        op(**{k: v for k, v in defaults.items() if k in fields}, **options)
        obj = context.object
        if "name" in args:
            obj.name = args["name"]
        transform(obj, args)
        obj.select_set(False)
        for previous in selected:
            previous.select_set(True)
        context.view_layer.objects.active = active
        return object_identity(obj)
    if name == "create_mesh":
        mesh = bpy.data.meshes.new(args["name"])
        try:
            mesh.from_pydata(args["vertices"], [], args["faces"])
            if mesh.validate(verbose=False):
                raise ValueError("Blender found invalid mesh geometry. Check for duplicate or malformed faces.")
            mesh.update()
            obj = link(context, args["name"], mesh)
        except Exception:
            if mesh.users == 0:
                bpy.data.meshes.remove(mesh)
            raise
        transform(obj, args)
        return object_identity(obj)
    if name == "create_camera":
        rotation = direction(args["location"], args["target"])
        data = bpy.data.cameras.new(args["name"])
        data.lens = args.get("lens_mm", 50)
        obj = link(context, args["name"], data)
        obj.location, obj.rotation_euler = args["location"], rotation
        scene.camera = obj
        return object_identity(obj)
    if name == "create_light":
        kind = args["kind"]
        location = args.get("location", (0, 0, 5))
        rotation = direction(location, args["target"]) if "target" in args else (0, 0, 0)
        data = bpy.data.lights.new(args["name"], LIGHTS[kind])
        data.energy = args.get("energy", 3 if kind == "sun" else 400)
        data.color = args.get("color", (1, 1, 1))
        if kind == "area":
            data.size = args.get("size", 3)
        obj = link(context, args["name"], data)
        obj.location, obj.rotation_euler = location, rotation
        return object_identity(obj)
    if name == "set_frame":
        scene.frame_set(args["frame"])
        return {"frame": scene.frame_current}

    obj = get_editable_object(scene, args["name"])
    if name == "duplicate_object":
        copy = obj.copy()
        if copy.data:
            copy.data = copy.data.copy()
        copy.name = args["new_name"]
        context.collection.objects.link(copy)
        transform(copy, args)
        return object_identity(copy)
    if name == "set_object_transform":
        transform(obj, args)
        context.view_layer.update()
        return inspect(obj)
    if name == "set_material":
        mesh = editable_mesh(obj)
        material = bpy.data.materials.new(args.get("material_name", obj.name + " Material"))
        material.use_nodes = True
        shader = next(node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
        color = (*args["color"], 1.0)
        material.diffuse_color = color
        shader.inputs["Base Color"].default_value = color
        shader.inputs["Roughness"].default_value = args.get("roughness", 0.5)
        shader.inputs["Metallic"].default_value = args.get("metallic", 0)
        mesh.materials.clear()
        mesh.materials.append(material)
        for face in mesh.polygons:
            face.material_index = 0
        return {"name": obj.name, "material": material.name}
    if name == "set_smooth_shading":
        mesh = editable_mesh(obj)
        for face in mesh.polygons:
            face.use_smooth = args["smooth"]
        return {"name": obj.name, "smooth": args["smooth"]}
    if name == "add_modifier":
        if obj.type != "MESH":
            raise ValueError("This operation needs a mesh object.")
        kind = args["kind"]
        from .meshops import MODIFIER_MAP, modifier_settings
        typ = MODIFIERS.get(kind, kind)
        if typ not in MODIFIER_MAP:
            raise ValueError("Unsupported modifier type.")
        try:
            modifier = obj.modifiers.new(kind.replace("_", " ").title(), typ)
        except (RuntimeError, TypeError) as exc:
            raise ValueError(f"{typ} is unavailable in this Blender version: {exc}") from exc
        try:
            settings = dict(args)
            if kind in MODIFIERS:
                # Older callers could supply either legacy parameter, even when the modifier ignored it.
                if kind not in ("bevel", "solidify"):
                    settings.pop("amount", None)
                if kind != "subdivision":
                    settings.pop("levels", None)
                if kind == "bevel":
                    settings.setdefault("amount", .05)
                    settings.setdefault("segments", 3)
                elif kind == "subdivision":
                    settings.setdefault("levels", 1)
                elif kind == "solidify" and "thickness" not in settings:
                    settings.setdefault("amount", .05)
            modifier_settings(context, obj, modifier, settings)
        except Exception:
            obj.modifiers.remove(modifier)
            raise
        return {"name": obj.name, "modifier": modifier.name, "type": modifier.type}
    if name == "keyframe_transform":
        channels = transform(obj, args)
        for channel in channels:
            obj.keyframe_insert(data_path=channel, frame=args["frame"], group="Transform")
        scene.frame_set(scene.frame_current)
        return {"name": obj.name, "frame": args["frame"], "channels": channels}
    if len(obj.users_scene) > 1 or any(collection.users > 1 for collection in obj.users_collection):
        raise ValueError("Deletion is limited to objects in unshared collections within this scene.")
    bpy.data.objects.remove(obj, do_unlink=True)
    return {"deleted": args["name"]}


BASE_READ_TOOLS = {"scene_info", "list_objects", "inspect_object"}
READ_ONLY_TOOLS = BASE_READ_TOOLS | {"capture_viewport", "render_preview", "render_image", "list_assets",
    "get_job_result", "capture_views", "list_datablocks", "inspect_material", "analyze_mesh",
    "inspect_animation", "measure_objects", "get_property", "list_properties", "undo_history",
    "get_selection", "scene_tree", "find_objects", "scene_diff", "objects_in_camera_view",
    "validate_scene", "read_notes"}
DELETION_TOOLS = {"delete_object", "join_objects", "delete_keyframes", "remove_modifier",
                  "purge_unused_data", "remove_shape_key", "remove_physics"}
FILE_WRITE_TOOLS = {"save_blend", "export_object", "render_animation"}


def authorize(context, name, args, edits, deletion, file_writes, preflight=False):
    if name in READ_ONLY_TOOLS:
        return
    if not edits:
        raise ValueError("Scene edits are locked. Enable Allow Scene Edits in the Blender Chat MCP panel.")
    if name in FILE_WRITE_TOOLS and not file_writes:
        raise ValueError("Enable Allow File Writes in the Blender Chat MCP panel.")
    from .meshops import DESTRUCTIVE_MESH_OPS
    if not deletion and (name in DELETION_TOOLS or
            name == "mesh_edit" and args.get("operation") in DESTRUCTIVE_MESH_OPS or
            name == "convert_object" and args.get("keep_original") is not True or
            name == "create_lighting_rig" and args.get("replace_existing", False)):
        raise ValueError("Enable Allow Deletion in the Blender Chat MCP panel to remove data.")
    if (preflight or name != "set_viewport_camera") and context.mode != "OBJECT":
        raise ValueError("Switch Blender to Object Mode before making remote scene edits.")


def perform(context, name, args, edits, deletion, file_writes=False):
    check_arguments(name, args)
    authorize(context, name, args, edits, deletion, file_writes)
    if name in BASE_READ_TOOLS:
        return read_tool(context, name, args, edits, deletion)

    from . import animation, awareness, fileio, geometry_presets, mesh_details, meshops, modeling, object_tools, physics, placement, presets, properties, scene_review, studio_tools, transactions, vision
    modules = (modeling, object_tools, meshops, animation, fileio, studio_tools, vision,
               transactions, properties, awareness, placement, presets, mesh_details, scene_review, physics, geometry_presets)
    for module in modules:
        handler = module.OPERATIONS.get(name)
        if handler:
            return handler(context, args)
    if name in READ_ONLY_TOOLS:
        raise ValueError("This tool is handled by the MCP bridge.")
    return edit_tool(context, name, args)
