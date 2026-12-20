# LitFlow 工作台集成与启动说明

## 架构

```text
浏览器 → http://localhost:2026/workspace
           └─ litflow-nginx
                ├─ / → litflow-frontend (:3000, 品牌化 Next.js)
                └─ /api/ → litflow-gateway (:8001, 品牌化智能体网关)
                             ├─ research.literature 插件（页面 + Agent 工具）
                             │    └─ litflow-api (:8090, FastAPI)
                             │         ├─ litflow-postgres (:5433)
                             │         ├─ litflow-neo4j (:7475 / :7688)
                             │         └─ OpenAI 兼容 LLM API
                             └─ litflow-redis (:6379)

litflow-worker（常驻）
  └─ 定时采集、任务队列消费、索引/图谱重建、数据导出
```

LitFlow 的界面与网关镜像在构建阶段从本机已有的
`deer-flow-dev-frontend:latest`、`deer-flow-dev-gateway:latest` 派生。
这两个镜像只作为只读基底，**不需要启动任何 DeerFlow 容器**，也不会修改
`D:\dev\learn\deer-flow` 仓库。

## 启动步骤

1. 准备本地 `.env`。首次使用时从 `.env.example` 复制，并填写 `YULAN_API_KEY`：

   ```powershell
   Set-Location D:\dev\project\research\12.17\LitFlow
   Copy-Item .env.example .env -ErrorAction SilentlyContinue
   notepad .env
   ```

   模型密钥只保存在本机 `.env`，不要提交到 Git。

2. 若旧 DeerFlow 代理仍占用 `2026` 端口，先停止它：

   ```powershell
   docker stop deer-flow-nginx
   ```

   只需停止这个代理容器，不需要启动或重建 DeerFlow 的 Gateway、Frontend、Redis。

3. 构建并启动 LitFlow 全栈：

   ```powershell
   docker compose up -d --build
   ```

4. 检查容器与健康状态：

   ```powershell
   docker compose ps
   Invoke-RestMethod http://localhost:8090/health
   Invoke-RestMethod http://localhost:2026/health
   docker compose logs --tail=100 litflow-gateway
   ```

   `litflow-gateway` 日志应出现 `Extensions loaded: 1/1`。`health.storage`
   应为 `postgres`，`graphReady` 和 `historyReady` 应为 `true`。

5. 打开工作台：

   - 工作台入口：`http://localhost:2026/workspace`
   - 文献工作台直达：
     `http://localhost:2026/workspace/extensions/research.literature/workbench`
   - 左侧导航：在“能力中心”下方点击 **LitFlow 文献知识图谱**

## 首次启动行为

- `litflow-gateway` 的首次启动会把 `branding/seed/config.yaml` 复制到持久卷，
  自动注册 `research.literature` 插件，并从 `/app/skills` 加载品牌化内置技能。
- PostgreSQL 自动建表；论文表为空时，API/Worker 导入
  `data/datasets/papers_dataset.json` 中的种子数据。
- API 将论文、主题、作者、机构/会议和关系同步到 Neo4j。
- Worker 启动 APScheduler，默认每天 03:00（Asia/Shanghai）创建采集任务。

## 品牌化范围

品牌化全部发生在 LitFlow 仓库的 `branding/` 构建层：

- 工作台顶部栏、侧边栏、欢迎语、错误提示、渠道连接和定时任务；
- 登录页、初始化页、分享页、设置页和关于页；
- 默认智能体名称：`LitFlow`；
- Lead Agent、输入润色、技能说明及相关内置提示词；
- 关于页保留 DeerFlow 开源归属、原作者与 MIT 许可说明。

暂不处理 Landing Page、`/docs` 文档站和博客。内部包名、环境变量、请求头、
插件 ID 等技术标识继续保留 `deerflow`，避免破坏兼容性。
内置技能 `claude-to-deerflow` 在工作台内展示为 `claude-to-litflow`，
并优先读取 `LITFLOW_*` 环境变量，同时兼容旧的 `DEERFLOW_*` 变量名。

## 验收命令

```powershell
# 1. LitFlow 领域服务
Invoke-RestMethod http://127.0.0.1:8090/health

# 2. 工作台与插件注册
(Invoke-RestMethod http://localhost:2026/api/plugins) | ConvertTo-Json -Depth 6

# 3. 默认智能体显示名称应为 LitFlow
(Invoke-RestMethod -Method Post `
  -Uri http://localhost:2026/api/assistants/search `
  -ContentType 'application/json' -Body '{}') | ConvertTo-Json -Depth 6

# 4. 通过同源代理调用文献能力
Invoke-RestMethod -Method Post `
  -Uri http://localhost:2026/api/plugins/research.literature/actions/overview `
  -ContentType 'application/json' -Body '{}'

# 5. 手动创建采集任务并轮询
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
```

## 数据与任务

- 论文主数据、主题映射、演化、任务队列、数据源状态与综述历史均在 PostgreSQL。
- Neo4j 保存 `Paper / Topic / Author / Venue` 节点及 `BELONGS_TO / AUTHORED_BY /
  PUBLISHED_IN / RESEARCH_WITH / RELATED_TO` 关系。
- Worker 轮询 `literature_ingest_runs`，支持 `ingest`、`rebuild_index`、
  `rebuild_graph`、`export`。
- 采集或重建完成后 `dataset_revision` 递增，API 按间隔热刷新并同步图谱。
- 导出文件写入项目根目录 `output/`。

## 环境变量

本地 `.env` 中常用配置：

- `LITFLOW_PORT`：工作台端口，默认 `2026`；
- `BIND_HOST`：工作台监听地址，默认 `127.0.0.1`；
- `YULAN_API_KEY`：LitFlow Gateway 模型密钥；
- `DEER_FLOW_AUTH_DISABLED`：默认 `0`，启用登录/初始化页；仅本地开发时可设为 `1` 免登录；
- `AUTH_JWT_SECRET`：Gateway JWT 签名密钥；
- `BETTER_AUTH_SECRET`：前端登录/初始化页会话签名密钥，与 `AUTH_JWT_SECRET` 均应设置为至少 32 位的随机值；
- `LITERATURE_ISOLATION_ENABLED`：默认 `true`，论文、检索、主题、图谱、综述和任务按用户隔离；
- `LITERATURE_AUTH_SECRET`：Gateway 与 literature-service 共享的服务令牌签名密钥，至少 32 位；
- `DEER_FLOW_DATE_TIMEZONE`：Agent 日期上下文时区，默认 `Asia/Shanghai`；
- `NEO4J_PASSWORD`、`POSTGRES_PASSWORD`：Docker 数据层密码；
- `INGEST_ENABLED`、`INGEST_SCHEDULE_HOUR`、`INGEST_SCHEDULE_MINUTE`：定时采集；
- `INGEST_SOURCES`、`INGEST_QUERIES`、`INGEST_MAX_RESULTS`、
  `INGEST_PER_QUERY_LIMIT`：采集范围与规模；
- `SEMANTIC_SCHOLAR_API_KEY`、`OPENALEX_API_KEY`、`OPENALEX_EMAIL`：可选数据源凭据；
  Semantic Scholar 匿名公共接口经常返回 HTTP 429，建议配置
  `SEMANTIC_SCHOLAR_API_KEY` 以稳定覆盖该来源；
- `DATASET_REFRESH_SECONDS`、`WORKER_POLL_SECONDS`：热刷新与轮询间隔。

`llm_config.properties` 只用于 `litflow-api` 的综述生成；工作台 Agent 使用
`branding/seed/config.yaml` 中配置的 `YULAN_API_KEY`。这两个密钥文件已被
`.gitignore` 排除，请勿提交。

## 端口

| 服务 | 地址 |
| --- | --- |
| LitFlow 统一入口 | `http://localhost:2026` |
| LitFlow 工作台 | `http://localhost:2026/workspace` |
| FastAPI / Swagger | `http://127.0.0.1:8090/docs` |
| LitFlow API | `http://127.0.0.1:8090` |
| Neo4j Browser | `http://127.0.0.1:7475` |
| Neo4j Bolt | `127.0.0.1:7688` |
| PostgreSQL | `127.0.0.1:5433` |

## 常用命令

```powershell
docker compose ps
docker compose logs -f litflow-gateway
docker compose logs -f litflow-frontend
docker compose logs -f litflow-api
docker compose logs -f litflow-worker
docker compose restart litflow-gateway litflow-frontend litflow-nginx
docker compose down
```

不要使用 `docker compose down -v`，除非确认要删除 PostgreSQL、Neo4j、Redis 与
Gateway 的运行数据卷。

## 常见问题

- **2026 端口被占用**：执行 `docker stop deer-flow-nginx`，再执行
  `docker compose up -d`。
- **模型请求失败或提示缺少 Key**：确认 LitFlow 本地 `.env` 中设置了
  `YULAN_API_KEY`，然后执行 `docker compose up -d litflow-gateway` 重建容器。
- **基底镜像不存在**：需要先在本机构建过 DeerFlow 的两个 `dev` 镜像；
  LitFlow 只读取镜像层，不读取或修改 DeerFlow 源码目录。
- **插件未加载**：查看 `docker compose logs litflow-gateway`，确认出现
  `Extensions loaded: 1/1`，并检查 `docker compose exec litflow-gateway
  /app/backend/.venv/bin/python -m pip show deerflow-extension-literature`。
