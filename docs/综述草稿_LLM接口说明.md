# 分主题综述草稿（LLM）

## 功能

- **提示词模板**：`SurveyPromptTemplates` 约束模型输出 **核心观点、发展脉络、代表工作与里程碑、未来方向**，并要求按 Markdown 分段；**代表论文与证据句**、**关键术语定义**须标注 `[证据 Sx]`，便于人工修订。
- **数据来源**：与 `/api/context` 相同，从本地 CSV 经 `TopicContextService` 筛选代表论文，用户提示词中为每篇论文编号 `[S1]…[Sn]` 并附摘要证据。

## HTTP 接口

```http
GET /api/survey-draft?topic=图神经网络&k=8
```

返回 JSON：

- `draftMarkdown`：模型生成的综述草稿（Markdown），或未配置 Key 时的「系统提示词 + 用户提示词」副本。
- `dryRun`：未调用远程模型时为 `true`。
- `papers`：`refId`（`S1`…）、`title`、`year`、`url`、`abstractSnippet`（证据片段，供核对）。
- `userPromptForCopy`：未配置 API 或失败时，可整段复制到外部大模型。
- `model`：使用的模型名（若已配置）。
- `error`：LLM 调用失败时的错误信息（若有）。

## 配置方式（任选其一，优先级从上到下）

### 1. 环境变量（OpenAI 兼容）

| 变量 | 说明 | 默认 |
|------|------|------|
| `OPENAI_API_KEY` 或 `LLM_API_KEY` | API 密钥 | 无（不调用远程） |
| `LLM_BASE_URL` | 服务根 URL | `https://api.openai.com` |
| `LLM_MODEL` | 模型名 | `gpt-4o-mini` |
| `LLM_MAX_TOKENS` | 最大生成 token | `4096` |
| `LLM_TEMPERATURE` | 温度 | `0.25` |

### 2. 本地配置文件（推荐 Windows / 不便设环境变量时）

在项目根目录复制 `llm_config.properties.example` 为 **`llm_config.properties`**（或放在 **`data/llm_config.properties`**），编辑：

- **`openai.api.key`**：必填，你的 `sk-...` 密钥  
- **`llm.base.url`**：可选，国内兼容网关请填对方提供的根地址（不含 `/v1`）  
- **`llm.model`**、**`llm.max.tokens`**、**`llm.temperature`**：可选  

密钥文件已加入 `.gitignore`，勿提交到 Git。

**优先级**：环境变量 `OPENAI_API_KEY` / `LLM_API_KEY` **优先于** 配置文件。

国内兼容 OpenAI 格式的网关，将 `LLM_BASE_URL` 或 `llm.base.url` 设为对应根地址即可（路径仍为 `/v1/chat/completions`）。

## 国内网络说明

若出现 **`Connection timed out` 访问 `api.openai.com`**，多为大陆网络无法直连 OpenAI。请任选其一：

- 改用 **DeepSeek、硅基流动、阿里云百炼** 等提供的 **OpenAI 兼容接口**，在配置里修改 **`llm.base.url`** 与 **`llm.model`**，并使用**该服务商**申请的 API Key（与 OpenAI 官方密钥**不通用**）。
- 或仅在可访问国际网络的环境下使用 **`https://api.openai.com`**。

若某厂商的完整路径不是 `base + /v1/chat/completions`，可在配置中设置 **`llm.chat.url`**（或环境变量 **`LLM_CHAT_URL`**）为**完整 POST 地址**。

## 相关类

- `com.literature.dataset.survey.SurveyPromptTemplates`
- `com.literature.dataset.survey.LlmChatClient`
- `com.literature.dataset.survey.SurveyDraftService`
- `com.literature.dataset.survey.SurveyDraftResult`
