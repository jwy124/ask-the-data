"""검수 요청·검증 예시 테스트 — 예시 검색(순수 함수)과 검수 API(저장소를 가짜로 바꿈). DB·API 없이 동작."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app import reviews, server
from app.reviews import Example, search_examples

EXAMPLES = [
    Example(1, "9월 플랫폼별 ARPPU 비교해줘", "SELECT 1", ""),
    Example(2, "7월 가입자의 유입 채널별 D7 리텐션은?", "SELECT 2", ""),
    Example(3, "추석 이벤트 기간 재화 상품 일평균 매출을 직전 2주와 비교해줘", "SELECT 3", ""),
]


def test_search_finds_similar_question():
    got = search_examples("8월 플랫폼별 ARPPU 비교해줘", EXAMPLES)
    assert got and got[0].review_id == 1


def test_search_ignores_unrelated_question():
    assert search_examples("길드 활동률 추이 보여줘", EXAMPLES) == []


def test_search_returns_at_most_k():
    many = EXAMPLES + [Example(4, "9월 플랫폼별 ARPPU 알려줘", "SELECT 4", "")]
    assert len(search_examples("9월 플랫폼별 ARPPU 비교", many, k=2)) == 2


def test_review_api(monkeypatch):
    calls = {}
    monkeypatch.setattr(reviews, "create", lambda *a: calls.setdefault("create", a) and 7)
    monkeypatch.setattr(reviews, "decide", lambda rid, st, note, sql: {"review_id": rid, "status": st})
    monkeypatch.setattr(server, "REVIEWER_PASSWORD", "pw")
    c = TestClient(server.app)

    r = c.post("/reviews", json={"question": "q", "asked": "q", "version": "v5", "sql": "SELECT 1"})
    assert r.status_code == 200 and r.json()["review_id"] == 7

    body = {"status": "approved", "reviewer_note": "확인"}
    assert c.post("/reviews/7/decision", json=body).status_code == 401            # 비밀번호 없음
    assert c.post("/reviews/7/decision", json=body, headers={"X-Reviewer-Password": "x"}).status_code == 401
    ok = c.post("/reviews/7/decision", json=body, headers={"X-Reviewer-Password": "pw"})
    assert ok.status_code == 200 and ok.json()["status"] == "approved"
    assert c.post("/reviews/7/decision", json={"status": "maybe"},
                  headers={"X-Reviewer-Password": "pw"}).status_code == 422


def test_review_error_maps_to_400(monkeypatch):
    def bad(*a):
        raise reviews.ReviewError("안전 검사 실패: DROP")
    monkeypatch.setattr(reviews, "decide", bad)
    monkeypatch.setattr(server, "REVIEWER_PASSWORD", "")
    r = TestClient(server.app).post("/reviews/1/decision", json={"status": "approved", "approved_sql": "DROP TABLE users"})
    assert r.status_code == 400 and "안전 검사" in r.json()["detail"]


def test_v5_puts_examples_between_definitions_and_question(monkeypatch):
    from app import pipeline
    monkeypatch.setattr(reviews, "search_examples", lambda q: [Example(9, "9월 플랫폼별 ARPPU 비교해줘",
                                                                       "SELECT 9", "결제 유저 기준 확인")])
    q = "8월 플랫폼별 ARPPU 질문: 비교"           # 질문 안에 '질문: '이 있어도 위치가 맞아야 한다
    msg, _ = pipeline.user_message(q, "v5")
    out, exs = pipeline.with_examples(msg, q)
    assert [e.review_id for e in exs] == [9]
    assert out.index("</metric_definitions>") < out.index("<verified_examples>") < out.index(f"질문: {q}")
    assert out.endswith(f"질문: {q}") and "분석가 메모: 결제 유저 기준 확인" in out


def test_v4_and_below_never_use_examples():
    from app import pipeline
    assert all("examples" not in pipeline.FEATURES[v] for v in ("v0", "v1", "v3", "v4"))
