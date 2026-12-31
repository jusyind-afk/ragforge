"""Regenerate the browser corpus or compare its rankings with Python (requires Node)."""
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import sys

from ragforge import Engine, ingest


def check(collection, engine):
    queries = [*collection['queries'], 'PDF reset return', 'unmatchedword', '密码 密码']
    cases = [(query, weight) for query in queries for weight in (0, .35, .5, .65, 1)]
    script = """
    const search = require('./docs/search.js');
    const {docs, cases} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
    process.stdout.write(JSON.stringify(cases.map(([q,w])=>search(docs,q,w))));
    """
    prediction = subprocess.run(['node', '-e', script], input=json.dumps(dict(cases=cases, docs=collection['docs'])),
                                text=True, encoding='utf8', stdout=subprocess.PIPE, check=True)
    for (query, weight), browser in zip(cases, json.loads(prediction.stdout), strict=True):
        expected = engine.search(query, weight=weight, k=len(collection['docs']))
        for hit, result in zip(expected, browser, strict=True):
            assert hit['id'] == result['id'], (query, weight)
            assert abs(hit['score'] - result['score']) < 1e-12
            for method, channel in hit['explanation'].items():
                assert abs(channel['score'] - result[method]) < 1e-12
                assert channel['rank'] == result['rank'][method]
    print(f'{len(cases)} Python/browser comparisons passed')


if __name__ == '__main__':
    docs = ingest('examples/corpus')
    samples = Path('examples/queries.jsonl').read_text(encoding='utf8').splitlines()
    queries = [json.loads(line)['text'] for line in samples if line.strip()]
    collection = {'docs': [asdict(doc) for doc in docs], 'queries': sorted(queries, key=lambda q: q!='return shipping')}
    target = Path('docs/corpus.js')
    data = 'const collection = ' + json.dumps(collection, ensure_ascii=False, indent=2) + ';\n'
    if '--check' in sys.argv:
        assert target.read_text(encoding='utf8') == data, 'Run python build_lab.py to refresh the browser corpus'
        check(collection, Engine(docs))
    else:
        target.write_text(data, encoding='utf8', newline='\n')
