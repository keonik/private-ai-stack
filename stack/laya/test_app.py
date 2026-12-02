#!/usr/bin/env python3
"""The /decide contract: `python test_app.py` — no test framework needed.

The service is checked against a stand-in agent everywhere. Where laya-mlx is installed (Apple silicon) the
real model is also asked one question per type, which is what pins the shape of `Agent.predict` the service
reads: answers[name] -> {choice, confidence, probabilities}.
"""
import json
import os
import sys
import tempfile

os.environ["LAYA_API_KEY"] = "test-key"
os.environ["LAYA_CALIBRATION"] = os.path.join(tempfile.mkdtemp(), "calibration.json")
with open(os.environ["LAYA_CALIBRATION"], "w") as f:
    json.dump({"temperatures": {"choice:3": 2.0}}, f)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

AUTH = {"Authorization": "Bearer test-key"}
STATE = "My card was charged twice and nobody has replied in three days. I want my money back today."
QUESTIONS = {
    "intent": {"type": "choice", "instructions": "What does the customer want?",
               "criteria": {"refund": "money back", "technical": "a bug or outage", "other": "nothing else fits"}},
    "urgent": {"type": "bool", "instructions": "Does the message communicate time pressure?"},
    "anger": {"type": "score", "instructions": "How angry is the writer?", "criteria": ["calm", "annoyed", "angry"]},
}


class FakeAgent:
    asked: dict = {}

    def predict(self, state, questions):
        self.asked = questions
        if "explode" in state:
            raise ValueError("bad question")
        out = {}
        for name, q in questions.items():
            opts = list(q["criteria"])
            probs = {o: (0.6 if i == 0 else 0.4 / (len(opts) - 1)) for i, o in enumerate(opts)}
            out[name] = {"choice": opts[0], "confidence": 0.6, "probabilities": probs}
        return {"answers": out}


def rejects_bad_requests(c: TestClient) -> None:
    assert c.post("/decide", json={"state": STATE, "questions": QUESTIONS}).status_code == 401
    assert c.post("/decide", json={"state": STATE, "questions": QUESTIONS},
                  headers={"Authorization": "Bearer nope"}).status_code == 401
    assert c.post("/decide", json={"state": " ", "questions": QUESTIONS}, headers=AUTH).status_code == 400
    assert c.post("/decide", json={"state": STATE, "questions": {}}, headers=AUTH).status_code == 400
    assert c.post("/decide", json={"state": "x" * (app.MAX_STATE + 1), "questions": QUESTIONS}, headers=AUTH).status_code == 413
    assert c.post("/decide", json={"questions": QUESTIONS}, headers=AUTH).status_code == 422
    plain = c.post("/decide", content=json.dumps({"state": " ", "questions": QUESTIONS}),
                   headers=AUTH)
    assert plain.status_code == 400, "a JSON body without a Content-Type reaches the handler"
    health = c.get("/health").json()
    assert health["auth"] == "bearer" and health["ok"], health


def with_fake() -> None:
    fake = FakeAgent()
    app._agent, app._calibration = fake, {"choice:3": 2.0}
    with TestClient(app.app) as c:
        rejects_bad_requests(c)
        r = c.post("/decide", json={"state": STATE, "questions": QUESTIONS}, headers=AUTH)
        assert r.status_code == 200, r.text
        a = r.json()["answers"]
        assert fake.asked["urgent"]["type"] == "choice" and set(fake.asked["urgent"]["criteria"]) == {"yes", "no"}
        assert a["urgent"] == {"type": "bool", "choice": "true", "confidence": 0.6,
                               "probabilities": {"true": 0.6, "false": 0.4}, "calibrated": False}, a["urgent"]
        assert a["intent"]["calibrated"] and a["intent"]["choice"] == "refund"
        assert a["intent"]["confidence"] < 0.6, "a temperature above 1 softens the top answer"
        assert abs(sum(a["intent"]["probabilities"].values()) - 1) < 1e-3
        assert a["anger"]["choice"] == "calm" and not a["anger"]["calibrated"], "score:3 has no temperature"

        bad = c.post("/decide", json={"state": "explode", "questions": QUESTIONS}, headers=AUTH)
        assert bad.status_code == 400 and "bad question" in bad.json()["detail"]
        m = c.get("/metrics").text
        assert 'laya_decisions_total{calibrated="true",type="choice"}' in m
        assert 'laya_errors_total{reason="unauthorised"}' in m
    app._agent, app._calibration = None, {}


def with_model() -> None:
    try:
        import laya_mlx  # noqa: F401
    except ImportError:
        if os.environ.get("LAYA_REQUIRE_MODEL"):
            raise
        print("laya: laya-mlx not installed, real-model check skipped")
        return
    app._agent, app._calibration = None, {}
    app.CALIBRATION = app.Path("/nonexistent")
    with TestClient(app.app) as c:
        r = c.post("/decide", json={"state": STATE, "questions": QUESTIONS}, headers=AUTH)
        assert r.status_code == 200, r.text
        a = r.json()["answers"]
        print("laya model answers:", json.dumps(a))
        for name, q in QUESTIONS.items():
            assert a[name]["type"] == q["type"]
            assert abs(sum(a[name]["probabilities"].values()) - 1) < 1e-2, a[name]
            assert 0 < a[name]["confidence"] <= 1
        assert set(a["urgent"]["probabilities"]) == {"true", "false"}
        assert set(a["intent"]["probabilities"]) == set(QUESTIONS["intent"]["criteria"])
        assert set(a["anger"]["probabilities"]) == {"0", "1", "2"}, "score answers are keyed by position"
        assert a["intent"]["choice"] == "refund", a["intent"]


if __name__ == "__main__":
    with_fake()
    with_model()
    print("laya: all checks passed")
