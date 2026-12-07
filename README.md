<div align="center">

<br>

<img src="assets/hero-banner.png" alt="Web Chat Blender MCP — Connect Google Gemini Web & AI Chats with Blender using Model Context Protocol" width="580">

# Web Chat Blender MCP

Connect Google Gemini Web, Claude & ChatGPT with Blender using Model Context Protocol — **No API Key Required**

<br>

---

[![Version](https://img.shields.io/badge/version-2.2.2-f5792a?style=flat-square)](#step-1-download--install-the-add-on-in-blender)
[![Blender](https://img.shields.io/badge/Blender-3.3%20%E2%80%93%205.3-265787?style=flat-square)](docs/COMPATIBILITY_AUDIT_2.2.2.md)
[![MCP Tools](https://img.shields.io/badge/MCP%20Tools-114%20across%205%20Sets-4ea1ff?style=flat-square)](docs/TOOLS_REFERENCE.md)
[![No API Key](https://img.shields.io/badge/API%20Key-Not%20Required-2ea44f?style=flat-square)](#step-5-connect-your-ai-chat)
[![OAuth 2.1](https://img.shields.io/badge/Auth-OAuth%202.1%20%2B%20PKCE-6f42c1?style=flat-square)](#step-4-start-the-bridge-choose-tool-set--permissions)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue?style=flat-square)](LICENSE)

[Download Add-on Build (v2.2.2 ZIP)](../../releases/tag/v2.2.2) · [Upload AI Workflow Guide (.md)](docs/Blender_Chat_MCP_2.2.2_AI_Workflow_Guide.md) · [114-Tool Reference](docs/TOOLS_REFERENCE.md) · [3.3–5.3 Compatibility Audit](docs/COMPATIBILITY_AUDIT_2.2.2.md) · [Changelog](CHANGELOG.md)

</div>

## Powering Blender with Web Chat AI over MCP (Zero API Costs)

Connect **Gemini Web**, **Claude**, **ChatGPT**, or **local desktop MCP clients** straight to the active **Blender** scene on your computer—using your existing web chat subscription instead of paying for external API tokens.

- **No API Key Needed** — pairs securely with Gemini Web Custom Connected Apps, Claude Custom Connectors, and ChatGPT MCP Apps via Cloudflare Tunnel + OAuth 2.1 + one-time Pairing Code
- **114 Built-In MCP Tools** across **5 Selectable Tool Sets** (`All`, `Core`, `Modeling`, `Animation`, `Presentation`)
- **Zero Third-Party Dependencies** — runs on Blender's bundled Python (or Python 3.10+ standard library)
- **Strict Opt-In Safety Gates** — starts read-only every session; scene edits, deletion, file writes, and Python script execution are separate toggles in Blender
- **Batching & One-Step Undo** — chain `1–25` edits (`$1.name`, `$last.name`) with `dry_run` preflight and revert with a single `undo`

---

## Upload the AI Workflow Guide to Your Chat UI (Recommended)

For the best results—especially in **Gemini Web**, **Claude**, or **ChatGPT**—download [`Blender_Chat_MCP_2.2.2_AI_Workflow_Guide.md`](docs/Blender_Chat_MCP_2.2.2_AI_Workflow_Guide.md) (also attached to [Release `v2.2.2`](../../releases/tag/v2.2.2)) and **upload/attach it to your chat or Custom Gem/Project instructions**.

It teaches your AI chat exact rules upfront:
- Using `batch` or sequential calls so Blender never reports `"Blender is busy"`
- Using spatial JSON bounds (`objects_in_camera_view`, `measure_objects`, `include_screen_positions`) when a web UI drops MCP viewport images
- Exact schemas (`create_node_material` 4-element link arrays, `set_render_engine` before `denoise`, `undo(..., force=true)`) and scene cleanup (`purge_unused_data`)

---

## Repository Contents

| Path | Description |
| --- | --- |
| [`assets/hero-banner.png`](assets/hero-banner.png) | Repository hero banner (`PNG`) |
| [`blender_chat_mcp/`](blender_chat_mcp/) | Full add-on source code (24 Python modules, zero external packages) |
| [`dist/Blender_Chat_MCP_2.2.2.zip`](dist/Blender_Chat_MCP_2.2.2.zip) | Ready-to-install Blender add-on build ZIP (`v2.2.2`) |
| [`scripts/build.py`](scripts/build.py) | Script to rebuild `dist/Blender_Chat_MCP_<version>.zip` from source |
| [`docs/Blender_Chat_MCP_2.2.2_AI_Workflow_Guide.md`](docs/Blender_Chat_MCP_2.2.2_AI_Workflow_Guide.md) | **AI-ready Markdown workflow guide** (upload to Gemini/Claude/ChatGPT Web UI) |
| [`docs/TOOLS_REFERENCE.md`](docs/TOOLS_REFERENCE.md) | Complete reference table of all 114 tools, permissions, and Tool Sets |
| [`docs/COMPATIBILITY_AUDIT_2.2.2.md`](docs/COMPATIBILITY_AUDIT_2.2.2.md) | Multi-version compatibility matrix (**Blender 3.3.0 – 5.3.0**) |
| [`docs/VERIFICATION_REPORT.md`](docs/VERIFICATION_REPORT.md) | Windows 10 (Blender 3.3.0 + live Gemini) & Linux field verification report |
| [`CHANGELOG.md`](CHANGELOG.md) | Release history (`v2.2.0` – `v2.2.2`) |
| [`tests/`](tests/) & [`qa/`](qa/) | Automated multi-version compatibility suite and recorded matrix logs |

---

## Requirements

- **Blender:** `3.3.0` through `5.3.0` (verified across 8 Linux builds `3.3.0`–`5.3.0` and **Windows 10 + Blender 3.3.0 + live Gemini Web**)
- **Python:** Bundled Blender Python 3.10+, or a system **Python 3.10+** installation if configured in preferences
- **For Remote Web Chats (Gemini / Claude / ChatGPT):** [`cloudflared`](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/) (free, no Cloudflare account needed for Quick Tunnels) or your own HTTPS reverse proxy

---

## Step 1: Download & Install the Add-on in Blender

1. Download [`dist/Blender_Chat_MCP_2.2.2.zip`](dist/Blender_Chat_MCP_2.2.2.zip) (or from [Release `v2.2.2`](../../releases/tag/v2.2.2)). **Do not unzip it** — Blender installs the `.zip` file directly.
2. Open Blender and go to **Edit → Preferences → Add-ons**.
3. Install the ZIP:
   - **Blender 3.3 – 4.1:** Click **Install…** at the top right, select `Blender_Chat_MCP_2.2.2.zip`, and click **Install Add-on**.
   - **Blender 4.2 and newer:** Click the **▼** dropdown at the top right → **Install from Disk…**, select `Blender_Chat_MCP_2.2.2.zip`, and click **Install from Disk**.
4. Search for **Blender Chat MCP** in the add-ons list and check its box to enable it.

*(If upgrading from an older version: in Blender's 3D Viewport press `N` → **Chat MCP** → **Stop Bridge**, disable the old add-on in Preferences, install the new ZIP, and re-enable.)*

---

## Step 2: Install & Configure Cloudflare (`cloudflared`) for Web Chats

Web-based AI chats (Gemini, Claude, ChatGPT) require a public `https://` endpoint to reach the Blender bridge running on your computer. Skip this step if you only plan to use **Local Only** mode with a desktop MCP client.

### Option A: Quick Tunnel (Easiest — No Cloudflare Account Needed)

#### Windows 10 / 11
1. Go to the official [Cloudflare Downloads page (Windows)](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/#windows) and download the **Windows 64-bit** (`cloudflared-windows-amd64.exe`) binary.
2. Create a clean permanent folder, for example:
   ```text
   C:\Tools\cloudflared\
   ```
3. Move and rename the downloaded file into that folder as:
   ```text
   C:\Tools\cloudflared\cloudflared.exe
   ```
4. In Blender, open **Edit → Preferences → Add-ons**, search for **Blender Chat MCP**, and click the **▸** arrow to expand its preferences panel.
5. Make sure **Connection** is set to **Web via Cloudflare**.
6. Click the folder icon next to **Cloudflared Executable** and select `C:\Tools\cloudflared\cloudflared.exe` *(or leave it blank if `cloudflared` is already in your system `PATH`)*.

#### macOS
```bash
brew install cloudflared
```
Leave **Cloudflared Executable** blank (if `cloudflared` is on `PATH`) or set it to `/opt/homebrew/bin/cloudflared` (Apple Silicon) / `/usr/local/bin/cloudflared` (Intel).

#### Linux
Install `cloudflared` via your package manager or the [Cloudflare Linux downloads](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/#linux), then either leave **Cloudflared Executable** blank (on `PATH`) or point it directly to `/usr/local/bin/cloudflared`.

> [!NOTE]
> Quick Tunnels generate a brand-new `https://<random-words>.trycloudflare.com/mcp` URL each time you click **Start Bridge**. Whenever you restart the bridge, copy and update the MCP URL in your AI chat connector.

---

### Option B: Own HTTPS Tunnel (Stable URL)

If you don't want a changing URL on every restart:
1. Set up a [named Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/) or an HTTPS reverse proxy (Caddy, Nginx, Traefik) forwarding to:
   ```text
   http://127.0.0.1:8765
   ```
2. Forward `/mcp`, `/.well-known/*`, `/register`, `/authorize`, and `/token` to Blender, preserving HTTP methods and headers (`Host`, `Origin`, `Authorization`, `Content-Type`).
3. In Blender **Preferences → Add-ons → Blender Chat MCP**:
   - Set **Connection** to **Own HTTPS Tunnel**.
   - Set **Public HTTPS Origin** to your domain without `/mcp` (e.g., `https://blender.yourdomain.com`).
   - Set **Fixed Local Port** to `8765` (or your chosen local port `1024–65535`).

---

### Option C: Local Only (Same Computer, No Tunnel)

For desktop MCP clients on the same machine:
1. In **Preferences → Add-ons → Blender Chat MCP**, set **Connection** to **Local Only**.
2. After starting the bridge, copy the `http://127.0.0.1:<port>/mcp` URL and use either **Copy Local Bearer Token** (`Authorization: Bearer <token>`) or loopback OAuth.

---

## Step 3: Configure Custom Folders & Add-on Preferences

Open **Edit → Preferences → Add-ons → Blender Chat MCP** (expand with **▸**) to configure optional paths:

| Preference | Purpose | Example Value (Windows) |
| --- | --- | --- |
| **Connection** | Transport mode (`Web via Cloudflare`, `Own HTTPS Tunnel`, `Local Only`) | `Web via Cloudflare` |
| **Cloudflared Executable** | Path to `cloudflared` binary (only shown in `Web via Cloudflare` mode) | `C:\Tools\cloudflared\cloudflared.exe` |
| **Python 3.10+ Override** | Optional path to `python.exe` / `python3` if Blender's bundled Python fails to launch the bridge | `C:\Users\...\Python310\python.exe` |
| **Extra OAuth Redirect URLs** | Space-separated exact `https://...` callback URLs for custom MCP clients outside Gemini/Claude/ChatGPT | *(blank unless needed)* |
| **Asset Folder** | **Existing directory** for `import_file`, `append_from_blend`, `assign_texture`, and `set_world_background` (`HDRI`) | `C:\Users\YourName\Documents\BlenderAssets` |
| **Export Folder** | **Existing directory** for `export_object`, `save_blend`, and `render_animation` | `C:\Users\YourName\Documents\BlenderExports` |

### Important Rules for Asset & Export Folders
1. **The directories must already exist on disk** — Blender will return `"The configured Export Folder must be an existing directory."` if the folder hasn't been created yet.
2. **Relative paths only** — when prompting the AI, reference files relative to that folder (e.g., `chair.glb` or `props/chair.blend`). Any subfolder (such as `props/`) must already exist inside your configured folder.
3. **Path containment** — the bridge blocks absolute paths, drive letters (`C:\...`), UNC network paths, symlinks, and `..` traversal for safety.
4. **Supported formats:**
   - **Asset Folder (`import_file` / `append_from_blend` / textures):** `.glb`, `.gltf`, `.stl`, `.ply`, `.blend`, and image files (`.png`, `.jpg`, `.exr`, `.hdr`, etc.)
   - **Export Folder (`export_object` / `save_blend` / `render_animation`):** `GLB`, `GLTF`, `FBX`, `OBJ`, `STL`, `PLY`, `.blend`, and numbered `.png` sequences
5. **Save Preferences:** After setting your paths in Blender Preferences, click the **☰ (hamburger menu)** at the bottom-left of the Preferences window and select **Save Preferences** so Blender remembers them across restarts.

---

## Step 4: Start the Bridge, Choose Tool Set & Permissions

1. Return to Blender's **3D Viewport** and press **`N`** to open the right-hand sidebar.
2. Click the **Chat MCP** tab.
3. Click **Start Bridge**.
4. Wait a few seconds until **Connector online** (`✓`) appears.
5. Choose your **Tool Set**:
   - **All** (`114` tools, ~59 KB) — complete catalog
   - **Core** (`29` tools, ~15 KB) — everyday inspection, primitives, transforms, framing, `batch`, `undo`
   - **Modeling** (`67` tools, ~35 KB) — mesh editing, edge marks, UVs, modifiers, booleans, shape keys, Geometry Nodes
   - **Animation** (`33` tools, ~17 KB) — keyframes, interpolation, armatures, posing, turntables, rigid/cloth/soft-body physics
   - **Presentation** (`46` tools, ~22 KB) — cameras, lights, procedural/node materials, studios, renders, import/export
6. Review the **Permission Toggles** (all start **OFF** every time you start the bridge or load a different `.blend` file):
   - **Allow Scene Edits** — required for all built-in creation/modification tools (must be in **Object Mode**).
   - **Allow Deletion** — unlocks destructive operations (`delete_object`, `join_objects`, `remove_modifier`, `delete_keyframes`, `purge_unused_data`, `remove_shape_key`, `remove_physics`, `mesh_edit` deletions).
   - **Allow File Writes** — unlocks `save_blend`, `export_object`, and `render_animation`.
   - **Allow Python Execution** — lets `execute_python` submit scripts for **local human review**. When called, click **Review Python Script** in the Chat MCP panel to inspect the code in Blender's Text Editor, then click **Run Reviewed Script** or **Discard**.

---

## Step 5: Connect Your AI Chat

### Connecting to Gemini Web (Custom Connected Apps)

1. In Blender's **Chat MCP** panel, click **Copy MCP URL** (it ends in `/mcp`, e.g., `https://example-words.trycloudflare.com/mcp`).
2. Open [gemini.google.com](https://gemini.google.com) → **Settings / Customize → Connectors → + Custom** (`Add a custom app`).
3. Paste the full URL into **MCP Server URL**, leave **Client ID** and **Client secret** blank (for automatic Dynamic Client Registration), and click **Next**.
   - *(If Gemini asks for static credentials, expand **Additional settings** and paste **Copy OAuth Client ID** and **Copy OAuth Client Secret** from Blender.)*
4. When the **Connect to Blender** authorization page opens in your browser:
   - Return to Blender and click **Copy Pairing Code**.
   - Paste it into the browser page and click **Allow Blender access**.
5. Click **Connect** on the *Save your custom app* dialog, then select `@Blender Chat MCP` in a Gemini chat!

> [!IMPORTANT]
> **Live Gemini Tips (Verified on Windows 10 + Blender 3.3.0):**
> - **Refreshing / Replacing a Connector:** If you delete an existing **Blender Chat MCP** connector in Gemini before reconnecting a new URL, **refresh the Gemini browser tab (`F5`) first**. Reconnecting on an unrefreshed tab can leave stale state and show *"Account linking is required to use this custom app"* even after pairing succeeds.
> - **Tool Permissions (`Always allow`):** Changing the top **Write / delete (114)** bulk dropdown to **Always allow** for all 114 tools at once can trigger Gemini error `(13)`. Leave actions on *Ask every time* and click **Always allow** lazily in chat as needed, approve them one by one, or use a smaller **Tool Set** (`Core`, `Modeling`, `Animation`, `Presentation`).
> - **Viewport Images:** Gemini's custom MCP connector currently strips `type: "image"` blocks from `capture_viewport`, `capture_views`, `render_preview`, and `render_image` and only passes JSON metadata to the model. Tell Gemini to verify framing and layout with `objects_in_camera_view`, `capture_views(include_screen_positions=true)`, `measure_objects`, and `validate_scene`.
> - **Avoid `"Blender is busy"`:** Ask Gemini to execute calls sequentially or group 1–25 edits into `batch`.
> - **Python Execution:** Gemini Web blocks `execute_python` under its platform safety policy; rely on the 113 built-in tools when using Gemini.

---

### Connecting Other MCP Clients

| Client | Setup |
| --- | --- |
| **Claude** | **Customize → Connectors → Add custom connector** → paste the HTTPS `/mcp` URL → choose **OAuth → Automatic registration (DCR)** → approve with the Blender Pairing Code. |
| **ChatGPT** | Add the HTTPS `/mcp` URL as a custom MCP app with OAuth → approve with the Blender Pairing Code. |
| **Other Streamable HTTP Clients** | Use the HTTPS `/mcp` URL with OAuth 2.1 (S256 PKCE). If the provider uses a custom callback URL, paste its exact HTTPS callback into **Extra OAuth Redirect URLs** in Blender preferences and restart the bridge. |
| **GitHub Copilot (VS Code) / Local MCP Clients** | Switch Blender to **Local Only**, copy the `http://127.0.0.1:<port>/mcp` URL, and pass `Authorization: Bearer <token>` using **Copy Local Bearer Token** (or localhost OAuth). |

---

## Try It Out (First Prompts)

**1. Read-Only Scene Check (keep edits OFF):**
> Use `@Blender Chat MCP` to call `scene_info`, `list_objects`, and `scene_tree`. Tell me the active camera, frame range, and all objects in the scene.

**2. Enable `Allow Scene Edits` and Build with `batch`:**
> Using `@Blender Chat MCP`, run a `batch` (preflight with `dry_run: true` first) that creates a cylinder pedestal, places a sphere on top of it (`place_relative`), applies a `METAL_BRUSHED` material preset, sets up a studio (`setup_studio`), and verifies framing with `objects_in_camera_view`.

---

## Building the Add-on ZIP from Source

If you modify files inside `blender_chat_mcp/` and want to rebuild the installable ZIP:

```bash
python scripts/build.py
```

This generates `dist/Blender_Chat_MCP_2.2.2.zip` containing only the clean `.py` modules inside `blender_chat_mcp/`.

---

## Running the Automated Tests

The `tests/` directory contains the compatibility verification suite:

```bash
# Run feature & API compatibility probes against any installed Blender binary:
blender -b --factory-startup --python tests/compat_features.py -- dist/Blender_Chat_MCP_2.2.2.zip

# Or run across multiple Blender versions via the matrix runner (requires httpx + mcp SDK):
python3 tests/compat_matrix.py --features --zip dist/Blender_Chat_MCP_2.2.2.zip /path/to/blender
```

*(Full upgrade-regression scripts such as `release_220.py`, `regress_210.py`, and `hotfix_221.py` additionally reference historical `v2.0.0`–`v2.2.0` `baseline/` fixtures packaged separately in the test archive.)*

See [`tests/README.md`](tests/README.md) and [`docs/COMPATIBILITY_AUDIT_2.2.2.md`](docs/COMPATIBILITY_AUDIT_2.2.2.md) for full details.

---

## Troubleshooting

| Symptom | Cause & Fix |
| --- | --- |
| *"Install Cloudflare cloudflared or set its location..."* | Download `cloudflared`, place it in e.g. `C:\Tools\cloudflared\cloudflared.exe`, and set **Cloudflared Executable** in add-on preferences. |
| *"Set a Python 3.10+ executable..."* | Install Python 3.10+ and set **Python 3.10+ Override** in add-on preferences to your `python.exe`. |
| *"The MCP server could not be reached"* | Your Cloudflare Quick Tunnel URL changed when restarting the bridge, or the bridge isn't running. Copy the latest URL from Blender. |
| *"Origin is outside the configured MCP endpoint"* | Make sure you are on `2.2.1` or `2.2.2` (includes the `Origin: null` consent-submission fix in `bridge.py`). |
| *"Choose an Export Folder / Asset Folder..."* | Set existing folders under **Edit → Preferences → Add-ons → Blender Chat MCP** and save preferences. |
| *"Switch Blender to Object Mode..."* | Exit Edit/Sculpt/Pose mode into **Object Mode** in Blender's 3D Viewport. |
| *"Blender is busy"* | Ask the chat to run tool calls sequentially or batch them with `batch`. |
| Hidden tool errors after switching **Tool Set** | Refresh/reconnect the connector in your AI chat so it re-fetches `tools/list`. |

---

## Contributing & License

- Contributions are welcome—see [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).
- Released under the [GNU General Public License v3.0 (GPL-3.0)](LICENSE), compatible with Blender's GPL-3.0+ Python API requirements.
