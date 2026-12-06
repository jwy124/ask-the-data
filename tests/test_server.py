"""FastAPI 백엔드 테스트 — 파이프라인을 가짜로 바꿔 DB·API 없이 응답 형식과 비용 한도를 확인한다."""
from __future__ import annotations

import pandas as pd
from fastapi.testclient import TestClient

from app import server


def fake_ask(question, version, explain=False):
    df = pd.DataFrame({"grp": ["패치 전", "패치 후"], "completion_pct": [52.0, 64.0]})
    return {"action": "sql", "sql": "SELECT 1", "message": "가정", "error": None, "df": df,
            "interpretation": "올랐어요.", "ungrounded": [], "retrieved": ["M15", "X-없는것"],
            "fixes": [], "usage": {}, "cost_usd": 0.01, "total_sec": 1.0}


def test_ask_shape(monkeypatch):
    monkeypatch.setattr(server.pipeline, "ask", fake_ask)
    monkeypatch.setattr(server, "_spent", 0.0)
    r = TestClient(server.app).post("/ask", json={"question": "완료율", "version": "v4"})
    assert r.status_code == 200
    body = r.json()
    assert body["columns"] == ["grp", "completion_pct"] and body["rows"][1] == ["패치 후", 64.0]
    assert [x["id"] for x in body["retrieved"]] == ["M15"]   # 지식 베이스에 없는 ID는 빠진다


def test_bad_version_and_cost_cap(monkeypatch):
    monkeypatch.setattr(server.pipeline, "ask", fake_ask)
    c = TestClient(server.app)
    assert c.post("/ask", json={"question": "q", "version": "v9"}).status_code == 400
    assert c.post("/ask", json={"question": "", "version": "v4"}).status_code == 422
    monkeypatch.setattr(server, "_spent", server.COST_CAP_USD)
    assert c.post("/ask", json={"question": "q", "version": "v4"}).status_code == 429
