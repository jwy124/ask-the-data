"""질문 → (버전별 프롬프트) → SQL 생성 → 안전 검사 → 실행.

버전마다 프롬프트에 넣는 맥락만 다르다. 실험 기록(eval/log.md)의 버전과 1:1로 맞춘다.
- v0: 스키마만 (baseline)
- v1: + 스키마 설명(kb/schema.md, 정답 수치 절 제외) + 질문별 지표 정의 검색 top-7 (kb/metrics.md)
  고정 부분은 시스템 프롬프트(캐시), 검색 결과는 질문마다 바뀌므로 사용자 메시지에 넣는다.
"""
from __future__ import annotations

import time
from functools import lru_cache

import pandas as pd

from app import config, db, kb, llm, safety

RAG_K = 7  # eval/retrieval_eval.py: top-5 91.5%, top-7 94.9%

V1_EXTRA = """

<schema_notes>
{notes}
</schema_notes>

지표를 계산할 때는 사용자 메시지의 <metric_definitions>에 있는 정의를 따르고, 각 정의의 '주의' 항목도 지키세요."""

V0_TEMPLATE = """당신은 모바일 게임 회사의 데이터 분석 어시스턴트입니다. SQL을 모르는 기획자의 질문에 답하기 위해 MySQL 8 쿼리를 작성합니다.

오늘 날짜: {today}

<schema>
{schema}
</schema>

응답은 아래 셋 중 하나의 action으로 합니다.
- sql: 질문에 답하는 SELECT 쿼리 1개를 sql에 작성
- clarify: 질문만으로는 답할 수 없어 사용자에게 확인이 필요하면, message에 되묻는 질문 작성
- refuse: 주어진 데이터로 답할 수 없으면, message에 이유 작성"""


@lru_cache(maxsize=None)
def system_prompt(version: str) -> str:
    base = V0_TEMPLATE.format(today=config.TODAY, schema=db.schema_text())
    if version == "v0":
        return base
    if version == "v1":
        return base + V1_EXTRA.format(notes=kb.schema_notes())
    raise ValueError(f"알 수 없는 버전: {version}")


def user_message(question: str, version: str) -> tuple[str, list[str]]:
    """(사용자 메시지, 검색된 조각 ID 목록)"""
    if version == "v0":
        return question, []
    hits = kb.search(question, RAG_K)
    defs = "\n\n".join(c.text for c in hits)
    return f"<metric_definitions>\n{defs}\n</metric_definitions>\n\n질문: {question}", [c.id for c in hits]


def ask(question: str, version: str = "v0") -> dict:
    """반환: {action, sql, message, retrieved, df(DataFrame|None), error, usage, cost_usd, llm_sec, total_sec}"""
    t0 = time.perf_counter()
    msg, retrieved = user_message(question, version)
    out = llm.generate(system_prompt(version), msg)
    out["retrieved"] = retrieved
    out["df"], out["error"] = None, None
    if out["action"] == "sql":
        try:
            safety.check(out["sql"])
            out["df"] = db.run_select(out["sql"], max_rows=config.MAX_ROWS)
        except safety.UnsafeSQL as e:
            out["error"] = f"안전 검사 차단: {e}"
        except Exception as e:  # MySQL 오류 등 — 실행 실패로 기록
            out["error"] = f"실행 오류: {e}"
    out["total_sec"] = time.perf_counter() - t0
    return out


if __name__ == "__main__":
    import sys

    args = sys.argv[1:]
    ver = args.pop(0) if args and args[0] in ("v0", "v1") else "v1"
    r = ask(" ".join(args) or "9월 15일 DAU 알려줘", ver)
    print("검색:", r["retrieved"])
    print(r["action"], "|", r["message"])
    print(r["sql"])
    print(r["error"] or (r["df"].head(20) if isinstance(r["df"], pd.DataFrame) else ""))
    print(f"${r['cost_usd']:.4f}  {r['total_sec']:.1f}s  {r['usage']}")
