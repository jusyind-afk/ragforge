"""Optional in-memory latent semantic indexing and diversity reranking."""
import argparse
import json

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

from . import Engine, ingest, tokenize


class LatentIndex:
    """Fit on the corpus only. Rebuild after adding or removing chunks."""

    def __init__(self, chunks, dimensions=64):
        chunks = list(chunks)
        self.lexical = Engine(chunks)
        if len(chunks) < 2 or not self.lexical.df or dimensions < 1:
            raise ValueError('Need ≥2 chunks, vocabulary and a positive dimension')
        self.encoder = TfidfVectorizer(analyzer=tokenize, sublinear_tf=True)
        matrix = self.encoder.fit_transform(c.text for c in chunks)
        if matrix.shape[1] < 2:
            raise ValueError('Need at least two distinct terms')
        self.svd = TruncatedSVD(min(dimensions, *matrix.shape), random_state=42)
        self.svd.fit(matrix)
        vectors = self.svd.transform(matrix)
        self.rows = {c.id: i for i, c in enumerate(chunks)}
        self.matrix = normalize(vectors)
        # A rank truncation can remove an entire topic. Never normalize numerical
        # noise into a strong match; fall back to lexical for this corpus instead.
        self.hybrid = None
        if np.all(np.linalg.norm(vectors, axis=1) > 1e-9):
            self.hybrid = Engine(chunks, {k: self.matrix[i].tolist() for k, i in self.rows.items()})

    def search(self, query, k=5, diversity=.25):
        if not 0 <= diversity <= 1 or type(k) is not int or k < 1:
            raise ValueError('Expected positive k and diversity in [0,1]')
        vector = self.svd.transform(self.encoder.transform([query]))[0]
        if self.hybrid is None or np.linalg.norm(vector) <= 1e-9:
            return [dict(hit, mode='lexical') for hit in self.lexical.search(query, k=k)]
        pool = self.hybrid.search(query, k=4*k, query_vector=vector.tolist())
        # Ignore roundoff-size similarities between orthogonal topics.
        pool = [h for h in pool if h['explanation']['bm25']['score'] > 0
                or h['explanation']['cosine']['score'] > 1e-9]
        if not pool:
            return []
        peak = pool[0]['score']
        chosen, indices = [], []
        while pool and len(chosen) < k:
            for hit in pool:
                v = self.matrix[self.rows[hit['id']]]
                similarity = max([0., *(float(v @ self.matrix[i]) for i in indices)])
                hit['mmr'] = (1-diversity)*hit['score']/peak - diversity*similarity
            best = max(pool, key=lambda h: h['mmr'])
            pool.remove(best)
            chosen.append(dict(best, mode='latent'))
            indices.append(self.rows[best['id']])
        return chosen


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory')
    p.add_argument('query')
    p.add_argument('--dimensions', type=int, default=64)
    p.add_argument('--diversity', type=float, default=.25)
    args = p.parse_args()
    index = LatentIndex(ingest(args.directory), args.dimensions)
    print(json.dumps(index.search(args.query, diversity=args.diversity), indent=2))
