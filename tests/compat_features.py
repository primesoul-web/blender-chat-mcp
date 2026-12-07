"""Explicit compatibility checks against the add-on ZIP installed by Blender."""
import json
import math
import sys
from pathlib import Path
import traceback

import addon_utils
import bpy

path = str(Path(sys.argv[sys.argv.index("--") + 1]).resolve())
assert "FINISHED" in bpy.ops.preferences.addon_install(filepath=path, overwrite=True)
addon = addon_utils.enable("blender_chat_mcp", default_set=True)
assert len(addon.TOOLS) == 114
ctx = bpy.context
print("RUNTIME", bpy.app.version_string, sys.version.split()[0], addon.python_executable(""), flush=True)

def call(tool, **args):
    return addon.perform(ctx, tool, args, True, True, True)

failures = []

def check(fn):
    try:
        print("PASS", fn.__name__, fn(), flush=True)
    except Exception:
        failures.append(fn.__name__)
        print("FAIL", fn.__name__, flush=True)
        traceback.print_exc()
    return fn

@check
def principled_materials():
    call("set_material", name="Cube", color=[.5,.2,.1], material_name="Audit Base")
    call("set_material_nodes", name="Cube", transmission=.2, emission=[.1,.2,.3], material_name="Audit Nodes")
    call("update_material", name="Audit Nodes", transmission=.4, emission_strength=2)
    shader = next(n for n in bpy.data.materials["Audit Nodes"].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    for alternatives, target in [
        (("Transmission Weight", "Transmission"), .4), (("Emission Strength",), 2.0),
    ]:
        socket = next(shader.inputs[key] for key in alternatives if key in shader.inputs)
        assert math.isclose(socket.default_value, target, abs_tol=1e-5)
    call("create_material_preset", kind="GLASS")
    call("create_material_preset", kind="EMISSIVE")
    assert call("inspect_material", name="Audit Nodes")["nodes"]
    return [s.name for s in shader.inputs if any(t in s.name for t in ("Specular", "Transmission", "Emission", "Coat"))]

@check
def mix_rgb_shader_graph():
    graph = {"nodes":[{"id":"mix", "type":"ShaderNodeMixRGB", "inputs":{"Fac":.25}},
                      {"id":"shader", "type":"ShaderNodeBsdfPrincipled"},
                      {"id":"out", "type":"ShaderNodeOutputMaterial"}],
             "links":[["mix","Color","shader","Base Color"],["shader","BSDF","out","Surface"]]}
    assert call("create_node_material",name="Audit Mix",spec=json.dumps(graph))["links"]==2
    return {"ShaderNodeMix": hasattr(bpy.types,"ShaderNodeMix"),
            "ShaderNodeMixRGB": hasattr(bpy.types,"ShaderNodeMixRGB")}

@check
def render_engines_and_samples():
    eevee = call("set_render_engine", engine="EEVEE", samples=8)["engine"]
    call("set_render_settings", samples=12, width=64, height=64)
    from blender_chat_mcp.modeling import sample_setting
    owner, field = sample_setting(ctx.scene)
    assert getattr(owner, field) == 12
    assert call("set_render_engine", engine="CYCLES", samples=2)["engine"] == "CYCLES"
    call("set_render_settings", samples=3, denoise=False)
    assert ctx.scene.cycles.samples == 3
    return eevee, field

@check
def color_management():
    result = call("set_color_management", view_transform="Standard")
    options = result["view_transforms"]
    for option in ("Filmic","AgX"):
        if option in options:
            assert call("set_color_management", view_transform=option)["changes"]["view_transform"]["after"]==option
    assert "Standard" in options and ("Filmic" in options or "AgX" in options), options
    return options

@check
def smoothing_and_edge_marks():
    call("shade_auto_smooth", name="Cube", angle=40)
    assert all(p.use_smooth for p in ctx.object.data.polygons)
    for kind in ("SEAM","SHARP","CREASE","BEVEL_WEIGHT"):
        assert call("mark_edges", name="Cube", mark=kind, selector="INDICES", indices=[1])["matched"]==1
    call("mesh_edit",name="Cube",operation="BEVEL_EDGES",amount=.1)
    return {"legacy_auto_smooth":hasattr(ctx.object.data,"use_auto_smooth"),
            "angle_method":hasattr(ctx.object.data,"set_sharp_from_angle")}

@check
def geometry_sockets():
    result=call("add_geometry_nodes", name="Cube",preset="GRID_ARRAY")
    call("set_geometry_nodes_input",name="Cube", input="Count X", value_json="4")
    tree=bpy.data.node_groups[result["node_group"]]
    return "interface" if hasattr(tree,"interface") else "inputs"

@check
def action_slot_curves():
    call("keyframe_transform", name="Cube", location=[0,0,0], frame=1)
    call("keyframe_transform", name="Cube", location=[1,2,3], frame=20)
    args={"owner":"OBJECT","name":"Cube","path":"location","index":0}
    call("keyframe_property", **args, frame=10)
    assert call("inspect_animation", **args)["curves"][0]["total_keys"]==3
    call("set_interpolation", **args, interpolation="LINEAR")
    call("delete_keyframes", **args, start=10, end=10)
    result=call("inspect_animation", **args)
    assert [k["interpolation"] for k in result["curves"][0]["keys"]]==["LINEAR","LINEAR"]
    action=ctx.scene.objects["Cube"].animation_data.action
    return {"layered":bool(getattr(action,"is_action_layered",False)), "legacy_curves":hasattr(action,"fcurves")}

@check
def file_operator_selection():
    from blender_chat_mcp.fileio import EXPORTERS, IMPORTERS, operator
    return {key: operator(ops,key)[0].idname() for key,ops in (EXPORTERS | IMPORTERS).items()}

addon_utils.disable("blender_chat_mcp", default_set=True)
assert not failures, failures
