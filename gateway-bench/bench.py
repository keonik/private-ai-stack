import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
NET = "gwbench"
MASTER = "sk-bench-master"
GATEWAY_CPU = "0"
GATEWAYS = {
    "litellm": {"image": "ghcr.io/berriai/litellm:v1.112.9", "port": 4000, "health": "/health/liveliness"},
    "gomodel": {"image": "enterpilot/gomodel:0.2.14", "port": 8080, "health": "/health"},
    "rust": {"image": "gw-rs:bench", "port": 8080, "health": "/health"},
    "blood": {"image": "gw-blood:bench", "port": 8080, "health": "/health"},
}
LATENCY = [("chat", 20), ("stream", 20), ("embed", 20), ("image", 5)]
THROUGHPUT = ["chat", "stream", "image"]
keys = {"direct": "sk-bench"}


def docker(*args, check=True):
    done = subprocess.run(["docker", *args], capture_output=True, text=True)
    if check and done.returncode != 0:
        sys.exit(f"docker {' '.join(args[:3])} failed: {done.stderr[-800:]}")
    return done.stdout.strip()


def load5():
    return os.getloadavg()[1]


deadlines = {"start": None, "stop": None}


def clock_time(text):
    if not text:
        return None
    hour, minute = map(int, text.split(":"))
    now = time.localtime()
    when = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, hour, minute, 0, 0, 0, -1))
    return when if when > time.time() else when + 86400


def wait_quiet(limit="stop"):
    while deadlines[limit] is None or time.time() < deadlines[limit]:
        if load5() < 6:
            return
        print(f"5-minute load {load5():.1f}, waiting", flush=True)
        time.sleep(30)
    sys.exit(f"past the latest {limit} time, stopping")


def run_container(name, image, *options, command=()):
    docker("run", "-d", "--name", f"{NET}-{name}", "--network", NET, "--label", f"{NET}=1", *options, image, *command)


def in_load(*args):
    return docker("exec", f"{NET}-load", *args)


def http(url, key=None, body=None):
    command = ["exec", f"{NET}-client", "curl", "-sS", "-m", "30", "-w", "\n%{http_code}", url, "-H", "Content-Type: application/json"]
    if key:
        command += ["-H", f"Authorization: Bearer {key}"]
    if body is not None:
        command += ["-d", json.dumps(body)]
    done = subprocess.run(["docker", *command], capture_output=True, text=True)
    text, _, status = done.stdout.rpartition("\n")
    return int(status or 0), text


def wait_http(url, seconds=240):
    end = time.time() + seconds
    while time.time() < end:
        if http(url)[0] == 200:
            return
        time.sleep(0.5)
    sys.exit(f"{url} never answered")


def cgroup(name):
    ident = docker("inspect", "-f", "{{.Id}}", f"{NET}-{name}")
    out = docker("exec", f"{NET}-reader", "sh", "-c",
                 f"d=$(find /cg -type d -name '*{ident}*' | head -1); cat $d/cpu.stat $d/memory.current; grep -E '^(anon|inactive_file) ' $d/memory.stat; "
                 "for p in $(cat $d/cgroup.procs); do grep VmRSS /proc/$p/status; done")
    resident = sum(int(line.split()[1]) for line in out.splitlines() if line.startswith("VmRSS:"))
    fields = dict(line.split() for line in out.splitlines() if " " in line and not line.startswith("VmRSS:"))
    current = int(next(line for line in out.splitlines() if line.isdigit()))
    return {"cpu_us": int(fields["usage_usec"]), "mib": (current - int(fields["inactive_file"])) / 2**20, "anon_mib": int(fields["anon"]) / 2**20, "rss_mib": resident / 1024}


def setup():
    teardown()
    docker("network", "create", "--label", f"{NET}=1", NET)
    run_container("postgres", "pgvector/pgvector:pg16", "-e", "POSTGRES_PASSWORD=bench", "-e", "POSTGRES_USER=bench", "-e", "POSTGRES_DB=litellm", "--cpuset-cpus", "6")
    run_container("client", "gw-client:bench")
    run_container("reader", "debian:trixie-slim", "--cgroupns", "host", "-v", "/sys/fs/cgroup:/cg:ro", "--pid", "host", command=("sleep", "infinity"))
    run_container("mock", "gw-tool:bench", "--cpuset-cpus", "2,3", command=("mock", "--latency-ms", "20", "--interval-ms", "5"))
    run_container("mock0", "gw-tool:bench", "--cpuset-cpus", "2,3", command=("mock", "--latency-ms", "0", "--interval-ms", "0"))
    run_container("load", "gw-tool:bench", "--cpuset-cpus", "4,5", "--entrypoint", "sleep", command=("infinity",))
    for _ in range(120):
        if subprocess.run(["docker", "exec", f"{NET}-postgres", "pg_isready", "-h", "127.0.0.1", "-U", "bench"], capture_output=True).returncode == 0:
            break
        time.sleep(1)
    docker("exec", f"{NET}-postgres", "createdb", "-U", "bench", "gomodel")


def start_gateway(name, mock):
    spec = GATEWAYS[name]
    container = f"{NET}-{name}"
    docker("rm", "-f", "-v", container, check=False)
    base = f"http://{NET}-{mock}:9000/v1"
    env = {"OMLX_BASE_URL": base, "QWEN_BASE_URL": base, "ALT_BASE_URL": base, "OMLX_API_KEY": "dummy", "ALT_API_KEY": "dummy", "LITELLM_MASTER_KEY": MASTER}
    options = ["--cpuset-cpus", GATEWAY_CPU]
    command = ()
    if name == "litellm":
        env["DATABASE_URL"] = f"postgresql://bench:bench@{NET}-postgres:5432/litellm"
        env["STORE_MODEL_IN_DB"] = "True"
        options += ["-v", f"{REPO}/stack/litellm/config.yaml:/app/config.yaml:ro"]
        command = ("--config", "/app/config.yaml", "--port", "4000")
    elif name == "gomodel":
        env["GOMODEL_DATABASE_URL"] = f"postgres://bench:bench@{NET}-postgres:5432/gomodel"
        options += ["-v", f"{REPO}/stack/gomodel/config.yaml:/app/config/config.yaml:ro"]
    else:
        env["GATEWAY_MASTER_KEY"] = MASTER
        env["GATEWAY_USAGE_LOG"] = "/tmp/usage.jsonl"
        options += ["-v", f"{HERE}/gateway.json:/gateway.json:ro"]
        command = ("/gateway.json",)
    for key, value in env.items():
        options += ["-e", f"{key}={value}"]
    began = time.time()
    run_container(name, spec["image"], *options, command=command)
    url = f"http://{container}:{spec['port']}"
    wait_http(url + spec["health"])
    return url, time.time() - began


def make_key(name, url):
    if name == "litellm":
        status, text = http(f"{url}/key/generate", MASTER, {"key_alias": f"bench-{time.time_ns()}"})
        field = "key"
    elif name == "gomodel":
        status, text = http(f"{url}/admin/auth-keys", MASTER, {"name": f"bench-{time.time_ns()}", "user_path": "/keys/bench"})
        field = "value"
    else:
        return "sk-bench"
    if status not in (200, 201):
        sys.exit(f"{name} key creation failed with {status}: {text[:300]}")
    return json.loads(text)[field]


def load(url, key, scenario, concurrency, seconds, rate=0):
    out = in_load("/tool", "load", "--url", url, "--key", key, "--scenario", scenario, "--concurrency", str(concurrency), "--seconds", str(seconds), "--rate", str(rate))
    return json.loads(out)


def forwarded(url, key):
    http(f"http://{NET}-mock:9000/__seen")
    bodies = {
        "chat": {"model": "local/chat", "messages": [{"role": "user", "content": "hi"}]},
        "stream": {"model": "local/chat", "stream": True, "messages": [{"role": "user", "content": "hi"}]},
    }
    result = {}
    for label, body in bodies.items():
        status, answer = http(f"{url}/v1/chat/completions", key, body)
        seen = json.loads(http(f"http://{NET}-mock:9000/__seen")[1])
        calls = [s for s in seen if s["path"].endswith("/chat/completions")]
        result[label] = {"status": status, "answer_bytes": len(answer), "upstream_calls": len(calls),
                         "upstream_body": json.loads(calls[-1]["body"]) if calls else None,
                         "upstream_headers": sorted(calls[-1]["headers"]) if calls else None}
    return result


def measure(args):
    results = {"started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "load5_start": load5(), "idle": {}, "forwarded": {}, "latency": [], "throughput": []}
    urls = {"direct": None}
    for name in GATEWAYS:
        url, ready_s = start_gateway(name, "mock")
        keys[name] = make_key(name, url)
        results["forwarded"][name] = forwarded(url, keys[name])
        results["idle"][name] = {"ready_s": ready_s}
        urls[name] = url
        docker("pause", f"{NET}-{name}")
        print(f"{name} up in {ready_s:.1f}s", flush=True)
    time.sleep(5)
    for name in GATEWAYS:
        docker("unpause", f"{NET}-{name}")
        url, ready_s = start_gateway(name, "mock")
        keys[name] = make_key(name, url)
        time.sleep(args.idle)
        results["idle"][name].update(cgroup(name))
        before = cgroup(name)["cpu_us"]
        time.sleep(10)
        results["idle"][name]["cpu_ms_per_s"] = (cgroup(name)["cpu_us"] - before) / 10000
        print(f"{name} idle {results['idle'][name]}", flush=True)
        docker("pause", f"{NET}-{name}")
    order = ["direct", *GATEWAYS]
    for rep in range(args.reps):
        wait_quiet()
        for name in order[rep % len(order):] + order[:rep % len(order)]:
            if name == "direct":
                url = f"http://{NET}-mock:9000"
            else:
                docker("unpause", f"{NET}-{name}")
                url = urls[name]
            load(url, keys[name], "chat", 4, 2)
            for scenario, rate in LATENCY:
                row = load(url, keys[name], scenario, 32, args.latency_seconds, rate)
                extra = {} if name == "direct" else cgroup(name)
                results["latency"].append({"rep": rep, "target": name, "scenario": scenario, "rate": rate, **row, **extra})
            if name != "direct":
                docker("pause", f"{NET}-{name}")
            print(f"rep {rep} latency {name} load5={load5():.1f}", flush=True)
    for name in GATEWAYS:
        docker("unpause", f"{NET}-{name}")
        docker("rm", "-f", "-v", f"{NET}-{name}")
    for name in GATEWAYS:
        urls[name], _ = start_gateway(name, "mock0")
        keys[name] = make_key(name, urls[name])
        docker("pause", f"{NET}-{name}")
    for rep in range(args.reps):
        wait_quiet()
        for name in order[rep % len(order):] + order[:rep % len(order)]:
            if name == "direct":
                url = f"http://{NET}-mock0:9000"
            else:
                docker("unpause", f"{NET}-{name}")
                url = urls[name]
            load(url, keys[name], "chat", 32, 2)
            for scenario in THROUGHPUT:
                before = None if name == "direct" else cgroup(name)
                pg_before = cgroup("postgres")["cpu_us"]
                row = load(url, keys[name], scenario, 32, args.throughput_seconds)
                extra = {}
                if before:
                    after = cgroup(name)
                    extra = {"cpu_us_per_request": (after["cpu_us"] - before["cpu_us"]) / max(1, row["ok"]),
                             "postgres_cpu_us_per_request": (cgroup("postgres")["cpu_us"] - pg_before) / max(1, row["ok"]),
                             "cores_used": (after["cpu_us"] - before["cpu_us"]) / 1e6 / row["seconds"], "mib": after["mib"], "anon_mib": after["anon_mib"], "rss_mib": after["rss_mib"]}
                results["throughput"].append({"rep": rep, "target": name, "scenario": scenario, **row, **extra})
            if name != "direct":
                docker("pause", f"{NET}-{name}")
            print(f"rep {rep} throughput {name} load5={load5():.1f}", flush=True)
    for name in GATEWAYS:
        docker("unpause", f"{NET}-{name}", check=False)
    results["load5_end"] = load5()
    results["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    results["images"] = {name: {"bytes": int(docker("image", "inspect", "-f", "{{.Size}}", spec["image"]))} for name, spec in GATEWAYS.items()}
    Path(args.out).write_text(json.dumps(results, indent=1) + "\n")


def teardown():
    ids = docker("ps", "-aq", "--filter", f"label={NET}=1", check=False).split()
    if ids:
        docker("rm", "-f", "-v", *ids, check=False)
    docker("network", "rm", NET, check=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reps", type=int, default=5)
    parser.add_argument("--idle", type=int, default=45)
    parser.add_argument("--latency-seconds", type=int, default=8)
    parser.add_argument("--throughput-seconds", type=int, default=6)
    parser.add_argument("--start-by", help="HH:MM, give up if the load has not cleared by then")
    parser.add_argument("--stop-by", help="HH:MM, abandon the run at the next pause after this")
    parser.add_argument("--out", default=str(HERE / "results/bench.json"))
    args = parser.parse_args()
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    deadlines.update(start=clock_time(args.start_by), stop=clock_time(args.stop_by))
    wait_quiet("start")
    try:
        setup()
        measure(args)
    finally:
        teardown()
