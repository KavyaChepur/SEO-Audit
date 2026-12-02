"""Tiny retrieval step (the "R" in RAG) over the curated SEO guidance file.

Why: a small LLM asked "how do I fix this?" will happily invent thresholds or
outdated advice. Giving it only the 4 most relevant vetted paragraphs keeps the
action list consistent with the rules the crawler measured.

Why TF-IDF and not embeddings: the knowledge base is ~12 paragraphs. TF-IDF is
deterministic, needs no model download or API key, and is easy to test.
"""
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

KB_PATH = Path(__file__).parent / "knowledge" / "seo_guidelines.md"

_STOPWORDS = set("""a an and are as at be because but by can for from has have if in into is it its
of on or so that the their them these this to was were which with without you your page pages
""".split())


def _tokens(text: str) -> list:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOPWORDS and len(w) > 1]


@dataclass
class Chunk:
    title: str
    text: str


class KnowledgeBase:
    def __init__(self, markdown: str):
        self.chunks = []
        for part in markdown.split("\n## ")[1:]:
            title, _, body = part.partition("\n")
            self.chunks.append(Chunk(title.strip(), " ".join(body.split())))
        docs = [Counter(_tokens(c.title + " " + c.title + " " + c.text)) for c in self.chunks]  # title counts double
        df = Counter(t for d in docs for t in d)
        n = len(docs)
        self._idf = {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}
        self._vectors = [self._vec(d) for d in docs]

    @classmethod
    def load(cls, path: Path = KB_PATH) -> "KnowledgeBase":
        return cls(path.read_text(encoding="utf-8"))

    def _vec(self, counts: Counter) -> dict:
        v = {t: c * self._idf.get(t, 0.0) for t, c in counts.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / norm for t, x in v.items()}

    def retrieve(self, query: str, k: int = 4) -> list:
        q = self._vec(Counter(_tokens(query)))
        scored = [(sum(w * vec.get(t, 0.0) for t, w in q.items()), i) for i, vec in enumerate(self._vectors)]
        scored.sort(key=lambda s: (-s[0], s[1]))
        return [self.chunks[i] for score, i in scored[:k] if score > 0]
