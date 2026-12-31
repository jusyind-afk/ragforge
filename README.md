# RAGForge

[简体中文](README.zh-CN.md) · [Try the browser playground](https://jusyind-afk.github.io/ragforge/)

Search a folder of English and Chinese Markdown or text files. Each hit includes the source lines, excerpt, and an explanation of how two rankings combined. Python 3.11+, standard library only at runtime. No service, model download or API key.

**Default search is lexical.** Both BM25 and token-count cosine depend on shared text. Supply your own document and query embeddings to combine BM25 with dense retrieval. The JavaScript playground uses the lexical version and four fixed bilingual examples.

![Ranking contributions for return shipping at 65% BM25 weight](preview.png)

## Try a ranking disagreement

From this checkout, no installation needed:

```sh
python -m ragforge search examples/corpus "return shipping"
python -m ragforge search examples/corpus "return shipping" --weight 0
python -m ragforge search examples/corpus "如何下载发票？" -k 1
python -m ragforge chunks examples/corpus
python -m unittest discover -v
```

BM25 puts `returns.md#1` first; cosine favors `shipping.txt#1`. At equal weights both get `0.5/61 + 0.5/62 ≈ 0.016261`, so the smaller ID wins. Setting `--weight 0` gives cosine the entire vote. Read `explanation.bm25` and `explanation.cosine` for raw `score`, 1-based `rank` and `contribution`. The top-level `score` is their contribution sum, not a probability. All commands emit JSON on stdout except the test runner; use `-o file.json` for UTF-8 file output.

## Python API

```python
from ragforge import Engine, ingest

chunks = ingest('examples/corpus', size=600, overlap=80)
engine = Engine(chunks)
for hit in engine.search('退款', k=3, weight=0.5, rrf_k=60):
    print(hit['source'], hit['start_line'], hit['end_line'], hit['text'])
```

`ingest` recursively reads UTF-8 `.md` and `.txt` files in sorted path order. It normalizes newlines and slides a window by `size - overlap` Unicode characters. Set `--size` and `--overlap` together so `0 ≤ overlap < size`. Blank windows are skipped, edge whitespace is trimmed, and line numbers are inclusive, starting at 1. IDs are `relative/path.md#window` with 1-based window numbers. Rebuild labels and vectors if the corpus or window settings change. Windows can split a word or Markdown block; overlapping hits are not deduplicated.

### Supplied vectors

For a runnable example, these hand-written coordinates give the invoice document a direction that matches the query. They are **not** learned embeddings.

```python
from ragforge import Engine, ingest

chunks = ingest('examples/corpus')
vectors = {c.id: [1, 0] if c.id == 'invoice.md#1' else [0, 1] for c in chunks}
hits = Engine(chunks, vectors=vectors).search('receipt', query_vector=[1, 0])
print(hits[0]['id'])  # invoice.md#1
```

For real use, encode `c.text` and queries in the same embedding space. For `--vectors vectors.json`, supply `{"chunks":{"invoice.md#1":[1,0]},"queries":{"query":[1,0]}}` for a one-document invoice corpus. The keys must cover exactly all chunk IDs (inspect with `chunks`) and all query IDs (`query` for single search; JSONL IDs for batch). Every vector must be finite, nonzero, and of the same dimension.

## Export to ragcheck-local

[The sample batch](examples/queries.jsonl) contains one object per line, e.g. `{"id":"q-reset","text":"reset password link","relevant":["reset.md#1"]}`. IDs must be unique; `relevant` must list existing chunks. Labels are checked but do not influence ranking.

```sh
python -m ragforge batch examples/corpus examples/queries.jsonl -k 3 -o rankings.json
# Optional: requires ragcheck-local in the same Python environment
python -m ragcheck.gate examples/queries.jsonl rankings.json -k 3 --min-recall 0.90
```

The export maps every query ID to ordered chunk IDs, including `[]` for no hits. The five examples are a smoke test, not a benchmark.

## Ranking and limits

- NFKC normalization and case folding, then `[a-z0-9]+` words and individual Han characters plus adjacent pairs within each Han run (U+3400–4DBF, U+4E00–9FFF). No stemming, Chinese dictionary or translation.
- BM25 uses unique query terms, `k1=1.2`, `b=0.75` and `ln(1 + (N-df+0.5)/(df+0.5))` over chunks. Token-count cosine includes repetitions. Dense vectors replace only cosine.
- Each channel ranks positive scores only. Missing ranks are `null` and contribute zero. Weighted reciprocal rank fusion adds `weight/(rrf_k + bm25_rank)` and `(1-weight)/(rrf_k + cosine_rank)` before top-k selection. Defaults: `--weight 0.5`, `--rrf-k 60`, `-k 5`. Ties use ascending chunk ID; zero totals are excluded.
- The CLI rebuilds an in-memory index on each run and scans all chunks per query. Reuse `Engine` for repeated searches. Intended for small, trusted corpora; it does not generate answers or verify that excerpts support a claim.
