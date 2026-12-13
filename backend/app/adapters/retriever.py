"""Hybrid retrieval. Both adapters return chunk ids; content comes from the same synthetic corpus."""
from __future__ import annotations

import math
import re
from collections import Counter

from ..knowledge import Chunk

STOPWORDS = set(
    "a an and are as at be been but by can do does for from get got has have how i if in is it its me my of on or our "
    "please so that the their there this to was we what when where which will with you your am need want know about "
    "tell help give would could should not no any all many much long take there some also just only who why may "
    "might must they them he she his her we us an one someone anyone happen happens ok okay during till until sit think feel here don doesn didn isn".split()
)


def tokenize(text: str) -> list[str]:
    text = text.lower().replace("wi-fi", "wifi").replace("b.tech", "btech").replace("\u2019", "'")
    text = re.sub(r"'(t|s|m|d|re|ve|ll)\b", "", text)
    tokens = []
    for token in re.findall(r"[a-z0-9]+", text):
        if token in STOPWORDS:
            continue
        for suffix in ("ing", "ed", "s"):
            if len(token) > len(suffix) + (2 if suffix == "s" else 3) and token.endswith(suffix):
                token = token[: -len(suffix)]
                break
        if len(token) > 4 and token.endswith("e"):  # "calculate" and "calculated" must match
            token = token[:-1]
        tokens.append(token)
    return tokens


def _searchable(chunk: Chunk) -> str:
    return " ".join([chunk.title, chunk.section_title, " ".join(chunk.tags).replace("_", " "), *chunk.keywords, chunk.text])


class LocalRetriever:
    """Offline stand-in: BM25 for keyword search, character trigrams for the 'dense' leg."""

    min_score = 0.45  # supported demo queries score above 0.7, unsupported ones below 0.3

    def __init__(self, chunks):
        self.chunks = {c.id: c for c in chunks}
        self.tokens = {c.id: Counter(tokenize(_searchable(c))) for c in chunks}
        self.df = Counter(t for counts in self.tokens.values() for t in counts)
        self.avg_len = sum(sum(c.values()) for c in self.tokens.values()) / max(len(self.tokens), 1)
        self.grams = {c.id: self._trigrams(_searchable(c)) for c in chunks}
        self.focus = {c.id: set(tokenize(" ".join([c.section_title, *c.keywords]))) for c in chunks}

    def _idf(self, token: str) -> float:
        n, df = len(self.chunks), self.df.get(token, 0)
        return math.log(1 + (n - df + 0.5) / (df + 0.5))

    @staticmethod
    def _trigrams(text: str) -> Counter:
        joined = f" {' '.join(tokenize(text))} "
        return Counter(joined[i : i + 3] for i in range(len(joined) - 2))

    def _top(self, scores: dict[str, float], k: int) -> list[str]:
        return [cid for cid, score in sorted(scores.items(), key=lambda x: (-x[1], x[0])) if score > 0][:k]

    def sparse(self, query: str, category: str, k: int = 10) -> list[str]:
        scores = {}
        for cid, chunk in self.chunks.items():
            if chunk.category != category:
                continue
            counts, length = self.tokens[cid], sum(self.tokens[cid].values())
            scores[cid] = sum(
                self._idf(t) * counts[t] * 2.2 / (counts[t] + 1.2 * (0.25 + 0.75 * length / self.avg_len))
                for t in set(tokenize(query))
                if t in counts
            )
        return self._top(scores, k)

    def dense(self, query: str, category: str, k: int = 10) -> list[str]:
        q = self._trigrams(query)
        norm_q = math.sqrt(sum(v * v for v in q.values())) or 1
        scores = {}
        for cid, chunk in self.chunks.items():
            if chunk.category != category:
                continue
            grams = self.grams[cid]
            norm = math.sqrt(sum(v * v for v in grams.values())) or 1
            scores[cid] = sum(v * grams[g] for g, v in q.items()) / (norm_q * norm)
        return self._top(scores, k)

    def rerank(self, query: str, chunks: list[Chunk], top_n: int) -> list[tuple[str, float]]:
        """Score = IDF-weighted share of query terms the chunk covers. Matches in the heading or keywords rank first."""
        terms = set(tokenize(query))
        total = sum(self._idf(t) for t in terms) or 1

        def share(c: Chunk, words) -> float:
            return sum(self._idf(t) for t in terms if t in words) / total

        ordered = sorted(chunks, key=lambda c: -(share(c, self.tokens[c.id]) + share(c, self.focus[c.id])))
        return [(c.id, share(c, self.tokens[c.id])) for c in ordered[:top_n]]


class PineconeRetriever:
    """Document index with integrated dense and sparse embedding (API 2026-07)."""

    # Measured on the demo questions with bge-reranker-v2-m3: right matches scored 0.008 and up, questions with
    # no answer 0.005 and under. A small sample and a narrow gap, so re-check after changing data or model.
    min_score = 0.007

    def __init__(self, settings):
        from pinecone import Pinecone

        self.settings = settings
        self.pc = Pinecone(api_key=settings.pinecone_api_key)
        self.index = self.pc.index(name=settings.pinecone_index)

    def _search(self, kind: str, query: str, category: str, k: int) -> list[str]:
        response = _retry(lambda: self.index.documents.search(
            namespace=self.settings.pinecone_namespace,
            top_k=k,
            score_by=[{"type": kind, "fields": ["chunk_text"], "query": query}],
            filter={"category": {"$eq": category}},
            include_fields=["category"],
            timeout=self.settings.pinecone_timeout,
        ))
        return [match.id for match in response.matches]

    def dense(self, query: str, category: str, k: int = 10) -> list[str]:
        return self._search("embed", query, category, k)

    def sparse(self, query: str, category: str, k: int = 10) -> list[str]:
        return self._search("sparse_embed", query, category, k)

    def rerank(self, query: str, chunks: list[Chunk], top_n: int) -> list[tuple[str, float]]:
        result = _retry(lambda: self.pc.inference.rerank(
            model=self.settings.pinecone_rerank_model,
            query=query,
            documents=[{"id": c.id, "chunk_text": _as_read_by_reranker(c, query)} for c in chunks],
            rank_fields=["chunk_text"],
            top_n=min(top_n, len(chunks)),
            return_documents=False,
            parameters={"truncate": "END"},
        ))
        return [(chunks[row.index].id, float(row.score)) for row in result.data]


def _words(text: str) -> str:
    return f" {' '.join(re.findall(r'[a-z0-9]+', text.lower()))} "


def _as_read_by_reranker(chunk: Chunk, query: str) -> str:
    """A section's text, plus any of its other names that the student used.

    The reranker cannot know that our "hall ticket" is also an "admit card", and scores the right section as unrelated.
    Only keywords found in the question are added: adding them all would move every score, and the lowest passing
    score (min_score) was measured without them.
    """
    text = f"{chunk.title}. {chunk.section_title}.\n{chunk.text}"
    asked = _words(query)
    used = [keyword for keyword in chunk.keywords if _words(keyword) in asked]
    return f"{text}\nAlso called: {', '.join(used)}." if used else text


def _retry(call, attempts: int = 3):
    import time

    for attempt in range(attempts):
        try:
            return call()
        except Exception:
            if attempt == attempts - 1:
                raise
            time.sleep(0.5 * (attempt + 1))
