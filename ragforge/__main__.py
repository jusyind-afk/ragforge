"""JSON interface to ragforge."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

from . import Engine, ingest


def load_queries(path: Path, ids: set[str]) -> dict[str, str]:
    queries = {}
    for n, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError(f'expected object on line {n}')
        key, text, labels = (row.get(field) for field in ('id', 'text', 'relevant'))
        if not all(isinstance(s, str) and s.strip() for s in (key, text)) or key in queries:
            raise ValueError(f'expected unique id and nonempty text on line {n}')
        if not isinstance(labels, list) or not labels or not all(
                isinstance(label, str) and label in ids for label in labels):
            raise ValueError(f'expected relevant chunk ids on line {n}')
        queries[key] = text
    if not queries:
        raise ValueError('empty query batch')
    return queries


def run(args):
    chunks = ingest(args.corpus, args.size, args.overlap)
    if args.command == 'chunks':
        return [asdict(chunk) for chunk in chunks]
    queries = ({'query': args.query} if args.command == 'search' else
               load_queries(args.batch, {chunk.id for chunk in chunks}))
    vectors = None
    query_vectors = {}
    if args.vectors:
        data = json.loads(args.vectors.read_text(encoding='utf-8-sig'))
        if not isinstance(data, dict) or not isinstance(data.get('chunks'), dict):
            raise ValueError('expected chunks vector mapping')
        vectors, query_vectors = data['chunks'], data.get('queries')
        if not isinstance(query_vectors, dict) or queries.keys() != query_vectors.keys():
            raise ValueError('vectors must match the complete set of query ids')
    engine = Engine(chunks, vectors)
    rankings = {}
    for key, text in queries.items():
        hits = engine.search(text, args.k, args.weight, args.rrf_k, query_vectors.get(key))
        if args.command == 'search':
            return hits
        rankings[key] = [hit['id'] for hit in hits]
    return rankings


def main():
    parser = argparse.ArgumentParser(prog='ragforge', description=__doc__)
    sub = parser.add_subparsers(required=True, dest='command')
    for command, help_text in [('chunks', 'list citation windows'),
                               ('search', 'explain one ranking'),
                               ('batch', 'export rankings from labeled JSONL')]:
        p = sub.add_parser(command, help=help_text)
        p.add_argument('corpus', type=Path)
        p.add_argument('--size', type=int, default=600)
        p.add_argument('--overlap', type=int, default=80)
        p.add_argument('-o', '--output', type=Path)
        if command == 'chunks':
            continue
        if command == 'search':
            p.add_argument('query')
        else:
            p.add_argument('batch', type=Path)
        p.add_argument('--vectors', type=Path, help='JSON with chunks and queries vector maps')
        p.add_argument('-k', '--k', type=int, default=5)
        p.add_argument('--weight', type=float, default=.5, help='BM25 share (default 0.5)')
        p.add_argument('--rrf-k', type=int, default=60)
    args = parser.parse_args()
    try:
        output = json.dumps(run(args), ensure_ascii=False, indent=2, allow_nan=False) + '\n'
        if args.output:
            args.output.write_text(output, encoding='utf-8')
        else:
            sys.stdout.buffer.write(output.encode('utf-8'))
    except (ValueError, OSError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
