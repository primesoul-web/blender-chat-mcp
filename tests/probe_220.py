import bpy
import bmesh
from bpy_extras import object_utils, view3d_utils
from mathutils import Matrix
from inspect import signature

for cls, names in {
    bpy.types.ID: 'session_uid is_editable name_full animation_data library override_library',
    bpy.types.Context: 'temp_override evaluated_depsgraph_get window area region mode view_layer selected_objects',
    bpy.types.Object: 'bound_box evaluated_get matrix_world matrix_parent_inverse parent users_collection hide_get hide_set visible_get show_name hide_viewport hide_render hide_select select_get select_set shape_key_add shape_key_remove keyframe_insert animation_data_clear rigid_body',
    bpy.types.Scene: 'ray_cast frame_set rigidbody_world objects collection camera frame_start frame_end',
    bpy.types.Camera: 'view_frame type lens ortho_scale clip_start clip_end shift_x shift_y',
    bpy.types.ViewLayer: 'update objects layer_collection',
    bpy.types.View3DOverlay: 'show_overlays show_wireframes show_face_orientation show_stats show_extras show_object_origins show_object_origins_all show_axis_x show_axis_y show_axis_z show_floor show_ortho_grid',
    bpy.types.View3DShading: 'type show_xray show_xray_wireframe',
    bpy.types.SpaceView3D: 'show_object_outline overlay shading',
    bpy.types.RegionView3D: 'perspective_matrix view_perspective view_matrix',
    bpy.types.Text: 'as_string write clear',
    bpy.types.ShapeKey: 'data points value slider_min slider_max mute relative_key',
    bpy.types.Mesh: 'attributes edges vertices loops polygons',
    bpy.types.BlendData: 'objects scenes materials collections images cameras lights meshes curves node_groups texts actions worlds',
    bpy.types.WindowManager: 'operators windows',
    bpy.types.PreferencesEdit: 'use_global_undo undo_steps',
    bpy.types.GeometryNodeTree: 'interface inputs outputs',
    bpy.types.NodeTreeInterface: 'new_socket items_tree',
}.items():
    print(cls.__name__, {n: hasattr(cls,n) or n in cls.bl_rna.properties or n in cls.bl_rna.functions for n in names.split()})
for op in (bpy.ops.ed.undo, bpy.ops.ed.redo, bpy.ops.ed.undo_push, bpy.ops.ed.undo_history, bpy.ops.ed.undo_print,
           bpy.ops.rigidbody.object_add, bpy.ops.rigidbody.object_remove, bpy.ops.rigidbody.world_add,
           bpy.ops.rigidbody.world_remove, bpy.ops.render.opengl, bpy.ops.object.mode_set):
    try:
        print(op.idname(), list(op.get_rna_type().properties.keys()), op.poll())
    except (AttributeError, RuntimeError, KeyError) as e:
        print('unavailable', e)
print('handlers', [name for name in dir(bpy.app.handlers) if any(k in name for k in ('undo','redo','depsgraph'))])
print('view project', signature(view3d_utils.location_3d_to_region_2d), signature(object_utils.world_to_camera_view))
print('matrix', {key: hasattr(Matrix, key) for key in ('LocRotScale','Translation','Diagonal','decompose','normalized','inverted_safe')})
print('path', bpy.context.scene.path_resolve.__doc__)
print('ray', bpy.context.scene.ray_cast.__doc__)
print('attributes', [p.identifier for p in bpy.context.object.data.attributes.bl_rna.functions['new'].parameters] if bpy.context.object.type == 'MESH' else '')
print('fcurves', dir(bpy.types.Action))
mat = bpy.data.materials.new('Probe')
mat.use_nodes = True
tree = mat.node_tree
for node_type in ('ShaderNodeBsdfPrincipled','ShaderNodeTexCoord','ShaderNodeVectorMath','ShaderNodeTexNoise',
                  'ShaderNodeTexWave','ShaderNodeTexBrick','ShaderNodeValToRGB','ShaderNodeBump',
                  'ShaderNodeTexVoronoi','ShaderNodeOutputMaterial','ShaderNodeMixRGB'):
    if hasattr(bpy.types,node_type):
        n=tree.nodes.new(node_type)
        print(node_type, list(n.inputs.keys()), list(n.outputs.keys()), list(n.bl_rna.properties.keys()))
print('rna', [(p.identifier,p.type,p.is_readonly) for p in bpy.context.object.bl_rna.properties if p.type in {'POINTER','COLLECTION'}])
print('bmesh layers', [x for x in dir(bmesh.new().edges.layers) if not x.startswith('_')])
