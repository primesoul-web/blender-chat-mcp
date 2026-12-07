# Blender Chat MCP 2.2.1

Blender Chat MCP 2.2 exposes **114 tools**, including 37 additions. Batch related edits, inspect the result with a labeled capture or camera bounds, and undo the batch in one step if needed. All 77 tools from 2.1 keep their names and required inputs.

This maintenance release incorporates the Windows-tested **mark_edges** fix. On Blender 3.3, creating a crease or bevel-weight layer can invalidate BMesh edge references. The add-on now reacquires edges by index after verifying the layer. It also reloads shared dependencies before their callers when Blender reloads the add-on.

## Upgrade on Windows

1. In Blender, open **3D Viewport → N → Chat MCP → Stop Bridge**.
2. In **Edit → Preferences → Add-ons**, disable **Blender Chat MCP**. On Blender 3.3, choose **Install…**. On newer Blender, choose **Install from Disk** in the add-on preferences menu. Select the 2.2.1 add-on ZIP directly.
3. Enable the add-on and open **N → Chat MCP**. Choose **Tool Set → All** for the full catalog. Start the bridge in the same connection mode you used before.
4. Copy the MCP URL. If a tunnel started with a new URL, update your connector. Use **Copy Pairing Code** in Blender if the browser asks you to pair again.
5. **Refresh or reconnect the chat connector** after installing and after each Tool Set change. A connector can cache its previous list. A hidden-tool error means you need to change Tool Set in Blender or refresh the connector.

The companion uses Python 3.10 or newer and the standard library. Existing local, external and Cloudflare connection settings still apply. Check **Asset Folder** and **Export Folder** in the add-on preferences for existing import and export tools. Permissions reset when you stop the bridge or load another blend file.

## Permissions and Tool Sets

| Permission | When it applies |
| --- | --- |
| Read | An authenticated connection. Viewport captures need graphical Blender. |
| Edit | **Allow Scene Edits** in the Chat MCP panel. Built-in scene edits run in Object Mode. |
| Delete | **Allow Deletion** alongside Edit. Used by removal tools and rig replacement. |
| Write | **Allow File Writes** alongside Edit for existing save, export and render-sequence tools. |
| Python | **Allow Python Execution** alongside Edit and local review for **execute_python**. The new built-ins do not use it. |

Every call goes through the permission checks, including calls inside a batch. **Core** groups everyday scene checks and edits. **Modeling** covers mesh, shape-key and Geometry Nodes workflows. **Animation** includes rigging, keyframes and physics. **Presentation** includes cameras, lights, materials, render and file tools.

| Tool Set | 2.1.0 bytes | 2.2.1 tools | 2.2.1 bytes |
| --- | ---: | ---: | ---: |
| All | 53,338 | 114 | 59,156 |
| Core | 53,338 | 29 | 14,935 |
| Modeling | 53,338 | 67 | 34,572 |
| Animation | 53,338 | 33 | 17,376 |
| Presentation | 53,338 | 46 | 22,478 |

Sizes are full, uncompressed JSON-RPC **tools/list** responses measured on the local bridge with request ID **1**. Version 2.1 served the same 77 tools to every connector. The 2.2 catalog uses shorter descriptions, compact JSON and fewer repeated schema hints. The dispatcher still enforces the original input bounds.

## New tools

**Every profile** includes the tool in All, Core, Modeling, Animation and Presentation. **All** includes every row.

| Category | Tools | Permission | Tool Sets |
| --- | --- | --- | --- |
| Batch and history | `batch`, `undo`, `redo` | Edit | Every profile |
| Batch and history | `undo_history` | Read | All, Core, Modeling |
| RNA access | `list_properties`, `get_property` | Read | Every profile |
| RNA access | `set_property` | Edit | Every profile |
| Scene awareness | `get_selection`, `find_objects`, `scene_diff` | Read | All, Core, Modeling |
| Scene awareness | `set_selection` | Edit | All, Core, Modeling |
| Scene awareness | `scene_tree` | Read | Every profile |
| Placement | `place_relative`, `align_objects`, `transform_objects` | Edit | All, Core, Modeling |
| Placement | `distribute_objects` | Edit | All, Modeling |
| Camera | `camera_frame_objects` | Edit | All, Core, Presentation |
| Camera | `objects_in_camera_view` | Read | All, Core, Presentation |
| Presets | `create_material_preset`, `setup_studio` | Edit | All, Presentation |
| Presets | `create_lighting_rig` | Edit, plus Delete for replacement | All, Presentation |
| Presets | `create_turntable` | Edit | All, Animation, Presentation |
| Checks and notes | `validate_scene` | Read | All, Core, Presentation |
| Checks and notes | `read_notes` | Read | All, Modeling |
| Checks and notes | `write_notes` | Edit | All, Modeling |
| Physics | `settle_physics`, `add_physics`, `bake_physics` | Edit | All, Animation |
| Physics | `remove_physics` | Edit + Delete | All, Animation |
| Mesh details | `mark_edges` | Edit | All, Modeling |
| Mesh details | `create_shape_key`, `set_shape_key`, `displace_shape_key` | Edit | All, Modeling, Animation |
| Mesh details | `remove_shape_key` | Edit + Delete | All, Modeling, Animation |
| Geometry Nodes | `add_geometry_nodes`, `set_geometry_nodes_input` | Edit | All, Modeling |
| Viewport | `set_viewport_overlays` | Edit | All, Presentation |

The existing **capture_views**, **capture_viewport** and **get_job_result** tools gained optional inputs.

## Batch, properties and undo

- **batch** takes 1–25 steps. Each has a **tool** and an **arguments_json** string. **dry_run=true** checks the schema, Tool Set, permissions and mode. Exact values such as **"$1.name"** and **"$last.name"** resolve from earlier results with their original types. An unavailable result or missing object can still fail during execution.
- **STOP** is the default. **CONTINUE** attempts subsequent steps after a failure. Completed edits remain and one undo reverts the partial batch. If you receive **resume_from**, continue at that one-based step. Substitute exact values for references to earlier steps already run. Blender finishes the current native operation before the batch checks its time budget.
- **list_properties** can descend into **render** or **cycles** on a scene. Use **get_property** for a specific field and **set_property** with a JSON value. A string value such as a datablock name needs quotes inside the JSON string. For a modifier or constraint, supply the object's **name** and the item's **sub_name**. Bracketed paths select exact RNA collection entries or terminal custom keys. File paths, animation internals, library fields and Text datablocks are blocked. Frame evaluation can overwrite an animated property edit.
- **undo_history** reports the bridge's recent edits. Undo and redo need Blender's Global Undo. The bridge checks a scene signature and preserves detected manual edits with a checkpoint before the next bridge edit. Large or uninspectable scenes can make safe undo unavailable. **force=true** allows the native operation even when the state changed. Review any reported mismatch before retrying. Native undo outside the bridge, reviewed Python execution, completed cache baking, file load and Stop Bridge can clear the journal.

> Create a cube and add a bevel in one batch. Use the returned cube name in step 2. Run a dry run first. Capture two labeled views after the edits, then undo the batch if the bevel is wrong.

> Find the light's editable shadow_soft_size property. Report its hard range, set it to 0.25 if allowed, and show me the old and new values.

## Scene awareness, placement and framing

**scene_tree** defaults to a text outline. Request JSON for individual collection and object records. Follow **next_offset** to page listings. **scene_diff** keeps the last five snapshots in memory and reports manual changes, including renames, transforms and modifier settings. For another page of the same comparison, reuse **since** and the returned **snapshot**. Stop Bridge, file load and native undo can expire snapshot tokens. Builds without **session_uid** use the live Blender ID pointer within the snapshot session.

Placement uses evaluated world bounds, including modifiers. **Z is up**, **X is right**, and **front is negative Y**, so a front view looks along **+Y**. **distribute_objects** keeps the spatial endpoints. **transform_objects** skips listed descendants whose parents will carry the transform.

**camera_frame_objects** fits objects inside the requested margin on each side. MOVE keeps the camera orientation. Orthographic MOVE can also change **ortho_scale**. LENS fits from the current position by changing focal length or orthographic scale. Camera visibility results give projected bounds, clipped frame coverage and an optional center-ray occluder. Normalized image coordinates start at the lower-left.

> Snapshot the scene and list the visible meshes in Product. After I rename one in Blender, compare against the snapshot and report the old and new names.

> Put Lid on Jar with a 0.02-unit gap and center it on X and Y. Frame both in Camera with a 12% margin and check that both are FULL. Report any center-ray occluder.

## Capture and presentation

Captures accept **shading**, **overlays**, **xray**, and an **isolate** list of exact names in the active view layer. Supported overlay options are WIREFRAME, FACE_ORIENTATION, STATISTICS, ORIGINS, AXES, HIDE_GRID and HIDE_OUTLINES. A supplied list sets these supported flags. **include_screen_positions** returns projected object origins with normalized coordinates and an **in_view** flag. **label_objects** also draws names on the PNG and includes positions. **max_labels** is capped at 30. If the annotation path is unavailable, the response includes positions and a warning. Use **set_viewport_overlays** to keep the supplied display settings in Blender.

Material presets use procedural shader nodes and can assign the new material to objects. A lighting rig can aim at an object or point. Rig replacement applies to matching rigs created by the add-on. Turntables have linear keys and a closure key just after the playback range. The playable range has no duplicate end frame.

> Capture FRONT, TOP and ISO views of Lamp. Isolate Lamp, label it, use solid shading with face orientation, and report the position of its origin in each view.

> Set up a cyclorama studio for Product and apply a brushed-metal preset to its housing. Add a 72-frame camera turntable, then verify the composition with a labeled ISO capture.

## Physics, mesh details, notes and checks

- **settle_physics** uses evaluated mesh proxies in a temporary world. It applies the final transforms to the original active objects and preserves the original frame, world and cache. Use separate active and ground meshes. Poll **get_job_result** if you receive a job ID.
- **bake_physics** processes an existing rigid-body world's in-memory cache in phases. To cancel, pass **cancel=true** with the job ID to **get_job_result**, then poll for the outcome. Cloth and soft-body modifiers can be added and removed. Baking supports rigid bodies.
- **mark_edges** supports seams, sharp edges, crease and bevel weight. **ANGLE** checks the dihedral angle on manifold edges. **BOUNDARY** selects open border edges. Shape-key edits use source mesh vertices and local offsets.
- Geometry Nodes inputs are addressed by name. Grid Array exposes Count X, Count Y, Spacing X and Spacing Y. Scatter exposes Instance, Density and Seed. Curve to Pipe exposes Radius and Sides. Noise Displace exposes Strength, Scale and Detail.
- **validate_scene** returns bounded findings with severity and a suggested tool. **read_notes** and **write_notes** use the saved **Chat MCP Notes** Text datablock. The total cap is 20,000 characters of plain text.

> Drop Crate onto Floor over 90 frames with box collision. Compare its final and starting locations and check that the timeline and existing rigid-body world stayed as they were.

> Mark edges above 50 degrees sharp on Housing. Add a shape key named Dented, offset vertices 18 and 19 by 0.05 units along local Z, and preview at weight 0.4.

> Add Grid Array to Bolt. Set Count X to 5, Count Y to 3 and Spacing X to 0.4. Report the exposed input changes.

> Check for missing textures, empty material slots, unapplied scale and camera coverage. Append the findings to Chat MCP Notes.

## Live Gemini on Windows

These observations come from the Windows 10, Blender 3.3.0 and live Gemini Web run with a Cloudflare Quick Tunnel.

| Observed behavior | What to do |
| --- | --- |
| After deleting a connector, Gemini can show **Account linking is required to use this custom app** even after Blender completes the pairing redirect. | Refresh the Gemini tab before recreating the connector and pairing again. |
| Applying **Always allow** to the top **Write / delete (114)** dropdown returned Gemini error **(13)**. | Approve the required tools individually. |
| Gemini passed JSON metadata to the model and dropped the image blocks from **capture_viewport**, **capture_views**, **render_preview** and **render_image**. | Use **include_screen_positions** and **objects_in_camera_view** for checks Gemini can read. Inspect the result in Blender when the check depends on the image. |
| Bursts of simultaneous calls can return **Blender is busy**. | Send calls sequentially or use **batch** for eligible steps. |
| Gemini blocked **execute_python** under its platform policy. | Use the built-in Blender tools for the workflow. |

## Verification

### Windows 10, Blender 3.3.0 and live Gemini Web

The user's field report covers the Windows-fixed 2.2.0 package, with the same edge-layer fix incorporated into 2.2.1. Gemini discovered **114 tools** and the user reported **113 end-to-end passes**, with **execute_python** blocked by Gemini. Tool Sets **Core**, **Modeling** and **All** were verified in that run. Coverage included GLB, GLTF, FBX, OBJ, STL and PLY export, plus GLB, GLTF, STL and PLY import. It also covered saving and appending blend files, render jobs, all four Geometry Nodes presets and their inputs, batch references, undo and redo, and rigid-body physics. The field report also confirmed Cloudflare pairing and documented the Gemini image transport behavior above.

### Linux, Blender 4.3.2

The packaged 2.2.1 ZIP installed over 2.2.0 and passed the dependency-reload check after re-enable. Using a real BMesh float layer under the legacy layer names, the regression reproduced the original edge-reference error and verified creation, updates and clearing for both marks. The official MCP client passed the full graphical suite with all 37 new tools. The installable ZIP has 24 Python files and passed the Python 3.10 grammar check.

The original 2.2.0 tests exercised all 37 additions in graphical Blender and 34 in background Blender. Those tests also checked permission and malformed-input cases, all five Tool Sets, the 77 existing tool contracts, one-step batch undo, labels in capture PNGs, viewport restoration and rigid-body cache cleanup.

### Remaining coverage

The Windows and Gemini results apply to the user's 2.2.0 fixed ZIP. The combined 2.2.1 ZIP was tested on Linux. Blender versions other than 3.3.0 and 4.3.2 remain untested. Baking supports rigid bodies.
