/**
 * 分主题「综述草稿」业务流程：上下文 + 结构化提示词 + 可选 LLM。
 * <p>
 * {@link com.literature.dataset.survey.SurveyDraftService}
 * 先调用 {@link com.literature.dataset.context.TopicContextService} 拿到证据集合，
 * 再通过 {@link com.literature.dataset.survey.LlmChatClient} 请求 OpenAI 兼容接口；
 * 未配置密钥时降级为可复制提示词 + 结构化占位 Markdown。<br>
 * {@link com.literature.dataset.survey.SurveyPromptTemplates}
 * 与 {@code structuring} 子包中的解析/渲染组件共同约束模型只输出 JSON 再转成展示用 Markdown。
 */
package com.literature.dataset.survey;
