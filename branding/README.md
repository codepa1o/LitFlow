# LitFlow 品牌化层

本目录只属于 LitFlow 仓库，用于在镜像构建阶段把 DeerFlow 运行时改造成 LitFlow
自有工作台。DeerFlow 源码目录不会被读取写入，也不需要保持其容器运行。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `frontend.Dockerfile` | 基于 `deer-flow-dev-frontend` 构建品牌化工作台 |
| `gateway.Dockerfile` | 基于 `deer-flow-dev-gateway` 构建品牌化网关并安装文献扩展 |
| `brand_frontend.mjs` | 替换工作台、登录/分享/设置页的界面文案与链接 |
| `brand_backend.py` | 替换网关用户文案、默认智能体名称和内置提示词 |
| `brand_skills.py` | 替换内置技能提示词中的产品名称 |
| `overrides/` | 覆盖关于页等需要单独维护的内容 |
| `skills/` | 构建镜像使用的内置技能副本 |
| `seed/config.yaml` | 首次启动的网关种子配置，不包含真实密钥 |
| `extensions_config.json` | 运行时扩展开关默认值 |
| `nginx.conf` | 2026 统一入口，转发 `/api/`、流式接口与前端页面 |

## 更新原则

- 产品显示名称统一为 `LitFlow`，默认智能体名称也显示为 `LitFlow`。
- 保留 `deerflow` Python 包名、环境变量、请求头、数据库键和插件 ID 等内部技术标识。
- `claude-to-litflow` 技能优先读取 `LITFLOW_*` 环境变量，并兼容旧的 `DEERFLOW_*` 变量名。
- 关于页保留 DeerFlow 开源归属、原作者和 MIT 许可说明。
- Landing Page、`/docs` 文档站与博客暂不在此层处理。
- 模型密钥只通过本地 `.env` 注入容器，不写入本目录。
