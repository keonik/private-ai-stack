#!/usr/bin/env python3
"""The service end to end with a fake embedder: `python test_app.py` — no test framework needed."""
import asyncio
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(tempfile.mkdtemp(prefix="rag-ingest-test-"))
os.environ.update(INBOX_DIR=str(ROOT / "inbox"), INDEX_DIR=str(ROOT / "index"), AUDIT_LOG=str(ROOT / "audit.jsonl"),
                  ACL_FILE=str(ROOT / "acl.json"), LITELLM_BASE_URL="http://127.0.0.1:9")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app  # noqa: E402
import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

DIM = 32


async def fake_embed(texts: list[str]) -> list[list[float]]:
    out = []
    for t in texts:
        v = [0.0] * DIM
        for w in app._tok(t):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
        out.append(v)
    return out


real_embed, app._embed_raw = app._embed_raw, fake_embed


def check_one_input_per_request() -> None:
    sent = []

    async def post(self, url, *, headers, json):
        sent.append(json["input"])
        return httpx.Response(200, json={"data": [{"embedding": [float(len(sent))]}]}, request=httpx.Request("POST", url))

    original, httpx.AsyncClient.post = httpx.AsyncClient.post, post
    try:
        vectors = asyncio.run(real_embed(["a", "b b", "c c c"]))
    finally:
        httpx.AsyncClient.post = original
    assert sent == ["a", "b b", "c c c"], "padded batches give wrong vectors, so each text is its own request"
    assert vectors == [[1.0], [2.0], [3.0]], vectors


def pdf(pages: list[str]) -> bytes:
    """A minimal text PDF, one page per string."""
    n = len(pages)
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            f"<< /Type /Pages /Kids [{' '.join(f'{4 + 2 * i} 0 R' for i in range(n))}] /Count {n} >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, text in enumerate(pages):
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
                    f"/Contents {5 + 2 * i} 0 R >>")
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream.decode()}\nendstream")
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def wait_for_chunks(c: TestClient, n: int) -> int:
    deadline = time.time() + 30
    while (got := c.get("/health").json()["chunks"]) != n and time.time() < deadline:
        time.sleep(0.5)
    return got


def main() -> None:
    check_one_input_per_request()
    inbox = ROOT / "inbox"
    (inbox / "lease.pdf").write_bytes(pdf(["Rent is due on the first of each month",
                                           "Either party may terminate with thirty days notice"]))
    (inbox / "INV-1042 invoice.txt").write_text("Invoice for consulting services, net 45 payment terms.")
    (inbox / "lease.pdf.meta.json").write_text(json.dumps({"source": "lease.pdf", "fields": {"kind": "Lease"}}))

    with TestClient(app.app) as c:
        r = c.post("/ingest").json()
        assert r["files_indexed"] == 2 and r["chunks_indexed"] == 3, r
        assert c.post("/ingest").json()["files_skipped"] == 2, "unchanged files are skipped"
        assert c.get("/health").json()["chunks"] == 3

        hits = c.get("/search", params={"q": "terminate notice days", "k": 3}).json()["hits"]
        assert hits[0]["source"] == "lease.pdf" and hits[0]["page"] == 2, hits
        assert "thirty days notice" in hits[0]["text"]
        assert hits[0]["fields"] == {"kind": "Lease"}

        hits = c.get("/search", params={"q": "what does INV-1042 say", "k": 1}).json()["hits"]
        assert hits[0]["source"] == "INV-1042 invoice.txt", "identifier in a filename outranks everything"

        only = c.get("/search", params={"q": "payment terms", "filter": json.dumps({"kind": "lease"})}).json()["hits"]
        assert only and {h["source"] for h in only} == {"lease.pdf"}, only
        assert c.get("/search", params={"q": "x", "filter": "[1]"}).status_code == 400
        assert c.get("/search", params={"q": "x", "mode": "nope"}).status_code == 422

        q = c.post("/query", json={"question": "When is rent due?", "k": 2, "answer": False}).json()
        assert q["answer"] is None and q["citations"][0]["page"] == 1, q
        assert c.post("/query", json={"k": 2}).status_code == 422
        plain = c.post("/query", content=json.dumps({"question": "rent", "answer": False}))
        assert plain.status_code == 200, "a JSON body without a Content-Type is still accepted"

        assert c.get("/documents", params={"filter": json.dumps({"kind": "lease"})}).json()["matched"] == 1
        assert "kind" in c.get("/fields").json()["fields"]

        (ROOT / "acl.json").write_text(json.dumps({"default": ["inv-*"]}))
        scoped = c.get("/search", params={"q": "rent terminate invoice", "k": 5}, headers={"X-User-Groups": "x"}).json()["hits"]
        assert {h["source"] for h in scoped} == {"INV-1042 invoice.txt"}, scoped
        (ROOT / "acl.json").unlink()

        (inbox / "late.txt").write_text("Late arrivals are picked up by the watcher without a manual ingest.")
        assert wait_for_chunks(c, 4) == 4, "watcher did not ingest the new file"

        (inbox / "late.txt").unlink()
        (inbox / "INV-1042 invoice.txt").unlink()
        wait_for_chunks(c, 2)
        c.post("/ingest")
        assert c.get("/health").json()["chunks"] == 2, "removed files leave the index"

        m = c.get("/metrics")
        assert m.headers["content-type"].startswith("text/plain")
        assert 'rag_requests_total{endpoint="/search",status="200"}' in m.text
        assert "rag_chunks 2.0" in m.text
    print("rag-ingest: all checks passed")


if __name__ == "__main__":
    main()
