"""Run the original 2.1 client suites against a 2.2 ZIP, adapting wire metadata assertions."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def run(gui, version, logs):
    with tempfile.TemporaryDirectory(prefix="mcp-regression-") as folder:
        root = Path(folder)
        project = root / "project"
        tests = project / "tests"
        tests.mkdir(parents=True)
        shutil.copytree(ROOT / "blender_chat_mcp", project / "blender_chat_mcp",
                        ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("blender_fixture.py", "release_210_fixture.py", "integration.py", "release_210.py"):
            shutil.copyfile(ROOT / "baseline/project/tests" / name, tests / name)
        source = ROOT / "baseline/project/blender_chat_mcp/tools.py"
        shutil.copyfile(source, tests / "baseline_tools.py")
        shutil.copytree(ROOT / "baseline/dist/v2.0.0", root / "dist/v2.0.0")
        (root / "qa/210").mkdir(parents=True)
        integration = tests / "integration.py"
        integration.write_text(integration.read_text().replace("len(tools.tools) == 77",
            'len(tools.tools) == 114'), encoding="utf-8")
        release = tests / "release_210.py"
        script = release.read_text()
        script = script.replace("from tools import NEW_TOOLS, TOOLS",
                                "from baseline_tools import NEW_TOOLS, TOOLS\nfrom tools import _compact_schema")
        script = script.replace('initialized.serverInfo.version == "2.1.0"', f'initialized.serverInfo.version == "{version}"')
        script = script.replace("assert len(listed) == len(base) + len(NEW) == 77 and set(listed) == set(base) | NEW",
                                "assert len(listed) == 114 and set(base) | NEW <= set(listed)")
        script = script.replace('for key, schema in old["inputSchema"]["properties"].items():',
                                'for key, schema in old["inputSchema"]["properties"].items():\n                        schema = _compact_schema(schema)')
        release.write_text(script, encoding="utf-8")
        try:
            subprocess.run([sys.executable, str(integration)], cwd=root, check=True)
            subprocess.run([sys.executable, str(release), *(["--gui"] if gui else [])], cwd=root, check=True)
        finally:
            if logs:
                shutil.copytree(root / "qa/210", logs, dirs_exist_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--gui", action="store_true")
    parser.add_argument("--version", default="2.2.2")
    parser.add_argument("--logs", type=Path)
    args = parser.parse_args()
    run(args.gui, args.version, args.logs)
