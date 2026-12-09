"""버전별 반복 실행 집계 — eval/runs/v*_<시각>.json(전체 문항 실행만)을 버전별로 모아 평균·범위를 낸다.

같은 버전도 실행마다 1~2문항이 달라지므로, 최종 비교는 1회 결과가 아니라 반복 실행의 평균·범위로 한다.
실행: uv run python eval/compare.py   (API 비용 없음)
결과: eval/compare.md
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "eval" / "runs"
VERSIONS = ["v0", "v1", "v3", "v4"]
GROUPS = "ABCDE"


def load_runs() -> dict[str, list[dict]]:
    runs = defaultdict(list)
    for f in sorted(RUNS.glob("v*_*.json")):
        if not re.fullmatch(r"v\d_\d{8}_\d{6}", f.stem):
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("only"):  # 일부 문항만 돌린 실행은 제외
            continue
        runs[d["version"]].append(d)
    return runs


def fmt(xs: list[float], pct: bool = True, digits: int = 0) -> str:
    m, lo, hi = np.mean(xs), min(xs), max(xs)
    f = (lambda x: f"{x * 100:.{digits}f}%") if pct else (lambda x: f"{x:.{digits}f}")
    return f"{f(m)} ({f(lo)}~{f(hi)})" if len(xs) > 1 and lo != hi else f(m)


def main() -> None:
    runs = load_runs()
    vers = [v for v in VERSIONS if v in runs]
    lines = ["# 버전별 반복 실행 비교", "",
             "> `uv run python eval/compare.py`로 생성. 값은 평균 (최소~최대). 실행 횟수만큼의 정답셋 42문항 전체 실행을 모았다.", "",
             "| 버전 | 실행 | 전체 정확도 | 정답 문항 수 | A 단순 | B 집계 | C 조인·비교 | D 모호 | E 미정의 | 실행 실패율 | p90 응답(초) | 1회 비용($) |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    per_q = defaultdict(lambda: defaultdict(list))  # qid → version → [correct...]
    for v in vers:
        rs = runs[v]
        s = [r["summary"] for r in rs]
        n_ok = [sum(x["correct"] for x in r["results"]) for r in rs]
        row = [v, str(len(rs)), fmt([x["accuracy"] for x in s]),
               fmt(n_ok, pct=False) + f" / {s[0]['n']}"]
        row += [fmt([x["by_group"][g] for x in s]) for g in GROUPS]
        row += [fmt([x["exec_fail_rate"] for x in s]), fmt([x["p90_sec"] for x in s], pct=False, digits=1),
                fmt([x["cost_usd"] for x in s], pct=False, digits=3)]
        lines.append("| " + " | ".join(row) + " |")
        for r in rs:
            for x in r["results"]:
                per_q[x["qid"]][v].append(bool(x["correct"]))

    lines += ["", "## 문항별 정답 횟수", "",
              "실행마다 결과가 달라진 문항(불안정)과 모든 실행에서 틀린 문항만 표시한다. 칸 = 정답 횟수 / 실행 횟수.", "",
              "| qid | " + " | ".join(vers) + " |", "|---|" + "---|" * len(vers)]
    shown = 0
    for qid in sorted(per_q, key=lambda q: (q[0], q)):
        cells = [per_q[qid].get(v, []) for v in vers]
        if all(c and all(c) for c in cells):
            continue
        lines.append(f"| {qid} | " + " | ".join(f"{sum(c)}/{len(c)}" if c else "-" for c in cells) + " |")
        shown += 1
    total_q = len(per_q)
    lines += ["", f"- 표에 없는 {total_q - shown}문항은 모든 버전·모든 실행에서 정답"]
    stable = {v: sum(1 for q in per_q if per_q[q].get(v) and all(per_q[q][v])) for v in vers}
    lines.append("- 모든 실행에서 정답인 문항 수: " + " · ".join(f"{v} {stable[v]}/{total_q}" for v in vers))
    total_cost = sum(r["summary"]["cost_usd"] for v in vers for r in runs[v])
    lines.append(f"- 이 표에 쓰인 실행 비용 합계 ${total_cost:.2f}")

    out = ROOT / "eval" / "compare.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[4:4 + 2 + len(vers)]))
    print("→", out)


if __name__ == "__main__":
    sys.exit(main())
