# LitFlow DeerFlow 扩展

独立扩展包，不属于 DeerFlow 核心代码。它通过 DeerFlow 全栈插件契约提供：

- “能力中心”下方的“LitFlow 文献知识图谱”侧边栏入口；
- `/workspace/extensions/research.literature/workbench` 工作台页面；
- 主题演化、文献检索、知识图谱、综述工作台四个视图；
- 调用 `literature-service` 的认证后端动作；
- `literature_search`、`topic_evolution`、`literature_graph`、
  `generate_literature_survey` 四个 Agent 工具。

## 部署配置

扩展安装后，在 DeerFlow `config.yaml` 的插件配置中设置 `service_url`：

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
