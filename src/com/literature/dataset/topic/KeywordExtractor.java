package com.literature.dataset.topic;

import com.literature.dataset.Paper;
import com.literature.dataset.CleanData;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.*;
import java.util.stream.Collectors;

/**
 * 关键词提取器（基于TF-IDF）
 * 功能：为每篇论文提取关键词，为主题聚合关键词
 */
public class KeywordExtractor {
    private static final Logger logger = LoggerFactory.getLogger(KeywordExtractor.class);

    // 配置参数
    private static final int MAX_KEYWORDS_PER_DOC = 20;
    private static final int MIN_WORD_LENGTH = 2;
    private static final double TFIDF_THRESHOLD = 0.05;

    // 停用词表（中英文）
    private static final Set<String> STOP_WORDS = new HashSet<>(Arrays.asList(
            // 中文停用词
            "的", "了", "是", "我", "你", "他", "我们", "你们", "他们", "这个", "那个",
            "在", "有", "就", "不", "和", "也", "都", "研究", "方法", "提出", "基于",
            "通过", "利用", "本文", "一种", "进行", "分析", "实现", "应用", "结果",
            "表明", "发现", "具有", "可以", "问题", "任务", "模型", "数据", "算法",
            "学习", "训练", "测试", "网络", "层", "技术", "系统", "方式", "使用",
            "得到", "采用", "不同", "能够", "对于", "以及", "这些", "并且", "或者",

            // 英文停用词
            "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
            "of", "with", "by", "from", "as", "is", "are", "was", "were", "be",
            "been", "being", "have", "has", "had", "do", "does", "did", "will",
            "would", "should", "could", "may", "might", "this", "that", "these",
            "those", "it", "its", "they", "them", "their", "we", "our", "you",
            "your", "he", "him", "his", "she", "her", "which", "what", "who",
            "whom", "whose", "when", "where", "why", "how", "all", "any", "both",
            "each", "few", "more", "most", "other", "some", "such", "no", "nor",
            "not", "only", "own", "same", "so", "than", "too", "very", "can"
    ));

    private List<Paper> papers;
    private Map<Integer, List<String>> paperKeywords;      // 每篇论文的关键词
    private Map<String, Double> globalTfIdf;               // 全局TF-IDF（用于权重计算）
    private Map<Integer, Map<String, Integer>> docTermFreq; // 文档-词频矩阵

    public KeywordExtractor(List<Paper> papers) {
        this.papers = papers;
        this.paperKeywords = new HashMap<>();
        this.globalTfIdf = new HashMap<>();
        this.docTermFreq = new HashMap<>();
    }

    /**
     * 为所有论文提取关键词
     */
    public void extractAllKeywords() {
        logger.info("开始为 {} 篇论文提取关键词...", papers.size());

        // 1. 构建文档-词频矩阵
        buildDocTermFreq();

        // 2. 计算IDF
        Map<String, Double> idf = calculateIDF();

        // 3. 计算TF-IDF并提取关键词
        extractKeywordsFromTFIDF(idf);

        logger.info("关键词提取完成，全局词汇表大小: {}", globalTfIdf.size());
    }

    /**
     * 构建文档-词频矩阵
     */
    private void buildDocTermFreq() {
        for (int i = 0; i < papers.size(); i++) {
            Paper paper = papers.get(i);
            String text = paper.getTitle() + " " + paper.getAbstractText() + " " + paper.getKeywords();

            // 分词
            String[] tokens = tokenize(text);

            Map<String, Integer> termFreq = new HashMap<>();
            for (String token : tokens) {
                if (isValidToken(token)) {
                    termFreq.put(token, termFreq.getOrDefault(token, 0) + 1);
                }
            }

            if (!termFreq.isEmpty()) {
                docTermFreq.put(i, termFreq);
            }
        }

        logger.info("文档-词频矩阵构建完成，有效文档数: {}/{}", docTermFreq.size(), papers.size());
    }

    /**
     * 检查token是否有效
     */
    private boolean isValidToken(String token) {
        if (token == null || token.length() < MIN_WORD_LENGTH) {
            return false;
        }

        // 检查是否包含中文字符
        boolean hasChinese = token.matches(".*[\\u4e00-\\u9fa5].*");

        // 长度检查：中文至少 2 字（n-gram 成词），英文至少 2 字符
        if (hasChinese) {
            if (token.length() < 2) return false;
        } else {
            if (token.length() < 2) return false;
            if (token.matches("\\d+")) return false;  // 纯数字过滤
        }

        // 停用词检查
        return !STOP_WORDS.contains(token.toLowerCase());
    }

    /**
     * 计算IDF
     */
    private Map<String, Double> calculateIDF() {
        Map<String, Integer> docFreq = new HashMap<>();
        int totalDocs = papers.size();

        // 统计文档频率
        for (Map<String, Integer> termFreq : docTermFreq.values()) {
            for (String term : termFreq.keySet()) {
                docFreq.put(term, docFreq.getOrDefault(term, 0) + 1);
            }
        }

        // 计算IDF
        Map<String, Double> idf = new HashMap<>();
        for (Map.Entry<String, Integer> entry : docFreq.entrySet()) {
            double idfValue = Math.log((double) totalDocs / (entry.getValue() + 1));
            idf.put(entry.getKey(), idfValue);
        }

        logger.info("IDF计算完成，包含 {} 个词", idf.size());
        return idf;
    }

    /**
     * 从TF-IDF提取关键词
     */
    private void extractKeywordsFromTFIDF(Map<String, Double> idf) {
        for (Map.Entry<Integer, Map<String, Integer>> entry : docTermFreq.entrySet()) {
            int docIdx = entry.getKey();
            Map<String, Integer> termFreq = entry.getValue();

            // 计算TF（归一化）
            double maxFreq = termFreq.values().stream().mapToInt(Integer::intValue).max().orElse(1);

            // 计算TF-IDF
            Map<String, Double> tfidf = new HashMap<>();
            for (Map.Entry<String, Integer> te : termFreq.entrySet()) {
                String term = te.getKey();
                double tf = te.getValue() / maxFreq;
                double idfValue = idf.getOrDefault(term, 0.0);
                tfidf.put(term, tf * idfValue);
            }

            // 排序并选取Top-K
            List<String> keywords = tfidf.entrySet().stream()
                    .sorted((a, b) -> Double.compare(b.getValue(), a.getValue()))
                    .filter(e -> e.getValue() > TFIDF_THRESHOLD)
                    .limit(MAX_KEYWORDS_PER_DOC)
                    .map(Map.Entry::getKey)
                    .collect(Collectors.toList());

            paperKeywords.put(docIdx, keywords);

            // 更新全局TF-IDF（取最大值）
            for (Map.Entry<String, Double> te : tfidf.entrySet()) {
                globalTfIdf.merge(te.getKey(), te.getValue(), Math::max);
            }
        }
    }

    /**
     * 分词：英文按空白和标点切分；中文连续串按 2/3/4 字 n-gram 成词，避免单字
     */
    private String[] tokenize(String text) {
        if (text == null || text.isEmpty()) {
            return new String[0];
        }
        text = CleanData.cleanText(text);
        List<String> out = new ArrayList<>();
        String[] parts = text.split("[\\s+\\p{Punct}]+");
        for (String p : parts) {
            p = p.trim();
            if (p.isEmpty()) continue;
            // 纯中文且较长：拆成 2/3/4 字 n-gram
            if (p.matches("[\\u4e00-\\u9fa5]+")) {
                if (p.length() >= 4) {
                    for (int len = 2; len <= 4; len++) {
                        for (int i = 0; i <= p.length() - len; i++) {
                            out.add(p.substring(i, i + len));
                        }
                    }
                } else if (p.length() >= 2) {
                    out.add(p);
                }
            } else {
                if (p.length() >= 2 && !p.matches("\\d+")) {
                    out.add(p.toLowerCase());
                }
            }
        }
        return out.toArray(new String[0]);
    }

    /**
     * 为指定主题聚合关键词
     * @param topicId 主题ID
     * @param paperIndices 该主题下的论文索引列表
     * @return 关键词权重映射
     */
    public Map<String, Double> aggregateKeywordsForTopic(int topicId, List<Integer> paperIndices) {
        Map<String, Double> aggregated = new HashMap<>();

        for (int idx : paperIndices) {
            List<String> keywords = paperKeywords.get(idx);
            if (keywords != null) {
                for (String kw : keywords) {
                    // 使用全局TF-IDF作为权重
                    Double weight = globalTfIdf.getOrDefault(kw, 1.0);
                    aggregated.put(kw, aggregated.getOrDefault(kw, 0.0) + weight);
                }
            }
        }

        // 归一化
        double max = aggregated.values().stream().mapToDouble(Double::doubleValue).max().orElse(1.0);
        if (max > 0) {
            for (Map.Entry<String, Double> entry : aggregated.entrySet()) {
                aggregated.put(entry.getKey(), entry.getValue() / max);
            }
        }

        return aggregated;
    }

    /**
     * 生成主题代表短语
     * @param keywords 关键词列表（已排序）
     * @return 代表短语
     */
    public String generateTopicPhrase(List<String> keywords) {
        if (keywords == null || keywords.isEmpty()) {
            return "未定义主题";
        }

        // 取前3个关键词
        List<String> topK = keywords.size() > 3 ? keywords.subList(0, 3) : keywords;

        // 构建短语
        String phrase = String.join("、", topK);

        // 如果短语太短，添加后缀
        if (phrase.length() < 10 && keywords.size() > 3) {
            phrase = String.join("、", keywords.subList(0, 2)) + "等相关研究";
        }

        return phrase;
    }

    // ==================== Getter方法 ====================

    public Map<Integer, List<String>> getPaperKeywords() {
        return paperKeywords;
    }

    public Map<String, Double> getGlobalTfIdf() {
        return globalTfIdf;
    }

    public Map<Integer, Map<String, Integer>> getDocTermFreq() {
        return docTermFreq;
    }

    /**
     * 获取指定论文的关键词
     */
    public List<String> getKeywordsForPaper(int paperIndex) {
        return paperKeywords.getOrDefault(paperIndex, new ArrayList<>());
    }

    /**
     * 获取带权重的关键词（格式化）
     */
    public String formatKeywordsWithWeights(Map<String, Double> keywordWeights, int limit) {
        return keywordWeights.entrySet().stream()
                .sorted((a, b) -> Double.compare(b.getValue(), a.getValue()))
                .limit(limit)
                .map(e -> String.format("%s(%.3f)", e.getKey(), e.getValue()))
                .collect(Collectors.joining(", "));
    }
}