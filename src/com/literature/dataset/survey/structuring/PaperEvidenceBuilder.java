package com.literature.dataset.survey.structuring;

import com.literature.dataset.CleanData;
import com.literature.dataset.Paper;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * 从代表论文摘要中抽取 1～2 条较短片段，作为可溯源「证据句」候选（非 LLM 生成，便于对照修订）。
 */
public final class PaperEvidenceBuilder {

    private static final int MAX_FRAG_CHARS = 280;

    private PaperEvidenceBuilder() {}

    public static List<PaperEvidenceRow> fromPapers(List<Paper> papers) {
        if (papers == null || papers.isEmpty()) {
            return List.of();
        }
        List<PaperEvidenceRow> rows = new ArrayList<>();
        for (int i = 0; i < papers.size(); i++) {
            Paper p = papers.get(i);
            String ref = "S" + (i + 1);
            rows.add(new PaperEvidenceRow(ref, p.getTitle(), p.getYear(), p.getUrl(), extractFragments(p)));
        }
        return Collections.unmodifiableList(rows);
    }

    private static List<String> extractFragments(Paper p) {
        String ab = p.getAbstractText();
        if (ab == null || ab.isBlank() || CleanData.isAbstractPlaceholder(ab.trim())) {
            return List.of("（无可用摘要，仅可结合题名等元信息谨慎归纳。）");
        }
        ab = ab.replace("\r\n", "\n").trim();
        String[] parts = ab.split("(?<=[.。!！?？])\\s+");
        List<String> out = new ArrayList<>();
        for (String part : parts) {
            String t = part.trim();
            if (t.isEmpty()) {
                continue;
            }
            if (t.length() > MAX_FRAG_CHARS) {
                t = t.substring(0, MAX_FRAG_CHARS - 1) + "…";
            }
            out.add(t);
            if (out.size() >= 2) {
                break;
            }
        }
        if (out.isEmpty()) {
            String shorty = ab.length() > MAX_FRAG_CHARS
                    ? ab.substring(0, MAX_FRAG_CHARS - 1) + "…"
                    : ab;
            out.add(shorty);
        }
        return out;
    }
}
