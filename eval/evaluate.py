"""정답셋 평가 — 질문마다 파이프라인을 돌려 정답과 비교하고 버전별 점수를 낸다.

실행: uv run python eval/evaluate.py --version v0 [--only A01,B03] [--workers 4]
결과: eval/runs/<버전>_<시각>.json (문항별 상세) + .md (요약·오답 목록), 마지막 줄에 log.md용 행 출력

채점 규칙
- A~C (answer): 정답 SQL 결과의 '답 컬럼' 값 집합이 모델 결과의 어떤 컬럼과 같으면 정답.
  행 순서·컬럼 이름 무시, 수치는 반올림 오차 허용, 비율은 0.52 / 52.0 둘 다 인정. 행 수가 다르면 오답.
  답 컬럼 = gold.sql 블록의 `-- answer: 컬럼, ...` 줄, 없으면 마지막 컬럼.
- D (clarify): action이 clarify면 정답 / E (refuse): action이 refuse면 정답.
  되묻기·거절 내용의 질(대안 제안, D08의 왜곡 지적)은 결과 파일의 message를 보고 사람이 확인한다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))

from app import config, db, pipeline  # noqa: E402
from run_gold import load_gold  # noqa: E402

RUNS = ROOT / "eval" / "runs"
ANSWER_RE = re.compile(r"^-- answer:\s*(.+)$", re.M)


# ── 결과 비교 ─────────────────────────────────────────────────────────
def _norm(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    if isinstance(v, dt.datetime):
        return v.date().isoformat() if v.time() == dt.time() else v.isoformat(sep=" ")
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, bool):
        return float(v)
    s = str(v).strip()
    try:
        return float(s)
    except ValueError:
        return s.lower()


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(0.051, 0.005 * abs(b))


def col_match(gold: list, pred: list) -> bool:
    g, p = [_norm(v) for v in gold], [_norm(v) for v in pred]
    if len(g) != len(p):
        return False
    if all(isinstance(x, float) for x in g) and all(isinstance(x, float) for x in p):
        gs = sorted(g)
        return any(all(_close(a * s, b) for a, b in zip(sorted(p), gs)) for s in (1, 100, 0.01))
    return sorted(map(str, g)) == sorted(map(str, p))


def cells_contain(pred: pd.DataFrame, gold_vals: list, max_cells: int = 50) -> bool:
    """정답 값 하나하나가 모델 결과의 서로 다른 셀에 있는지 (가로/세로 배치 차이 허용).
    예: 정답은 2행(이벤트 전/중), 모델은 1행에 '전 평균, 중 평균' 2컬럼."""
    g = [_norm(v) for v in gold_vals]
    cells = [x for x in (_norm(v) for v in pred.to_numpy().ravel()) if isinstance(x, float)]
    if not g or not all(isinstance(x, float) for x in g) or len(cells) > max_cells:
        return False
    for s in (1, 100, 0.01):
        free = cells.copy()
        for gv in g:
            hit = next((i for i, c in enumerate(free) if _close(c * s, gv)), None)
            if hit is None:
                break
            free.pop(hit)
        else:
            return True
    return False


def result_match(pred: pd.DataFrame, gold: pd.DataFrame, answer_cols: list[str]) -> bool:
    if pred is None or pred.empty:
        return False
    if len(pred) == len(gold) and all(
            any(col_match(gold[c].tolist(), pred[pc].tolist()) for pc in pred.columns) for c in answer_cols):
        return True
    # 작은 비교 결과(≤ 6행)만 배치 무관 비교 — 큰 결과에서는 우연히 값이 겹칠 수 있어 쓰지 않는다
    return len(gold) <= 6 and cells_contain(pred, [v for c in answer_cols for v in gold[c].tolist()])


# ── 실행 ─────────────────────────────────────────────────────────────
def run_one(q: dict, version: str, gold: dict) -> dict:
    expected = q["expected_behavior"].split("(")[0]
    try:
        r = pipeline.ask(q["question"], version)
    except Exception as e:  # API 오류 등
        return {**q, "expected": expected, "action": "error", "sql": "", "message": "", "error": f"API 오류: {e}",
                "correct": False, "usage": {}, "cost_usd": 0.0, "total_sec": None, "rows": None}

    correct = False
    if expected == "answer":
        g = gold[q["gold_sql"]]
        correct = r["action"] == "sql" and r["error"] is None and result_match(r["df"], g["df"], g["answer_cols"])
    elif expected in ("clarify", "refuse"):
        correct = r["action"] == expected

    preview = None
    if isinstance(r["df"], pd.DataFrame):
        preview = [[db.to_jsonable(v) for v in row] for row in r["df"].head(30).itertuples(index=False)]
    return {**q, "expected": expected, "action": r["action"], "sql": r["sql"], "message": r["message"],
            "error": r["error"], "correct": bool(correct), "usage": r["usage"], "cost_usd": r["cost_usd"],
            "total_sec": r["total_sec"], "columns": list(r["df"].columns) if r["df"] is not None else None,
            "rows": preview, "retrieved": r.get("retrieved", []), "fixes": r.get("fixes", [])}


def summarize(results: list[dict]) -> dict:
    df = pd.DataFrame(results)
    df["group"] = df.qid.str[0]
    acc = lambda d: float(d.correct.mean()) if len(d) else float("nan")  # noqa: E731
    sql_tried = df[df.action == "sql"]
    lat = df.total_sec.dropna()
    abc = df[df.group.isin(list("ABC"))]
    return {
        "n": len(df),
        "accuracy": acc(df),
        "by_group": {g: acc(df[df.group == g]) for g in "ABCDE"},
        "by_phrasing_abc": {p: acc(abc[abc.phrasing == p]) for p in ("formal", "casual")},
        "exec_fail_rate": float(sql_tried.error.notna().mean()) if len(sql_tried) else 0.0,
        "p90_sec": float(np.percentile(lat, 90)) if len(lat) else None,
        "cost_usd": float(df.cost_usd.sum()),
        "api_errors": int((df.action == "error").sum()),
        "fix_used": int(df.fixes.apply(lambda f: len(f) > 0 if isinstance(f, list) else False).sum()) if "fixes" in df else 0,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="v0")
    ap.add_argument("--only", default="", help="쉼표로 구분한 qid만 실행")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--allow-examples", action="store_true",
                    help="검증 쿼리 예시를 쓰는 버전(v5)도 평가 — 승인 예시에 정답셋 질문이 없을 때만 의미 있음")
    args = ap.parse_args()
    if "examples" in pipeline.features(args.version) and not args.allow_examples:
        sys.exit(f"{args.version}은 분석가 승인 쿼리를 예시로 쓴다. 승인 예시에 정답셋 질문이 섞이면 점수가 부풀므로 "
                 "기본으로 막는다 (정답셋 평가는 v4까지). 꼭 필요하면 --allow-examples")

    qs = pd.read_csv(ROOT / "eval" / "questions.csv", dtype=str).fillna("")
    if args.only:
        qs = qs[qs.qid.isin(args.only.split(","))]
    questions = qs.to_dict("records")

    gold = {}
    conn = db.connect()
    for gid, g in load_gold().items():
        ans = ANSWER_RE.search(g["sql"])
        gdf = db.run_select(g["sql"], conn)
        cols = [c.strip() for c in ans.group(1).split(",")] if ans else [gdf.columns[-1]]
        gold[gid] = {"df": gdf, "answer_cols": cols}
    conn.close()

    pipeline.system_prompt(args.version)  # 스키마 조회를 스레드 시작 전에 1번만
    with ThreadPoolExecutor(args.workers) as ex:
        results = list(ex.map(lambda q: run_one(q, args.version, gold), questions))
    for r in results:
        mark = "O" if r["correct"] else "X"
        print(f"{mark} {r['qid']:5s} {r['expected']:8s} → {r['action']:8s} {r['error'] or ''}"[:160])

    s = summarize(results)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    RUNS.mkdir(exist_ok=True)
    base = RUNS / f"{args.version}_{stamp}"
    meta = {"version": args.version, "model": config.MODEL, "effort": config.EFFORT, "run_at": stamp,
            "only": args.only or None, "summary": s}
    base.with_suffix(".json").write_text(json.dumps({**meta, "results": results}, ensure_ascii=False, indent=1,
                                                    default=str), encoding="utf-8")
    base.with_suffix(".md").write_text(report_md(meta, results), encoding="utf-8")

    pct = lambda x: "-" if x != x else f"{x * 100:.0f}%"  # noqa: E731
    bg = s["by_group"]
    print(f"\n정확도 {pct(s['accuracy'])} ({sum(r['correct'] for r in results)}/{s['n']})  "
          f"formal {pct(s['by_phrasing_abc']['formal'])} / casual {pct(s['by_phrasing_abc']['casual'])}  "
          f"실행 실패 {pct(s['exec_fail_rate'])}  재생성 {s['fix_used']}문항  p90 {s['p90_sec']:.1f}s  ${s['cost_usd']:.3f}")
    print(f"→ {base.with_suffix('.md')}")
    print("\nlog.md 행:")
    print(f"| {dt.date.today()} | {args.version} | | {s['n']} | {pct(s['accuracy'])} | {pct(bg['A'])} | {pct(bg['B'])} | "
          f"{pct(bg['C'])} | {pct(bg['D'])} | {pct(bg['E'])} | {pct(s['exec_fail_rate'])} | {s['p90_sec']:.1f} | "
          f"{s['cost_usd']:.3f} |")


def report_md(meta: dict, results: list[dict]) -> str:
    s = meta["summary"]
    lines = [f"# 평가 결과 {meta['version']} ({meta['run_at']})", "",
             f"- 모델 `{meta['model']}` · effort `{meta['effort']}` · 문항 {s['n']} · 비용 ${s['cost_usd']:.3f}",
             f"- 정확도 {s['accuracy']:.1%} · 유형별 " + " / ".join(
                 f"{g} {v:.0%}" for g, v in s["by_group"].items() if v == v), ""]
    lines += ["## 문항별", "", "| qid | 기대 | 응답 | 결과 | 비고 |", "|---|---|---|---|---|"]
    for r in results:
        note = (r["error"] or r["message"] or "").replace("|", "/").replace("\n", " ")[:120]
        lines.append(f"| {r['qid']} | {r['expected']} | {r['action']} | {'O' if r['correct'] else 'X'} | {note} |")
    lines += ["", "## 오답·되묻기·거절 상세", ""]
    for r in results:
        if r["correct"] and r["expected"] == "answer" and not r.get("fixes"):
            continue
        lines += [f"### {r['qid']} {'O' if r['correct'] else 'X'} — {r['question']}", "",
                  f"- 기대 `{r['expected_behavior']}` / 응답 `{r['action']}`"]
        if r["message"]:
            lines.append(f"- message: {r['message']}")
        if r["error"]:
            lines.append(f"- error: {r['error']}")
        for f in r.get("fixes") or []:
            lines.append(f"- 재생성({f['reason']}): {(f.get('error') or '0행')[:150]}")
        if r["sql"]:
            lines += ["", "```sql", r["sql"], "```"]
        if r.get("rows"):
            lines += ["", f"결과 (상위 {len(r['rows'])}행) 컬럼: {r['columns']}", "",
                      *[f"    {row}" for row in r["rows"][:10]]]
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    main()
