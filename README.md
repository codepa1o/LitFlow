# LitFlow

LitFlow 是面向科研文献的知识图谱与智能综述平台。系统统一集成在 DeerFlow 工作台
`http://localhost:2026/workspace`，在左侧“能力中心”下方提供 **LitFlow 文献知识图谱**
入口，同时提供独立的 FastAPI 接口文档。

当前版本已完成 Java → Python/FastAPI 迁移，运行时不依赖 JDK、Maven 或旧版
`SearchServer`。文献采集、清洗、主题分类、语义检索、知识图谱、综述生成、历史记录、
定时任务与离线导出全部由 Python 实现。

## 系统架构

```text
DeerFlow Workspace (:2026)
  └─ research.literature 扩展（工作台页面 + Agent 工具）
       └─ litflow-api (:8090, FastAPI)
            ├─ PostgreSQL (:5433) 论文主数据、主题、任务队列、综述历史
            ├─ Neo4j (:7475 / :7688) 论文-主题-作者-机构-关键词图谱
            ├─ GloVe 子集 + TF-IDF 混合语义索引
            └─ OpenAI 兼容 LLM API

litflow-worker（常驻）
  ├─ APScheduler 每日定时采集（默认 03:00 Asia/Shanghai）
  ├─ 消费 PostgreSQL 任务队列
  └─ 执行采集、索引重建、图谱重建、数据导出
```

## 快速启动

前置条件：Docker Desktop 已启动；如需使用统一工作台，先启动 DeerFlow。

```powershell
# 1. 启动 DeerFlow（已有运行中的实例可跳过）
Set-Location D:\dev\learn\deer-flow\docker
docker compose -f docker-compose-dev.yaml up -d

# 2. 启动 LitFlow
Set-Location D:\dev\project\research\12.17\LitFlow
Copy-Item .env.example .env -ErrorAction SilentlyContinue
docker compose up -d --build

# 3. 检查服务
docker compose ps
Invoke-RestMethod http://127.0.0.1:8090/health
```

访问地址：

- DeerFlow 工作台：`http://localhost:2026/workspace`
- LitFlow 工作台直达：`http://localhost:2026/workspace/extensions/research.literature/workbench`
- FastAPI 文档：`http://127.0.0.1:8090/docs`
- Neo4j Browser：`http://127.0.0.1:7475`
- PostgreSQL：`127.0.0.1:5433`（数据库 `litflow`，用户 `litflow`）

首次启动时，API/Worker 会将 `data/datasets/papers_dataset.json` 中的种子数据导入
PostgreSQL，并同步到 Neo4j。后续数据采集会持久化到 PostgreSQL，API 通过
`dataset_revision` 自动热刷新内存索引和图谱。

## 服务与端口

| 服务 | 容器 | 端口 | 说明 |
| --- | --- | --- | --- |
| `litflow-api` | `litflow-api` | `127.0.0.1:8090` | FastAPI 领域服务 |
| `litflow-worker` | `litflow-worker` | 无 | 定时采集与后台任务 |
| `neo4j` | `litflow-neo4j` | `127.0.0.1:7475 / 7688` | Browser / Bolt |
| `postgres` | `litflow-postgres` | `127.0.0.1:5433` | 主数据与任务队列 |

## 核心功能

- **多源采集**：arXiv、OpenAlex、CrossRef、Semantic Scholar、Zenodo、Figshare、PubMed。
- **数据清洗与去重**：控制字符/引号清洗、占位摘要识别、DOI 规范化、DOI 或
  标题+年份去重、CS/AI 语料过滤。
- **主题体系**：围绕 8 大计算机/AI 主题进行关键词加权分类，并统计主题热度、影响力和
  年度演化。
- **检索**：Neo4j 关键词检索（不可用时自动回退本地检索）+ TF-IDF/GloVe 混合语义检索。
- **知识图谱**：论文、主题、作者、机构/会议、关键词、年份节点及共现/归属/发表关系。
- **综述生成**：主题上下文构建、代表论文证据表、OpenAI 兼容 LLM 调用、无密钥证据化降级、
  PostgreSQL 历史持久化。
- **任务调度**：每日定时采集、手动触发采集、索引重建、图谱重建、数据集导出。
- **离线处理**：论文快照、主题汇总、主题演化、主题知识图谱 CSV、作者合作网络与
  作者-机构数据集导出。

## 采集与调度

### 定时采集

`litflow-worker` 默认每天 `03:00`（`Asia/Shanghai`）创建一个采集任务，消费任务时执行：

1. 按查询词请求配置的数据源；
2. 标准化字段并过滤非计算机/AI 噪声；
3. 去重并写入 `literature_papers`；
4. 更新主题统计与 `literature_topic_evolution`；
5. 增加 `dataset_revision`，触发 API 热刷新和 Neo4j 同步。

当前默认数据源为 `arxiv,openalex,crossref`，可通过 `.env` 修改：

```dotenv
INGEST_ENABLED=true
INGEST_SCHEDULE_HOUR=3
INGEST_SCHEDULE_MINUTE=0
INGEST_SOURCES=arxiv,openalex,crossref
INGEST_MAX_RESULTS=40
INGEST_PER_QUERY_LIMIT=5
INGEST_QUERIES=graph neural network|large language model
SEMANTIC_SCHOLAR_API_KEY=
```

多个查询词用 `|` 分隔。可选数据源：`arxiv`、`openalex`、`crossref`、
`semantic_scholar`（别名 `s2`）、`zenodo`、`figshare`、`pubmed`。

### 手动触发

```powershell
# 创建采集任务（202）
$body = @{
  sources = @("arxiv", "openalex")
  queries = @("graph neural network link prediction")
  per_query_limit = 3
  max_results = 6
} | ConvertTo-Json
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8090/api/v1/ingest/runs `
  -ContentType 'application/json' -Body $body

# 查看任务状态
Invoke-RestMethod http://127.0.0.1:8090/api/v1/ingest/runs
Invoke-RestMethod http://127.0.0.1:8090/api/v1/ingest/runs/<run_id>

# 查看数据源状态与调度配置
Invoke-RestMethod http://127.0.0.1:8090/api/v1/ingest/sources
```

### 容器内命令行采集

```powershell
docker compose exec litflow-worker python -m app.ingestion.cli `
  --sources arxiv --queries "graph neural network" `
  --per-query-limit 2 --max-results 4
```

## 数据库表

### PostgreSQL

| 表 | 说明 |
| --- | --- |
| `literature_papers` | 论文主数据、DOI、作者、关键词、来源、内容哈希、原始载荷 |
| `literature_topics` | 8 个主题及热度、影响力、论文数 |
| `literature_paper_topics` | 论文-主题归属及概率 |
| `literature_topic_evolution` | 年度主题演化序列 |
| `literature_ingest_runs` | 采集/重建/导出任务队列与执行结果 |
| `literature_source_state` | 数据源最近同步状态与错误 |
| `literature_meta` | 数据集版本号等元数据 |
| `literature_survey_drafts` | 综述历史草稿（按用户隔离） |

论文主表仍以 `data/datasets/papers_dataset.json` 作为首次启动种子；无 PostgreSQL 时
服务会自动回退为文件模式。

### Neo4j

`litflow-api` 按数据集指纹全量同步带 `literatureSource = "python-service"` 的子图：

- 节点：`Paper`、`Topic`、`Author`、`Venue`
- 关系：`BELONGS_TO`、`AUTHORED_BY`、`PUBLISHED_IN`、`RESEARCH_WITH`、`RELATED_TO`

## 离线处理与导出

```powershell
# 本地文件模式生成快照 + 导出 output/
uv run --project literature-service python -m app.processing.cli --no-db --mode all

# 从 PostgreSQL 读取并导出
uv run --project literature-service python -m app.processing.cli --mode export

# 仅生成作者合作网络与作者-机构数据集
uv run --project literature-service python -m app.processing.cli --no-db --mode authors

# 重新生成 GloVe 子集
uv run --project literature-service python -m app.processing.cli --no-db --mode glove `
  --glove-input data/word_vectors/glove.6B.100d.txt
```

容器运行时也可调用管理接口：

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8090/api/v1/admin/rebuild-index
Invoke-RestMethod -Method Post http://127.0.0.1:8090/api/v1/admin/rebuild-graph
Invoke-RestMethod -Method Post http://127.0.0.1:8090/api/v1/admin/export
Invoke-RestMethod -Method Post http://127.0.0.1:8090/api/v1/admin/reload
```

导出结果写入 `output/`，包括 `papers_dataset.csv/json`、`topics.csv`、
`paper_topic.csv`、`topic_summary.json`、主题演化 CSV、主题知识图谱节点/边 CSV、
`author_collaboration_network.*` 与 `author_organization.*`。

## 配置

复制 `.env.example` 为 `.env`，按需修改：

- `NEO4J_PASSWORD`、`POSTGRES_PASSWORD`：Docker 数据层密码；
- `DEERFLOW_NETWORK`：DeerFlow Docker 网络名；
- `INGEST_*`：定时采集、数据源、条数与查询词；
- `DATASET_REFRESH_SECONDS`、`WORKER_POLL_SECONDS`：热刷新与任务轮询间隔；
- `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` / `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`：
  覆盖 `llm_config.properties`。

`llm_config.properties` 与 `.env` 已被 `.gitignore` 排除，请勿提交密钥。

## DeerFlow 扩展

扩展源码位于 `extensions/deerflow-extension-literature/`，通过同源接口
`/api/plugins/research.literature/actions/*` 调用 `http://litflow-api:8090`。
安装/升级方法见 `docs/DeerFlow集成与启动说明.md`。

## 测试

```powershell
Set-Location literature-service
$env:NEO4J_ENABLED = 'false'
$env:DATABASE_URL = ''
uv run --extra dev pytest -q
```

完整端到端检查：

```powershell
docker compose up -d --build
Invoke-RestMethod http://127.0.0.1:8090/health
docker compose logs --tail=100 litflow-worker
```

## 仓库结构

| 路径 | 说明 |
| --- | --- |
| `literature-service/` | FastAPI 服务、Worker、采集/处理模块与测试 |
| `extensions/deerflow-extension-literature/` | DeerFlow 工作台扩展与 Agent 工具 |
| `docker-compose.yml` | API、Worker、PostgreSQL、Neo4j 编排 |
| `data/` | 种子数据、GloVe 子集、演化回退数据与可选原始词向量 |
| `docs/` | 架构、代码、系统与集成说明，以及历史论文/开题文档 |
| `output/` | 离线导出产物（运行后生成，已忽略） |

## 常用运维命令

```powershell
docker compose logs -f litflow-api
docker compose logs -f litflow-worker
docker compose restart litflow-api litflow-worker
docker compose down
```

不要使用 `docker compose down -v`，除非确认要删除 PostgreSQL 与 Neo4j 数据卷。
