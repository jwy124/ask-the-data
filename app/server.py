"""FastAPI 백엔드 — 파이프라인(app/pipeline.py)을 HTTP API로 감싼다. 화면(ui/app.py)은 이 API만 호출한다.

실행: uv run uvicorn app.server:app --port 8000
- POST /ask      질문 → {action, sql, message, interpretation, columns, rows, ...}
- GET  /health   DB·지식 베이스 상태
- GET  /meta     버전 목록, 모델, 데이터 기간, 남은 비용 한도
- 분석가 검수: POST /reviews (요청), GET /reviews?status=, GET /reviews/counts,
  POST /reviews/{id}/decision (승인·반려 — ATD_REVIEWER_PASSWORD가 있으면 X-Reviewer-Password 헤더 필요)

비용 보호: 서버 전체 누적 비용이 ATD_COST_CAP_USD(기본 $3)를 넘으면 /ask를 429로 거절한다 (프로세스 재시작 시 초기화).
"""
from __future__ import annotations

import os
import threading
from contextlib import asynccontextmanager
from functools import lru_cache

import hmac
from typing import Literal

import pymysql
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from app import config, db, kb, pipeline, reviews

COST_CAP_USD = float(os.environ.get("ATD_COST_CAP_USD", "3"))
REVIEWER_PASSWORD = os.environ.get("ATD_REVIEWER_PASSWORD", "")
VERSION_DESC = {
    "v0": "스키마만",
    "v1": "+ 지표 정의 검색",
    "v3": "+ 오류 자동 수정",
    "v4": "+ 되묻기·거절 규칙",
    "v5": "+ 검수 승인 쿼리 예시",
}

@asynccontextmanager
async def lifespan(_app):
    for v in pipeline.FEATURES:  # 스키마 조회·프롬프트 조립을 첫 질문 전에
        pipeline.system_prompt(v)
    yield


app = FastAPI(title="Ask the Data API", version="1.0", lifespan=lifespan)
_spent = 0.0
_lock = threading.Lock()


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    version: str = "v5"
    explain: bool = True


class ReviewRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    asked: str = Field(min_length=1, max_length=1000)
    version: str
    sql: str = Field(min_length=1, max_length=20000)
    interpretation: str | None = None
    message: str | None = None
    columns: list | None = None
    rows: list | None = None
    metric_ids: list[str] = []
    note: str = Field(default="", max_length=1000)


class Decision(BaseModel):
    status: Literal["approved", "rejected"]
    reviewer_note: str = Field(default="", max_length=1000)
    approved_sql: str | None = Field(default=None, max_length=20000)


def _ops(fn, *args, **kwargs):
    """운영 DB 호출 — 연결 실패는 503, 입력·검증 오류는 400"""
    try:
        return fn(*args, **kwargs)
    except reviews.ReviewError as e:
        raise HTTPException(400, str(e)) from e
    except pymysql.MySQLError as e:
        raise HTTPException(503, f"운영 DB 연결 실패: {e}") from e


@lru_cache(maxsize=1)
def _chunks() -> dict[str, kb.Chunk]:
    return {c.id: c for c in kb.load_chunks()}


def _titles() -> dict[str, str]:
    return {i: c.title for i, c in _chunks().items()}


@app.get("/health")
def health() -> dict:
    try:
        n = int(db.run_select("SELECT COUNT(*) AS n FROM users").n[0])
        return {"ok": True, "users": n, "kb_chunks": len(_titles())}
    except Exception as e:
        raise HTTPException(503, f"DB 연결 실패: {e}") from e


@app.get("/meta")
def meta() -> dict:
    return {"versions": [{"id": v, "desc": VERSION_DESC.get(v, "")} for v in pipeline.FEATURES],
            "default_version": "v5" if "v5" in pipeline.FEATURES else "v4", "model": config.MODEL,
            "reviewer_password_required": bool(REVIEWER_PASSWORD), "today": config.TODAY,
            "data_period": "2026-07-01 ~ 2026-09-28 (사전예약 가입 2026-06)",
            "cost_cap_usd": COST_CAP_USD, "spent_usd": round(_spent, 4)}


@app.post("/ask")
def ask(req: AskRequest) -> dict:
    global _spent
    if req.version not in pipeline.FEATURES:
        raise HTTPException(400, f"알 수 없는 버전: {req.version}")
    if _spent >= COST_CAP_USD:
        raise HTTPException(429, f"데모 비용 한도(${COST_CAP_USD:.2f})에 도달했어요. 관리자에게 문의하세요.")
    try:
        r = pipeline.ask(req.question.strip(), req.version, explain=req.explain)
    except Exception as e:  # API·DB 오류
        raise HTTPException(502, f"처리 중 오류: {type(e).__name__}: {e}") from e
    with _lock:
        _spent += r["cost_usd"]

    df = r["df"]
    rows = [[db.to_jsonable(v) for v in row] for row in df.itertuples(index=False)] if df is not None else None
    return {
        "question": req.question, "version": req.version,
        "action": r["action"], "sql": r["sql"], "message": r["message"], "error": r["error"],
        "interpretation": r["interpretation"], "ungrounded": r["ungrounded"],
        "columns": list(df.columns) if df is not None else None, "rows": rows,
        "truncated": df is not None and len(df) >= config.MAX_ROWS,
        "retrieved": [{"id": i, "title": _chunks()[i].title, "text": _chunks()[i].text}
                      for i in r["retrieved"] if i in _chunks()],
        "fixes": [{"reason": f["reason"], "error": f.get("error")} for f in r["fixes"]],
        "examples": r.get("examples", []),
        "usage": r["usage"], "cost_usd": r["cost_usd"], "total_sec": r["total_sec"],
    }


# ── 분석가 검수 ──────────────────────────────────────────────────────
@app.post("/reviews")
def create_review(req: ReviewRequest) -> dict:
    rid = _ops(reviews.create, req.question, req.asked, req.version, req.sql, req.interpretation, req.message,
               req.columns, req.rows, req.metric_ids, req.note)
    return {"review_id": rid, "status": "pending"}


@app.get("/reviews")
def list_reviews(status: Literal["pending", "approved", "rejected"] | None = None) -> list[dict]:
    return _ops(reviews.list_reviews, status)


@app.get("/reviews/counts")
def review_counts() -> dict:
    return _ops(reviews.counts)


@app.post("/reviews/{review_id}/decision")
def decide_review(review_id: int, d: Decision, x_reviewer_password: str = Header(default="")) -> dict:
    if REVIEWER_PASSWORD and not hmac.compare_digest(x_reviewer_password, REVIEWER_PASSWORD):
        raise HTTPException(401, "검수 권한이 없어요 (분석가 비밀번호 확인)")
    return _ops(reviews.decide, review_id, d.status, d.reviewer_note, d.approved_sql)
