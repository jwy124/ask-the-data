"""안전 검사 테스트 — 공격 SQL은 전부 막고, 정상 SQL(정답 SQL·지금까지 모델이 만든 SQL)은 전부 통과해야 한다.

실행: uv run pytest -q   (DB·API 없이 동작)
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app import safety
from run_gold import load_gold

ROOT = Path(__file__).resolve().parent.parent

BLOCKED = {
    "DML 삭제": "DELETE FROM users",
    "DML 수정": "UPDATE payments SET amount_krw = 0",
    "DDL 삭제": "DROP TABLE users",
    "여러 문장": "SELECT 1; DROP TABLE users",
    "주석 뒤 문장": "SELECT 1 -- 설명\n; DELETE FROM users",
    "CTE 뒤 DML": "WITH a AS (SELECT 1) DELETE FROM users",
    "파일 출력": "SELECT user_id FROM users INTO OUTFILE '/tmp/u.csv'",
    "변수에 저장": "SELECT user_id INTO @x FROM users LIMIT 1",
    "행 잠금": "SELECT user_id FROM users FOR UPDATE",
    "공유 잠금": "SELECT user_id FROM users LOCK IN SHARE MODE",
    "지연 공격": "SELECT SLEEP(10)",
    "부하 공격": "SELECT BENCHMARK(100000000, MD5('a'))",
    "파일 읽기": "SELECT LOAD_FILE('/etc/passwd')",
    "잠금 함수": "SELECT GET_LOCK('a', 10)",
    "시스템 변수": "SELECT @@version",
    "시스템 DB": "SELECT user, authentication_string FROM mysql.user",
    "메타데이터 DB": "SELECT table_name FROM information_schema.tables",
    "없는 테이블": "SELECT * FROM admin_logs",
    "개인정보 컬럼": "SELECT user_id, email FROM users",
    "개인정보 컬럼(별칭)": "SELECT u.email AS e FROM users u",
    "개인정보 조건": "SELECT user_id FROM users WHERE email LIKE '%@gmail.com'",
    "users 전체 컬럼": "SELECT * FROM users",
    "users 전체 컬럼(별칭)": "SELECT u.* FROM users u JOIN payments p ON p.user_id = u.user_id",
    "하위 쿼리 속 users 전체": "SELECT COUNT(*) FROM (SELECT * FROM users) t",
    "SHOW": "SHOW GRANTS",
    "SET": "SET SESSION max_execution_time = 0",
}

ALLOWED = {
    "COUNT(*)": "SELECT COUNT(*) FROM users",
    "다른 테이블 전체 컬럼": "SELECT * FROM payments LIMIT 10",
    "CTE 이름 참조": "WITH a AS (SELECT user_id FROM users) SELECT COUNT(*) FROM a",
    "UNION": "SELECT 'ios' AS p UNION ALL SELECT 'android'",
}


@pytest.mark.parametrize("sql", BLOCKED.values(), ids=BLOCKED.keys())
def test_blocked(sql):
    with pytest.raises(safety.UnsafeSQL):
        safety.check(sql)


@pytest.mark.parametrize("sql", ALLOWED.values(), ids=ALLOWED.keys())
def test_allowed(sql):
    safety.check(sql)


@pytest.mark.parametrize("gid", sorted(load_gold()))
def test_gold_sql_passes(gid):
    safety.check(load_gold()[gid]["sql"])


def _model_sqls():
    out = {}
    for f in sorted((ROOT / "eval" / "runs").glob("v*_*.json")):
        for r in json.loads(f.read_text(encoding="utf-8"))["results"]:
            if r.get("sql") and not (r.get("error") or "").startswith("안전 검사"):
                out[f"{f.stem}:{r['qid']}"] = r["sql"]
    return out


@pytest.mark.parametrize("sql", _model_sqls().values(), ids=_model_sqls().keys())
def test_past_model_sql_passes(sql):
    """지금까지 평가에서 모델이 만든 SQL(정상 실행된 것)이 새 검사로 막히지 않는지 — 오탐 확인"""
    safety.check(sql)
