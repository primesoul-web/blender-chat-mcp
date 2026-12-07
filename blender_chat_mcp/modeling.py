"""Scene, shading and modeling operations on the Blender main thread."""
from contextlib import contextmanager
from math import radians
from pathlib import Path

import bpy
from mathutils import Matrix

from .scene import editable_mesh, get_editable_object, get_object, link, object_identity, transform


def scene_collections(scene):
    stack, seen = [scene.collection], set()
    while stack:
        item = stack.pop()
        if item not in seen:
            seen.add(item)
            yield item
            stack.extend(item.children)


def collection(scene, name):
    if name is None or name == scene.collection.name:
        return scene.collection
    item = next((c for c in scene_collections(scene) if c.name == name), None)
    if item is None:
        raise ValueError(f"Unknown scene collection: {name}")
    return item


IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".tga", ".hdr", ".exr", ".webp"}


def asset_path(context, relative):
    folder = context.preferences.addons[__package__].preferences.asset_folder
    if not folder:
        raise ValueError("Choose an Asset Folder in the add-on preferences to load external textures.")
    root = Path(bpy.path.abspath(folder)).resolve()
    part = Path(relative)
    if part.is_absolute() or part.drive:
        raise ValueError("Provide a path relative to the Asset Folder.")
    path = (root / part).resolve()
    if not path.is_relative_to(root):
        raise ValueError("The path must stay inside the Asset Folder.")
    return path


def image(context, args):
    if ("image" in args) == ("file" in args):
        raise ValueError("Choose one image datablock or one file in the Asset Folder.")
    if "file" in args:
        path = asset_path(context, args["file"])
        if not path.is_file() or path.suffix.lower() not in IMAGE_SUFFIXES:
            raise ValueError("Choose an existing image file with a supported extension.")
        return bpy.data.images.load(str(path), check_existing=True)
    item = bpy.data.images.get(args["image"])
    if item is None:
        raise ValueError("Choose an image from list_assets.")
    return item


def list_assets(context, args):
    if args["kind"] == "files":
        root = asset_path(context, ".")
        folder = asset_path(context, args.get("folder", "."))
        if not folder.is_dir():
            raise ValueError("Choose an existing asset directory.")
        items = (p.relative_to(root).as_posix() for p in folder.iterdir()
                 if p.is_file() and p.resolve().is_relative_to(root) and p.suffix.lower() in IMAGE_SUFFIXES)
    elif args["kind"] == "images":
        items = (item.name for item in bpy.data.images)
    else:
        items = (item.name for item in scene_collections(context.scene))
    names = sorted(name for name in items if args.get("name_contains", "").casefold() in name.casefold())
    offset = args.get("offset", 0)
    return {"names": names[offset:offset + 100], "total": len(names),
            "next_offset": offset + 100 if len(names) > offset + 100 else None}


def create_collection(context, args):
    parent = collection(context.scene, args.get("parent"))
    if parent.library:
        raise ValueError("Choose a local parent collection.")
    new = bpy.data.collections.new(args["name"])
    parent.children.link(new)
    return {"name": new.name, "parent": parent.name}


def move_to_collection(context, args):
    obj = get_editable_object(context.scene, args["name"])
    target = collection(context.scene, args["collection"])
    sources = list(obj.users_collection)
    if len(obj.users_scene) > 1 or any(c.library for c in (*sources, target)):
        raise ValueError("Moving shared-scene or linked objects needs local editing.")
    if obj.name not in target.objects:
        target.objects.link(obj)
    for source in sources:
        if source != target:
            source.objects.unlink(obj)
    return {"name": obj.name, "collection": target.name}


def set_parent(context, args):
    scene = context.scene
    obj = get_editable_object(scene, args["name"])
    parent = get_object(scene, args["parent"]) if "parent" in args else None
    ancestor = parent
    while ancestor:
        if ancestor == obj:
            raise ValueError("Parenting would create a cycle.")
        ancestor = ancestor.parent
    context.view_layer.update()
    world = obj.matrix_world.copy()
    inverse = Matrix.Identity(4)
    if parent and args.get("keep_world", True):
        inverse = parent.matrix_world.inverted()
    obj.parent = parent
    obj.parent_type = "OBJECT"
    obj.matrix_parent_inverse = inverse
    if args.get("keep_world", True):
        obj.matrix_basis = world
    context.view_layer.update()
    return {"name": obj.name, "parent": parent.name if parent else None}


def create_curve(context, args):
    data = bpy.data.curves.new(args["name"], "CURVE")
    data.dimensions = "3D"
    data.bevel_depth = args.get("bevel_depth", 0)
    data.bevel_resolution = 3
    spline = data.splines.new(args.get("kind", "BEZIER"))
    points = args["points"]
    if spline.type == "BEZIER":
        spline.bezier_points.add(len(points) - 1)
        for point, xyz in zip(spline.bezier_points, points):
            point.co = xyz
            point.handle_left_type = point.handle_right_type = "AUTO"
    else:
        spline.points.add(len(points) - 1)
        for point, xyz in zip(spline.points, points):
            point.co = (*xyz, 1)
    spline.use_cyclic_u = args.get("cyclic", False)
    obj = link(context, args["name"], data)
    transform(obj, args)
    return object_identity(obj)


def create_text(context, args):
    data = bpy.data.curves.new(args["name"], "FONT")
    data.body = args["body"]
    data.size = args.get("size", 1)
    data.extrude = args.get("extrude", 0)
    data.bevel_depth = args.get("bevel_depth", 0)
    obj = link(context, args["name"], data)
    transform(obj, args)
    return object_identity(obj)


def material(context, args):
    obj = get_editable_object(context.scene, args["name"])
    if obj.type != "MESH":
        raise ValueError("Choose a mesh for material assignment.")
    texture = image(context, args) if "file" in args or "image" in args else None
    mat = bpy.data.materials.new(args.get("material_name", obj.name + " Surface"))
    try:
        mat.use_nodes = True
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        shader = next(node for node in nodes if node.type == "BSDF_PRINCIPLED")
        color = (*args.get("color", (0.8, 0.8, 0.8)), 1)
        mat.diffuse_color = color
        shader.inputs["Base Color"].default_value = color
        shader.inputs["Roughness"].default_value = args.get("roughness", 0.5)
        shader.inputs["Metallic"].default_value = args.get("metallic", 0)
        shader.inputs["IOR"].default_value = args.get("ior", 1.45)
        transmission = "Transmission Weight" if "Transmission Weight" in shader.inputs else "Transmission"
        emission = "Emission Color" if "Emission Color" in shader.inputs else "Emission"
        shader.inputs[transmission].default_value = args.get("transmission", 0)
        shader.inputs[emission].default_value = (*args.get("emission", (0, 0, 0)), 1)
        shader.inputs["Emission Strength"].default_value = args.get("emission_strength", 1)
        if texture:
            tex = nodes.new("ShaderNodeTexImage")
            tex.image = texture
            tex.location = (-330, 230)
            links.new(tex.outputs["Color"], shader.inputs["Base Color"])
        elif "noise_color" in args or "noise_scale" in args:
            noise = nodes.new("ShaderNodeTexNoise")
            noise.inputs["Scale"].default_value = args.get("noise_scale", 5)
            noise.location = (-550, 200)
            ramp = nodes.new("ShaderNodeValToRGB")
            ramp.location = (-300, 200)
            ramp.color_ramp.elements[0].color = color
            ramp.color_ramp.elements[1].color = (*args.get("noise_color", (1, 1, 1)), 1)
            links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
            links.new(ramp.outputs["Color"], shader.inputs["Base Color"])
        mesh = editable_mesh(obj)
        mesh.materials.clear()
        mesh.materials.append(mat)
        for face in mesh.polygons:
            face.material_index = 0
    except Exception:
        if not mat.users:
            bpy.data.materials.remove(mat)
        raise
    return {"name": obj.name, "material": mat.name, "nodes": [n.name for n in nodes]}


def world(context, args):
    mode = args["mode"]
    environment = image(context, args) if mode == "HDRI" else None
    data = bpy.data.worlds.new("Chat " + mode.title())
    try:
        data.use_nodes = True
        nodes = data.node_tree.nodes
        background = next(n for n in nodes if n.type == "BACKGROUND")
        background.inputs["Strength"].default_value = args.get("strength", 1)
        background.inputs["Color"].default_value = (*args.get("color", (0.05, 0.05, 0.05)), 1)
        if mode != "COLOR":
            node = nodes.new("ShaderNodeTexEnvironment" if environment else "ShaderNodeTexSky")
            node.location = (-300, 0)
            if environment:
                node.image = environment
            else:
                node.sky_type = "NISHITA"
                node.sun_elevation = radians(args.get("sun_elevation", 35))
            data.node_tree.links.new(node.outputs["Color"], background.inputs["Color"])
        context.scene.world = data
    except Exception:
        if not data.users:
            bpy.data.worlds.remove(data)
        raise
    return {"world": data.name, "mode": mode}


@contextmanager
def selection(context, objects):
    layer = context.view_layer
    if any(layer.objects.get(o.name) != o or not o.visible_get(view_layer=layer) for o in objects):
        raise ValueError("The objects must be visible in the active view layer.")
    selected = [o.name for o in context.selected_objects]
    active = layer.objects.active.name if layer.objects.active else None
    for o in context.selected_objects:
        o.select_set(False)
    try:
        for o in objects:
            o.select_set(True)
        layer.objects.active = objects[0]
        with context.temp_override(active_object=objects[0], object=objects[0],
                                   selected_objects=objects, selected_editable_objects=objects):
            yield
    finally:
        for o in list(context.selected_objects):
            o.select_set(False)
        for name in selected:
            if layer.objects.get(name):
                layer.objects[name].select_set(True)
        layer.objects.active = layer.objects.get(active) if active else None


def finished(result):
    if "FINISHED" not in result:
        raise ValueError("Blender cancelled the operation. Check the object's mode and visibility.")


def mesh_object(scene, name):
    obj = get_editable_object(scene, name)
    if obj.type != "MESH":
        raise ValueError(f"{name} must be a mesh.")
    return obj


def join_objects(context, args):
    names = args["names"]
    if len(set(names)) != len(names):
        raise ValueError("Provide distinct mesh names.")
    objects = [mesh_object(context.scene, n) for n in names]
    if any(len(obj.users_scene) > 1 for obj in objects):
        raise ValueError("A join would affect another scene.")
    with selection(context, objects):
        editable_mesh(objects[0])
        finished(bpy.ops.object.join())
    return object_identity(objects[0])


def apply_modifier(context, args):
    obj = mesh_object(context.scene, args["name"])
    if obj.modifiers.get(args["modifier"]) is None:
        raise ValueError("Choose an existing modifier by name.")
    with selection(context, [obj]):
        editable_mesh(obj)
        finished(bpy.ops.object.modifier_apply(modifier=args["modifier"]))
    return {"name": obj.name, "applied": args["modifier"]}


def boolean_operation(context, args):
    obj = mesh_object(context.scene, args["name"])
    operand = mesh_object(context.scene, args["operand"])
    if obj == operand:
        raise ValueError("Choose two different mesh objects.")
    mod = obj.modifiers.new("Chat Boolean", "BOOLEAN")
    try:
        mod.operation = args["operation"]
        mod.solver = "EXACT"
        mod.object = operand
        if args.get("apply"):
            return apply_modifier(context, {"name": obj.name, "modifier": mod.name})
        return {"name": obj.name, "modifier": mod.name}
    except Exception:
        obj.modifiers.remove(mod)
        raise


def set_origin(context, args):
    obj = get_editable_object(context.scene, args["name"])
    with selection(context, [obj]):
        if obj.data and (obj.data.users > 1 or obj.data.library):
            obj.data = obj.data.copy()
        kind = "ORIGIN_CURSOR" if args["mode"] == "CURSOR" else "ORIGIN_GEOMETRY"
        finished(bpy.ops.object.origin_set(type=kind, center="BOUNDS" if args["mode"] == "BOUNDS" else "MEDIAN"))
    return object_identity(obj)


def shade_auto_smooth(context, args):
    mesh = editable_mesh(mesh_object(context.scene, args["name"]))
    angle = radians(args.get("angle", 30))
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    if hasattr(mesh, "set_sharp_from_angle"):
        mesh.set_sharp_from_angle(angle=angle)
    else:
        mesh.use_auto_smooth = True
        mesh.auto_smooth_angle = angle
    return {"name": args["name"], "angle": args.get("angle", 30)}


def sample_setting(scene):
    if scene.render.engine == "CYCLES":
        return scene.cycles, "samples"
    eevee = getattr(scene, "eevee", None)
    if scene.render.engine.startswith("BLENDER_EEVEE") and hasattr(eevee, "taa_render_samples"):
        return eevee, "taa_render_samples"
    return None, None


def set_render_engine(context, args):
    scene = context.scene
    old = scene.render.engine
    engine = "CYCLES" if args["engine"] == "CYCLES" else (
        "BLENDER_EEVEE_NEXT" if (4, 2) <= bpy.app.version[:2] < (5, 0) else "BLENDER_EEVEE")
    try:
        scene.render.engine = engine
    except TypeError:
        if args["engine"] != "EEVEE":
            raise
        scene.render.engine = "BLENDER_EEVEE_NEXT" if engine == "BLENDER_EEVEE" else "BLENDER_EEVEE"
    if "samples" in args:
        settings, key = sample_setting(scene)
        if settings is None:
            scene.render.engine = old
            raise ValueError("This engine version does not expose render samples through the supported setting.")
        setattr(settings, key, args["samples"])
    return {"engine": scene.render.engine}


OPERATIONS = {fn.__name__: fn for fn in (create_collection, move_to_collection, set_parent, create_curve,
    create_text, join_objects, apply_modifier, set_origin, boolean_operation, shade_auto_smooth, set_render_engine)}
OPERATIONS.update(set_material_nodes=material, assign_texture=material, set_world_background=world)

OPERATIONS["list_assets"] = list_assets
