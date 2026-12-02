"""DB 접속·쿼리 실행·스키마 추출 (앱 계정 = SELECT 전용)."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pandas as pd
import pymysql

from app import config


def connect() -> pymysql.connections.Connection:
    conn = pymysql.connect(**config.DB, charset="utf8mb4")
    with conn.cursor() as cur:
        cur.execute(f"SET SESSION max_execution_time = {config.QUERY_TIMEOUT_MS}")
    return conn


def run_select(sql: str, conn: pymysql.connections.Connection | None = None, max_rows: int | None = None) -> pd.DataFrame:
    own = conn is None
    conn = conn or connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            cols = [c[0] for c in cur.description]
            rows = cur.fetchmany(max_rows) if max_rows else cur.fetchall()
        return pd.DataFrame([[_py(v) for v in r] for r in rows], columns=cols)
    finally:
        if own:
            conn.close()


def _py(v):
    if isinstance(v, Decimal):
        return float(v)
    return v


def schema_text() -> str:
    """information_schema에서 CREATE TABLE 형태의 스키마를 만든다.
    앱 계정 권한으로 읽으므로 권한 없는 컬럼(users.email)은 나오지 않는다."""
    db = config.DB["database"]
    cols = run_select(f"""
        SELECT table_name, column_name, column_type, column_key, ordinal_position
        FROM information_schema.columns WHERE table_schema = '{db}'
        ORDER BY table_name, ordinal_position""")
    cols.columns = [c.lower() for c in cols.columns]
    fks = run_select(f"""
        SELECT table_name, column_name, referenced_table_name, referenced_column_name
        FROM information_schema.key_column_usage
        WHERE table_schema = '{db}' AND referenced_table_name IS NOT NULL""")
    fks.columns = [c.lower() for c in fks.columns]
    fk = {(r.table_name, r.column_name): f"{r.referenced_table_name}({r.referenced_column_name})" for r in fks.itertuples()}

    out = []
    for table, g in cols.groupby("table_name", sort=True):
        pk = [r.column_name for r in g.itertuples() if r.column_key == "PRI"]
        lines = []
        for r in g.itertuples():
            extra = " PRIMARY KEY" if pk == [r.column_name] else ""
            if (table, r.column_name) in fk:
                extra += f" REFERENCES {fk[(table, r.column_name)]}"
            lines.append(f"  {r.column_name} {r.column_type}{extra}")
        if len(pk) > 1:
            lines.append(f"  PRIMARY KEY ({', '.join(pk)})")
        out.append(f"CREATE TABLE {table} (\n" + ",\n".join(lines) + "\n);")
    return "\n\n".join(out)


def to_jsonable(v):
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat(sep=" ") if isinstance(v, dt.datetime) else v.isoformat()
    if isinstance(v, float) and v != v:
        return None
    return v
