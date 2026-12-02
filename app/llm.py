"""Claude 호출 — 질문 하나를 {action, sql, message} JSON으로 받는다."""
from __future__ import annotations

import json
import time

import anthropic

from app import config

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["sql", "clarify", "refuse"]},
        "sql": {"type": "string", "description": "action=sql일 때 실행할 MySQL SELECT 1개, 아니면 빈 문자열"},
        "message": {"type": "string", "description": "clarify면 되묻는 질문, refuse면 이유와 대안, sql이면 빈 문자열 가능"},
    },
    "required": ["action", "sql", "message"],
    "additionalProperties": False,
}

_client: anthropic.Anthropic | None = None


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


def generate(system: str, messages: list | str) -> dict:
    """반환: {action, sql, message, usage{...}, cost_usd, llm_sec, model, content}
    content = 응답 블록 원본. 대화를 이어갈 때(v3 오류 수정) assistant 메시지로 그대로 돌려준다."""
    if isinstance(messages, str):
        messages = [{"role": "user", "content": messages}]
    t0 = time.perf_counter()
    resp = client().beta.messages.create(
        model=config.MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",                      # 안전 분류기 거절 시 서버가 대체 모델로 재시도
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        output_config={"effort": config.EFFORT, "format": {"type": "json_schema", "schema": RESPONSE_SCHEMA}},
        messages=messages,
    )
    llm_sec = time.perf_counter() - t0

    u = resp.usage
    usage = {
        "input": u.input_tokens,
        "output": u.output_tokens,
        "cache_read": u.cache_read_input_tokens or 0,
        "cache_write": u.cache_creation_input_tokens or 0,
    }
    cost = sum(usage[k] * config.PRICE[k] for k in usage) / 1e6

    if resp.stop_reason == "refusal":
        out = {"action": "refuse", "sql": "", "message": "(모델 안전 정책으로 응답 거절)"}
    elif resp.stop_reason == "max_tokens":
        out = {"action": "error", "sql": "", "message": "응답이 max_tokens에서 잘림"}
    else:
        text = next(b.text for b in resp.content if b.type == "text")
        out = json.loads(text)
    return {**out, "usage": usage, "cost_usd": cost, "llm_sec": llm_sec, "model": resp.model, "content": resp.content}


def text(system: str, user: str, effort: str = "low", max_tokens: int = 2000) -> dict:
    """자유 형식 텍스트 응답 (해석 문장용). 반환: {text, usage, cost_usd, llm_sec}"""
    t0 = time.perf_counter()
    resp = client().beta.messages.create(
        model=config.MODEL,
        max_tokens=max_tokens,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=system,
        output_config={"effort": effort},
        messages=[{"role": "user", "content": user}],
    )
    u = resp.usage
    usage = {"input": u.input_tokens, "output": u.output_tokens,
             "cache_read": u.cache_read_input_tokens or 0, "cache_write": u.cache_creation_input_tokens or 0}
    out = "".join(b.text for b in resp.content if b.type == "text").strip()
    if resp.stop_reason in ("refusal", "max_tokens") or not out:
        out = ""
    return {"text": out, "usage": usage, "cost_usd": sum(usage[k] * config.PRICE[k] for k in usage) / 1e6,
            "llm_sec": time.perf_counter() - t0}
