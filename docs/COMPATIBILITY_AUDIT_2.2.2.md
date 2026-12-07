# Blender Chat MCP 2.2.2 Compatibility Audit

The audit started from Blender Chat MCP 2.2.1. The 2.2.2 ZIP preserves all **114 tool definitions** and all **5 Tool Set payloads** (`Core` is `14,935` bytes; `All` is `59,156` bytes).

---

## Final Linux Test Matrix (8 Blender Releases)

Official portable x86-64 Blender builds ran in version order. Each version used separate temporary Blender configurations, the official MCP Python client over local HTTP, and Xvfb with software OpenGL for the graphical runs. Each paired result below is **background / GUI**.

| Blender | Bundled Python | API Probes | Release Suite | Legacy Regression | Reload & Edge Hotfix | File Round Trips |
| --- | --- | --- | --- | --- | --- | --- |
| **3.3.0** | `3.10.2` | PASS | PASS / PASS *(skipped `MATERIAL`, `RENDERED`)* | PASS / PASS | PASS | PASS |
| **3.6.23** | `3.10.13` | PASS | PASS / PASS *(skipped `MATERIAL`, `RENDERED`)* | PASS / PASS | PASS | PASS |
| **4.0.2** | `3.10.13` | PASS | PASS / PASS *(skipped `MATERIAL`, `RENDERED`)* | PASS / PASS | PASS | PASS |
| **4.2.23** | `3.11.7` | PASS | PASS / PASS | PASS / PASS | PASS | PASS |
| **4.5.17** | `3.11.15` | PASS | PASS / PASS | PASS / PASS | PASS | PASS |
| **5.0.1** | `3.11.13` | PASS | PASS / PASS | PASS / PASS | PASS | PASS |
| **5.2.5** | `3.13.13` | PASS | PASS / PASS | PASS / PASS | PASS | PASS |
| **5.3.0** | `3.13.13` | PASS | PASS / PASS | PASS / PASS | PASS | PASS |

The legacy regression covers `GLB`, `GLTF`, `FBX`, `OBJ`, `STL`, and `PLY` export; `GLB`, `GLTF`, `STL`, and `PLY` import; `save_blend`, `append_from_blend`, and single-frame `render_animation` jobs. Background runs omit GUI-only capture, viewport, and native GUI undo assertions.

---

## Findings and Changes in 2.2.2

- **Blender 3.3.0 Undo / Redo (`awareness.py`):** Undo can toggle the runtime-only ID flag `use_extra_user` when remapping IDs. Excluding `use_extra_user` from the scene signature prevents false undo/redo history resets while preserving real manual-edit detection.
- **Blender 3.3 Legacy Edge Weights (`mesh_details.py`):** Creating a crease or bevel-weight layer invalidates previously held BMesh edge references. The regression reproduces the original 2.2.0 failure and verifies the preserved 2.2.1/2.2.2 index-reacquisition fix (accounting for byte-storage quantization on native legacy layers).
- **Blender 5.2.5 and 5.3.0 Geometry Nodes (`geometry_presets.py`):** Modifier input settings moved from custom properties (`modifier[id]`) to RNA (`modifier.properties.inputs`). `_set_modifier_input` handles both preset initialization and subsequent edits via RNA sockets when available, while falling back cleanly on older Blender versions.

---

## API Paths Exercised Across Versions

- **Materials & Shading:** Tested Principled presets on 3.x using legacy `Transmission` / `Emission` sockets and on 4.x/5.x using `Transmission Weight` / `Emission Color`. Explicit probes verified `Specular` and `Coat` socket names and linked `MixRGB` graphs (`MixRGB` remains available across all tested versions; direct `ShaderNodeMix` construction is outside the current allowlist).
- **Rendering & Mesh:** Checked EEVEE and Cycles samples, Cycles denoising settings, `Filmic` and `AgX` view transforms, legacy `use_auto_smooth` vs sharp-from-angle, all four edge marks, and bevel modifiers.
- **Geometry & Animation:** Tested legacy node-tree `inputs` and newer `interface` APIs, modifier RNA vs custom-property inputs, legacy F-curves and layered Action channels (5.x), all 4 Geometry Nodes presets, turntables, and rigid-body bake jobs.
- **Import & Export:** Verified exact operator selection across all 8 builds using each build's bundled Python (including Python 3.10 on Blender 3.3.0).

---

## Software OpenGL / Xvfb Notes on Earlier Builds

- Under headless Xvfb software OpenGL, `MATERIAL` and/or `RENDERED` viewport shading captures timed out on `3.3.0` (`RENDERED`), `3.6.23` (`MATERIAL`), and `4.0.2` (`MATERIAL` and `RENDERED`) and were skipped in those three final Xvfb runs (`SOLID`, `WIREFRAME`, labeled captures, camera renders, and file round trips all passed).
- All 8 portable downloads matched their published SHA-256 checksums (`qa/matrix/download-checksums.log`).
- Official sources: [Blender release archive](https://download.blender.org/release/) · [Blender 5.2 Python API changes](https://developer.blender.org/docs/release_notes/5.2/python_api/)
