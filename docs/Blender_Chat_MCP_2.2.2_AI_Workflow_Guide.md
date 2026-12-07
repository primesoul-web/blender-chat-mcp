# Efficient Workflow Guide for Blender Chat MCP (v2.2.2)

> **Instructions for AI Assistants (Gemini Web / Claude / ChatGPT / Custom MCP Clients):**
> Upload or attach this file to your AI chat session alongside the **Blender Chat MCP** connector. Follow every rule, schema pattern, and verification workflow below whenever the user asks you to inspect, build, edit, animate, light, or export in Blender.

---

## Core Operating Principle

**Treat Blender as a single-threaded state machine:**
1. Pick the **smallest Tool Set** needed for the task (or handle `All` carefully).
2. Check active permissions with `scene_info` before making edits.
3. Group `1–25` related edits into a single **`batch`** call (or serialize standalone calls sequentially—never fire burst parallel tool calls).
4. Verify geometry, layout, and camera framing through **structured JSON bounds & spatial metadata** (`measure_objects`, `analyze_mesh`, `objects_in_camera_view`, `capture_views` with `include_screen_positions: true`, `validate_scene`) rather than relying on viewport images.

---

## 1. Connection, Setup & Tool Sets

### Cloudflare Quick Tunnels & Connector Linking
Every time the user restarts the Blender Chat MCP bridge in **Web via Cloudflare** mode, Cloudflare issues a brand-new temporary HTTPS URL and pairing code.
- **Delete before re-adding:** Remove the previous custom connector whenever the tunnel URL changes.
- **Refresh the browser tab:** Immediately reload the Gemini browser tab (`F5`) after deleting a prior connector before adding the new URL. Skipping the refresh frequently triggers `"Account linking is required"` on the new tunnel.
- **Sync after switching Tool Sets:** Changing **Tool Set** inside Blender (`N → Chat MCP`) hides or exposes tools on the MCP server. Always refresh/sync the connector in the AI web UI after changing Tool Sets.

### Choosing the Right Tool Set (`All` 114 vs. Focused Sets)

| Tool Set | Tools | Best Used For | Operational Notes |
| --- | ---: | --- | --- |
| **Core** | 29 | Scene inspection, primitives, layout, camera framing, properties, `batch`, `undo`/`redo`. | Fastest routing; ideal for layout passes and quick edits. |
| **Modeling** | 67 | Mesh creation/editing, edge marks, UVs, modifiers, Geometry Nodes, shape keys, collections. | Best default for asset building without lookdev clutter. |
| **Animation** | 33 | Keyframes, F-curve interpolation, armatures, bone constraints, turntables, timeline control, physics. | Clean schema for rigging and motion passes. |
| **Presentation** | 46 | Materials, lighting rigs, studio cycloramas, world background, color management, rendering, file I/O. | Ideal for staging, lookdev, and final renders. |
| **All** | 114 | End-to-end modeling, rigging, physics, lookdev, rendering, and file I/O in one session. | In Gemini, approve tools individually/lazily instead of clicking bulk *"Always allow"* (which can fail with Error `13`); very large schemas may occasionally drop a tool (e.g. `unknown_tool` on `camera_frame_objects`), so switch to a smaller Tool Set if needed. |

### Required Blender Setup & Prerequisites
Always call `scene_info` as your **first tool call** in a session to verify permissions and scene state:
- **Object Mode:** Blender must be in **Object Mode** before issuing built-in MCP edits; Edit Mode or modal dialogs block operators.
- **Permission Switches (`N → Chat MCP`):**
  - **Allow Scene Edits:** Required for any creation, transform, material, or modifier edit.
  - **Allow Deletion:** Required for `delete_object`, `join_objects`, `remove_modifier`, `remove_shape_key`, `remove_physics`, `delete_keyframes`, destructive `mesh_edit` ops, `create_lighting_rig(replace_existing=true)`, and replacement `convert_object`.
  - **Allow File Writes:** Required for `save_blend`, `export_object`, and `render_animation`.
  - *(All toggles reset to OFF when the bridge stops or a new `.blend` file loads.)*
- **Export Folder & Asset Folder:** Both paths in **Edit → Preferences → Add-ons → Blender Chat MCP** must point to **existing directories on disk** before using file tools. Pointing both to the same folder enables immediate round-trip `export_object` → `import_file` / `append_from_blend` workflows.

---

## 2. Speed & Reliability: `batch` + Sequential Execution

### Avoiding `"Blender is busy"`
Blender executes Python API mutations on its main thread. Sending a burst of parallel MCP tool calls causes the bridge lock to reject overlapping requests with:
> `"Blender is busy. Wait for its current requests to finish."`

- **DO NOT** emit parallel tool calls (`call 1..8` simultaneously).
- **DO** execute standalone calls strictly one at a time, OR group `1–25` related edits into a single **`batch`** call (which eliminates lock contention and creates **1 atomic undo step**).

### Mastering `batch`: Preflight, Chaining & Error Modes
- **Preflight with `dry_run: true`:** Validates tool names, argument schemas, permissions, and step references without modifying the scene. Returns `{"status": "preflight_passed", "steps": N}`.
- **Chain assigned names:** Blender automatically appends suffixes like `.001` when a name already exists. Reference earlier step outputs with **`$1.name`** (step 1's assigned name) or **`$last.name`** so downstream steps never miss renamed objects.
- **`on_error`: `"STOP"` vs. `"CONTINUE"`:**
  - Keep the default **`"STOP"`** for dependent modeling chains.
  - Use **`"CONTINUE"`** only for independent cleanup or diagnostics (completed earlier steps stay in the scene until reverted with one `undo`).
- **Exclusions:** `batch` excludes async jobs (renders, physics bakes, `uv_unwrap`, `set_viewport_camera`), file writes, and Python execution—run those sequentially outside `batch`.

**Example `batch` payload:**
```json
{
  "dry_run": false,
  "on_error": "STOP",
  "steps": [
    {
      "tool": "create_primitive",
      "arguments_json": "{\"kind\":\"cylinder\",\"name\":\"Demo_Peg\",\"location\":[-4,0,0],\"scale\":[0.3,0.3,0.6]}"
    },
    {
      "tool": "add_geometry_nodes",
      "arguments_json": "{\"name\":\"$1.name\",\"preset\":\"GRID_ARRAY\"}"
    },
    {
      "tool": "set_geometry_nodes_input",
      "arguments_json": "{\"name\":\"$1.name\",\"input\":\"Count X\",\"value_json\":\"3\"}"
    }
  ]
}
```

### `undo`, `redo`, and the Manual-Change Guard
- Check `undo_history` before rolling back.
- If the scene already had edits or objects created outside the bridge's tracked baseline, `undo` blocks with a manual-change guard message.
- Once you confirm `undo_history` shows the exact tool entry you want to revert, call `undo` (or `redo`) with **`force: true`**. *(Note: Blender 3.3's `use_extra_user` runtime flag issue is fixed in v2.2.2.)*

---

## 3. Spatial Awareness & Verification Without Viewport Images

> [!IMPORTANT]
> **Platform Limitation in Gemini Web:** Gemini's custom MCP connector currently strips `type: "image"` content blocks returned by `capture_viewport`, `capture_views`, `render_preview`, and `render_image`, surfacing only their JSON metadata (`width`, `height`, `source`, `view`, `shading`). **Never claim you can visually inspect colors, lighting, or silhouettes from those tool calls alone.**

### Programmatic Verification Toolkit
Use Blender Chat MCP's structured spatial, topological, and camera-projection outputs to verify layout and geometry deterministically:

| Tool | What It Verifies Programmatically | Recommended Parameters |
| --- | --- | --- |
| `scene_tree` | Collection hierarchy, object types, and parent-child relationships. | `format: "TEXT"` (default) |
| `inspect_object` | Location, rotation, scale, world dimensions, vertex/face counts, materials, modifiers. | `name: "<ExactName>"` |
| `measure_objects` | World-space min/max bounds, center-to-center distances, and bounding-box overlaps. | `names: ["ObjA", "ObjB"]` |
| `analyze_mesh` | Non-manifold edges, boundary edges, loose verts, flipped normals, UV layers, local bounds. | `name: "<MeshName>"` |
| `objects_in_camera_view` | `FULL` / `PARTIAL` / `OUTSIDE` status, 2D screen box, frame coverage, center-ray occluder. | `check_occlusion: true` |
| `capture_views` | Normalized 2D viewport screen coordinates (`xy` and `in_view`) for every object. | `include_screen_positions: true`, `label_objects: true` |
| `scene_diff` | Exact `ADDED`, `REMOVED`, and `CHANGED` objects/transforms since a snapshot token. | Save token first; pass `since` later |
| `validate_scene` | 12 automated checks: camera, lights, scale, materials, textures, unused data, normals, overlap, naming, animation, render, poly count. | Omit `checks` to run all 12 |

### When to Ask the User for a Screenshot
Ask the user to inspect the Blender viewport or paste a screenshot whenever aesthetic judgment matters:
- Verifying procedural shader lookdev
- Checking light/shadow contrast
- Judging organic silhouette proportions
- Confirming text readability in a camera render

---

## 4. Fast Scene Building Workflows (Best-Practice Tool Chains)

### Layout & Placement Chain
Coordinates use **Blender units**, **XYZ Euler degrees**, **Z-up**, and **`FRONT = -Y`** (front view looks along `+Y`). Avoid manual bounding-box math—use evaluated-bounds layout tools instead:
1. **Anchor the base:** Place your primary reference mesh, then use **`place_relative`** (`ON_TOP`, `BELOW`, `LEFT`, `RIGHT`, `FRONT`, `BEHIND` with optional `gap` and `align_x` / `align_y` / `align_z`) to snap secondary objects cleanly against evaluated bounds.
2. **Align & space groups:** Use **`align_objects`** (`MIN`, `CENTER`, `MAX` on `X`/`Y`/`Z`) and **`distribute_objects`** (`EVEN_GAP` or `EVEN_CENTER`) across 3+ objects.
3. **Ground onto uneven meshes:** Use **`drop_to_surface`** to drop an object onto a floor or terrain mesh (ensure the object starts above the surface).
4. **Group transforms & hierarchy:** Use **`transform_objects`** with `pivot: "GROUP_CENTER"` or `"OBJECT"` to move/rotate assemblies together, and **`set_parent`** (`keep_world: true`) to lock sub-assemblies without jumping.

### Modeling, Modifiers, Edge Marks & Geometry Nodes
- **Primitives & custom meshes:** Default primitives are **2 units** wide/tall before scaling. For custom geometry via `create_mesh`, pass outward **counter-clockwise (CCW)** face winding and verify with `analyze_mesh`.
- **Object-Mode mesh edits:** Use **`mesh_edit`** (`EXTRUDE_FACES`, `INSET_FACES`, `BEVEL_EDGES`, `SUBDIVIDE`, `RECALC_NORMALS`, etc.) with `NORMAL`, `BOX`, `INDICES`, or `ALL` selectors—no Edit Mode switch required.
- **Edge marks (`mark_edges`):** Reliably supports `CREASE`, `BEVEL_WEIGHT`, `SHARP`, and `SEAM` across Blender `3.3–5.3` with `ANGLE`, `BOUNDARY`, `INDICES`, or `ALL` selectors, updates, and `clear: true`.
- **Geometry Nodes presets:** Add `GRID_ARRAY`, `SCATTER_ON_SURFACE`, `CURVE_TO_PIPE`, or `NOISE_DISPLACE` via **`add_geometry_nodes`**, then adjust exposed sockets with **`set_geometry_nodes_input`** (pass JSON-encoded `value_json`, e.g. `"3"` or `"0.15"` — works across Blender `3.3–5.3` including Blender 5.2+ RNA modifier inputs).
- **Deformation targets:** Build blendshapes with **`create_shape_key`** (auto-creates `Basis`), offset vertices via **`displace_shape_key`**, and dial weights with **`set_shape_key`**.

### Lookdev, Staging & Render Settings
- **Fast procedural materials:** Use **`create_material_preset`** (15 presets including `WOOD`, `METAL_BRUSHED`, `METAL_POLISHED`, `GOLD`, `GLASS`, `PLASTIC`, `RUBBER`, `CONCRETE`, `BRICK`, `MARBLE`, `FABRIC`, `LEATHER`, `GRASS`, `WATER`, `EMISSIVE`) with `assign_to` to create and assign in one call.
- **Custom shader graphs:** Use **`create_node_material`** when you need custom node wiring. **CRITICAL:** Each link in `links` must be a **4-element array** `["source_id", "output_socket", "dest_id", "input_socket"]` (not a dict):
  ```json
  {
    "name": "Custom_Satin_Mat",
    "spec": "{\"nodes\":[{\"id\":\"bsdf\",\"type\":\"ShaderNodeBsdfPrincipled\",\"inputs\":{\"Roughness\":0.3}},{\"id\":\"out\",\"type\":\"ShaderNodeOutputMaterial\"}],\"links\":[[\"bsdf\",\"BSDF\",\"out\",\"Surface\"]]}"
  }
  ```
- **One-call staging:** Use **`setup_studio`** (`PLANE` or `CYCLORAMA`) for a complete floor, matte material, softboxes, world background, and framed camera—or combine **`create_lighting_rig`** (`THREE_POINT`, `STUDIO_SOFTBOX`, `SUN_OUTDOOR`, etc.), **`camera_frame_objects`**, and **`create_turntable`**.
- **Engine-specific render rules:** Always call **`set_render_engine`** (`EEVEE` or `CYCLES`) *before* **`set_render_settings`**. Passing `denoise` (even `denoise: false`) to `set_render_settings` requires `CYCLES`; **omit `denoise`** when targeting `EEVEE`.

### Built-In Tools vs. `execute_python`
- **Blocked in Gemini Web:** Gemini's platform safety policy blocks `execute_python` even when enabled in Blender. **Never build a Gemini workflow that relies on `execute_python`.**
- **Use Instead:** Discover RNA properties with **`list_properties`**, read/write them via **`get_property`** / **`set_property`**, build shaders with **`create_node_material`**, and compose operations with **`batch`**.

---

## 5. Async Jobs & Scene Hygiene

### Polling Long-Running Jobs with `get_job_result`
Several tools run asynchronously so Blender stays responsive and return `{"status": "processing", "job_id": "..."}`:
- **Async tools:** `render_image`, `render_animation`, `uv_unwrap`, `settle_physics`, `bake_physics`, `set_viewport_camera`, `execute_python`.
- Always poll **`get_job_result`** sequentially until `status` becomes `"complete"` (or error).
- **Cancel rigid-body bakes:** Call `get_job_result(job_id="...", cancel=true)`, then poll until cancelled.
- **Physics prerequisites:** `settle_physics` requires static meshes without existing rigid bodies, animations, or constraints. If `bake_physics` was run earlier, free the bake in Blender before modifying rigid-body setups.
- **Exact modifier names:** `remove_physics` and `remove_modifier` match exact names (e.g. `"Chat Cloth"`, not `"Cloth"`). Check `inspect_object` first.

### Keeping Scenes Tidy
- **Persist session context:** Use **`write_notes`** (`REPLACE` or `APPEND`, up to 20,000 chars) and **`read_notes`** to save naming conventions, scale targets, or checkpoint status directly inside the `.blend` file.
- **Purge orphan datablocks:** Deleting objects leaves zero-user meshes, materials, and node groups (flagged by `validate_scene` under `UNUSED_DATA`). Call **`purge_unused_data`** by kind (`meshes`, `materials`, `node_groups`, `images`) after cleanup.
- **Keep an active camera:** Deleting a temporary studio camera can leave `active_camera: null`, blocking `render_animation`. Run **`update_camera(..., make_active=true)`** on your main camera after removing test rigs.

---

## 6. Quick Troubleshooting & Prompting Cheat Sheet

| Error / Symptom | Root Cause | Fix |
| --- | --- | --- |
| `"Account linking is required"` | Stale browser tab cache after deleting prior connector | Delete old connector, **refresh tab (`F5`)**, then re-add URL + pairing code. |
| Bulk `"Always allow"` Error `(13)` | Approving all 114 tools at once hits Gemini's batch limit | Use a focused Tool Set (`Core` 29 / `Modeling` 67) or approve tools individually. |
| `unknown_tool` on valid tool | Occasional router drop under 114-tool schemas | Retry once or switch to a smaller Tool Set and refresh the connector. |
| `"Blender is busy..."` | Parallel MCP calls collided on main thread | Serialize calls sequentially or group 1–25 edits into `batch`. |
| `undo` manual-change guard | Scene edits predate bridge baseline | Check `undo_history` first, then call `undo` with `force: true`. |
| Export/Asset Folder error | Configured folder is blank or missing on disk | Create the directory on disk and set both in Blender Add-on Preferences. |
| Denoising needs Cycles | `denoise` passed under `EEVEE` | Omit `denoise` for `EEVEE`, or call `set_render_engine("CYCLES")` first. |
| `create_node_material` link error | Dict objects passed instead of 4-item link arrays | Use `[["bsdf", "BSDF", "out", "Surface"]]`. |
| `execute_python` blocked | Gemini platform policy blocks arbitrary Python | Use `list_properties`, `set_property`, `create_node_material`, and built-ins. |
| `capture_viewport` has no image | Gemini MCP drops `type: "image"` blocks | Use `objects_in_camera_view`, `measure_objects`, `validate_scene`, or ask user for a screenshot. |

### High-Leverage Prompting Patterns
- **State discovery first:** *"Check `scene_info` and `scene_tree` first, then run edits sequentially or in `batch` so Blender doesn't report busy."*
- **Preflight + atomic builds:** *"Build the assembly in one `batch` call (preflight with `dry_run: true` first), chaining names via `$last.name`."*
- **Programmatic QA pass:** *"Verify topology with `analyze_mesh`, check gaps with `measure_objects`, confirm framing with `objects_in_camera_view`, and run `validate_scene`."*
- **Protect existing work:** *"Put new assets in a dedicated collection, leave original objects untouched, and run `purge_unused_data` after cleanup."*
