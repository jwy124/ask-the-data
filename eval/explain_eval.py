"""해석 문장 평가 — 평가 실행 결과(eval/runs/<버전>_<시각>.json)의 SQL을 다시 실행해(DB, 무료) 해석 문장을 만들고,
문장 속 숫자가 결과 표에 근거하는지 자동 점검한다. SQL 생성은 다시 하지 않으므로 해석 호출 비용만 든다.

실행: uv run python eval/explain_eval.py eval/runs/v4_20261202_193313.json
결과: 같은 이름의 _explain.md (문항별 해석 문장 — 사람이 읽고 확인)
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import config, db, explain  # noqa: E402


def perturb_check(res: list[dict], factor: float = 1.07) -> tuple[int, int, list]:
    """점검기 자체 검증 — 실제 해석 문장의 숫자(31 초과)를 하나씩 factor배로 조작해 잡아내는 비율"""
    total = caught = 0
    missed = []
    for r in res:
        t = r["interpretation"]
        for m in explain._NUM.finditer(t):
            dec = m.group(2) or ""
            v = float(m.group(1).replace(",", "") + ("." + dec if dec else ""))
            if v <= 31 or explain._CODE.search(t[max(0, m.start() - 3):m.end()]):
                continue
            fake = t[:m.start()] + f"{v * factor:,.{len(dec)}f}" + (m.group(3) or "") + t[m.end():]
            total += 1
            if explain.ungrounded_numbers(fake, r["df"], r["question"]):
                caught += 1
            else:
                missed.append((r["qid"], m.group(0).strip()))
    return caught, total, missed


def main() -> None:
    src = Path(sys.argv[1])
    run = json.loads(src.read_text(encoding="utf-8"))
    items = [r for r in run["results"] if r["action"] == "sql" and not r["error"]]

    def one(r):
        df = db.run_select(r["sql"], max_rows=config.MAX_ROWS)
        e = explain.explain(r["question"], df, r.get("message", ""))
        return {**r, "df": df, "interpretation": e["text"], "ungrounded": e["ungrounded"],
                "explain_cost": e["cost_usd"], "explain_sec": e["llm_sec"]}

    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, items))

    flagged = [r for r in res if r["ungrounded"]]
    secs = sorted(r["explain_sec"] for r in res)
    cost = sum(r["explain_cost"] for r in res)
    caught, total, missed = perturb_check(res)
    summary = (f"해석 {len(res)}문항 · 근거 없는 숫자가 걸린 문장 {len(flagged)}개 "
               f"({len(flagged) / len(res):.0%}) · 해석 호출 p90 {secs[int(0.9 * (len(secs) - 1))]:.1f}초 · ${cost:.3f}")
    check = f"점검기 검증: 문장 속 숫자를 7% 조작한 {total}건 중 {caught}건 탐지 ({caught / total:.0%})"
    lines = [f"# 해석 문장 평가 — {src.name}", "", f"- {summary}", f"- {check}"
             + (f" · 놓친 것 {', '.join(f'{q} {n}' for q, n in missed)}" if missed else ""),
             "- 자동 점검은 휴리스틱: 표의 값, 두 숫자 셀의 차이·비율, 질문 속 숫자, 31 이하 정수만 근거로 인정"
             " (허용 오차 = 적힌 자릿수의 반올림 오차)", "",
             "| qid | 정답 | 해석 문장 | 근거 없는 숫자 |", "|---|---|---|---|"]
    for r in res:
        lines.append(f"| {r['qid']} | {'O' if r['correct'] else 'X'} | {r['interpretation'].replace('|', '/')} | "
                     f"{', '.join(f'{n:g}' for n in r['ungrounded']) or '-'} |")
    out = src.with_name(src.stem + "_explain.md")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(summary)
    print(check, "| 놓친 것:", missed or "없음")
    for r in flagged:
        print(f"  {r['qid']}: {r['ungrounded']} — {r['interpretation']}")
    print("→", out)


if __name__ == "__main__":
    main()
