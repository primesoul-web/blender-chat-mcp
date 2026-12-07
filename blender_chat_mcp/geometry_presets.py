"""Small Geometry Nodes graphs with a version-aware socket interface."""
import bpy

from .scene import get_editable_object, get_object, object_identity
from .transactions import load_json

# Name, socket type and value bounds. Modifier values are set by socket identifier.
SPECS = {
    "SCATTER_ON_SURFACE": {"Instance": ("Object", None, None, None), "Density": ("Float", .6, 0, 25),
                           "Seed": ("Int", 0, 0, 100000)},
    "GRID_ARRAY": {"Count X": ("Int", 3, 2, 24), "Count Y": ("Int", 3, 2, 24),
                   "Spacing X": ("Float", 3.0, .001, 1000), "Spacing Y": ("Float", 3.0, .001, 1000)},
    "CURVE_TO_PIPE": {"Radius": ("Float", .1, .001, 100), "Sides": ("Int", 8, 3, 64)},
    "NOISE_DISPLACE": {"Strength": ("Float", .3, 0, 100), "Scale": ("Float", 2.0, .001, 1000),
                       "Detail": ("Float", 2.0, 0, 12)},
}
NODES = {
    "NodeGroupInput", "NodeGroupOutput", "GeometryNodeMeshGrid", "GeometryNodeInstanceOnPoints",
    "GeometryNodeCurveToMesh", "GeometryNodeCurvePrimitiveCircle", "GeometryNodeDistributePointsOnFaces",
    "GeometryNodeObjectInfo", "GeometryNodeJoinGeometry", "GeometryNodeAttributeStatistic",
    "GeometryNodeInputMeshFaceArea", "GeometryNodeInputPosition", "GeometryNodeInputNormal",
    "GeometryNodeSetPosition", "ShaderNodeMath", "ShaderNodeVectorMath", "ShaderNodeTexNoise",
}
PRESET_TAG = "_chat_mcp_geometry_preset"


def _socket(tree, name, kind, direction):
    interface = getattr(tree, "interface", None)
    if interface is not None and hasattr(interface, "new_socket"):
        return interface.new_socket(name=name, in_out=direction, socket_type="NodeSocket" + kind)
    sockets = getattr(tree, "inputs" if direction == "INPUT" else "outputs", None)
    if sockets is not None and hasattr(sockets, "new"):
        return sockets.new("NodeSocket" + kind, name)
    raise ValueError("add_geometry_nodes needs Blender 3.3+ with a Geometry Nodes group socket interface.")


def _inputs(tree):
    interface = getattr(tree, "interface", None)
    if interface is not None and hasattr(interface, "items_tree"):
        return {item.name: item for item in interface.items_tree
                if item.item_type == "SOCKET" and item.in_out == "INPUT"}
    if hasattr(tree, "inputs"):
        return {item.name: item for item in tree.inputs}
    raise ValueError("set_geometry_nodes_input needs Blender 3.3+ with Geometry Nodes group sockets.")


class Graph:
    def __init__(self, tree):
        self.tree = tree
        self.input = self.node("NodeGroupInput", -1000, 80)
        self.output = self.node("NodeGroupOutput", 780, 60)

    def node(self, kind, x, y):
        if kind not in NODES or not hasattr(bpy.types, kind):
            raise ValueError(f"add_geometry_nodes needs a Blender version with {kind}.")
        node = self.tree.nodes.new(kind)
        node.location = (x, y)
        return node

    def socket(self, sockets, key):
        socket = sockets.get(key) if isinstance(key, str) else (sockets[key] if len(sockets) > key else None)
        if socket is None:
            raise ValueError(f"This Blender version is missing Geometry Nodes socket {key}.")
        return socket

    def set(self, node, key, value):
        socket = self.socket(node.inputs, key)
        if not hasattr(socket, "default_value"):
            raise ValueError(f"Geometry Nodes socket {node.name}.{key} cannot be set.")
        socket.default_value = value

    def link(self, node, output, dest, entry):
        self.tree.links.new(self.socket(node.outputs, output), self.socket(dest.inputs, entry))

    def math(self, operation, x, y, constant=None):
        node = self.node("ShaderNodeMath", x, y)
        if operation not in node.bl_rna.properties["operation"].enum_items:
            raise ValueError(f"Geometry Nodes math operation {operation} is unavailable.")
        node.operation = operation
        if constant is not None:
            self.set(node, constant[0], constant[1])
        return node


def _grid(graph):
    grid = graph.node("GeometryNodeMeshGrid", -220, 80)
    instance = graph.node("GeometryNodeInstanceOnPoints", 300, 80)
    for index, axis in enumerate(("X", "Y")):
        y = -140 - 220 * index
        count = graph.math("SUBTRACT", -780, y, (1, 1))
        extent = graph.math("MULTIPLY", -560, y)
        graph.link(graph.input, f"Count {axis}", count, 0)
        graph.link(graph.input, f"Count {axis}", grid, f"Vertices {axis}")
        graph.link(count, 0, extent, 0)
        graph.link(graph.input, f"Spacing {axis}", extent, 1)
        graph.link(extent, 0, grid, f"Size {axis}")
    graph.link(grid, "Mesh", instance, "Points")
    graph.link(graph.input, "Geometry", instance, "Instance")
    graph.link(instance, "Instances", graph.output, "Geometry")


def _scatter(graph):
    scatter = graph.node("GeometryNodeDistributePointsOnFaces", -80, 110)
    source = graph.node("GeometryNodeObjectInfo", -80, -265)
    instances = graph.node("GeometryNodeInstanceOnPoints", 170, 100)
    join = graph.node("GeometryNodeJoinGeometry", 480, 100)
    area = graph.node("GeometryNodeInputMeshFaceArea", -1000, -350)
    stats = graph.node("GeometryNodeAttributeStatistic", -790, -380)
    if hasattr(stats, "domain"):
        stats.domain = "FACE"
    # Scale down density on large meshes before the point generator runs.
    safe_area = graph.math("MAXIMUM", -610, -400, (1, .0001))
    quota = graph.math("DIVIDE", -440, -395, (0, 2000))
    limit = graph.math("MINIMUM", -270, -380)
    graph.link(graph.input, "Geometry", stats, "Geometry")
    graph.link(area, "Area", stats, "Attribute")
    graph.link(stats, "Sum", safe_area, 0)
    graph.link(safe_area, 0, quota, 1)
    graph.link(quota, 0, limit, 1)
    graph.link(graph.input, "Density", limit, 0)
    graph.link(limit, 0, scatter, "Density")
    graph.link(graph.input, "Geometry", scatter, "Mesh")
    graph.link(graph.input, "Seed", scatter, "Seed")
    graph.link(graph.input, "Instance", source, "Object")
    graph.set(source, "As Instance", True)
    graph.link(source, "Geometry", instances, "Instance")
    graph.link(scatter, "Points", instances, "Points")
    graph.link(scatter, "Rotation", instances, "Rotation")
    graph.link(graph.input, "Geometry", join, "Geometry")
    graph.link(instances, "Instances", join, "Geometry")
    graph.link(join, "Geometry", graph.output, "Geometry")


def _pipe(graph):
    profile = graph.node("GeometryNodeCurvePrimitiveCircle", -620, -70)
    pipe = graph.node("GeometryNodeCurveToMesh", 90, 110)
    if hasattr(profile, "mode"):
        profile.mode = "RADIUS"
    graph.set(pipe, "Fill Caps", True)
    graph.link(graph.input, "Sides", profile, "Resolution")
    graph.link(graph.input, "Radius", profile, "Radius")
    graph.link(graph.input, "Geometry", pipe, "Curve")
    graph.link(profile, "Curve", pipe, "Profile Curve")
    graph.link(pipe, "Mesh", graph.output, "Geometry")


def _noise(graph):
    position = graph.node("GeometryNodeInputPosition", -830, -160)
    noise = graph.node("ShaderNodeTexNoise", -630, 60)
    center = graph.math("SUBTRACT", -420, -160, (1, .5))
    strength = graph.math("MULTIPLY", -210, -160)
    normal = graph.node("GeometryNodeInputNormal", -160, -390)
    offset = graph.node("ShaderNodeVectorMath", 0, -130)
    offset.operation = "SCALE"
    move = graph.node("GeometryNodeSetPosition", 370, 100)
    graph.link(position, "Position", noise, "Vector")
    graph.link(graph.input, "Scale", noise, "Scale")
    graph.link(graph.input, "Detail", noise, "Detail")
    graph.link(noise, "Fac", center, 0)
    graph.link(center, 0, strength, 0)
    graph.link(graph.input, "Strength", strength, 1)
    graph.link(normal, "Normal", offset, 0)
    graph.link(strength, 0, offset, "Scale")
    graph.link(graph.input, "Geometry", move, "Geometry")
    graph.link(offset, "Vector", move, "Offset")
    graph.link(move, "Geometry", graph.output, "Geometry")


BUILDERS = {"GRID_ARRAY": _grid, "SCATTER_ON_SURFACE": _scatter, "CURVE_TO_PIPE": _pipe, "NOISE_DISPLACE": _noise}


def _source(context, target, value):
    if isinstance(value, str):
        source = get_object(context.scene, value)
        ancestor = source
        while ancestor:
            if ancestor == target:
                raise ValueError("Instance cannot be the modified object or one of its children.")
            ancestor = ancestor.parent
        if source.type not in {"MESH", "CURVE", "SURFACE", "FONT"}:
            raise ValueError("Instance needs an object with mesh or curve geometry.")
        return source
    if value is not None:
        raise ValueError("Instance accepts an exact object name or JSON null.")
    return None


def _set_modifier_input(modifier, identifier, value, default=None):
    # Geometry Nodes moved modifier inputs from custom properties to RNA in Blender 5.2.
    inputs = getattr(getattr(modifier, "properties", None), "inputs", None)
    if inputs is not None:
        socket = getattr(inputs, identifier, None)
        if socket is None or not hasattr(socket, "value"):
            raise ValueError("Blender did not expose the Geometry Nodes modifier input.")
        before = socket.value
        socket.value = value
        return before, socket.value
    before = modifier.get(identifier, default)
    modifier[identifier] = value
    return before, modifier[identifier]


def add_geometry_nodes(context, args):
    obj = get_editable_object(context.scene, args["name"])
    preset = args["preset"]
    if obj.type != ("CURVE" if preset == "CURVE_TO_PIPE" else "MESH"):
        raise ValueError("Curve to Pipe needs a Curve object. Grid, Scatter and Noise presets need a mesh.")
    if "instance" in args and preset != "SCATTER_ON_SURFACE":
        raise ValueError("instance is only used by SCATTER_ON_SURFACE.")
    source = _source(context, obj, args.get("instance"))
    name = "Chat " + preset.replace("_", " ").title()
    if not hasattr(bpy.types, "GeometryNodeTree"):
        raise ValueError("add_geometry_nodes needs Blender 3.3+.")
    tree = bpy.data.node_groups.new(name, "GeometryNodeTree")
    modifier = None
    try:
        _socket(tree, "Geometry", "Geometry", "INPUT")
        _socket(tree, "Geometry", "Geometry", "OUTPUT")
        inputs = {}
        for key, (kind, default, lo, hi) in SPECS[preset].items():
            socket = _socket(tree, key, kind, "INPUT")
            if kind != "Object":
                socket.min_value, socket.max_value = lo, hi
                socket.default_value = default
                if hasattr(socket, "force_non_field"):
                    socket.force_non_field = True
            inputs[key] = socket
        BUILDERS[preset](Graph(tree))
        modifier = obj.modifiers.new(name, "NODES")
        modifier.node_group = tree
        tree[PRESET_TAG] = preset
        if source is not None:
            _set_modifier_input(modifier, inputs["Instance"].identifier, source)
            obj.update_tag()
    except Exception:
        if modifier:
            obj.modifiers.remove(modifier)
        bpy.data.node_groups.remove(tree)
        raise
    return {**object_identity(obj), "preset": preset, "modifier": modifier.name, "node_group": tree.name,
            "inputs": {key: source.name if key == "Instance" and source else spec[1] for key, spec in SPECS[preset].items()},
            **({"warnings": ["Set the Instance input to populate the surface."]} if preset == "SCATTER_ON_SURFACE" and not source else {})}


def set_geometry_nodes_input(context, args):
    obj = get_editable_object(context.scene, args["name"])
    modifiers = [mod for mod in obj.modifiers if mod.type == "NODES" and mod.node_group
                 and mod.node_group.get(PRESET_TAG) in SPECS
                 and ("modifier" not in args or mod.name == args["modifier"])]
    if len(modifiers) != 1:
        raise ValueError("Choose one Chat MCP Geometry Nodes modifier by exact name.")
    modifier = modifiers[0]
    key = args["input"]
    specs = SPECS[modifier.node_group[PRESET_TAG]]
    socket = _inputs(modifier.node_group).get(key)
    if key not in specs or socket is None:
        raise ValueError("Choose an exposed input from: " + ", ".join(specs))
    kind, default, lo, hi = specs[key]
    value = load_json(args["value_json"], 100)
    if kind == "Object":
        value = _source(context, obj, value)
    elif type(value) not in ((int,) if kind == "Int" else (int, float)) or not lo <= value <= hi:
        raise ValueError(f"{key} accepts {kind} values from {lo} to {hi}.")
    elif kind == "Float":
        value = float(value)
    identifier = socket.identifier
    before, value = _set_modifier_input(modifier, identifier, value, default)
    obj.update_tag()
    return {**object_identity(obj), "modifier": modifier.name, "input": key,
            "before": before.name if isinstance(before, bpy.types.ID) else before,
            "after": value.name if isinstance(value, bpy.types.ID) else value}


OPERATIONS = {fn.__name__: fn for fn in (add_geometry_nodes, set_geometry_nodes_input)}
