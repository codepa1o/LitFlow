# LitFlow 文献服务（Python/FastAPI）

`literature-service/` 是 LitFlow 的领域后端，提供采集、全文/语义检索、知识图谱、
主题演化、LLM 综述、历史记录、后台调度与离线处理能力。

## 模块

| 路径 | 职责 |
| --- | --- |
| `app/main.py` | FastAPI 路由、启动加载、数据集热刷新、管理接口 |
| `app/config.py` | 环境变量与配置模型 |
| `app/dataset.py` | 论文/主题模型、TF-IDF + GloVe 语义索引、本地检索与子图探索 |
| `app/database.py` | PostgreSQL 表结构、论文种子/写入、主题演化、任务队列、数据源状态 |
| `app/graph.py` | Neo4j 约束、节点/关系同步（论文、主题、作者、机构、关键词、年份） |
| `app/worker.py` | APScheduler 定时调度与任务消费 |
| `app/ingestion/` | 多源采集适配器、清洗、主题分类、去重、入库管线与 CLI |
| `app/processing/` | GloVe 子集、快照、作者网络、数据集/图谱导出与离线 CLI |
| `app/history.py` | 综述历史记录 |
| `app/survey.py` | 证据上下文构建、OpenAI 兼容 LLM 调用、Markdown 渲染 |
| `app/rag/` | 全文 RAG：PDF 下载、RAG-Anything/Docling 解析、章节感知切块、DashScope/OpenAI 兼容向量、pgvector 混合召回、SiliconFlow/Jina/Cohere rerank、证据问答与离线评测 |
| `app/rag_worker.py` | RAG 异步索引 Worker：任务认领、重试、恢复、摘要降级、删除与重建 |
| `app/research/` | 引文雪球多源聚合、证据矩阵字段定义、LLM 证据抽取与 `research` schema 持久化 |
| `app/research_worker.py` | 科研任务 Worker：引文探索、候选聚合、逐篇证据抽取、重试与恢复 |

## HTTP API

### 健康与概览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/health` | 健康状态、论文数、PostgreSQL/Neo4j/LLM 状态与 revision |
| `GET` | `/api/v1/overview` | 数据集、图谱、LLM、历史记录概览 |

### 检索与图谱

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/v1/topics` | 主题统计 |
| `GET` | `/api/v1/topics/evolution` | 年度主题演化 |
| `POST` | `/api/v1/search/keyword` | Neo4j 关键词检索，本地回退 |
| `POST` | `/api/v1/search/semantic` | TF-IDF + GloVe 混合语义检索 |
| `POST` | `/api/v1/graph/explore` | 本地子图探索 |
| `GET` | `/api/v1/context` | 为主题生成可追溯论文上下文 |

### 综述与历史

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/v1/survey-draft` | 生成综述并可选写入 PostgreSQL |
| `GET` | `/api/v1/surveys` | 当前用户综述历史列表（Bearer 身份令牌隔离） |
| `GET` | `/api/v1/surveys/{id}` | 读取综述详情 |

### 全文 RAG

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/v1/rag/status` | 当前用户或公共范围的索引与任务状态 |
| `POST` | `/api/v1/rag/index` | 为指定/当前范围论文创建索引或重建任务（202） |
| `POST` | `/api/v1/rag/upload` | 上传 PDF/TXT/Markdown 并创建私有文献与索引任务（202） |
| `POST` | `/api/v1/rag/evidence` | 向量 + 关键词召回、rerank 后返回页码级证据 |
| `POST` | `/api/v1/rag/query` | 基于证据调用 DeepSeek 回答，后端校验 `[E#]` 引用 |
| `DELETE` | `/api/v1/rag/documents/{paper_id}` | 删除论文 RAG 文档与向量索引 |

`/api/v1/rag/status` 的 `jobs.progress` 按每篇论文最近一次索引任务汇总
`total`、`completed`、`succeeded`、`failed`、`running`、`queued`、`retryWait`
和 `active`；工作台在任务运行期间每 2 秒轮询并实时显示进度。

`/api/v1/rag/status`、`/api/v1/rag/evidence` 和 `/api/v1/rag/query` 的
`scope` 支持 `personal`（默认，仅当前用户个人库）、`public`（公共池）和
`all`（当前用户个人库与公共池并集并去重）。主对话“知识库”模式固定使用
`scope=all`、`limit=6`、`rerank=true`，仅调用证据接口，由当前对话模型生成最终回答。

RAG 证据位于 PostgreSQL 独立 `rag` schema，包含 `rag.documents`、`rag.jobs`
和 `rag.chunks`（含 `page_start`、`page_end`、`section`、字符区间与 `vector(1024)`）。
外部调用必须沿用现有 Bearer 身份，检索前按用户文献库范围过滤。

当前默认使用 DashScope `text-embedding-v4`（1024 维）和 SiliconFlow
`BAAI/bge-reranker-v2-m3` 远程 API，本地不再需要 `litflow-embedding` /
`litflow-reranker` 模型容器；API Key 通过 `.env` 注入。

### 科研证据工作台

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/v1/research/papers` | 当前范围的论文选择列表 |
| `POST` | `/api/v1/research/citations` | 创建引文雪球探索（202） |
| `GET` | `/api/v1/research/citations` | 最近探索列表 |
| `GET` | `/api/v1/research/citations/{id}` | 探索进度、数据源提示与候选论文 |
| `POST` | `/api/v1/research/citations/{id}/import` | 导入候选到个人文献库，可选加入 RAG 索引 |
| `POST` | `/api/v1/research/citations/{id}/decision` | 忽略、恢复候选或更新人工决策 |
| `GET` | `/api/v1/research/matrices/templates` | 证据矩阵内置模板 |
| `POST` | `/api/v1/research/matrices` | 创建矩阵并排队逐篇抽取（202） |
| `GET` | `/api/v1/research/matrices` | 最近矩阵列表 |
| `GET` | `/api/v1/research/matrices/{id}` | 矩阵、字段、单元格、进度与原文证据 |
| `POST` | `/api/v1/research/matrices/{id}/cells/{row_id}/{column_key}` | 保存人工结论或确认状态 |
| `POST` | `/api/v1/research/matrices/{id}/retry` | 重试失败或缺少全文索引的论文 |

引文探索优先尝试 OpenAlex 与 Semantic Scholar，并在限流、缺少标识或引用列表被出版商
隐藏时回退 OpenCitations/Crossref；每篇候选保留引用方向、多篇种子路径和实际数据源。
候选只写入探索暂存区，用户确认导入后才进入 `literature_user_papers`。

`POST /api/v1/research/citations` 使用 `limit_mode=limited|all` 和可空
`limit_per_seed` 表达上限：`limited` 接受 1～1,000,000,000 的正整数，实际不足时返回
全部；`all` 不应用数量上限。额度按每篇种子、每个方向分别计算，年份过滤和来源内去重
在截断前完成。OpenAlex 使用 cursor 分页，Semantic Scholar 使用 offset 分页，
探索记录中的 `progress` 返回当前种子、方向、页码和已获取数量。

证据矩阵从 `rag.chunks` 均匀采样首尾和中间章节，非空 AI 单元格必须绑定有效片段；
没有有效证据时返回“资料不足”，未配置 LLM 时只生成规则定位的原文摘录。人工确认状态
优先于后续自动抽取。`POST /api/v1/survey-draft` 可传 `matrix_id`，此时只使用状态为
`verified` 且非空的矩阵单元格作为综述证据。

### 采集与任务

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/v1/ingest/runs` | 创建采集任务（202） |
| `GET` | `/api/v1/ingest/runs` | 查看任务列表 |
| `GET` | `/api/v1/ingest/runs/{id}` | 查看任务详情 |
| `GET` | `/api/v1/ingest/sources` | 数据源可用列表、最近同步状态、调度配置 |

### 用户文献库

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/v1/library/papers` | 当前用户的文献列表 |
| `DELETE` | `/api/v1/library/papers/{id}` | 只从当前用户文献库移除论文 |
| `POST` | `/api/v1/admin/library/assign` | 管理员迁移认领历史论文到指定用户 |

除 `/`、`/health` 和接口文档外，业务接口必须携带 Gateway 签发的短期
`Authorization: Bearer ...` 令牌。服务端从令牌确定 `user_id`；缺失、伪造、过期或
令牌中的角色不满足管理员要求时分别返回 `401/403`。默认新用户为 0 篇论文，历史
全局论文不会自动出现，需通过本人检索或管理员显式迁移认领。

### 管理

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/v1/admin/rebuild-index` | 重新计算主题统计/演化并触发 API 索引重载 |
| `POST` | `/api/v1/admin/rebuild-graph` | 强制重建 Neo4j 图谱 |
| `POST` | `/api/v1/admin/export` | 导出论文、主题、图谱和作者数据集到 `output/` |
| `POST` | `/api/v1/admin/reload` | 从 PostgreSQL 立即重载内存数据集与图谱 |

为兼容旧调用保留路由：`/api/topic-evolution`、`/api/search`、
`/api/semantic-search`、`/api/context`、`/api/survey-draft`。

## 数据源与采集

内置适配器：`arxiv`、`openalex`、`crossref`、`semantic_scholar`（`s2`）、
`zenodo`、`figshare`、`pubmed`。

采集流程：`adapter.fetch` → 字段标准化与清洗 → 使用 `passes_corpus_filter` 去除明显
非 CS/AI 噪声 → DOI/标题年份去重 → PostgreSQL upsert → 主题统计/演化重建 →
`dataset_revision` 递增。

```powershell
# 使用 PostgreSQL 和指定源
uv run python -m app.ingestion.cli `
  --sources arxiv,openalex `
  --queries "graph neural network|large language model" `
  --per-query-limit 3 --max-results 6

# 文件模式，不连接数据库
uv run python -m app.ingestion.cli --no-db --sources arxiv `
  --queries "software engineering" --per-query-limit 1 --max-results 1
```

## Worker 与定时任务

```powershell
docker compose up -d litflow-worker
docker compose logs -f litflow-worker
```

Worker 通过 PostgreSQL `literature_ingest_runs` 队列串行消费任务，支持 `ingest`、
`rebuild_index`、`rebuild_graph`、`export` 四类任务。默认每天 03:00（Asia/Shanghai）
创建一次定时采集任务；Worker 重启时会将超过 30 分钟仍处于 `running` 的中断任务重新排队。

`litflow-rag-worker` 使用独立 `Dockerfile.rag` 镜像消费 `rag.jobs`，支持
`index_document`（payload `force=true` 表示重建）和 `delete_document`。Docling、
RAG-Anything 与 PyTorch 等重依赖只在 RAG Worker 镜像中安装，不进入轻量 API 镜像。
运维与评测命令：

```powershell
docker compose exec litflow-api python -m app.rag.cli status
docker compose exec litflow-api python -m app.rag.cli retrieve "query" `
  --paper-id <paper-id> --viewer-user-id <user-id> --limit 6
docker compose exec litflow-api python -m app.rag.cli evaluate `
  /app/data/eval/rag_eval_cases.jsonl --viewer-user-id <user-id> --limit 6
```

## 离线处理与导出

```powershell
uv run python -m app.processing.cli --no-db --mode all
uv run python -m app.processing.cli --no-db --mode export --output-dir output
uv run python -m app.processing.cli --no-db --mode authors --output-dir output
uv run python -m app.processing.cli --no-db --mode snapshot
```

`--mode all` 同时刷新 `data/` 下运行快照和 `output/` 下导出文件。`export` 生成：

- `papers_dataset.csv/json`
- `topics.csv`、`paper_topic.csv`
- `topic_summary.json`
- `topic_evolution.csv`（长表）与 `topic_evolution_wide.csv`（宽表）
- `topic_kg_nodes.csv`、`topic_kg_edges.csv`
- `author_collaboration_network.json/csv`
- `author_organization.json/csv`

## 本地开发

```powershell
uv sync --extra dev
$env:DATABASE_URL = ''
$env:NEO4J_ENABLED = 'false'
uv run uvicorn app.main:app --port 8090
```

默认从 `data/` 加载种子数据；配置 `DATABASE_URL` 后自动建表、导入种子并优先使用
PostgreSQL。Neo4j 不可用时关键词检索自动回退本地索引。

## 测试

```powershell
$env:NEO4J_ENABLED = 'false'
$env:DATABASE_URL = ''
uv run --extra dev pytest -q
```

## GloVe 子集

```powershell
uv run python -m app.processing.cli --no-db --mode glove `
  --glove-input data/word_vectors/glove.6B.100d.txt
```

原始 GloVe 文件不纳入版本控制；服务只加载语料相关的 `data/processed/glove_subset.npz`。
