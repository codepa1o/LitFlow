package com.literature.dataset.survey.structuring;

import com.literature.dataset.CleanData;
import com.literature.dataset.Paper;
import com.literature.dataset.context.TopicContextResult;

import java.util.List;

/**
 * 结构化综述：要求模型仅输出 JSON；用户侧提供编号论文与机器预抽取证据片段。
 */
public final class StructuredSurveyPrompts {

    private StructuredSurveyPrompts() {}

    public static String systemJsonOnly() {
        return ""
                + "你是科研文献综述助手。用户会提供编号论文 [S1]… 以及「机器预抽取」的摘要证据片段。\n"
                + "约束：只能根据这些材料归纳；不得编造论文、实验数据或不存在的引用。\n"
                + "输出要求：只输出一个 JSON 对象，UTF-8。禁止 Markdown 代码块、禁止在 JSON 前后写任何解释文字。\n"
                + "\n"
                + "JSON 键名固定如下（先输出综述主干四要素，再输出分主题细化）：\n"
                + "{\n"
                + "  \"coreViewpoints\": \"2～5 句，概括核心观点；重要论断句末用 [S1] 形式标注来源编号\",\n"
                + "  \"developmentTrajectory\": \"一段，按时间或技术代际描述发展脉络；关键节点用 [Sx] 标注\",\n"
                + "  \"representativeWorkHighlights\": \"一段，概括代表性工作类型或里程碑式方向，并关联 [Sx]\",\n"
                + "  \"segments\": [\n"
                + "    {\n"
                + "      \"title\": \"子主题中文标题（短语）\",\n"
                + "      \"overview\": \"该子主题的综述段落 200～500 字，学术中文；可在句末使用 [S1] 形式引用\",\n"
                + "      \"claims\": [\n"
                + "        {\n"
                + "          \"text\": \"一句可核对的论断\",\n"
                + "          \"refIds\": [\"S1\"],\n"
                + "          \"quote\": \"从该编号论文对应证据片段中摘录的短句，勿伪造；若无法摘录填 null\"\n"
                + "        }\n"
                + "      ]\n"
                + "    }\n"
                + "  ],\n"
                + "  \"termDefinitions\": [\n"
                + "    { \"term\": \"术语\", \"definition\": \"定义（中文）\", \"refIds\": [\"S1\"], \"quote\": \"支撑定义的原文短语或 null\" }\n"
                + "  ],\n"
                + "  \"futureDirections\": [ \"每条为独立字符串：具体可研究问题或趋势，3～5 条\" ],\n"
                + "  \"revisionNotes\": [ \"供人工修订的提醒，如覆盖偏差、摘要过短等\" ]\n"
                + "}\n"
                + "\n"
                + "futureDirections 要求：必须写 3～5 条，从材料中的局限、未解决问题、方法缺口、可扩展场景归纳；"
                + "每条 1～2 句中文，尽量关联 [Sx] 或说明「基于摘要可推断的」方向。"
                + "禁止使用「待补充」「同上」「略」等占位作为唯一内容；若材料确实不足，应写「基于现有摘要，尚不足以判断 xxx，建议补充 yyy 类文献」这类可操作的说明，而不是单写待补充。\n"
                + "\n"
                + "前三项（coreViewpoints、developmentTrajectory、representativeWorkHighlights）为综述主干，须非空且基于材料。\n"
                + "数量：segments 至少 2 个、至多 5 个，应覆盖材料中不同侧重点；每个 segment 的 claims 至少 1 条。\n"
                + "termDefinitions 至少 2 条（若材料极缺可少于此，并在 revisionNotes 说明）。\n"
                + "quote 必须为对应 refIds 文献证据片段中出现的文字之子串，否则填 null 并弱化论断表述。\n";
    }

    public static String buildUserPrompt(String topic, TopicContextResult ctx, List<PaperEvidenceRow> rows) {
        StringBuilder sb = new StringBuilder();
        sb.append("主题为「").append(topic).append("」。请阅读材料并输出符合系统说明的 JSON。\n\n");
        sb.append("===== 编号论文与机器预抽取证据（优先引用这些片段）=====\n\n");

        List<Paper> papers = ctx.getRepresentativePapers();
        for (int i = 0; i < rows.size(); i++) {
            PaperEvidenceRow row = rows.get(i);
            sb.append("### [").append(row.getRefId()).append("]\n");
            sb.append("- 题名：").append(nullToEmpty(row.getTitle())).append("\n");
            if (row.getYear() != null) {
                sb.append("- 年份：").append(row.getYear()).append("\n");
            }
            if (!row.getUrl().isEmpty()) {
                sb.append("- 链接：").append(row.getUrl()).append("\n");
            }
            sb.append("- 证据片段（摘自摘要，可核对该文）：\n");
            for (String frag : row.getEvidenceFragments()) {
                sb.append("  * ").append(frag.replace("\n", " ")).append("\n");
            }
            if (i < papers.size()) {
                Paper p = papers.get(i);
                String full = nullToEmpty(p.getAbstractText()).replace("\r\n", "\n").trim();
                if (!full.isEmpty() && !CleanData.isAbstractPlaceholder(full)) {
                    sb.append("- 摘要全文（核对用）：\n");
                    sb.append(full).append("\n");
                }
            }
            sb.append("\n");
        }

        sb.append("===== 聚合上下文（与编号一致，可交叉核对）=====\n\n");
        sb.append(ctx.getContextText());
        return sb.toString();
    }

    private static String nullToEmpty(String s) {
        return s != null ? s : "";
    }
}
