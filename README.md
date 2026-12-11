# Ask the Data — 기획자용 자연어 게임 데이터 질의 어시스턴트

FullStackProgramming 기말 프로젝트 (1인). 기획서·피드백: OneDrive 강의 폴더(`3학년 2학기/FullStackProgramming`)의 `프로젝트 기획서 양식_22011850정원영.docx`, `[중간고사 피드백] Ask the Data.md`

## 처음 실행하는 분을 위한 안내 (평가용)

설치할 것은 **Docker Desktop** 하나이고, 준비할 값은 **Anthropic API 키** 하나다.
DB(MySQL)는 Docker가 컴퓨터 안에 새로 만들고 합성 데이터까지 자동으로 넣는다. 따로 설치하거나 비밀번호를 받아 올 필요가 없다.

### 1. 준비 (한 번만)
1. Docker Desktop 설치 후 실행: https://www.docker.com/products/docker-desktop/
   작업 표시줄의 고래 아이콘이 **Engine running** 상태가 될 때까지 기다린다.
2. 소스코드 내려받기 (둘 중 하나)
   - Git: `git clone https://github.com/jwy124/ask-the-data.git` 후 `cd ask-the-data`
   - ZIP: 저장소 페이지 **Code → Download ZIP** → 압축 해제 → 그 폴더에서 터미널(PowerShell) 열기
3. 설정 파일 만들기: 예시 파일을 복사한다.
   ```powershell
   copy .env.example .env          # Windows PowerShell
   # cp .env.example .env          # macOS / Linux
   ```
4. 메모장 등으로 `.env`를 열어 첫 값만 채운다.
   ```
   ANTHROPIC_API_KEY=sk-ant-...    ← 받은 API 키 붙여넣기
   ```
   DB 비밀번호 칸(`MYSQL_*_PASSWORD`)은 예시 값이 이미 들어 있다. 이 값으로 DB 계정이 **새로 만들어지므로** 그대로 둬도 된다.

### 2. 실행
```powershell
docker compose up -d --build
```
- 처음에는 이미지 빌드와 데이터 생성·적재 때문에 3~5분 걸린다. 다음부터는 수십 초면 된다.
- 진행 상황 확인: `docker compose ps`. `api`·`ui`가 `running (healthy)`가 되면 준비 완료다. `loader`는 데이터를 넣고 `exited (0)`으로 끝나는 게 정상이다.
- 브라우저에서 **http://localhost:8501** 접속

### 3. 써 보기
| 해 볼 것 | 입력 예시 | 기대 동작 |
|---|---|---|
| 일반 질문 | `8월 국가별 결제율 보여줘` | 해석 문장 + 차트 + 표, 아래 펼치기에 생성 SQL·지표 정의 |
| 기간 비교 | `여름 이벤트 기간 DAU를 직전 2주와 비교해줘` | 두 기간 수치와 증감 |
| 모호한 질문 | `8월 신규 유저 몇 명이야?` | '가입 기준 / 첫 접속 기준' 선택지로 되물음 → 하나 고르면 답함 |
| 없는 지표 | `7월 가입자 LTV 알려줘` | 숫자를 지어내지 않고 거절, 비슷한 지표 안내 |
| 분석가 검수 | 답변 아래 **분석가 검수 요청** → 왼쪽 메뉴 **검수함** | SQL 확인·수정 후 승인. 그다음 비슷한 질문(예: `9월 …`)에 '검증 쿼리 참고' 표시 |

데이터는 가상의 모바일 RPG 2026-07-01 ~ 09-28 기록이다. 오늘 날짜는 2026-09-29로 고정돼 있어 '지난달'은 8월을 뜻한다.

### 4. 끄기
```powershell
docker compose down        # 끄기 (데이터 유지)
docker compose down -v     # DB까지 완전히 삭제
```

### 문제가 생기면
| 증상 | 해결 |
|---|---|
| `.env에 ANTHROPIC_API_KEY를 넣어 주세요` | `.env` 파일이 프로젝트 폴더 안에 있는지, 키 앞뒤에 공백·따옴표가 없는지 확인 |
| `failed to connect to the docker API` | Docker Desktop이 아직 켜지는 중이다. Engine running이 된 뒤 다시 실행 |
| `port is already allocated` (8000 또는 8501) | 그 포트를 쓰는 다른 프로그램을 끄고 다시 실행 |
| `loader` 오류: `Access denied for user 'root'` | 한 번 실행한 뒤 `.env`의 DB 비밀번호를 바꾼 경우다. `docker compose down -v`로 DB를 지우고 다시 실행 |
| 답변 대신 `처리 중 오류: AuthenticationError` (또는 `PermissionDenied`·`RateLimit`) | 키가 맞는지, 크레딧이 남아 있는지 확인. 키를 고친 뒤 `docker compose up -d` |
| 화면에 `백엔드에 연결할 수 없어요` | `api`가 아직 준비 중이다. `docker compose ps`에서 healthy가 될 때까지 기다린 뒤 새로고침 |
| `데모 비용 한도에 도달` | 서버 누적 비용이 `ATD_COST_CAP_USD`(기본 $3)를 넘었다. `.env`에서 값을 올리고 `docker compose up -d` |
| 로그 보기 | `docker compose logs loader` / `docker compose logs api` |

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
화면 http://localhost:8501 · API 문서 http://localhost:8000/docs. `.env`에 `ANTHROPIC_API_KEY`가 필요하다 (DB 비밀번호는 `.env.example`의 예시 값으로 새 DB 계정이 만들어진다 — 위 안내 참고).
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
