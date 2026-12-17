package com.literature.dataset.context;

import com.literature.dataset.CleanData;
import com.literature.dataset.PaperDatasetLoader;
import com.literature.dataset.Paper;

import java.io.IOException;
import java.util.*;
import java.util.concurrent.atomic.AtomicReference;
import java.util.stream.Collectors;

/**
 * 根据用户输入主题/关键词，从本地 JSON 论文数据中筛选代表论文，并聚合摘要生成“输入上下文”。
 *
 * 说明：
 * - 数据源：项目根目录下的 JSON（默认 {@link #DEFAULT_PAPERS_JSON_PATH}），与 {@link com.literature.dataset.PaperDatasetLoader#load(String)} 保持一致
 * - 结果：返回一段可直接作为 LLM 输入的上下文文本（包含：主题、简要背景、代表论文摘要列表）
 */
public class TopicContextService {

    public static final String DEFAULT_PAPERS_JSON_PATH = "data/datasets/papers_dataset.json";

    private final String papersDatasetPath;
    private final AtomicReference<List<Paper>> cachedPapers = new AtomicReference<>();

    public TopicContextService() {
        this(DEFAULT_PAPERS_JSON_PATH);
    }

    public TopicContextService(String papersDatasetPath) {
        this.papersDatasetPath = Objects.requireNonNull(papersDatasetPath, "papersDatasetPath");
    }

    /**
     * 生成主题上下文（代表论文摘要聚合）。
     */
    public TopicContextResult generateContext(String topic, int topK) throws IOException {
        String cleanedTopic = CleanData.cleanText(topic);
        if (cleanedTopic.isEmpty()) {
            return new TopicContextResult(topic, "", Collections.emptyList());
        }

        List<Paper> papers = loadPapersOnce();
        List<ScoredPaper> scoredPapers = scorePapers(papers, cleanedTopic);

        List<Paper> representativePapers = scoredPapers.stream()
                .sorted((a, b) -> {
                    int scoreCompare = Double.compare(b.getScore(), a.getScore());
                    if (scoreCompare != 0) {
                        return scoreCompare;
                    }
                    int yearCompare = Integer.compare(safeInt(b.paper().getYear()), safeInt(a.paper().getYear()));
                    if (yearCompare != 0) {
                        return yearCompare;
                    }
                    return Integer.compare(safeInt(b.paper().getCitations()), safeInt(a.paper().getCitations()));
                })
                .limit(Math.max(0, topK))
                .map(ScoredPaper::paper)
                .collect(Collectors.toList());

        String context = buildContextText(cleanedTopic, representativePapers);
        return new TopicContextResult(cleanedTopic, context, representativePapers);
    }

    private List<Paper> loadPapersOnce() throws IOException {
        List<Paper> existing = cachedPapers.get();
        if (existing != null) {
            return existing;
        }
        synchronized (cachedPapers) {
            existing = cachedPapers.get();
            if (existing != null) {
                return existing;
            }
            List<Paper> loaded = PaperDatasetLoader.load(papersDatasetPath);
            cachedPapers.set(Collections.unmodifiableList(loaded));
            return loaded;
        }
    }

    private List<ScoredPaper> scorePapers(List<Paper> papers, String topic) {
        List<String> keywords = tokenize(topic);
        List<ScoredPaper> results = new ArrayList<>();

        for (Paper paper : papers) {
            String title = normalize(paper.getTitle());
            String abstractText = normalize(paper.getAbstractText());
            String paperKeywords = normalize(paper.getKeywords());

            if (abstractText.length() < 80 && title.length() < 10) {
                continue;
            }

            double matchScore = 0.0;
            for (String kw : keywords) {
                if (kw.isEmpty()) continue;
                if (title.contains(kw)) {
                    matchScore += 3.0;
                }
                if (abstractText.contains(kw)) {
                    matchScore += 1.0;
                }
                if (!paperKeywords.isEmpty() && paperKeywords.contains(kw)) {
                    matchScore += 2.0;
                }
            }

            if (matchScore <= 0.0) {
                continue;
            }

            int citations = safeInt(paper.getCitations());
            int year = safeInt(paper.getYear());

            double citationsBoost = Math.log10(1 + Math.max(0, citations));
            double recencyBoost = year <= 0 ? 0.0 : Math.min(1.5, (year - 2015) * 0.08);

            double totalScore = matchScore + citationsBoost + recencyBoost;
            results.add(new ScoredPaper(paper, totalScore));
        }

        return results;
    }

    private String buildContextText(String topic, List<Paper> representativePapers) {
        StringBuilder sb = new StringBuilder();
        sb.append("研究主题：").append(topic).append("\n");
        sb.append("任务：基于本地数据集中与主题最相关的代表论文（含摘要时附摘要），整理可供后续生成/问答使用的输入上下文。\n\n");

        if (representativePapers.isEmpty()) {
            sb.append("未在本地论文数据中检索到与该主题明显匹配的代表论文。\n");
            return sb.toString();
        }

        sb.append("代表论文汇总：\n\n");
        int index = 1;
        for (Paper paper : representativePapers) {
            sb.append(index++).append(". 《").append(nullToEmpty(paper.getTitle())).append("》\n");
            if (paper.getYear() != null) {
                sb.append("   年份：").append(paper.getYear()).append("\n");
            }
            if (paper.getSource() != null && !paper.getSource().isEmpty()) {
                sb.append("   来源：").append(paper.getSource()).append("\n");
            }
            if (paper.getCitations() != null) {
                sb.append("   引用：").append(paper.getCitations()).append("\n");
            }
            if (paper.getUrl() != null && !paper.getUrl().isEmpty()) {
                sb.append("   链接：").append(paper.getUrl()).append("\n");
            }
            String abstractText = CleanData.cleanText(paper.getAbstractText());
            if (!CleanData.isAbstractPlaceholder(abstractText)) {
                sb.append("   摘要：").append(abstractText).append("\n");
            }
            sb.append("\n");
        }

        return sb.toString();
    }

    private List<String> tokenize(String text) {
        String normalized = normalize(text);
        if (normalized.isEmpty()) {
            return Collections.emptyList();
        }
        // 兼容中文：保留原词，同时按空白拆分英文；中文场景下用户一般会输入短语，这里先做轻量 token 化
        List<String> tokens = new ArrayList<>(Arrays.asList(normalized.split("\\s+")));
        tokens.add(normalized);
        return tokens.stream()
                .map(String::trim)
                .filter(t -> !t.isEmpty())
                .distinct()
                .collect(Collectors.toList());
    }

    private String normalize(String s) {
        return CleanData.cleanText(s).toLowerCase(Locale.ROOT);
    }

    private int safeInt(Integer v) {
        return v == null ? 0 : v;
    }

    private String nullToEmpty(String s) {
        return s == null ? "" : s;
    }

    private static class ScoredPaper {
        private final Paper paper;
        private final double score;

        private ScoredPaper(Paper paper, double score) {
            this.paper = paper;
            this.score = score;
        }

        public Paper paper() {
            return paper;
        }

        public double getScore() {
            return score;
        }
    }
}

