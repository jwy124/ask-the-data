"""정답 SQL(eval/gold.sql)을 앱 계정으로 실행해 검토 문서(eval/gold_review.md)를 만든다.

실행: uv run python eval/run_gold.py
평가 스크립트는 load_gold()로 블록을 읽고 run_sql()로 정답 결과를 얻는다.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pandas as pd
import pymysql
from dotenv import load_dotenv

EVAL = Path(__file__).parent
ROOT = EVAL.parent
BLOCK_RE = re.compile(r"^-- \[(?P<id>[A-Z]\d{2})\] (?P<title>.+)$", re.M)


def load_gold(path: Path = EVAL / "gold.sql") -> dict[str, dict[str, str]]:
    """{블록 ID: {"title": 첫 줄 설명, "sql": SQL 본문(주석 포함)}}"""
    text = path.read_text(encoding="utf-8")
    heads = list(BLOCK_RE.finditer(text))
    blocks = {}
    for h, nxt in zip(heads, heads[1:] + [None]):
        body = text[h.end():nxt.start() if nxt else len(text)].strip()
        blocks[h["id"]] = {"title": h["title"], "sql": body}
    return blocks


def connect() -> pymysql.connections.Connection:
    load_dotenv(ROOT / ".env")
    return pymysql.connect(
        host=os.environ.get("MYSQL_HOST", "localhost"), port=int(os.environ.get("MYSQL_PORT", "3306")),
        user=os.environ["MYSQL_USER"], password=os.environ["MYSQL_PASSWORD"],
        database=os.environ.get("MYSQL_DB", "ask_the_data"), charset="utf8mb4",
    )


def run_sql(conn: pymysql.connections.Connection, sql: str) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(sql)
        cols = [c[0] for c in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def md_table(df: pd.DataFrame) -> str:
    rows = [list(df.columns)] + [[str(v) for v in r] for r in df.itertuples(index=False)]
    out = ["| " + " | ".join(map(str, rows[0])) + " |", "|" + "---|" * len(df.columns)]
    return "\n".join(out + ["| " + " | ".join(r) + " |" for r in rows[1:]])


def main() -> None:
    qs = pd.read_csv(EVAL / "questions.csv", dtype=str).fillna("")
    gold = load_gold()
    conn = connect()

    lines = ["# 정답 SQL 검토", "",
             "> `uv run python eval/run_gold.py`로 생성. SQL 원본은 [gold.sql](gold.sql), "
             "앱 계정(atd_reader)으로 실행한 결과.", ""]
    for gid, g in gold.items():
        users_of = qs[qs.gold_sql == gid]
        df = run_sql(conn, g["sql"])
        lines += [f"## {gid}", ""]
        for _, q in users_of.iterrows():
            lines.append(f"- **{q.qid}** ({q.phrasing}) {q.question}")
        lines += ["", "```sql", g["sql"], "```", "", md_table(df), ""]
        print(f"{gid}: {len(df)} rows  ← {', '.join(users_of.qid)}")

    missing = sorted(set(qs[qs.gold_sql != ""].gold_sql) - set(gold))
    if missing:
        raise SystemExit(f"questions.csv가 참조하는데 gold.sql에 없는 블록: {missing}")
    (EVAL / "gold_review.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\n→ {EVAL / 'gold_review.md'}")


if __name__ == "__main__":
    main()
