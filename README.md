# LitFlow

LitFlow 是面向科研文献的知识图谱与智能综述平台。系统统一集成在 LitFlow 工作台
`http://localhost:2026/workspace`，在左侧“能力中心”下方提供 **LitFlow 文献知识图谱**
入口，同时提供独立的 FastAPI 接口文档。

当前版本已完成 Java → Python/FastAPI 迁移，运行时不依赖 JDK、Maven 或旧版
`SearchServer`。文献采集、清洗、主题分类、语义检索、知识图谱、综述生成、历史记录、
定时任务与离线导出全部由 Python 实现。

## 系统架构

```text
LitFlow Workspace (:2026, Next.js + Nginx)
  ├─ LitFlow Gateway (:8001, 兼容 DeerFlow 运行时与插件契约)
  │    └─ 默认智能体：LitFlow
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

litflow-research-worker（常驻）
  ├─ 消费引文雪球探索任务并聚合多来源引用关系
  └─ 消费证据矩阵任务，读取 RAG 分块并生成带证据的结构化单元格
```

## 快速启动

前置条件：

- Docker Desktop 已启动。
- 本机已有 `deer-flow-dev-frontend:latest` 与 `deer-flow-dev-gateway:latest`
  两个运行时基底镜像。LitFlow 在构建阶段从它们派生自己的品牌化镜像，不需要启动
  DeerFlow 容器，也不会修改 DeerFlow 仓库。
- 本地 `.env` 中已设置 `YULAN_API_KEY`。
- 首次启动全文 RAG 会构建 Docling/RAG-Anything RAG Worker 镜像；Embedding 和 Rerank
  通过远程 API 提供；本地默认不需要下载 BGE-M3 或 reranker 模型。Docling 解析 PDF 时
  仍会在 RAG Worker 卷中缓存版面/表格模型（除非改用 `RAG_PARSER=pypdf`）；OCR 使用
  RapidOCR 的 ONNX Runtime 后端，避免 PyTorch `weights_only=True` 与旧权重格式的兼容问题。

```powershell
Set-Location D:\dev\project\research\12.17\LitFlow

Copy-Item .env.example .env -ErrorAction SilentlyContinue
# 首次使用时编辑 .env，填入 YULAN_API_KEY；可从原 DeerFlow 本地 .env 复制

# 如果旧的 deer-flow-nginx 占用了 2026 端口，先停止它
docker stop deer-flow-nginx 2>$null

docker compose up -d --build

# 检查服务
docker compose ps
Invoke-RestMethod http://127.0.0.1:8090/health
Invoke-RestMethod http://127.0.0.1:2026/health
```

访问地址：

- LitFlow 工作台：`http://localhost:2026/workspace`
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
| `litflow-nginx` | `litflow-nginx` | `127.0.0.1:2026` | 工作台统一入口与 API 代理 |
| `litflow-frontend` | `litflow-frontend` | 无（容器内 3000） | 品牌化 Next.js 工作台 |
| `litflow-gateway` | `litflow-gateway` | 无（容器内 8001） | 品牌化智能体网关与内置提示词 |
| `litflow-redis` | `litflow-redis` | 无（容器内 6379） | 流式响应桥接与运行状态缓存 |
| `litflow-api` | `litflow-api` | `127.0.0.1:8090` | FastAPI 领域服务 |
| `litflow-worker` | `litflow-worker` | 无 | 定时采集与后台任务 |
| `litflow-research-worker` | `litflow-research-worker` | 无 | 引文雪球探索与证据矩阵抽取 |
| `litflow-rag-worker` | `litflow-rag-worker` | 无 | 全文下载、Docling/RAG-Anything 解析、切块与向量索引 |
| `neo4j` | `litflow-neo4j` | `127.0.0.1:7475 / 7688` | Browser / Bolt |
| `postgres` | `litflow-postgres` | `127.0.0.1:5433` | 主数据、任务队列与 pgvector 证据索引 |

Embedding 与 Rerank 不在本地起模型服务，分别调用 DashScope Compatible Mode 和
SiliconFlow API。

## 核心功能

- **多源采集**：arXiv、OpenAlex、CrossRef、Semantic Scholar、Zenodo、Figshare、PubMed。
- **数据清洗与去重**：控制字符/引号清洗、占位摘要识别、DOI 规范化、DOI 或
  标题+年份去重、CS/AI 语料过滤。
- **主题体系**：围绕 8 大计算机/AI 主题进行关键词加权分类，并统计主题热度、影响力和
  年度演化。
- **检索**：Neo4j 关键词检索（不可用时自动回退本地检索）+ TF-IDF/GloVe 混合语义检索。
- **全文 RAG**：Open Access PDF/上传文件解析、页码与章节感知切块、DashScope
  `text-embedding-v4` 向量、pgvector + 关键词混合召回、SiliconFlow
  `BAAI/bge-reranker-v2-m3` 重排、带 `[E1]` 引用的问答与综述全文证据模式。
- **知识图谱**：论文、主题、作者、机构/会议、关键词、年份节点及共现/归属/发表关系。
- **综述生成**：主题上下文构建、代表论文证据表、OpenAI 兼容 LLM 调用、无密钥证据化降级、
  PostgreSQL 历史持久化。
- **引文雪球**：从种子论文向前追踪施引文献、向后追踪参考文献，多数据源自动回退；
  候选先进入暂存区，人工确认后才导入个人文献库。
- **证据矩阵**：将多篇论文的方法、数据集、结果、局限和复现资源抽取为可编辑对比表，
  每个 AI 单元格附页码和原文证据，人工确认后可驱动综述生成。
- **任务调度**：每日定时采集、手动触发采集、索引重建、图谱重建、数据集导出。
- **离线处理**：论文快照、主题汇总、主题演化、主题知识图谱 CSV、作者合作网络与
  作者-机构数据集导出。

## 全文 RAG

系统在 `rag` schema 中保存文档状态、异步任务、章节切块和 pgvector 向量；RAG
Worker 使用 RAG-Anything 的 Docling 解析适配器（`raganything==1.4.4`、
`lightrag-hku==1.4.16`、`docling==2.159.1`），无 PDF 或解析失败时回退到标题+摘要。
证据检索始终先按当前用户可访问的 `paper_id` 过滤，不依赖模型判断权限。

当前运行配置使用 **DashScope Embedding API（`text-embedding-v4`，1024 维）** 和
**SiliconFlow Rerank API（`BAAI/bge-reranker-v2-m3`）**。两者可以使用不同账号和
不同 API Key；Key 只保存在根目录 `.env` 的 `RAG_EMBEDDING_API_KEY` /
`RAG_RERANK_API_KEY` 中。

工作台进入“LitFlow 文献知识图谱”后可在“智能问答”页签中：

- 查看当前个人库/公共池索引状态；
- 实时查看索引进度（已完成、成功、失败、处理中、排队和重试），任务运行期间每 2 秒自动同步；
- 一键为当前范围论文创建索引任务，或上传 PDF/TXT/Markdown；
- 输入研究问题，查看回答及对应的论文、页码、章节和原文片段。

### 主对话知识库模式

主对话输入框工具栏提供“知识库”（摊开的书）开关，默认关闭，并按会话保存在浏览器本地：

- **关闭**：正常对话，不触发 RAG 检索，RAG 工具不会暴露给当前模型调用；
- **开启**：Gateway 在模型调用前强制检索 `scope=all`（当前用户个人库与公共池并集，
  去重后取 6 条证据），把证据注入当前对话模型调用；回答继续使用用户当前选择的
  模型与推理深度，并以 `[E#]` 标注引用；
- 回答下方展示可折叠的“知识库证据 · N 条”卡片，包含论文、年份、页码/章节、原文片段
  和来源链接，刷新或重新进入会话后仍保留；
- 当前可访问范围没有已索引论文时提示“暂无索引 · 去建立”并跳转文献工作台，
  不会自动创建索引任务。

实现链路为：前端会话级开关 → Gateway `LitFlowKnowledgeMiddleware` →
`/api/v1/rag/evidence` → 证据注入当前模型调用 → 引用清洗与证据元数据写回最终
`AIMessage` → 前端折叠证据卡片。

主要接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/v1/rag/status` | 当前范围的索引状态、任务队列、模型与服务信息 |
| `POST` | `/api/v1/rag/index` | 为指定或当前范围论文创建索引/重建任务 |
| `POST` | `/api/v1/rag/upload` | 上传 PDF/TXT/Markdown 并创建私有索引任务 |
| `POST` | `/api/v1/rag/evidence` | 混合召回并返回带页码和原文的证据 |
| `POST` | `/api/v1/rag/query` | 检索证据、调用 DeepSeek 回答并校验引用 |
| `DELETE` | `/api/v1/rag/documents/{paper_id}` | 删除指定论文的 RAG 索引 |

命令行运维与评测：

```powershell
docker compose exec litflow-api python -m app.rag.cli status
docker compose exec litflow-api python -m app.rag.cli index p-0001 --reindex
docker compose exec litflow-api python -m app.rag.cli retrieve "Your question" `
  --paper-id p-0001 --viewer-user-id <user-id> --limit 6
docker compose exec litflow-api python -m app.rag.cli evaluate `
  /app/data/eval/rag_eval_cases.jsonl --viewer-user-id <user-id> --limit 6
```

50 条种子评测集可用 `literature-service/scripts/build_rag_eval_dataset.py` 重新生成；
详细结果和限制见 `docs/RAG_PoC报告.md`。

## 个人微信 ClawBot

登录用户在“设置 → 渠道”中可以扫码绑定自己的微信 ClawBot。绑定使用腾讯官方
iLink 长轮询接口，每个绑定账号有独立轮询游标、消息去重和会话映射；入站消息通过
当前 Gateway 的 ChannelManager 进入同一套 Agent、模型、工具、记忆和文献 RAG，
并使用绑定用户的 `owner_user_id` 隔离文件与会话。

- 凭证由 `litflow-api` 使用 PostgreSQL `pgcrypto` 的 AES-256 加密保存；
- Gateway 仅通过 Docker 内部网络读取凭证，状态目录不保存 `bot_token`；
- 一个 ClawBot 首次发言的微信发送者会固定为该绑定账号的唯一对端；
- 支持二维码、数字验证码、连接状态、重新绑定和解除绑定；
- 连续到达的文件、文字会按会话合并为一个 Agent Turn；
- 首版覆盖私聊文本和完整 Agent 对话，媒体收发与定时主动推送留待后续扩展。

详细部署、接口和排查说明见 `docs/微信个人机器人接入说明.md`。

## 科研证据工作台

工作台新增“引文雪球”和“证据矩阵”两个页签，相关数据保存在 PostgreSQL 的
`research` schema，由 `litflow-research-worker` 异步处理。

页签导航使用工作台容器宽度驱动：空间充足时完整展示，临界宽度时自动压缩间距与内边距；
仍无法容纳时提供左右渐隐、滚动箭头、鼠标滚轮和触控板横向滚动，当前页签会自动滚入
可视区域；更窄时切换为多行布局。选中背景使用平滑滑动胶囊，并对鼠标邻近位置提供
轻微 Dock 式放大；系统开启“减少动态效果”时自动关闭位移和放大动画。

### 引文雪球

- 选择当前文献库中的论文作为种子，支持参考文献、施引文献或双向扩展。
- “每篇每方向上限”支持 10/15/25/40、自定义正整数和“所有”；按每篇种子、
  每个方向独立计算。输入数字大于实际可用数量时返回全部，“所有”不设置内部数量上限。
- 有限数量先应用年份过滤和去重；多篇种子分别计算额度，最终候选按论文去重并合并关系。
- 自动按 OpenAlex、Semantic Scholar、OpenCitations/Crossref 的顺序尝试可用数据源；
  单个来源限流、失败或引用列表被出版商隐藏时继续回退。
- OpenAlex 和 Semantic Scholar 支持分页拉取；长任务实时保存当前种子、方向、页码和
  已获取数量，大结果列表按 50 条分批展示。
- 候选暂存在探索会话中，展示引用方向、关联种子、来源、年份和引用数；用户导入后才
  写入个人文献库，默认不自动触发 RAG 索引。
- 上游错误作为数据源提示保存，不会被解释为“论文没有引用”。

### 证据矩阵

- 选择 1～40 篇当前范围内的论文，按计算机/AI 通用模板或补充字段创建矩阵。
- Worker 从 RAG 分块中均匀采样并调用 LLM；非空单元必须绑定有效原文片段，保存论文、
  页码、章节和原文。无 LLM 时只返回规则定位的原文摘录。
- 单元格区分 AI 草稿、人工已确认、资料不足和不适用；人工确认内容不会被重新抽取覆盖。
- 支持导出 CSV、Markdown，以及只使用人工已确认单元格生成综述草稿。
- 论文尚未建立全文索引时显示“缺少全文证据”，完成 RAG 索引后可重试。

主要接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/v1/research/papers` | 获取当前范围的论文选择列表 |
| `POST` | `/api/v1/research/citations` | 创建引文雪球探索 |
| `GET` | `/api/v1/research/citations` | 查看最近探索 |
| `GET` | `/api/v1/research/citations/{id}` | 查看探索状态和候选论文 |
| `POST` | `/api/v1/research/citations/{id}/import` | 将候选导入个人文献库 |
| `POST` | `/api/v1/research/citations/{id}/decision` | 忽略、恢复候选或更新人工决策 |
| `POST` | `/api/v1/research/matrices` | 创建证据矩阵并排队抽取 |
| `GET` | `/api/v1/research/matrices/{id}` | 查看矩阵、单元格和原文证据 |
| `POST` | `/api/v1/research/matrices/{id}/cells/{row_id}/{column_key}` | 保存人工结论或确认状态 |
| `POST` | `/api/v1/research/matrices/{id}/retry` | 重试失败或缺少全文证据的论文 |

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
OPENALEX_API_KEY=
OPENALEX_EMAIL=
```

多个查询词用 `|` 分隔。可选数据源：`arxiv`、`openalex`、`crossref`、
`semantic_scholar`（别名 `s2`）、`zenodo`、`figshare`、`pubmed`。

### 自然语言实时检索（LitFlow Agent）

LitFlow 中的 `deepseek-flash` 可以通过受控工具 `live_paper_search`
实时查询 OpenAlex、Semantic Scholar 和 arXiv，并把返回结果写入 LitFlow
知识库。该工具只接受上述三个来源，强制校对年份范围，按 DOI、arXiv ID
或“标题+年份”去重，并分别保留引用数、DOI 和开放获取 PDF 链接的缺失状态。

“近三年”统一解释为包含当前自然年在内的三个自然年；例如 2026 年对应
2024–2026。工具也支持显式传入 `from_year` / `to_year`。

后端接口：

```powershell
$body = @{
  query = "GraphRAG"
  sources = @("openalex", "semantic_scholar", "arxiv")
  recent_years = 3
  limit_per_source = 5
  max_results = 15
  sort_by = "relevance"
  persist = $true
} | ConvertTo-Json

Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8090/api/v1/search/live `
  -ContentType 'application/json' -Body $body
```

返回项包含 `title`、`year`、`citations`、`doi`、`pdf_url`、`sources`、
`source_ids` 和 `url`。`citations`、`doi` 或 `pdf_url` 缺失时返回
`null`，不会用 0 或猜测地址代替。单个来源失败不影响其他来源，失败信息
位于 `errors`。`persistence` 会报告新增、更新和新的数据集版本号。

Agent 侧受控工具 `live_paper_search` 固定开启 `persist=true`，默认
`limit_per_source=5`、`max_results=15`（上限分别为 10 和 20），并提示模型
一次调用完成检索、不要按来源拆成多轮重试，也不要擅自写文件。Semantic
Scholar 的匿名公共接口容易返回 HTTP 429，建议在 `.env` 配置
`SEMANTIC_SCHOLAR_API_KEY`；未配置或仍被限流时，结果会标记该来源不可用，
其余来源正常返回并入库。

实时检索默认把各来源合并的总等待时间限制在 18 秒内，HTTP 客户端等待上限为
25 秒，低于 DeerFlow 宿主的 30 秒硬超时。单个来源超时、429 或其他错误只记录在
`errors` 中，已完成的来源仍会合并并返回；只对截止时间前完成的来源执行一次落库，
超时来源不会触发后台补写。
具体参数均在根目录 `.env` 中配置：`LIVE_SEARCH_HTTP_TIMEOUT_SECONDS`、
`LIVE_SEARCH_TOTAL_TIMEOUT_SECONDS`、`LIVE_SEARCH_MAX_ATTEMPTS`、
`LIVE_SEARCH_BACKOFF_SECONDS`、`LIVE_SEARCH_ARXIV_MIN_INTERVAL_SECONDS` 和
`LIVE_SEARCH_CLIENT_TIMEOUT_SECONDS`。

入库后 `dataset_revision` 递增，API 先切换内存数据集与版本号，再在后台
同步 Neo4j；论文数量较多时图同步需要数十秒，但不会阻塞本次检索返回。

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
| `literature_user_papers` | 用户文献库成员关系；决定每篇论文对哪个用户可见 |
| `literature_user_libraries` | 每用户独立的文献库版本号 |
| `literature_user_paper_state` | 用户私有收藏、阅读状态、标签和备注 |
| `literature_search_history` | 用户检索词、来源和入库统计 |
| `literature_topics` | 8 个主题及热度、影响力、论文数 |
| `literature_paper_topics` | 论文-主题归属及概率 |
| `literature_topic_evolution` | 年度主题演化序列 |
| `literature_ingest_runs` | 采集/重建/导出任务队列、所有者与执行结果 |
| `literature_source_state` | 数据源最近同步状态与错误 |
| `literature_meta` | 数据集版本号等元数据 |
| `literature_survey_drafts` | 综述历史草稿（按用户隔离） |

完整的表结构、字段中文注释以及 Gateway SQLite `users` 表说明见
`docs/数据库表结构说明.md`。PostgreSQL 注释会在服务启动执行 `ensure_schema` 时自动写入。

论文主表以 `data/datasets/papers_dataset.json` 作为首次启动的规范元数据种子，但不会
自动加入任何用户文献库。新用户默认空库，只有本人检索或导入的论文才会出现在其列表、
检索、主题、图谱、综述和导出中。同一篇论文的引用数等公共元数据保持同步，个人检索
来源和历史相互隔离。

### Neo4j

默认隔离模式按当前用户文献库动态生成图谱，不再把一个全局子图混在 Neo4j 中返回给
所有用户。将 `LITERATURE_ISOLATION_ENABLED=false` 时才兼容旧的全局数据集/Neo4j
模式，生产环境不建议关闭隔离。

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
- `LITFLOW_PORT`：LitFlow 工作台端口（默认 `2026`）；
- `YULAN_API_KEY`：工作台模型网关密钥，只保存在本地 `.env`；
- `DEER_FLOW_AUTH_DISABLED`：默认 `0`，启用登录与首次管理员初始化；仅本地开发时可设为 `1` 免登录；
- `AUTH_JWT_SECRET`：启用登录时使用的会话签名密钥，至少 32 位，只保存在本地 `.env`；
- `LITERATURE_ISOLATION_ENABLED`：默认 `true`，论文库按登录用户隔离；
- `LITERATURE_AUTH_SECRET`：Gateway 与 literature-service 共享的服务令牌签名密钥；
- `WECHAT_ENABLED`、`WECHAT_CREDENTIALS_KEY`：个人微信 ClawBot 开关与凭证加密密钥，
  加密密钥至少 32 位并应与数据库分开保存；
- `LITFLOW_WECHAT_BATCH_IDLE_SECONDS`、`LITFLOW_WECHAT_BATCH_MAX_SECONDS`：连续微信
  文件和文字合并成一轮对话的静默窗口与最大等待时间，默认分别为 3 秒和 30 秒；
- `DEER_FLOW_INTERNAL_AUTH_TOKEN`：Gateway 内部调用认证令牌，多进程部署时必须固定；
- `INGEST_*`：定时采集、数据源、条数与查询词；
- `DATASET_REFRESH_SECONDS`、`WORKER_POLL_SECONDS`：热刷新与任务轮询间隔；
- `SEMANTIC_SCHOLAR_API_KEY`：Semantic Scholar API Key，用于避免匿名公共池限流；
- `OPENALEX_API_KEY`、`OPENALEX_EMAIL`：可选的 OpenAlex Key 与联系邮箱；
- `LIVE_SEARCH_*`：实时检索单次/总超时、重试、退避、arXiv 请求间隔和客户端等待上限；
- `RAG_ENABLED`：总开关；`RAG_PARSER=docling|mineru|pypdf` 控制解析器；
- `RAG_VECTOR_ONLY`、`RAG_GRAPH_EXTRACTION_ENABLED`：首版使用纯向量模式，
  图谱抽取开关保留为后续扩展；
- `RAG_EMBEDDING_PROVIDER=dashscope|openai|tei|hash`、`RAG_EMBEDDING_BASE_URL`、
  `RAG_EMBEDDING_API_KEY`、`RAG_EMBEDDING_MODEL`、`RAG_EMBEDDING_DIM`：远程向量 API；
- `RAG_RERANK_PROVIDER=siliconflow|jina|cohere|tei`、`RAG_RERANK_BASE_URL`、
  `RAG_RERANK_API_KEY`、`RAG_RERANK_MODEL`：远程重排 API；
- `RAG_CHUNK_TOKENS`、`RAG_CHUNK_OVERLAP`、`RAG_TOP_K`、`RAG_TOP_N`：切块与召回参数；
- `RAG_MAX_FILE_MB`、`RAG_MAX_PAGES`、`RAG_PARSE_TIMEOUT_SECONDS`、`RAG_ALLOW_PRIVATE_HOSTS`：
  文件、页数、解析超时与下载 SSRF 限制；
- `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` / `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`：
  覆盖 `llm_config.properties`。

`llm_config.properties` 与 `.env` 已被 `.gitignore` 排除，请勿提交密钥。

## 工作台集成与品牌化

扩展源码位于 `extensions/deerflow-extension-literature/`，通过同源接口
`/api/plugins/research.literature/actions/*` 调用 `http://litflow-api:8090`。
Gateway 会从可信登录上下文取得用户 ID，并签发短期 Bearer 令牌；`litflow-api` 的
业务接口不再接受可伪造的 `X-Literature-User` 或匿名默认用户。直接访问 `8090`
调试接口时也必须提供有效服务令牌，正常使用工作台不需要手工处理。
`litflow-gateway` 会从 `branding/` 自动完成界面、登录/分享/设置页、默认智能体
`LitFlow`、内置提示词和内置技能的替换。构建只写入 LitFlow 镜像，不改写 DeerFlow
源码。详细说明见 `docs/DeerFlow集成与启动说明.md`。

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
| `extensions/deerflow-extension-literature/` | LitFlow 工作台扩展与 Agent 工具 |
| `branding/` | 品牌化镜像脚本、种子配置、技能副本与 Nginx 入口配置 |
| `literature-service/app/rag/` | RAG 配置、存储、下载、解析、切块、向量、检索、回答与评测 |
| `docker-compose.yml` | 工作台、网关、API、Worker、RAG Worker、PostgreSQL、Neo4j、Redis 编排；Embedding/Rerank 走远程 API |
| `data/` | 种子数据、GloVe 子集、演化回退、RAG 评测集与可选原始词向量 |
| `docs/` | 架构、代码、系统、集成说明与 RAG 规划/PoC 报告 |
| `output/` | 离线导出产物（运行后生成，已忽略） |

## 常用运维命令

```powershell
docker compose logs -f litflow-api
docker compose logs -f litflow-worker
docker compose logs -f litflow-rag-worker
docker compose logs -f litflow-gateway litflow-frontend
docker compose restart litflow-gateway litflow-frontend litflow-nginx
docker compose down
```

不要使用 `docker compose down -v`，除非确认要删除 PostgreSQL 与 Neo4j 数据卷。
