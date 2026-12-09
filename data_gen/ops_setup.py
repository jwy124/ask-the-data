"""운영 DB 준비 — 분석가 검수 요청·승인 쿼리 저장소 (atd_ops.review_requests).

실행: uv run python data_gen/ops_setup.py   (여러 번 실행해도 안전: 있으면 건너뛰고 권한만 다시 맞춘다)

- 분석 데이터(ask_the_data)와 분리한다. 데이터를 다시 적재해도(load.py는 ask_the_data만 지움) 검수 기록은 남는다.
- 앱 쓰기 계정 MYSQL_APP_USER(기본 atd_app)는 이 테이블에만 SELECT·INSERT·UPDATE. 분석 데이터는 못 건드린다.
- 분석 데이터 조회는 여전히 SELECT 전용 계정(atd_reader)만 쓴다.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pymysql
from dotenv import load_dotenv

ROOT = Path(__file__).parent

DDL = """
CREATE TABLE IF NOT EXISTS review_requests (
    review_id      INT AUTO_INCREMENT PRIMARY KEY,
    created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    question       TEXT         NOT NULL COMMENT '사용자가 입력한 질문',
    asked          TEXT         NOT NULL COMMENT '되묻기 답을 붙인 실제 질의 (예시 검색에 쓰임)',
    version        VARCHAR(8)   NOT NULL,
    sql_text       TEXT         NOT NULL COMMENT '모델이 만든 SQL',
    interpretation TEXT,
    assumptions    TEXT,
    result_json    JSON         COMMENT '요청 시점 결과 미리보기 {columns, rows}',
    metric_ids     VARCHAR(200),
    requester_note TEXT,
    status         ENUM('pending', 'approved', 'rejected') NOT NULL DEFAULT 'pending',
    approved_sql   TEXT         COMMENT '분석가가 승인한 SQL (고쳤으면 고친 SQL)',
    reviewer_note  TEXT,
    reviewed_at    DATETIME,
    INDEX idx_status (status)
) CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci
"""


def main() -> None:
    load_dotenv(ROOT.parent / ".env")
    host, port = os.environ.get("MYSQL_HOST", "localhost"), int(os.environ.get("MYSQL_PORT", "3306"))
    admin, admin_pw = os.environ.get("MYSQL_ADMIN_USER", "root"), os.environ.get("MYSQL_ADMIN_PASSWORD", "")
    ops_db = os.environ.get("MYSQL_OPS_DB", "atd_ops")
    app_user, app_pw = os.environ.get("MYSQL_APP_USER", "atd_app"), os.environ.get("MYSQL_APP_PASSWORD", "")
    app_host = os.environ.get("MYSQL_READER_HOST", "localhost")  # 앱 계정과 같은 접속 호스트 규칙
    if not app_pw:
        sys.exit("MYSQL_APP_PASSWORD가 비어 있어요 (.env에 추가 필요)")

    conn = pymysql.connect(host=host, port=port, user=admin, password=admin_pw, charset="utf8mb4", autocommit=True)
    with conn.cursor() as cur:
        cur.execute(f"CREATE DATABASE IF NOT EXISTS `{ops_db}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
        cur.execute(f"USE `{ops_db}`")
        cur.execute(DDL)
        cur.execute("CREATE USER IF NOT EXISTS %s@%s IDENTIFIED BY %s", (app_user, app_host, app_pw))
        cur.execute("ALTER USER %s@%s IDENTIFIED BY %s", (app_user, app_host, app_pw))
        cur.execute(f"GRANT SELECT, INSERT, UPDATE ON `{ops_db}`.`review_requests` TO %s@%s", (app_user, app_host))
        cur.execute(f"SELECT status, COUNT(*) FROM `{ops_db}`.review_requests GROUP BY status")
        counts = dict(cur.fetchall())
    conn.close()
    print(f"운영 DB {ops_db}.review_requests 준비 완료 · 앱 계정 {app_user}@{app_host}: SELECT/INSERT/UPDATE "
          f"· 현재 {counts or '비어 있음'}")


if __name__ == "__main__":
    main()
