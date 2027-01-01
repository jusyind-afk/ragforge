# RAGForge

[English](README.md) · [浏览器交互演示](https://jusyind-afk.github.io/ragforge/)

在本地检索中英文 Markdown 和文本文件。每条结果都带有原文、来源、起止行号，以及两路排名对总分的贡献。运行时只需要 Python 3.11 及以上版本的标准库，无需服务、模型下载或 API 密钥。

**默认是词法检索。** BM25 和词频余弦都依赖字词重合。提供自己的文档向量和查询向量后，才能把 BM25 与稠密向量检索结合起来。浏览器演示用 JavaScript 在四篇固定的双语示例上运行词法版。

## 对比检索方法

打开[检索评测面板](https://jusyind-afk.github.io/ragforge/evaluation.html)，选择 **订单的 tracking number**。BM25 把物流文章排在首位，词频余弦与等权 RRF 则把发票排在首位。把 **Top k** 从 1 改成 2，就能找回漏掉的物流文章。再试 `parcel ETA`：没有词项重合，即使 k=4 也没有结果。

[5 条基础查询](examples/queries.jsonl)与 [11 条挑战查询](examples/challenges.jsonl)都针对 4 篇公开双语文章手工标注相关片段，仅用于诊断，不代表真实业务效果。不会读取知识库数据库、上传文件或历史记录。快照包含查询原文、标注和排序后的片段 ID，请勿把私人数据加入样例。

使用 Python 3.11 和 Git，在项目根目录安装可选评测工具并复现公开快照：

```sh
python -m pip install "ragcheck-local @ git+https://github.com/jusyind-afk/ragcheck-local.git@v0.2.0"
python -m pip install scikit-learn==1.9.0
python build_eval.py --latent
python build_eval.py --latent --check
python -m unittest tests.test_eval -v
```

本地打开 `docs/evaluation.html`。两条导出和检查命令都去掉 `--latent`，即可在不安装 scikit-learn 的情况下生成和校验三种方法的快照。[导出脚本](build_eval.py)只生成一次完整排名，调用 `ragcheck.gate.score` 评估前 k 条结果（k=1–4）。每个查询等权：Recall 衡量找回的标注比例，MRR 是首个相关结果排名倒数的平均值（未命中记零），二元 nDCG 将位置折损后的收益与理想排序比较。可选实验用 3 维 SVD 和多样性系数为 0.25 的 MMR。核心命令行工具仍然只依赖标准库。

## 先提问，再核对原文

打开[知识库演示](https://jusyind-afk.github.io/ragforge/knowledge.html)，搜索 `reset password link`，点 **[1]** 核对有效期。答案从每个命中片段抽取一行，**没有生成式模型**。历史问题可以重新查询，不会自动带入上下文。在线版只在当前标签页处理 UTF-8 文本和 Markdown，刷新即重置，不与 FlowPilot 在线版共享。

![密码重置期限与原文行号](library.png)

需要持久化时，在仓库根目录的 Python 3.11 虚拟环境中运行：

```sh
python -m pip install -r requirements.txt
python -m uvicorn kb:app --host 127.0.0.1 --port 8200 --no-proxy-headers
```

打开[本机知识库](http://127.0.0.1:8200/knowledge.html)。另支持文字型 PDF（最多 100 页）、DOCX 正文和表格；不做 OCR，行号指提取后的文本而非印刷页码。只导入可信文件，解析限制不能代替沙箱。每份最多 2 MiB、10 万字符，共 50 份、100 万字符。首次建库写入四份样例。文件名和提取的正文保存在未加密的 SQLite（`RAGFORGE_DB`，默认 `data/kb.sqlite3`）。无登录认证，仅在回环地址使用。

`GET/POST /api/documents` 列出或导入文档（multipart 字段 `file`），`DELETE /api/documents/{id}` 删除。`POST /api/ask` 与 `POST /api/search` 接收 `{"query":"reset password link","k":3}`（1–500 字符，k 为 1–10）。[FlowPilot](https://github.com/jusyind-afk/flowpilot) 调用后者。删除文档不会删除下游已保存的结果。

## 可选：离线向量与重排实验

```sh
python -m pip install scikit-learn==1.9.0
python -m ragforge.latent examples/corpus "return shipping" --dimensions 3 --diversity 0.25
```

`LatentIndex` 在当前语料上拟合 TF-IDF 和截断 SVD，融合稠密余弦与 BM25，再从最多 4k 个候选中用最大边际相关性（MMR）选取结果。比较 `--diversity 0` 和 `0.8`，后者更排斥相似片段。`score` 是原融合分，`mmr` 是选中时的效用。投影退化时回退到词法检索。这是独立的内存穷举索引实验，不是预训练模型或网页默认算法，小语料可能产生错误关联。

![BM25 权重为 65% 时两种检索方式的排名贡献](preview.png)

## 看看两种算法为何给出不同顺序

在项目根目录运行，无需安装：

```sh
python -m ragforge search examples/corpus "return shipping"
python -m ragforge search examples/corpus "return shipping" --weight 0
python -m ragforge search examples/corpus "如何下载发票？" -k 1
python -m ragforge chunks examples/corpus
python -m unittest tests.test_retrieval -v
```

对 `return shipping`，BM25 把 `returns.md#1` 排在第一，余弦则首选 `shipping.txt#1`。两路权重相等时，两篇的总分都是 `0.5/61 + 0.5/62 ≈ 0.016261`，按 ID 升序打破平局。设为 `--weight 0` 后，顺序完全由余弦决定。`explanation.bm25` 和 `explanation.cosine` 分别列出原始分数 `score`、从 1 开始的名次 `rank` 和贡献值 `contribution`。顶层 `score` 是贡献值之和，不是概率。检索工具默认向标准输出写入 JSON，也可用 `-o file.json` 保存为 UTF-8 文件。

## Python 接口

```python
from ragforge import Engine, ingest

chunks = ingest('examples/corpus', size=600, overlap=80)
engine = Engine(chunks)
for hit in engine.search('退款', k=3, weight=0.5, rrf_k=60):
    print(hit['source'], hit['start_line'], hit['end_line'], hit['text'])
```

`ingest` 按路径顺序递归读取 UTF-8 编码的 `.md` 和 `.txt` 文件，统一换行符，再按 Unicode 字符切分。每次向前移动 `size - overlap` 个字符。设置 `--size` 与 `--overlap` 时需满足 `0 ≤ overlap < size`。程序跳过空白窗口，去除首尾空白，行号从 1 开始且包含起止两行。ID 形如 `相对路径.md#窗口序号`，序号从 1 开始。修改语料或切分参数后应重新检查标注并生成向量。窗口可能截断单词或 Markdown 结构，重叠结果不会自动去重。

### 自备向量

以下示例手工指定方向，让发票文档与查询匹配。这里的数字**不是模型生成的向量**。

```python
from ragforge import Engine, ingest

chunks = ingest('examples/corpus')
vectors = {c.id: [1, 0] if c.id == 'invoice.md#1' else [0, 1] for c in chunks}
hits = Engine(chunks, vectors=vectors).search('receipt', query_vector=[1, 0])
print(hits[0]['id'])  # invoice.md#1
```

实际使用时，请把 `c.text` 和查询编码到同一向量空间。若语料只有一个发票片段，`--vectors vectors.json` 的内容可写成 `{"chunks":{"invoice.md#1":[1,0]},"queries":{"query":[1,0]}}`。键必须与全部片段 ID 和查询 ID 完全对应。用 `chunks` 查看分片；单次搜索的查询 ID 固定为 `query`，批量搜索使用 JSONL 中的 ID。每个向量必须非零、维度一致且所有分量都是有限数值。

## 导出给 ragcheck-local

[示例查询集](examples/queries.jsonl) 每行一个对象，例如 `{"id":"q-reset","text":"reset password link","relevant":["reset.md#1"]}`。查询 ID 不能重复，`relevant` 必须列出现有片段。标注只用于校验，不参与排序。

```sh
python -m ragforge batch examples/corpus examples/queries.jsonl -k 3 -o rankings.json
# 可选：需在同一 Python 环境中安装 ragcheck-local
python -m ragcheck.gate examples/queries.jsonl rankings.json -k 3 --min-recall 0.90
```

导出结果将每个查询 ID 映射到按排名排列的片段 ID 列表，无匹配则为 `[]`。这五个示例只用于验证流程，不代表真实数据上的效果。

## 排序规则与局限

- 先做 NFKC 规范化和大小写折叠，再提取 `[a-z0-9]+` 词项、单个汉字及连续汉字中的相邻双字组合（范围 U+3400–4DBF、U+4E00–9FFF）。不做词干提取、词典分词或翻译。
- BM25 对查询词去重，取 `k1=1.2`、`b=0.75`，以片段为单位计算 `ln(1 + (N-df+0.5)/(df+0.5))`。词频余弦保留重复次数。自备向量只替换余弦一路。
- 各路仅对正分结果排名。缺失名次为 `null`，贡献为零。加权倒数排名融合先将 `weight/(rrf_k + BM25名次)` 与 `(1-weight)/(rrf_k + 余弦名次)` 相加，再选前 k 条。默认 `--weight 0.5`、`--rrf-k 60`、`-k 5`。平分按片段 ID 升序，总分为零时不返回。
- 命令行每次重建内存索引，每次查询扫描所有片段。多次搜索可复用 `Engine`。适合小型可信语料，不生成答案，也不验证引文能否支持某个结论。
