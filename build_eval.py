"""Score the public retrieval fixtures offline; no connection to the KB."""
import argparse
import json
from pathlib import Path

from ragcheck.data import load_queries
from ragcheck.gate import score
from ragforge import Engine, ingest

ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT / 'examples'
TARGET = ROOT / 'docs' / 'scores.js'


def evaluate(chunks, queries, latent=False):
    engine = Engine(chunks)
    depth = len(engine.chunks)
    for qid, query in queries.items():
        missing = set(query.relevant) - engine.chunks.keys()
        if missing:
            raise ValueError(f'{qid}: unknown chunk IDs: {sorted(missing)}')

    runs = {}

    def measure(name, search):
        rankings = {qid: [hit['id'] for hit in search(query.text)]
                    for qid, query in queries.items()}
        # Score prefixes of the same run, not a new candidate pool at each k.
        reports = [score(queries, rankings, k) for k in range(1, depth + 1)]
        runs[name] = {'rankings': rankings, 'reports': reports}

    for name, weight in [('BM25', 1), ('Cosine', 0), ('RRF', .5)]:
        measure(name, lambda text, w=weight: engine.search(text, k=depth, weight=w))
    if latent:
        from ragforge.latent import LatentIndex
        index = LatentIndex(engine.chunks.values(), dimensions=3)
        measure('SVD + MMR', lambda text: index.search(text, k=depth, diversity=.25))
    return {'queries': {qid: {'text': q.text, 'relevant': list(q.relevant)}
                        for qid, q in queries.items()}, 'runs': runs}


def sample(latent=False):
    queries = load_queries(EXAMPLES / 'queries.jsonl')
    challenges = load_queries(EXAMPLES / 'challenges.jsonl')
    if queries.keys() & challenges.keys():
        raise ValueError('duplicate query IDs across fixtures')
    return evaluate(ingest(EXAMPLES / 'corpus'), queries | challenges, latent)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--latent', action='store_true', help='include SVD + MMR (needs scikit-learn)')
    parser.add_argument('--check', action='store_true', help='verify the existing snapshot instead of writing')
    args = parser.parse_args()
    data = sample(args.latent)
    content = 'const benchmark = ' + json.dumps(data, ensure_ascii=False, allow_nan=False) + ';\n'
    if args.check:
        if TARGET.read_text(encoding='utf8') != content:
            parser.error('stale scores.js; regenerate with the same --latent setting')
    else:
        TARGET.write_text(content, encoding='utf8', newline='\n')
    for name, run in data['runs'].items():
        for report in run['reports']:
            values = '  '.join(f'{key}={value:.3f}' for key, value in report['summary'].items())
            print(f"{name:10} k={report['k']}  {values}")


if __name__ == '__main__':
    main()
