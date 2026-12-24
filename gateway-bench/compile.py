import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import bench

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
BLOOD = os.environ.get("BLOOD", str(Path.home() / ".local/share/blood/0.0.19/blood"))
MARKER = "no upstream could answer"


def timed(command, cwd, env=None):
    began = time.perf_counter()
    done = subprocess.run(command, cwd=cwd, env={**os.environ, **(env or {})}, capture_output=True, text=True)
    if done.returncode != 0:
        sys.exit(f"{command} failed: {done.stdout[-600:]}{done.stderr[-600:]}")
    return time.perf_counter() - began


def edit(path, tag):
    text = path.read_text()
    assert MARKER in text
    path.write_text(text.replace(MARKER, f"{MARKER} {tag}", 1))


def fresh(source):
    target = Path(tempfile.mkdtemp()) / "src"
    shutil.copytree(REPO / source, target, ignore=shutil.ignore_patterns("target", ".blood"))
    return target


stop_at = bench.clock_time(sys.argv[1]) if len(sys.argv) > 1 else None


def wait_quiet():
    while stop_at is None or time.time() < stop_at:
        if os.getloadavg()[1] < 6:
            return
        time.sleep(30)
    sys.exit("past the latest time, stopping")


def main():
    out = {"load5_start": os.getloadavg()[1], "runs": []}
    for run in range(3):
        wait_quiet()
        for language in ("rust", "blood") if run % 2 == 0 else ("blood", "rust"):
            row = {"language": language, "run": run}
            if language == "rust":
                src = fresh("gateway-rs")
                main_file = src / "src/proxy.rs"
                row["check_clean_s"] = timed(["cargo", "check", "--locked"], src)
                row["dev_clean_s"] = timed(["cargo", "build", "--locked"], src)
                edit(main_file, f"dev{run}{time.time_ns()}")
                row["dev_incremental_s"] = timed(["cargo", "build", "--locked"], src)
                row["release_clean_s"] = timed(["cargo", "build", "--release", "--locked"], src)
                edit(main_file, f"rel{run}{time.time_ns()}")
                row["release_incremental_s"] = timed(["cargo", "build", "--release", "--locked"], src)
            else:
                src = fresh("gateway-blood")
                main_file = src / "proxy.blood"
                cold = {"BLOOD_OBJ_CACHE": "0"}
                row["check_clean_s"] = timed([BLOOD, "check"], src, cold)
                shutil.rmtree(src / ".blood", ignore_errors=True)
                row["dev_clean_s"] = timed([BLOOD, "build", "gateway.main", "--dev", "-o", "gw"], src, cold)
                timed([BLOOD, "build", "gateway.main", "--dev", "-o", "gw"], src)
                edit(main_file, f"dev{run}{time.time_ns()}")
                row["dev_incremental_s"] = timed([BLOOD, "build", "gateway.main", "--dev", "-o", "gw"], src)
                shutil.rmtree(src / ".blood", ignore_errors=True)
                row["release_clean_s"] = timed([BLOOD, "build", "gateway.main", "--lto=full", "-o", "gw"], src, cold)
                timed([BLOOD, "build", "gateway.main", "--lto=full", "-o", "gw"], src)
                edit(main_file, f"rel{run}{time.time_ns()}")
                row["release_incremental_s"] = timed([BLOOD, "build", "gateway.main", "--lto=full", "-o", "gw"], src)
            shutil.rmtree(src.parent, ignore_errors=True)
            out["runs"].append(row)
            print(row, flush=True)
    out["load5_end"] = os.getloadavg()[1]
    out["median"] = {
        language: {key: round(statistics.median(r[key] for r in out["runs"] if r["language"] == language), 2)
                   for key in out["runs"][0] if key.endswith("_s")}
        for language in ("rust", "blood")
    }
    (HERE / "results/compile.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
