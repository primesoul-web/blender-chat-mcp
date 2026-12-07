"""Package the compatibility build's tests and recorded result summaries."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
TEST_FILES = (
    "README.md", "fixture_220.py", "release_220.py", "regress_210.py", "hotfix_221.py",
    "compat_matrix.py", "compat_features.py", "make_audit_report.py", "package_compat.py",
)
with ZipFile(DIST / "Blender_Chat_MCP_2_2_2_Tests.zip", "w", ZIP_DEFLATED) as archive:
    for name in TEST_FILES:
        path = ROOT / "tests" / name
        archive.write(path, path.relative_to(ROOT))
    for path in sorted((ROOT / "baseline").rglob("*")):
        if path.suffix in {".py", ".md", ".zip"}:
            archive.write(path, path.relative_to(ROOT))
    original = DIST / "Blender_Chat_MCP_2.2.0.zip"
    archive.write(original, original.relative_to(ROOT))
    for folder in ("base330", "baseline", "final"):
        for path in sorted((ROOT / "qa/matrix" / folder).rglob("*")):
            if (path.suffix in {".log", ".status"} and not path.name.endswith(".blender.log")
                    and not path.name.startswith("blender-")):
                archive.write(path, path.relative_to(ROOT))
    for name in ("download-checksums.log", "final.log", "retries.log", "retries-legacy.log"):
        path = ROOT / "qa/matrix" / name
        archive.write(path, path.relative_to(ROOT))
