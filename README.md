# RAGForge

[简体中文](README.zh-CN.md) · [Try the browser playground](https://jusyind-afk.github.io/ragforge/)

Search a folder of English and Chinese Markdown or text files. Each hit includes the source lines, excerpt, and an explanation of how two rankings combined. Python 3.11+, standard library only at runtime. No service, model download or API key.

**Default search is lexical.** Both BM25 and token-count cosine depend on shared text. Supply your own document and query embeddings to combine BM25 with dense retrieval. The JavaScript playground uses the lexical version and four fixed bilingual examples.

## Compare retrieval methods

[Open the score grid](https://jusyind-afk.github.io/ragforge/evaluation.html). Select **订单的 tracking number**. BM25 finds the shipping article first; token-count cosine and equal-weight RRF rank the invoice first. Raise **Top k** from 1 to 2 to recover the missed article. For `parcel ETA`, even k=4 cannot help: there are no matching terms.

The [five smoke queries](examples/queries.jsonl) and [eleven challenges](examples/challenges.jsonl) label relevant chunks in four public bilingual articles. These are hand-picked diagnostics, not a representative benchmark. No KB database, uploads or user history are read. Keep the fixtures public: the snapshot includes query text, labels and ranked chunk IDs.

From this checkout with Python 3.11 and Git, install the optional scorer and reproduce the published snapshot:

```sh
python -m pip install "ragcheck-local @ git+https://github.com/jusyind-afk/ragcheck-local.git@v0.2.0"
python -m pip install scikit-learn==1.9.0
python build_eval.py --latent
python build_eval.py --latent --check
python -m unittest tests.test_eval -v
```

Open `docs/evaluation.html` locally. Omit `--latent` from both commands to regenerate and check a three-method snapshot without scikit-learn. [The exporter](build_eval.py) computes full rankings once; `ragcheck.gate.score` evaluates prefixes at k=1–4. Each query counts equally in Recall (fraction of labels found), MRR (reciprocal first relevant rank, zero on a miss) and binary nDCG (discounted gain relative to ideal). The optional run uses 3 SVD dimensions and MMR diversity 0.25. None of these dependencies are required by the core CLI.

## Ask a document, then check the citation

[Open the knowledge base](https://jusyind-afk.github.io/ragforge/knowledge.html). Ask `reset password link`, follow **[1]** and check the expiry time against the paragraph. The answer is an extracted line per hit, **not generated text**. Recent queries can be replayed, not used as conversational context. In the public demo, UTF-8 Markdown and text files stay in tab memory; reload to reset. It is separate from the FlowPilot demo.

![Extracted password policy with the matching source lines](library.png)

For persistence, start the optional service from this checkout in a Python 3.11 virtual environment:

```sh
python -m pip install -r requirements.txt
python -m uvicorn kb:app --host 127.0.0.1 --port 8200 --no-proxy-headers
```

Open [the local library](http://127.0.0.1:8200/knowledge.html). It also reads text PDFs (≤100 pages) and DOCX body/table text. No OCR. Line numbers refer to **extracted text**, not printed page numbers. Only import trusted files: parser limits are not a sandbox. Maximum 2 MiB and 100,000 characters per file; 50 documents and one million characters total. Four examples are inserted once. Extracted text and names persist in unencrypted SQLite (`RAGFORGE_DB`, default `data/kb.sqlite3`); keep it private. No authentication; bind only to loopback.

`GET/POST /api/documents` lists or imports (`file` multipart); `DELETE /api/documents/{id}` removes a document. `POST /api/ask` and `POST /api/search` take `{"query":"reset password link","k":3}` (1–500 characters, k 1–10). [FlowPilot](https://github.com/jusyind-afk/flowpilot) uses the second endpoint. Deleting a source does not erase saved downstream outputs.

## Optional offline vector experiment

```sh
python -m pip install scikit-learn==1.9.0
python -m ragforge.latent examples/corpus "return shipping" --dimensions 3 --diversity 0.25
```

`LatentIndex` fits TF-IDF and truncated SVD on the corpus, fuses dense cosine with BM25, then applies maximal marginal relevance to at most 4k candidates. Compare `--diversity 0` with `0.8`: the latter penalizes similarity to earlier selections. `score` is original fusion; `mmr` is selection-time utility. Degenerate projections fall back to lexical. This small exact in-memory index is a separate CLI experiment, not a pretrained encoder or the web default. Tiny corpora can produce spurious associations.

![Ranking contributions for return shipping at 65% BM25 weight](preview.png)

## Try a ranking disagreement

From this checkout, no installation needed:

```sh
python -m ragforge search examples/corpus "return shipping"
python -m ragforge search examples/corpus "return shipping" --weight 0
python -m ragforge search examples/corpus "如何下载发票？" -k 1
python -m ragforge chunks examples/corpus
python -m unittest tests.test_retrieval -v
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
