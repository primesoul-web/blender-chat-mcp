# Blender Chat MCP 2.2 verification

Extract this archive and the 2.2.1 add-on ZIP into the same parent folder. The parent should contain both **tests/** and **blender_chat_mcp/**. The retained 2.1 baseline is under **baseline/**. Blender, HTTPX and the official MCP Python SDK must already be available. Only the tests use HTTPX and the MCP SDK.

## Offline commands

Run from the parent folder. The integrations use temporary Blender configuration, a local bearer token and loopback HTTP. The OAuth regression uses a simulated tunnel.

```sh
python3 tests/measure_210.py
python3 tests/release_220.py
python3 tests/regress_210.py
```

In a graphical session, also run the following commands. On Linux, an already installed Xvfb can provide that session.

```sh
python3 tests/release_220.py --gui
python3 tests/regress_210.py --gui
```

The release harness installs the 2.1 ZIP, disables the add-on, then upgrades to the 2.2 source ZIP and enables it. It verifies the catalog and original 77 input contracts with the official MCP client. The background suite verifies 34 added tools. The graphical mode also exercises native undo, redo, persistent viewport options, and viewport images. The RNA probe scripts can be run independently with Blender's **--python** option. The label probe requires a graphical session.

The hotfix regression installs 2.2.0 and 2.2.1 in the same Blender session. On newer Blender versions it routes legacy layer names to a real BMesh float layer to reproduce the stale edge-reference error.

Copy the downloaded 2.2.1 ZIP into **dist/**. Run the targeted regression in an isolated Blender configuration.

```sh
test_root=$(mktemp -d)
BLENDER_USER_SCRIPTS="$test_root/scripts" BLENDER_USER_CONFIG="$test_root/config" \
  blender -b --factory-startup --python-exit-code 1 --python tests/hotfix_221.py -- \
  "$PWD/dist/Blender_Chat_MCP_2.2.0.zip" "$PWD/dist/Blender_Chat_MCP_2.2.1.zip"
```

The original 2.1 tests are copied under **baseline/project/tests/**. To rerun the unchanged 2.1 baseline, run these commands from **baseline/**.

```sh
python3 project/tests/upgrade_smoke.py
python3 project/tests/integration.py
python3 project/tests/release_210.py
python3 project/tests/release_210.py --gui
```

Tests write their logs under **qa/**. The packaged **qa/** summaries record the release verification run. The capture suite injects a failure after temporary viewport state changes to verify restoration. File-load clearing is tested through the same registered handler that Blender uses on file load.
