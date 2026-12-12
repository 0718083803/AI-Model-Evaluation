"""Small local BM25 retriever for the education-integrated evaluation mode.

Corpus = approved documents of learning-material types only. Exam papers and marking schemes
are excluded so answers cannot leak into the context."""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..orm import Document, ExtractedPage

RETRIEVAL_TYPES = {"textbook", "teacher_notes", "study_guide", "syllabus", "revision_material", "other_educational"}
STOP = set("the a an and or of to in is are was were be for on with as by at this that it from which what how why give state "
           "explain describe list name any two three four marks".split())


def _tok(t: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", t.lower()) if w not in STOP and len(w) > 2]


@dataclass
class Chunk:
    doc_id: str
    page: int
    text: str
    tf: Counter
    length: int


class Retriever:
    def __init__(self, chunks: list[Chunk]) -> None:
        self.chunks = chunks
        self.N = len(chunks)
        self.avgdl = sum(c.length for c in chunks) / self.N if self.N else 0
        df: Counter[str] = Counter()
        for c in chunks:
            df.update(c.tf.keys())
        self.idf = {t: math.log(1 + (self.N - n + 0.5) / (n + 0.5)) for t, n in df.items()}

    @classmethod
    def build(cls, session: Session, subject: str | None = None) -> "Retriever":
        docs = list(session.scalars(select(Document).where(Document.review_status == "approved")))
        chunks: list[Chunk] = []
        for d in docs:
            cls_ = d.classifications[-1] if d.classifications else None
            if not cls_ or cls_.doc_type not in RETRIEVAL_TYPES:
                continue
            if subject and cls_.subject and cls_.subject != subject:
                continue
            for p in session.scalars(select(ExtractedPage).where(ExtractedPage.document_id == d.id)):
                for i in range(0, len(p.text), 1200):
                    piece = p.text[i : i + 1400]
                    toks = _tok(piece)
                    if toks:
                        chunks.append(Chunk(d.id, p.page_number, piece, Counter(toks), len(toks)))
        return cls(chunks)

    def search(self, query: str, k: int = 3, k1: float = 1.5, b: float = 0.75) -> list[Chunk]:
        q = _tok(query)
        if not q or not self.chunks:
            return []
        scored = []
        for c in self.chunks:
            s = 0.0
            for t in q:
                f = c.tf.get(t)
                if f:
                    s += self.idf.get(t, 0) * f * (k1 + 1) / (f + k1 * (1 - b + b * c.length / self.avgdl))
            if s > 0:
                scored.append((s, c))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [c for _, c in scored[:k]]
