"""Rigid-body tools and timer-driven, in-memory cache baking."""
import time

import bpy

from .object_tools import change_fields
from .placement import _apply
from .scene import get_editable_object, get_object, object_identity

RIGID = {"RIGID_ACTIVE": "ACTIVE", "RIGID_PASSIVE": "PASSIVE"}
MODIFIER_KINDS = {"COLLISION", "CLOTH", "SOFT_BODY"}
RIGID_FIELDS = {"collision_shape": "collision_shape", "mass": "mass", "friction": "friction",
                "bounciness": "restitution"}


def _operator(module, key, tool):
    try:
        operator = getattr(module, key)
        operator.get_rna_type()
    except (AttributeError, RuntimeError, KeyError) as exc:
        raise ValueError(f"{tool} requires a Blender version with {key}.") from exc
    return operator


def _run(operator, reason, **params):
    if not operator.poll() or "FINISHED" not in operator("EXEC_DEFAULT", False, **params):
        raise ValueError(reason)


def _body_op(context, obj, action, **params):
    with context.temp_override(object=obj, active_object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
        op = _operator(bpy.ops.rigidbody, "object_" + action, action + "_physics")
        _run(op, f"Blender could not {action} rigid body on {obj.name}.", **params)


def _mesh(context, name, editable=True):
    obj = (get_editable_object if editable else get_object)(context.scene, name)
    if obj.type != "MESH" or not obj.data.polygons:
        raise ValueError(f"{name} needs a mesh with faces.")
    return obj


def _world_editable(scene):
    world = scene.rigidbody_world
    if world and (world.point_cache.is_baked or world.point_cache.is_baking):
        raise ValueError("Free the current rigid-body bake in Blender before changing rigid bodies.")


def add_physics(context, args):
    obj = _mesh(context, args["name"])
    kind = args["kind"]
    params = [key for key in RIGID_FIELDS if key in args]
    if kind not in RIGID:
        if params:
            raise ValueError("Collision shape, mass, friction and bounciness options apply only to rigid bodies.")
        if any(mod.type == kind for mod in obj.modifiers):
            raise ValueError(f"{obj.name} already has a {kind} modifier.")
        fields = bpy.types.Modifier.bl_rna.properties["type"].enum_items
        if kind not in fields:
            raise ValueError(f"add_physics needs a Blender version with {kind} modifiers.")
        mod = obj.modifiers.new("Chat " + kind.replace("_", " ").title(), kind)
        return {**object_identity(obj), "physics": {"before": None, "after": mod.name}, "kind": kind}
    if obj.name not in context.view_layer.objects:
        raise ValueError("Rigid bodies need an object in the active view layer.")
    if obj.rigid_body:
        raise ValueError(f"{obj.name} already has a rigid body.")
    _world_editable(context.scene)
    changes = {}
    made_world = context.scene.rigidbody_world is None
    if params and "collision_shape" in args:
        prop = bpy.types.RigidBodyObject.bl_rna.properties["collision_shape"]
        if args["collision_shape"] not in prop.enum_items:
            raise ValueError("This Blender version lacks the requested collision shape.")
    try:
        _body_op(context, obj, "add", type=RIGID[kind])
        edits = [(obj.rigid_body, RIGID_FIELDS[key], args[key], key) for key in params]
        changes = change_fields(edits)
    except Exception:
        if obj.rigid_body:
            _body_op(context, obj, "remove")
        world = context.scene.rigidbody_world
        if made_world and world:
            collection = world.collection
            _run(_operator(bpy.ops.rigidbody, "world_remove", "add_physics"),
                 "Blender could not remove the temporary rigid-body world.")
            if collection is not None:
                bpy.data.collections.remove(collection)
        raise
    return {**object_identity(obj), "physics": {"before": None, "after": obj.rigid_body.type},
            "kind": kind, "changes": changes}


def remove_physics(context, args):
    obj = _mesh(context, args["name"])
    kind = args["kind"]
    if kind in RIGID:
        if "modifier" in args:
            raise ValueError("Rigid bodies do not take a modifier name.")
        if not obj.rigid_body or obj.rigid_body.type != RIGID[kind]:
            raise ValueError("The object does not have the requested rigid-body type.")
        _world_editable(context.scene)
        previous = obj.rigid_body.type
        _body_op(context, obj, "remove")
    else:
        mods = [mod for mod in obj.modifiers if mod.type == kind
                and ("modifier" not in args or mod.name == args["modifier"])]
        if len(mods) != 1:
            raise ValueError("Choose one matching physics modifier by exact modifier name.")
        previous = mods[0].name
        obj.modifiers.remove(mods[0])
    return {**object_identity(obj), "physics": {"before": previous, "after": None}, "kind": kind}


def settle_physics(context, args):
    names = list(dict.fromkeys(args["names"]))
    ground = list(dict.fromkeys(args["ground_names"]))
    if set(names) & set(ground):
        raise ValueError("Active and ground objects must be distinct.")
    objects = [_mesh(context, name) for name in names]
    floor = [_mesh(context, name, False) for name in ground]
    active_set = set(objects)
    for obj in objects:
        if obj.rigid_body or obj.constraints or obj.animation_data:
            raise ValueError(f"{obj.name} needs a static transform without an existing rigid body, animation or constraints.")
    for obj in [*objects, *floor]:
        parent = obj.parent
        while parent:
            if parent in active_set:
                raise ValueError("A simulated object cannot be a parent of another target or ground object.")
            parent = parent.parent
    if sum(len(obj.data.vertices) for obj in (*objects, *floor)) > 150000:
        raise ValueError("The simulation supports up to 150,000 input vertices in total.")
    original = context.scene
    count = args.get("frames", 60)
    context.view_layer.update()
    graph = context.evaluated_depsgraph_get()
    scratch = bpy.data.scenes.new("Chat MCP Physics Preview")
    layer = scratch.view_layers[0]
    proxies, meshes = [], []
    matrices = {}
    deadline = time.monotonic() + 40
    try:
        scratch.gravity = original.gravity
        scratch.use_gravity = original.use_gravity
        scratch.render.fps = original.render.fps
        scratch.render.fps_base = original.render.fps_base
        vertices = 0
        for obj in [*objects, *floor]:
            evaluated = obj.evaluated_get(graph)
            mesh = bpy.data.meshes.new_from_object(evaluated, depsgraph=graph)
            meshes.append(mesh)
            vertices += len(mesh.vertices)
            if not mesh.polygons or vertices > 250000:
                raise ValueError("Evaluated rigid bodies need faces and at most 250,000 total vertices.")
            clone = bpy.data.objects.new("Rigid Preview", mesh)
            proxies.append(clone)
            scratch.collection.objects.link(clone)
            clone.matrix_world = evaluated.matrix_world.copy()
        with context.temp_override(scene=scratch, view_layer=layer):
            _run(_operator(bpy.ops.rigidbody, "world_add", "settle_physics"),
                 "Blender could not create the temporary rigid-body world.")
            world = scratch.rigidbody_world
            world.point_cache.frame_start, world.point_cache.frame_end = 1, count
            for index, clone in enumerate(proxies):
                active = index < len(objects)
                _body_op(context, clone, "add", type="ACTIVE" if active else "PASSIVE")
                body = clone.rigid_body
                body.collision_shape = args.get("collision_shape", "CONVEX_HULL") if active else "MESH"
                body.friction = args.get("friction", .5)
                body.restitution = args.get("bounciness", 0)
                if active:
                    body.mass = args.get("mass", 1)
            for frame in range(1, count + 1):
                if time.monotonic() > deadline:
                    raise ValueError("Simulation exceeded 40 seconds. Use fewer frames or simpler collision geometry.")
                scratch.frame_set(frame)
            simulated = context.evaluated_depsgraph_get()
            matrices = {obj: clone.evaluated_get(simulated).matrix_world.copy()
                        for obj, clone in zip(objects, proxies)}
    finally:
        world = scratch.rigidbody_world
        temporary_collections = [c for c in (world.collection, world.constraints) if c] if world else []
        for clone in proxies:
            bpy.data.objects.remove(clone, do_unlink=True)
        bpy.data.scenes.remove(scratch)
        for collection in temporary_collections:
            bpy.data.collections.remove(collection)
        for mesh in meshes:
            bpy.data.meshes.remove(mesh)
    return {"frames": count, "ground": ground, **_apply(context, matrices)}


class RigidBake:
    def __init__(self, context, args):
        self.scene = context.scene
        world = self.scene.rigidbody_world
        if world is None or not world.enabled or not world.collection or not len(world.collection.objects):
            raise ValueError("Set up an enabled rigid-body world before baking.")
        self.cache = world.point_cache
        if self.cache.is_baked or self.cache.is_baking:
            raise ValueError("Free the existing rigid-body bake in Blender first.")
        if self.cache.use_external or self.cache.use_disk_cache:
            raise ValueError("bake_physics requires an in-memory rigid-body cache.")
        if len(world.collection.objects) > 100:
            raise ValueError("Bake at most 100 rigid bodies at once.")
        self.old_range = (self.cache.frame_start, self.cache.frame_end)
        self.old_frame = (self.scene.frame_current, self.scene.frame_subframe)
        self.start = args.get("start_frame", self.old_range[0])
        self.end = args.get("end_frame", self.old_range[1])
        if self.end <= self.start or self.end - self.start >= 300:
            raise ValueError("Choose an increasing bake range containing at most 300 frames.")
        self.next_frame = self.start
        self.expected_frame = self.old_frame
        self.deadline = time.monotonic() + 90
        self.started = False
        self.scene_name = self.scene.name

    def progress(self):
        return {"kind": "rigid_body", "completed": self.next_frame - self.start,
                "total": self.end - self.start + 1}

    def advance(self, context):
        if context.scene != self.scene or context.mode != "OBJECT":
            raise ValueError("The active scene or mode changed during the rigid-body bake.")
        if not self.scene.rigidbody_world or self.scene.rigidbody_world.point_cache != self.cache:
            raise ValueError("The scene's rigid-body cache changed during the bake.")
        if self.cache.use_disk_cache or self.cache.use_external or self.cache.is_baked:
            raise ValueError("The cache settings changed during the rigid-body bake.")
        current = self.scene.frame_current, self.scene.frame_subframe
        if current != self.expected_frame:
            raise ValueError("The timeline changed during the rigid-body bake.")
        if time.monotonic() > self.deadline:
            raise ValueError("The rigid-body bake exceeded 90 seconds.")
        if not self.started:
            self.cache.frame_start = min(self.start, self.cache.frame_end)
            self.cache.frame_end = self.end
            self.cache.frame_start = self.start
            self.started = True
        until = min(self.end + 1, self.next_frame + 3)
        while self.next_frame < until:
            self.scene.frame_set(self.next_frame)
            self.expected_frame = self.next_frame, 0
            self.next_frame += 1
        return self.next_frame > self.end

    def commit(self, context):
        with context.temp_override(point_cache=self.cache):
            op = _operator(bpy.ops.ptcache, "bake_from_cache", "bake_physics")
            _run(op, "Blender could not seal the calculated rigid-body cache.")
        if not self.cache.is_baked:
            raise ValueError("Blender did not mark the rigid-body cache as baked.")
        self.scene.frame_set(self.old_frame[0], subframe=self.old_frame[1])
        return {"status": "complete", "baked": True, "scene": self.scene_name, "start_frame": self.start,
                "end_frame": self.end, **self.progress()}

    def cancel(self, context):
        if not self.started:
            return
        try:
            with context.temp_override(scene=self.scene, view_layer=self.scene.view_layers[0], point_cache=self.cache):
                op = _operator(bpy.ops.ptcache, "free_bake", "bake_physics")
                if op.poll():
                    op("EXEC_DEFAULT", False)
            start, end = self.old_range
            self.cache.frame_start = min(start, self.cache.frame_end)
            self.cache.frame_end = end
            self.cache.frame_start = start
            if (self.scene.frame_current, self.scene.frame_subframe) == self.expected_frame:
                self.scene.frame_set(self.old_frame[0], subframe=self.old_frame[1])
        except ReferenceError:
            # Loading or undo may already have replaced the scene.
            pass


def bake_physics(context, args):
    from . import runtime
    if runtime.bake_commit is not None:
        return runtime.bake_commit.commit(context)
    return RigidBake(context, args)


OPERATIONS = {fn.__name__: fn for fn in (add_physics, remove_physics, settle_physics, bake_physics)}
