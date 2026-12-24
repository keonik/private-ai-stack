import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
failures = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    if not ok:
        failures.append(name)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_port(port):
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            return
        except OSError:
            time.sleep(0.05)
    sys.exit(f"nothing listening on {port}")


def call(port, path, body=None, key="sk-bench", headers=None, method=None):
    data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
    sent = {"Content-Type": "application/json", **(headers or {})}
    if key:
        sent["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=sent, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


def seen(port):
    return json.loads(call(port, "/__seen", key=None)[2])


def chat(model="local/chat", **extra):
    return {"model": model, "messages": [{"role": "user", "content": "hi"}], **extra}


def run(binary, tool):
    procs = []
    tmp = Path(tempfile.mkdtemp())

    def start(command, env=None):
        process = subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL, stderr=(tmp / f"stderr{len(procs)}").open("w"))
        procs.append(process)
        return process

    def mock(*extra):
        port = free_port()
        start([tool, "mock", "--port", str(port), "--latency-ms", "5", "--interval-ms", "20", "--chunks", "5", *extra])
        wait_port(port)
        return port

    def gateway(qwen, alt, omlx):
        port = free_port()
        config = tmp / f"config{port}.json"
        config.write_text((HERE / "gateway.json").read_text().replace('"listen_port": 8080', f'"listen_port": {port}'))
        usage = tmp / f"usage{port}.jsonl"
        env = {"GATEWAY_MASTER_KEY": "sk-master", "GATEWAY_USAGE_LOG": str(usage), "OMLX_API_KEY": "dummy-omlx", "ALT_API_KEY": "dummy-alt",
               "QWEN_BASE_URL": f"http://127.0.0.1:{qwen}/v1", "ALT_BASE_URL": f"http://127.0.0.1:{alt}/v1", "OMLX_BASE_URL": f"http://localhost:{omlx}/v1"}
        process = start([binary, str(config)], env)
        wait_port(port)
        return port, usage, process

    try:
        good, alt, omlx = mock(), mock(), mock()
        port, usage, process = gateway(good, alt, omlx)

        status, _, body = call(port, "/health", key=None)
        check("health needs no key", status == 200 and json.loads(body) == {"status": "ok"}, (status, body))
        status, _, _ = call(port, "/v1/models", key=None)
        check("no key is 401", status == 401, status)
        status, _, _ = call(port, "/v1/models", key="sk-wrong")
        check("wrong key is 401", status == 401, status)
        status, _, body = call(port, "/v1/models")
        ids = [m["id"] for m in json.loads(body)["data"]]
        check("models lists every alias", status == 200 and len(ids) == 19 and "local/chat" in ids, ids)
        status, _, body = call(port, "/v1/models", key="sk-master")
        check("master key works", status == 200, status)

        status, headers, body = call(port, "/v1/chat/completions", chat(), headers={"X-Gateway-Client": "tester"})
        check("chat answers", status == 200 and b'"choices"' in body, (status, body[:200]))
        got = seen(good)[-1]
        check("alias is rewritten to the upstream model", json.loads(got["body"])["model"] == "qwen3.6-35b-a3b", got["body"])
        check("upstream gets the provider key", got["headers"].get("authorization") == "Bearer dummy-omlx", got["headers"])
        check("client tag is not forwarded", "x-gateway-client" not in got["headers"], got["headers"])

        connection = socket.create_connection(("127.0.0.1", port), 5)
        payload = json.dumps(chat(stream=True, stream_options={"include_usage": True})).encode()
        connection.sendall(b"POST /v1/chat/completions HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer sk-bench\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(payload) + payload)
        began, first, data = time.time(), None, b""
        while b"0\r\n\r\n" not in data:
            piece = connection.recv(65536)
            if not piece:
                break
            if b"data:" in piece and first is None:
                first = time.time() - began
            data += piece
        took = time.time() - began
        check("stream is chunked SSE ending in DONE", b"text/event-stream" in data and b"[DONE]" in data and b"chunked" in data.lower(), data[:200])
        check("first event arrives before the stream ends", first is not None and first < took - 0.05, (first, took))
        connection.sendall(b"GET /health HTTP/1.1\r\nHost: x\r\n\r\n")
        check("connection is reused after a stream", b"200 OK" in connection.recv(4096))
        connection.close()

        call(port, "/v1/chat/completions", chat(stream=True))
        check("streams ask upstream for usage", json.loads(seen(good)[-1]["body"]).get("stream_options") == {"include_usage": True})

        sneaky = socket.create_connection(("127.0.0.1", port), 5)
        small = json.dumps(chat()).encode()
        seen(good)
        sneaky.sendall(b"POST /v1/chat/completions HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer sk-bench\r\nContent-Type: application/json\nX-Injected: 1\r\nContent-Length: %d\r\n\r\n" % len(small) + small)
        sneaky.settimeout(5)
        try:
            sneaky.recv(4096)
        except OSError:
            pass
        sneaky.close()
        check("a bare line feed cannot add an upstream header", all("x-injected" not in r["headers"] for r in seen(good)))

        status, _, body = call(port, "/v1/embeddings", {"model": "local/embed", "input": "ping"})
        check("embeddings", status == 200 and len(json.loads(body)["data"][0]["embedding"]) == 768, status)
        status, headers, body = call(port, "/v1/audio/speech", {"model": "local/tts", "input": "hi", "voice": "af_heart"})
        check("speech returns audio bytes", status == 200 and len(body) == 90000, (status, len(body)))
        boundary = "XxBoundaryxX"
        form = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.wav\"\r\nContent-Type: audio/wav\r\n\r\n" + "A" * 3000
                + f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\nlocal/stt\r\n--{boundary}--\r\n").encode()
        status, _, body = call(port, "/v1/audio/transcriptions", form, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        check("transcription (multipart)", status == 200 and b"mock transcript" in body, (status, body))
        got = seen(omlx)
        check("multipart model is rewritten", got and got[-1]["headers"]["content-length"] == str(len(form) - len("local/stt") + len("whisper-turbo")), got[-1]["headers"] if got else got)

        big = chat(messages=[{"role": "user", "content": "x" * 200000}])
        status, _, _ = call(port, "/v1/chat/completions", big)
        check("large body", status == 200, status)
        curl = subprocess.run(["curl", "-sS", "-o", "/dev/null", "-w", "%{http_code}", "-H", "Authorization: Bearer sk-bench", "-H", "Transfer-Encoding: chunked",
                               "-H", "Content-Type: application/json", "--data-binary", json.dumps(chat()), f"http://127.0.0.1:{port}/v1/chat/completions"], capture_output=True, text=True)
        check("chunked request body", curl.stdout == "200", curl.stdout + curl.stderr)

        status, _, _ = call(port, "/v1/chat/completions", chat("nope"))
        check("unknown model is 404", status == 404, status)
        status, _, _ = call(port, "/v1/chat/completions", chat(), key="sk-limited")
        check("model outside the key's list is 400", status == 400, status)
        status, _, _ = call(port, "/v1/chat/completions", {"messages": []})
        check("missing model is 400", status == 400, status)
        status, _, _ = call(port, "/nope")
        check("unknown route is 404", status == 404, status)

        statuses, headers = [], {}
        for _ in range(4):
            status, headers, _ = call(port, "/v1/embeddings", {"model": "local/embed", "input": "ping"}, key="sk-limited")
            statuses.append(status)
        check("rate limit", statuses[-1] == 429 and "retry-after" in {k.lower() for k in headers}, (statuses, headers))

        status, _, body = call(port, "/metrics", key=None)
        check("metrics", status == 200 and b"gateway_requests_total{" in body and b'status_code="200"' in body and b"gateway_request_duration_seconds_bucket" in body, body[:300])
        time.sleep(0.3)
        rows = [json.loads(line) for line in usage.read_text().splitlines()]
        tagged = [r for r in rows if r["client"] == "tester"]
        check("usage row carries key, client and tokens", tagged and tagged[0]["key"] == "bench" and tagged[0]["prompt_tokens"] == 21 and tagged[0]["completion_tokens"] == 20, tagged[:1])
        check("streamed usage is counted", any(r["stream"] and r["completion_tokens"] == 20 for r in rows))

        abort = socket.create_connection(("127.0.0.1", port), 5)
        abort.sendall(b"POST /v1/chat/completions HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer sk-bench\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(payload) + payload)
        abort.recv(100)
        abort.close()
        time.sleep(0.4)
        status, _, _ = call(port, "/v1/chat/completions", chat())
        check("client leaving mid-stream is survived", status == 200 and process.poll() is None, status)

        started = time.time()
        status, _, _ = call(port, "/v1/chat/completions", chat("local/chat-alt"))
        check("alt route answers from alt", status == 200 and len(seen(alt)) == 1, status)

        broken = mock("--status", "503")
        port2, _, _ = gateway(broken, broken, omlx)
        seen(broken)
        status, _, body = call(port2, "/v1/chat/completions", chat())
        check("503 is retried twice then passed on", status == 503 and len(seen(broken)) == 3, (status, body))

        failing_alt = mock("--status", "503")
        port3, _, _ = gateway(good, failing_alt, omlx)
        seen(good)
        results = [call(port3, "/v1/chat/completions", chat("local/chat-alt"))[0] for _ in range(5)]
        check("failover to the main server", results == [200] * 5, results)
        check("alt breaker opens after three failures", len(seen(failing_alt)) == 3)
        _, _, body = call(port3, "/metrics", key=None)
        check("breaker state is exported", b'gateway_circuit_breaker_state{provider="alt"} 2' in body)

        slow = mock("--latency-ms", "8000")
        port4, _, _ = gateway(good, slow, omlx)
        began = time.time()
        status, _, _ = call(port4, "/v1/chat/completions", chat("local/chat-alt"))
        took = time.time() - began
        check("slow alt fails over at 6 s", status == 200 and 5.9 < took < 7.5, (status, took))

        dead = free_port()
        port5, _, _ = gateway(dead, dead, omlx)
        status, _, _ = call(port5, "/v1/chat/completions", chat())
        check("no upstream is 502", status == 502, status)

        burst = subprocess.run([tool, "load", "--url", f"http://127.0.0.1:{port}", "--concurrency", "64", "--seconds", "2", "--scenario", "chat"], capture_output=True, text=True)
        report = json.loads(burst.stdout)
        check("64 concurrent clients", report["failed"] == 0 and report["ok"] > 200, report)
        check("still running", process.poll() is None)
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
    for index in range(len(procs)):
        text = (tmp / f"stderr{index}").read_text()
        if text.strip():
            print(f"stderr of process {index}: {text[-500:]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("gateway")
    parser.add_argument("--tool", default=str(HERE / "tool/target/release/tool"))
    args = parser.parse_args()
    run(os.path.abspath(args.gateway), args.tool)
    print(f"{len(failures)} failed" if failures else "all checks passed")
    sys.exit(1 if failures else 0)
