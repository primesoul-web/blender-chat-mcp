"""Measure the unmodified 2.1 tools/list response over loopback."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]

with tempfile.TemporaryDirectory(prefix="mcp210-list-") as scratch:
    folder = Path(scratch)
    log = folder / "log"
    environment = dict(os.environ, BLENDER_CHAT_TEST_DIR=scratch, BLENDER_CHAT_TEST_MODE="local",
                       BLENDER_USER_SCRIPTS=str(folder / "scripts"), BLENDER_USER_CONFIG=str(folder / "config"),
                       BLENDER_CHAT_TEST_ZIP=str(ROOT / "baseline/dist/v2.1.0/Blender_Chat_MCP_2.1.0.zip"))
    with log.open("w") as output, subprocess.Popen([
        "blender", "-b", "-t", "2", "--factory-startup", "--python-exit-code", "1", "--python",
        str(ROOT / "baseline/project/tests/blender_fixture.py")
    ], env=environment, stdout=output, stderr=subprocess.STDOUT) as process:
        try:
            for _ in range(200):
                pointer = folder / "bridge-dir"
                if pointer.exists() and pointer.read_text():
                    path = Path(pointer.read_text()) / "state.json"
                    if path.exists():
                        state = json.loads(path.read_text())
                        if "local_token" in state:
                            break
                if process.poll() is not None:
                    raise RuntimeError(log.read_text())
                time.sleep(.1)
            else:
                raise RuntimeError(log.read_text())
            with httpx.Client(trust_env=False) as http:
                reply = http.post(state["url"], headers={"Authorization":"Bearer " + state["local_token"],
                                  "Accept":"application/json, text/event-stream"},
                                  json={"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}})
                reply.raise_for_status()
                print("2.1 actual tools/list:", len(reply.content), "bytes,", len(reply.json()["result"]["tools"]), "tools")
        finally:
            (folder / "stop").touch()
            process.wait(10)
