"""Searches past problems and the guides in guides/. This is the R (retrieval) in RAG.

1. Chunk: every guide is cut at its headings. Every past problem is one chunk.
2. Embed: Google turns each chunk into a list of numbers. Texts with a similar meaning get similar numbers.
3. Search: by meaning (the numbers). If Google does not answer, by exact words.
"""

import hashlib
import logging
import math
import os
import re
import threading
from array import array
from collections import Counter
from dataclasses import dataclass
from operator import mul
from pathlib import Path

from .diary import Diary
from .redact import redact

CHUNK_CHARS = 900  # about 200 tokens: one topic, but enough text to understand it
MIN_SIMILARITY = 0.63  # for gemini-embedding-001, measured with tests/real_search.py. Another model needs another number
MIN_WORDS = 0.25  # without embeddings: the share of the question's words that a chunk must have
STOP_WORDS = set("a an and are as at be but by can did do does for from has have how i in is it its my no not of on or so that the then there this to was were what when which who why will with you your".split())
log = logging.getLogger("agent5g")


@dataclass
class Chunk:
    key: str
    app: str | None  # None: a guide, useful for every app
    title: str
    text: str
    vector: array | None = None
    cause: str = ""  # only for a past problem

    @property
    def full(self) -> str:
        """The title is searched too, so a chunk still makes sense when it stands alone."""
        return f"{self.title}\n{self.text}"

    def mark(self, model: str) -> str:
        """Changes when the text or the model changes. Then the chunk needs new numbers."""
        return hashlib.sha256(f"{model}\n{self.full}".encode()).hexdigest()


def cut_guide(name: str, text: str) -> list[Chunk]:
    """One chunk for each heading. A long part is cut between paragraphs, and the last paragraph is repeated, so no idea is cut in half."""
    top = name
    chunks: list[Chunk] = []
    for part in re.split(r"^(?=#{1,6} )", text, flags=re.M):
        heading = re.match(r"#{1,6} +(.+)", part)
        body = part[heading.end():] if heading else part
        if part.startswith("# "):
            top = heading.group(1).strip()
        title = f"Guide: {top}" if not heading or part.startswith("# ") else f"Guide: {top}, {heading.group(1).strip()}"
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
        # A paragraph longer than a whole chunk is cut by length. That is rare.
        paragraphs = [p[i:i + CHUNK_CHARS] for p in paragraphs for i in range(0, len(p), CHUNK_CHARS)]
        now: list[str] = []
        pieces = []
        for p in paragraphs:
            if now and len("\n\n".join([*now, p])) > CHUNK_CHARS:
                pieces.append("\n\n".join(now))
                now = [now[-1]] if len(now[-1]) + len(p) <= CHUNK_CHARS else []
            now.append(p)
        if now:
            pieces.append("\n\n".join(now))
        chunks += [Chunk(f"guide:{name}:{len(chunks) + i}", None, title, redact(piece)) for i, piece in enumerate(pieces)]
    return chunks


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9_]+", text.lower()) if w not in STOP_WORDS]


def word_scores(question: str, chunks: list[Chunk]) -> list[float]:
    """BM25, the classic formula of search engines. Rare words count more, and long texts get no advantage."""
    texts = [Counter(words(c.full)) for c in chunks]
    average = sum(t.total() for t in texts) / max(len(texts), 1) or 1
    scores = [0.0] * len(chunks)
    for word in set(words(question)):
        having = sum(word in t for t in texts)
        rare = math.log(1 + (len(texts) - having + 0.5) / (having + 0.5))
        for i, t in enumerate(texts):
            scores[i] += rare * t[word] * 2.2 / (t[word] + 1.2 * (0.25 + 0.75 * t.total() / average))
    return scores


def similar(a: array, b: array) -> float:
    """Cosine similarity: 1 means the same direction. The numbers are saved with length 1, so multiplying is enough."""
    return sum(map(mul, a, b))


def length_one(numbers) -> array:
    size = math.sqrt(sum(n * n for n in numbers)) or 1
    return array("f", (n / size for n in numbers))


def make_embedder():
    """The one place that chooses the embedding model. Change it in .env."""
    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    name = os.environ.get("EMBEDDING_MODEL") or "gemini-embedding-001"
    return GoogleGenerativeAIEmbeddings(model=name, output_dimensionality=768, client_args={"timeout": 10})


class Memory:
    def __init__(self, diary: Diary, guides: Path | None = None, embedder=None):
        self.diary, self.guides, self.embedder = diary, guides, embedder
        self.model = getattr(embedder, "model", "none")
        self._lock = threading.Lock()

    def search(self, question: str, app: str | None = None, limit: int = 3) -> list[Chunk]:
        """The best chunks for a question, or an empty list if nothing fits. With an app name, other apps' problems stay out."""
        question = redact(question)[:1000]
        chunks = [c for c in self._load() if app is None or c.app in (None, app)]
        if not chunks or not words(question):
            return []
        scores = self._similarities(question, chunks)
        if scores is None:
            asked, scores = set(words(question)), word_scores(question, chunks)
            good = [i for i, c in enumerate(chunks) if len(asked & set(words(c.full))) / len(asked) >= MIN_WORDS]
        else:
            good = [i for i, score in enumerate(scores) if score >= MIN_SIMILARITY]
        order = sorted(good, key=lambda i: -scores[i])
        found: list[Chunk] = []
        for i in order:
            # The same problem may have happened ten times. One copy is enough.
            if not any(self._same(chunks[i], f) for f in found):
                found.append(chunks[i])
            if len(found) == limit:
                break
        return found

    @staticmethod
    def _same(a: Chunk, b: Chunk) -> bool:
        """Compares only the causes, because all past problems share the words around them."""
        x, y = set(words(a.cause)), set(words(b.cause))
        return bool(x and y) and a.app == b.app and len(x & y) / len(x | y) > 0.5

    def _similarities(self, question: str, chunks: list[Chunk]) -> list[float] | None:
        if self.embedder is None or any(c.vector is None for c in chunks):
            return None
        try:
            asked = length_one(self.embedder.embed_query(question))
        except Exception as error:
            log.warning("Searching by words only, the embedding model did not answer: %s", type(error).__name__)
            return None
        return [similar(asked, c.vector) for c in chunks]

    def _load(self) -> list[Chunk]:
        """Reads everything there is to know, and embeds only what is new or changed."""
        with self._lock:
            chunks = self._guides() + self._problems()
            if self.embedder is None:
                return chunks
            saved = self.diary.vectors()
            new = []
            for c in chunks:
                mark, numbers = saved.get(c.key, (None, None))
                if mark == c.mark(self.model):
                    c.vector = array("f", numbers)
                else:
                    new.append(c)
            if new:
                try:
                    for c, numbers in zip(new, self.embedder.embed_documents([c.full for c in new]), strict=True):
                        c.vector = length_one(numbers)
                except Exception as error:
                    log.warning("Could not embed %d texts: %s", len(new), type(error).__name__)
                    return chunks
                self.diary.save_vectors([(c.key, c.mark(self.model), c.vector.tobytes()) for c in new])
            self.diary.forget_vectors(set(saved) - {c.key for c in chunks})
            return chunks

    def _guides(self) -> list[Chunk]:
        files = sorted(self.guides.glob("*.md")) if self.guides and self.guides.is_dir() else []
        return [c for f in files for c in cut_guide(f.stem, f.read_text(encoding="utf-8"))]

    def _problems(self) -> list[Chunk]:
        """Only problems that are over and that the AI explained. A basic report has nothing to teach."""
        chunks = []
        for p in self.diary.explained():
            fixes = [f["action"] for f in p["fixes"] if f["result"] == "fixed"]
            end = f"A {fixes[-1]} by the agent fixed it." if fixes else "It ended without a fix by the agent, so a person or something else solved it."
            text = f"What was seen: {p['reason']}\nCause at that time: {p['cause']}\nAdvice at that time: {p['advice']}\nHow it ended: {end}"
            chunks.append(Chunk(f"problem:{p['id']}", p["app"], f"Past problem: {p['service']} in {p['app']}, {p['started'][:10]}", redact(text), cause=p["cause"]))
        return chunks
