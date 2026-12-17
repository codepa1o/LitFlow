/**
 * 结构化综述的中间表示：证据表、仅限 JSON 的提示词拼装、解析失败兜底、Markdown 渲染。
 * <p>
 * 流水线：{@link com.literature.dataset.survey.structuring.PaperEvidenceBuilder}
 * 把代表论文转成 {@link com.literature.dataset.survey.structuring.PaperEvidenceRow}，
 * LLM 输出经 {@link com.literature.dataset.survey.structuring.StructuredSurveyJsonParser}
 * 填入 {@link com.literature.dataset.survey.structuring.StructuredSurveyDraft}，
 * 最后 {@link com.literature.dataset.survey.structuring.StructuredSurveyMarkdownRenderer}
 * 生成人类可读的综述稿。
 */
package com.literature.dataset.survey.structuring;
