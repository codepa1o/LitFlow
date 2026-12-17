package com.literature.dataset.survey.structuring;

/**
 * 将 {@link StructuredSurveyDraft} 渲染为可读 Markdown（综述主干 → 分主题 → 术语 → 未来 → 证据表）。
 */
public final class StructuredSurveyMarkdownRenderer {

    private StructuredSurveyMarkdownRenderer() {}

    public static String render(StructuredSurveyDraft d) {
        StringBuilder sb = new StringBuilder();
        sb.append("# 文献综述草案：").append(escapePipes(d.getTopic())).append("\n\n");

        if (d.getParseWarning() != null && !d.getParseWarning().isBlank()) {
            sb.append("> **提示**：").append(d.getParseWarning().replace("\n", " ")).append("\n\n");
        }

        sb.append("## 一、核心观点\n\n");
        appendParagraphOrPlaceholder(sb, d.getCoreViewpoints(), "（模型未返回 coreViewpoints。）");

        sb.append("## 二、发展脉络\n\n");
        appendParagraphOrPlaceholder(sb, d.getDevelopmentTrajectory(), "（模型未返回 developmentTrajectory。）");

        sb.append("## 三、代表工作与里程碑\n\n");
        appendParagraphOrPlaceholder(sb, d.getRepresentativeWorkHighlights(), "（模型未返回 representativeWorkHighlights。）");

        sb.append("## 四、分主题深入论述\n\n");
        if (d.getSegments().isEmpty()) {
            sb.append("（本节为 JSON 中 segments；当前为空。）\n\n");
        } else {
            int idx = 1;
            for (StructuredSurveyDraft.Segment s : d.getSegments()) {
                sb.append("### ").append(idx++).append(". ").append(s.getTitle()).append("\n\n");
                sb.append(s.getOverview().trim()).append("\n\n");
                if (!s.getClaims().isEmpty()) {
                    sb.append("**论断与证据摘录（对照 [编号] 修订）**\n\n");
                    for (StructuredSurveyDraft.Claim c : s.getClaims()) {
                        sb.append("- **论断**：").append(c.getText()).append(" `")
                                .append(String.join(", ", c.getRefIds())).append("`");
                        sb.append("\n");
                        if (c.getQuote() != null && !c.getQuote().isBlank() && !"null".equalsIgnoreCase(c.getQuote().trim())) {
                            sb.append("  - **证据摘录**：「").append(c.getQuote().trim()).append("」\n");
                        }
                        sb.append("\n");
                    }
                }
            }
        }

        sb.append("## 五、关键术语\n\n");
        if (d.getTermDefinitions().isEmpty()) {
            sb.append("（无）\n\n");
        } else {
            sb.append("| 术语 | 定义 | 来源 | 证据摘录 |\n");
            sb.append("| --- | --- | --- | --- |\n");
            for (StructuredSurveyDraft.TermDefinition t : d.getTermDefinitions()) {
                sb.append("| ").append(escapePipes(t.getTerm())).append(" | ")
                        .append(escapePipes(t.getDefinition())).append(" | ")
                        .append(escapePipes(String.join(", ", t.getRefIds()))).append(" | ");
                String q = t.getQuote();
                if (q != null && !q.isBlank() && !"null".equalsIgnoreCase(q.trim())) {
                    sb.append("「").append(escapePipes(q.trim())).append("」");
                } else {
                    sb.append("—");
                }
                sb.append(" |\n");
            }
            sb.append("\n");
        }

        sb.append("## 六、未来方向与开放问题\n\n");
        if (d.getFutureDirections().isEmpty()) {
            sb.append("（无）\n\n");
        } else {
            for (String line : d.getFutureDirections()) {
                sb.append("- ").append(line).append("\n");
            }
            sb.append("\n");
        }

        sb.append("## 七、代表论文与机器预抽取证据片段（修订基准）\n\n");
        sb.append("| 编号 | 题名 | 年份 | 证据片段（摘要摘录） |\n");
        sb.append("| --- | --- | --- | --- |\n");
        for (PaperEvidenceRow r : d.getPaperEvidenceRows()) {
            sb.append("| ").append(r.getRefId()).append(" | ")
                    .append(escapePipes(r.getTitle())).append(" | ");
            sb.append(r.getYear() != null ? r.getYear().toString() : "—");
            sb.append(" | ");
            String joined = String.join(" ", r.getEvidenceFragments());
            sb.append(escapePipes(joined.length() > 420 ? joined.substring(0, 417) + "…" : joined));
            sb.append(" |\n");
        }
        sb.append("\n");

        sb.append("## 八、人工修订清单\n\n");
        if (d.getRevisionNotes().isEmpty()) {
            sb.append("- 核对模型论断与证据摘录是否一致。\n");
            sb.append("- 核对术语定义是否在摘要中有依据。\n");
        } else {
            for (String note : d.getRevisionNotes()) {
                sb.append("- ").append(note).append("\n");
            }
        }
        sb.append("\n");

        if (d.getRawLlmJson() != null && !d.getRawLlmJson().isBlank()) {
            String w = d.getParseWarning();
            boolean hardFail = w != null && (w.contains("JSON 解析失败") || w.contains("LLM 返回"));
            if (hardFail) {
                sb.append("---\n\n## LLM 原始输出（解析失败，便于排错）\n\n");
                sb.append("```json\n");
                sb.append(trimForFence(d.getRawLlmJson())).append("\n");
                sb.append("```\n");
            }
        }

        return sb.toString();
    }

    private static void appendParagraphOrPlaceholder(StringBuilder sb, String text, String placeholder) {
        String t = text != null ? text.trim() : "";
        if (t.isEmpty()) {
            sb.append(placeholder).append("\n\n");
        } else {
            sb.append(t).append("\n\n");
        }
    }

    private static String escapePipes(String s) {
        if (s == null) {
            return "";
        }
        return s.replace("|", "\\|").replace("\n", " ");
    }

    private static String trimForFence(String s) {
        if (s.length() > 12000) {
            return s.substring(0, 12000) + "\n…（截断）";
        }
        return s;
    }
}
