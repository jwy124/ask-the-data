"""SQL 안전 검사 (v0 최소판) — 읽기 전용 단일 SELECT만 통과시킨다.
DB 계정도 SELECT 전용이라 이중 방어. P1에서 민감 컬럼·비용 검사 등을 추가한다."""
from __future__ import annotations

import sqlglot
from sqlglot import exp

ALLOWED_ROOTS = (exp.Select, exp.Union, exp.Intersect, exp.Except)
FORBIDDEN = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command)


class UnsafeSQL(ValueError):
    pass


def check(sql: str) -> str:
    try:
        stmts = [s for s in sqlglot.parse(sql, read="mysql") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQL(f"파싱 실패: {e}") from e
    if len(stmts) != 1:
        raise UnsafeSQL(f"SQL은 1개 문장만 허용 (받은 문장 수: {len(stmts)})")
    root = stmts[0]
    if not isinstance(root, ALLOWED_ROOTS):
        raise UnsafeSQL(f"SELECT만 허용 (받은 종류: {type(root).__name__})")
    for node in root.walk():
        if isinstance(node, FORBIDDEN):
            raise UnsafeSQL(f"금지된 구문: {type(node).__name__}")
    if "INTO OUTFILE" in sql.upper() or "INTO DUMPFILE" in sql.upper():
        raise UnsafeSQL("파일 출력 금지")
    return sql
