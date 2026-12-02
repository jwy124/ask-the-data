"""SQL 안전 검사 — 모델이 만든 SQL을 실행 전에 구문 트리(sqlglot)로 검사한다.

방어는 3겹이다.
1. 이 검사: 읽기 전용 단일 SELECT, 허용 테이블만, 개인정보 컬럼·위험 함수·잠금·변수 금지
2. DB 계정 atd_reader: SELECT 권한만, users.email 컬럼은 권한 없음
3. 실행 제한: 쿼리당 15초(max_execution_time), 결과 최대 1,000행

차단 메시지는 v3 오류 수정 루프에서 모델에게 그대로 돌려주므로, 무엇을 고치면 되는지 알 수 있게 쓴다.
"""
from __future__ import annotations

import sqlglot
from sqlglot import exp

from app import config

ALLOWED_ROOTS = (exp.Select, exp.Union, exp.Intersect, exp.Except)
FORBIDDEN_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command,
                   exp.Into, exp.Lock)
ALLOWED_TABLES = {"users", "sessions", "payments", "products", "events", "event_participation",
                  "patches", "tutorial_steps"}
SENSITIVE_COLUMNS = {"email"}
FORBIDDEN_FUNCS = {  # 지연·자원 고갈(DoS), 파일 접근, 잠금, 복제 대기
    "SLEEP", "BENCHMARK", "LOAD_FILE", "GET_LOCK", "RELEASE_LOCK", "RELEASE_ALL_LOCKS", "IS_FREE_LOCK",
    "IS_USED_LOCK", "MASTER_POS_WAIT", "SOURCE_POS_WAIT", "WAIT_FOR_EXECUTED_GTID_SET", "SYS_EXEC", "SYS_EVAL",
}


class UnsafeSQL(ValueError):
    pass


def _func_name(node: exp.Func) -> str:
    return (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).upper()


def _selects_star_from_users(select: exp.Select) -> bool:
    stars = [p for p in select.expressions
             if isinstance(p, exp.Star) or (isinstance(p, exp.Column) and isinstance(p.this, exp.Star))]
    if not stars:
        return False
    frm = select.args.get("from_") or select.args.get("from")  # sqlglot 버전에 따라 키 이름이 다름
    sources = [frm] + list(select.args.get("joins") or [])
    return any(isinstance(s, (exp.From, exp.Join)) and isinstance(s.this, exp.Table) and s.this.name.lower() == "users"
               for s in sources if s is not None)


def check(sql: str) -> str:
    if "INTO OUTFILE" in sql.upper() or "INTO DUMPFILE" in sql.upper():
        raise UnsafeSQL("파일 출력(INTO OUTFILE/DUMPFILE) 금지")
    try:
        stmts = [s for s in sqlglot.parse(sql, read="mysql") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQL(f"파싱 실패: {str(e).splitlines()[0]}") from e
    if len(stmts) != 1:
        raise UnsafeSQL(f"SQL은 1개 문장만 허용 (받은 문장 수: {len(stmts)})")
    root = stmts[0]
    if not isinstance(root, ALLOWED_ROOTS):
        raise UnsafeSQL(f"SELECT만 허용 (받은 종류: {type(root).__name__})")

    ctes = {c.alias_or_name.lower() for c in root.find_all(exp.CTE)}
    for node in root.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise UnsafeSQL(f"금지된 구문: {type(node).__name__} (읽기 전용 SELECT만 허용, INTO·FOR UPDATE 불가)")
        if isinstance(node, (exp.Parameter, exp.SessionParameter)):
            raise UnsafeSQL("변수(@x, @@x) 사용 금지")
        if isinstance(node, exp.Func) and _func_name(node) in FORBIDDEN_FUNCS:
            raise UnsafeSQL(f"금지된 함수: {_func_name(node)}")
        if isinstance(node, exp.Table):
            name, schema = node.name.lower(), node.db.lower()
            if schema and schema != config.DB["database"].lower():
                raise UnsafeSQL(f"다른 데이터베이스 접근 금지: {schema}.{name}")
            if not schema and name in ctes:
                continue
            if name not in ALLOWED_TABLES:
                raise UnsafeSQL(f"허용되지 않은 테이블: {name} (사용 가능: {', '.join(sorted(ALLOWED_TABLES))})")
        if isinstance(node, exp.Column) and node.name.lower() in SENSITIVE_COLUMNS:
            raise UnsafeSQL(f"개인정보 컬럼 조회 금지: {node.name}")
        if isinstance(node, exp.Select) and _selects_star_from_users(node):
            raise UnsafeSQL("users 테이블은 SELECT * 불가 (개인정보 컬럼 포함) — 필요한 컬럼을 나열하세요")
    return sql
