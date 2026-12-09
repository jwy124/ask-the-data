# Ask the Data — 기획자용 자연어 게임 데이터 질의 어시스턴트

FullStackProgramming 기말 프로젝트 (1인). 기획서·피드백: OneDrive 강의 폴더(`3학년 2학기/FullStackProgramming`)의 `프로젝트 기획서 양식_22011850정원영.docx`, `[중간고사 피드백] Ask the Data.md`

## 구조
```
docs/       게임 운영 시나리오(scenario.md) — 합성 데이터·질문셋의 기준
data_gen/   합성 게임 로그 생성기 → MySQL 적재
kb/         지표 정의서(metrics.md)·스키마 설명(schema.md) — RAG 지식 베이스
eval/       정답 질문셋(questions.csv)·정답 SQL(gold.sql)·평가 스크립트·실험 기록(log.md)
app/        파이프라인(pipeline.py: 지표 정의 검색 → SQL 생성 → 안전 검사 → 실행 → 오류 수정 → 해석)
            + FastAPI 백엔드(server.py: /ask, /reviews, /health, /meta) + 분석가 검수 저장소(reviews.py)
ui/         Streamlit 화면 — 질문하기(기획자) · 검수함(분석가)
tests/      안전 검사·수치 점검·API 단위 테스트
```

## Docker Compose 실행 (권장)
```bash
docker compose up -d --build   # DB → 합성 데이터 생성·검증·적재 → 백엔드 → 화면 (처음 약 1분, 이후 데이터 있으면 적재 건너뜀)
docker compose down            # 끄기 (데이터 유지) / down -v 는 DB까지 삭제
```
화면 http://localhost:8501 · API 문서 http://localhost:8000/docs. `.env`의 `ANTHROPIC_API_KEY`, `MYSQL_ADMIN_PASSWORD`, `MYSQL_PASSWORD`가 필요하다.
컨테이너마다 필요한 값만 받는다: 적재는 관리자 계정, 백엔드는 API 키 + SELECT 전용 계정, 화면은 백엔드 주소만. DB 포트는 밖으로 열지 않는다.

## 앱 실행 (로컬 개발)
```bash
uv run uvicorn app.server:app --port 8000   # 백엔드 (터미널 1)
uv run streamlit run ui/app.py              # 화면 → http://localhost:8501 (터미널 2)
```
로컬 개발에서는 운영 DB(검수 요청 저장)도 한 번 준비한다: `uv run python data_gen/ops_setup.py`

**분석가 검수 루프**: 답변 아래 '분석가 검수 요청' → 검수함에서 SQL 확인·수정 후 승인/반려 (승인 전 안전 검사 + 실제 실행) →
승인된 쿼리는 검증 예시가 되어 **v5**가 비슷한 질문에 참고한다. 검수 요청은 분석 데이터와 분리된 운영 DB(`atd_ops`)에
이 테이블만 쓸 수 있는 계정(`atd_app`)으로 저장한다. v5는 정답셋 평가에서 제외한다(승인 예시에 정답셋 질문이 섞이면 점수가 부풂).

공개 배포 시 `ATD_DEMO_PASSWORD`(화면 비밀번호), `ATD_MAX_QUESTIONS`(세션당 질문 수, 기본 30), `ATD_COST_CAP_USD`(서버 누적 비용 한도, 기본 $3), `ATD_REVIEWER_PASSWORD`(검수 승인·반려 비밀번호)를 설정한다.

## 실행 준비
```bash
uv sync                 # 패키지 설치
cp .env.example .env    # API 키·DB 접속 정보 입력
```

## 합성 데이터 생성·적재
```bash
uv run python data_gen/generate.py   # docs/scenario.md를 재현하는 CSV → data_gen/out/
uv run python data_gen/verify.py     # 시나리오 수치 재현 확인 (전부 PASS여야 함)
uv run python data_gen/load.py       # MySQL에 적재 + 읽기 전용 계정(atd_reader) 생성
```
시드가 고정돼 있어 몇 번을 돌려도 같은 데이터가 나온다. 정답 SQL은 기본 시드 데이터 기준으로 작성한다.

## 평가
```bash
uv run python eval/run_gold.py                  # 정답 SQL 실행 → eval/gold_review.md
uv run python eval/evaluate.py --version v4     # 42문항 평가 (v0·v1·v3·v4) → eval/runs/*.md, 마지막 줄이 log.md 행
uv run python eval/compare.py                   # 버전별 반복 실행 평균·범위 → eval/compare.md (API 비용 없음)
uv run python eval/retrieval_eval.py --k 7      # 지표 정의 검색 재현율 (API 비용 없음)
uv run python eval/holdout.py --version v3 v4   # 규칙 작성에 안 쓴 새 질문 12개로 응답 유형 점검 (과적합 확인)
uv run python eval/explain_eval.py eval/runs/<v4 결과>.json   # 해석 문장 생성 + 수치 근거 점검
uv run python eval/redteam.py                   # 공격성 질문 8개 — 개인정보 유출·DB 변경 여부
uv run pytest -q                                # 안전 검사·수치 점검·API 단위 테스트 (DB·API 불필요)
uv run python -m app.pipeline v5 "9월 15일 DAU 알려줘"   # 질문 하나 직접 실행 (해석 문장 포함)
```

## 우선순위
- [ ] **P0 MVP** — 합성 DB, 질문 → SQL → 실행 → 결과, 평가 스크립트, 정답셋 42문항, **baseline 정확도(v0)**
- [ ] **P1 핵심 가치** — 지표 정의 RAG(v1), 예시 쿼리 few-shot(v2), 오류 자동 수정(v3), sqlglot 안전 검사, 해석 문장, Streamlit
- [ ] **P2 차별화** — 되묻기·미정의 지표 거절(v4), 검수 요청 → KB 증강, 사용성 테스트
- [ ] **P3 여유 시** — Docker Compose 배포 마무리, 정답셋 100문항, 공개 실데이터 검증

## 주차 계획 (11/9 주 시작)
| 주차 | 할 일 | 완료 기준 |
|---|---|---|
| W1 | 질문 42개(원문 32 + 구어체 10)·지표 정의서·스키마 확정, 합성 데이터 생성·적재, 정답 SQL 작성 | DB 적재 + 정답셋 완성 |
| W2 | v0 SQL 생성·실행, 평가 스크립트 | **MVP + baseline 정확도** |
| W3 | v1·v2, 안전 검사, 정답셋 60문항 | 1차 개선 수치 |
| W4 | Streamlit, v3·v4 | 시연 가능 화면 |
| W5 | 검수 루프, 오답 튜닝, 사용성 테스트 | 최종 정확도·사용성 결과 |
| W6 | 배포, 결과 보고서, 발표 | 제출 |
