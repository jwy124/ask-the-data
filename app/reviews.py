"""분석가 검수 요청·승인 쿼리 저장소 (운영 DB atd_ops.review_requests, 쓰기 계정 atd_app).

- 기획자: 답변에 대해 검수 요청(create)
- 분석가: 대기 목록 확인(list_reviews) → 승인/반려(decide). 승인 전에 SQL을 안전 검사하고 SELECT 전용 계정으로 실행해 본다.
- 승인된 쿼리 = 검증된 예시 쿼리. v5 파이프라인이 비슷한 질문에 예시로 넣는다(search_examples).
"""
from __future__ import annotations

import datetime as dt
import json
import os
from dataclasses import dataclass

import pymysql
import pymysql.cursors

from app import config, db, kb, safety

OPS_DB = dict(
    host=config.DB["host"], port=config.DB["port"],
    user=os.environ.get("MYSQL_APP_USER", "atd_app"),
    password=os.environ.get("MYSQL_APP_PASSWORD", ""),
    database=os.environ.get("MYSQL_OPS_DB", "atd_ops"),
)
EXAMPLE_K = 2
EXAMPLE_MIN_OVERLAP = 0.35   # 질문 토큰 중 예시 질문과 겹치는 비율이 이 이상일 때만 예시로 쓴다


class ReviewError(ValueError):
    pass


@dataclass(frozen=True)
class Example:
    review_id: int
    question: str
    sql: str
    note: str


def _conn() -> pymysql.connections.Connection:
    return pymysql.connect(**OPS_DB, charset="utf8mb4", autocommit=True, cursorclass=pymysql.cursors.DictCursor)


def _clean(row: dict) -> dict:
    out = {}
    for k, v in row.items():
        if isinstance(v, dt.datetime):
            v = v.isoformat(sep=" ", timespec="seconds")
        elif k == "result_json" and isinstance(v, str):
            v = json.loads(v)
        out[k] = v
    return out


def create(question: str, asked: str, version: str, sql: str, interpretation: str | None, assumptions: str | None,
           columns: list | None, rows: list | None, metric_ids: list[str], note: str = "") -> int:
    if not sql.strip():
        raise ReviewError("SQL이 없는 답변은 검수 요청할 수 없어요")
    preview = json.dumps({"columns": columns or [], "rows": (rows or [])[:20]}, ensure_ascii=False, default=str)
    with _conn() as c, c.cursor() as cur:
        cur.execute(
            "INSERT INTO review_requests (question, asked, version, sql_text, interpretation, assumptions, result_json,"
            " metric_ids, requester_note) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (question, asked, version, sql, interpretation, assumptions, preview, ",".join(metric_ids)[:200], note))
        return cur.lastrowid


def list_reviews(status: str | None = None, limit: int = 100) -> list[dict]:
    q, args = "SELECT * FROM review_requests", []
    if status:
        q, args = q + " WHERE status = %s", [status]
    with _conn() as c, c.cursor() as cur:
        cur.execute(q + " ORDER BY review_id DESC LIMIT %s", (*args, limit))
        return [_clean(r) for r in cur.fetchall()]


def counts() -> dict[str, int]:
    with _conn() as c, c.cursor() as cur:
        cur.execute("SELECT status, COUNT(*) AS n FROM review_requests GROUP BY status")
        got = {r["status"]: r["n"] for r in cur.fetchall()}
    return {s: got.get(s, 0) for s in ("pending", "approved", "rejected")}


def decide(review_id: int, status: str, reviewer_note: str = "", approved_sql: str | None = None) -> dict:
    """승인이면 SQL(고친 SQL 우선)을 안전 검사 + 실제 실행해 본 뒤 저장한다. 반환: 갱신된 행 + 승인 SQL 실행 미리보기"""
    if status not in ("approved", "rejected"):
        raise ReviewError("status는 approved 또는 rejected")
    with _conn() as c, c.cursor() as cur:
        cur.execute("SELECT * FROM review_requests WHERE review_id = %s", (review_id,))
        row = cur.fetchone()
    if not row:
        raise ReviewError(f"검수 요청 #{review_id}이 없어요")
    if row["status"] != "pending":
        raise ReviewError(f"#{review_id}은 이미 처리됐어요 ({row['status']})")

    preview = None
    sql = (approved_sql or row["sql_text"]).strip().rstrip(";")
    if status == "approved":
        try:
            safety.check(sql)
            df = db.run_select(sql, max_rows=20)
        except safety.UnsafeSQL as e:
            raise ReviewError(f"안전 검사 실패: {e}") from e
        except Exception as e:
            raise ReviewError(f"SQL 실행 실패: {e}") from e
        preview = {"columns": list(df.columns), "rows": [[db.to_jsonable(v) for v in r] for r in df.itertuples(index=False)]}

    with _conn() as c, c.cursor() as cur:
        cur.execute("UPDATE review_requests SET status = %s, approved_sql = %s, reviewer_note = %s, reviewed_at = NOW()"
                    " WHERE review_id = %s AND status = 'pending'",
                    (status, sql if status == "approved" else None, reviewer_note, review_id))
        if cur.rowcount != 1:
            raise ReviewError(f"#{review_id}이 동시에 처리됐어요. 새로고침해 주세요")
        cur.execute("SELECT * FROM review_requests WHERE review_id = %s", (review_id,))
        updated = _clean(cur.fetchone())
    return {**updated, "approved_preview": preview}


# ── 검증 예시 검색 (v5) ───────────────────────────────────────────────
def approved_examples() -> list[Example]:
    with _conn() as c, c.cursor() as cur:
        cur.execute("SELECT review_id, asked, approved_sql, reviewer_note FROM review_requests "
                    "WHERE status = 'approved' ORDER BY review_id")
        return [Example(r["review_id"], r["asked"], r["approved_sql"], r["reviewer_note"] or "") for r in cur.fetchall()]


def overlap(query: str, example_question: str) -> float:
    q = set(kb.tokens(query))
    return len(q & set(kb.tokens(example_question))) / len(q) if q else 0.0


def search_examples(question: str, examples: list[Example] | None = None, k: int = EXAMPLE_K) -> list[Example]:
    """질문과 토큰이 충분히 겹치는 승인 예시 top-k. 운영 DB에 못 붙으면 빈 목록 (예시 없이 v4처럼 동작)"""
    if examples is None:
        try:
            examples = approved_examples()
        except pymysql.MySQLError:
            return []
    scored = sorted(((overlap(question, e.question), e) for e in examples), key=lambda t: -t[0])
    return [e for s, e in scored[:k] if s >= EXAMPLE_MIN_OVERLAP]
