# Blender Chat MCP 2.2.1 — Complete Tool Reference (114 Tools)

This catalog is generated directly from [`blender_chat_mcp/tools.py`](../blender_chat_mcp/tools.py).

## Tool Set Summary

| Tool Set | Tools | Wire Size (`tools/list`) | Focus |
| --- | ---: | ---: | --- |
| `All` | 114 | ~59.1 KB | Complete catalog |
| `Core` | 29 | ~14.9 KB | Everyday scene inspection, creation, transforms, camera framing, batch & undo |
| `Modeling` | 67 | ~34.5 KB | Mesh edits, edge marks, UVs, modifiers, booleans, shape keys, Geometry Nodes |
| `Animation` | 33 | ~17.3 KB | Keyframes, interpolation, armatures, posing, turntables, physics, shape keys |
| `Presentation` | 46 | ~22.4 KB | Cameras, lights, procedural/node materials, studios, renders, import/export |

## Permission Legend

- **Read**: Authenticated connection only (no edit toggle required).
- **Edit**: Requires **Allow Scene Edits** in Blender (`N → Chat MCP`) and **Object Mode**.
- **Edit + Delete**: Requires **Allow Scene Edits** + **Allow Deletion**.
- **Edit + Write**: Requires **Allow Scene Edits** + **Allow File Writes** (plus configured **Export Folder**).
- **Edit + Python**: Requires **Allow Scene Edits** + **Allow Python Execution** + manual **Run Reviewed Script** approval in Blender's Text Editor.

## All 114 Tools

| # | Tool | Permission | Tool Sets | Required Args | Description |
| ---: | --- | --- | --- | --- | --- |
| 1 | `capture_viewport` | Read | All, Presentation | — | Capture the graphical 3D viewport as an MCP image. |
| 2 | `render_preview` | Read | All, Presentation | — | Render a low-sample camera preview. Default width: 800. |
| 3 | `render_image` | Read | All, Presentation | — | Render camera PNG at scene resolution by default. Maximum 4096 per side. |
| 4 | `get_job_result` | Read | All, Core, Modeling, Animation, Presentation | `job_id` | Poll a render, physics or Python job by ID. |
| 5 | `set_viewport_camera` | Edit | All, Presentation | — | Aim, frame or shade the viewport. Azimuth/elevation use absolute degrees. |
| 6 | `execute_python` | Edit + Python | All | `code` | Submit code for local review with Python permission. Poll the job for output. |
| 7 | `set_material_nodes` | Edit | All, Presentation | `name` | Assign Principled material with linear RGB, transmission, emission or two-color noise. |
| 8 | `assign_texture` | Edit | All, Presentation | `name` | Assign an image datablock or Asset Folder file using mesh UVs. |
| 9 | `list_assets` | Read | All, Modeling, Presentation | `kind` | List images, collections or Asset Folder files. |
| 10 | `create_collection` | Edit | All, Modeling | `name` | Create a collection under the root or named parent. |
| 11 | `move_to_collection` | Edit | All, Modeling | `name`, `collection` | Move an object into a scene collection. |
| 12 | `set_parent` | Edit | All, Modeling | `name` | Set or clear parent. Keeps world transform by default. |
| 13 | `create_curve` | Edit | All, Modeling | `name`, `points` | Create a 3D polyline or Bézier curve. Bevel adds thickness. |
| 14 | `create_text` | Edit | All, Modeling | `name`, `body` | Create editable 3D text. |
| 15 | `join_objects` | Edit + Delete | All, Modeling | `names` | Join meshes into the first one. Requires deletion. |
| 16 | `apply_modifier` | Edit | All, Modeling | `name`, `modifier` | Bake a named modifier into the mesh. |
| 17 | `set_origin` | Edit | All, Modeling | `name`, `mode` | Move origin to geometry, bounds center or cursor. |
| 18 | `boolean_operation` | Edit | All, Modeling | `name`, `operand`, `operation` | Add or apply an exact Boolean and keep the operand. |
| 19 | `shade_auto_smooth` | Edit | All, Modeling | `name` | Smooth faces and mark sharp edges by angle. |
| 20 | `set_world_background` | Edit | All, Presentation | `mode` | Set linear RGB, procedural sky or HDRI from Asset Folder/image. |
| 21 | `set_render_engine` | Edit | All, Presentation | `engine` | Select Cycles or installed EEVEE and optional samples. |
| 22 | `scene_info` | Read | All, Core, Modeling, Animation, Presentation | — | Read scene, camera, frame range and permissions. |
| 23 | `list_objects` | Read | All, Core, Modeling, Animation, Presentation | — | Page objects by name or type. |
| 24 | `inspect_object` | Read | All, Core, Modeling, Animation, Presentation | `name` | Read transforms, mesh counts, materials and modifiers. |
| 25 | `create_primitive` | Edit | All, Core, Modeling | `kind` | Create a mesh. Default cube width and cylinder/cone height: 2 units. |
| 26 | `create_mesh` | Edit | All, Modeling | `name`, `vertices`, `faces` | Create mesh from XYZ vertices and zero-based triangle/quad faces with outward CCW winding. |
| 27 | `set_object_transform` | Edit | All, Core, Modeling | `name` | Set supplied local transform channels. Rotations use XYZ degrees. |
| 28 | `duplicate_object` | Edit | All, Core, Modeling | `name`, `new_name` | Copy an object and its data with optional transforms. |
| 29 | `set_material` | Edit | All, Presentation | `name`, `color` | Replace mesh slots with one new linear-RGB Principled material. |
| 30 | `set_smooth_shading` | Edit | All, Modeling | `name`, `smooth` | Set smooth shading on every mesh face. |
| 31 | `add_modifier` | Edit | All, Modeling | `name`, `kind` | Add modifier. Amount controls bevel/solidify; levels controls subdivision. |
| 32 | `create_light` | Edit | All, Presentation | `name`, `kind` | Aim a light if target supplied. Power is W except for sun. Area size is side length. |
| 33 | `create_camera` | Edit | All, Presentation | `name`, `location`, `target` | Create and activate a camera aimed at target. |
| 34 | `keyframe_transform` | Edit | All, Animation | `name`, `frame` | Set transform channels and insert keys at a frame. |
| 35 | `set_frame` | Edit | All, Animation | `frame` | Set the timeline frame. |
| 36 | `delete_object` | Edit + Delete | All, Core, Modeling | `name` | Delete a scene object. Requires deletion permission. |
| 37 | `capture_views` | Read | All, Core, Modeling, Animation, Presentation | — | Capture FRONT, RIGHT, TOP or ISO images and restore the viewport. |
| 38 | `list_datablocks` | Read | All, Modeling, Presentation | `kind` | Page datablocks by kind and name. |
| 39 | `inspect_material` | Read | All, Presentation | `name` | Page material graph nodes, inputs and links. |
| 40 | `analyze_mesh` | Read | All, Modeling | `name` | Inspect topology, winding, UVs and local bounds. |
| 41 | `inspect_animation` | Read | All, Animation | `owner`, `name` | Page animation curves and their keys. |
| 42 | `apply_transform` | Edit | All, Modeling | `name` | Bake transform channels into object data. |
| 43 | `rename_object` | Edit | All, Core, Modeling | `name`, `new_name` | Rename object and optional data. Returns exact name. |
| 44 | `set_object_visibility` | Edit | All, Modeling | `name` | Set view/render visibility, display type or in-front. |
| 45 | `create_empty` | Edit | All, Core, Modeling | `name` | Create an empty with display shape and transform. |
| 46 | `look_at` | Edit | All, Modeling | `name` | Aim a local track axis at a world point or object. |
| 47 | `add_constraint` | Edit | All, Modeling, Animation | `name`, `kind` | Add object constraint with target, influence, axes or limits. |
| 48 | `update_camera` | Edit | All, Presentation | `name` | Edit optics, clipping or focus and optionally activate. |
| 49 | `update_light` | Edit | All, Presentation | `name` | Edit light energy, color, size or beam. |
| 50 | `update_material` | Edit | All, Presentation | `name` | Edit Principled settings and preserve linked inputs. |
| 51 | `assign_material` | Edit | All, Modeling, Presentation | `name`, `material` | Assign existing material to a slot. |
| 52 | `update_modifier` | Edit | All, Modeling | `name`, `modifier` | Edit a modifier by exact name. |
| 53 | `remove_modifier` | Edit + Delete | All, Modeling | `name`, `modifier` | Remove a named modifier. Requires deletion. |
| 54 | `mesh_edit` | Edit (Delete conditional) | All, Modeling | `name`, `operation` | Edit selected source mesh elements from Object Mode. |
| 55 | `set_frame_range` | Edit | All, Animation | — | Set start, end or integer FPS. |
| 56 | `keyframe_property` | Edit | All, Animation | `owner`, `name`, `path`, `frame` | Key a numeric, Boolean or enum RNA property. |
| 57 | `set_interpolation` | Edit | All, Animation | `owner`, `name`, `interpolation` | Set interpolation and easing on matching keys. |
| 58 | `delete_keyframes` | Edit + Delete | All, Animation | `owner`, `name`, `path`, `start`, `end` | Delete channel keys in inclusive interval. Requires deletion. |
| 59 | `save_blend` | Edit + Write | All, Presentation | — | Save to Export Folder. Omit file for in-place save. |
| 60 | `export_object` | Edit + Write | All, Presentation | `file`, `format` | Export named or selected objects to Export Folder. |
| 61 | `import_file` | Edit | All, Presentation | `file` | Import a mesh from Asset Folder. |
| 62 | `append_from_blend` | Edit | All, Presentation | `file`, `kind`, `name` | Append named object, material, collection or node group. |
| 63 | `set_render_settings` | Edit | All, Presentation | — | Set size, samples, denoising, transparency or format. |
| 64 | `set_color_management` | Edit | All, Presentation | — | Set view transform, look, exposure or gamma. |
| 65 | `uv_unwrap` | Edit | All, Modeling | `name`, `method` | Unwrap mesh with chosen projection and restores selection and mode. |
| 66 | `scatter_objects` | Edit | All, Modeling | `name`, `count`, `box_min`, `box_max` | Scatter seeded linked instances in a box or on a surface. |
| 67 | `create_array` | Edit | All, Modeling | `name`, `kind`, `count` | Array linked instances along world step or Z-axis ring. |
| 68 | `drop_to_surface` | Edit | All, Modeling | `names`, `surface` | Drop evaluated bounds onto a surface. |
| 69 | `measure_objects` | Read | All, Modeling | `names` | Read world bounds, center distances and overlaps. |
| 70 | `render_animation` | Edit + Write | All, Presentation | `file`, `start`, `end` | Render PNG sequence to Export Folder. Poll the job. |
| 71 | `convert_object` | Edit (Delete conditional) | All, Modeling | `name` | Convert text or curve to mesh. Deletion needed if replacing. |
| 72 | `purge_unused_data` | Edit + Delete | All, Modeling | `kind` | Delete bounded zero-user local datablocks by kind. |
| 73 | `create_node_material` | Edit | All, Presentation | `name`, `spec` | Build an allowlisted shader graph from bounded JSON. |
| 74 | `create_armature` | Edit | All, Animation | `name`, `bones` | Create named bones with head, tail, parent and roll. |
| 75 | `parent_with_weights` | Edit | All, Animation | `name`, `armature`, `groups` | Bind mesh to armature using explicit per-bone weights. |
| 76 | `pose_bone` | Edit | All, Animation | `name`, `bone` | Set local pose and optionally key channels. |
| 77 | `add_bone_constraint` | Edit | All, Animation | `name`, `bone`, `kind`, `target` | Constrain a pose bone to an object or bone. |
| 78 | `batch` | Edit | All, Core, Modeling, Animation, Presentation | `steps` | Preflight 1–25 calls in one undo step. Reference earlier results as $2.name or $last.name. STOP default. Excludes jobs, file writes or Python. |
| 79 | `list_properties` | Read | All, Core, Modeling, Animation, Presentation | `owner` | Page RNA metadata and scalar values with optional nested struct path. |
| 80 | `get_property` | Read | All, Core, Modeling, Animation, Presentation | `owner`, `path` | Read an RNA value by path, e.g. render.film_transparent or ["custom"]. |
| 81 | `set_property` | Edit | All, Core, Modeling, Animation, Presentation | `owner`, `path`, `value_json` | Set RNA or custom scalar/array from JSON. ID pointers use exact datablock names. Reports hard limits. |
| 82 | `undo` | Edit | All, Core, Modeling, Animation, Presentation | — | Undo Chat MCP edits, one by default. Force overrides the manual-change guard. |
| 83 | `redo` | Edit | All, Core, Modeling, Animation, Presentation | — | Redo Chat MCP edits, one by default. Force overrides the manual-change guard. |
| 84 | `undo_history` | Read | All, Core, Modeling | — | Page the bridge's tracked undo and redo entries. |
| 85 | `get_selection` | Read | All, Core, Modeling | — | Page selected object names with active object and mode. |
| 86 | `set_selection` | Edit | All, Core, Modeling | — | Replace, add, remove or clear selection and optionally set the active object. |
| 87 | `scene_tree` | Read | All, Core, Modeling, Animation, Presentation | — | Page collections and objects with parent and visibility. Defaults to a text outline. |
| 88 | `find_objects` | Read | All, Core, Modeling | — | Page objects by filters. Distance uses world origins. |
| 89 | `scene_diff` | Read | All, Core, Modeling | — | Snapshot or compare a scene. Reuse since and pass snapshot for subsequent pages. |
| 90 | `place_relative` | Edit | All, Core, Modeling | `names`, `target`, `relation` | Place evaluated group bounds beside target. Z up; FRONT is −Y. Gap is in Blender units. |
| 91 | `align_objects` | Edit | All, Core, Modeling | `names`, `axis`, `mode` | Align evaluated min, center or max on a world axis. |
| 92 | `distribute_objects` | Edit | All, Modeling | `names`, `axis`, `mode` | Distribute bounds between first and last spatial endpoints on a world axis. |
| 93 | `transform_objects` | Edit | All, Core, Modeling | `names` | Transform around group, origin, point or object pivot. Skips listed descendants. |
| 94 | `camera_frame_objects` | Edit | All, Core, Presentation | `names` | Fit evaluated bounds in perspective or orthographic camera with fractional margin per side. |
| 95 | `objects_in_camera_view` | Read | All, Core, Presentation | — | Page projected bounds, frame coverage and optional center-ray occluder. |
| 96 | `create_material_preset` | Edit | All, Presentation | `kind` | Build a procedural shader and optionally assign it to mesh objects. |
| 97 | `create_lighting_rig` | Edit (Delete conditional) | All, Presentation | `kind` | Aim preset lights at an object or point. Replace matching bridge rigs with deletion enabled. |
| 98 | `create_turntable` | Edit | All, Animation, Presentation | `target` | Make a seamless camera orbit or object spin, without a duplicated final frame. |
| 99 | `validate_scene` | Read | All, Core, Presentation | — | Run bounded scene checks and page findings. |
| 100 | `read_notes` | Read | All, Modeling | — | Read a page of saved Chat MCP Notes. |
| 101 | `write_notes` | Edit | All, Modeling | `body` | Replace or append saved notes. Up to 20,000 characters total. |
| 102 | `settle_physics` | Edit | All, Animation | `names`, `ground_names` | Simulate isolated rigid bodies and apply only their final transforms. |
| 103 | `add_physics` | Edit | All, Animation | `name`, `kind` | Add rigid body, collision, cloth or soft body to a mesh. |
| 104 | `remove_physics` | Edit + Delete | All, Animation | `name`, `kind` | Remove the named physics setup. Requires deletion. |
| 105 | `bake_physics` | Edit | All, Animation | — | Bake the scene's rigid-body point cache in memory. Poll or cancel by job ID. |
| 106 | `mark_edges` | Edit | All, Modeling | `name`, `mark` | Mark seam, sharp, crease or bevel weight on selected source edges. |
| 107 | `create_shape_key` | Edit | All, Modeling, Animation | `name`, `key` | Add a relative shape key; creates Basis if needed. |
| 108 | `set_shape_key` | Edit | All, Modeling, Animation | `name`, `key` | Set shape-key value, sliders, mute or relative key. |
| 109 | `displace_shape_key` | Edit | All, Modeling, Animation | `name`, `key`, `offset` | Offset source vertices in a shape key, with optional local falloff from selection. |
| 110 | `remove_shape_key` | Edit + Delete | All, Modeling, Animation | `name`, `key` | Remove a shape key. Requires deletion. |
| 111 | `add_geometry_nodes` | Edit | All, Modeling | `name`, `preset` | Add an editable Geometry Nodes preset. |
| 112 | `set_geometry_nodes_input` | Edit | All, Modeling | `name`, `input`, `value_json` | Set a preset input using JSON. |
| 113 | `set_viewport_overlays` | Edit | All, Presentation | — | Set viewport shading, overlay flags or X-ray persistently. |
| 114 | `setup_studio` | Edit | All, Presentation | `target` | Compose a floor or cyclorama, light rig and framed camera. |
