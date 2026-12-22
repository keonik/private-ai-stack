#!/usr/bin/env python3
import argparse
import base64
import http.client
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

CAPTCHA_PROMPT = "Read the characters in the image. Reply with only the characters."
TOOL = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "Weather for a city",
        "parameters": {
            "type": "object",
            "properties": {"city": {"type": "string"}},
            "required": ["city"],
        },
    },
}


class Target:
    def __init__(self, name, url_env, key_env):
        self.name = name
        self.base = os.environ[url_env].rstrip("/")
        self.key = os.environ[key_env]

    def call(self, path, body, raw=False, stream=False, files=None):
        data = json.dumps(body).encode() if files is None else files[0]
        headers = {"Authorization": f"Bearer {self.key}"}
        headers["Content-Type"] = "application/json" if files is None else files[1]
        req = urllib.request.Request(self.base + path, data=data, headers=headers)
        start = time.perf_counter()
        first = None
        chunks = []
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                status = resp.status
                ctype = resp.headers.get("content-type", "")
                if stream:
                    for line in resp:
                        if first is None and line.startswith(b"data:"):
                            first = time.perf_counter() - start
                        chunks.append(line)
                else:
                    chunks.append(resp.read())
        except urllib.error.HTTPError as e:
            status, ctype = e.code, e.headers.get("content-type", "")
            chunks.append(e.read())
        except (OSError, http.client.HTTPException) as e:
            status, ctype = 0, type(e).__name__
            chunks.append(b"{}")
        total = time.perf_counter() - start
        return {"status": status, "total": total, "ttft": first, "body": b"".join(chunks), "ctype": ctype}


def shape(value):
    if isinstance(value, dict):
        return {k: shape(v) for k, v in sorted(value.items()) if k not in ("id", "created", "system_fingerprint")}
    if isinstance(value, list):
        return [shape(value[0])] if value else []
    return type(value).__name__


def multipart(fields, filename, payload):
    boundary = "replayboundary7d3f"
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: audio/wav\r\n\r\n'.encode()
        + payload
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def sse_summary(body):
    events = [l[5:].strip() for l in body.split(b"\n") if l.startswith(b"data:")]
    done = bool(events) and events[-1] == b"[DONE]"
    usage = None
    deltas = 0
    for e in events:
        if e == b"[DONE]":
            continue
        obj = json.loads(e)
        if obj.get("usage"):
            usage = obj["usage"]
        if obj.get("choices") and obj["choices"][0].get("delta", {}).get("content"):
            deltas += 1
    return {"done": done, "usage": bool(usage), "deltas": deltas > 0}


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * q))]


def compare(name, a, b, a_runs, b_runs, extra):
    print(f"\n{name}  n={len(a_runs)}")
    for t, runs in ((a, a_runs), (b, b_runs)):
        totals = [r["total"] for r in runs]
        statuses = sorted({r["status"] for r in runs})
        line = f"  {t.name:10} status={statuses} p50={statistics.median(totals)*1000:.0f}ms p95={pct(totals, 0.95)*1000:.0f}ms"
        ttfts = [r["ttft"] for r in runs if r["ttft"] is not None]
        if ttfts:
            line += f" ttft_p50={statistics.median(ttfts)*1000:.0f}ms"
        print(line)
    delta = statistics.median([r["total"] for r in b_runs]) - statistics.median([r["total"] for r in a_runs])
    print(f"  overhead   {b.name} minus {a.name} at p50: {delta*1000:+.0f}ms")
    for line in extra:
        print(f"  {line}")


def interleave(a, b, n, make):
    a_runs, b_runs, pairs = [], [], []
    for i in range(n):
        first, second = (a, b) if i % 2 == 0 else (b, a)
        r1 = make(first, i)
        r2 = make(second, i)
        ra, rb = (r1, r2) if first is a else (r2, r1)
        a_runs.append(ra)
        b_runs.append(rb)
        pairs.append((ra, rb))
    return a_runs, b_runs, pairs


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--images", required=True)
    p.add_argument("--captcha", type=int, default=20)
    p.add_argument("--other", type=int, default=5)
    p.add_argument("--chat-model", default="local/chat")
    p.add_argument("--captcha-model", default="qwen3.6-35b-a3b")
    p.add_argument("--pause", type=float, default=1.0)
    p.add_argument("--any-minute", action="store_true")
    args = p.parse_args()
    minute = time.localtime().tm_min
    if not args.any_minute and (minute >= 55 or minute < 10):
        sys.exit("refusing to run between :55 and :10, when the hourly captcha batch is live; pass --any-minute to override")

    a = Target("litellm", "A_URL", "A_KEY")
    b = Target("gomodel", "B_URL", "B_KEY")
    images = sorted(Path(args.images).glob("*/*.png"))[:: max(1, len(list(Path(args.images).glob("*/*.png"))) // args.captcha)][: args.captcha]
    if not images:
        sys.exit("no images")

    def paced(fn):
        def run(t, i):
            time.sleep(args.pause)
            return fn(t, i)

        return run

    def captcha(t, i):
        img = base64.b64encode(images[i].read_bytes()).decode()
        return t.call(
            "/v1/chat/completions",
            {
                "model": args.captcha_model,
                "temperature": 0,
                "max_tokens": 32,
                "messages": [
                    {"role": "system", "content": CAPTCHA_PROMPT},
                    {"role": "user", "content": [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}}]},
                ],
            },
        )

    ar, br, pairs = interleave(a, b, len(images), paced(captcha))
    same = sum(1 for x, y in pairs if x["status"] == y["status"] == 200 and json.loads(x["body"])["choices"][0]["message"]["content"] == json.loads(y["body"])["choices"][0]["message"]["content"])
    shapes = {json.dumps(shape(json.loads(r["body"])), sort_keys=True) for r in ar + br if r["status"] == 200}
    compare("captcha image read", a, b, ar, br, [f"same answer in {same}/{len(pairs)} pairs", f"distinct response shapes across both: {len(shapes)}"])
    for t, runs in ((a, ar), (b, br)):
        usage = [json.loads(r["body"]).get("usage", {}) for r in runs if r["status"] == 200]
        print(f"  {t.name:10} prompt_tokens median={statistics.median([u.get('prompt_tokens', 0) for u in usage]):.0f}")

    def chat(t, i):
        return t.call("/v1/chat/completions", {"model": args.chat_model, "temperature": 0, "max_tokens": 48, "messages": [{"role": "user", "content": "Name three primary colours. /no_think"}]})

    ar, br, pairs = interleave(a, b, args.other, paced(chat))
    compare("chat", a, b, ar, br, [f"response shapes equal: {shape(json.loads(ar[0]['body'])) == shape(json.loads(br[0]['body']))}"])

    def stream(t, i):
        return t.call(
            "/v1/chat/completions",
            {"model": args.chat_model, "stream": True, "stream_options": {"include_usage": True}, "max_tokens": 48, "messages": [{"role": "user", "content": "Count to five. /no_think"}]},
            stream=True,
        )

    ar, br, pairs = interleave(a, b, args.other, paced(stream))
    compare("chat streaming", a, b, ar, br, [f"{t.name}: {sse_summary(runs[0]['body'])}" for t, runs in ((a, ar), (b, br))])

    def tools(t, i):
        return t.call(
            "/v1/chat/completions",
            {"model": args.chat_model, "temperature": 0, "max_tokens": 96, "tools": [TOOL], "tool_choice": "auto", "messages": [{"role": "user", "content": "What is the weather in Oslo? /no_think"}]},
        )

    ar, br, pairs = interleave(a, b, args.other, paced(tools))
    calls = []
    for t, runs in ((a, ar), (b, br)):
        tc = json.loads(runs[0]["body"])["choices"][0]["message"].get("tool_calls") or []
        calls.append(f"{t.name}: tool_calls={[c['function']['name'] for c in tc]}")
    compare("tool call", a, b, ar, br, calls)

    def embed(t, i):
        return t.call("/v1/embeddings", {"model": "local/embed", "input": f"replay sample {i}"})

    ar, br, pairs = interleave(a, b, args.other, paced(embed))
    dims = [len(json.loads(r["body"])["data"][0]["embedding"]) for r in (ar[0], br[0])]
    compare("embeddings", a, b, ar, br, [f"dimensions {dims}"])

    def tts(t, i):
        return t.call("/v1/audio/speech", {"model": "local/tts", "input": "The quick brown fox.", "voice": "af_heart", "response_format": "wav"})

    ar, br, pairs = interleave(a, b, max(2, args.other // 2), paced(tts))
    compare("speech", a, b, ar, br, [f"{t.name}: {runs[0]['ctype']} {len(runs[0]['body'])} bytes" for t, runs in ((a, ar), (b, br))])

    wav = next((r["body"] for r in ar if r["status"] == 200), b"")

    def stt(t, i):
        return t.call("/v1/audio/transcriptions", None, files=multipart({"model": "local/stt"}, "clip.wav", wav))

    ar, br, pairs = interleave(a, b, max(2, args.other // 2), paced(stt))
    compare("transcription", a, b, ar, br, [f"{t.name}: {json.loads(runs[0]['body']).get('text', '')!r}" for t, runs in ((a, ar), (b, br))])


if __name__ == "__main__":
    main()
