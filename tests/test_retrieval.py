import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from ragforge import Chunk, Engine, ingest, tokenize


ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'examples' / 'corpus'
QUERIES = ROOT / 'examples' / 'queries.jsonl'


def chunk(key, text):
    return Chunk(key, 'demo.md', 1, 1, text)


class Ingestion(unittest.TestCase):
    def test_lines_and_overlap(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'z.MD').write_bytes('abc\r\ndef\r\nghi'.encode('utf-8-sig'))
            (root / 'a').mkdir()
            (root / 'a' / '文.txt').write_text('\n  你好\n', encoding='utf-8')
            (root / 'empty.txt').write_text('    ')
            (root / 'skip.html').write_text('abc')
            windows = ingest(root, size=7, overlap=3)
            self.assertEqual(windows, [Chunk('a/文.txt#1', 'a/文.txt', 2, 2, '你好'),
                                       Chunk('z.MD#1', 'z.MD', 1, 2, 'abc\ndef'),
                                       Chunk('z.MD#2', 'z.MD', 2, 3, 'def\nghi')])
            self.assertEqual(ingest(root, 7, 3), windows)

    def test_invalid_windows(self):
        for size, overlap in [(0, 0), (4, 4), (3, -1)]:
            with self.assertRaises(ValueError):
                ingest(CORPUS, size, overlap)

    def test_bilingual_terms(self):
        self.assertEqual(tokenize('ＰＤＦ42发票，下载!'),
                         ['pdf42', '发', '票', '发票', '下', '载', '下载'])


class Ranking(unittest.TestCase):
    def setUp(self):
        self.engine = Engine(ingest(CORPUS))

    def test_ranking_and_explanation(self):
        query = 'return shipping'
        first, second = self.engine.search(query)
        self.assertEqual(first['id'], 'returns.md#1')
        self.assertEqual(second['id'], 'shipping.txt#1')
        self.assertEqual(first['score'], second['score'])
        self.assertEqual(self.engine.search(query, weight=0, k=1)[0]['id'], second['id'])
        hit = self.engine.search(query, weight=.8, rrf_k=10)[0]
        details = hit['explanation']
        self.assertEqual(details['bm25']['rank'], 1)
        self.assertEqual(details['cosine']['rank'], 2)
        self.assertAlmostEqual(details['bm25']['contribution'], .8/11)
        self.assertAlmostEqual(hit['score'], .8/11 + .2/12)

    def test_raw_scores(self):
        engine = Engine([chunk('a', 'a a b'), chunk('b', 'b b b')])
        scores = engine.search('a a unknown')[0]['explanation']
        self.assertAlmostEqual(scores['bm25']['score'], math.log(2) * 4.4/3.2)
        self.assertAlmostEqual(scores['cosine']['score'], 4/5)

    def test_dense_only_match_and_negative_cosine(self):
        docs = [chunk('x', 'mail'), chunk('y', 'post')]
        engine = Engine(docs, {'x': [0, -5], 'y': [3, 4]})
        first, second = engine.search('mail', weight=.25, query_vector=[0, 2])
        self.assertEqual(first['id'], 'y')
        self.assertIsNone(first['explanation']['bm25']['rank'])
        self.assertAlmostEqual(first['score'], .75/61)
        self.assertAlmostEqual(first['explanation']['cosine']['score'], .8)
        self.assertEqual(second['explanation']['cosine']['score'], -1)
        self.assertEqual(second['explanation']['cosine']['contribution'], 0)
        self.assertEqual(engine.search('未知', weight=1, query_vector=[0, 2]), [])

    def test_vector_errors(self):
        docs = [chunk('x', 'mail')]
        for vector in [[], [0], [math.inf], [math.nan], ['1'], [True]]:
            with self.assertRaises(ValueError):
                Engine(docs, {'x': vector})
        with self.assertRaises(ValueError):
            Engine(docs, {})
        engine = Engine(docs, {'x': [1]})
        for vector in [None, [1, 2]]:
            with self.assertRaises(ValueError):
                engine.search('mail', query_vector=vector)

    def test_empty_and_invalid(self):
        self.assertEqual(self.engine.search('unrelated'), [])
        self.assertEqual(Engine([]).search('a'), [])
        self.assertEqual(Engine([chunk('x', '...')]).search('...'), [])
        for kwargs in [dict(weight=1.1), dict(weight=math.nan), dict(rrf_k=-1), dict(k=0)]:
            with self.assertRaises(ValueError):
                self.engine.search('x', **kwargs)


class CommandLine(unittest.TestCase):
    def cli(self, *args, code=0):
        result = subprocess.run([sys.executable, '-B', '-m', 'ragforge', *args], cwd=ROOT,
                                capture_output=True, encoding='utf-8')
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def test_labeled_export(self):
        labels = [json.loads(line) for line in QUERIES.read_text(encoding='utf-8').splitlines()]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'rankings.json'
            self.cli('batch', CORPUS, QUERIES, '-o', output)
            rankings = json.loads(output.read_text(encoding='utf-8'))
        self.assertEqual(list(rankings), [row['id'] for row in labels])
        for row in labels:
            self.assertIn(rankings[row['id']][0], row['relevant'])

    def test_cli_vectors(self):
        windows = json.loads(self.cli('chunks', CORPUS).stdout)
        vectors = {w['id']: [int(w['id'] == 'invoice.md#1'), 1] for w in windows}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'vectors.json'
            path.write_text(json.dumps({'chunks': vectors, 'queries': {'query': [1, 0]}}))
            hits = self.cli('search', CORPUS, 'receipt', '--vectors', path)
            self.assertEqual(json.loads(hits.stdout)[0]['id'], 'invoice.md#1')

    def test_unknown_labels(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'queries.jsonl'
            path.write_text('{"id":"q", "text":"mail", "relevant":["absent"]}')
            self.assertIn('relevant', self.cli('batch', CORPUS, path, code=2).stderr)
