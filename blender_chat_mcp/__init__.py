"""Register the bridge controls and dispatch scene tools on Blender's main thread."""

bl_info = {
    "name": "Blender Chat MCP",
    "author": "Blender Chat MCP contributors",
    "version": (2, 2, 2),
    "blender": (3, 3, 0),
    "location": "3D Viewport > Sidebar > Chat MCP",
    "description": "Connect an MCP-compatible AI chat to the active Blender scene",
    "category": "Interface",
}

import importlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import webbrowser
from contextlib import nullcontext
from pathlib import Path

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, IntProperty, StringProperty

# Blender can retain submodules across re-enable or an add-on upgrade.
# Reload dependencies before modules that import names from them.
for module_name in (
    "ipc", "oauth", "tools", "transactions", "scene", "modeling", "object_tools",
    "capture_labels", "vision", "scripting", "meshops", "animation", "fileio",
    "studio_tools", "properties", "awareness", "placement", "presets",
    "mesh_details", "scene_review", "physics", "geometry_presets",
):
    loaded_module = sys.modules.get(f"{__package__}.{module_name}")
    if loaded_module is not None:
        importlib.reload(loaded_module)

from .ipc import read_json, write_json
from .oauth import validate_public_origin
from .scene import FILE_WRITE_TOOLS, READ_ONLY_TOOLS, authorize, perform
from .fileio import SequenceRender
from .scripting import review
from .tools import PROFILES, TOOLS, check_arguments, tool_is_visible
from .awareness import clear_snapshots, scene_signature
from .transactions import DIRECT_EDITS, JOURNAL, prepare_batch
from .physics import RigidBake


ROOT = Path(__file__).resolve().parent
REQUEST = re.compile(r"req_([a-f0-9]{32})\.json")
POLL_INTERVAL = 0.10


def python_executable(override):
    if override:
        path = bpy.path.abspath(override)
        if Path(path).is_file():
            return path
        raise ValueError("The configured Python executable could not be found.")
    names = ("python.exe", "python3.exe") if os.name == "nt" else (
        f"python{sys.version_info.major}.{sys.version_info.minor}", "python3", "python"
    )
    bundled = [Path(sys.prefix) / subdir / name for subdir in ("bin", "") for name in names]
    candidates = [Path(sys.executable), *bundled]
    for path in candidates:
        if path.name.lower().startswith("python") and path.is_file() and os.access(path, os.X_OK):
            return str(path)
    for program in names:
        found = shutil.which(program)
        if found:
            return found
    raise ValueError("Set a Python 3.10+ executable in the Blender Chat MCP add-on preferences.")


def cloudflared_executable(override):
    if override:
        result = bpy.path.abspath(override)
        if not Path(result).is_file():
            raise ValueError("The configured cloudflared executable could not be found.")
        return result
    found = shutil.which("cloudflared")
    if found:
        return found
    raise ValueError("Install Cloudflare cloudflared or set its location in the Chat MCP add-on preferences.")


class Runtime:
    def __init__(self):
        self.directory = None
        self.process = None
        self.status = {}
        self.window = None
        self.viewport_pointer = None
        self.pending_edit = None
        self.edit_result = None
        self.allow_edits = False
        self.allow_deletion = False
        self.allow_file_writes = False
        self.stopping = False
        self.last_heartbeat = 0
        self.last_cleanup = 0
        self.sequence = None
        self.bake = None
        self.bake_commit = None
        self.request_deadline = None
        self.profile = "ALL"

    def start(self, preferences, window, area=None):
        if self.process and self.process.poll() is None:
            raise ValueError("Stop the current bridge before starting another.")
        executable = python_executable(preferences.python_path)
        command = [executable, "-E", "-s", "-B", str(ROOT / "bridge.py"), "--mode", preferences.mode]
        if preferences.mode == "quick":
            command.extend(["--cloudflared", cloudflared_executable(preferences.cloudflared_path)])
        elif preferences.mode == "external":
            origin = validate_public_origin(preferences.public_origin.strip())
            command.extend(["--public-origin", origin, "--port", str(preferences.local_port)])
        for redirect in preferences.extra_redirects.split():
            command.extend(["--redirect", redirect])

        self.clean_directory()
        self.directory = Path(tempfile.mkdtemp(prefix="blender-chat-mcp-"))
        (self.directory / "heartbeat").touch()
        command.extend(["--directory", str(self.directory)])
        try:
            with (self.directory / "bridge.log").open("wb") as log:
                self.process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                                                stderr=subprocess.STDOUT, start_new_session=os.name != "nt",
                                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            self.clean_directory()
            raise
        self.window = window
        self.viewport_pointer = area.as_pointer() if area and area.type == "VIEW_3D" else None
        self.status = {"status": "starting", "message": "Starting bridge…"}
        self.stopping = False
        self.last_heartbeat = time.monotonic()
        self.allow_edits = False
        self.allow_deletion = False
        self.allow_file_writes = False

    def clean_directory(self):
        if self.directory:
            shutil.rmtree(self.directory, ignore_errors=True)
            self.directory = None

    def stop(self, wait=False):
        JOURNAL.clear()
        clear_snapshots()
        review.cancel()
        self.finish_sequence("The bridge stopped.")
        self.cancel_bake(bpy.context, "The bridge stopped.")
        self.allow_edits = False
        self.allow_deletion = False
        self.allow_file_writes = False
        self.status = {"status": "stopping", "message": "Stopping bridge…"}
        self.stopping = True
        if self.directory:
            (self.directory / "stop").touch()
        if wait and self.process is not None and self.process.poll() is None:
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                try:
                    self.process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
        if self.process is None or self.process.poll() is not None:
            self.process = None
            self.window = None
            self.status = {}
            self.stopping = False
            self.clean_directory()

    def refresh(self):
        if not self.directory or self.stopping:
            return
        try:
            self.status = read_json(self.directory / "state.json")
        except (OSError, ValueError):
            pass

    def set_profile(self, profile):
        self.profile = profile
        if self.directory:
            write_json(self.directory / "profile.json", {"profile": profile})

    def run_request(self, context, request):
        name, args = request["tool"], request["arguments"]
        if not tool_is_visible(name, self.profile):
            raise ValueError(f"{name} is not in the active Tool Set; ask the user to switch it in Blender.")
        if (name in READ_ONLY_TOOLS | FILE_WRITE_TOOLS | DIRECT_EDITS
                or name == "batch" and args.get("dry_run")
                or name == "bake_physics" and self.bake_commit is None):
            result = perform(context, name, args, self.allow_edits, self.allow_deletion, self.allow_file_writes)
            if name == "scene_info":
                result["allow_python_execution"] = context.window_manager.blender_chat_mcp.allow_python
            return result
        check_arguments(name, args)
        authorize(context, name, args, self.allow_edits, self.allow_deletion, self.allow_file_writes)
        if name == "batch":
            prepare_batch(context, args)
        context.view_layer.update()
        before = scene_signature(context)
        undo_active = context.preferences.edit.use_global_undo
        if undo_active and JOURNAL.needs_checkpoint(before) and bpy.ops.ed.undo_push.poll():
            if "FINISHED" in bpy.ops.ed.undo_push(message="Chat MCP: scene checkpoint"):
                JOURNAL.checkpoint = before
        self.pending_edit = (name, args)
        self.edit_result = None
        try:
            op = getattr(bpy.ops.blender_chat_mcp, EDIT_OPERATORS.get(name, "apply_edit"))
            op("EXEC_DEFAULT", True)
            if isinstance(self.edit_result, Exception):
                raise self.edit_result
            if self.edit_result is None:
                raise ValueError("Blender could not start the undoable edit in the current context.")
            if undo_active and not (name == "batch" and self.edit_result.get("resume_from") == 1):
                context.view_layer.update()
                JOURNAL.record(name, before, scene_signature(context))
            elif not undo_active:
                JOURNAL.clear()
            return self.edit_result
        finally:
            self.pending_edit = None
            self.edit_result = None

    def finish_sequence(self, error=None):
        if self.sequence is None:
            return
        sequence, job_id = self.sequence
        self.sequence = None
        (self.directory / f"work_{job_id}_sequence.json").unlink(missing_ok=True)
        (self.directory / f"jobprogress_{job_id}.json").unlink(missing_ok=True)
        payload = {"status": "complete", **sequence.progress(), "files": sequence.files}
        if error:
            write_json(self.directory / f"jobres_{job_id}.json",
                       {"error": f"{error} Finished {len(sequence.files)} of {sequence.total} frames."})
        else:
            write_json(self.directory / f"jobres_{job_id}.json", {"data": payload})

    def advance_sequence(self, context):
        if self.sequence is None:
            return
        sequence, job_id = self.sequence
        if not self.allow_edits or not self.allow_file_writes:
            self.finish_sequence("File-write permission was turned off.")
            return
        try:
            if sequence.step(context):
                self.finish_sequence()
            else:
                write_json(self.directory / f"jobprogress_{job_id}.json", sequence.progress())
        except (ValueError, RuntimeError, OSError, TypeError, ReferenceError) as exc:
            self.finish_sequence(str(exc))

    def finish_bake(self, job_id, payload):
        self.bake = None
        for marker in (f"work_{job_id}_bake.json", f"cancel_{job_id}.json", f"jobprogress_{job_id}.json"):
            (self.directory / marker).unlink(missing_ok=True)
        write_json(self.directory / f"jobres_{job_id}.json", payload)

    def cancel_bake(self, context, reason):
        if self.bake is None:
            return
        bake, job_id = self.bake
        try:
            bake.cancel(context)
        finally:
            self.finish_bake(job_id, {"error": reason})

    def advance_bake(self, context):
        if self.bake is None:
            return
        bake, job_id = self.bake
        if not self.allow_edits or (self.directory / f"cancel_{job_id}.json").exists():
            self.cancel_bake(context, "The rigid-body bake was cancelled.")
            return
        try:
            if not bake.advance(context):
                write_json(self.directory / f"jobprogress_{job_id}.json", bake.progress())
                return
            self.bake_commit = bake
            self.pending_edit = ("bake_physics", {})
            self.edit_result = None
            bpy.ops.blender_chat_mcp.bake_physics("EXEC_DEFAULT", True)
            if isinstance(self.edit_result, Exception):
                raise self.edit_result
            if self.edit_result is None:
                raise ValueError("Blender could not commit the rigid-body bake.")
            # Point-cache bytes are managed by Blender, outside the tracked edit journal.
            JOURNAL.clear()
            clear_snapshots()
            self.finish_bake(job_id, {"data": self.edit_result})
        except (ValueError, RuntimeError, ReferenceError, OSError, TypeError) as exc:
            self.cancel_bake(context, str(exc))
        finally:
            self.pending_edit = self.edit_result = self.bake_commit = None

    def tick(self):
        if self.process is None:
            return
        if self.process.poll() is not None:
            if self.stopping:
                self.stop()
            else:
                self.refresh()
                message = self.status.get("message") if self.status.get("status") == "error" else (
                    "The companion process closed. Check its log and restart the bridge."
                )
                self.status = {"status": "error", "message": message}
                self.process = None
                self.allow_edits = self.allow_deletion = self.allow_file_writes = False
                self.finish_sequence("The companion process closed.")
                self.cancel_bake(bpy.context, "The companion process closed.")
            redraw()
            return
        if self.stopping:
            return
        now = time.monotonic()
        if review.job and now >= review.expires:
            review.cancel()
        if now - self.last_heartbeat >= 1:
            (self.directory / "heartbeat").touch()
            previous = self.status
            self.refresh()
            if previous != self.status:
                redraw()
            self.last_heartbeat = now
        if self.status.get("status") != "ready":
            return
        windows = bpy.context.window_manager.windows
        window = next((candidate for candidate in windows if candidate == self.window), None)
        if window is None:
            window = next(iter(windows), None)
        chosen = next((a for a in window.screen.areas if a.type == "VIEW_3D" and
                       a.as_pointer() == self.viewport_pointer), None) if window else None
        if chosen is None and window and not bpy.app.background:
            candidates = [area for area in window.screen.areas if area.type == "VIEW_3D"]
            chosen = max(candidates, key=lambda area: area.width * area.height, default=None)
        if chosen:
            region = next(r for r in chosen.regions if r.type == "WINDOW")
            override = bpy.context.temp_override(window=window, area=chosen, region=region)
        else:
            override = bpy.context.temp_override(window=window) if window else nullcontext()
        with override:
            self.advance_sequence(bpy.context)
            self.advance_bake(bpy.context)
            for path in sorted(self.directory.glob("req_*.json"))[:4]:
                match = REQUEST.fullmatch(path.name)
                if match is None:
                    continue
                command_id = match.group(1)
                claimed = self.directory / f"work_{command_id}.json"
                try:
                    path.replace(claimed)
                except (FileNotFoundError, PermissionError):
                    continue
                response = self.directory / f"res_{command_id}.json"
                try:
                    request = read_json(claimed)
                    if request.get("job_id"):
                        response = self.directory / f"jobres_{command_id}.json"
                    if time.time() >= request["deadline"]:
                        raise ValueError("The request expired before Blender could start it.")
                    if bpy.context.scene is None:
                        raise ValueError("Open a Blender project to provide an active scene.")
                    name = request["tool"]
                    if not tool_is_visible(name, self.profile):
                        raise ValueError(f"{name} is not in the active Tool Set; ask the user to switch it in Blender.")
                    if self.bake is not None and name not in READ_ONLY_TOOLS:
                        raise ValueError("Wait for or cancel the active rigid-body bake before editing.")
                    if name == "bake_physics" and self.sequence is not None:
                        raise ValueError("Stop the active render sequence before baking.")
                    if name == "execute_python":
                        if not self.allow_edits or not bpy.context.window_manager.blender_chat_mcp.allow_python:
                            raise ValueError("Enable Allow Scene Edits and Allow Python Execution in Blender.")
                        review.submit(self.directory, command_id, request["arguments"]["code"])
                        redraw()
                        continue
                    if request["tool"] == "render_animation" and self.sequence is not None:
                        raise ValueError("A render animation job is already running.")
                    self.request_deadline = request["deadline"]
                    value = self.run_request(bpy.context, request)
                    if isinstance(value, RigidBake):
                        self.bake = (value, command_id)
                        (self.directory / f"work_{command_id}_bake.json").touch()
                        write_json(self.directory / f"jobprogress_{command_id}.json", value.progress())
                        continue
                    if isinstance(value, SequenceRender):
                        self.sequence = (value, command_id)
                        (self.directory / f"work_{command_id}_sequence.json").touch()
                        write_json(self.directory / f"jobprogress_{command_id}.json", value.progress())
                        continue
                    result = {"data": value}
                except (ValueError, RuntimeError, OSError, TypeError) as exc:
                    result = {"error": str(exc)}
                except Exception:
                    traceback.print_exc()
                    result = {"error": "Blender could not complete the tool call. See its system console."}
                finally:
                    self.request_deadline = None
                    claimed.unlink(missing_ok=True)
                write_json(response, result)
        if now - self.last_cleanup > 10:
            for path in self.directory.glob("res_*.json"):
                try:
                    if time.time() - path.stat().st_mtime > 60:
                        path.unlink(missing_ok=True)
                except FileNotFoundError:
                    pass
            self.last_cleanup = now


runtime = Runtime()


def redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def tick():
    try:
        runtime.tick()
    except (OSError, RuntimeError):
        traceback.print_exc()
    return POLL_INTERVAL


@persistent
def lock_on_file_load(_unused):
    JOURNAL.clear()
    clear_snapshots()
    review.cancel()
    runtime.finish_sequence("The blend file changed.")
    runtime.cancel_bake(bpy.context, "The blend file changed.")
    sync_permissions()


@persistent
def forget_native_history(_unused):
    if not JOURNAL.operating:
        JOURNAL.clear()
        clear_snapshots()
        review.cancel()
        runtime.finish_sequence("Blender undo history changed.")
        runtime.cancel_bake(bpy.context, "Blender undo history changed.")


class CHATMCP_Preferences(bpy.types.AddonPreferences):
    bl_idname = __package__

    mode: EnumProperty(name="Connection", items=[
        ("quick", "Web via Cloudflare", "Generate a temporary public HTTPS URL"),
        ("external", "Own HTTPS Tunnel", "Use a stable public HTTPS reverse proxy pointing to Blender"),
        ("local", "Local Only", "Bind to this computer for a local MCP client"),
    ], default="quick")
    export_folder: StringProperty(name="Export Folder", subtype="DIR_PATH", description="Folder for file outputs")
    asset_folder: StringProperty(name="Asset Folder", subtype="DIR_PATH", description="Folder for textures and HDRIs")
    cloudflared_path: StringProperty(name="Cloudflared Executable", subtype="FILE_PATH")
    python_path: StringProperty(name="Python 3.10+ Override", subtype="FILE_PATH")
    public_origin: StringProperty(name="Public HTTPS Origin", default="https://blender.example.com")
    local_port: IntProperty(name="Fixed Local Port", default=8765, min=1024, max=65535)
    extra_redirects: StringProperty(name="Extra OAuth Redirect URLs",
                                    description="Space-separated exact HTTPS callbacks supplied by trusted clients")

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "mode")
        if self.mode == "quick":
            layout.prop(self, "cloudflared_path")
        elif self.mode == "external":
            layout.prop(self, "public_origin")
            layout.prop(self, "local_port")
        layout.prop(self, "python_path")
        layout.prop(self, "extra_redirects")
        layout.prop(self, "asset_folder")
        layout.prop(self, "export_folder")


class SceneEdit:

    @classmethod
    def poll(cls, context):
        return runtime.pending_edit is not None

    def execute(self, context):
        try:
            name, args = runtime.pending_edit
            runtime.edit_result = perform(context, name, args, runtime.allow_edits, runtime.allow_deletion, runtime.allow_file_writes)
        except (ValueError, RuntimeError, OSError, TypeError) as exc:
            runtime.edit_result = exc
            return {"CANCELLED"}
        if name == "batch" and runtime.edit_result.get("resume_from") == 1:
            return {"CANCELLED"}
        return {"FINISHED"}


class CHATMCP_OT_apply_edit(SceneEdit, bpy.types.Operator):
    bl_idname = "blender_chat_mcp.apply_edit"
    bl_label = "Edit Scene from Chat MCP"
    bl_options = {"INTERNAL", "UNDO"}


EDIT_OPERATORS = {name: name for name in TOOLS
                  if name not in READ_ONLY_TOOLS | FILE_WRITE_TOOLS | DIRECT_EDITS | {"execute_python"}}
EDIT_CLASSES = tuple(
    type("CHATMCP_OT_" + name, (SceneEdit, bpy.types.Operator), {
        "__module__": __name__, "bl_idname": "blender_chat_mcp." + name,
        "bl_label": "Chat MCP: " + name, "bl_options": {"INTERNAL", "UNDO"},
    }) for name in EDIT_OPERATORS
)


class CHATMCP_OT_start(bpy.types.Operator):
    bl_idname = "blender_chat_mcp.start"
    bl_label = "Start Bridge"

    def execute(self, context):
        try:
            runtime.start(context.preferences.addons[__package__].preferences, context.window, context.area)
            sync_permissions()
            runtime.set_profile(context.window_manager.blender_chat_mcp.tool_set)
        except (OSError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        redraw()
        return {"FINISHED"}


class CHATMCP_OT_stop(bpy.types.Operator):
    bl_idname = "blender_chat_mcp.stop"
    bl_label = "Stop Bridge"

    def execute(self, context):
        runtime.stop()
        sync_permissions()
        redraw()
        return {"FINISHED"}


class CHATMCP_OT_copy(bpy.types.Operator):
    bl_idname = "blender_chat_mcp.copy"
    bl_label = "Copy Value"

    field: EnumProperty(items=[
        ("url", "MCP URL", ""), ("pairing_code", "Pairing Code", ""), ("client_id", "Client ID", ""),
        ("client_secret", "Client Secret", ""), ("local_token", "Local Bearer Token", ""),
    ])

    def execute(self, context):
        runtime.refresh()
        value = runtime.status.get(self.field)
        if not value:
            self.report({"WARNING"}, "The bridge is still starting or has disconnected.")
            return {"CANCELLED"}
        context.window_manager.clipboard = value
        self.report({"INFO"}, "Copied to clipboard.")
        return {"FINISHED"}


class CHATMCP_OT_log(bpy.types.Operator):
    bl_idname = "blender_chat_mcp.log"
    bl_label = "Open Bridge Log"

    def execute(self, context):
        if runtime.directory:
            tunnel = runtime.directory / "cloudflared.log"
            log = tunnel if tunnel.is_file() else runtime.directory / "bridge.log"
            if log.is_file():
                webbrowser.open(log.as_uri())
                return {"FINISHED"}
        return {"CANCELLED"}


def edit_permission_changed(self, context):
    runtime.allow_edits = self.allow_edits
    if not self.allow_edits:
        self.allow_deletion = False
        self.allow_file_writes = False
        self.allow_python = False


def file_permission_changed(self, context):
    runtime.allow_file_writes = self.allow_file_writes
    if not self.allow_file_writes:
        runtime.finish_sequence("File-write permission was turned off.")


def delete_permission_changed(self, context):
    runtime.allow_deletion = self.allow_deletion


class CHATMCP_OT_review_script(bpy.types.Operator):
    bl_idname = "blender_chat_mcp.review_script"
    bl_label = "Review Python Script"

    def execute(self, context):
        if not review.job:
            return {"CANCELLED"}
        review.editor_area = context.area.as_pointer()
        context.area.type = "TEXT_EDITOR"
        context.area.spaces.active.text = review.text
        return {"FINISHED"}


class CHATMCP_OT_decide_script(bpy.types.Operator):
    bl_idname = "blender_chat_mcp.decide_script"
    bl_label = "Review Decision"
    run_script: BoolProperty(default=False)

    def execute(self, context):
        if not review.job:
            return {"CANCELLED"}
        settings = context.window_manager.blender_chat_mcp
        if self.run_script:
            if (not settings.allow_python or not runtime.allow_edits or runtime.stopping or
                context.area.type != "TEXT_EDITOR" or context.space_data.text != review.text):
                return {"CANCELLED"}
            JOURNAL.clear()
            clear_snapshots()
            area = context.area
            if area.as_pointer() == review.editor_area:
                area.type = "VIEW_3D"
                region = next(r for r in area.regions if r.type == "WINDOW")
                with context.temp_override(window=context.window, area=area, region=region):
                    review.run()
            else:
                review.run()
        else:
            if context.area.as_pointer() == review.editor_area and context.area.type == "TEXT_EDITOR":
                context.area.type = "VIEW_3D"
            review.cancel()
        redraw()
        return {"FINISHED"}


def script_header(self, context):
    if review.job and context.space_data.text == review.text:
        row = self.layout.row(align=True)
        action = row.operator(CHATMCP_OT_decide_script.bl_idname, text="Run Reviewed Script", icon="PLAY")
        action.run_script = True
        row.operator(CHATMCP_OT_decide_script.bl_idname, text="Discard")


def python_permission_changed(self, context):
    if not self.allow_python:
        review.cancel()


def profile_changed(self, context):
    runtime.set_profile(self.tool_set)


class CHATMCP_Settings(bpy.types.PropertyGroup):
    tool_set: EnumProperty(name="Tool Set", default="ALL", options={"SKIP_SAVE"},
                           description="Refresh your connector after changing the visible tools",
                           items=[(value, value.title(), "") for value in PROFILES], update=profile_changed)
    allow_file_writes: BoolProperty(name="Allow File Writes", default=False, options={"SKIP_SAVE"},
                                    update=file_permission_changed)
    allow_python: BoolProperty(name="Allow Python Execution", default=False, options={"SKIP_SAVE"},
                              description="Submit scripts for local review. Approved code has full Blender and OS access",
                              update=python_permission_changed)
    allow_edits: BoolProperty(name="Allow Scene Edits", default=False, update=edit_permission_changed,
                              options={"SKIP_SAVE"})
    allow_deletion: BoolProperty(name="Allow Deletion", default=False, update=delete_permission_changed,
                                 options={"SKIP_SAVE"})


class CHATMCP_PT_panel(bpy.types.Panel):
    bl_label = "Blender Chat MCP"
    bl_idname = "CHATMCP_PT_bridge"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Chat MCP"

    def draw(self, context):
        layout = self.layout
        wm = context.window_manager
        preferences = context.preferences.addons[__package__].preferences
        running = runtime.process is not None
        status = runtime.status.get("status")
        if not running:
            layout.prop(preferences, "mode", text="")
            layout.operator(CHATMCP_OT_start.bl_idname, icon="PLAY")
        else:
            row = layout.row()
            row.enabled = not runtime.stopping
            row.operator(CHATMCP_OT_stop.bl_idname, icon="CANCEL")
        layout.prop(wm.blender_chat_mcp, "tool_set")
        if status == "ready":
            layout.label(text="Connector online", icon="CHECKMARK")
            layout.operator(CHATMCP_OT_copy.bl_idname, text="Copy MCP URL", icon="URL").field = "url"
            layout.operator(CHATMCP_OT_copy.bl_idname, text="Copy Pairing Code", icon="KEY_HLT").field = "pairing_code"
            box = layout.box()
            box.label(text="Optional Client Credentials")
            if "local_token" in runtime.status:
                box.operator(CHATMCP_OT_copy.bl_idname, text="Copy Local Bearer Token").field = "local_token"
            box.operator(CHATMCP_OT_copy.bl_idname, text="Copy OAuth Client ID").field = "client_id"
            box.operator(CHATMCP_OT_copy.bl_idname, text="Copy OAuth Client Secret").field = "client_secret"
            layout.prop(wm.blender_chat_mcp, "allow_edits")
            if runtime.allow_edits:
                layout.prop(wm.blender_chat_mcp, "allow_deletion")
                layout.prop(wm.blender_chat_mcp, "allow_file_writes")
                layout.prop(wm.blender_chat_mcp, "allow_python")
            if review.job:
                layout.operator(CHATMCP_OT_review_script.bl_idname, text="Review Python Script")
                layout.operator(CHATMCP_OT_decide_script.bl_idname, text="Discard Script")
        elif status:
            layout.label(text=runtime.status.get("message", status), icon="ERROR" if status == "error" else "TIME")
            if status == "error":
                layout.operator(CHATMCP_OT_log.bl_idname)


classes = (CHATMCP_Preferences, CHATMCP_Settings, CHATMCP_OT_apply_edit, CHATMCP_OT_start,
           CHATMCP_OT_stop, CHATMCP_OT_copy, CHATMCP_OT_log, CHATMCP_OT_review_script,
           CHATMCP_OT_decide_script, CHATMCP_PT_panel) + EDIT_CLASSES


def sync_permissions():
    settings = bpy.context.window_manager.blender_chat_mcp
    settings.allow_edits = False
    settings.allow_deletion = False
    settings.allow_file_writes = False
    settings.allow_python = False


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.blender_chat_mcp = bpy.props.PointerProperty(type=CHATMCP_Settings)
    bpy.app.timers.register(tick, first_interval=POLL_INTERVAL, persistent=True)
    bpy.app.handlers.load_post.append(lock_on_file_load)
    bpy.app.handlers.undo_post.append(forget_native_history)
    bpy.app.handlers.redo_post.append(forget_native_history)
    bpy.types.TEXT_HT_header.append(script_header)


def unregister():
    runtime.stop(wait=True)
    if bpy.app.timers.is_registered(tick):
        bpy.app.timers.unregister(tick)
    bpy.app.handlers.load_post.remove(lock_on_file_load)
    bpy.app.handlers.undo_post.remove(forget_native_history)
    bpy.app.handlers.redo_post.remove(forget_native_history)
    bpy.types.TEXT_HT_header.remove(script_header)
    del bpy.types.WindowManager.blender_chat_mcp
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
