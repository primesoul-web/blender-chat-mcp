# Changelog

All notable changes to **Web Chat Blender MCP (Blender Chat MCP)** are documented in this file.

## [2.2.2] - 2026-12-07

### Fixed
- **Blender 3.3.0 Undo / Redo History Reset (`awareness.py`):** Excluded the runtime-only `use_extra_user` ID flag from the scene signature so native Blender undo/redo does not falsely trigger the manual-change guard.
- **Blender 5.2+ & 5.3 Geometry Nodes Inputs (`geometry_presets.py`):** Added `_set_modifier_input` to read and write Geometry Nodes modifier inputs via `modifier.properties.inputs` RNA sockets introduced in Blender 5.2, while keeping custom-property fallback for Blender 3.3–5.1.

### Verified
- Audited across **8 official Blender builds** (`3.3.0`, `3.6.23`, `4.0.2`, `4.2.23`, `4.5.17`, `5.0.1`, `5.2.5`, `5.3.0`) covering background release, Xvfb GUI, legacy regressions, reload/hotfix, and file round trips.

## [2.2.1] - 2026-12-07

### Fixed
- **Blender 3.3 Legacy Edge Layers (`mesh_details.py`):** Reacquired BMesh edges from a fresh `mesh_copy(mesh)` via `bm_write.edges.ensure_lookup_table()` after creating crease/bevel-weight layers, resolving `ReferenceError: BMesh data of type BMEdge has been removed`.
- **Add-on Reload Order (`__init__.py`):** Reloaded shared dependency modules (`transactions`, `scene`, `modeling`, `object_tools`, `meshops`) before dependent callers (`vision`, `mesh_details`) during in-place upgrades or re-enable.

## [2.2.0] - 2026-12-06

### Added
- **37 new MCP tools** (114 tools total): `batch`, `undo`, `redo`, `undo_history`, `list_properties`, `get_property`, `set_property`, `get_selection`, `set_selection`, `scene_tree`, `find_objects`, `scene_diff`, `place_relative`, `align_objects`, `distribute_objects`, `transform_objects`, `camera_frame_objects`, `objects_in_camera_view`, `create_material_preset`, `setup_studio`, `create_lighting_rig`, `create_turntable`, `validate_scene`, `read_notes`, `write_notes`, `settle_physics`, `add_physics`, `remove_physics`, `bake_physics`, `mark_edges`, `create_shape_key`, `set_shape_key`, `displace_shape_key`, `remove_shape_key`, `add_geometry_nodes`, `set_geometry_nodes_input`, `set_viewport_overlays`.
- **5 Selectable Tool Sets:** `All` (114), `Core` (29), `Modeling` (67), `Animation` (33), `Presentation` (46).
- **Opaque-Origin Consent Fix (`bridge.py`):** Allowed `Origin: null` strictly on `POST /authorize` submissions while enforcing `Host` and pairing-code checks.
