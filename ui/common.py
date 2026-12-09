"""화면 공통 — 백엔드 호출, 결과 표 변환."""
from __future__ import annotations

import os

import httpx
import pandas as pd
import streamlit as st

API = os.environ.get("ATD_API_URL", "http://localhost:8000").rstrip("/")


@st.cache_data(ttl=30, show_spinner=False)
def get_meta() -> dict | None:
    try:
        return httpx.get(f"{API}/meta", timeout=5).raise_for_status().json()
    except Exception:
        return None


def api(method: str, path: str, timeout: float = 30, headers: dict | None = None, **kwargs) -> tuple[bool, object]:
    """(성공 여부, JSON 또는 오류 메시지)"""
    try:
        r = httpx.request(method, f"{API}{path}", timeout=timeout, headers=headers, **kwargs)
    except httpx.HTTPError as e:
        return False, f"백엔드에 연결하지 못했어요 ({type(e).__name__}). 서버가 켜져 있는지 확인해 주세요."
    if r.status_code >= 400:
        try:
            return False, r.json().get("detail", r.text)
        except ValueError:
            return False, r.text
    return True, r.json()


def to_df(columns: list | None, rows: list | None) -> pd.DataFrame:
    df = pd.DataFrame(rows or [], columns=columns or [])
    for c in df.columns:  # JSON으로 오며 문자열이 된 숫자를 되돌린다
        if df[c].dtype == object and len(df):
            conv = pd.to_numeric(df[c], errors="coerce")
            if conv.notna().all():
                df[c] = conv
    return df
