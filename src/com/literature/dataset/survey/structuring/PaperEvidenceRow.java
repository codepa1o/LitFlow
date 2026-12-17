package com.literature.dataset.survey.structuring;

import java.util.Collections;
import java.util.List;
import java.util.Objects;

/**
 * 单篇代表论文在综述中的证据锚点：稳定编号 + 从摘要中机器预抽取的片段，供模型引用与人工修订对照。
 */
public final class PaperEvidenceRow {

    private final String refId;
    private final String title;
    private final Integer year;
    private final String url;
    private final List<String> evidenceFragments;

    public PaperEvidenceRow(String refId, String title, Integer year, String url, List<String> evidenceFragments) {
        this.refId = Objects.requireNonNull(refId);
        this.title = title != null ? title : "";
        this.year = year;
        this.url = url != null ? url : "";
        this.evidenceFragments = evidenceFragments != null
                ? Collections.unmodifiableList(evidenceFragments)
                : List.of();
    }

    public String getRefId() {
        return refId;
    }

    public String getTitle() {
        return title;
    }

    public Integer getYear() {
        return year;
    }

    public String getUrl() {
        return url;
    }

    public List<String> getEvidenceFragments() {
        return evidenceFragments;
    }
}
