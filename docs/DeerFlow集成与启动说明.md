# LitFlow × DeerFlow 集成与启动说明

## 架构

```text
浏览器 → http://localhost:2026/workspace
           └─ DeerFlow Gateway (:8001)
                └─ research.literature 扩展（工作台 + Agent 工具）
                     └─ litflow-api (Docker :8090, FastAPI)
                          ├─ litflow-postgres (Docker :5433)
                          ├─ litflow-neo4j (Docker :7475 / :7688)
                          ├─ 本地种子数据与 GloVe 子集
                          └─ OpenAI 兼容 LLM API

litflow-worker（常驻）
  └─ 定时采集、任务队列消费、索引/图谱重建、数据导出
```

DeerFlow 是统一访问入口；浏览器只请求 DeerFlow 同源插件接口，不直接接触
PostgreSQL、Neo4j 密码或 LLM Key。旧 Java 服务与 8082 端口已移除，不再需要 JDK/Maven。

## 启动步骤

1. 启动 DeerFlow，确保 2026 入口和 Docker 网络存在：

   ```powershell
   Set-Location D:\dev\learn\deer-flow\docker
   docker compose -f docker-compose-dev.yaml up -d
   ```

2. 启动 LitFlow 数据层、API 与 Worker：

   ```powershell
   Set-Location D:\dev\project\research\12.17\LitFlow
   Copy-Item .env.example .env -ErrorAction SilentlyContinue
   docker compose up -d --build
   ```

3. 检查容器与健康状态：

   ```powershell
   docker compose ps
   Invoke-RestMethod http://localhost:8090/health
   docker compose logs --tail=80 litflow-worker
   ```

   `health.storage` 应为 `postgres`；`graphReady`、`historyReady` 应为 `true`。

4. 首次启动行为：

   - PostgreSQL 自动建表；
   - API/Worker 检测论文表为空时，将 `data/datasets/papers_dataset.json` 的种子论文导入；
   - API 将论文、主题、作者、机构/会议与关系同步到 Neo4j；
   - Worker 启动 APScheduler，默认每天 03:00（Asia/Shanghai）创建采集任务。

5. 安装/更新 DeerFlow 扩展（仅在扩展源码变化时需要）：

   ```powershell
   docker exec deer-flow-gateway rm -rf /tmp/deerflow-extension-literature
   docker cp extensions\deerflow-extension-literature deer-flow-gateway:/tmp/deerflow-extension-literature

   # 首次安装
   docker exec deer-flow-gateway uv run --frozen --no-group extensions `
     deerflow extensions install /tmp/deerflow-extension-literature --yes

   # 已安装过则升级
   docker exec deer-flow-gateway uv run --frozen --no-group extensions `
     deerflow extensions upgrade /tmp/deerflow-extension-literature --yes
   docker restart deer-flow-gateway
   ```

   如果 `docker restart` 长时间无响应，可依次执行
   `docker stop -t 5 deer-flow-gateway` 与 `docker start deer-flow-gateway`。
   日志应出现 `Extensions loaded: 1/1`。

6. 打开工作台：

   - `http://localhost:2026/workspace`
   - 左侧“能力中心”下方点击 **LitFlow 文献知识图谱**
   - 直达地址：
     `http://localhost:2026/workspace/extensions/research.literature/workbench`

## 验收命令

```powershell
# 1. LitFlow 后端
Invoke-RestMethod http://127.0.0.1:8090/health

# 2. DeerFlow 扩展注册
Invoke-RestMethod http://localhost:2026/api/plugins

# 3. 通过 DeerFlow 同源代理调用领域能力
Invoke-RestMethod -Method Post `
  -Uri http://localhost:2026/api/plugins/research.literature/actions/overview `
  -ContentType 'application/json' -Body '{}'

# 4. 创建手动采集任务并轮询
$body = @{
  sources = @("arxiv")
  queries = @("graph neural network link prediction")
  per_query_limit = 1
  max_results = 1
} | ConvertTo-Json
$run = Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8090/api/v1/ingest/runs `
  -ContentType 'application/json' -Body $body
Start-Sleep -Seconds 8
Invoke-RestMethod "http://127.0.0.1:8090/api/v1/ingest/runs/$($run.id)"

# 5. 离线导出任务
Invoke-RestMethod -Method Post http://127.0.0.1:8090/api/v1/admin/export
```

工作台包含四个页签：文献检索（关键词/语义）、主题演化、知识图谱、综述工作台。
Agent 聊天可使用 `literature_search`、`topic_evolution`、`literature_graph`、
`generate_literature_survey` 四个工具。

## 数据与任务

- 论文主数据、主题映射、演化、任务队列、数据源状态与综述历史均在 PostgreSQL；
- Neo4j 保存 `Paper / Topic / Author / Venue` 节点及 `BELONGS_TO / AUTHORED_BY /
  PUBLISHED_IN / RESEARCH_WITH / RELATED_TO` 关系；
- Worker 轮询 `literature_ingest_runs`，支持 `ingest`、`rebuild_index`、
  `rebuild_graph`、`export`；
- 采集或重建完成后 `dataset_revision` 递增，API 按间隔自动热刷新并同步图谱；
- 导出文件写入项目根目录 `output/`。

## 环境变量

复制 `.env.example` 为 `.env` 后可覆盖：

- `NEO4J_PASSWORD`、`POSTGRES_PASSWORD`：Docker 数据层密码；
- `DEERFLOW_NETWORK`：DeerFlow 所在 Docker 网络名；
- `INGEST_ENABLED`、`INGEST_SCHEDULE_HOUR`、`INGEST_SCHEDULE_MINUTE`：定时采集；
- `INGEST_SOURCES`、`INGEST_QUERIES`、`INGEST_MAX_RESULTS`、
  `INGEST_PER_QUERY_LIMIT`：采集范围与规模；
- `SEMANTIC_SCHOLAR_API_KEY`：可选的 Semantic Scholar API Key；
- `DATASET_REFRESH_SECONDS`、`WORKER_POLL_SECONDS`：热刷新与轮询间隔；
- `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` / `LLM_API_KEY`、`LLM_BASE_URL`、
  `LLM_MODEL`：覆盖 `llm_config.properties`。

`llm_config.properties.example` 提供了 DeepSeek/OpenAI 兼容配置模板。密钥文件不要提交
到 Git。

## 端口

| 服务 | 地址 |
| --- | --- |
| DeerFlow 统一入口 | `http://localhost:2026` |
| LitFlow 工作台 | `http://localhost:2026/workspace` |
| FastAPI / Swagger | `http://127.0.0.1:8090/docs` |
| LitFlow API | `http://127.0.0.1:8090` |
| Neo4j Browser | `http://127.0.0.1:7475` |
| Neo4j Bolt | `127.0.0.1:7688` |
| PostgreSQL | `127.0.0.1:5433` |

## 常用命令

```powershell
docker compose ps
docker compose logs -f litflow-api
docker compose logs -f litflow-worker
docker compose restart litflow-api litflow-worker
docker compose down
```

不要使用 `docker compose down -v`，除非确认需要删除 Neo4j 与 PostgreSQL 数据卷。
