# LitFlow 文献知识图谱扩展

独立扩展包，通过 LitFlow 工作台插件契约提供：

- “能力中心”下方的“LitFlow 文献知识图谱”侧边栏入口；
- `/workspace/extensions/research.literature/workbench` 工作台页面；
- 主题演化、文献检索、知识图谱、智能问答（全文 RAG）、综述工作台五个视图；
- 调用 `literature-service` 的认证后端动作；
- `literature_search`、`live_paper_search`、`topic_evolution`、
  `literature_graph`、`generate_literature_survey`、`literature_rag_answer`
  六个 Agent 工具。
  其中 `literature_search` 查询 LitFlow 本地语料；`live_paper_search`
  实时查询 OpenAlex、Semantic Scholar、arXiv，并把结果写入 LitFlow；
  `literature_rag_answer` 基于当前用户文献库的全文证据回答并返回 `[E#]` 引用；
  `generate_literature_survey` 默认优先使用全文证据，无索引时自动回退摘要。

智能问答页支持查看索引状态、为当前文献库批量创建索引任务、上传 PDF/TXT/Markdown、
调用 BGE-M3/reranker 检索证据并展示页码、章节和原文。相关后端动作包括
`rag_status`、`rag_index`、`rag_upload`、`rag_evidence`、`rag_answer`。

## 部署配置

扩展由 LitFlow Gateway 镜像自动安装，并在 `config.yaml` 的插件配置中启用：

```yaml
plugins:
  - use: deerflow_extension_literature:install
    enabled: true
    required: false
    name: literature
    package: deerflow-extension-literature
    config:
      enabled: true
      service_url: http://litflow-api:8090
```

浏览器模块只调用宿主同源的 `/api/plugins/research.literature/actions/*`，
不直接访问内部文献服务，也不接触数据库或 LLM 密钥。

扩展从宿主工具上下文中的可信 `principal.user_id` 获取当前用户，为该用户的每次
后端调用签发短期 Bearer 令牌。Gateway 与 `literature-api` 必须配置相同的
`LITERATURE_AUTH_SECRET`；浏览器提交的用户 ID 或 `X-Literature-User` 请求头不会
被用作身份依据。论文入库、检索、图谱、综述历史和任务均限定在当前用户范围内。
