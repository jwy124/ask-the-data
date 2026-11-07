"""data_gen/out/*.csv → MySQL 적재 + 읽기 전용 계정 생성.

실행: uv run python data_gen/load.py
- .env의 MYSQL_ADMIN_USER / MYSQL_ADMIN_PASSWORD(관리자)로 접속한다.
- MYSQL_DB를 **지우고 새로 만든다** (합성 데이터 전용 DB이므로 재실행 = 재적재).
- MYSQL_USER(앱용)에게 SELECT 권한만 준다. users.email은 컬럼 권한에서 빼서 조회 자체를 막는다.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd
import pymysql
from dotenv import load_dotenv

ROOT = Path(__file__).parent
OUT = ROOT / "out"
# FK 순서대로 적재
TABLES = ["users", "products", "events", "patches", "sessions", "tutorial_steps", "payments", "event_participation"]
CHUNK = 10_000


def main() -> None:
    load_dotenv(ROOT.parent / ".env")
    db = os.environ.get("MYSQL_DB", "ask_the_data")
    host, port = os.environ.get("MYSQL_HOST", "localhost"), int(os.environ.get("MYSQL_PORT", "3306"))
    admin = os.environ.get("MYSQL_ADMIN_USER", "root")
    admin_pw = os.environ.get("MYSQL_ADMIN_PASSWORD", "")
    reader, reader_pw = os.environ.get("MYSQL_USER", "atd_reader"), os.environ.get("MYSQL_PASSWORD", "")

    missing = [t for t in TABLES if not (OUT / f"{t}.csv").exists()]
    if missing:
        sys.exit(f"CSV 없음: {missing} — 먼저 uv run python data_gen/generate.py")

    conn = pymysql.connect(host=host, port=port, user=admin, password=admin_pw, charset="utf8mb4", autocommit=False)
    with conn.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS `{db}`")
        cur.execute(f"CREATE DATABASE `{db}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
        cur.execute(f"USE `{db}`")
        for stmt in (ROOT / "schema.sql").read_text(encoding="utf-8").split(";"):
            body = "\n".join(l for l in stmt.splitlines() if not l.strip().startswith("--")).strip()
            if body:
                cur.execute(body)

        for t in TABLES:
            df = pd.read_csv(OUT / f"{t}.csv", dtype=str, keep_default_na=False)
            cols = ", ".join(f"`{c}`" for c in df.columns)
            sql = f"INSERT INTO `{t}` ({cols}) VALUES ({', '.join(['%s'] * len(df.columns))})"
            rows = [tuple(r) for r in df.itertuples(index=False)]
            for i in range(0, len(rows), CHUNK):
                cur.executemany(sql, rows[i:i + CHUNK])
            conn.commit()
            print(f"{t:20s} {len(rows):>8,} rows")

        if reader_pw:
            cur.execute("CREATE USER IF NOT EXISTS %s@'localhost' IDENTIFIED BY %s", (reader, reader_pw))
            cur.execute("ALTER USER %s@'localhost' IDENTIFIED BY %s", (reader, reader_pw))
            for t in TABLES:
                if t != "users":
                    cur.execute(f"GRANT SELECT ON `{db}`.`{t}` TO %s@'localhost'", (reader,))
            cur.execute(f"GRANT SELECT (user_id, signup_at, platform, country, channel) "
                        f"ON `{db}`.`users` TO %s@'localhost'", (reader,))
            conn.commit()
            print(f"\n읽기 전용 계정 {reader}@localhost: SELECT 권한 부여 (users.email 제외)")
        else:
            print("\nMYSQL_PASSWORD가 비어 있어 읽기 전용 계정 생성을 건너뜀")
    conn.close()


if __name__ == "__main__":
    main()
