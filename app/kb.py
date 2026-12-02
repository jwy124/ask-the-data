"""지식 베이스(kb/) 로드와 검색 — v1 지표 정의 RAG.

- 검색 단위: 지표 1개(### Mxx) + 미정의 지표 1행
- 검색 방식: 한국어 글자 2-gram + 영숫자 단어 BM25 (지식 베이스가 작고 '동의어' 칸이 있어 키워드 검색이 잘 맞는다)
- 스키마 설명(kb/schema.md)은 검색하지 않고 통째로 넣는다. 단, 정답 수치가 적힌 '심어 둔 패턴' 절은 뺀다.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from app.config import ROOT

KB = ROOT / "kb"


@dataclass(frozen=True)
class Chunk:
    id: str      # M01 … / X-LTV …
    title: str
    text: str


def load_chunks() -> list[Chunk]:
    md = (KB / "metrics.md").read_text(encoding="utf-8")
    chunks = []
    for m in re.finditer(r"^### (M\d{2}) (.+?)\n(.*?)(?=^### |^## |\Z)", md, re.S | re.M):
        mid, title, body = m.group(1), m.group(2).strip(), m.group(3).strip()
        chunks.append(Chunk(mid, title, f"### {mid} {title}\n{body}"))
    undefined = md.split("## 정의되지 않은 지표", 1)[1]
    for row in re.findall(r"^\| (?!요청|---)(.+?) \| (.+?) \| (.+?) \|$", undefined, re.M):
        name, why, alt = (c.strip() for c in row)
        chunks.append(Chunk(f"X-{name}", name,
                            f"### 정의되지 않은 지표: {name}\n- 이유: {why}\n- 요청 시 거절하고 제안할 지표: {alt}"))
    return chunks


def schema_notes() -> str:
    """kb/schema.md에서 '심어 둔 패턴' 절(정답 수치 포함)과 문서 링크 줄을 뺀 컬럼 설명."""
    md = (KB / "schema.md").read_text(encoding="utf-8")
    md = re.sub(r"^## 심어 둔 패턴.*?(?=^## )", "", md, flags=re.S | re.M)
    return "\n".join(l for l in md.splitlines() if "scenario.md" not in l).strip()


# ── BM25 ─────────────────────────────────────────────────────────────
def tokens(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[0-9a-z]+|[가-힣]+", text.lower()):
        if re.match(r"[가-힣]", w):
            out += [w[i:i + 2] for i in range(len(w) - 1)] or [w]
        else:
            out.append(w)
    return out


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.tf = [Counter(tokens(d)) for d in docs]
        self.len = [sum(t.values()) for t in self.tf]
        self.avg = sum(self.len) / len(self.len)
        df = Counter(w for t in self.tf for w in t)
        n = len(docs)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}
        self.k1, self.b = k1, b

    def scores(self, query: str) -> list[float]:
        q = tokens(query)
        out = []
        for tf, ln in zip(self.tf, self.len):
            s = 0.0
            for w in q:
                if w in tf:
                    f = tf[w]
                    s += self.idf[w] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * ln / self.avg))
            out.append(s)
        return out


@lru_cache(maxsize=1)
def _index() -> tuple[list[Chunk], BM25]:
    chunks = load_chunks()
    return chunks, BM25([c.text for c in chunks])


def search(query: str, k: int = 5) -> list[Chunk]:
    chunks, bm = _index()
    sc = bm.scores(query)
    order = sorted(range(len(chunks)), key=lambda i: -sc[i])
    return [chunks[i] for i in order[:k] if sc[i] > 0]
