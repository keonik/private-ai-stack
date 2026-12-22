#!/usr/bin/env python3
"""The upload endpoints against a stub engine: `python3 api_test.py` inside the image, which has the model.

    docker run --rm -v "$PWD/api_test.py:/app/api_test.py:ro" -v "$PWD/web/tests/fixtures:/fixtures:ro" \
        --entrypoint python <image> api_test.py
"""
import json
import os
import sys

import httpx

os.environ.update(INFER_BASE_URL="http://engine", INFER_API_KEY="test")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

FIXTURE = os.environ.get("FIXTURE", "/fixtures/turn.wav")


def engine(req: httpx.Request) -> httpx.Response:
    if req.url.path == "/audio/transcriptions":
        body = req.read()
        assert b'name="file"' in body and b"RIFF" in body, "the clip is forwarded as a multipart file"
        return httpx.Response(200, json={"text": "Why is the sky blue?",
                                         "segments": [{"text": "Why is the sky", "start": 0, "end": 0.8},
                                                      {"text": "blue?", "start": 0.8, "end": 1.2}]})
    if req.url.path == "/chat/completions" and not json.loads(req.read()).get("stream"):
        return httpx.Response(200, json={"choices": [{"message": {"content": "Paris."}}]})
    if req.url.path == "/chat/completions":
        lines = [{"choices": [{"delta": {"content": "Sunlight scatters off the air. "}}]},
                 {"choices": [{"delta": {"content": "Blue scatters most."}}]}]
        sse = "".join(f"data: {json.dumps(x)}\n\n" for x in lines) + "data: [DONE]\n\n"
        return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})
    if req.url.path == "/audio/speech":
        return httpx.Response(200, content=b"ID3 fake mp3")
    return httpx.Response(404)


def events(r) -> list[dict]:
    return [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]


def main() -> None:
    app._client = httpx.AsyncClient(transport=httpx.MockTransport(engine))
    clip = open(FIXTURE, "rb").read()
    c = TestClient(app.app)

    r = c.post("/api/transcribe", files={"audio": ("clip.wav", clip, "audio/wav")}, data={"seconds": "2.5"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["text"] == "Why is the sky blue?" and d["audio_seconds"] == 2.5, d
    assert d["segments"][1] == {"text": "blue?", "startSecond": 0.8, "endSecond": 1.2}, d["segments"]

    big = b"\0" * (app.MAX_AUDIO_BYTES + 1)
    assert c.post("/api/transcribe", files={"audio": ("big.wav", big, "audio/wav")}).status_code == 413
    assert c.post("/api/transcribe", data={"seconds": "1"}).status_code == 422

    r = c.post("/api/talk", files={"audio": ("clip.wav", clip, "audio/wav")},
               data={"meta": json.dumps({"turn": "smart", "mode": "stream"})})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream"), r.text
    ev = events(r)
    kinds = [e["type"] for e in ev]
    turn = ev[kinds.index("turn")]
    assert turn["available"] and 0 <= turn["probability"] <= 1, f"Smart Turn did not run: {turn}"
    assert ev[kinds.index("heard")]["segments"][0]["text"] == "Why is the sky", ev
    assert [e["text"] for e in ev if e["type"] == "sentence"] == ["Sunlight scatters off the air.", "Blue scatters most."]
    assert kinds.count("audio") == 2 and kinds[-1] == "done", kinds

    r = c.post("/api/talk", data={"meta": json.dumps({"text": "Hello there"})})
    assert [e["text"] for e in events(r) if e["type"] == "heard"] == ["Hello there"], r.text
    assert c.post("/api/talk", data={"meta": "{}"}).status_code == 400

    r = c.post("/api/reply", content=json.dumps({"text": "Capital of France?"}))
    assert r.status_code == 200 and r.json()["text"] == "Paris.", "a JSON body without a Content-Type is still accepted"

    assert c.get("/api/health").json()["ok"]

    samples = [l for l in app.render_metrics().splitlines() if l.startswith("voice_warm_") and not l.startswith("#")]
    assert samples == [], samples
    if hasattr(app, "WARM_INTERVAL_S"):
        assert app.WARM_INTERVAL_S == 0, "the warm-up loop is off unless VOICE_WARM_INTERVAL_S is set"
        for raw, want in (("", 0.0), ("0", 0.0), ("junk", 0.0), ("-5", 0.0), ("240", 240.0)):
            os.environ["VOICE_WARM_INTERVAL_S"] = raw
            assert app._warm_interval() == want, (raw, app._warm_interval())
        del os.environ["VOICE_WARM_INTERVAL_S"]
    if hasattr(app, "listed_mode"):
        for model, want in (({"id": "local/tts", "metadata": {"modes": ["audio_speech"]}}, "audio_speech"),
                            ({"id": "local/stt", "metadata": {"modes": ["audio_transcription"]}}, "audio_transcription"),
                            ({"id": "local/embed", "metadata": {"modes": ["embedding"]}}, "embedding"),
                            ({"id": "local/chat", "metadata": {"modes": ["chat"]}}, None),
                            ({"id": "kokoro-tts"}, "audio_speech"),
                            ({"id": "whisper-turbo", "metadata": None}, "audio_transcription")):
            got = app.listed_mode(model)
            assert got == want, (model, got)
    print(f"voice api: all checks passed (smart turn p={turn['probability']})")


if __name__ == "__main__":
    main()
