"""Streamlit 화면 진입점 — 질문하기(기획자) / 검수함(분석가) 두 페이지.

실행 (프로젝트 루트에서): uv run streamlit run ui/app.py
환경 변수
- ATD_API_URL            백엔드 주소 (기본 http://localhost:8000)
- ATD_DEMO_PASSWORD      설정하면 첫 화면에서 비밀번호를 묻는다 (공개 배포 시 키 보호)
- ATD_MAX_QUESTIONS      세션당 질문 수 한도 (기본 30)
- ATD_REVIEWER_PASSWORD  검수함에서 승인·반려할 때 쓰는 분석가 비밀번호 (백엔드와 같은 값)
"""
from __future__ import annotations

import hmac
import os

import streamlit as st

st.set_page_config(page_title="Ask the Data", page_icon=":material/query_stats:", layout="wide")

PASSWORD = os.environ.get("ATD_DEMO_PASSWORD", "")
if PASSWORD and not st.session_state.get("authed"):
    st.title("Ask the Data")
    pw = st.text_input("데모 비밀번호", type="password")
    if pw:
        if hmac.compare_digest(pw, PASSWORD):
            st.session_state.authed = True
            st.rerun()
        st.error("비밀번호가 맞지 않아요.")
    st.stop()

nav = st.navigation([
    st.Page("ask.py", title="질문하기", icon=":material/chat:", default=True),
    st.Page("review.py", title="검수함", icon=":material/fact_check:"),
])
nav.run()
