"""Round-trip tests with the official MCP SDK against the installed companion."""
import argparse
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import zipfile

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ("ALL", "CORE", "MODELING", "ANIMATION", "PRESENTATION")


def read_module(path):
    spec = importlib.util.spec_from_file_location("test_schema", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def package(path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as output:
        for child in sorted((ROOT / "blender_chat_mcp").glob("*.py")):
            output.write(child, child.relative_to(ROOT))


def step(tool, **args):
    return {"tool": tool, "arguments_json": json.dumps(args)}


def control(root, **request):
    path = root / "control.json"
    result = root / "control-result.json"
    result.unlink(missing_ok=True)
    stage = path.with_suffix(".tmp")
    stage.write_text(json.dumps(request))
    stage.replace(path)
    deadline = time.monotonic() + 8
    while not result.exists() and time.monotonic() < deadline:
        time.sleep(.03)
    assert result.exists(), request
    return json.loads(result.read_text())


async def exercise(state, root, gui, version, skip_shading=()):
    baseline = read_module(ROOT / "baseline/project/blender_chat_mcp/tools.py")
    release = read_module(ROOT / "blender_chat_mcp/tools.py")
    schemas = release.TOOLS
    verified = set()
    url, token = state["url"], state["local_token"]
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}
    async with (httpx.AsyncClient(headers=headers, timeout=35, trust_env=False) as net,
                httpx.AsyncClient(trust_env=False) as anonymous):
        async with streamable_http_client(url, http_client=net) as (read, write, _):
            async with ClientSession(read, write) as mcp:
                initialized = await mcp.initialize()
                assert initialized.serverInfo.version == version
                assert not initialized.capabilities.tools.listChanged and len(initialized.instructions) <= 1000

                async def call(tool, args=None, error=None, with_content=False):
                    result = await mcp.call_tool(tool, args or {})
                    deadline = time.monotonic() + (190 if tool in {"capture_views", "capture_viewport"} else 80)
                    while not result.isError and result.structuredContent.get("status") == "processing":
                        assert time.monotonic() < deadline, (tool, result)
                        await asyncio.sleep(.12)
                        result = await mcp.call_tool("get_job_result", {"job_id": result.structuredContent["job_id"]})
                    if error is not None:
                        assert result.isError and error.lower() in result.content[0].text.lower(), (tool, args, error, result)
                        return
                    assert not result.isError, (tool, args, result)
                    verified.add(tool)
                    return (result.structuredContent, result.content) if with_content else result.structuredContent

                sizes = {}
                for profile in PROFILES:
                    control(root, profile=profile)
                    raw = await net.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
                    entries = raw.json()["result"]["tools"]
                    sizes[profile] = len(raw.content)
                    assert [item["name"] for item in entries] == [item["name"] for item in release.tools_for_profile(profile)]
                    assert release.ALWAYS.issubset({item["name"] for item in entries})
                    if profile == "ALL":
                        by_name = {item["name"]: item for item in entries}
                        for key, old in baseline.TOOLS.items():
                            assert key in by_name
                            assert by_name[key]["inputSchema"]["required"] == old["inputSchema"]["required"]
                            for field, spec in old["inputSchema"]["properties"].items():
                                assert by_name[key]["inputSchema"]["properties"][field] == release._compact_schema(spec), (key, field)
                    if profile == "CORE":
                        await call("create_material_preset", {"kind": "WOOD"}, error="active Tool Set")
                        await call("batch", {"steps":[step("create_material_preset", kind="WOOD")]}, error="scene edits")
                        control(root, permissions=[True, False, False])
                        await call("batch", {"steps":[step("create_material_preset", kind="WOOD")]}, error="active Tool Set")
                        control(root, permissions=[False, False, False])
                control(root, profile="ALL")
                assert sizes["CORE"] <= 22000 and sizes["ALL"] <= 60000, sizes
                print("HTTP tools/list bytes", sizes, flush=True)

                valid = {
                    "batch":{"steps":[step("create_empty",name="Denied Batch")]},
                    "list_properties":{"owner":"SCENE"}, "get_property":{"owner":"SCENE","path":"frame_start"},
                    "set_property":{"owner":"SCENE","path":"render.film_transparent","value_json":"true"},
                    "undo":{}, "redo":{}, "undo_history":{}, "get_selection":{}, "set_selection":{"names":["Cube"]},
                    "scene_tree":{}, "find_objects":{}, "scene_diff":{},
                    "place_relative":{"names":["Cube"],"target":"Camera","relation":"LEFT"},
                    "align_objects":{"names":["Cube"],"axis":"X","mode":"MIN"},
                    "distribute_objects":{"names":["Cube","Camera","Light"],"axis":"X","mode":"EVEN_GAP"},
                    "transform_objects":{"names":["Cube"],"translate":[1,0,0]},
                    "camera_frame_objects":{"names":["Cube"]}, "objects_in_camera_view":{"names":["Cube"]},
                    "create_material_preset":{"kind":"WOOD"}, "create_lighting_rig":{"kind":"THREE_POINT"},
                    "create_turntable":{"target":"Cube","frames":12}, "validate_scene":{}, "read_notes":{},
                    "write_notes":{"body":"A note"}, "mark_edges":{"name":"Cube","mark":"SEAM"},
                    "create_shape_key":{"name":"Cube","key":"Smile"},"set_shape_key":{"name":"Cube","key":"Smile","value":.25},
                    "displace_shape_key":{"name":"Cube","key":"Smile","offset":[0,0,1]},
                    "remove_shape_key":{"name":"Cube","key":"Smile"},"set_viewport_overlays":{"xray":True},
                    "settle_physics":{"names":["Cube"],"ground_names":["Other"]},
                    "add_physics":{"name":"Cube","kind":"RIGID_ACTIVE"},
                    "remove_physics":{"name":"Cube","kind":"RIGID_ACTIVE"},
                    "bake_physics":{"start_frame":1,"end_frame":30},
                    "add_geometry_nodes":{"name":"Cube","preset":"GRID_ARRAY"},
                    "set_geometry_nodes_input":{"name":"Cube","input":"Count X","value_json":"4"},
                    "setup_studio":{"target":"Cube"},
                }
                for name in schemas.keys() - baseline.TOOLS.keys():
                    if name not in valid:
                        continue
                    args = valid[name]
                    await call(name, {**args, "unknown":True}, error="unknown fields")
                    if schemas[name]["annotations"]["readOnlyHint"]:
                        denied = await anonymous.post(url,
                            json={"jsonrpc":"2.0","id":9,"method":"tools/call","params":{"name":name,"arguments":args}},
                            headers={"Accept":headers["Accept"]})
                        assert denied.status_code == 401, (name, denied.status_code)
                    else:
                        await call(name, args, error="scene edits")
                print("New tool invalid and permission cases completed.", flush=True)

                control(root, permissions=[True, False, False])
                bad = [step("create_empty",name="Atomic Probe"),step("create_primitive",kind="invalid")]
                await call("batch", {"steps":bad}, error="preflight failed at step 2")
                await call("batch", {"steps":[bad[0],step("delete_object",name="Cube")]}, error="Allow Deletion")
                await call("batch", {"steps":[bad[0],step("execute_python",code="pass")]}, error="unavailable inside batch")
                await call("batch", {"steps":[bad[0],step("capture_views")]}, error="unavailable inside batch")
                await call("batch", {"steps":[step("rename_object",name="$2.name",new_name="Invalid")]}, error="earlier step")
                await call("batch", {"steps":[bad[0], step("create_mesh", name="$1.name",
                            vertices=[[0,0,0],[1,0,0],[0,1,0]], faces=[[0,1,3]])]}, error="valid vertex")
                await call("batch", {"steps":[bad[0]],"dry_run":True})
                assert not (await call("list_objects", {"name_contains":"Atomic Probe"}))["objects"]
                control(root,manual="batch_budget",seconds=0)
                resume = await call("batch", {"steps":[bad[0]]})
                assert resume["resume_from"] == 1 and not resume["steps"], resume
                assert not (await call("list_objects", {"name_contains":"Atomic Probe"}))["objects"]
                control(root,manual="batch_budget",seconds=14.5)
                await call("undo_history")
                if gui:
                    operations = [step("create_empty",name="Cube"), step("rename_object",name="$last.name",new_name="Batch Test"),
                                  step("duplicate_object",name="$2.name",new_name="Batch Test B")]
                    edited = await call("batch", {"steps":operations})
                    assert edited["steps"][0]["result"]["name"] == "Cube.001", edited
                    history = await call("undo_history")
                    assert history["undo_count"] == 1 and history["matches_scene"], history
                    undo = await call("undo")
                    assert undo["tools"] == ["batch"] and undo["disappeared"] == ["Batch Test","Batch Test B"], undo
                    redo = await call("redo")
                    assert redo["tools"] == ["batch"] and len(redo["appeared"]) == 2, redo
                    control(root, manual="move")
                    await call("undo", error="outside Chat MCP")
                    await call("batch", {"steps":[bad[0],step("rename_object",name="missing",new_name="test")]})
                    undone = await call("undo")
                    assert "Atomic Probe" in undone["disappeared"], undone
                    assert (await call("inspect_object", {"name":"Cube"}))["location"][0] == 3
                    print("Native one-step batch undo/redo and manual change refusal passed.", flush=True)
                partial = await call("batch", {"steps":[step("create_empty",name="Partial"),step("rename_object",name="missing",new_name="X"),
                                                        step("create_empty",name="Continued")], "on_error":"CONTINUE"})
                assert partial["failed_step"] == 2 and partial["steps"][-1]["status"] == "ok", partial
                control(root, manual="edit_mode")
                await call("batch", {"steps":[bad[0]]}, error="Object Mode")
                control(root, manual="object_mode")

                scene_property = {"owner":"SCENE","path":"render.film_transparent"}
                assert (await call("get_property", scene_property))["value"] is False
                assert (await call("set_property", valid["set_property"]))["after"] is True
                props = await call("list_properties", {"owner":"SCENE","path":"render","name_contains":"film_transparent"})
                assert props["properties"][0]["type"] == "BOOLEAN", props
                for path in ("render.filepath", "animation_data.drivers", "__class__", "library"):
                    await call("get_property", {"owner":"SCENE","path":path}, error="denied" if path != "__class__" else "invalid")
                    await call("set_property", {"owner":"SCENE","path":path,"value_json":"1"},
                               error="denied" if path != "__class__" else "invalid")
                await call("set_property", {"owner":"SCENE","path":"render.resolution_x","value_json":"-5"}, error="values from")
                await call("set_property", {"owner":"SCENE","path":"render.resolution_x","value_json":"NaN"}, error="nonfinite")
                await call("set_property", {"owner":"SCENE","path":"camera","value_json":'"Cube"'}, error="Camera")
                assert (await call("set_property", {"owner":"SCENE","path":"camera","value_json":'"Camera"'}))["after"] == "Camera"
                await call("set_property", {"owner":"OBJECT","name":"Cube","path":'["my_value"]',"value_json":"[1,2,3]"})
                control(root, manual="animate")
                animated = await call("set_property", {"owner":"OBJECT","name":"Cube","path":"location","value_json":"[0,0,0]"})
                assert animated["warnings"], animated

                snap = (await call("scene_diff"))["snapshot"]
                control(root, manual="move")
                control(root, manual="rename")
                diff = await call("scene_diff", {"since":snap})
                renamed = next(row for row in diff["changes"] if row["name"] == "User Renamed")
                assert renamed["change"] == "RENAMED" and {"name", "world"} <= renamed["fields"].keys(), diff
                control(root, manual="rename_back")
                mod = await call("add_modifier", {"name":"Cube","kind":"ARRAY","count":2})
                snap = (await call("scene_diff"))["snapshot"]
                control(root,manual="change_modifier",name="Cube",modifier=mod["modifier"],count=3)
                changes = (await call("scene_diff", {"since":snap}))["changes"]
                assert any("modifiers" in change.get("fields", {}) for change in changes), changes
                await call("set_property", {"owner":"MODIFIER","name":"Cube","sub_name":mod["modifier"],
                                            "path":"show_viewport","value_json":"false"})
                assert "Cube" in (await call("scene_tree"))["outline"]
                assert (await call("scene_tree", {"format":"JSON","limit":1}))["next_offset"] == 1
                await call("set_selection", {"names":["Cube"],"active":"Cube"})
                assert (await call("get_selection"))["selected"] == ["Cube"]
                assert (await call("find_objects", {"types":["MESH"],"selected_only":True}))["objects"][0]["name"] == "Cube"

                await call("create_primitive", {"kind":"cube","name":"Mover","location":[3,0,0]})
                await call("create_empty", {"name":"Anchor","location":[0,0,-1]})
                await call("place_relative", {"names":["Mover"],"target":"Anchor","relation":"ON_TOP","gap":.2})
                await call("align_objects", {"names":["Mover","Anchor"],"axis":"Y","mode":"CENTER","reference":"VALUE","value":1})
                await call("create_empty", {"name":"Other","location":[10,1,3]})
                await call("distribute_objects", {"names":["Mover","Anchor","Other"],"axis":"X","mode":"EVEN_GAP"})
                await call("set_parent", {"name":"Mover","parent":"Anchor"})
                moved = await call("transform_objects", {"names":["Anchor","Mover"],"translate":[2,0,0],"rotate_degrees":[0,0,15]})
                assert moved["skipped"] == ["Mover"], moved
                for projection in ("perspective", "ortho"):
                    control(root, manual=projection)
                    for adjust in ("MOVE","LENS"):
                        await call("camera_frame_objects", {"names":["Mover"],"adjust":adjust,"margin":.1})
                        result = await call("objects_in_camera_view", {"names":["Mover"],"check_occlusion":True})
                        box = result["objects"][0]["box"]
                        assert result["objects"][0]["status"] == "FULL" and all(.09 <= v <= .91 for v in box), result
                control(root, manual="perspective")

                rgb_names = ("WOOD","METAL_BRUSHED","METAL_POLISHED","GOLD","GLASS","PLASTIC","RUBBER","CONCRETE",
                             "BRICK","MARBLE","FABRIC","LEATHER","GRASS","WATER","EMISSIVE")
                for kind in rgb_names:
                    result = await call("create_material_preset", {"kind":kind,"assign_to":["Mover"]})
                    assert result["nodes"] >= 2 and result["assignments"][0]["material"]["after"] == result["name"], result
                await call("create_lighting_rig", {"kind":"THREE_POINT","replace_existing":True}, error="Allow Deletion")
                control(root, permissions=[True,True,False])
                for kind in ("THREE_POINT","STUDIO_SOFTBOX","PRODUCT_TOP","RIM","SUN_OUTDOOR","NIGHT"):
                    await call("create_lighting_rig", {"kind":kind,"target":"Mover","name_prefix":kind})
                replaced = await call("create_lighting_rig", {"kind":"RIM","target":"Mover","name_prefix":"RIM","replace_existing":True})
                assert len(replaced["removed"]) == 2
                turn = await call("create_turntable", {"target":"Mover","frames":12,"start_frame":10})
                curves = control(root, manual="curves", name=turn["name"])
                assert turn["end_frame"] == 21 and turn["loop_key"] == 22
                assert curves["interpolations"] == ["LINEAR"] and all(f == list(range(10,23)) for f in curves["frames"]), curves
                await call("create_turntable", {"target":"Mover","rotate":"OBJECT","frames":8,"set_frame_range":False})
                assert "SCALE" in (await call("validate_scene", {"checks":["SCALE"]}))["completed_checks"]
                await call("write_notes", {"body":"First line\n"})
                await call("write_notes", {"body":"Second line","mode":"APPEND"})
                assert (await call("read_notes"))["body"] == "First line\nSecond line"
                for mark in ("SEAM","SHARP","CREASE","BEVEL_WEIGHT"):
                    result = await call("mark_edges", {"name":"Cube","mark":mark,"selector":"ANGLE","angle":45})
                    assert result["matched"] == 12 and result["after"]["marked"] == 12, result
                    await call("mark_edges", {"name":"Cube","mark":mark,"clear":True})
                shape = {"name":"Cube","key":"Smile"}
                await call("create_shape_key", shape)
                await call("set_shape_key", {**shape,"value":.35,"slider_max":2})
                await call("displace_shape_key", {**shape,"selector":"INDICES","indices":[0],"offset":[0,0,.5],"falloff_radius":2.5})
                control(root, permissions=[True,False,False])
                await call("remove_shape_key", shape, error="Allow Deletion")
                control(root, permissions=[True,True,False])
                await call("remove_shape_key", shape)

                await call("create_primitive", {"kind":"cube","name":"Physics Ground","location":[25,0,-.1],"scale":[8,8,.1]})
                await call("create_primitive", {"kind":"cube","name":"Physics Drop","location":[25,0,5],"scale":[.5,.5,.5]})
                physics = {"names":["Physics Drop"],"ground_names":["Physics Ground"],"frames":60,"collision_shape":"BOX"}
                before = control(root, manual="physics_state")
                await call("settle_physics", {**physics,"ground_names":["Physics Drop"]}, error="distinct")
                await call("settle_physics", physics)
                after = control(root, manual="physics_state")
                assert before == after and not after["world"], (before, after)
                pose = await call("inspect_object", {"name":"Physics Drop"})
                assert .45 < pose["location"][2] < .65, pose
                for kind in ("COLLISION","CLOTH","SOFT_BODY","RIGID_ACTIVE"):
                    name = "Physics Drop"
                    await call("add_physics", {"name":name,"kind":kind})
                    control(root, permissions=[True,False,False])
                    await call("remove_physics", {"name":name,"kind":kind}, error="Allow Deletion")
                    control(root, permissions=[True,True,False])
                    await call("remove_physics", {"name":name,"kind":kind})
                await call("add_physics", {"name":"Physics Ground","kind":"RIGID_PASSIVE","collision_shape":"BOX"})
                await call("add_physics", {"name":"Physics Drop","kind":"RIGID_ACTIVE"})
                control(root, manual="frame", frame=12)
                initial = control(root, manual="physics_state")
                pending = await mcp.call_tool("bake_physics", {"start_frame":1,"end_frame":300})
                job = pending.structuredContent["job_id"]
                assert pending.structuredContent["status"] == "processing"
                cancelled = await mcp.call_tool("get_job_result", {"job_id":job,"cancel":True})
                assert not cancelled.isError and cancelled.structuredContent["status"] == "cancelling"
                await call("get_job_result", {"job_id":job}, error="cancelled")
                assert control(root, manual="physics_state") == initial
                baked = await call("bake_physics", {"start_frame":1,"end_frame":25})
                assert baked["baked"] and baked["completed"] == 25
                before = control(root, manual="physics_state")
                assert before["baked"] and before["frame"] == 12 and before["cache_range"] == [1,25], before
                await call("create_primitive", {"kind":"cube","name":"Physics Drop B","location":[29,0,5],"scale":[.5,.5,.5]})
                before = control(root, manual="physics_state")
                await call("settle_physics", {**physics,"names":["Physics Drop B"]})
                assert control(root, manual="physics_state") == before
                print("Rigid settle cleanup, pre-existing world/cache preservation, bake and cancel passed.", flush=True)

                await call("create_primitive", {"kind":"cube","name":"Grid Probe"})
                grid = await call("add_geometry_nodes", {"name":"Grid Probe","preset":"GRID_ARRAY"})
                grid_a = control(root, manual="geometry",name="Grid Probe")
                changed = await call("set_geometry_nodes_input", {"name":"Grid Probe","input":"Count X","value_json":"4"})
                assert changed["before"] == 3 and changed["after"] == 4, changed
                grid_b = control(root, manual="geometry",name="Grid Probe")
                assert grid_b["instances"] > grid_a["instances"] > 0, (grid_a,grid_b)
                await call("set_geometry_nodes_input", {"name":"Grid Probe","input":"Count X","value_json":"80"},error="values from")
                await call("create_curve", {"name":"Pipe Probe","points":[[0,0,0],[0,0,3]]})
                await call("add_geometry_nodes", {"name":"Pipe Probe","preset":"CURVE_TO_PIPE"})
                pipe_a = control(root,manual="geometry",name="Pipe Probe")
                await call("set_geometry_nodes_input", {"name":"Pipe Probe","input":"Sides","value_json":"12"})
                pipe_b = control(root,manual="geometry",name="Pipe Probe")
                assert pipe_b["faces"] > pipe_a["faces"] > 0, (pipe_a,pipe_b)
                await call("create_primitive", {"kind":"icosphere","name":"Noise Probe","subdivisions":3})
                noise_a = control(root,manual="geometry",name="Noise Probe")
                await call("add_geometry_nodes", {"name":"Noise Probe","preset":"NOISE_DISPLACE"})
                noise_b = control(root,manual="geometry",name="Noise Probe")
                assert noise_b["bounds"] != noise_a["bounds"], (noise_a,noise_b)
                await call("create_primitive", {"kind":"plane","name":"Scatter Probe","size":10})
                await call("add_geometry_nodes", {"name":"Scatter Probe","preset":"SCATTER_ON_SURFACE","instance":"Noise Probe"})
                scatter_a = control(root,manual="geometry",name="Scatter Probe")
                assert scatter_a["instances"] > 0, scatter_a
                await call("set_geometry_nodes_input", {"name":"Scatter Probe","input":"Instance","value_json":"null"})
                scatter_b = control(root,manual="geometry",name="Scatter Probe")
                assert not scatter_b["instances"], scatter_b
                studio = await call("setup_studio", {"target":"Mover","name_prefix":"Studio Probe"})
                framed = await call("objects_in_camera_view", {"names":["Mover"],"camera":studio["camera"]})
                assert framed["objects"][0]["status"] == "FULL" and studio["floor"] and studio["lights"], (studio,framed)
                print("All four Geometry Nodes presets evaluated, and studio framed its subject.", flush=True)

                if gui:
                    before = control(root, viewport=True)
                    options = {"width":360,"views":["FRONT","ISO"],"frame_object":"Mover",
                               "shading":"WIREFRAME","overlays":["WIREFRAME","STATISTICS","HIDE_GRID","HIDE_OUTLINES"],
                               "xray":True,"label_objects":True,"isolate":["Mover"],"include_screen_positions":True}
                    data, content = await call("capture_views", options, with_content=True)
                    assert len(content) == 3 and all("Mover" in view["screen_positions"] for view in data["views"]), data
                    assert all(view["screen_positions"]["Mover"]["in_view"] and view["labels_drawn"] == ["Mover"]
                               for view in data["views"]), data
                    assert control(root, viewport=True) == before
                    await call("capture_views", {**options, "isolate":["Absent"]}, error="absent")
                    assert control(root, viewport=True) == before
                    control(root,manual="capture_error")
                    await call("capture_views", options, error="injected capture failure")
                    assert control(root, viewport=True) == before
                    data2, content2 = await call("capture_views", {**options,"label_objects":False}, with_content=True)
                    label_equal = [a.data == b.data for a, b in zip(content[:-1],content2[:-1])]
                    assert not any(label_equal), label_equal
                    print("Capture labels changed both PNGs and the viewport restored on success and failure.", flush=True)
                    await call("set_viewport_overlays", {"shading":"WIREFRAME","xray":True,"overlays":["ORIGINS","HIDE_GRID"]})
                    assert control(root, viewport=True) != before
                    await call("capture_viewport", {"width":360,"include_screen_positions":True,"label_objects":True})
                    for shading in ("SOLID","WIREFRAME","MATERIAL","RENDERED"):
                        if shading in skip_shading:
                            print(f"SKIP viewport shading {shading} (software display fallback).", flush=True)
                            continue
                        print(f"Testing viewport shading {shading}.", flush=True)
                        data = await call("capture_views", {"width":128,"views":["FRONT"],"shading":shading,
                                                          "isolate":["Mover"]})
                        assert data["views"][0]["shading"] == shading, data
                else:
                    await call("set_viewport_overlays", {"xray":True}, error="graphical Blender")
                token = (await call("scene_diff"))["snapshot"]
                control(root,manual="file_load_event")
                await call("scene_diff", {"since":token}, error="expired")
                locked = await call("scene_info")
                assert not locked["allow_edits"] and not locked["allow_deletion"]
                assert not (await call("undo_history"))["undo_count"]
                covered = set(valid) if gui else set(valid) - {"undo","redo","set_viewport_overlays"}
                assert covered <= verified, (covered - verified)
                print("Verified 2.2 tools:", len(covered), "| graphical:", gui, flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gui", action="store_true")
    parser.add_argument("--blender", default="blender")
    parser.add_argument("--release-zip", type=Path)
    parser.add_argument("--clean-install", action="store_true")
    parser.add_argument("--blender-log", type=Path)
    parser.add_argument("--skip-shading", action="append", choices=("MATERIAL", "RENDERED"), default=[])
    parser.add_argument("--version", default="2.2.2")
    arguments = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="mcp220-") as folder:
        root = Path(folder)
        new_zip = arguments.release_zip
        if new_zip is None:
            new_zip = root / f"Blender_Chat_MCP_{arguments.version}.zip"
            package(new_zip)
        new_zip = new_zip.resolve()
        env = {**os.environ, "TEST_ROOT":folder, "TEST_RELEASE_VERSION": arguments.version,
               "TEST_OLD_ZIP":str(ROOT / "baseline/dist/v2.1.0/Blender_Chat_MCP_2.1.0.zip"), "TEST_NEW_ZIP":str(new_zip),
               "BLENDER_USER_SCRIPTS":str(root / "scripts"), "BLENDER_USER_CONFIG":str(root / "config"),
               "OMP_NUM_THREADS":"2", "LP_NUM_THREADS":"2"}
        if arguments.clean_install:
            env.pop("TEST_OLD_ZIP")
        cmd = [arguments.blender, *([] if arguments.gui else ["-b"]), "-t", "2", "-noaudio",
               "--factory-startup", "--python-exit-code", "1", "--python", str(ROOT / "tests/fixture_220.py")]
        qa = ROOT / "qa"
        qa.mkdir(exist_ok=True)
        log = arguments.blender_log or qa / ("release_gui.log" if arguments.gui else "release_background.log")
        with log.open("w") as output, subprocess.Popen(cmd, env=env, stdout=output, stderr=subprocess.STDOUT) as blender:
            try:
                peer = root / "pointer"
                for _ in range(200):
                    assert blender.poll() is None, log
                    if peer.exists() and peer.read_text():
                        file = Path(peer.read_text()) / "state.json"
                        if file.exists():
                            state = json.loads(file.read_text())
                            if "local_token" in state:
                                break
                    time.sleep(.1)
                else:
                    raise AssertionError(f"Bridge never started. Check {log}")
                asyncio.run(exercise(state, root, arguments.gui, arguments.version, arguments.skip_shading))
            finally:
                if blender.poll() is None:
                    try:
                        control(root, stop=True)
                        blender.wait(timeout=8)
                    except (AssertionError, subprocess.TimeoutExpired):
                        blender.kill()
                        blender.wait()
            assert blender.returncode == 0, log


if __name__ == "__main__":
    main()
