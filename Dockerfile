# Ask the Data — 적재(loader)·백엔드(api)·화면(ui)이 같은 이미지를 쓰고 실행 명령만 다르다 (docker-compose.yml)

# 1) 빌드 단계: uv로 가상환경만 만든다 (uv 본체·다운로드 캐시는 최종 이미지에 들어가지 않음)
FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.24 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache

# 2) 실행 단계
FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8 PATH="/app/.venv/bin:$PATH"
RUN useradd --create-home appuser
WORKDIR /app
COPY --from=build /app/.venv ./.venv
COPY app ./app
COPY ui ./ui
COPY kb ./kb
COPY .streamlit ./.streamlit
COPY --chown=appuser data_gen ./data_gen
# ↑ 생성기가 data_gen/out에 CSV를 쓰므로 이 폴더만 실행 계정 소유. 나머지 코드는 읽기 전용

# 비밀 값(.env)은 이미지에 넣지 않는다 — 실행 시 docker-compose.yml이 환경 변수로 넘긴다
USER appuser
