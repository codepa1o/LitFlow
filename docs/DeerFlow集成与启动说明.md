# LitFlow × DeerFlow 集成与启动说明

## 架构

```text
浏览器 → http://localhost:2026/workspace
           └─ DeerFlow Gateway (8001)
                └─ research.literature 扩展（后端动作 + Agent 工具）
                     └─ litflow-api (Docker :8090)
                          ├─ litflow-neo4j (Docker 7475 / 7688)
                          ├─ litflow-postgres (Docker 5433)
                          ├─ 本地论文数据集与 GloVe 子集
                          └─ OpenAI 兼容 LLM API
```

DeerFlow 仍是统一前门；原 Java 服务保留在 `:8082` 用于回滚对照，不再作为新界面
的依赖。浏览器只访问 DeerFlow 同源接口，Neo4j 密码与 LLM Key 保留在服务端。

## 启动

1. 启动 DeerFlow Docker Compose，确保 2026 入口和 `deer-flow-dev_deer-flow-dev`
   网络存在：

   ```powershell
   Set-Location D:\dev\learn\deer-flow\docker
   docker compose -f docker-compose-dev.yaml up -d
   ```

2. 在项目根目录启动文献数据层与 Python 服务：

   ```powershell
   docker compose up -d --build
   ```

3. 查看服务状态：

   ```powershell
   docker compose ps
   Invoke-RestMethod http://localhost:8090/health
   ```

4. 首次启动会在 Neo4j 中自动导入 1225 篇论文、8 个主题与作者关系；PostgreSQL
   自动创建综述历史表。数据或密码更新后请重启服务。

5. 安装/更新 DeerFlow 扩展（仅扩展变更时需要）：

   ```powershell
   docker exec deer-flow-gateway rm -rf /tmp/deerflow-extension-literature
   docker cp extensions\deerflow-extension-literature deer-flow-gateway:/tmp/deerflow-extension-literature
   # 首次安装
   docker exec deer-flow-gateway uv run --frozen --no-group extensions `
     deerflow extensions install /tmp/deerflow-extension-literature --yes
   # 已安装过则改用 upgrade
   docker exec deer-flow-gateway uv run --frozen --no-group extensions `
     deerflow extensions upgrade /tmp/deerflow-extension-literature --yes
   docker restart deer-flow-gateway
   ```

   如果 `docker restart` 长时间无响应，可改用 `docker stop -t 5 deer-flow-gateway` 后再
   `docker start deer-flow-gateway`。完成后确认日志出现
   `Extensions loaded: 1/1 (deerflow_extension_literature:install)`。

6. 打开 `http://localhost:2026/workspace`，在左侧“能力中心”下方点击
   **LitFlow 文献知识图谱**。直接地址：
   `http://localhost:2026/workspace/extensions/research.literature/workbench`

## 验收

```powershell
# LitFlow 健康检查：papers=1225, graphReady=true, historyReady=true
Invoke-RestMethod http://localhost:8090/health

# DeerFlow 扩展注册：应包含 research.literature、10 个后端动作、4 个 Agent 工具
Invoke-RestMethod http://localhost:2026/api/plugins

# 通过 DeerFlow 同源代理调用文献领域能力
Invoke-RestMethod -Method Post `
  -Uri http://localhost:2026/api/plugins/research.literature/actions/overview `
  -ContentType 'application/json' -Body '{}'
```

浏览器工作台包含四个页签：文献检索（关键词/语义向量）、主题演化、知识图谱、
综述工作台（生成综述并保存到 PostgreSQL 历史）。Agent 聊天中可使用
`literature_search`、`topic_evolution`、`literature_graph`、
`generate_literature_survey` 四个工具。

## 常用命令

```powershell
docker compose logs -f litflow-api
docker compose restart litflow-api
docker compose down
```

不要使用 `docker compose down -v`，除非你确认要删除 `litflow_neo4j_data` 与
`litflow_postgres_data` 等数据卷。

## 环境变量

复制 `.env.example` 为 `.env` 后可覆盖：

- `NEO4J_PASSWORD`：Docker Neo4j 密码；
- `POSTGRES_PASSWORD`：Docker PostgreSQL 密码；
- `DEERFLOW_NETWORK`：DeerFlow 所在 Docker 网络名；
- `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` / `LLM_API_KEY`、`LLM_BASE_URL`、
  `LLM_MODEL`：可选，覆盖 `llm_config.properties`。

## 已有端口

| 服务 | 端口 |
| --- | --- |
| DeerFlow 统一入口 | `2026` |
| DeerFlow Gateway | 容器内 `8001` |
| Python 文献 API | `127.0.0.1:8090` |
| Docker Neo4j Browser | `127.0.0.1:7475` |
| Docker Neo4j Bolt | `127.0.0.1:7688` |
| Docker PostgreSQL | `127.0.0.1:5433` |
| 旧 Java 服务（可选回滚） | `8082` |
| 宿主机旧 Neo4j（未被修改） | `7474 / 7687` |
