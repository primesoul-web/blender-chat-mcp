# Contributing to Web Chat Blender MCP

Contributions, bug reports, multi-version Blender test results, and pull requests are welcome!

## Repository Layout

- `blender_chat_mcp/` — Add-on source modules (Python 3.10+ standard library only; no third-party packages inside the add-on)
- `scripts/build.py` — Builds `dist/Blender_Chat_MCP_<version>.zip` from `blender_chat_mcp/`
- `tests/` — Automated verification suite (`release_220.py`, `regress_210.py`, `hotfix_221.py`)
- `docs/` — Tool reference, AI workflow guide, and verification reports

## Development Guidelines

1. **Zero external add-on dependencies:** Keep `blender_chat_mcp/` strictly on the Python standard library and Blender's `bpy` / `bmesh` / `mathutils` APIs.
2. **Blender 3.3+ backward compatibility:** Preserve compatibility back to Blender 3.3.0 (legacy edge layers, legacy exporters, `node_tree.inputs` vs `node_tree.interface`, etc.).
3. **Preserve safety boundaries:**
   - Default all edit, deletion, file-write, and Python execution toggles to `False`.
   - Maintain strict path containment inside configured `Asset Folder` and `Export Folder`.
   - Never log OAuth credentials, tokens, secrets, or pairing codes.
4. **Rebuild the add-on ZIP** after editing files in `blender_chat_mcp/`:
   ```bash
   python scripts/build.py
   ```
5. **Run verification tests** before opening a PR:
   ```bash
   blender -b --factory-startup --python tests/compat_features.py -- dist/Blender_Chat_MCP_2.2.2.zip
   ```
   *(If you also have `httpx`, `mcp`, and the historical `baseline/` fixtures from the test archive, run `python3 tests/compat_matrix.py --zip dist/Blender_Chat_MCP_2.2.2.zip /path/to/blender`.)*

## License

By contributing, you agree that your contributions will be licensed under the repository's [GNU General Public License v3.0 (GPL-3.0)](LICENSE).
