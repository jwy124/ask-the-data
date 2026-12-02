"""환경 설정 — .env에서 읽는다."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

MODEL = os.environ.get("ATD_MODEL", "claude-sonnet-5-5")
EFFORT = os.environ.get("ATD_EFFORT", "high")        # Sonnet 5.5 기본값과 같음 — 기록용으로 명시
TODAY = "2026-09-29"                                 # 시나리오상 '오늘' (데이터 기준일 다음 날)

DB = dict(
    host=os.environ.get("MYSQL_HOST", "localhost"),
    port=int(os.environ.get("MYSQL_PORT", "3306")),
    user=os.environ.get("MYSQL_USER", "atd_reader"),
    password=os.environ.get("MYSQL_PASSWORD", ""),
    database=os.environ.get("MYSQL_DB", "ask_the_data"),
)
QUERY_TIMEOUT_MS = 15_000
MAX_ROWS = 1_000

# Claude Sonnet 5.5 가격 (USD / 100만 토큰) — 비용 기록용
PRICE = {"input": 2.00, "output": 10.00, "cache_read": 0.10, "cache_write": 2.50}
