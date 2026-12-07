"""Build the installable Blender Chat MCP add-on ZIP from blender_chat_mcp/."""
import ast
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "blender_chat_mcp"
DIST = ROOT / "dist"


def read_version() -> str:
    tree = ast.parse((SRC / "__init__.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "bl_info":
                    info = ast.literal_eval(node.value)
                    return ".".join(str(part) for part in info["version"])
    raise RuntimeError("Could not find bl_info['version'] in blender_chat_mcp/__init__.py")


def main() -> None:
    version = read_version()
    DIST.mkdir(exist_ok=True)
    out = DIST / f"Blender_Chat_MCP_{version}.zip"
    files = sorted(SRC.glob("*.py"))
    with ZipFile(out, "w", ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, f"blender_chat_mcp/{path.name}")
    print(f"Built {out} ({len(files)} files, {out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
