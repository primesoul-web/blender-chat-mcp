# Blender Chat MCP 2.2.1 — Engineering & Verification Report

**Release:** `2.2.1` (`bl_info["version"] = (2, 2, 1)`)  
**Supported Blender Minimum:** `3.3.0`  
**MCP Protocol Versions:** `2025-11-25`, `2025-06-18`, `2025-03-26` (Streamable HTTP + OAuth 2.1 S256 PKCE)  
**Catalog Size:** `114` tools across `5` selectable Tool Sets (`All`, `Core`, `Modeling`, `Animation`, `Presentation`)

---

## 1. Executive Summary

**Blender Chat MCP 2.2.1** is a zero-dependency Blender add-on and standard-library Python companion bridge that connects live Blender scenes to remote web AI chats (Gemini, Claude, ChatGPT) and local MCP clients.

Across automated Linux QA (**Blender 4.3.2**) and live end-to-end field testing (**Windows 10 + Blender 3.3.0 + Cloudflare Quick Tunnel + live Gemini Web**), **113 out of 114 tools** passed end-to-end execution, with the single remaining tool (`execute_python`) working on the add-on/local review side and blocked solely by Gemini Web's platform safety policy.

Two targeted fixes from the Windows + Blender 3.3.0 field test were integrated into **2.2.1**:
1. **`blender_chat_mcp/mesh_details.py` (`mark_edges`)**: Fixed `ReferenceError: BMesh data of type BMEdge has been removed` on Blender 3.3.0 legacy `CREASE` and `BEVEL_WEIGHT` layers by opening a fresh `mesh_copy(mesh)` (`bm_write`) after layer verification and indexing via `bm_write.edges[i]`.
2. **`blender_chat_mcp/__init__.py` (module reload order)**: Reordered `importlib.reload(...)` so shared dependencies (`transactions`, `scene`, `modeling`, `object_tools`, `meshops`) reload *before* modules that import symbols from them (`vision`, `mesh_details`, etc.), eliminating stale function references during in-place upgrades or add-on re-enable.

---

## 2. Architecture & Security Summary

```mermaid
flowchart LR
    Chat["AI Chat / MCP Client"] <-->|"HTTPS (Cloudflare Tunnel / Proxy)\nor Localhost HTTP"| Bridge["bridge.py\n(Python 3.10+ stdlib HTTP + OAuth 2.1)"]
    Bridge <-->|"File IPC (req_*.json / res_*.json)"| Addon["Blender Add-on (__init__.py)\nMain-Thread Timer Dispatch"]
    Addon -->|"bpy / bmesh API"| Scene["Active Blender Scene"]
```

- **OAuth 2.1 + S256 PKCE + One-Time Pairing Code:** Dynamic Client Registration (`/register`) and static client credentials (`blender-chat-mcp` + per-session secret) both require interactive browser approval at `/authorize` with a rotating one-time pairing code copied from Blender.
- **Strict Permission Gates (Default OFF):**
  - `Allow Scene Edits` (resets on bridge stop or `.blend` load; built-in edits enforce Object Mode)
  - `Allow Deletion` (required for removals, joins, destructive mesh operations, rig replacement)
  - `Allow File Writes` (required for `save_blend`, `export_object`, `render_animation`)
  - `Allow Python Execution` (requires local inspection in Blender's Text Editor and clicking **Run Reviewed Script**)
- **Path Containment (`fileio.py` / `modeling.py`):** Rejects absolute paths, drive letters, UNC paths, symlinks, reserved Windows names, and `..` traversal; enforces `.resolve().is_relative_to(...)` against configured **Asset Folder** and **Export Folder**.
- **Opaque-Origin Consent Fix (`bridge.py`):** Allows `Origin: null` strictly on `POST /authorize` submissions (triggered by browsers on CSP-sandboxed consent forms) while still enforcing `Host` header validation, ticket verification, and pairing-code validation.

---

## 3. Automated QA Results (Linux, Blender 4.3.2)

Source logs preserved in [`qa/`](../qa/):

| Suite | Log | Scope & Outcome |
| --- | --- | --- |
| **Targeted 2.2.1 Hotfix** | [`qa/hotfix/targeted.log`](../qa/hotfix/targeted.log) | Reproduced original `BMEdge` invalidation on 2.2.0; verified `CREASE` and `BEVEL_WEIGHT` create/update/clear and in-place ZIP upgrade + dependency reload on 2.2.1. |
| **Graphical 2.2.1 Suite** | [`qa/hotfix/gui.log`](../qa/hotfix/gui.log) | Verified all 37 new 2.2 tools in graphical Blender (`ALL` 59,156 B, `CORE` 14,935 B, `MODELING` 34,572 B, `ANIMATION` 17,376 B, `PRESENTATION` 22,478 B), invalid/permission denials, one-step batch undo/redo, manual-change guard, rigid settle & bake/cancel, all 4 Geometry Nodes presets, studio framing, capture labels, and viewport restoration. |
| **Background 2.2 Suite** | [`qa/run_background.log`](../qa/run_background.log) | Verified 34 tools runnable headless without a display (`graphical: False`). |
| **2.1 Regression Suite** | [`qa/regression.log`](../qa/regression.log) | Verified all 77 legacy 2.1 schemas, 36 legacy 2.0 contracts, OAuth DCR/static/PKCE/refresh, quick/external/local modes, and all 6 exporters (`GLB`, `GLTF`, `OBJ`, `STL`, `PLY`, `FBX`). |

---

## 4. Field Verification Results (Windows 10 + Blender 3.3.0 + Live Gemini Web)

### 4.1 Tool Execution Matrix

| Scope | Outcome | Notes |
| --- | --- | --- |
| **Tool Discovery (`All`, `Core`, `Modeling`)** | **114 / 114** discovered | Verified via Cloudflare Quick Tunnel (`cloudflared.exe`) + Dynamic Client Registration + Pairing Code. |
| **Core & Scene Tools (`29` tools)** | **29 / 29 Passed** | `scene_info`, `list_objects`, `scene_tree`, `find_objects`, `scene_diff`, `validate_scene`, `batch`, `undo`/`redo`, `capture_views`, `camera_frame_objects`, `objects_in_camera_view`, RNA property tools. |
| **Modeling, Mesh & GeoNodes (`67` tools)** | **67 / 67 Passed** | All 4 Geometry Nodes presets (`GRID_ARRAY`, `SCATTER_ON_SURFACE`, `CURVE_TO_PIPE`, `NOISE_DISPLACE`) + `set_geometry_nodes_input`, `mesh_edit`, `uv_unwrap`, shape keys, booleans, constraints, and `mark_edges` (`CREASE`, `BEVEL_WEIGHT`, `SHARP`, `SEAM` create/update/clear). |
| **Presentation, Rigging, Animation & Physics (`47` additions)** | **46 / 47 Passed** | Studio, 3-point lighting rig, procedural/node materials, armatures/weights/constraints, F-curves, turntables, `add_physics` / `bake_physics` / `remove_physics` / `settle_physics`, `render_preview`, `render_image`. |
| **Blender 3.3.0 Legacy File I/O & Exporters** | **11 / 11 Passed** | `export_object` (`GLB`, `GLTF`, `FBX`, `OBJ`, `STL`, `PLY`), `import_file` (`GLB`, `GLTF`, `STL`, `PLY`), `save_blend`, `append_from_blend`, `render_animation` (3 PNG frames). |
| **Python Execution (`execute_python`)** | **Blocked by Gemini policy** | Gemini Web's safety policy refuses arbitrary Python execution; works via local review in MCP clients that allow the call. |

### 4.2 Observed Live Gemini Web Behaviors & Mitigations

| Behavior | Root Cause | Recommended Mitigation |
| --- | --- | --- |
| **`Account linking is required` after OAuth redirect** | Deleting an existing connector without refreshing the Gemini browser tab leaves stale OAuth state on the page. | Refresh the Gemini Connectors tab (`F5`) before re-adding a connector. |
| **`Something went wrong (13)` on bulk `Always allow`** | Toggling the top **Write / delete (114)** dropdown attempts a 114-item permission update at once, rejected by Gemini's backend. | Approve tools individually/lazily in chat as prompted, or use a smaller Tool Set (`Core`, `Animation`, `Presentation`, `Modeling`). |
| **No visual image seen by model on `capture_viewport` / `render_*`** | `bridge.py` and `vision.py` emit valid MCP `type: "image"` blocks, which Gemini's custom MCP connector currently strips, passing only JSON metadata. | Use `capture_views(include_screen_positions=true)`, `objects_in_camera_view`, `measure_objects`, and `validate_scene` for programmatic checks; inspect PNGs in Blender when visual review is needed. |
| **`Blender is busy` on parallel calls** | The bridge uses a bounded worker pool for main-thread Blender safety. | Instruct the chat to call tools sequentially or group 1–25 edits into `batch`. |

---

## 5. Known Platform Boundaries

- **Tested Versions:** Blender `3.3.0` (Windows 10) and Blender `4.3.2` (Linux). Other Blender versions (`3.6`, `4.0–4.2`, `4.5`, `5.x`) have not yet been runtime-verified against this release.
- **Physics Baking:** `bake_physics` supports rigid-body simulation caches; cloth and soft-body modifiers can be added/removed, while cache baking is scoped to `RIGID_BODY`.
