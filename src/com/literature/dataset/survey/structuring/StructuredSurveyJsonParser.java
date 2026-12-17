package com.literature.dataset.survey.structuring;

import com.alibaba.fastjson.JSONArray;
import com.alibaba.fastjson.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * 将 LLM 返回的 JSON 解析为 {@link StructuredSurveyDraft}，并与本地 {@link PaperEvidenceRow} 合并。
 */
public final class StructuredSurveyJsonParser {

    private StructuredSurveyJsonParser() {}

    public static StructuredSurveyDraft parse(String topic,
                                              List<PaperEvidenceRow> paperRows,
                                              String llmRaw) {
        if (llmRaw == null || llmRaw.isBlank()) {
            return StructuredSurveyDraft.withParseFailure(topic, paperRows, "LLM 返回内容为空。", "");
        }
        String stripped = stripCodeFence(llmRaw.trim());
        JSONObject root;
        try {
            root = JSONObject.parseObject(stripped);
        } catch (Exception e) {
            return StructuredSurveyDraft.withParseFailure(topic, paperRows,
                    "JSON 解析失败：" + e.getMessage(), llmRaw);
        }
        if (root == null) {
            return StructuredSurveyDraft.withParseFailure(topic, paperRows, "JSON 根对象为 null。", llmRaw);
        }

        String core = nullToEmpty(root.getString("coreViewpoints"));
        String dev = nullToEmpty(root.getString("developmentTrajectory"));
        String rep = nullToEmpty(root.getString("representativeWorkHighlights"));

        List<StructuredSurveyDraft.Segment> segments = parseSegments(root.getJSONArray("segments"));
        List<StructuredSurveyDraft.TermDefinition> terms = parseTerms(root.getJSONArray("termDefinitions"));
        List<String> future = sanitizeFutureDirections(parseStringArray(root.getJSONArray("futureDirections")), topic);
        List<String> revisions = new ArrayList<>(parseStringArray(root.getJSONArray("revisionNotes")));

        if (core.isEmpty() && dev.isEmpty() && rep.isEmpty()) {
            revisions.add("模型未返回 coreViewpoints / developmentTrajectory / representativeWorkHighlights，可重试或检查模型是否遵循 JSON 模板。");
        }

        String warn = null;
        if (segments.isEmpty()) {
            warn = "模型 JSON 中未包含有效 segments；分主题深入部分为空。";
        }

        return new StructuredSurveyDraft(topic, core, dev, rep, segments, terms, future, revisions, paperRows, warn, llmRaw);
    }

    private static List<StructuredSurveyDraft.Segment> parseSegments(JSONArray arr) {
        if (arr == null || arr.isEmpty()) {
            return List.of();
        }
        List<StructuredSurveyDraft.Segment> out = new ArrayList<>();
        for (int i = 0; i < arr.size(); i++) {
            JSONObject seg = arr.getJSONObject(i);
            if (seg == null) {
                continue;
            }
            String title = nullToEmpty(seg.getString("title"));
            String overview = nullToEmpty(seg.getString("overview"));
            List<StructuredSurveyDraft.Claim> claims = parseClaims(seg.getJSONArray("claims"));
            if (!title.isEmpty() || !overview.isEmpty() || !claims.isEmpty()) {
                out.add(new StructuredSurveyDraft.Segment(title, overview, claims));
            }
        }
        return out;
    }

    private static List<StructuredSurveyDraft.Claim> parseClaims(JSONArray arr) {
        if (arr == null || arr.isEmpty()) {
            return List.of();
        }
        List<StructuredSurveyDraft.Claim> out = new ArrayList<>();
        for (int j = 0; j < arr.size(); j++) {
            JSONObject c = arr.getJSONObject(j);
            if (c == null) {
                continue;
            }
            out.add(new StructuredSurveyDraft.Claim(
                    nullToEmpty(c.getString("text")),
                    refIdsFrom(c.get("refIds")),
                    c.getString("quote")));
        }
        return out;
    }

    private static List<StructuredSurveyDraft.TermDefinition> parseTerms(JSONArray arr) {
        if (arr == null || arr.isEmpty()) {
            return List.of();
        }
        List<StructuredSurveyDraft.TermDefinition> out = new ArrayList<>();
        for (int i = 0; i < arr.size(); i++) {
            JSONObject t = arr.getJSONObject(i);
            if (t == null) {
                continue;
            }
            String term = nullToEmpty(t.getString("term"));
            String def = nullToEmpty(t.getString("definition"));
            if (term.isEmpty() && def.isEmpty()) {
                continue;
            }
            out.add(new StructuredSurveyDraft.TermDefinition(term, def, refIdsFrom(t.get("refIds")), t.getString("quote")));
        }
        return out;
    }

    /**
     * 去掉「待补充」等占位；若无效则给出可执行的默认未来方向表述（避免综述里只有一行待补充）。
     */
    private static List<String> sanitizeFutureDirections(List<String> raw, String topic) {
        if (raw == null || raw.isEmpty()) {
            return defaultFutureDirections(topic);
        }
        List<String> out = new ArrayList<>();
        for (String s : raw) {
            if (s == null) {
                continue;
            }
            String t = s.trim();
            if (t.isEmpty() || isPlaceholderFutureLine(t)) {
                continue;
            }
            out.add(t);
        }
        if (out.isEmpty()) {
            return defaultFutureDirections(topic);
        }
        return out;
    }

    private static boolean isPlaceholderFutureLine(String t) {
        String u = t.replaceFirst("^[-*•\\d.、]+\\s*", "").trim();
        u = u.replaceAll("[.。!！?？…]+$", "");
        if (u.isEmpty()) {
            return true;
        }
        if (u.length() <= 8) {
            return "待补充".equals(u) || "同上".equals(u) || "略".equals(u) || "无".equals(u)
                    || "暂无".equals(u) || "TBD".equalsIgnoreCase(u) || "N/A".equalsIgnoreCase(u);
        }
        return false;
    }

    private static List<String> defaultFutureDirections(String topic) {
        String sub = topic != null && !topic.isBlank() ? topic.trim() : "该主题";
        return List.of(
                "围绕「" + sub + "」补充近 1～2 年顶会/期刊文献，核对方法是否仍为主流，并更新对比基线。",
                "对现有代表论文中未报告的数据集规模、超参、复现细节进行追溯或实验复现，减少综述中的不确定表述。",
                "从材料中已出现的局限（如可扩展性、泛化、成本）出发，设计可验证的后续实验或综述性对比。",
                "关注与本方向交叉的可信性、公平性、绿色计算等问题，在后续工作中单列小节讨论。"
        );
    }

    private static List<String> parseStringArray(JSONArray arr) {
        if (arr == null || arr.isEmpty()) {
            return List.of();
        }
        List<String> out = new ArrayList<>();
        for (int i = 0; i < arr.size(); i++) {
            Object v = arr.get(i);
            if (v == null) {
                continue;
            }
            String s = String.valueOf(v).trim();
            if (!s.isEmpty()) {
                out.add(s);
            }
        }
        return out;
    }

    private static List<String> refIdsFrom(Object o) {
        if (!(o instanceof JSONArray)) {
            return List.of();
        }
        JSONArray a = (JSONArray) o;
        List<String> out = new ArrayList<>();
        for (int i = 0; i < a.size(); i++) {
            out.add(String.valueOf(a.get(i)).trim());
        }
        return out;
    }

    private static String nullToEmpty(String s) {
        return s != null ? s : "";
    }

    private static String stripCodeFence(String raw) {
        String s = raw;
        if (s.startsWith("```")) {
            int nl = s.indexOf('\n');
            int end = s.lastIndexOf("```");
            if (nl >= 0 && end > nl) {
                s = s.substring(nl + 1, end).trim();
                if (s.toLowerCase().startsWith("json")) {
                    int j = s.indexOf('\n');
                    if (j > 0) {
                        s = s.substring(j + 1).trim();
                    }
                }
            }
        }
        return s;
    }
}
