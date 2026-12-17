package com.literature.dataset.survey;

import com.literature.dataset.Paper;

import java.util.Collections;
import java.util.List;

/**
 * 结构化综述结果：渲染后的 Markdown、可选的结构化 JSON 字符串、代表论文列表。
 */
public class SurveyDraftResult {

    private final String topic;
    private final String draftMarkdown;
    private final boolean dryRun;
    private final String model;
    private final String error;
    private final List<Paper> representativePapers;
    /** 未调用 LLM 时，供用户复制到外部的完整用户提示词 */
    private final String userPromptForCopy;
    /** 与 {@link com.literature.dataset.survey.structuring.StructuredSurveyDraft#toJsonString()} 同构，供 API/前端解析 */
    private final String structuredJson;

    public SurveyDraftResult(String topic, String draftMarkdown, boolean dryRun, String model, String error,
                             List<Paper> representativePapers, String userPromptForCopy, String structuredJson) {
        this.topic = topic;
        this.draftMarkdown = draftMarkdown;
        this.dryRun = dryRun;
        this.model = model != null ? model : "";
        this.error = error;
        this.representativePapers = representativePapers != null
                ? Collections.unmodifiableList(representativePapers)
                : Collections.emptyList();
        this.userPromptForCopy = userPromptForCopy != null ? userPromptForCopy : "";
        this.structuredJson = structuredJson != null ? structuredJson : "";
    }

    public String getTopic() {
        return topic;
    }

    public String getDraftMarkdown() {
        return draftMarkdown;
    }

    public boolean isDryRun() {
        return dryRun;
    }

    public String getModel() {
        return model;
    }

    public String getError() {
        return error;
    }

    public List<Paper> getRepresentativePapers() {
        return representativePapers;
    }

    public String getUserPromptForCopy() {
        return userPromptForCopy;
    }

    public String getStructuredJson() {
        return structuredJson;
    }
}
