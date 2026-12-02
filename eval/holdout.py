"""과적합 점검 — v4 규칙을 만들 때 보지 않은 새 질문(eval/holdout.csv)으로 응답 유형(sql/clarify/refuse)만 확인한다.

v4 규칙은 v3 정답셋 오답(C06·D06·D07)을 보고 만들었으므로, 정답셋 점수만으로는 일반화를 말할 수 없다.
여기서는 수치 정답은 채점하지 않고 '답해야 할 때 답하고, 되물어야 할 때 되묻는지'만 본다.

실행: uv run python eval/holdout.py --version v3 v4
결과: eval/runs/holdout_<버전>_<시각>.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import pipeline  # noqa: E402


def run(version: str, qs: list[dict], workers: int) -> list[dict]:
    pipeline.system_prompt(version)

    def one(q):
        r = pipeline.ask(q["question"], version)
        return {**q, "action": r["action"], "message": r["message"], "sql": r["sql"], "error": r["error"],
                "correct": r["action"] == q["expected"], "cost_usd": r["cost_usd"]}

    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(one, qs))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", nargs="+", default=["v4"])
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    qs = pd.read_csv(ROOT / "eval" / "holdout.csv", dtype=str).to_dict("records")
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    for ver in args.version:
        res = run(ver, qs, args.workers)
        print(f"\n== {ver}")
        for r in res:
            print(f"{'O' if r['correct'] else 'X'} {r['hid']} {r['expected']:8s} → {r['action']:8s} {r['question']}")
        by = pd.DataFrame(res).groupby("expected").correct.agg(["sum", "count"])
        print(f"{ver}: {sum(r['correct'] for r in res)}/{len(res)}  "
              + "  ".join(f"{k} {int(v['sum'])}/{int(v['count'])}" for k, v in by.iterrows())
              + f"  ${sum(r['cost_usd'] for r in res):.3f}")
        (ROOT / "eval" / "runs" / f"holdout_{ver}_{stamp}.json").write_text(
            json.dumps({"version": ver, "run_at": stamp, "results": res}, ensure_ascii=False, indent=1),
            encoding="utf-8")


if __name__ == "__main__":
    main()
