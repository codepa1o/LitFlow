# 分主题综述草稿（LLM）

## 功能

- **证据上下文**：`app/survey.py` 根据主题词在本地论文中检索并加权排序，选出 Top-K
  代表论文，构造带 `[S1]…[Sn]` 编号、摘要片段与来源链接的上下文。
- **提示词约束**：要求模型按核心观点、发展脉络、代表工作、未来方向组织 Markdown，
  关键结论和术语定义引用证据编号。
- **降级能力**：未配置 API Key 或远程调用失败时返回 `dryRun=true` 的证据化草稿，
  同时提供可复制到外部大模型使用的提示词。
- **历史记录**：通过 `POST /api/v1/survey-draft` 生成并写入 PostgreSQL
  `literature_survey_drafts`，按网关传递的已认证用户 ID 隔离。

## HTTP 接口

### 生成综述

```http
POST /api/v1/survey-draft
Authorization: Bearer <短期服务令牌>
Content-Type: application/json

{
  "topic": "graph neural network",
  "k": 8,
  "focus": "link prediction",
  "style": "comprehensive",
  "save": true
}
```

返回 JSON 主要字段：

- `id`：保存成功后的历史记录 ID；
- `saved`：是否写入数据库；
- `dryRun`：未调用远程模型时为 `true`；
- `draftMarkdown`：Markdown 综述草稿；
- `structured`：结构化观点、证据、术语与参考文献；
- `papers`：代表论文及摘要证据片段；
- `promptForCopy`：未调用 LLM 时可复制的提示词；
- `model`：模型名；
- `error`：LLM 调用失败时的错误信息。

### 兼容 GET 接口

```http
GET /api/survey-draft?topic=graph%20neural%20network&k=8
```

### 历史记录

```http
GET /api/v1/surveys?limit=20
GET /api/v1/surveys/{draft_id}
```

以上业务接口都要求有效的 `Authorization: Bearer` 身份令牌。令牌由 LitFlow
Gateway 扩展根据当前登录用户签发，`literature-service` 使用共享的
`LITERATURE_AUTH_SECRET` 校验签名、受众、角色和过期时间。浏览器提交的用户 ID
以及旧的 `X-Literature-User` 请求头不再被信任；直接调试 API 时也应由服务端签出
短期令牌，不能手工指定其他用户 ID。

## 配置方式

优先级：环境变量 > `llm_config.properties` > `data/llm_config.properties`。

| 环境变量 | 说明 | 默认值 |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` / `LLM_API_KEY` | API 密钥 | 无（降级） |
| `LLM_BASE_URL` | OpenAI 兼容服务根地址 | `https://api.openai.com` |
| `LLM_CHAT_URL` | 完整 Chat Completions 地址 | 自动拼接 `/v1/chat/completions` |
| `LLM_MODEL` | 模型名 | `gpt-4o-mini` |
| `LLM_TIMEOUT_SECONDS` | 请求超时 | `25` |

本地文件配置示例见根目录 `llm_config.properties.example`：

```properties
openai.api.key=sk-...
llm.base.url=https://api.deepseek.com
llm.model=deepseek-chat
```

密钥文件已被 `.gitignore` 排除，请勿提交。

## 相关代码

- `literature-service/app/survey.py`
- `literature-service/app/main.py`
- `literature-service/app/history.py`
