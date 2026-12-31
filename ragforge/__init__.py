"""Small, in-memory retrieval with inspectable rank fusion."""

from bisect import bisect_right
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
import math
from pathlib import Path
import re
import unicodedata


@dataclass(frozen=True)
class Chunk:
    id: str
    source: str
    start_line: int
    end_line: int
    text: str


def ingest(root: str | Path, size: int = 600, overlap: int = 80) -> list[Chunk]:
    """Read UTF-8 documents; window offsets refer to newline-normalized text."""
    if not 0 <= overlap < size:
        raise ValueError('require 0 <= overlap < size')
    root = Path(root)
    if not root.is_dir():
        raise ValueError(f'not a corpus directory: {root}')
    chunks = []
    for path in sorted(root.rglob('*'), key=Path.as_posix):
        if path.suffix.lower() not in {'.md', '.txt'} or path.is_symlink() or not path.is_file():
            continue
        source = path.relative_to(root).as_posix()
        text = path.read_text(encoding='utf-8-sig')
        starts = [0] + [m.end() for m in re.finditer('\n', text)]
        for n, offset in enumerate(range(0, len(text), size - overlap), 1):
            window = text[offset:offset + size]
            if window.strip():
                first = offset + len(window) - len(window.lstrip())
                last = offset + len(window.rstrip()) - 1
                chunks.append(Chunk(f'{source}#{n}', source, bisect_right(starts, first),
                                    bisect_right(starts, last), window.strip()))
            if offset + size >= len(text):
                break
    return chunks


_RUN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff]+|[a-z0-9]+')


def tokenize(text: str) -> list[str]:
    tokens = []
    for run in _RUN.findall(unicodedata.normalize('NFKC', text).casefold()):
        if run.isascii():
            tokens.append(run)
        else:
            tokens.extend(run)
            tokens.extend(run[i:i + 2] for i in range(len(run) - 1))
    return tokens


def _unit(vector: Sequence[float], dim: int | None) -> tuple[float, ...]:
    if not isinstance(vector, Sequence) or isinstance(vector, (str, bytes)) or not vector:
        raise ValueError('expected a nonempty numeric vector')
    if dim is not None and len(vector) != dim:
        raise ValueError('inconsistent vector dimensions')
    if not all(type(x) in (int, float) and math.isfinite(x) for x in vector):
        raise ValueError('vectors must contain finite numbers')
    scale = max(map(abs, vector))
    if not scale:
        raise ValueError('cosine is undefined for a zero vector')
    scaled = [x / scale for x in vector]
    norm = math.hypot(*scaled)
    return tuple(x / norm for x in scaled)


def _ranks(scores: dict[str, float]) -> dict[str, int]:
    positive = (key for key, score in scores.items() if score > 0)
    ordered = sorted(positive, key=lambda key: (-scores[key], key))
    return {key: i for i, key in enumerate(ordered, 1)}


class Engine:
    """BM25 plus token-count cosine, or dense cosine when vectors are provided."""

    def __init__(self, chunks: Iterable[Chunk],
                 vectors: Mapping[str, Sequence[float]] | None = None):
        self.chunks = {}
        self.counts = {}
        self.df = Counter()
        for chunk in chunks:
            if chunk.id in self.chunks:
                raise ValueError(f'duplicate chunk id: {chunk.id}')
            self.chunks[chunk.id] = chunk
            counts = Counter(tokenize(chunk.text))
            self.counts[chunk.id] = counts
            self.df.update(counts.keys())
        n = len(self.chunks)
        self.idf = {t: math.log1p((n - df + .5) / (df + .5)) for t, df in self.df.items()}
        lengths = {key: c.total() for key, c in self.counts.items()}
        average = (sum(lengths.values()) / n if n else 0) or 1
        self.penalty = {key: 1.2 * (.25 + .75 * size / average) for key, size in lengths.items()}
        self.norms = {key: math.sqrt(sum(x*x for x in c.values())) for key, c in self.counts.items()}
        self.vectors = None
        self.dim = None
        if vectors is not None:
            if not isinstance(vectors, Mapping) or vectors.keys() != self.chunks.keys():
                raise ValueError('vectors must match the complete set of chunk ids')
            self.vectors = {}
            for key, vector in vectors.items():
                self.vectors[key] = _unit(vector, self.dim)
                self.dim = len(vector)

    def search(self, query: str, k: int = 5, weight: float = .5, rrf_k: int = 60,
               query_vector: Sequence[float] | None = None) -> list[dict]:
        if type(k) is not int or k < 1 or type(rrf_k) is not int or rrf_k < 0:
            raise ValueError('k must be a positive integer and rrf_k a nonnegative integer')
        if not 0 <= weight <= 1:
            raise ValueError('weight must be in [0, 1]')
        if (self.vectors is None) != (query_vector is None):
            raise ValueError('supply chunk and query vectors together')
        dense = _unit(query_vector, self.dim) if query_vector is not None else None
        counts = Counter(tokenize(query))
        terms = sorted(counts.keys() & self.idf.keys())
        norm = math.sqrt(sum(x*x for x in counts.values()))
        bm25, cosine = {}, {}
        for key, doc in self.counts.items():
            bm25[key] = sum(self.idf[t] * doc[t] * 2.2 / (doc[t] + self.penalty[key])
                            for t in terms if t in doc)
            if dense is not None:
                cosine[key] = math.fsum(a*b for a, b in zip(dense, self.vectors[key]))
            else:
                dot = sum(counts[t] * doc[t] for t in terms)
                cosine[key] = dot / (norm * self.norms[key]) if dot else 0.0

        channels = [('bm25', bm25, _ranks(bm25), weight),
                    ('cosine', cosine, _ranks(cosine), 1 - weight)]
        results = []
        for key, chunk in self.chunks.items():
            explanation = {}
            total = 0.0
            for name, scores, ranks, share in channels:
                rank = ranks.get(key)
                contribution = share / (rrf_k + rank) if rank else 0.0
                explanation[name] = dict(score=scores[key], rank=rank, contribution=contribution)
                total += contribution
            if total > 0:
                results.append(dict(**asdict(chunk), score=total, explanation=explanation))
        return sorted(results, key=lambda hit: (-hit['score'], hit['id']))[:k]
