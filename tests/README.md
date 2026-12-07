# Blender Chat MCP compatibility tests

Extract this tests ZIP and the installable 2.2.2 ZIP into the same directory, so that **tests/** and **blender_chat_mcp/** are siblings. Keep a copy of the installable ZIP in **dist/** for the launchers. It can also be supplied with an absolute path.

Use a host Python with the official MCP Python SDK and HTTPX. The add-on's companion uses Blender's bundled Python. Run graphical suites from an existing X session or through Xvfb. For example, replace the portable binary paths below with those on your machine.

```sh
xvfb-run -a python3 tests/compat_matrix.py \
  --zip dist/Blender_Chat_MCP_2.2.2.zip --logs qa/local-matrix \
  /opt/blender-3.3.0-linux-x64/blender /opt/blender-5.3.0-linux-x64/blender
```

The runner processes Blender versions in the supplied order. The two independent background suites can run together. Graphical suites run one at a time. It uses separate Blender configuration and temp directories. The focused tests exercise version-sensitive APIs. The release suite installs the exact ZIP into a clean profile. The legacy suite exercises previous tools plus file save, append, import, export and rendering. The hotfix script installs 2.2.0, reproduces the edge-reference bug, upgrades and checks re-enabling. Background modes omit graphical checks by design.

Pass **--retry-failed** with the same logs directory to retain successful stages and rerun failed or missing stages. Per-stage exit codes are saved as **.status** files. Code **0** means pass. The supplied **qa/matrix/** folder records the audit results and upstream archive checksum checks. Legacy source and fixture files are under **baseline/**. The installable add-on ZIP remains separate from the tests.

To run only focused API checks across a list of binaries, give the matrix runner **--features**. This mode can run outside Xvfb.
