package com.literature.dataset.topic;

import java.io.Serializable;
import java.util.*;

public class Topic implements Serializable {
    private static final long serialVersionUID = 1L;

    private int id;
    private String name;
    private List<String> keywords;
    private Map<String, Double> keywordWeights;
    private String representativePhrase;
    private List<String> representativePapers;
    private List<RepresentativePaper> rankedPapers;
    private Map<Integer, Double> yearDistribution;
    private double avgYear;
    private String summary;
    private String title;
    private List<String> topicTitles;

    public static class RepresentativePaper implements Serializable {
        private static final long serialVersionUID = 1L;

        private String title;
        private double score;
        private int year;
        private String authors;
        private String abstractText;
        private List<String> keywords;
        private double[] topicDistribution;

        public RepresentativePaper(String title, double score, int year, String authors) {
            this(title, score, year, authors, "", new ArrayList<>(), null);
        }

        public RepresentativePaper(String title, double score, int year, String authors,
                                   String abstractText, List<String> keywords,
                                   double[] topicDistribution) {
            this.title = title;
            this.score = score;
            this.year = year;
            this.authors = authors;
            this.abstractText = abstractText;
            this.keywords = keywords != null ? keywords : new ArrayList<>();
            this.topicDistribution = topicDistribution;
        }

        public String getTitle() { return title; }
        public double getScore() { return score; }
        public int getYear() { return year; }
        public String getAuthors() { return authors; }
        public String getAbstractText() { return abstractText; }
        public List<String> getKeywords() { return keywords; }
        public double[] getTopicDistribution() { return topicDistribution; }

        @Override
        public String toString() {
            return String.format("%s(%.3f, %d年)", title, score, year);
        }
    }

    public Topic(int id) {
        this.id = id;
        this.keywords = new ArrayList<>();
        this.keywordWeights = new HashMap<>();
        this.yearDistribution = new HashMap<>();
        this.representativePapers = new ArrayList<>();
        this.rankedPapers = new ArrayList<>();
        this.topicTitles = new ArrayList<>();
    }

    public void setKeywordsWithWeights(List<String> keywords, Map<String, Double> weights) {
        this.keywords = new ArrayList<>(keywords);
        this.keywordWeights = new HashMap<>(weights);
        generateRepresentativePhrase();
        generateTopicTitle();
    }

    public void generateRepresentativePhrase() {
        if (keywords.isEmpty()) {
            this.representativePhrase = "未定义主题";
            return;
        }
        List<String> topKeywords = keywords.size() > 3 ?
                keywords.subList(0, 3) : keywords;
        this.representativePhrase = String.join("、", topKeywords);
    }

    public void generateTopicTitle() {
        if (keywords.isEmpty()) {
            this.title = "主题" + id;
            return;
        }

        String firstKeyword = keywords.get(0);
        String secondKeyword = keywords.size() > 1 ? keywords.get(1) : "";

        if (firstKeyword.contains("学习") || firstKeyword.contains("网络") ||
                firstKeyword.contains("模型") || firstKeyword.contains("算法") ||
                firstKeyword.contains("learning") || firstKeyword.contains("network")) {
            this.title = firstKeyword + "研究前沿";
        } else if (!secondKeyword.isEmpty() &&
                (secondKeyword.contains("应用") || secondKeyword.contains("识别") ||
                        secondKeyword.contains("检测") || secondKeyword.contains("分类") ||
                        secondKeyword.contains("application") || secondKeyword.contains("detection"))) {
            this.title = firstKeyword + "在" + secondKeyword + "中的应用";
        } else {
            this.title = firstKeyword + "相关技术综述";
        }

        if (this.title.length() > 30) {
            this.title = this.title.substring(0, 30) + "...";
        }
    }

    public void collectTopicTitles(List<RepresentativePaper> papers) {
        this.topicTitles.clear();
        for (RepresentativePaper paper : papers) {
            if (paper.getTitle() != null && !paper.getTitle().isEmpty()) {
                this.topicTitles.add(paper.getTitle());
            }
        }
    }

    public void generateSummary() {
        StringBuilder sb = new StringBuilder();

        if (title == null) {
            generateTopicTitle();
        }

        sb.append("【").append(title).append("】").append("\n\n");
        sb.append("主题名称：").append(name).append("\n");

        sb.append("核心关键词：");
        List<String> weightedKeywords = new ArrayList<>();
        for (String kw : keywords) {
            Double weight = keywordWeights.getOrDefault(kw, 0.0);
            weightedKeywords.add(String.format("%s(%.3f)", kw, weight));
        }
        sb.append(String.join("、", weightedKeywords)).append("\n\n");

        if (!rankedPapers.isEmpty()) {
            sb.append("代表论文（按相关性排序）：\n");
            for (int i = 0; i < Math.min(5, rankedPapers.size()); i++) {
                RepresentativePaper paper = rankedPapers.get(i);
                sb.append(i + 1).append(". 《").append(paper.getTitle()).append("》");
                if (paper.getYear() > 0) {
                    sb.append(" (").append(paper.getYear()).append("年)");
                }
                sb.append(" [得分:").append(String.format("%.3f", paper.getScore())).append("]\n");

                if (paper.getKeywords() != null && !paper.getKeywords().isEmpty()) {
                    List<String> paperKeywords = paper.getKeywords().size() > 3 ?
                            paper.getKeywords().subList(0, 3) : paper.getKeywords();
                    sb.append("   关键词：").append(String.join("、", paperKeywords)).append("\n");
                }

                if (paper.getAbstractText() != null && !paper.getAbstractText().isEmpty()) {
                    String abstractPreview = paper.getAbstractText().length() > 100
                            ? paper.getAbstractText().substring(0, 100) + "..."
                            : paper.getAbstractText();
                    sb.append("   摘要：").append(abstractPreview).append("\n");
                }
            }
        }

        sb.append("\n").append("📊 主题统计信息：\n");
        sb.append("  • 论文总数：").append(rankedPapers.size()).append("篇\n");
        sb.append("  • 平均年份：").append(String.format("%.1f", avgYear)).append("年\n");

        this.summary = sb.toString();
    }

    public String getKeywordsWithWeights() {
        List<String> weighted = new ArrayList<>();
        for (String kw : keywords) {
            Double weight = keywordWeights.getOrDefault(kw, 0.0);
            weighted.add(String.format("%s(%.3f)", kw, weight));
        }
        return String.join(", ", weighted);
    }

    public void calculateAvgYear() {
        if (yearDistribution.isEmpty()) {
            this.avgYear = 0;
            return;
        }
        double sum = 0;
        double totalWeight = 0;
        for (Map.Entry<Integer, Double> entry : yearDistribution.entrySet()) {
            sum += entry.getKey() * entry.getValue();
            totalWeight += entry.getValue();
        }
        this.avgYear = totalWeight > 0 ? sum / totalWeight : 0;
    }

    // ==================== Getters and Setters ====================

    public int getId() { return id; }
    public void setId(int id) { this.id = id; }

    public String getName() { return name; }
    public void setName(String name) { this.name = name; }

    public List<String> getKeywords() { return keywords; }
    public void setKeywords(List<String> keywords) {
        this.keywords = keywords;
        generateRepresentativePhrase();
        generateTopicTitle();
    }

    public Map<String, Double> getKeywordWeights() { return keywordWeights; }
    public void setKeywordWeights(Map<String, Double> keywordWeights) {
        this.keywordWeights = keywordWeights;
    }

    public String getRepresentativePhrase() { return representativePhrase; }
    public void setRepresentativePhrase(String representativePhrase) {
        this.representativePhrase = representativePhrase;
    }

    public List<String> getRepresentativePapers() { return representativePapers; }
    public void setRepresentativePapers(List<String> representativePapers) {
        this.representativePapers = representativePapers;
    }

    public List<RepresentativePaper> getRankedPapers() { return rankedPapers; }
    public void setRankedPapers(List<RepresentativePaper> rankedPapers) {
        this.rankedPapers = rankedPapers;
        this.representativePapers = rankedPapers.stream()
                .map(RepresentativePaper::getTitle)
                .collect(java.util.stream.Collectors.toList());
        collectTopicTitles(rankedPapers);
        generateSummary();
    }

    public Map<Integer, Double> getYearDistribution() { return yearDistribution; }
    public void setYearDistribution(Map<Integer, Double> yearDistribution) {
        this.yearDistribution = yearDistribution;
    }

    public double getAvgYear() { return avgYear; }
    public void setAvgYear(double avgYear) { this.avgYear = avgYear; }

    public String getSummary() { return summary; }
    public void setSummary(String summary) { this.summary = summary; }

    public String getTitle() { return title; }
    public void setTitle(String title) { this.title = title; }

    public List<String> getTopicTitles() { return topicTitles; }
    public void setTopicTitles(List<String> topicTitles) { this.topicTitles = topicTitles; }

    public String getFormattedTopicTitles() {
        if (topicTitles.isEmpty()) {
            return "暂无论文";
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < Math.min(3, topicTitles.size()); i++) {
            if (i > 0) sb.append("；");
            sb.append(i+1).append(". ").append(topicTitles.get(i));
        }
        if (topicTitles.size() > 3) {
            sb.append(" 等").append(topicTitles.size()).append("篇");
        }
        return sb.toString();
    }

    @Override
    public String toString() {
        return String.format("Topic{id=%d, title='%s', name='%s', phrase='%s', keywords=%s, papers=%d}",
                id, title, name, representativePhrase, keywords, rankedPapers.size());
    }
}