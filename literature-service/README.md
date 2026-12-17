# LitFlow 文献服务（Python/FastAPI）

`literature-service/` 是 LitFlow 的后端领域服务，也是原 Java 文献演示系统的
Python/FastAPI 迁移层，提供：

- 主题与年度主题演化；
- Neo4j 关键词图谱检索（Neo4j 不可用时自动回退本地检索）；
- TF-IDF + GloVe 子集的混合语义检索；
- 主题上下文与代表论文证据整理；
- OpenAI 兼容 LLM 综述生成与证据化降级；
- PostgreSQL 综述历史记录。

## API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/health` | 服务健康状态 |
| `GET` | `/api/v1/overview` | 数据集与依赖状态 |
| `GET` | `/api/v1/topics` | 主题统计 |
| `GET` | `/api/v1/topics/evolution` | 年度主题演化 |
| `POST` | `/api/v1/search/keyword` | Neo4j 关键词检索 |
| `POST` | `/api/v1/search/semantic` | 混合语义检索 |
| `POST` | `/api/v1/graph/explore` | 子图探索 |
| `GET` | `/api/v1/context` | 生成论文上下文 |
| `POST` | `/api/v1/survey-draft` | 生成并保存综述草稿 |
| `GET` | `/api/v1/surveys` | 当前用户综述历史 |
| `GET` | `/api/v1/surveys/{id}` | 读取综述历史 |

同时保留旧 Java 接口的兼容路由：`/api/topic-evolution`、`/api/search`、
`/api/semantic-search`、`/api/context`、`/api/survey-draft`。

## 本地开发

```powershell
uv run --project literature-service uvicorn app.main:app --port 8090
```

启动时会读取原项目数据目录；默认依赖本机 Neo4j 与 PostgreSQL，连接失败不会阻止
API 启动，关键词检索会回退到本地索引。

## GloVe 子集

原始 `glove.6B.100d.txt` 体积很大，服务不直接加载整表。可用以下脚本预先提取
语料相关词向量：

```powershell
uv run --project literature-service python literature-service/scripts/build_glove_subset.py `
  --input data/word_vectors/glove.6B.100d.txt `
  --papers data/datasets/papers_dataset.json `
  --output data/processed/glove_subset.npz
```
