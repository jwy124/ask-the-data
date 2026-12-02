"""결과 해석 문장 — SQL 결과 표를 기획자가 바로 읽을 수 있는 1~2문장으로 바꾼다.

- 모델 호출은 effort low (짧은 요약이라 깊은 추론이 필요 없고, 응답 시간을 줄인다)
- 문장 속 숫자가 결과 표에 근거하는지 자동 점검한다 (ungrounded_numbers). 표의 값, 두 값의 차이·비율,
  질문·SQL에 이미 있는 숫자만 근거로 인정한다. 휴리스틱이라 걸린 문장은 사람이 확인한다.
"""
from __future__ import annotations

import itertools
import re

import pandas as pd

from app import llm

MAX_ROWS_SHOWN = 40

SYSTEM = """당신은 게임 데이터 분석 결과를 SQL을 모르는 기획자에게 설명합니다.
질문과 실행 결과 표를 보고, 질문에 대한 답을 1~2문장의 한국어 해요체로 쓰세요.

- 결론부터: '올랐어?'처럼 묻는 질문이면 '네, 올랐어요' / '아니요'로 시작합니다.
- 숫자는 결과 표에 있는 값을 쓰고, 계산은 두 값의 차이나 비율 정도만 직접 합니다. 표에 없는 수치를 만들지 마세요.
- 큰 숫자는 '14,649,420원'처럼 쉼표로 쓰거나 '약 1,465만 원'처럼 만 단위로 어림합니다. '30만 2,738원'처럼 섞어 쓰지 마세요.
- 행이 많으면 최댓값·최솟값·전체 흐름처럼 핵심만 말합니다.
- 원인을 단정하지 마세요 ('패치 때문에' X → '패치 후 더 높아요' O).
- 쿼리의 가정·한계는 화면에 따로 표시되니 반복하지 마세요. 문장만 출력합니다."""


def table_text(df: pd.DataFrame) -> str:
    shown = df.head(MAX_ROWS_SHOWN)
    out = shown.to_csv(index=False)
    if len(df) > MAX_ROWS_SHOWN:
        out += f"... (총 {len(df)}행 중 {MAX_ROWS_SHOWN}행만 표시)\n"
    return out


def explain(question: str, df: pd.DataFrame, assumptions: str = "") -> dict:
    """반환: {text, ungrounded, usage, cost_usd, llm_sec}"""
    if df is None or df.empty:
        return {"text": "조건에 맞는 데이터가 없어요.", "ungrounded": [], "usage": {}, "cost_usd": 0.0, "llm_sec": 0.0}
    user = f"질문: {question}\n"
    if assumptions:
        user += f"쿼리의 가정: {assumptions}\n"
    user += f"\n결과 표 (CSV, 총 {len(df)}행):\n{table_text(df)}"
    r = llm.text(SYSTEM, user)
    return {**r, "ungrounded": ungrounded_numbers(r["text"], df, question)}


# ── 수치 근거 점검 ────────────────────────────────────────────────────
_UNIT = {"천": 1e3, "만": 1e4, "억": 1e8}
_NUM = re.compile(r"(?<![A-Za-z\d.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\s*(천|만|억)?")
_CODE = re.compile(r"[A-Za-z]+\d+(?:\.\d+)*")  # D7, v1.3, M15 같은 이름은 숫자가 아님


def _parse(text: str) -> list[tuple[float, float]]:
    """[(값, 반올림 허용 오차)] — 허용 오차는 적힌 자릿수의 절반
    (64.0 → ±0.05, 약 9,400 → ±50, 약 1,465만 → ±5천)"""
    text = _CODE.sub(" ", text)
    out = []
    for m in _NUM.finditer(text):
        dec = m.group(2) or ""
        digits = m.group(1).replace(",", "")
        unit = _UNIT.get(m.group(3) or "", 1)
        v = float(digits + ("." + dec if dec else "")) * unit
        place = 10 ** -len(dec) if dec else 10 ** (len(digits) - len(digits.rstrip("0")) if v else 0)
        out.append((v, 0.5 * place * unit + 1e-9))
    return out


def numbers_in(text: str) -> list[float]:
    return [v for v, _ in _parse(text)]


def _cells(df: pd.DataFrame) -> tuple[list[float], list[float]]:
    """(숫자 셀, 날짜·문자열 속 숫자). 뒤쪽은 그대로 인용만 인정하고 차이·비율 계산에는 쓰지 않는다."""
    nums, other = [], []
    for v in df.head(MAX_ROWS_SHOWN).to_numpy().ravel():
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v:
            nums.append(float(v))
        else:  # 2026-08-20 → 2026, 8, 20
            other += numbers_in(str(v))
    return nums, other


def ungrounded_numbers(text: str, df: pd.DataFrame, question: str = "") -> list[float]:
    """해석 문장의 숫자 중 결과 표·질문으로 설명되지 않는 것"""
    nums, other = _cells(df)
    cands = set(nums) | set(other) | {float(len(df))}
    for a, b in itertools.combinations(nums[:80], 2):
        cands |= {abs(a - b)}
        if a and b:
            cands |= {a / b, b / a, abs(a - b) / abs(b) * 100, abs(a - b) / abs(a) * 100}
    context = set(numbers_in(question))
    bad = []
    for n, tol in _parse(text):
        if n in context or (n == int(n) and n <= 31):  # 질문의 숫자, 날짜·개수 같은 작은 정수
            continue
        # 문장에 적힌 단위로 비교 (비율 0.52 ↔ 52%, 52% ↔ 0.52)
        if not any(abs(c * s - n) <= tol for c in cands for s in (1, 100, 0.01)):
            bad.append(n)
    return bad
