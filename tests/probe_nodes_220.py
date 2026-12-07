import bpy
tree=bpy.data.node_groups.new("Probe Geometry", "GeometryNodeTree")
interface=tree.interface
print('interface', interface.new_socket.__doc__, interface.items_tree.keys())
for kind,fields in {
    'NodeGroupInput':(), 'NodeGroupOutput':(), 'GeometryNodeMeshGrid':(),
    'GeometryNodeInstanceOnPoints':(), 'GeometryNodeMeshToCurve':(),
    'GeometryNodeCurveToMesh':(), 'GeometryNodeCurvePrimitiveCircle':('mode',),
    'GeometryNodeDistributePointsOnFaces':('distribute_method',),
    'GeometryNodeObjectInfo':('transform_space',), 'GeometryNodeJoinGeometry':(),
    'GeometryNodeAttributeStatistic':('data_type','domain'), 'GeometryNodeInputMeshFaceArea':(),
    'GeometryNodeInputPosition':(), 'GeometryNodeInputNormal':(),
    'GeometryNodeSetPosition':(), 'GeometryNodeRealizeInstances':(),
    'ShaderNodeMath':('operation',), 'ShaderNodeVectorMath':('operation',), 'ShaderNodeTexNoise':(),
}.items():
    if hasattr(bpy.types,kind):
        node=tree.nodes.new(kind)
        print(kind, 'in', [(s.name,s.identifier) for s in node.inputs], 'out',[(s.name,s.identifier) for s in node.outputs])
        for field in fields:
            print(field, node.bl_rna.properties[field].enum_items.keys())
    else:
        print('missing',kind)
for name, socket_type, default in [
    ("Geometry","NodeSocketGeometry",None),("Density","NodeSocketFloat",.5),("Count","NodeSocketInt",3),("Source","NodeSocketObject",None)
]:
    sock=interface.new_socket(name=name, in_out='INPUT', socket_type=socket_type)
    print('socket',sock.identifier, sock.socket_type, hasattr(sock,'min_value'), hasattr(sock,'max_value'),hasattr(sock,'default_value'))
    if default is not None: sock.default_value=default
interface.new_socket(name='Geometry',in_out='OUTPUT',socket_type='NodeSocketGeometry')
obj=bpy.context.object
mod=obj.modifiers.new('Probe', 'NODES')
mod.node_group=tree
node=tree.nodes.new('NodeGroupInput')
print("mod inputs",mod.keys(),node.outputs.keys(),interface.items_tree.keys())
for sock in interface.items_tree:
    if sock.name=="Density":
        mod[sock.identifier] = 2.0
        print('value',mod[sock.identifier],hasattr(obj,'update_tag'),obj.update_tag.__doc__)
