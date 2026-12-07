"""Build the installable release ZIP and the separate verification archive."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
DIST.mkdir(exist_ok=True)
ADDON = DIST / "Blender_Chat_MCP_2.2.1.zip"
with ZipFile(ADDON, "w", ZIP_DEFLATED) as archive:
    for path in sorted((ROOT / "blender_chat_mcp").glob("*.py")):
        archive.write(path, path.relative_to(ROOT).as_posix())

RELEASE_TESTS = ("README.md", "fixture_220.py", "release_220.py", "regress_210.py", "measure_210.py",
                 "probe_220.py", "probe_more_220.py", "probe_nodes_220.py", "probe_physics_220.py",
                 "probe_labels_220.py", "xorg-dummy.conf", "hotfix_221.py", "package_220.py")
with ZipFile(DIST / "Blender_Chat_MCP_2_2_1_Tests.zip", "w", ZIP_DEFLATED) as archive:
    for name in RELEASE_TESTS:
        path = ROOT / "tests" / name
        archive.write(path, path.relative_to(ROOT).as_posix())
    baseline = ROOT / "baseline"
    for directory in (baseline / "project", baseline / "dist"):
        for path in sorted(directory.rglob("*")):
            if path.suffix in {".py", ".md", ".zip"}:
                archive.write(path, path.relative_to(ROOT).as_posix())
    archive.writestr("baseline/qa/210/", "")
    previous = DIST / "Blender_Chat_MCP_2.2.0.zip"
    if previous.is_file():
        archive.write(previous, previous.relative_to(ROOT).as_posix())
    for name in ("targeted.log", "gui.log"):
        path = ROOT / "qa/hotfix" / name
        if path.is_file():
            archive.write(path, path.relative_to(ROOT).as_posix())
    for name in ("measure_210.log", "run_background.log", "run_gui.log", "regression.log"):
        path = ROOT / "qa" / name
        if path.is_file():
            archive.write(path, path.relative_to(ROOT).as_posix())
