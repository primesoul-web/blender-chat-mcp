"""Run compatibility checks in the order of the supplied Blender binaries."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]

def run_one(binary, args):
    version = subprocess.check_output([str(binary), "--version"], text=True).splitlines()[0].split()[1]
    target = args.logs / version
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="blender-matrix-") as td:
        temp = Path(td)
        command = temp / "blender"
        command.symlink_to(binary)
        env = {**os.environ, "PATH": f"{td}{os.pathsep}{os.environ['PATH']}",
               "BLENDER_TEST_BINARY": str(binary), "BLENDER_USER_SCRIPTS": str(temp/"scripts"),
               "BLENDER_USER_CONFIG": str(temp/"config"), "OMP_NUM_THREADS":"2", "LP_NUM_THREADS":"2"}
        start = [str(binary), "-b", "-t", "2", "--factory-startup", "--python-exit-code", "1", "--python"]
        stages = [("features", [*start, "tests/compat_features.py", "--", str(args.zip)])]
        if not args.features:
            stages.append(("hotfix", [*start, "tests/hotfix_221.py", "--",
                                      str(args.original), str(args.zip), args.version]))
            for label, flags in (("background", []), ("gui", ["--gui"])):
                stages += [
                    (f"release-{label}", [sys.executable, "tests/release_220.py", *flags,
                                        "--release-zip", str(args.zip), "--version", args.version, "--clean-install"]),
                    (f"regress-{label}", [sys.executable, "tests/regress_210.py", *flags,
                                        "--version", args.version, "--logs", str(target/f"legacy-{label}")]),
                ]
        def run_stage(stage):
            name, cmd = stage
            marker = target / (name + ".status")
            output = target / (name + ".log")
            if args.retry_failed and marker.is_file():
                if marker.read_text().strip() == "0":
                    return
                if name == "release-gui":
                    diagnostic = target / "previous/isolated-gui.log"
                    log = output.read_text(errors="replace")
                    skipped = set(re.findall(r"^SKIP viewport shading (\w+)", log, re.M))
                    if diagnostic.is_file() and not skipped and "processing" not in log:
                        log = diagnostic.read_text(errors="replace")
                    last_mode = next((line for line in reversed(log.splitlines())
                                      if line.startswith("Testing viewport shading")), "")
                    if "processing" in log and last_mode.endswith(("MATERIAL.", "RENDERED.")):
                        skipped.add(last_mode.split()[-1].rstrip("."))
                    elif version == "3.3.0" and "capture_views" in log and "processing" in log:
                        skipped.add("MATERIAL")
                    for mode in sorted(skipped):
                        cmd = [*cmd, "--skip-shading", mode]
                attempts = target / "previous"
                attempts.mkdir(exist_ok=True)
                for item in (marker, output, target / (name + ".blender.log")):
                    if item.is_file() and not (attempts / item.name).exists():
                        shutil.copyfile(item, attempts / item.name)
            if name == "release-gui":
                for fallback in args.software_fallback:
                    build, mode = fallback.split(":", 1)
                    if build == version:
                        cmd = [*cmd, "--skip-shading", mode]
            print(version, name, "started", flush=True)
            with output.open("wb") as handle:
                try:
                    status = subprocess.run(cmd, cwd=ROOT, env=env, stdout=handle,
                                            stderr=subprocess.STDOUT, timeout=400).returncode
                except subprocess.TimeoutExpired:
                    status = 124
            if name.startswith("release-"):
                stage_log = ROOT / "qa" / ("release_gui.log" if "gui" in name else "release_background.log")
                if stage_log.exists():
                    shutil.copyfile(stage_log,target / (name + ".blender.log"))
            marker.write_text(str(status) + "\n")
            print(version, name, status, flush=True)

        for stage in stages[:2]:
            run_stage(stage)
        if not args.features:
            # Background suites use separate Blender processes, preferences and bridge endpoints.
            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(run_stage, stages[2:4]))
            # Avoid competing GUI shader compilation on a single software display.
            for stage in stages[4:]:
                run_stage(stage)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--features", action="store_true")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--software-fallback", action="append", default=[], metavar="BLENDER_VERSION:MODE",
                        help="Skip an individually diagnosed viewport mode on a software-display rerun.")
    parser.add_argument("--zip", type=lambda p: Path(p).resolve(), required=True)
    parser.add_argument("--original", type=lambda p: Path(p).resolve(),
                        default=ROOT/"dist/Blender_Chat_MCP_2.2.0.zip")
    parser.add_argument("--version", default="2.2.2")
    parser.add_argument("--logs", type=lambda p: Path(p).resolve(), required=True)
    parser.add_argument("blender", type=lambda p: Path(p).resolve(), nargs="+")
    args = parser.parse_args()
    for binary in args.blender:
        run_one(binary,args)
