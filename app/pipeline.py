"""질문 → (버전별 프롬프트) → SQL 생성 → 안전 검사 → 실행.

버전마다 시스템 프롬프트에 넣는 맥락만 다르다. 실험 기록(eval/log.md)의 버전과 1:1로 맞춘다.
- v0: 스키마만 (baseline)
"""
from __future__ import annotations

import time
from functools import lru_cache

import pandas as pd

from app import config, db, llm, safety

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
    if version == "v0":
        return V0_TEMPLATE.format(today=config.TODAY, schema=db.schema_text())
    raise ValueError(f"알 수 없는 버전: {version}")


def ask(question: str, version: str = "v0") -> dict:
    """반환: {action, sql, message, df(DataFrame|None), error, usage, cost_usd, llm_sec, total_sec}"""
    t0 = time.perf_counter()
    out = llm.generate(system_prompt(version), question)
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

    r = ask(" ".join(sys.argv[1:]) or "9월 15일 DAU 알려줘")
    print(r["action"], "|", r["message"])
    print(r["sql"])
    print(r["error"] or (r["df"].head(20) if isinstance(r["df"], pd.DataFrame) else ""))
    print(f"${r['cost_usd']:.4f}  {r['total_sec']:.1f}s  {r['usage']}")
