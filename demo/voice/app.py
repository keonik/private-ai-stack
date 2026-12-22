"""Voice demo: speak, get transcribed, get answered, hear the answer — all on one Mac.

The page is public; the inference is not. The browser talks only to this app, and this app holds the
key for the private endpoint. No audio and no transcript is written to disk, and nothing here can reach
the document corpus — this demo exists to show the speech path, not the retrieval one.

    uvicorn app:app --host 0.0.0.0 --port 8080

Environment:
    INFER_BASE_URL   OpenAI-compatible endpoint (required), e.g. https://example.com/v1
    INFER_API_KEY    key for it (required)
    STT_MODEL        default parakeet-tdt-0.6b-v2
    CHAT_MODEL       default qwen3.6-35b-a3b
    TTS_MODEL        default kokoro-tts
    DAILY_BUDGET     total requests served per UTC day before the demo closes (default 2000)
    DEMO_ENABLED     set to 0 to take it down without redeploying
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import time
from collections import defaultdict, deque
from pathlib import Path

import httpx
from fastapi import FastAPI, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

BASE = os.environ.get("INFER_BASE_URL", "").rstrip("/")
KEY = os.environ.get("INFER_API_KEY", "")
STT_MODEL = os.environ.get("STT_MODEL", "parakeet-tdt-0.6b-v2")
CHAT_MODEL = os.environ.get("CHAT_MODEL", "qwen3.6-35b-a3b")

CHAT_FLAGS = [
    (re.compile(r"qwen|nemotron", re.I), {"chat_template_kwargs": {"enable_thinking": False}}),
    (re.compile(r"gpt-oss", re.I), {"reasoning_effort": "low"}),
]

CHAT_KNOWN = {
    "qwen3.6-35b-a3b": ("Qwen3.6 35B MoE", "best answers, ~0.5 s"),
    "qwen3.8-27b-oq4e": ("Qwen3.8 27B dense", "~1.4 s"),
}

STT_PREFERENCE = ["parakeet-tdt-0.6b-v2", "whisper-turbo", "qwen3-asr-1.7b-8bit"]

HIDDEN_MODELS = {m.strip() for m in os.environ.get("DEMO_HIDE_MODELS", "").split(",") if m.strip()}


def pretty(model_id: str) -> str:
    return re.sub(r"[-_]", " ", model_id).replace("mlx", "MLX").strip().title().replace("Mlx", "MLX")


def chat_extra(model_id: str) -> dict:
    extra: dict = {}
    for pattern, flags in CHAT_FLAGS:
        if pattern.search(model_id):
            extra.update(flags)
    return extra


TTS_MODEL = os.environ.get("TTS_MODEL", "kokoro-tts")
DAILY_BUDGET = int(os.environ.get("DAILY_BUDGET", "2000"))
ENABLED = os.environ.get("DEMO_ENABLED", "1") != "0"

MAX_AUDIO_BYTES = 4 * 1024 * 1024
MAX_TEXT = 400
PER_IP = (45, 300)
PASS_LIMIT = (300, 300)

def normalise_code(code: str) -> str:
    """Codes are typed by people: case, spaces and hyphens should not decide whether one works."""
    return re.sub(r"[^a-z0-9]", "", code.lower())


PASSES = {normalise_code(tok): name.strip()
          for name, _, tok in (pair.partition(":") for pair in os.environ.get("DEMO_PASSES", "").split(","))
          if name.strip() and tok.strip()}

VOICE_LANGS = {"a": "American English", "b": "British English", "e": "Spanish",
               "f": "French", "h": "Hindi", "i": "Italian", "p": "Brazilian Portuguese"}
VOICES = [
    "af_alloy", "af_aoede", "af_bella", "af_heart", "af_jessica", "af_kore", "af_nicole", "af_nova",
    "af_river", "af_sarah", "af_sky", "am_adam", "am_echo", "am_eric", "am_fenrir", "am_liam",
    "am_michael", "am_onyx", "am_puck", "am_santa",
    "bf_alice", "bf_emma", "bf_isabella", "bf_lily", "bm_daniel", "bm_fable", "bm_george", "bm_lewis",
    "ef_dora", "em_alex", "em_santa", "ff_siwis",
    "hf_alpha", "hf_beta", "hm_omega", "hm_psi", "if_sara", "im_nicola",
    "pf_dora", "pm_alex", "pm_santa",
]
DEFAULT_VOICE = "af_heart"


SYSTEM_PROMPT = (
    "You are a voice assistant running on a Mac in someone's office. You are being spoken to out "
    "loud and your reply is read aloud, so answer in at most three sentences, plainly, with no "
    "lists and no markdown.\n"
    "Talking is the only thing you can do. You cannot play music, sounds or recordings, set "
    "timers or reminders, send anything, search the web, open files, or control this computer. "
    "Never offer to do any of those, and never say you are about to play something. If someone "
    "asks for a story, a calming exercise or a joke, simply say it yourself, now, in your reply. "
    "If they ask for something you genuinely cannot do, say so in one sentence and offer what you "
    "can.\n"
    "If you are interrupted, the last assistant turn ends where the person cut you off; carry on "
    "from what they said, do not repeat yourself.\n"
    "If asked what you are, say you are an open-weight model running locally.")


def clean_history(raw) -> list[dict]:
    """The client is untrusted: last six turns, roles coerced, each capped."""
    out = []
    for turn in (raw or [])[-6:]:
        role = "assistant" if turn.get("role") == "assistant" else "user"
        content = str(turn.get("content") or "").strip()[:MAX_TEXT]
        if content:
            out.append({"role": role, "content": content})
    return out


def voice_catalogue() -> list[dict]:
    """Grouped for a picker: language from the first letter, gender from the second."""
    out = []
    for v in VOICES:
        lang, gender = VOICE_LANGS.get(v[0], "Other"), "female" if v[1] == "f" else "male"
        out.append({"id": v, "label": v.split("_", 1)[1].title(), "language": lang, "gender": gender})
    return out


def _v(id_: str, label: str, language: str, gender: str) -> dict:
    return {"id": id_, "label": label, "language": language, "gender": gender}


_QWEN = [("vivian", "Vivian", "Chinese", "female"), ("serena", "Serena", "Chinese", "female"),
         ("uncle_fu", "Uncle Fu", "Chinese", "male"), ("eric", "Eric", "Chinese", "male"),
         ("dylan", "Dylan", "Chinese", "male"), ("aiden", "Aiden", "English", "male"),
         ("ono_anna", "Ono Anna", "Japanese", "female"), ("sohee", "Sohee", "Korean", "female")]
_VIBE_LANG = {"en": "English", "in": "Indian English", "de": "German", "fr": "French", "it": "Italian",
              "jp": "Japanese", "kr": "Korean", "nl": "Dutch", "pl": "Polish", "pt": "Portuguese", "sp": "Spanish"}
_VIBE = ["en-Carter_man", "en-Davis_man", "en-Emma_woman", "en-Frank_man", "en-Grace_woman", "en-Mike_man",
         "in-Samuel_man", "de-Spk0_man", "de-Spk1_woman", "fr-Spk0_man", "fr-Spk1_woman", "it-Spk0_woman",
         "it-Spk1_man", "jp-Spk0_man", "jp-Spk1_woman", "kr-Spk0_woman", "kr-Spk1_man", "nl-Spk0_man",
         "nl-Spk1_woman", "pl-Spk0_man", "pl-Spk1_woman", "pt-Spk0_woman", "pt-Spk1_man", "sp-Spk0_woman",
         "sp-Spk1_man"]


def _vibe(v: str) -> dict:
    lang, rest = v.split("-", 1)
    name, gender = rest.rsplit("_", 1)
    label = name if not name.startswith("Spk") else f"Speaker {int(name[3:]) + 1}"
    return _v(v, label, _VIBE_LANG.get(lang, lang), "female" if gender == "woman" else "male")


ENGINE_CATALOGUE = [
    {"id": "kokoro-tts", "label": "Kokoro 82M", "note": "fastest, ~0.15 s a sentence", "default": "af_heart",
     "voices": voice_catalogue()},
    {"id": "pocket-tts", "label": "Pocket TTS · Kyutai", "note": "~0.25 s a sentence", "default": "alba",
     "voices": [_v(n, n.title(), "English", g) for n, g in (
         ("alba", "female"), ("azelma", "female"), ("cosette", "female"), ("eponine", "female"),
         ("fantine", "female"), ("javert", "male"), ("jean", "male"), ("marius", "male"))]},
    {"id": "vibevoice-realtime", "label": "VibeVoice Realtime · Microsoft", "note": "~0.55 s a sentence",
     "default": "en-Emma_woman", "voices": [_vibe(v) for v in _VIBE]},
    {"id": "chatterbox-turbo", "label": "Chatterbox Turbo · Resemble", "note": "expressive, ~0.55 s",
     "default": "default", "voices": [_v("default", "Default", "English", "female")]},
    {"id": "qwen3-tts-1.7b", "label": "Qwen3-TTS 1.7B", "note": "~1 s a sentence", "default": "vivian",
     "voices": [_v(*q) for q in _QWEN if q[0] != "dylan"]},
]
ENGINE_KNOWN = {e["id"]: e for e in ENGINE_CATALOGUE}


class Catalogue:
    """What the engine serves right now, refreshed in the background.

    The demo used to carry its own list of models. It went stale twice in two days — models were retired,
    others arrived, and the picker offered things that 400 while missing things that worked. Now the engine
    decides what exists and this file only says what is known *about* what exists: the flag a family needs,
    a measured note where there is one, and the voices each speech engine has (which no model list carries).

    Aliases are dropped. The gateway answers retired names by routing them to their replacement, so
    `Qwen3.8-27B-4bit` and `qwen3.6-35b-a3b` are the same model; offering both would be a lie.
    """

    def __init__(self) -> None:
        self.chat: list[dict] = []
        self.engines: list[dict] = []
        self.stt = STT_MODEL
        self.checked_at = 0.0
        self.source = "not checked yet"

    @property
    def chat_default(self) -> str:
        ids = [c["id"] for c in self.chat]
        return CHAT_MODEL if CHAT_MODEL in ids else (ids[0] if ids else CHAT_MODEL)

    @property
    def tts_default(self) -> str:
        ids = [e["id"] for e in self.engines]
        return TTS_MODEL if TTS_MODEL in ids else (ids[0] if ids else TTS_MODEL)

    def chat_choice(self, model_id: str | None) -> dict:
        for c in self.chat:
            if c["id"] == model_id:
                return c
        for c in self.chat:
            if c["id"] == self.chat_default:
                return c
        return {"id": self.chat_default, "label": pretty(self.chat_default), "note": "",
                "extra": chat_extra(self.chat_default)}

    def engine(self, engine_id: str | None) -> dict:
        known = ENGINE_KNOWN.get(engine_id or "")
        if known and any(e["id"] == known["id"] for e in self.engines):
            return known
        return ENGINE_KNOWN.get(self.tts_default) or ENGINE_CATALOGUE[0]

    def adopt(self, served: dict[str, str | None], source: str) -> None:
        """`served` maps a model id to its mode: None for chat, else audio_speech / audio_transcription / …"""
        chat, engines = [], []
        for model_id, mode in sorted(served.items()):
            if model_id in HIDDEN_MODELS:
                continue
            if mode in (None, "", "chat", "completion"):
                label, note = CHAT_KNOWN.get(model_id, (pretty(model_id), ""))
                chat.append({"id": model_id, "label": label, "note": note, "extra": chat_extra(model_id)})
            elif mode == "audio_speech" and model_id in ENGINE_KNOWN:
                engines.append(ENGINE_KNOWN[model_id])
        chat.sort(key=lambda c: (c["id"] != CHAT_MODEL, c["id"]))
        engines.sort(key=lambda e: [x["id"] for x in ENGINE_CATALOGUE].index(e["id"]))
        heard = [m for m in STT_PREFERENCE if served.get(m) == "audio_transcription"]
        if chat:
            self.chat = chat
        self.engines = engines
        self.stt = STT_MODEL if served.get(STT_MODEL) == "audio_transcription" else (heard[0] if heard else STT_MODEL)
        self.checked_at, self.source = time.time(), source


CATALOGUE = Catalogue()


LISTED_MODES = ("audio_speech", "audio_transcription", "embedding", "image_generation")


def listed_mode(model: dict) -> str | None:
    for mode in (model.get("metadata") or {}).get("modes") or []:
        if mode in LISTED_MODES:
            return mode
    i = model["id"]
    return ("audio_speech" if i in ENGINE_KNOWN else
            "audio_transcription" if i in STT_PREFERENCE else
            "embedding" if "embed" in i else
            "image_generation" if "image" in i else None)


async def refresh_catalogue() -> None:
    """Ask the endpoint what it serves. LiteLLM's /model/info carries the mode and the model behind each
    name; a plain OpenAI endpoint only lists ids, so fall back to classifying those with what is known."""
    try:
        r = await upstream("GET", "/model/info")
        rows = r.json().get("data") or []
        served: dict[str, str | None] = {}
        for row in rows:
            name = row.get("model_name") or ""
            behind = str((row.get("litellm_params") or {}).get("model") or "").split("/")[-1]
            if not name or (behind and behind != name):
                continue
            served[name] = (row.get("model_info") or {}).get("mode")
        if served:
            CATALOGUE.adopt(served, "/model/info")
            return
    except Exception:  # noqa: BLE001 — not every endpoint has it; /models always works
        pass
    try:
        r = await upstream("GET", "/models")
        data = [m for m in r.json().get("data", []) if m.get("id")]
        served = {m["id"]: listed_mode(m) for m in data}
        CATALOGUE.adopt(served, "/models")
    except Exception as e:  # noqa: BLE001 — keep whatever was discovered before
        CATALOGUE.source = f"last check failed: {e}"


def pick_voice(engine: str | None, voice: str | None) -> tuple[str, str]:
    """A known engine and one of its voices, or a 400 — the engine answers unknown voices with a 500 and a path."""
    eng = CATALOGUE.engine(engine)
    voice = voice or eng["default"]
    if voice not in {v["id"] for v in eng["voices"]}:
        raise HTTPException(400, "That voice is not available.")
    return eng["id"], voice


def speech_body(engine: str, voice: str, text: str, fmt: str) -> dict:
    return {"model": engine, "input": text, "response_format": fmt, "voice": voice}


SMART_TURN_MODEL = os.environ.get("SMART_TURN_MODEL", str(Path(__file__).parent / "smart-turn-v3.2-cpu.onnx"))
INCOMPLETE_HOLD_S = 0.6
_smart_turn = None


def smart_turn():
    global _smart_turn
    if _smart_turn is None:
        try:
            from smart_turn import SmartTurn
            _smart_turn = SmartTurn(SMART_TURN_MODEL)
        except Exception as e:  # noqa: BLE001 — any failure here just means "use pauses"
            _smart_turn = e
    return None if isinstance(_smart_turn, Exception) else _smart_turn


BACKCHANNELS = {"mm", "mmm", "hmm", "hm", "mhm", "mm-hmm", "mmhmm", "uh-huh", "uhhuh", "uh", "um", "ah", "oh",
                "yeah", "yea", "yep", "yup", "yes", "ok", "okay", "right", "sure", "cool", "nice", "wow",
                "gotcha", "true", "exactly", "totally", "i", "see", "got", "it", "alright", "aha"}


def backchannel_verdict(text: str, said: str = "") -> str:
    """What was that sound: the Mac's own voice coming back, "mm-hmm", noise, or someone interrupting?"""
    words = re.findall(r"[a-z]+(?:-[a-z]+)?", text.lower())
    if not words:
        return "ambient"
    mine = set(re.findall(r"[a-z]+(?:-[a-z]+)?", said.lower()))
    if mine and len(words) >= 2:
        overlap = sum(1 for w in words if w in mine) / len(words)
        if overlap >= 0.6:
            return "echo"
    if len(words) <= 3 and all(w in BACKCHANNELS for w in words):
        return "backchannel"
    return "interrupt"


class _Hist:
    def __init__(self, buckets):
        self.buckets, self.series = buckets, {}

    def observe(self, labels: tuple, v: float) -> None:
        counts, total = self.series.setdefault(labels, ([0] * len(self.buckets), [0.0, 0]))
        for i, b in enumerate(self.buckets):
            if v <= b:
                counts[i] += 1
        total[0] += v
        total[1] += 1


LATENCY_BUCKETS = (0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 2.5, 3, 4, 6, 10)
METRIC_HISTS = {
    "voice_answer_heard_seconds": (_Hist(LATENCY_BUCKETS), ("reply", "engine", "turn"),
                                   "From the end of your speech to the first word of the answer"),
    "voice_first_sound_seconds": (_Hist(LATENCY_BUCKETS), ("turn", "fillers"),
                                  "From the end of your speech to the first sound, filler or answer"),
    "voice_stage_seconds": (_Hist(LATENCY_BUCKETS), ("stage",), "Pipeline stages, from the end-of-turn decision"),
    "voice_smart_turn_probability": (_Hist((0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 1)), (),
                                     "Smart Turn's probability that a pause ended the turn"),
    "voice_smart_turn_inference_seconds": (_Hist((0.01, 0.02, 0.04, 0.06, 0.08, 0.1, 0.15, 0.25, 0.5)), (),
                                           "Smart Turn model time on this app's CPU"),
}
METRIC_GAUGES: dict[str, tuple[dict, tuple, str]] = {
    "voice_warm_ok": ({}, ("stage",), "1 if the last warm-up of this stage worked, 0 if it failed"),
    "voice_warm_success_age_seconds": ({}, ("stage",), "Seconds since this stage last answered"),
}
METRIC_COUNTS: dict[str, tuple[dict, tuple, str]] = {
    "voice_turns_total": ({}, ("outcome", "reply", "engine", "turn", "barge"), "Turns by how they ended"),
    "voice_backchannel_total": ({}, ("verdict",), "Sounds made over the reply, by verdict"),
    "voice_smart_turn_total": ({}, ("verdict",), "Smart Turn decisions"),
    "voice_rate_limited_total": ({}, ("tier",), "Requests refused by the demo's own limits"),
    "voice_warm_failures_total": ({}, ("stage",), "Warm-up round trips that failed"),
}
_warm_last: dict[str, float] = {}


def warm_result(stage: str, ok: bool) -> None:
    METRIC_GAUGES["voice_warm_ok"][0][(stage,)] = 1 if ok else 0
    if ok:
        _warm_last[stage] = time.time()
    else:
        count("voice_warm_failures_total", stage)


def count(name: str, *labels: str) -> None:
    series = METRIC_COUNTS[name][0]
    series[labels] = series.get(labels, 0) + 1


def observe(name: str, value: float, *labels: str) -> None:
    METRIC_HISTS[name][0].observe(labels, value)


def _lbl(names, values, extra: str = "") -> str:
    parts = [f'{n}="{v}"' for n, v in zip(names, values)] + ([extra] if extra else [])
    return "{" + ",".join(parts) + "}" if parts else ""


def render_metrics() -> str:
    out = []
    for stage, at in _warm_last.items():
        METRIC_GAUGES["voice_warm_success_age_seconds"][0][(stage,)] = round(time.time() - at, 1)
    for name, (series, names, help_) in METRIC_GAUGES.items():
        out += [f"# HELP {name} {help_}", f"# TYPE {name} gauge"]
        out += [f"{name}{_lbl(names, labels)} {v}" for labels, v in sorted(series.items())]
    for name, (series, names, help_) in METRIC_COUNTS.items():
        out += [f"# HELP {name} {help_}", f"# TYPE {name} counter"]
        out += [f"{name}{_lbl(names, labels)} {v}" for labels, v in sorted(series.items())]
    for name, (h, names, help_) in METRIC_HISTS.items():
        out += [f"# HELP {name} {help_}", f"# TYPE {name} histogram"]
        for labels, (counts, (total, n)) in sorted(h.series.items()):
            out += [f"{name}_bucket{_lbl(names, labels, f'le="{b}"')} {c}" for b, c in zip(h.buckets, counts)]
            out += [f"{name}_bucket{_lbl(names, labels, 'le="+Inf"')} {n}",
                    f"{name}_sum{_lbl(names, labels)} {total}", f"{name}_count{_lbl(names, labels)} {n}"]
    out += ["# TYPE voice_requests_served_today gauge", f"voice_requests_served_today {_day[1]}"]
    return "\n".join(out) + "\n"


_hits: dict[str, deque] = defaultdict(deque)
_day = ["", 0]

app = FastAPI(title="voice demo", docs_url=None, redoc_url=None,
              strict_content_type=False)
STATIC = Path(__file__).parent / "static"


def pass_holder(request: Request) -> str | None:
    """The name behind a valid tester pass, compared in constant time so a token cannot be guessed by timing."""
    import hmac
    offered = normalise_code(request.headers.get("x-demo-pass", ""))
    if not offered:
        return None
    for token, name in PASSES.items():
        if hmac.compare_digest(offered.encode(), token.encode()):
            return name
    return None


CODE_TRIES = (12, 600)
_code_tries: dict[str, deque] = defaultdict(deque)


def count_wrong_code(request: Request) -> None:
    ip = (request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for", "").split(",")[0]
          or (request.client.host if request.client else "?")).strip()
    tries, (limit, window) = _code_tries[ip], CODE_TRIES
    now = time.time()
    while tries and now - tries[0] > window:
        tries.popleft()
    tries.append(now)
    if len(tries) > limit:
        raise HTTPException(429, "Too many wrong codes. Try again in a few minutes.")


def guard(request: Request, cost: int = 1) -> None:
    """Cheap protection for a public page pointed at someone's GPU. `cost` is how many requests this counts as."""
    if not ENABLED:
        raise HTTPException(503, "The demo is switched off right now.")
    if not BASE or not KEY:
        raise HTTPException(500, "The demo is not configured with an inference endpoint.")
    holder = pass_holder(request)
    today = time.strftime("%Y-%m-%d", time.gmtime())
    if _day[0] != today:
        _day[0], _day[1] = today, 0
    if _day[1] >= DAILY_BUDGET and not holder:
        count("voice_rate_limited_total", "daily")
        raise HTTPException(429, "The demo has used its budget for today. It resets at midnight UTC.")
    _day[1] += cost

    ip = (request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for", "").split(",")[0]
          or (request.client.host if request.client else "?")).strip()
    bucket, (limit, window) = (f"pass:{holder}", PASS_LIMIT) if holder else (ip, PER_IP)
    now = time.time()
    q = _hits[bucket]
    while q and now - q[0] > window:
        q.popleft()
    if len(q) + cost > limit:
        count("voice_rate_limited_total", "pass" if holder else "anonymous")
        raise HTTPException(429, "That is a lot of requests. Give it a minute.")
    q.extend([now] * cost)


_client: httpx.AsyncClient | None = None


def client() -> httpx.AsyncClient:
    """One long-lived connection pool to the endpoint.

    A fresh client per call paid a TLS handshake through the tunnel every time: measured 0.52 s median for
    one sentence of speech that way, against 0.20 s on a kept-alive connection. Most of a voice turn's
    budget was being spent saying hello.
    """
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=120, headers={"Authorization": f"Bearer {KEY}",
                                                          "User-Agent": "voice-demo/1.0"},
                                    limits=httpx.Limits(max_keepalive_connections=16, keepalive_expiry=300))
    return _client


async def upstream(method: str, path: str, **kw) -> httpx.Response:
    r = await client().request(method, f"{BASE}{path}", **kw)
    if r.status_code >= 400:
        raise HTTPException(502, f"The inference endpoint returned {r.status_code}.")
    return r


def _warm_interval() -> float:
    try:
        return max(0.0, float(os.environ.get("VOICE_WARM_INTERVAL_S", "0")))
    except ValueError:
        return 0.0


WARM_INTERVAL_S = _warm_interval()


@app.on_event("startup")
async def warm_forever() -> None:
    """Optionally keep the three models resident. Off unless `VOICE_WARM_INTERVAL_S` is a positive number.

    oMLX pools models and evicts the least recently used, so the first visitor after a quiet spell pays
    the load: measured 3.65 s to synthesise a five-second clip cold against 1.19 s warm, and 4.09 s to
    transcribe it against 0.49 s. The owner accepts that cost (about 3-4 s on the first request after
    idle): a warm-up every few minutes defeats oMLX's 15-minute idle unload and holds Kokoro and
    Parakeet in memory forever. So the default is no warm-up and no `voice_warm_*` series at all.
    With an interval set, one cheap round trip per interval keeps all three hot; the TTS warm-up produces
    the audio that warms transcription, so it costs one synthesis rather than a stored fixture.
    The catalogue is still refreshed every few minutes either way: that only lists models, it loads none.
    """
    import asyncio

    async def catalogue_loop() -> None:
        while True:
            await asyncio.sleep(240)
            if BASE and KEY and ENABLED:
                try:
                    await refresh_catalogue()
                except Exception:  # noqa: BLE001 — the last catalogue stands
                    pass

    async def loop() -> None:
        while True:
            if BASE and KEY and ENABLED:
                try:
                    await refresh_catalogue()
                except Exception:  # noqa: BLE001 — the last catalogue stands
                    pass
                clip = b""
                try:
                    if not CATALOGUE.engines:
                        raise LookupError("no speech engine served")
                    tts = CATALOGUE.engine(None)
                    r = await upstream("POST", "/audio/speech",
                                       json={"model": tts["id"], "input": "ready", "voice": tts["default"],
                                             "response_format": "wav"})
                    clip = r.content
                    warm_result("speech", True)
                except Exception:  # noqa: BLE001
                    warm_result("speech", False)
                if clip:
                    try:
                        await upstream("POST", "/audio/transcriptions",
                                       files={"file": ("warm.wav", clip, "audio/wav")},
                                       data={"model": CATALOGUE.stt})
                        warm_result("transcription", True)
                    except Exception:  # noqa: BLE001
                        warm_result("transcription", False)
                try:
                    await upstream("POST", "/chat/completions",
                                   json={"model": CATALOGUE.chat_default, "max_tokens": 1,
                                         "messages": [{"role": "user", "content": "hi"}]})
                    warm_result("answering", True)
                except Exception:  # noqa: BLE001
                    warm_result("answering", False)
            await asyncio.sleep(WARM_INTERVAL_S)

    asyncio.create_task(refresh_catalogue())
    asyncio.create_task(loop() if WARM_INTERVAL_S > 0 else catalogue_loop())
    asyncio.create_task(asyncio.to_thread(smart_turn))


if (STATIC / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/vite.svg", include_in_schema=False)
def favicon() -> Response:
    f = STATIC / "vite.svg"
    return FileResponse(f) if f.exists() else Response(status_code=404)


@app.get("/api/health")
def health() -> JSONResponse:
    return JSONResponse({"ok": True, "enabled": ENABLED, "configured": bool(BASE and KEY),
                         "served_today": _day[1], "budget": DAILY_BUDGET, "smart_turn": smart_turn() is not None,
                         "models": {"stt": CATALOGUE.stt, "chat": CATALOGUE.chat_default,
                                    "tts": CATALOGUE.tts_default},
                         "catalogue": {"chat": [c["id"] for c in CATALOGUE.chat],
                                       "speech": [e["id"] for e in CATALOGUE.engines],
                                       "from": CATALOGUE.source,
                                       "checked": round(time.time() - CATALOGUE.checked_at) if CATALOGUE.checked_at else None}})


PREVIEW_TEXT = "This is how I sound."
_previews: dict[tuple[str, str], bytes] = {}


@app.get("/api/preview")
async def preview(request: Request, voice: str = Query(...), engine: str = Query("kokoro-tts")) -> Response:
    """The same sentence in every voice, synthesised once and then served from memory.

    Previews were most of the traffic that tripped the rate limit — 27 of 44 speech requests in one
    tester's session — while costing the GPU the same work every time for a sentence that never changes.
    A cached preview is not rate-limited: it touches nothing but this process's memory.
    """
    engine, voice = pick_voice(engine, voice)
    if (engine, voice) not in _previews:
        guard(request)
        r = await upstream("POST", "/audio/speech", json=speech_body(engine, voice, PREVIEW_TEXT, "mp3"))
        _previews[(engine, voice)] = r.content
    return Response(_previews[(engine, voice)], media_type="audio/mpeg",
                    headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/whoami")
def whoami(request: Request) -> JSONResponse:
    """Which tier this browser is on. Sending a code that is not recognised counts as a wrong guess."""
    holder = pass_holder(request)
    if holder is None and request.headers.get("x-demo-pass"):
        count_wrong_code(request)
    limit, window = PASS_LIMIT if holder else PER_IP
    return JSONResponse({"pass": holder, "limit": limit, "window_seconds": window,
                         "codes": bool(PASSES)})


@app.get("/api/models")
def models() -> JSONResponse:
    return JSONResponse({"default": CATALOGUE.chat_default,
                         "models": [{k: c[k] for k in ("id", "label", "note")} for c in CATALOGUE.chat]})


@app.get("/api/voices")
def voices(engine: str = Query("")) -> JSONResponse:
    eng = CATALOGUE.engine(engine)
    return JSONResponse({"engine": eng["id"], "default": eng["default"], "voices": eng["voices"]})


@app.get("/api/engines")
def engines() -> JSONResponse:
    return JSONResponse({"default": CATALOGUE.tts_default,
                         "engines": [{k: e[k] for k in ("id", "label", "note", "default")} for e in CATALOGUE.engines]})


@app.post("/api/transcribe")
async def transcribe(request: Request, audio: UploadFile, seconds: float = Form(0.0)) -> JSONResponse:
    guard(request)
    blob = await audio.read()
    if len(blob) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "That clip is too long for the demo. Keep it under about two minutes.")
    t0 = time.time()
    r = await upstream("POST", "/audio/transcriptions",
                       files={"file": ("clip.wav", blob, "audio/wav")},
                       data={"model": CATALOGUE.stt})
    took = time.time() - t0
    d = r.json()
    text = (d.get("text") or "").strip()
    segments = [{"text": (seg.get("text") or "").strip(),
                 "startSecond": float(seg.get("start") or 0.0),
                 "endSecond": float(seg.get("end") or 0.0)}
                for seg in (d.get("segments") or []) if (seg.get("text") or "").strip()]
    return JSONResponse({"text": text, "segments": segments, "seconds": round(took, 2),
                         "audio_seconds": round(seconds, 2),
                         "realtime": round(seconds / took, 1) if took > 0 and seconds else None,
                         "model": CATALOGUE.stt})


@app.post("/api/reply")
async def reply(request: Request, payload: dict) -> JSONResponse:
    guard(request)
    text = (payload.get("text") or "").strip()[:MAX_TEXT]
    if not text:
        raise HTTPException(400, "Nothing to answer.")
    history = clean_history(payload.get("history"))
    choice = CATALOGUE.chat_choice(payload.get("model"))
    t0 = time.time()
    r = await upstream("POST", "/chat/completions", json={
        "model": choice["id"], "max_tokens": 220, "temperature": 0.4, **choice["extra"],
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            *history,
            {"role": "user", "content": text}]})
    took = time.time() - t0
    msg = (r.json()["choices"][0]["message"].get("content") or "").strip()
    if not msg:
        raise HTTPException(502, "That model spent its budget thinking and said nothing. Try another one.")
    return JSONResponse({"text": msg, "seconds": round(took, 2), "model": choice["id"]})


@app.post("/api/speak")
async def speak(request: Request, payload: dict) -> Response:
    guard(request)
    text = (payload.get("text") or "").strip()[:MAX_TEXT]
    if not text:
        raise HTTPException(400, "Nothing to say.")
    voice = payload.get("voice") or DEFAULT_VOICE
    if voice not in VOICES:
        raise HTTPException(400, "That voice is not available.")
    t0 = time.time()
    r = await upstream("POST", "/audio/speech", json={"model": CATALOGUE.tts_default, "input": text,
                                                      "voice": voice, "response_format": "wav"})
    return Response(r.content, media_type="audio/wav",
                    headers={"X-Synthesis-Seconds": str(round(time.time() - t0, 2))})


FILLERS = ["Hmm, let me think.", "Okay, so.", "Right.", "Good question.", "Let's see."]
_fillers: dict[tuple[str, str, int], bytes] = {}


@app.get("/api/fillers")
def fillers() -> JSONResponse:
    return JSONResponse({"fillers": FILLERS})


@app.get("/api/filler")
async def filler(request: Request, voice: str = Query(...), i: int = Query(0),
                 engine: str = Query("kokoro-tts")) -> Response:
    if not 0 <= i < len(FILLERS):
        raise HTTPException(400, "No such filler.")
    engine, voice = pick_voice(engine, voice)
    if (engine, voice, i) not in _fillers:
        guard(request)
        r = await upstream("POST", "/audio/speech", json=speech_body(engine, voice, FILLERS[i], "mp3"))
        _fillers[(engine, voice, i)] = r.content
    return Response(_fillers[(engine, voice, i)], media_type="audio/mpeg",
                    headers={"Cache-Control": "public, max-age=86400"})


@app.post("/api/backchannel")
async def backchannel(request: Request, audio: UploadFile, said: str = Form("")) -> JSONResponse:
    """Was that sound, made while the Mac was talking, an interruption, its own echo, or just "mm-hmm"?"""
    guard(request)
    said = said[:2000]
    blob = await audio.read()
    if len(blob) > MAX_AUDIO_BYTES // 8:
        return JSONResponse({"verdict": "interrupt", "text": "", "reason": "long"})
    t0 = time.time()
    r = await upstream("POST", "/audio/transcriptions", files={"file": ("clip.wav", blob, "audio/wav")},
                       data={"model": CATALOGUE.stt})
    text = (r.json().get("text") or "").strip()
    verdict = backchannel_verdict(text, said)
    count("voice_backchannel_total", verdict)
    return JSONResponse({"verdict": verdict, "text": text, "seconds": round(time.time() - t0, 3)})


ENUMS = {"reply": {"eager", "stream", "whole"}, "turn": {"smart", "pause"}, "barge": {"smart", "instant", "off"},
         "fillers": {"off", "tone", "words"},
         "outcome": {"done", "interrupted", "continued", "reopened", "ignored", "timeout", "error"},
         "engine": {e["id"] for e in ENGINE_CATALOGUE}}
_metric_posts: dict[str, deque] = defaultdict(deque)


@app.post("/api/lab-metrics")
async def lab_metrics(request: Request, payload: dict) -> Response:
    """The page reports how each turn went. Numbers and enums only; anything else is dropped."""
    ip = (request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for", "").split(",")[0]
          or (request.client.host if request.client else "?")).strip()
    q, now = _metric_posts[ip], time.time()
    while q and now - q[0] > 300:
        q.popleft()
    if len(q) >= 200:
        return Response(status_code=204)
    q.append(now)

    def enum(k: str) -> str:
        v = str(payload.get(k) or "")
        return v if v in ENUMS[k] else "other"

    def secs(k: str) -> float | None:
        try:
            v = float(payload.get(k))
        except (TypeError, ValueError):
            return None
        return v if 0 <= v <= 60 else None

    outcome, reply, engine, turn = enum("outcome"), enum("reply"), enum("engine"), enum("turn")
    count("voice_turns_total", outcome, reply, engine, turn, enum("barge"))
    silence = secs("silence") or 0.0
    answer, filler = secs("firstSound"), secs("filler")
    if answer is not None:
        observe("voice_answer_heard_seconds", answer + silence, reply, engine, turn)
    first = min(x for x in (answer, filler, 99.0) if x is not None)
    if first < 99:
        observe("voice_first_sound_seconds", first + silence, turn, enum("fillers"))
    for stage, key in (("heard", "heard"), ("first_words", "firstWords")):
        if (v := secs(key)) is not None:
            observe("voice_stage_seconds", v, stage)
    return Response(status_code=204)


@app.get("/metrics", include_in_schema=False)
def metrics(request: Request) -> Response:
    """Prometheus. Answered directly on the machine; through a proxy only with METRICS_TOKEN as a bearer."""
    import hmac
    token = os.environ.get("METRICS_TOKEN", "")
    proxied = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for")
    offered = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if proxied and not (token and hmac.compare_digest(offered.encode(), token.encode())):
        raise HTTPException(404)
    return Response(render_metrics(), media_type="text/plain; version=0.0.4")



SENTENCE_END = re.compile(r'([.!?]["\')\]]?)\s+')
MIN_CHUNK = 14
EAGER_MIN = 24
LONG_CHUNK = 160


def take_sentences(buf: str, final: bool = False, eager: bool = False) -> tuple[list[str], str]:
    """Pull finished sentences off the front of `buf`. `eager` lets the very first chunk end at a comma, so
    the voice can start on a clause while the rest of the sentence is still being written."""
    out = []
    while True:
        if eager and not out and ", " in buf[EAGER_MIN:]:
            cut = buf.index(", ", EAGER_MIN) + 1
            out.append(buf[:cut].strip())
            buf = buf[cut:].lstrip()
            eager = False
            continue
        m = next((m for m in SENTENCE_END.finditer(buf)
                  if m.end(1) >= MIN_CHUNK and m.end() < len(buf) and not buf[m.end()].islower()), None)
        if m:
            out.append(buf[:m.end(1)].strip())
            buf = buf[m.end():]
            continue
        if len(buf) > LONG_CHUNK and ", " in buf[40:LONG_CHUNK]:
            cut = buf.rindex(", ", 40, LONG_CHUNK) + 1
            out.append(buf[:cut].strip())
            buf = buf[cut:].lstrip()
            continue
        break
    if final and buf.strip():
        out.append(buf.strip())
        buf = ""
    return out, buf


def speakable(text: str) -> str:
    """The prompt says no markdown; the model does not always listen, and Kokoro reads asterisks aloud."""
    return re.sub(r"[*_#`]+", "", text).strip()


def sse(kind: str, **data) -> bytes:
    return f"data: {json.dumps({'type': kind, **data})}\n\n".encode()


@app.post("/api/talk")
async def talk(request: Request, meta: str = Form("{}"), audio: UploadFile | None = None):
    from fastapi.responses import StreamingResponse

    guard(request, cost=1)
    blob = await audio.read() if audio is not None else b""
    if len(blob) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "That clip is too long for the demo. Keep it under about two minutes.")
    try:
        opts = json.loads(meta)
    except ValueError:
        opts = {}
    typed = str(opts.get("text") or "").strip()[:MAX_TEXT]
    if not blob and not typed:
        raise HTTPException(400, "Nothing to answer.")
    engine, voice = pick_voice(opts.get("engine"), opts.get("voice"))
    choice = CATALOGUE.chat_choice(opts.get("model"))
    mode = {"whole": "whole", "eager": "eager"}.get(opts.get("mode"), "stream")
    history = clean_history(opts.get("history"))
    carry = str(opts.get("carry") or "").strip()[:MAX_TEXT]
    seconds = float(opts.get("seconds") or 0)
    use_smart = opts.get("turn") == "smart"
    async def events():
        t0 = time.time()
        since = lambda: round(time.time() - t0, 3)
        http = client()
        tasks: list[asyncio.Task] = []
        try:
            stt_task = None
            if blob:
                stt_task = asyncio.create_task(http.post(f"{BASE}/audio/transcriptions", data={"model": CATALOGUE.stt},
                                                         files={"file": ("clip.wav", blob, "audio/wav")}))
                tasks.append(stt_task)
            if blob and use_smart:
                st = smart_turn()
                if st is None:
                    yield sse("turn", complete=True, probability=None, ms=0, available=False)
                else:
                    try:
                        from smart_turn import pcm16_wav
                        verdict = await asyncio.to_thread(st.predict, pcm16_wav(blob))
                    except Exception:  # noqa: BLE001 — a clip the model cannot read is answered, not dropped
                        verdict = {"complete": True, "probability": None, "ms": 0}
                    yield sse("turn", **verdict, available=True, at=since())
                    count("voice_smart_turn_total", "complete" if verdict["complete"] else "incomplete")
                    if verdict["probability"] is not None:
                        observe("voice_smart_turn_probability", verdict["probability"])
                        observe("voice_smart_turn_inference_seconds", verdict["ms"] / 1000)
                    if not verdict["complete"]:
                        await asyncio.sleep(INCOMPLETE_HOLD_S)
            try:
                guard(request, cost=2)
            except HTTPException as e:
                yield sse("error", detail=e.detail)
                return
            yield sse("proceed", at=since())
            if stt_task is None:
                heard, segments = typed, []
                yield sse("heard", text=heard, segments=[], at=since(), realtime=None, model="typed", typed=True)
            else:
                r = await stt_task
                if r.status_code >= 400:
                    yield sse("error", detail=f"Transcription failed ({r.status_code}).")
                    return
                d = r.json()
                heard = (d.get("text") or "").strip()
                segments = [{"text": (g.get("text") or "").strip(), "startSecond": float(g.get("start") or 0),
                             "endSecond": float(g.get("end") or 0)}
                            for g in (d.get("segments") or []) if (g.get("text") or "").strip()]
                stt = since()
                yield sse("heard", text=heard, segments=segments, at=stt,
                          realtime=round(seconds / stt, 1) if seconds and stt else None, model=CATALOGUE.stt)
            if not heard:
                yield sse("done", at=since())
                return
            question = f"{carry} {heard}".strip()[:MAX_TEXT]

            out: asyncio.Queue = asyncio.Queue()
            spoken: asyncio.Queue = asyncio.Queue()

            last: list[asyncio.Task | None] = [None]

            async def synth(text: str, before: asyncio.Task | None) -> tuple[bytes, float]:
                if before is not None:
                    await asyncio.gather(before, return_exceptions=True)
                s0 = time.time()
                rr = await http.post(f"{BASE}/audio/speech", json=speech_body(engine, voice, speakable(text), "mp3"))
                rr.raise_for_status()
                return rr.content, round(time.time() - s0, 3)

            async def write() -> None:
                """Read the model's stream, hand each finished sentence to speech straight away."""
                buf, full, n = "", "", 0
                body = {"model": choice["id"], "max_tokens": 220, "temperature": 0.4, "stream": True,
                        **choice["extra"],
                        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *history,
                                     {"role": "user", "content": question}]}
                try:
                    async with http.stream("POST", f"{BASE}/chat/completions", json=body) as resp:
                        if resp.status_code >= 400:
                            await out.put(sse("error", detail=f"The model returned {resp.status_code}."))
                            return
                        first = True
                        async for line in resp.aiter_lines():
                            if not line.startswith("data:") or line.strip() == "data: [DONE]":
                                continue
                            try:
                                delta = (json.loads(line[5:])["choices"] or [{}])[0].get("delta") or {}
                            except (ValueError, KeyError, IndexError):
                                continue
                            piece = delta.get("content") or ""
                            if not piece:
                                continue
                            if first:
                                await out.put(sse("first_token", at=since()))
                                first = False
                            buf += piece
                            full += piece
                            if mode != "whole":
                                ready, buf = take_sentences(buf, eager=mode == "eager" and n == 0)
                                for sentence in ready:
                                    await out.put(sse("sentence", i=n, text=sentence, at=since()))
                                    last[0] = asyncio.create_task(synth(sentence, last[0]))
                                    tasks.append(last[0])
                                    await spoken.put((n, sentence, last[0]))
                                    n += 1
                    if mode != "whole":
                        ready, _ = take_sentences(buf, final=True)
                    else:
                        ready = [full.strip()] if full.strip() else []
                    for sentence in ready:
                        await out.put(sse("sentence", i=n, text=sentence, at=since()))
                        last[0] = asyncio.create_task(synth(sentence, last[0]))
                        tasks.append(last[0])
                        await spoken.put((n, sentence, last[0]))
                        n += 1
                    if not full.strip():
                        await out.put(sse("error", detail="That model spent its budget thinking and said nothing."))
                    await out.put(sse("written", text=full.strip(), at=since(), model=choice["id"]))
                finally:
                    await spoken.put(None)

            async def say() -> None:
                """Emit the audio strictly in order, however the syntheses finish."""
                try:
                    while (item := await spoken.get()) is not None:
                        i, sentence, task = item
                        try:
                            wav, took = await task
                        except Exception:
                            await out.put(sse("error", detail="Speech synthesis failed for one sentence."))
                            continue
                        await out.put(sse("audio", i=i, mp3=base64.b64encode(wav).decode(), synth=took,
                                          at=since()))
                finally:
                    await out.put(None)

            tasks += [asyncio.create_task(write()), asyncio.create_task(say())]
            while (event := await out.get()) is not None:
                yield event
            yield sse("done", at=since(), mode=mode, engine=engine)
        finally:
            for t in tasks:
                t.cancel()

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
