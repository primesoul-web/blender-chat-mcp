# GitHub Copilot Instructions — Web Chat Blender MCP

This repository hosts **Blender Chat MCP (v2.2.2)**, a Blender add-on + Python standard-library Streamable HTTP MCP bridge exposing 114 Blender tools to web AI chats (Gemini Web, Claude, ChatGPT) and local MCP clients (including GitHub Copilot / VS Code MCP).

## Architecture Rules

1. **Zero External Dependencies in `blender_chat_mcp/`:**
   - `blender_chat_mcp/` (including `bridge.py` and `oauth.py`) must use **only** Python 3.10+ standard library and Blender's built-in modules (`bpy`, `bmesh`, `mathutils`, `bpy_extras`).
   - Only `tests/` may use `httpx` and `mcp`.
2. **Thread & Main-Thread Safety:**
   - `bridge.py` runs in a companion subprocess and exchanges JSON IPC files (`req_*.json` / `res_*.json`) with Blender's main-thread timer in `blender_chat_mcp/__init__.py`.
   - Never call `bpy` or `bmesh` from background threads.
3. **Blender 3.3 – 5.3 Compatibility:**
   - Maintain compatibility across Blender `3.3.0` through `5.3.0`.
   - In `mesh_details.py`, when creating legacy BMesh layers (`legacy_layer.verify()`), always reacquire `bm.edges` from a fresh `mesh_copy(mesh)` and index via `indices` to avoid `ReferenceError: BMesh data of type BMEdge has been removed`.
   - In `awareness.py`, keep `use_extra_user` excluded from the scene signature so Blender 3.3 undo/redo remapping does not falsely reset tracked history.
   - In `geometry_presets.py`, use `_set_modifier_input` to support both Blender 5.2+ RNA `modifier.properties.inputs` and legacy `modifier[identifier]` custom properties.
   - In `__init__.py`, keep dependency modules (`transactions`, `scene`, `modeling`, `object_tools`, `meshops`) ordered before callers in the `importlib.reload` tuple.
4. **Security & Privacy Invariants:**
   - `Allow Scene Edits`, `Allow Deletion`, `Allow File Writes`, and `Allow Python Execution` default to `False` and reset on bridge stop or `.blend` file load.
   - `fileio.py` and `modeling.py` enforce relative paths contained strictly inside `export_folder` / `asset_folder`.
   - `oauth.py` enforces S256 PKCE + one-time pairing code; `bridge.py` allows `Origin: null` strictly for `POST /authorize` while still validating `Host`.
   - Never log OAuth secrets, tokens, headers, or query strings.
5. **Build & Verification:**
   - Rebuild `dist/Blender_Chat_MCP_<version>.zip` using `python scripts/build.py`.
   - Update `docs/TOOLS_REFERENCE.md` if tool schemas in `blender_chat_mcp/tools.py` change.
