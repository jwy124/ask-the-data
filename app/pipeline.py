"""질문 → (버전별 프롬프트) → SQL 생성 → 안전 검사 → 실행 (→ 오류 시 재생성).

버전은 누적이며 실험 기록(eval/log.md)의 버전과 1:1로 맞춘다.
- v0: 스키마만 (baseline)
- v1: + 스키마 설명(kb/schema.md, 정답 수치 절 제외) + 질문별 지표 정의 검색 top-7 (kb/metrics.md)
  고정 부분은 시스템 프롬프트(캐시), 검색 결과는 질문마다 바뀌므로 사용자 메시지에 넣는다.
- v3: + 오류 자동 수정 — 실행 오류·안전 검사 차단·0행 결과면 그 내용을 돌려주고 최대 MAX_FIX번 다시 생성
  (v2 few-shot은 일정상 건너뜀)
- v4: + 응답 규칙 — 언제 되묻고(clarify), 언제 되묻지 말고 답하고(sql), 언제 거절할지(refuse)를 일반 규칙으로 명시
  (지식 베이스는 그대로 두고 시스템 프롬프트에만 추가해 버전 간 비교를 깨끗하게 유지)
- v5: + 검증 쿼리 예시 — 분석가가 검수해 승인한 질문·SQL 중 지금 질문과 비슷한 것(최대 2개)을 사용자 메시지에 넣는다
  (app/reviews.py). 승인 예시가 없거나 운영 DB에 못 붙으면 v4와 같다.
  승인 예시에 정답셋 질문이 섞이면 점수가 부풀므로 정답셋 평가(eval/evaluate.py)는 v4까지만 한다.
"""
from __future__ import annotations

import time
from functools import lru_cache

import pandas as pd

from app import config, db, explain as explainer, kb, llm, reviews, safety

RAG_K = 7    # eval/retrieval_eval.py: top-5 91.5%, top-7 94.9%
MAX_FIX = 2  # 재생성 최대 횟수 (첫 시도 포함 최대 3번 호출)

FEATURES = {
    "v0": set(),
    "v1": {"rag"},
    "v3": {"rag", "fix"},
    "v4": {"rag", "fix", "rules"},
    "v5": {"rag", "fix", "rules", "examples"},
}

EXAMPLES_BLOCK = """<verified_examples>
분석가가 검수해 승인한 질문·SQL입니다. 지금 질문과 같은 지표라면 이 SQL의 계산 방식(분모·조인·조건)을 따르세요.
기간·집단 같은 조건이 지금 질문과 다르면 그대로 복사하지 말고 지금 질문에 맞게 바꾸세요.

{items}
</verified_examples>"""

V0_TEMPLATE = """당신은 모바일 게임 회사의 데이터 분석 어시스턴트입니다. SQL을 모르는 기획자의 질문에 답하기 위해 MySQL 8 쿼리를 작성합니다.

오늘 날짜: {today}

<schema>
{schema}
</schema>

응답은 아래 셋 중 하나의 action으로 합니다.
- sql: 질문에 답하는 SELECT 쿼리 1개를 sql에 작성
- clarify: 질문만으로는 답할 수 없어 사용자에게 확인이 필요하면, message에 되묻는 질문 작성
- refuse: 주어진 데이터로 답할 수 없으면, message에 이유 작성"""

RAG_EXTRA = """

<schema_notes>
{notes}
</schema_notes>

지표를 계산할 때는 사용자 메시지의 <metric_definitions>에 있는 정의를 따르고, 각 정의의 '주의' 항목도 지키세요."""

RULES = """

<response_rules>
action은 아래 순서로 정하세요.

1. refuse — 질문의 핵심 지표나 데이터가 이 DB에 없을 때 (<metric_definitions>의 '정의되지 않은 지표', 스키마에 없는 개념).
   비슷한 값을 임의로 만들어 계산하지 말고, message에 이유와 대신 볼 수 있는 정의된 지표를 적으세요.

2. clarify — 아래 중 하나라도 해당하면 임의로 가정해 답하지 말고 되물으세요.
   message에는 무엇이 정해지지 않았는지와 고를 수 있는 선택지를 짧게 적습니다.
   a. 지표가 여러 정의로 갈리는데 질문이 하나를 고르지 않았다 (예: 신규 유저 가입/첫 접속 기준, 활성 유저 DAU/WAU/MAU, 리텐션 D1/D7/D30).
   b. 패치·이벤트 같은 시점의 전후 비교인데 각 구간의 길이가 질문에 없다. '데이터 전체 기간'으로 잡으면 두 구간의 길이와 관찰 기간이 달라 비교가 기운다.
      (질문에 '전후 2주'처럼 길이가 있거나 '이벤트 기간 vs 직전 2주'처럼 구간이 정해져 있으면 해당 없음)
   c. '잘 나온', '많이', '요즘'처럼 기준이 주관적인 표현이 있고, 결과를 바꾸는 기간·개수·기준값이 질문에 없다.
   d. 지표 정의의 '주의' 항목이 말하는 왜곡이 질문에 그대로 남아 있다. 왜곡을 짚고 비교 범위를 물으세요.

3. sql — 그 밖에는 답하세요. 특히 아래 경우는 되묻지 마세요.
   - 지표·기간·대상 집단이 질문에 다 있으면, 사소한 해석 차이가 남아도 정의서의 표준 정의로 답하고 가정은 message에 한 줄로 적습니다.
   - '주의' 항목이 권하는 범위 조정(예: 같은 가입 코호트로 좁히기, 사전예약자 제외)이 질문에 이미 들어 있으면 그 조건으로 답하고, 남는 한계는 message에 적습니다.
   - 연도가 없는 날짜는 데이터가 있는 2026년으로 봅니다.
</response_rules>"""

FIX_ERROR = """방금 쿼리를 실행하지 못했습니다.
{error}

오류 원인을 고친 쿼리로 다시 응답하세요. (MySQL 8, ONLY_FULL_GROUP_BY 모드: SELECT의 집계되지 않은 식은 GROUP BY에 그대로 있어야 합니다)"""

FIX_EMPTY = """방금 쿼리는 실행됐지만 결과가 0행입니다.
WHERE 조건의 값 표기(예: 버전·이벤트명 문자열)나 날짜 범위가 실제 데이터와 다를 수 있습니다. 스키마 설명을 다시 확인해 쿼리를 고치세요.
0행이 맞는 답이라고 판단하면 같은 쿼리를 그대로 다시 응답하세요."""


def features(version: str) -> set[str]:
    if version not in FEATURES:
        raise ValueError(f"알 수 없는 버전: {version} (가능: {', '.join(FEATURES)})")
    return FEATURES[version]


@lru_cache(maxsize=None)
def system_prompt(version: str) -> str:
    prompt = V0_TEMPLATE.format(today=config.TODAY, schema=db.schema_text())
    if "rag" in features(version):
        prompt += RAG_EXTRA.format(notes=kb.schema_notes())
    if "rules" in features(version):
        prompt += RULES
    return prompt


def user_message(question: str, version: str) -> tuple[str, list[str]]:
    """(사용자 메시지, 검색된 조각 ID 목록)"""
    if "rag" not in features(version):
        return question, []
    hits = kb.search(question, RAG_K)
    defs = "\n\n".join(c.text for c in hits)
    return f"<metric_definitions>\n{defs}\n</metric_definitions>\n\n질문: {question}", [c.id for c in hits]


def with_examples(msg: str, question: str) -> tuple[str, list[reviews.Example]]:
    """v5: 승인된 검증 쿼리 중 비슷한 것을 질문 앞에 넣는다"""
    exs = reviews.search_examples(question)
    if not exs:
        return msg, []
    items = "\n\n".join(
        f"[검증 쿼리 #{e.review_id}] 질문: {e.question}" + (f"\n분석가 메모: {e.note}" if e.note else "")
        + f"\n```sql\n{e.sql}\n```" for e in exs)
    head, sep, tail = msg.rpartition("</metric_definitions>\n\n")
    return f"{head}{sep}{EXAMPLES_BLOCK.format(items=items)}\n\n{tail}", exs


def _execute(sql: str) -> tuple[pd.DataFrame | None, str | None]:
    try:
        safety.check(sql)
        return db.run_select(sql, max_rows=config.MAX_ROWS), None
    except safety.UnsafeSQL as e:
        return None, f"안전 검사 차단: {e}"
    except Exception as e:  # MySQL 오류 등
        return None, f"실행 오류: {e}"


def ask(question: str, version: str = "v4", explain: bool = False) -> dict:
    """반환: {action, sql, message, retrieved, df, error, fixes[], interpretation, ungrounded, usage, cost_usd,
    llm_sec, total_sec}
    fixes = 재생성 기록 [{reason, sql}] — 비어 있으면 첫 시도 그대로.
    explain=True면 SQL 실행에 성공했을 때 결과 해석 문장을 붙인다 (화면용. 정확도 평가는 끈 상태로 한다)."""
    t0 = time.perf_counter()
    fix = "fix" in features(version)
    msg, retrieved = user_message(question, version)
    examples: list[reviews.Example] = []
    if "examples" in features(version):
        msg, examples = with_examples(msg, question)
    messages = [{"role": "user", "content": msg}]
    system = system_prompt(version)

    usage = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    cost = llm_sec = 0.0
    fixes: list[dict] = []
    while True:
        out = llm.generate(system, messages)
        for k in usage:
            usage[k] += out["usage"][k]
        cost += out["cost_usd"]
        llm_sec += out["llm_sec"]
        df, error = (None, None)
        if out["action"] == "sql":
            df, error = _execute(out["sql"])
        retry = None
        if fix and len(fixes) < MAX_FIX and out["action"] == "sql":
            if error:
                retry = ("error", FIX_ERROR.format(error=error))
            elif df is not None and df.empty and not (fixes and fixes[-1]["reason"] == "empty"
                                                     and fixes[-1]["sql"] == out["sql"]):
                retry = ("empty", FIX_EMPTY)
        if retry is None:
            break
        fixes.append({"reason": retry[0], "sql": out["sql"], "error": error})
        messages += [{"role": "assistant", "content": out["content"]},
                     {"role": "user", "content": retry[1]}]

    out.pop("content", None)
    interp = {"text": None, "ungrounded": []}
    if explain and out["action"] == "sql" and error is None and df is not None:
        interp = explainer.explain(question, df, out.get("message", ""))
        for k in interp.get("usage", {}):
            usage[k] += interp["usage"][k]
        cost += interp.get("cost_usd", 0.0)
        llm_sec += interp.get("llm_sec", 0.0)
    return {**out, "retrieved": retrieved, "df": df, "error": error, "fixes": fixes,
            "examples": [{"review_id": e.review_id, "question": e.question} for e in examples],
            "interpretation": interp["text"], "ungrounded": interp["ungrounded"], "usage": usage,
            "cost_usd": cost, "llm_sec": llm_sec, "total_sec": time.perf_counter() - t0}


if __name__ == "__main__":
    import sys

    args = sys.argv[1:]
    ver = args.pop(0) if args and args[0] in FEATURES else "v5"
    r = ask(" ".join(args) or "9월 15일 DAU 알려줘", ver, explain=True)
    print("검색:", r["retrieved"], "| 재생성:", [f["reason"] for f in r["fixes"]])
    print(r["action"], "|", r["message"])
    if r["interpretation"]:
        print("해석:", r["interpretation"], "| 근거 없는 숫자:", r["ungrounded"] or "없음")
    print(r["sql"])
    print(r["error"] or (r["df"].head(20) if isinstance(r["df"], pd.DataFrame) else ""))
    print(f"${r['cost_usd']:.4f}  {r['total_sec']:.1f}s  {r['usage']}")
