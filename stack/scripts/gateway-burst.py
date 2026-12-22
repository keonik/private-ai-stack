#!/usr/bin/env python3
import argparse
import base64
import importlib.util
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

spec = importlib.util.spec_from_file_location("replay", Path(__file__).with_name("gateway-replay.py"))
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)


def parse_mem(text):
    value, unit = text.split("/")[0].strip()[:-3], text.split("/")[0].strip()[-3:]
    scale = {"KiB": 1 / 1024, "MiB": 1, "GiB": 1024}.get(unit, 1)
    return float(value) * scale


def sample(names, out, stop):
    while not stop.is_set():
        rows = subprocess.run(
            ["docker", "stats", "--no-stream", "--format", "{{.Name}} {{.CPUPerc}} {{.MemUsage}}", *names],
            capture_output=True, text=True,
        ).stdout.splitlines()
        now = time.time()
        for row in rows:
            name, cpu, rest = row.split(" ", 2)
            out.append((now, name, float(cpu.rstrip("%")), parse_mem(rest)))


def window(rows, name, lo, hi):
    pick = [r for r in rows if r[1] == name and lo <= r[0] <= hi]
    return pick


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--images", required=True)
    p.add_argument("--containers", required=True, help="name=container,name=container")
    p.add_argument("--idle", type=int, default=20)
    p.add_argument("--duration", type=int, default=120)
    p.add_argument("--rate", type=float, default=0.7)
    p.add_argument("--model", default="qwen3.6-35b-a3b")
    p.add_argument("--any-minute", action="store_true")
    args = p.parse_args()
    minute = time.localtime().tm_min
    if not args.any_minute and (minute >= 55 or minute < 10):
        sys.exit("refusing to run between :55 and :10, when the hourly captcha batch is live")

    targets = [replay.Target("direct", "D_URL", "D_KEY"), replay.Target("litellm", "A_URL", "A_KEY"), replay.Target("gomodel", "B_URL", "B_KEY")]
    containers = dict(kv.split("=") for kv in args.containers.split(","))
    images = sorted(Path(args.images).glob("*/*.png"))[::97][:200]

    rows, stop = [], threading.Event()
    t = threading.Thread(target=sample, args=(list(containers.values()), rows, stop), daemon=True)
    t.start()
    idle_lo = time.time()
    time.sleep(args.idle)
    idle_hi = time.time()

    results = {x.name: [] for x in targets}
    burst_lo = time.time()
    i = 0
    while time.time() - burst_lo < args.duration:
        tick = time.time()
        img = base64.b64encode(images[i % len(images)].read_bytes()).decode()
        body = {
            "model": args.model, "temperature": 0, "max_tokens": 32,
            "messages": [
                {"role": "system", "content": replay.CAPTCHA_PROMPT},
                {"role": "user", "content": [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}}]},
            ],
        }
        order = targets[i % 3:] + targets[: i % 3]
        for tgt in order:
            r = tgt.call("/v1/chat/completions", body)
            results[tgt.name].append(r)
        i += 1
        time.sleep(max(0, 1 / args.rate - (time.time() - tick)))
    burst_hi = time.time()
    stop.set()
    t.join()

    print(f"requests per gateway: {i}  rate: {args.rate}/s each  duration: {args.duration}s")
    base = [r["total"] for r in results["direct"] if r["status"] == 200]
    for name, runs in results.items():
        ok = [r["total"] for r in runs if r["status"] == 200]
        print(f"{name:8} ok={len(ok)}/{len(runs)} p50={statistics.median(ok)*1000:.0f}ms p95={replay.pct(ok, 0.95)*1000:.0f}ms")
    for name in ("litellm", "gomodel"):
        ok = [r["total"] for r in results[name] if r["status"] == 200]
        pairs = [b - a for a, b in zip([r["total"] for r in results["direct"]], [r["total"] for r in results[name]])]
        print(f"added by {name:8} p50={statistics.median(pairs)*1000:+.0f}ms p95={replay.pct(pairs, 0.95)*1000:+.0f}ms (paired per request, against direct)")
    for label, cname in containers.items():
        idle = window(rows, cname, idle_lo, idle_hi)
        burst = window(rows, cname, burst_lo, burst_hi)
        print(f"{label:8} idle   cpu={statistics.mean(r[2] for r in idle):.1f}% mem={statistics.mean(r[3] for r in idle):.0f} MiB")
        print(f"{label:8} burst  cpu mean={statistics.mean(r[2] for r in burst):.1f}% max={max(r[2] for r in burst):.1f}% mem max={max(r[3] for r in burst):.0f} MiB")


if __name__ == "__main__":
    main()
