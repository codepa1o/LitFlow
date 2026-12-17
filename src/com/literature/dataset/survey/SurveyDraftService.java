package com.literature.dataset.survey;

import com.literature.dataset.context.TopicContextResult;
import com.literature.dataset.context.TopicContextService;
import com.literature.dataset.survey.structuring.PaperEvidenceBuilder;
import com.literature.dataset.survey.structuring.PaperEvidenceRow;
import com.literature.dataset.survey.structuring.StructuredSurveyJsonParser;
import com.literature.dataset.survey.structuring.StructuredSurveyMarkdownRenderer;
import com.literature.dataset.survey.structuring.StructuredSurveyPrompts;
import com.literature.dataset.survey.structuring.StructuredSurveyDraft;

import java.io.IOException;
import java.util.List;
import java.util.Optional;

/**
 * 生成分主题结构化综述：本地预抽取证据 → LLM 仅输出 JSON → 解析并渲染 Markdown。
 */
public class SurveyDraftService {

    private final TopicContextService topicContextService;
    private final LlmChatClient llmClient;

    public SurveyDraftService(TopicContextService topicContextService, LlmChatClient llmClient) {
        this.topicContextService = topicContextService;
        this.llmClient = llmClient;
    }

    public SurveyDraftResult generate(String topic, int topK) throws IOException {
        TopicContextResult ctx = topicContextService.generateContext(topic, topK);
        List<PaperEvidenceRow> evidenceRows = PaperEvidenceBuilder.fromPapers(ctx.getRepresentativePapers());
        String system = StructuredSurveyPrompts.systemJsonOnly();
        String user = StructuredSurveyPrompts.buildUserPrompt(ctx.getTopic(), ctx, evidenceRows);

        if (ctx.getRepresentativePapers().isEmpty()) {
            StructuredSurveyDraft empty = StructuredSurveyDraft.evidenceOnly(ctx.getTopic(), evidenceRows,
                    "未检索到代表论文，无法展开综述。");
            String md = StructuredSurveyMarkdownRenderer.render(empty);
            return new SurveyDraftResult(ctx.getTopic(), md, true, "",
                    null, ctx.getRepresentativePapers(), user, empty.toJsonString());
        }

        if (!llmClient.isConfigured()) {
            StructuredSurveyDraft partial = StructuredSurveyDraft.evidenceOnly(ctx.getTopic(), evidenceRows,
                    "未配置 LLM，下列为机器抽取的证据表；复制用户提示词调用模型后可得到完整 JSON 结构。");
            String md = SurveyPromptTemplates.fallbackDryRunNotice(ctx.getTopic())
                    + StructuredSurveyMarkdownRenderer.render(partial)
                    + "\n\n---\n\n## 系统提示词（JSON 约束）\n\n"
                    + system
                    + "\n\n---\n\n## 用户提示词（复制到 LLM）\n\n"
                    + user;
            return new SurveyDraftResult(ctx.getTopic(), md, true, "",
                    null, ctx.getRepresentativePapers(), user, partial.toJsonString());
        }

        try {
            Optional<String> rawOpt = llmClient.chat(system, user);
            String raw = rawOpt.orElse("");
            StructuredSurveyDraft draft = StructuredSurveyJsonParser.parse(ctx.getTopic(), evidenceRows, raw);
            String md = StructuredSurveyMarkdownRenderer.render(draft);
            return new SurveyDraftResult(ctx.getTopic(), md, false, llmClient.getModel(),
                    null, ctx.getRepresentativePapers(), "", draft.toJsonString());
        } catch (IOException e) {
            StructuredSurveyDraft fail = StructuredSurveyDraft.withParseFailure(ctx.getTopic(), evidenceRows,
                    "LLM 调用失败：" + e.getMessage(), "");
            String md = "## LLM 调用失败\n\n" + e.getMessage() + "\n\n"
                    + StructuredSurveyMarkdownRenderer.render(fail)
                    + "\n\n---\n\n## 用户提示词（可复制重试）\n\n" + user;
            return new SurveyDraftResult(ctx.getTopic(), md, true, llmClient.getModel(),
                    e.getMessage(), ctx.getRepresentativePapers(), user, fail.toJsonString());
        }
    }
}
