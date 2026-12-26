#!/usr/bin/env python3
import argparse
import glob
import gzip
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def load_env(path):
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"'))


def need(name):
    value = os.environ.get(name)
    if not value:
        sys.exit(f"{name} is not set")
    return value


def token(spec):
    path, _, pattern = spec.partition("::")
    text = Path(path).expanduser().read_text()
    found = re.search(pattern or r"sk-[A-Za-z0-9_-]+", text)
    if not found:
        sys.exit(f"no token in {path}")
    return found.group(0)


def probe(base, key, path, body=None, timeout=8):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Authorization": f"Bearer {key}"}
    if data:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base.rstrip("/") + path, data=data, headers=headers)
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp.read()
            status = resp.status
    except urllib.error.HTTPError as e:
        status = e.code
    except (OSError, ValueError):
        status = 0
    return status, time.perf_counter() - start


def percentile(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * q))] if values else None


def read_log(log, since):
    rows = []
    files = sorted(glob.glob(os.path.splitext(log)[0] + "-*.log.gz"))[-6:] + [log]
    for path in files:
        if not os.path.exists(path):
            continue
        opener = gzip.open if path.endswith(".gz") else open
        try:
            with opener(path, "rt", errors="ignore") as fh:
                for line in fh:
                    if '"status"' not in line:
                        continue
                    try:
                        d = json.loads(line)
                    except ValueError:
                        continue
                    if d.get("ts", 0) >= since and d.get("client"):
                        rows.append(d)
        except OSError:
            continue
    return rows


def summarise(rows, captcha_client):
    chat = [r["duration"] for r in rows if r["status"] == 200 and r["request"]["uri"].endswith("/chat/completions")]
    captcha = [r for r in rows if r["client"] == captcha_client]
    return {
        "requests": len(rows),
        "server_errors": sum(1 for r in rows if r["status"] >= 500),
        "chat_n": len(chat),
        "chat_p95": percentile(chat, 0.95),
        "captcha_n": len(captcha),
        "captcha_errors": sum(1 for r in captcha if r["status"] >= 400),
    }


def make_baseline(env):
    since = time.time() - 24 * 3600
    s = summarise([r for r in read_log(env["log"], since) if r["client"] != env["probe_client"]], env["captcha_client"])
    base = {
        "made_at": time.time(),
        "chat_p95": s["chat_p95"],
        "chat_n": s["chat_n"],
        "captcha_n": s["captcha_n"],
        "captcha_error_rate": s["captcha_errors"] / s["captcha_n"] if s["captcha_n"] else 0.0,
        "server_error_rate": s["server_errors"] / s["requests"] if s["requests"] else 0.0,
    }
    Path(env["state"], "baseline.json").write_text(json.dumps(base))
    return base


def log_line(path, record):
    record["at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    line = json.dumps(record, sort_keys=True)
    with open(path, "a") as fh:
        fh.write(line + "\n")
    print(line, flush=True)


def alert_only(env, reasons, logfile):
    log_line(logfile, {"event": "alert", "reasons": reasons, "restore": env["restore_hint"]})
    if env["ntfy"]:
        message = "Gateway watchdog: " + "; ".join(reasons) + ". Restore by hand: " + env["restore_hint"]
        try:
            urllib.request.urlopen(urllib.request.Request(env["ntfy"], data=message.encode()), timeout=10).read()
        except (OSError, ValueError) as e:
            log_line(logfile, {"event": "alert-notify-failed", "error": str(e)[:200]})
    Path(env["state"], "armed").unlink(missing_ok=True)


def rollback(env, reasons, logfile):
    if not env["rollback_cmd"]:
        alert_only(env, reasons, logfile)
        return
    log_line(logfile, {"event": "rollback", "reasons": reasons})
    result = subprocess.run(env["rollback_cmd"], shell=True, capture_output=True, text=True)
    log_line(logfile, {"event": "rollback-command", "exit": result.returncode, "out": (result.stdout + result.stderr)[-400:]})
    if result.returncode == 0:
        Path(env["state"], "armed").unlink(missing_ok=True)
    time.sleep(3)
    status, took = probe(env["gateway"], env["key"], "/v1/embeddings", {"model": env["embed_model"], "input": "ping"})
    log_line(logfile, {"event": "after-rollback", "gateway_status": status, "seconds": round(took, 3)})


def check(env, state, logfile):
    now = time.time()
    window = int(env["window"])
    g_status, g_secs = probe(env["gateway"], env["key"], "/v1/embeddings", {"model": env["embed_model"], "input": "ping"})
    a_status, a_secs = probe(env["alt_url"], env["alt_key"], "/v1/embeddings", {"model": env["standby_embed_model"], "input": "ping"})
    chat = {"model": env["chat_model"], "max_tokens": 1, "messages": [{"role": "user", "content": "ping"}]}
    standby_chat = dict(chat, model=env["standby_chat_model"])
    state["checks"] += 1
    if state["checks"] % 2:
        gc_status, gc_secs = probe(env["gateway"], env["key"], "/v1/chat/completions", chat, timeout=30)
        ac_status, ac_secs = probe(env["alt_url"], env["alt_key"], "/v1/chat/completions", standby_chat, timeout=30)
    else:
        ac_status, ac_secs = probe(env["alt_url"], env["alt_key"], "/v1/chat/completions", standby_chat, timeout=30)
        gc_status, gc_secs = probe(env["gateway"], env["key"], "/v1/chat/completions", chat, timeout=30)
    record = {"event": "check", "gateway_status": g_status, "gateway_s": round(g_secs, 3), "standby_status": a_status, "standby_s": round(a_secs, 3),
              "gateway_chat_status": gc_status, "gateway_chat_s": round(gc_secs, 3), "standby_chat_status": ac_status, "standby_chat_s": round(ac_secs, 3)}
    reasons = []

    if g_status != 200 and a_status == 200:
        state["health_fails"] += 1
        if state["health_fails"] >= 2:
            reasons.append(f"gateway health failed {state['health_fails']} checks in a row")
    elif g_status != 200:
        record["note"] = "standby fails too, so the engine is the problem and a rollback would not help"
        state["health_fails"] = 0
    else:
        state["health_fails"] = 0

    since = max(now - window, state["armed_at"])
    rows = [r for r in read_log(env["log"], since) if r["client"] != env["probe_client"]]
    s = summarise(rows, env["captcha_client"])
    base = state["baseline"]
    record.update({"window_s": int(now - since), **{k: v for k, v in s.items() if v is not None}})
    if s["requests"] >= int(env["min_requests"]):
        rate = s["server_errors"] / s["requests"]
        record["server_error_rate"] = round(rate, 4)
        fresh = sum(1 for r in rows if r["status"] >= 500 and r["ts"] >= state["last_check"])
        record["fresh_server_errors"] = fresh
        state["error_checks"] = state["error_checks"] + 1 if rate > float(env["max_5xx"]) and fresh else 0
        if state["error_checks"] >= int(env["error_checks"]):
            reasons.append(f"5xx rate {rate:.2%} over {int(now - since)}s, with new 5xx in each of {state['error_checks']} checks in a row")
    else:
        state["error_checks"] = 0
    state["last_check"] = now

    if ac_status == 200:
        allowed = ac_secs * float(env["latency_factor"]) + float(env["latency_slack"])
        slow = gc_status != 200 or gc_secs > allowed
        record["gateway_chat_allowed_s"] = round(allowed, 3)
        record["gateway_chat_slow"] = slow
        state["slow_checks"] = state["slow_checks"] + 1 if slow else 0
        if state["slow_checks"] >= int(env["slow_checks"]):
            reasons.append(f"the same one-token chat took {gc_secs:.2f}s through the gateway against {ac_secs:.2f}s through the standby, {state['slow_checks']} checks in a row")
    else:
        state["slow_checks"] = 0

    if s["captcha_n"] >= int(env["min_captcha"]):
        rate = s["captcha_errors"] / s["captcha_n"]
        record["captcha_error_rate"] = round(rate, 4)
        floor = base.get("captcha_error_rate", 0.0)
        if rate > max(2 * floor, floor + float(env["captcha_margin"])):
            reasons.append(f"captcha error rate {rate:.2%} against {floor:.2%} before")

    log_line(logfile, record)
    return reasons


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--env-file")
    p.add_argument("--baseline", action="store_true")
    p.add_argument("--arm", action="store_true")
    p.add_argument("--disarm", action="store_true")
    p.add_argument("--once", action="store_true")
    p.add_argument("--interval", type=int, default=60)
    args = p.parse_args()
    if args.env_file:
        load_env(args.env_file)

    env = {
        "gateway": need("WD_GATEWAY_URL"),
        "key": token(need("WD_KEY_FILE")),
        "alt_url": need("WD_STANDBY_URL"),
        "alt_key": token(need("WD_STANDBY_KEY_FILE")),
        "log": os.path.expanduser(need("WD_ACCESS_LOG")),
        "state": os.path.expanduser(need("WD_STATE_DIR")),
        "rollback_cmd": os.environ.get("WD_ROLLBACK_CMD", ""),
        "restore_hint": os.environ.get("WD_RESTORE_HINT", "stack/scripts/litellm-restore.sh"),
        "ntfy": os.environ.get("NTFY_URL", ""),
        "embed_model": os.environ.get("WD_EMBED_MODEL", "local/embed"),
        "chat_model": os.environ.get("WD_CHAT_MODEL", "local/chat-small"),
        "standby_embed_model": os.environ.get("WD_STANDBY_EMBED_MODEL", os.environ.get("WD_EMBED_MODEL", "local/embed")),
        "standby_chat_model": os.environ.get("WD_STANDBY_CHAT_MODEL", os.environ.get("WD_CHAT_MODEL", "local/chat-small")),
        "probe_client": os.environ.get("WD_PROBE_CLIENT", "watchdog"),
        "captcha_client": os.environ.get("WD_CAPTCHA_CLIENT", "gameplan"),
        "window": os.environ.get("WD_WINDOW_SECONDS", "300"),
        "min_requests": os.environ.get("WD_MIN_REQUESTS", "20"),
        "slow_checks": os.environ.get("WD_SLOW_CHECKS", "3"),
        "min_captcha": os.environ.get("WD_MIN_CAPTCHA", "30"),
        "max_5xx": os.environ.get("WD_MAX_5XX", "0.01"),
        "error_checks": os.environ.get("WD_5XX_CHECKS", "2"),
        "latency_factor": os.environ.get("WD_LATENCY_FACTOR", "2"),
        "latency_slack": os.environ.get("WD_LATENCY_SLACK_SECONDS", "0.5"),
        "captcha_margin": os.environ.get("WD_CAPTCHA_MARGIN", "0.03"),
    }
    Path(env["state"]).mkdir(parents=True, exist_ok=True)
    logfile = os.path.join(env["state"], "watchdog.log")
    armed = Path(env["state"], "armed")

    if args.baseline:
        log_line(logfile, {"event": "baseline", **make_baseline(env)})
        return
    if args.arm:
        armed.write_text(str(time.time()))
        log_line(logfile, {"event": "armed"})
        return
    if args.disarm:
        armed.unlink(missing_ok=True)
        log_line(logfile, {"event": "disarmed"})
        return

    state = {"health_fails": 0, "slow_checks": 0, "error_checks": 0, "last_check": 0.0, "checks": 0, "baseline": {}, "armed_at": 0.0}
    while True:
        started = time.time()
        if armed.exists():
            if not state["armed_at"]:
                state["armed_at"] = float(armed.read_text() or started)
                state["baseline"] = json.loads(Path(env["state"], "baseline.json").read_text())
            reasons = check(env, state, logfile)
            if reasons:
                rollback(env, reasons, logfile)
                state.update(health_fails=0, slow_checks=0, error_checks=0)
                state["armed_at"] = 0.0 if not armed.exists() else state["armed_at"]
        else:
            state["armed_at"] = 0.0
            log_line(logfile, {"event": "standby", "note": "not armed, nothing checked"})
        if args.once:
            return
        time.sleep(max(1, args.interval - (time.time() - started)))


if __name__ == "__main__":
    main()
