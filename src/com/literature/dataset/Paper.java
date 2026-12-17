package com.literature.dataset;

import java.time.Year;
import java.util.List;

/**
 * 文献实体类，对应主数据集中的一条论文记录（JSON 对象或历史 CSV 行）。
 */
public class Paper {
    // 基础字段
    private String title;
    private String abstractText;
    private String authors;
    private Integer year;
    /** 由年份生成的 ISO 日期 yyyy-01-01，与 Neo4j date 一致 */
    private String publicationDate;
    private Integer citations;
    private String url;
    private String source;

    /** 论文级机构/单位说明（来自 JSON 或采集元数据） */
    private String affiliationText;
    /** 作者关系网补充描述（原文或精简） */
    private String authorRelationNotes;
    /** 期刊或会议名称 */
    private String venue;

    // 新增：关键词字段
    private String keywords;

    // 主题相关字段
    private Integer topicId;
    private double[] topicDistribution;
    private double[] vector;

    // 8大主题名称常量（用于辅助判断）
    public static final String[] TOPIC_NAMES = {
            "深度学习与神经网络",
            "自然语言处理与大模型",
            "计算机视觉与多模态",
            "强化学习与智能体",
            "图神经网络与知识图谱",
            "AI安全与可信计算",
            "分布式与边缘计算",
            "软件工程与智能化开发"
    };

    public Paper() {}

    // —— Getter / Setter：在 setter 内做清洗或默认值，保证下游建模与入库一致 ——
    public String getTitle() { return title; }
    public void setTitle(String title) {
        this.title = cleanTitle(title);
    }

    public String getAbstractText() { return abstractText; }
    public void setAbstractText(String abstractText) {
        String cleaned = cleanText(abstractText);
        this.abstractText = CleanData.isAbstractPlaceholder(cleaned) ? "" : cleaned;
    }

    public String getAuthors() { return authors; }
    public void setAuthors(String authors) {
        this.authors = authors;
    }
    public void setAuthors(List<String> authorList) {
        if (authorList == null || authorList.isEmpty()) {
            this.authors = "";
        } else {
            this.authors = String.join("; ", authorList);
        }
    }

    public String getKeywords() { return keywords; }
    public void setKeywords(String keywords) {
        this.keywords = cleanText(keywords);
    }

    public Integer getYear() { return year; }

    public String getPublicationDate() {
        return publicationDate;
    }

    /**
     * 设置 ISO 日期字符串（通常为 {@link CleanData#publicationDateFromYear(int)}）。
     */
    public void setPublicationDate(String publicationDate) {
        if (publicationDate == null || publicationDate.trim().isEmpty()) {
            this.publicationDate = null;
            return;
        }
        this.publicationDate = publicationDate.trim();
    }

    /**
     * 设置年份（带验证）
     * 只允许 1900-当前年份 之间的年份
     */
    public void setYear(Integer year) {
        int currentYear = Year.now().getValue();
        if (year == null || year < 1900 || year > currentYear) {
            this.year = 2020; // 默认值
        } else {
            this.year = year;
        }
    }

    public Integer getCitations() { return citations; }
    public void setCitations(Integer citations) {
        this.citations = citations == null ? 0 : citations;
    }

    public String getUrl() { return url; }
    public void setUrl(String url) { this.url = url; }

    public String getSource() { return source; }
    public void setSource(String source) { this.source = source; }

    public String getAffiliationText() { return affiliationText; }
    public void setAffiliationText(String affiliationText) {
        this.affiliationText = affiliationText == null ? "" : cleanText(affiliationText);
    }

    public String getAuthorRelationNotes() { return authorRelationNotes; }
    public void setAuthorRelationNotes(String authorRelationNotes) {
        this.authorRelationNotes = authorRelationNotes == null ? "" : cleanText(authorRelationNotes);
    }

    public String getVenue() { return venue; }
    public void setVenue(String venue) {
        this.venue = venue == null ? "" : cleanTitle(venue);
    }

    public Integer getTopicId() { return topicId; }
    public void setTopicId(Integer topicId) { this.topicId = topicId; }

    public double[] getTopicDistribution() { return topicDistribution; }
    public void setTopicDistribution(double[] topicDistribution) {
        this.topicDistribution = topicDistribution;
    }

    public double[] getVector() { return vector; }
    public void setVector(double[] vector) { this.vector = vector; }

    /**
     * 获取主题名称
     */
    public String getTopicName() {
        if (topicId == null || topicId < 0 || topicId >= TOPIC_NAMES.length) {
            return "未知主题";
        }
        return TOPIC_NAMES[topicId];
    }

    /**
     * 判断是否属于指定主题
     */
    public boolean isTopic(String topicName) {
        return getTopicName().equals(topicName);
    }

    /**
     * 判断是否属于热门主题（前4个）
     */
    public boolean isHotTopic() {
        return topicId != null && topicId < 4;
    }

    /**
     * 获取用于主题建模的融合文本（标题+摘要+关键词）
     */
    public String getTextForModeling() {
        return getTextForModeling(1.0, 1.0, 1.0);
    }

    /**
     * 获取用于主题建模的融合文本，支持各部分权重
     */
    public String getTextForModeling(double titleWeight, double abstractWeight, double keywordWeight) {
        StringBuilder sb = new StringBuilder();

        if (title != null && !title.isEmpty()) {
            for (int i = 0; i < Math.max(1, titleWeight); i++) {
                sb.append(title).append(" ");
            }
        }

        if (abstractText != null && !abstractText.isEmpty()) {
            for (int i = 0; i < Math.max(1, abstractWeight); i++) {
                sb.append(abstractText).append(" ");
            }
        }

        if (keywords != null && !keywords.isEmpty()) {
            String cleanKeywords = keywords.replaceAll("[,;]", " ");
            for (int i = 0; i < Math.max(1, keywordWeight); i++) {
                sb.append(cleanKeywords).append(" ");
            }
        }

        return sb.toString().trim();
    }

    /**
     * 获取结构化文本（带标签）
     */
    public String getStructuredTextForModeling() {
        StringBuilder sb = new StringBuilder();

        if (title != null && !title.isEmpty()) {
            sb.append("_TITLE_ ").append(title).append(" _/TITLE_ ");
        }

        if (abstractText != null && !abstractText.isEmpty()) {
            sb.append("_ABSTRACT_ ").append(abstractText).append(" _/ABSTRACT_ ");
        }

        if (keywords != null && !keywords.isEmpty()) {
            sb.append("_KEYWORDS_ ").append(keywords.replaceAll("[,;]", " ")).append(" _/KEYWORDS_ ");
        }

        return sb.toString().trim();
    }

    private String cleanTitle(String title) {
        if (title == null) return "";
        return title.replaceAll("\\s+", " ").trim();
    }

    private String cleanText(String text) {
        if (text == null) return "";
        return text.replaceAll("<[^>]*>", "")
                .replaceAll("\\s+", " ")
                .replaceAll("[\\x00-\\x1F\\x7F]", "")
                .trim();
    }

    /**
     * 验证年份是否有效
     */
    public boolean isValidYear() {
        int currentYear = Year.now().getValue();
        return year != null && year >= 1900 && year <= currentYear;
    }

    @Override
    public String toString() {
        return String.format("Paper{title='%s', year=%d, topic=%s, keywords='%s'}",
                title, year, getTopicName(),
                keywords != null ? keywords.substring(0, Math.min(20, keywords.length())) : "");
    }
}