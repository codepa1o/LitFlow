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
