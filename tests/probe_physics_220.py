import bpy
from mathutils import Matrix

context = bpy.context
old_scene = context.scene
probe = bpy.data.scenes.new("Test Rigid Sandbox")
print('world',bpy.types.RigidBodyWorld.bl_rna.properties.keys())
print('rigid',bpy.types.RigidBodyObject.bl_rna.properties.keys())
print('cache',bpy.types.PointCache.bl_rna.properties.keys())
for op in (bpy.ops.ptcache.bake, bpy.ops.ptcache.free_bake,
           bpy.ops.rigidbody.object_add, bpy.ops.rigidbody.object_remove,
           bpy.ops.rigidbody.world_remove):
    print(op.idname(),op.get_rna_type().properties.keys())
print('scene matrix', Matrix.Translation((0,0,0)))
def cube(name, z, width, height):
    verts = [(i*width,j*width,k*height) for i,j,k in [(-1,-1,-1),(-1,-1,1),(-1,1,-1),(-1,1,1),(1,-1,-1),(1,-1,1),(1,1,-1),(1,1,1)]]
    faces = [(0,1,3,2),(0,4,5,1),(0,2,6,4),(7,6,2,3),(7,3,1,5),(7,5,4,6)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts,[],faces)
    obj = bpy.data.objects.new(name,mesh)
    probe.collection.objects.link(obj)
    obj.location.z = z
    return obj

active, ground = cube("ProbeActive",5,.5,.5),cube("ProbeGround",-.1,5,.1)
layer = probe.view_layers[0]
with context.temp_override(scene=probe,view_layer=layer):
    print("override",context.scene.name,context.view_layer.name, context.window.scene.name)
    print('world_add',bpy.ops.rigidbody.world_add.poll(),bpy.ops.rigidbody.world_add())
    for body, kind in ((active,"ACTIVE"),(ground,"PASSIVE")):
        with context.temp_override(object=body,active_object=body,selected_objects=[body],selected_editable_objects=[body]):
            print("rigid-add",kind,bpy.ops.rigidbody.object_add.poll(),bpy.ops.rigidbody.object_add(type=kind))
            body.rigid_body.collision_shape = "BOX"
    print("collections",probe.rigidbody_world.collection.name,list(probe.rigidbody_world.collection.objects.keys()))
    for frame in range(1,65):
        probe.frame_set(frame)
        graph = context.evaluated_depsgraph_get()
        if frame in (1,10,34,64):
            print(frame,active.evaluated_get(graph).matrix_world.translation.z,active.location.z,old_scene.frame_current)
    cache = probe.rigidbody_world.point_cache
    with context.temp_override(point_cache=cache):
        print("bake poll",bpy.ops.ptcache.bake.poll(),bpy.ops.ptcache.free_bake.poll(), 'baked', cache.is_baked)
        print("bake_from_cache RNA",bpy.ops.ptcache.bake_from_cache.get_rna_type().properties.keys())
        print("bake_from_cache",bpy.ops.ptcache.bake_from_cache.poll(),bpy.ops.ptcache.bake_from_cache(),cache.is_baked,cache.info)
        print("cache free",bpy.ops.ptcache.free_bake(),cache.is_baked)
    owned_world = probe.rigidbody_world.collection
    print("world_remove",bpy.ops.rigidbody.world_remove(),probe.rigidbody_world,owned_world.users)
    for obj in (active,ground):
        mesh=obj.data
        bpy.data.objects.remove(obj,do_unlink=True)
        bpy.data.meshes.remove(mesh)
    print("collection count",owned_world.users)
    bpy.data.collections.remove(owned_world)
print("restored",context.scene == old_scene)
