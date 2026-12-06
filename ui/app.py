"""Streamlit 화면 — FastAPI 백엔드(app/server.py)의 /ask를 호출해 답변·되묻기·거절을 보여 준다.

실행 (프로젝트 루트에서): uv run streamlit run ui/app.py
환경 변수
- ATD_API_URL         백엔드 주소 (기본 http://localhost:8000)
- ATD_DEMO_PASSWORD   설정하면 첫 화면에서 비밀번호를 묻는다 (공개 배포 시 키 보호)
- ATD_MAX_QUESTIONS   세션당 질문 수 한도 (기본 30)
"""
from __future__ import annotations

import hmac
import os

import httpx
import pandas as pd
import plotly.express as px
import streamlit as st

API = os.environ.get("ATD_API_URL", "http://localhost:8000").rstrip("/")
PASSWORD = os.environ.get("ATD_DEMO_PASSWORD", "")
MAX_Q = int(os.environ.get("ATD_MAX_QUESTIONS", "30"))
EXAMPLES = [
    "9월 플랫폼별 ARPPU 비교해줘",
    "여름 이벤트 때 하루 접속자 늘었어? 이벤트 직전 2주랑 비교해서",
    "1.3 패치하고 튜토리얼 끝까지 하는 신규 비율 좀 올랐어? 패치 전후 2주씩 비교해줘",
    "8월 신규 유저 몇 명이야?",
    "7월 가입자 LTV 알려줘",
]

st.set_page_config(page_title="Ask the Data", page_icon=":material/query_stats:", layout="wide")


# ── 비밀번호 ─────────────────────────────────────────────────────────
if PASSWORD and not st.session_state.get("authed"):
    st.title("Ask the Data")
    pw = st.text_input("데모 비밀번호", type="password")
    if pw:
        if hmac.compare_digest(pw, PASSWORD):
            st.session_state.authed = True
            st.rerun()
        st.error("비밀번호가 맞지 않아요.")
    st.stop()


# ── 백엔드 호출 ──────────────────────────────────────────────────────
@st.cache_data(ttl=30, show_spinner=False)
def get_meta() -> dict | None:
    try:
        return httpx.get(f"{API}/meta", timeout=5).raise_for_status().json()
    except Exception:
        return None


def call_ask(question: str, version: str) -> dict:
    try:
        r = httpx.post(f"{API}/ask", json={"question": question, "version": version, "explain": True}, timeout=180)
    except httpx.HTTPError as e:
        return {"action": "error", "message": f"백엔드에 연결하지 못했어요 ({type(e).__name__}). 서버가 켜져 있는지 확인해 주세요."}
    if r.status_code != 200:
        detail = r.json().get("detail") if r.headers.get("content-type", "").startswith("application/json") else r.text
        return {"action": "error", "message": f"{detail}"}
    return r.json()


# ── 결과 그리기 ──────────────────────────────────────────────────────
def to_df(resp: dict) -> pd.DataFrame:
    df = pd.DataFrame(resp.get("rows") or [], columns=resp.get("columns") or [])
    for c in df.columns:  # JSON으로 오며 문자열이 된 숫자를 되돌린다
        if df[c].dtype == object:
            conv = pd.to_numeric(df[c], errors="coerce")
            if conv.notna().all() and len(df):
                df[c] = conv
    return df


def draw_chart(df: pd.DataFrame, key: str) -> bool:
    num = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    cat = [c for c in df.columns if c not in num]
    if not num or not cat or len(df) < 2 or len(df) > 200:
        return False
    x = cat[0]
    y = st.selectbox("그래프 값", num, index=len(num) - 1, key=f"y_{key}", label_visibility="collapsed") \
        if len(num) > 1 else num[0]
    is_time = pd.to_datetime(df[x], errors="coerce", format="mixed").notna().all() and len(df) >= 3
    if is_time:
        fig = px.line(df, x=x, y=y, markers=len(df) <= 40)
    else:
        if len(df) > 30:
            return False
        fig = px.bar(df, x=x, y=y, text_auto=True, color=cat[1] if len(cat) > 1 else None, barmode="group")
    fig.update_layout(height=320, margin=dict(l=8, r=8, t=8, b=8), xaxis_title=None, yaxis_title=y,
                      legend_title_text=None)
    st.plotly_chart(fig, width="stretch", key=f"chart_{key}")
    return True


def render_answer(resp: dict, key: str) -> None:
    action = resp.get("action")
    if action == "sql" and not resp.get("error"):
        df = to_df(resp)
        st.badge("답변", icon=":material/check_circle:", color="green")
        if resp.get("interpretation"):
            st.markdown(f"#### {resp['interpretation']}")
        if resp.get("ungrounded"):
            nums = ", ".join(f"{n:g}" for n in resp["ungrounded"])
            st.warning(f"해석 문장의 숫자 일부({nums})가 결과 표에서 확인되지 않아요. 표의 값을 기준으로 봐 주세요.",
                       icon=":material/warning:")
        if resp.get("message"):
            st.caption(f"가정 · {resp['message']}")

        if df.empty:
            st.info("조건에 맞는 데이터가 없어요.")
        elif df.shape == (1, 1) or (len(df) == 1 and len(df.columns) <= 4
                                     and all(pd.api.types.is_numeric_dtype(df[c]) for c in df.columns)):
            cols = st.columns(len(df.columns))
            for col, name in zip(cols, df.columns):
                v = df[name].iloc[0]
                col.metric(name, f"{v:,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else f"{v:,}")
        else:
            left, right = st.columns([1, 1], gap="medium")
            with left:
                charted = draw_chart(df, key)
            target = right if charted else left
            with target:
                st.dataframe(df, hide_index=True, width="stretch", height=min(38 + 35 * len(df), 360))
            if resp.get("truncated"):
                st.caption("결과가 많아 처음 1,000행만 보여 줘요.")

        if resp.get("retrieved"):
            ids = [r["id"] for r in resp["retrieved"]]
            with st.expander(f"참고한 지표 정의 · {', '.join(ids[:3])}{' 외' if len(ids) > 3 else ''}"):
                for r in resp["retrieved"]:
                    st.markdown(r["text"])
        with st.expander("실행한 SQL"):
            st.code(resp["sql"], language="sql")
        if resp.get("fixes"):
            with st.expander(f"자동 수정 {len(resp['fixes'])}회"):
                for f in resp["fixes"]:
                    st.markdown(f"- **{'실행 오류' if f['reason'] == 'error' else '빈 결과'}** · {f.get('error') or '0행'}")
        meta = st.columns([3, 1])
        meta[0].caption(f"{resp['version']} · 응답 {resp['total_sec']:.1f}초 · ${resp['cost_usd']:.4f} · "
                        f"재생성 {len(resp.get('fixes') or [])}회 · {len(df):,}행")
        if not df.empty:
            meta[1].download_button("CSV 저장", df.to_csv(index=False).encode("utf-8-sig"), "result.csv",
                                    "text/csv", key=f"dl_{key}", icon=":material/download:")
    elif action == "sql":  # 재생성까지 했는데도 실행 실패
        st.badge("실행 실패", icon=":material/error:", color="red")
        st.error(f"쿼리를 실행하지 못했어요. 질문을 조금 바꿔서 다시 물어봐 주세요.\n\n{resp['error']}")
        with st.expander("마지막으로 시도한 SQL"):
            st.code(resp["sql"], language="sql")
    elif action == "clarify":
        st.badge("되묻기", icon=":material/help:", color="orange")
        st.markdown(resp["message"])
        st.caption("아래 입력창에 답하면 원래 질문에 붙여서 다시 물어봐요.")
    elif action == "refuse":
        st.badge("답할 수 없음", icon=":material/block:", color="red")
        st.markdown(resp["message"])
    else:
        st.error(resp.get("message") or "알 수 없는 오류가 났어요.")
    if action in ("clarify", "refuse") and resp.get("total_sec") is not None:
        st.caption(f"{resp['version']} · 응답 {resp['total_sec']:.1f}초 · ${resp['cost_usd']:.4f} · SQL 실행 없음")


# ── 상태 ─────────────────────────────────────────────────────────────
ss = st.session_state
ss.setdefault("history", [])     # [{question, asked, resp}]
ss.setdefault("spent", 0.0)
ss.setdefault("count", 0)        # 세션 질문 수 (대화를 지워도 유지)
ss.setdefault("pending", None)
ss.setdefault("chain", True)     # 되묻기 다음 입력을 원래 질문에 이어 붙일지

meta = get_meta()

# ── 사이드바 ─────────────────────────────────────────────────────────
with st.sidebar:
    st.title("Ask the Data")
    st.caption("SQL 몰라도 묻기만 하면 근거까지 알려주는 게임 데이터 비서")
    versions = meta["versions"] if meta else [{"id": "v4", "desc": ""}]
    ids = [v["id"] for v in versions]
    desc = {v["id"]: v["desc"] for v in versions}
    version = st.radio("파이프라인 버전", ids, index=ids.index("v4") if "v4" in ids else len(ids) - 1,
                       format_func=lambda v: f"{v}  {desc.get(v, '')}",
                       help="같은 질문을 버전별로 돌려 개선 효과를 비교할 수 있어요. v4가 최종 버전이에요.")
    st.markdown("**예시 질문**")
    for i, q in enumerate(EXAMPLES):
        if st.button(q, key=f"ex_{i}", width="stretch"):
            ss.pending = q
            ss.chain = False
    st.divider()
    n = ss.count
    st.markdown("**이번 세션 사용량**")
    st.progress(min(n / MAX_Q, 1.0), text=f"질문 {n}/{MAX_Q} · ${ss.spent:.3f}")
    if st.button("대화 지우기", width="stretch", icon=":material/delete:"):
        ss.history, ss.pending = [], None
        st.rerun()
    if meta:
        st.caption(f"데이터: 합성 게임 로그 {meta['data_period']}\n\n모델: `{meta['model']}` · 읽기 전용 계정으로만 조회해요.")
    else:
        st.error("백엔드에 연결할 수 없어요. `uvicorn app.server:app`이 실행 중인지 확인해 주세요.")

# ── 본문 ─────────────────────────────────────────────────────────────
st.markdown("## 무엇이 궁금하세요?")
st.caption(f"오늘 {meta['today'] if meta else '2026-09-29'} 기준 · 지표 정의서에 있는 지표로만 답하고, "
           "모호하면 되묻고, 없는 지표는 대신 볼 수 있는 지표를 알려 드려요.")

for i, h in enumerate(ss.history):
    with st.chat_message("user"):
        st.markdown(h["question"])
        if h["asked"] != h["question"]:
            st.caption(f"→ 이렇게 물어봤어요: {h['asked']}")
    with st.chat_message("assistant", avatar=":material/query_stats:"):
        render_answer(h["resp"], str(i))

last = ss.history[-1] if ss.history else None
waiting_clarify = last is not None and last["resp"].get("action") == "clarify" and ss.chain
if waiting_clarify:
    if st.button("되묻기에 답하지 않고 새 질문하기", icon=":material/restart_alt:"):
        ss.chain = False
        st.rerun()

limit_hit = ss.count >= MAX_Q
typed = st.chat_input("질문을 입력하세요. 예) 9월 국가별 결제율 보여줘", disabled=limit_hit)
question = None if limit_hit else (ss.pending or typed)
if limit_hit:
    st.info(f"이번 세션 질문 한도({MAX_Q}개)에 도달했어요. 대화 지우기로는 초기화되지 않아요.")

if question:
    from_example = ss.pending is not None
    ss.pending = None
    asked = question
    if waiting_clarify and not from_example:
        asked = f"{last['asked']} (추가 조건: {question})"
    with st.chat_message("user"):
        st.markdown(question)
        if asked != question:
            st.caption(f"→ 이렇게 물어봤어요: {asked}")
    with st.chat_message("assistant", avatar=":material/query_stats:"):
        with st.spinner("지표 정의를 찾고 쿼리를 만드는 중…"):
            resp = call_ask(asked, version)
        resp.setdefault("version", version)
        render_answer(resp, str(len(ss.history)))
    ss.history.append({"question": question, "asked": asked, "resp": resp})
    ss.spent += resp.get("cost_usd") or 0.0
    ss.count += 1
    ss.chain = True
    st.rerun()
