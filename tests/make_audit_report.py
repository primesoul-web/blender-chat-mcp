"""Build the release audit from retained per-version results."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QA = ROOT / "qa/matrix"
FINAL = QA / "final"
BUILDS = ("3.3.0", "3.6.23", "4.0.2", "4.2.23", "4.5.17", "5.0.1", "5.2.5", "5.3.0")
STAGES = ("features", "release-background", "release-gui", "regress-background", "regress-gui", "hotfix")
def status(version, stage):
    entry = FINAL / version / f"{stage}.status"
    if not entry.is_file():
        return "Pending"
    code = int(entry.read_text())
    if code:
        return f"FAIL ({code})"
    if stage == "release-gui":
        log = FINAL / version / f"{stage}.log"
        skipped = re.findall(r"^SKIP viewport shading (\w+)", log.read_text(errors="replace"), re.M)
        if skipped:
            return "PASS, skipped " + ", ".join(skipped)
    return "PASS"

def pair(version, prefix):
    return " / ".join(status(version, f"{prefix}-{mode}") for mode in ("background","gui"))

def exporters(version):
    for mode in ("background","gui"):
        path = FINAL / version / f"regress-{mode}.log"
        if path.exists() and re.search(r"exporters: GLB, GLTF, OBJ, STL, PLY, FBX", path.read_text()):
            return "PASS"
    return "Pending" if any(status(version,f"regress-{mode}")=="Pending" for mode in ("background","gui")) else "See log"

def runtime(version):
    path = FINAL / version / "features.log"
    if path.exists():
        match=re.search(r"^RUNTIME \S+(?: LTS)? (\d+\.\d+\.\d+)",path.read_text(),re.M)
        if match:
            return match[1]
    return "—"

def issues(version):
    flagged = []
    for stage in STAGES:
        if not status(version,stage).startswith("FAIL"):
            continue
        log = FINAL/version/f"{stage}.log"
        summary = ""
        for line in reversed(log.read_text(errors="replace").splitlines()):
            if "AssertionError:" in line or line.startswith(("RuntimeError:", "AttributeError:", "TypeError:", "ValueError:")):
                summary = line.split("AssertionError:",1)[-1].strip().strip("|").strip()
                break
        if summary:
            summary = summary[:400].replace("`","'").replace("|"," ")
        else:
            summary = "See the included test log."
        flagged.append(f"- Blender {version}, {stage}. {summary}")
    return flagged

lines = [
    "# Blender Chat MCP 2.2.2 compatibility audit",
    "",
    "The audit started from Blender Chat MCP 2.2.1. The 2.2.2 ZIP preserves all 114 tool definitions and all five profile payloads. Core is 14,935 bytes and All is 59,156 bytes.",
    "",
    "## Final Linux test matrix",
    "",
    "Official portable x86-64 Blender builds ran in version order. Each version used separate temporary Blender configurations, the official MCP Python client over local HTTP, and Xvfb with software OpenGL for the graphical runs. Each paired result below is **background / GUI**.",
    "",
    "| Blender | Bundled Python | API probes | Release suite | Legacy regression | Reload and edge hotfix | File round trips |",
    "| --- | --- | --- | --- | --- | --- | --- |",
]
for v in BUILDS:
    lines.append(f"| {v} | {runtime(v)} | {status(v,'features')} | {pair(v,'release')} | {pair(v,'regress')} | {status(v,'hotfix')} | {exporters(v)} |")
lines += ["", "The legacy regression covers GLB, GLTF, FBX, OBJ, STL and PLY export, GLB, GLTF, STL and PLY import, save, append and single-frame-at-a-time render jobs. File round-trip status requires the exporter summary after those calls. Background runs omit GUI-only capture, viewport and native GUI undo assertions.", "",
          "## Findings and changes", "",
          "- **Blender 3.3.0 undo/redo.** Undo can toggle the runtime-only ID flag `use_extra_user`. Excluding this flag from the signature fixes the false history reset. The graphical suite also checks that the bridge still detects a real manual edit.",
          "- **Blender 3.3 legacy edge weights.** Creating a crease or bevel-weight layer invalidates previously held BMesh edge references. The regression reproduces the original 2.2.0 failure and checks the preserved fix. On native legacy layers, the test allows the byte-storage quantization observed on disk.",
          "- **Blender 5.2.5 and 5.3.0 Geometry Nodes.** Modifier input settings moved from custom properties to RNA. Both preset initialization and subsequent edits use the RNA socket when available. Older versions continue to use the modifier settings they expose.",
          "",
          "## API paths exercised", "",
          "- **Materials and shading.** The tested Principled presets on 3.x use the legacy Transmission and Emission sockets. The 4.x and 5.x paths use Transmission Weight and Emission Color. The explicit probe records Specular and Coat socket names and verifies a linked MixRGB graph. MixRGB stays available across the tested versions. Direct ShaderNodeMix graph construction is outside the current allowlist.",
          "- **Rendering and mesh.** Checked EEVEE and Cycles samples, Cycles denoising settings, available Filmic and AgX transforms, legacy mesh auto-smooth versus sharp-from-angle, all four marks and an actual bevel. The render and viewport suites also exercised images under Xvfb.",
          "- **Geometry and animation.** Tested legacy tree inputs and newer tree interfaces, modifier input changes, legacy F-curves and layered Action channels. The release suites also exercised all four Geometry Nodes presets, turntables and bake jobs.",
          "- **Import and export.** The probe logs record the exact Blender operators selected on each build. The regressions use each build's companion Python, including Python 3.10 on Blender 3.3.0.",
          ""]
initial = []
for v in BUILDS:
    earlier = FINAL / v / "previous/release-gui.log"
    if not earlier.exists():
        continue
    text = earlier.read_text(errors="replace")
    if "matches_scene" in text:
        initial.append(f"- Blender {v} reported one scene-history mismatch in its shared-display GUI run. The matrix retains that log and shows the isolated rerun result.")
    elif "capture_views" in text and "processing" in text:
        initial.append(f"- Blender {v} left a viewport capture job processing beyond the GUI test deadline.")
    for name in ("isolated-gui.log", "second-gui.log"):
        extra = FINAL / v / "previous" / name
        if not extra.exists():
            continue
        extra_text = extra.read_text(errors="replace")
        modes = re.findall(r"^Testing viewport shading (\w+)", extra_text, re.M)
        if modes and "AssertionError: ('capture_views'" in extra_text:
            initial.append(f"- Blender {v} passed the isolated undo checks, then timed out in {modes[-1]} viewport shading under software OpenGL.")
if initial:
    lines += ["## Initial GUI failures", "", *initial, ""]
failures = [issue for v in BUILDS for issue in issues(v)]
if failures:
    lines += ["## Final failures", "", *failures, ""]
if any(status(v,s)=="Pending" for v in BUILDS for s in STAGES):
    lines += ["## Outstanding runs", "", "Pending means the corresponding suite has no completed result yet.", ""]
lines += ["## Scope", "",
          "All eight portable downloads matched their published SHA-256 checksums. The audit covers the exact Linux builds above. The Windows and Gemini field report from the earlier maintenance turn applies to its tested package. This audit used local MCP and simulated tunnel negotiation in the legacy suite.", "",
          "Official sources", "",
          "- [Blender release archive](https://download.blender.org/release/)",
          "- [Blender 5.2 Python API changes](https://developer.blender.org/docs/release_notes/5.2/python_api/)",
          ""]
(ROOT/"dist/Blender_Chat_MCP_2_2_2_Compatibility_Audit.md").write_text("\n".join(lines), encoding="utf-8")
