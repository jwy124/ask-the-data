"""검색 정확도 측정 (API 비용 없음) — 질문마다 필요한 지표 정의를 top-k 안에 찾아오는지.

정답: questions.csv의 metrics 칸 (M04|M05 처럼 여러 개면 전부 필요), E 문항은 미정의 지표 조각(X-…) 1개 이상.
실행: uv run python eval/retrieval_eval.py [--k 5]
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import kb  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("-v", action="store_true", help="문항별 검색 결과 출력")
    args = ap.parse_args()

    qs = pd.read_csv(ROOT / "eval" / "questions.csv", dtype=str).fillna("")
    rows = []
    for q in qs.itertuples():
        got = [c.id for c in kb.search(q.question, args.k)]
        need = re.findall(r"M\d{2}", q.metrics)
        if q.qid.startswith("E"):
            hit = any(g.startswith("X-") for g in got)
            recall = 1.0 if hit else 0.0
        elif need:
            recall = sum(m in got for m in need) / len(need)
        else:
            continue  # 정답 지표가 없는 문항 (A04, A05, D03)
        rows.append((q.qid, recall, need or ["X-*"], got))
        if args.v or recall < 1:
            print(f"{'OK ' if recall == 1 else 'MISS'} {q.qid:5s} 필요 {need or ['X-*']}  검색 {got}")
    df = pd.DataFrame(rows, columns=["qid", "recall", "need", "got"])
    print(f"\ntop-{args.k} 재현율 {df.recall.mean():.1%} (전부 찾은 문항 {int((df.recall == 1).sum())}/{len(df)})")


if __name__ == "__main__":
    main()
