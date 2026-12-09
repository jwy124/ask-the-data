"""검수함 페이지 (분석가) — 기획자가 올린 검수 요청을 확인하고, SQL을 고쳐 승인하거나 반려한다.
승인된 쿼리는 '검증된 예시 쿼리'가 되어 v5 파이프라인이 비슷한 질문에 참고한다."""
from __future__ import annotations

import os

import streamlit as st

from common import api, get_meta, to_df

REVIEWER_PASSWORD = os.environ.get("ATD_REVIEWER_PASSWORD", "")
STATUS_LABEL = {"pending": "대기", "approved": "승인", "rejected": "반려"}

st.markdown("## 검수함")
st.caption("기획자가 확인을 요청한 답변이에요. SQL과 결과를 검토해 승인하거나 반려하세요. "
           "승인할 때 SQL을 고칠 수 있고, 승인 전에 안전 검사와 실제 실행을 다시 거쳐요. "
           "승인된 쿼리는 v5에서 비슷한 질문의 예시로 쓰여요.")

with st.sidebar:
    st.title("Ask the Data")
    st.caption("분석가 검수함")
    pw = st.text_input("분석가 비밀번호", type="password", key="reviewer_pw") if REVIEWER_PASSWORD else ""
    if st.button("새로고침", icon=":material/refresh:", width="stretch"):
        st.rerun()
    if not get_meta():
        st.error("백엔드에 연결할 수 없어요.")

ok, counts = api("GET", "/reviews/counts")
if not ok:
    st.error(counts)
    st.stop()

cols = st.columns(3)
for col, s in zip(cols, ("pending", "approved", "rejected")):
    col.metric(STATUS_LABEL[s], f"{counts[s]}건")

headers = {"X-Reviewer-Password": pw} if pw else None


def decide(rid: int, status: str, note: str, sql: str | None) -> None:
    ok, body = api("POST", f"/reviews/{rid}/decision", headers=headers,
                   json={"status": status, "reviewer_note": note, "approved_sql": sql})
    if ok:
        st.session_state["flash"] = (f"#{rid} {STATUS_LABEL[status]} 완료", body.get("approved_preview"))
        st.rerun()
    else:
        st.error(body)


if "flash" in st.session_state:
    msg, preview = st.session_state.pop("flash")
    st.success(msg, icon=":material/check_circle:")
    if preview:
        st.caption("승인한 SQL 실행 결과 (상위 20행)")
        st.dataframe(to_df(preview["columns"], preview["rows"]), hide_index=True, width="stretch")

tab_p, tab_a, tab_r = st.tabs([f"대기 {counts['pending']}", f"승인 · 검증 쿼리 {counts['approved']}",
                               f"반려 {counts['rejected']}"])

with tab_p:
    ok, items = api("GET", "/reviews", params={"status": "pending"})
    if ok and not items:
        st.info("대기 중인 검수 요청이 없어요. 질문하기 화면에서 답변 아래 '분석가 검수 요청'을 눌러 보세요.")
    for it in items if ok else []:
        rid = it["review_id"]
        with st.container(border=True):
            st.markdown(f"**#{rid} · {it['question']}**")
            meta_line = f"{it['created_at']} · {it['version']} · 지표 {it['metric_ids'] or '-'}"
            if it["asked"] != it["question"]:
                meta_line += f" · 실제 질의: {it['asked']}"
            st.caption(meta_line)
            if it.get("requester_note"):
                st.markdown(f":material/chat: 요청 메모 · {it['requester_note']}")
            if it.get("interpretation"):
                st.markdown(f"> {it['interpretation']}")
            if it.get("assumptions"):
                st.caption(f"가정 · {it['assumptions']}")
            res = it.get("result_json") or {}
            if res.get("rows"):
                st.dataframe(to_df(res["columns"], res["rows"]), hide_index=True, width="stretch",
                             height=min(38 + 35 * len(res["rows"]), 250))
            sql = st.text_area("SQL (고쳐서 승인할 수 있어요)", it["sql_text"], height=200, key=f"sql_{rid}")
            note = st.text_input("검수 메모", key=f"rn_{rid}", placeholder="예) 기간 조건 확인함 / 분모를 활성 유저로 바꿔야 함")
            b = st.columns([1, 1, 4])
            if b[0].button("승인", key=f"ap_{rid}", type="primary", icon=":material/check:"):
                decide(rid, "approved", note, sql if sql.strip() != it["sql_text"].strip() else None)
            if b[1].button("반려", key=f"rj_{rid}", icon=":material/close:"):
                decide(rid, "rejected", note, None)

with tab_a:
    ok, items = api("GET", "/reviews", params={"status": "approved"})
    if ok and not items:
        st.info("아직 승인된 쿼리가 없어요.")
    for it in items if ok else []:
        changed = it["approved_sql"].strip() != it["sql_text"].strip().rstrip(";")
        with st.expander(f"#{it['review_id']} · {it['asked']}" + (" · SQL 수정 후 승인" if changed else "")):
            st.caption(f"승인 {it['reviewed_at']}" + (f" · {it['reviewer_note']}" if it.get("reviewer_note") else ""))
            st.code(it["approved_sql"], language="sql")

with tab_r:
    ok, items = api("GET", "/reviews", params={"status": "rejected"})
    if ok and not items:
        st.info("반려된 요청이 없어요.")
    for it in items if ok else []:
        with st.expander(f"#{it['review_id']} · {it['question']}"):
            st.caption(f"반려 {it['reviewed_at']}" + (f" · {it['reviewer_note']}" if it.get("reviewer_note") else ""))
            st.code(it["sql_text"], language="sql")
