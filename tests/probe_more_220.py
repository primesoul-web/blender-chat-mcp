import bpy
from mathutils import Matrix, Vector, Euler
import bmesh
import mathutils.kdtree
from bpy_extras import object_utils
ctx = bpy.context
print('camera projection',object_utils.world_to_camera_view.__doc__)
print('matrix', Matrix.LocRotScale.__doc__, Matrix.to_4x4.__doc__, Vector.to_track_quat.__doc__)
print('context functions',ctx.view_layer.update.__doc__, ctx.scene.objects.get.__doc__)
print('view properties',list(bpy.types.SpaceView3D.bl_rna.properties.keys()),list(bpy.types.View3DOverlay.bl_rna.properties.keys()),list(bpy.types.View3DShading.bl_rna.properties.keys()))
print('undo item',bpy.ops.ed.undo_history.get_rna_type().properties['item'].type)
print('updates',list(bpy.types.DepsgraphUpdate.bl_rna.properties.keys()))
print('shader node enums', [(kind, field, getattr(bpy.types,kind).bl_rna.properties[field].enum_items.keys()) for kind,field in [('ShaderNodeTexWave','bands_direction'),('ShaderNodeVectorMath','operation')]])
print('rig',list(bpy.types.AreaLight.bl_rna.properties.keys()), list(bpy.types.SunLight.bl_rna.properties.keys()))
print('keys', bpy.types.Object.bl_rna.functions['shape_key_add'].parameters.keys(), list(bpy.types.ShapeKey.bl_rna.properties.keys()))
print('bm', [name for name in dir(bmesh.types.BMEdge) if not name.startswith('_')])
for cls, attrs in [(bpy.types.Text,'use_module use_fake_user'), (bpy.types.MeshEdge,'use_seam use_edge_sharp'),(bpy.types.MeshVertex,'select normal co'),(bpy.types.Camera,'sensor_fit dof')]:
 print(cls,[(a,a in cls.bl_rna.properties) for a in attrs.split()])
print('curves',[(p,p in bpy.types.FCurve.bl_rna.properties) for p in ['modifiers','extrapolation','keyframe_points']])
print('fcurve modifiers',bpy.types.FCurveModifiers.bl_rna.functions['new'].parameters.keys())
print('kd', mathutils.kdtree.KDTree.find.__doc__)
print('selection', bpy.context.object.select_set.__doc__)
