package com.literature.dataset.topic;

import com.literature.dataset.Paper;
import com.literature.dataset.CleanData;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

/**
 * 主题提取器 - 使用LDA进行主题建模（双语支持版）
 * 整合了标题、摘要和关键词信息，支持加权处理，支持中英文文献
 */
public class TopicExtractor {
    private static final Logger logger = LoggerFactory.getLogger(TopicExtractor.class);

    private List<Paper> papers;
    private Map<Integer, Topic> topicMap;
    private int[][] documentTopicMatrix;      // 文档-主题分布矩阵
    private String[][] topicKeywords;          // 主题关键词
    private double[][] topicWordMatrix;        // 主题-词概率矩阵

    // 配置参数
    private int numTopics = 8;  // 默认8大主题
    private int numIterations = 1000;
    private int topWordsPerTopic = 15;

    // 各部分权重配置
    private double titleWeight = 2.0;        // 标题权重
    private double abstractWeight = 1.0;      // 摘要权重
    private double keywordWeight = 3.0;        // 关键词权重（最高）

    // 8大主题预定义名称（与MultiSourceDatasetBuilder完全一致）
    private static final String[] PREDEFINED_TOPIC_NAMES = {
            "深度学习与神经网络",
            "自然语言处理与大模型",
            "计算机视觉与多模态",
            "强化学习与智能体",
            "图神经网络与知识图谱",
            "AI安全与可信计算",
            "分布式与边缘计算",
            "软件工程与智能化开发"
    };

    // 8大主题关键词库（用于引导LDA和命名）
    private static final Map<String, List<String>> THEME_GUIDE_KEYWORDS = new LinkedHashMap<>();

    static {
        THEME_GUIDE_KEYWORDS.put("深度学习与神经网络", Arrays.asList(
                "deep learning", "neural network", "cnn", "rnn", "lstm", "transformer",
                "attention", "backpropagation", "convolutional", "recurrent",
                "autoencoder", "gan", "vae", "feedforward", "embedding",
                "深度学习", "神经网络", "卷积", "循环", "注意力"
        ));

        THEME_GUIDE_KEYWORDS.put("自然语言处理与大模型", Arrays.asList(
                "nlp", "large language model", "llm", "bert", "gpt", "language model",
                "text understanding", "machine translation", "question answering",
                "summarization", "named entity recognition", "sentiment analysis",
                "pre-training", "fine-tuning", "prompt",
                "自然语言处理", "大模型", "语言模型", "预训练"
        ));

        THEME_GUIDE_KEYWORDS.put("计算机视觉与多模态", Arrays.asList(
                "computer vision", "image recognition", "object detection", "segmentation",
                "multimodal", "vision transformer", "vit", "image classification",
                "video understanding", "3d vision", "point cloud", "visual question answering",
                "image generation", "cross-modal", "clip",
                "计算机视觉", "目标检测", "图像分割", "多模态", "视觉"
        ));

        THEME_GUIDE_KEYWORDS.put("强化学习与智能体", Arrays.asList(
                "reinforcement learning", "rl", "q-learning", "policy gradient", "actor-critic",
                "multi-agent", "agent", "reward", "exploration", "mdp",
                "deep reinforcement learning", "drl", "imitation learning", "offline rl",
                "autonomous agent", "decision making",
                "强化学习", "智能体", "多智能体", "决策"
        ));

        THEME_GUIDE_KEYWORDS.put("图神经网络与知识图谱", Arrays.asList(
                "graph neural network", "gnn", "knowledge graph", "graph embedding",
                "link prediction", "node classification", "graph convolution", "gcn", "gat",
                "knowledge representation", "reasoning", "relation extraction",
                "recommendation system", "heterogeneous graph", "message passing",
                "图神经网络", "知识图谱", "图卷积", "链接预测"
        ));

        THEME_GUIDE_KEYWORDS.put("AI安全与可信计算", Arrays.asList(
                "adversarial attack", "adversarial robustness", "adversarial defense",
                "privacy preserving", "differential privacy", "federated learning privacy",
                "ai explainability", "interpretable ai", "fairness", "algorithmic bias",
                "backdoor attack", "model watermarking", "trustworthy ai", "ai safety",
                "对抗攻击", "隐私保护", "可解释AI", "公平性", "可信AI"
        ));

        THEME_GUIDE_KEYWORDS.put("分布式与边缘计算", Arrays.asList(
                "distributed computing", "edge computing", "cloud computing",
                "federated learning", "distributed training", "model parallelism",
                "edge ai", "on-device inference", "serverless", "microservice",
                "scalability", "load balancing", "distributed system",
                "分布式计算", "边缘计算", "联邦学习", "分布式训练"
        ));

        THEME_GUIDE_KEYWORDS.put("软件工程与智能化开发", Arrays.asList(
                "software engineering", "code generation", "program synthesis",
                "automated testing", "bug detection", "code review", "refactoring",
                "devops", "ci/cd", "static analysis", "software defect",
                "neural code", "code completion", "intelligent development",
                "软件工程", "代码生成", "程序合成", "自动化测试", "DevOps",
                // 早期文献常见表述，便于 2017–2020 年论文被识别
                "program repair", "automated repair", "software repair", "test generation",
                "software quality", "software maintenance", "software evolution",
                "code clone", "clone detection", "mining software", "software repository",
                "defect prediction", "fault localization", "software testing",
                "程序修复", "软件质量", "软件维护", "测试生成", "缺陷预测", "缺陷检测"
        ));
    }

    // 中文停用词表
    private static final Set<String> STOP_WORDS_ZH = new HashSet<>(Arrays.asList(
            "的", "了", "是", "我", "你", "他", "我们", "你们", "他们", "这个", "那个",
            "在", "有", "就", "不", "和", "也", "都", "研究", "方法", "提出", "基于",
            "通过", "利用", "本文", "一种", "进行", "分析", "实现", "应用", "结果",
            "表明", "发现", "具有", "可以", "问题", "任务", "模型", "数据", "算法",
            "学习", "训练", "测试", "网络", "层", "技术", "系统", "方法", "方式",
            "使用", "得到", "采用", "不同", "能够", "提出", "对于", "以及", "这些",
            "并且", "或者", "因为", "所以", "但是", "然而", "因此", "而且", "不仅",
            "虽然", "同时", "此外", "总之", "综上所述", "也就是说", "换句话说"
    ));

    // 英文停用词表
    private static final Set<String> STOP_WORDS_EN = new HashSet<>(Arrays.asList(
            "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
            "of", "with", "by", "from", "as", "is", "are", "was", "were", "be",
            "been", "being", "have", "has", "had", "do", "does", "did", "will",
            "would", "should", "could", "may", "might", "this", "that", "these",
            "those", "it", "its", "they", "them", "their", "we", "our", "you",
            "your", "he", "him", "his", "she", "her", "which", "what", "who",
            "whom", "whose", "when", "where", "why", "how", "all", "any", "both",
            "each", "few", "more", "most", "other", "some", "such", "no", "nor",
            "not", "only", "own", "same", "so", "than", "too", "very", "can",
            "will", "just", "don't", "doesn't", "didn't", "aren't", "isn't",
            "wasn't", "weren't", "haven't", "hasn't", "hadn't", "won't",
            "wouldn't", "shouldn't", "couldn't", "mightn't", "mustn't"
    ));

    public TopicExtractor(List<Paper> papers) {
        this.papers = new ArrayList<>(papers);
        this.topicMap = new HashMap<>();
    }

    // ==================== Setter方法 ====================

    public void setNumTopics(int numTopics) {
        if (numTopics > 0) {
            this.numTopics = numTopics;
            logger.info("设置主题数量: {}", numTopics);
        }
    }

    public void setNumIterations(int numIterations) {
        if (numIterations > 0) {
            this.numIterations = numIterations;
            logger.info("设置迭代次数: {}", numIterations);
        }
    }

    public void setTopWordsPerTopic(int topWordsPerTopic) {
        if (topWordsPerTopic > 0) {
            this.topWordsPerTopic = topWordsPerTopic;
            logger.info("设置每个主题关键词数量: {}", topWordsPerTopic);
        }
    }

    public void setWeights(double titleWeight, double abstractWeight, double keywordWeight) {
        this.titleWeight = titleWeight;
        this.abstractWeight = abstractWeight;
        this.keywordWeight = keywordWeight;
        logger.info("设置文本权重 - 标题: {}, 摘要: {}, 关键词: {}",
                titleWeight, abstractWeight, keywordWeight);
    }

    // ==================== 核心建模方法 ====================

    /**
     * 运行主题建模 - 强制使用8大主题命名
     */
    public void runTopicModeling() {
        logger.info("开始主题建模...");
        logger.info("参数: 主题数={}, 迭代次数={}", numTopics, numIterations);
        logger.info("文本权重: 标题={}, 摘要={}, 关键词={}",
                titleWeight, abstractWeight, keywordWeight);

        try {
            // 1. 数据预处理（增强版）
            logger.info("步骤1/4: 预处理文本数据（整合标题/摘要/关键词，支持中英文）...");
            List<String> processedDocs = preprocessDocumentsEnhanced();

            // 2. 构建词汇表和文档-词频矩阵
            logger.info("步骤2/4: 构建词汇表和文档-词频矩阵...");
            Map<String, Integer> vocabulary = buildVocabulary(processedDocs);
            int[][] docWordMatrix = buildDocWordMatrix(processedDocs, vocabulary);

            // 3. 运行LDA算法
            logger.info("步骤3/4: 运行LDA主题模型...");
            runLDA(docWordMatrix, vocabulary.size());

            // 4. 提取主题关键词和分布
            logger.info("步骤4/4: 提取主题关键词和分布...");
            extractTopicsFromModel(vocabulary);

            // 5. 为论文分配主题
            assignTopicsToPapers();

            // 6. 强制使用预定义的8大主题名称，而不是自动生成的名称
            forcePredefinedTopicNames();

            // 7. 增强主题信息（关键词、代表论文等）
            enhanceTopicInfo();

            logger.info("✅ 主题建模完成，共生成 {} 个主题", topicMap.size());

        } catch (Exception e) {
            logger.error("主题建模失败: {}", e.getMessage(), e);
            // 如果LDA失败，使用8大默认主题
            createDefaultTopics();
        }
    }

    /**
     * 强制使用预定义的8大主题名称
     */
    private void forcePredefinedTopicNames() {
        logger.info("强制使用预定义的8大主题名称...");

        // 确保主题数量与预定义名称数量一致
        if (topicMap.size() != PREDEFINED_TOPIC_NAMES.length) {
            logger.warn("主题数量({})与预定义主题数量({})不一致，将进行调整",
                    topicMap.size(), PREDEFINED_TOPIC_NAMES.length);
        }

        // 为每个主题设置预定义名称
        int topicIndex = 0;
        for (Integer topicId : topicMap.keySet()) {
            Topic topic = topicMap.get(topicId);

            // 获取对应的预定义主题名称（循环使用）
            String predefinedName = PREDEFINED_TOPIC_NAMES[topicIndex % PREDEFINED_TOPIC_NAMES.length];

            // 设置主题名称
            topic.setName(predefinedName);
            topic.setTitle(predefinedName);

            // 获取该主题的预定义关键词
            List<String> predefinedKeywords = THEME_GUIDE_KEYWORDS.getOrDefault(predefinedName,
                    Arrays.asList(predefinedName, "人工智能", "AI"));

            // 合并LDA生成的关键词和预定义关键词
            List<String> combinedKeywords = new ArrayList<>();

            // 先添加LDA生成的关键词（最多5个）
            List<String> ldaKeywords = topic.getKeywords();
            if (ldaKeywords != null) {
                for (int i = 0; i < Math.min(5, ldaKeywords.size()); i++) {
                    if (!combinedKeywords.contains(ldaKeywords.get(i))) {
                        combinedKeywords.add(ldaKeywords.get(i));
                    }
                }
            }

            // 再添加预定义关键词（最多5个）
            for (int i = 0; i < Math.min(5, predefinedKeywords.size()); i++) {
                if (!combinedKeywords.contains(predefinedKeywords.get(i))) {
                    combinedKeywords.add(predefinedKeywords.get(i));
                }
            }

            topic.setKeywords(combinedKeywords);
            topic.generateRepresentativePhrase();
            topic.generateTopicTitle();

            logger.info("主题{} -> {}", topicId, predefinedName);
            topicIndex++;
        }
    }

    /**
     * 增强主题信息（关键词权重、代表论文等）
     */
    private void enhanceTopicInfo() {
        // 创建关键词提取器
        KeywordExtractor keywordExtractor = new KeywordExtractor(papers);
        keywordExtractor.extractAllKeywords();

        for (Topic topic : topicMap.values()) {
            // 收集该主题下的论文索引
            List<Integer> paperIndices = new ArrayList<>();
            for (int i = 0; i < papers.size(); i++) {
                Integer tid = papers.get(i).getTopicId();
                if (tid != null && tid == topic.getId()) {
                    paperIndices.add(i);
                }
            }

            // 1. 为主题聚合关键词（带权重）
            Map<String, Double> aggregatedKeywords = keywordExtractor.aggregateKeywordsForTopic(
                    topic.getId(), paperIndices);

            // 按权重排序，选取Top-K关键词
            List<String> topKeywords = aggregatedKeywords.entrySet().stream()
                    .sorted((a, b) -> Double.compare(b.getValue(), a.getValue()))
                    .limit(topWordsPerTopic)
                    .map(Map.Entry::getKey)
                    .collect(Collectors.toList());

            // 合并现有关键词
            Set<String> keywordSet = new LinkedHashSet<>(topic.getKeywords());
            keywordSet.addAll(topKeywords);

            // 限制关键词数量
            List<String> finalKeywords = new ArrayList<>(keywordSet);
            if (finalKeywords.size() > topWordsPerTopic) {
                finalKeywords = finalKeywords.subList(0, topWordsPerTopic);
            }

            topic.setKeywordsWithWeights(finalKeywords, aggregatedKeywords);

            // 2. 计算主题的平均年份
            double avgYear = paperIndices.stream()
                    .mapToInt(idx -> papers.get(idx).getYear() != null ? papers.get(idx).getYear() : 2020)
                    .average()
                    .orElse(2020);
            topic.setAvgYear(avgYear);

            // 3. 找出代表论文（按主题得分排序）
            List<Topic.RepresentativePaper> rankedPapers = new ArrayList<>();
            for (int idx : paperIndices) {
                Paper paper = papers.get(idx);

                // 计算论文与主题的匹配度（基于主题分布）
                double score = 0.0;
                if (paper.getTopicDistribution() != null) {
                    score = paper.getTopicDistribution()[topic.getId()];
                } else {
                    // 如果没有分布信息，使用关键词匹配度
                    score = calculateKeywordMatchScore(paper, finalKeywords);
                }

                // 获取论文的关键词
                List<String> paperKeywords = keywordExtractor.getKeywordsForPaper(idx);

                rankedPapers.add(new Topic.RepresentativePaper(
                        paper.getTitle(),
                        score,
                        paper.getYear() != null ? paper.getYear() : 2020,
                        paper.getAuthors() != null ? paper.getAuthors() : "Unknown",
                        paper.getAbstractText() != null ? paper.getAbstractText() : "",
                        paperKeywords,
                        paper.getTopicDistribution()
                ));
            }

            // 按得分排序（从高到低）
            rankedPapers.sort((a, b) -> Double.compare(b.getScore(), a.getScore()));

            // 选取Top-5作为代表论文
            int numRepresentative = Math.min(5, rankedPapers.size());
            topic.setRankedPapers(rankedPapers.subList(0, numRepresentative));

            // 收集主题下的论文标题
            topic.collectTopicTitles(rankedPapers);

            // 4. 生成主题摘要
            topic.generateSummary();
        }
    }

    /**
     * 计算论文与主题的关键词匹配度
     */
    private double calculateKeywordMatchScore(Paper paper, List<String> topicKeywords) {
        String text = (paper.getTitle() + " " + paper.getAbstractText() + " " + paper.getKeywords()).toLowerCase();
        int matchCount = 0;

        for (String keyword : topicKeywords) {
            if (text.contains(keyword.toLowerCase())) {
                matchCount++;
            }
        }

        return topicKeywords.isEmpty() ? 0 : (double) matchCount / topicKeywords.size();
    }

    /**
     * 预处理文档（增强版）- 整合标题、摘要、关键词，支持中英文
     */
    private List<String> preprocessDocumentsEnhanced() {
        List<String> processedDocs = new ArrayList<>();
        int validDocs = 0;
        int chineseDocs = 0;
        int englishDocs = 0;
        int mixedDocs = 0;

        for (int i = 0; i < papers.size(); i++) {
            Paper paper = papers.get(i);

            // 获取各部分文本并预处理
            String title = paper.getTitle() != null ? paper.getTitle() : "";
            String abstractText = paper.getAbstractText() != null ? paper.getAbstractText() : "";
            String keywords = paper.getKeywords() != null ? paper.getKeywords() : "";

            // 检测文档语言
            String language = detectLanguage(title + " " + abstractText + " " + keywords);
            if (language.equals("zh")) {
                chineseDocs++;
            } else if (language.equals("en")) {
                englishDocs++;
            } else {
                mixedDocs++;
            }

            // 分别预处理各部分
            String processedTitle = preprocessText(title, language, true);
            String processedAbstract = preprocessText(abstractText, language, false);
            String processedKeywords = preprocessKeywords(keywords, language);

            // 构建加权文档
            StringBuilder weightedDoc = new StringBuilder();

            // 标题重复加权
            if (!processedTitle.isEmpty()) {
                for (int w = 0; w < titleWeight; w++) {
                    weightedDoc.append(processedTitle).append(" ");
                }
            }

            // 摘要
            if (!processedAbstract.isEmpty()) {
                for (int w = 0; w < abstractWeight; w++) {
                    weightedDoc.append(processedAbstract).append(" ");
                }
            }

            // 关键词（给予最高权重）
            if (!processedKeywords.isEmpty()) {
                for (int w = 0; w < keywordWeight; w++) {
                    weightedDoc.append(processedKeywords).append(" ");
                }
            }

            String finalDoc = weightedDoc.toString().trim();

            if (!finalDoc.isEmpty()) {
                processedDocs.add(finalDoc);
                validDocs++;
            } else {
                // 如果处理后为空，添加一个占位符
                processedDocs.add("empty document");
                logger.warn("文档 {} 处理后为空", i);
            }
        }

        logger.info("预处理完成，有效文档数: {}/{}", validDocs, papers.size());
        logger.info("语言分布 - 中文: {}篇, 英文: {}篇, 中英混合: {}篇",
                chineseDocs, englishDocs, mixedDocs);
        return processedDocs;
    }

    /**
     * 检测文本语言
     */
    public String detectLanguage(String text) {
        if (text == null || text.isEmpty()) {
            return "unknown";
        }

        int chineseCount = 0;
        int englishCount = 0;

        for (char c : text.toCharArray()) {
            if (c >= 0x4E00 && c <= 0x9FA5) { // 中文字符范围
                chineseCount++;
            } else if ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')) {
                englishCount++;
            }
        }

        if (chineseCount > englishCount * 2) {
            return "zh"; // 中文为主
        } else if (englishCount > chineseCount * 2) {
            return "en"; // 英文为主
        } else if (chineseCount > 0 && englishCount > 0) {
            return "mixed"; // 混合
        } else if (chineseCount > 0) {
            return "zh";
        } else if (englishCount > 0) {
            return "en";
        } else {
            return "unknown";
        }
    }

    /**
     * 专门处理关键词（支持中英文）
     */
    private String preprocessKeywords(String keywords, String language) {
        if (keywords == null || keywords.trim().isEmpty()) {
            return "";
        }

        // 清洗关键词
        keywords = CleanData.cleanText(keywords);

        // 按常见分隔符分割
        String[] tokens = keywords.split("[,;、\\s]+");

        StringBuilder processed = new StringBuilder();
        for (String token : tokens) {
            token = token.trim();
            if (token.isEmpty()) continue;

            // 关键词通常已经是很精炼的词，保留原样
            processed.append(token).append(" ");
        }

        return processed.toString().trim();
    }

    /**
     * 文本预处理（支持中英文）
     */
    private String preprocessText(String text, String language, boolean isStrict) {
        if (text == null || text.trim().isEmpty()) {
            return "";
        }

        // 清洗文本
        text = CleanData.cleanText(text);

        // 根据语言选择分词方式：中文用 2/3 字 n-gram 成词，避免单字乱码
        List<String> tokenList;
        if (language.equals("zh") || language.equals("mixed")) {
            tokenList = extractChineseNgramsAndTokens(text);
        } else {
            tokenList = Arrays.asList(text.split("[\\s+\\p{Punct}]+"));
        }

        StringBuilder processed = new StringBuilder();
        for (String token : tokenList) {
            token = token.trim();
            if (token.isEmpty()) continue;

            // 检查是否包含中文字符
            boolean hasChinese = token.matches(".*[\\u4e00-\\u9fa5].*");

            // 如果是纯英文，转为小写
            if (!hasChinese) {
                token = token.toLowerCase();
            }

            // 长度过滤：中文至少 2 字（n-gram 成词），英文至少 2 字符
            if (hasChinese) {
                if (token.length() < 2) continue;
            } else {
                if (token.length() < 2) continue;
                if (token.matches("\\d+")) continue;  // 纯数字过滤
            }

            // 停用词过滤（根据语言）
            if (hasChinese) {
                if (STOP_WORDS_ZH.contains(token)) continue;
            } else {
                if (STOP_WORDS_EN.contains(token)) continue;
            }

            // 如果是严格模式，保留领域关键词
            if (isStrict && isDomainKeyword(token)) {
                // 领域关键词重复出现以增加权重
                processed.append(token).append(" ").append(token).append(" ");
            } else {
                processed.append(token).append(" ");
            }
        }

        return processed.toString().trim();
    }

    /**
     * 中文分词：提取 2 字、3 字 n-gram 成词，并保留英文/数字 token，避免单字碎片
     */
    private List<String> extractChineseNgramsAndTokens(String text) {
        List<String> out = new ArrayList<>();
        if (text == null || text.isEmpty()) return out;

        // 1) 中文连续片段：取 2-gram、3-gram（及 4-gram 可选），成词更完整
        Pattern chinese = Pattern.compile("[\\u4e00-\\u9fa5]+");
        Matcher m = chinese.matcher(text);
        while (m.find()) {
            String run = m.group();
            for (int len = 2; len <= 4; len++) {
                for (int i = 0; i <= run.length() - len; i++) {
                    out.add(run.substring(i, i + len));
                }
            }
        }

        // 2) 非中文片段（英文/数字）：按空白和标点切分，保留长度>=2 的 token
        Pattern nonChinese = Pattern.compile("[^\\u4e00-\\u9fa5]+");
        Matcher m2 = nonChinese.matcher(text);
        while (m2.find()) {
            String run = m2.group().trim();
            if (run.isEmpty()) continue;
            for (String s : run.split("[\\s+\\p{Punct}]+")) {
                s = s.trim();
                if (s.length() >= 2 && !s.matches("\\d+")) {
                    out.add(s.toLowerCase());
                }
            }
        }
        return out;
    }

    /**
     * 判断是否为领域关键词
     */
    private boolean isDomainKeyword(String token) {
        String lowerToken = token.toLowerCase();
        for (List<String> keywords : THEME_GUIDE_KEYWORDS.values()) {
            for (String keyword : keywords) {
                if (lowerToken.contains(keyword) || keyword.contains(lowerToken)) {
                    return true;
                }
            }
        }
        return false;
    }

    /**
     * 构建词汇表（增强版，支持中英文混合）
     */
    private Map<String, Integer> buildVocabulary(List<String> documents) {
        Map<String, Integer> vocab = new HashMap<>();
        Map<String, Integer> docFrequency = new HashMap<>();

        // 统计词频和文档频率
        for (String doc : documents) {
            Set<String> uniqueWordsInDoc = new HashSet<>();
            String[] words = doc.split("\\s+");

            for (String word : words) {
                if (word == null || word.trim().isEmpty()) continue;

                // 更新词频
                vocab.put(word, vocab.getOrDefault(word, 0) + 1);
                uniqueWordsInDoc.add(word);
            }

            // 更新文档频率
            for (String word : uniqueWordsInDoc) {
                docFrequency.put(word, docFrequency.getOrDefault(word, 0) + 1);
            }
        }

        // 过滤低频词和高频词
        int minDocFreq = 2;      // 至少在2篇文档中出现
        int maxDocFreq = documents.size() / 2;  // 最多在50%的文档中出现

        Map<String, Integer> filteredVocab = new HashMap<>();
        int index = 0;

        // 先添加领域关键词（确保它们被保留）
        for (List<String> domainWords : THEME_GUIDE_KEYWORDS.values()) {
            for (String domainWord : domainWords) {
                if (vocab.containsKey(domainWord) && !filteredVocab.containsKey(domainWord)) {
                    filteredVocab.put(domainWord, index++);
                }
            }
        }

        // 添加其他词
        for (Map.Entry<String, Integer> entry : vocab.entrySet()) {
            String word = entry.getKey();
            int docFreq = docFrequency.getOrDefault(word, 0);

            if (docFreq >= minDocFreq && docFreq <= maxDocFreq && !filteredVocab.containsKey(word)) {
                filteredVocab.put(word, index++);
            }
        }

        logger.info("词汇表大小: {} (原始: {})", filteredVocab.size(), vocab.size());
        return filteredVocab;
    }

    /**
     * 构建文档-词频矩阵
     */
    private int[][] buildDocWordMatrix(List<String> documents, Map<String, Integer> vocabulary) {
        int[][] matrix = new int[documents.size()][vocabulary.size()];

        for (int d = 0; d < documents.size(); d++) {
            String[] words = documents.get(d).split("\\s+");
            for (String word : words) {
                Integer wordIndex = vocabulary.get(word);
                if (wordIndex != null) {
                    matrix[d][wordIndex]++;
                }
            }
        }

        return matrix;
    }

    /**
     * 运行LDA算法（Gibbs采样）
     */
    private void runLDA(int[][] docWordMatrix, int vocabSize) {
        int numDocs = docWordMatrix.length;

        // 初始化主题-词计数矩阵
        int[][] topicWordCount = new int[numTopics][vocabSize];
        int[] topicWordTotal = new int[numTopics];

        // 初始化文档-主题计数矩阵
        int[][] docTopicCount = new int[numDocs][numTopics];
        int[] docTopicTotal = new int[numDocs];

        // 随机初始化主题分配
        int[][] z = new int[numDocs][];
        Random random = new Random(42); // 固定种子保证可重复性

        for (int d = 0; d < numDocs; d++) {
            int numWords = 0;
            for (int count : docWordMatrix[d]) {
                numWords += count;
            }

            z[d] = new int[numWords];
            int pos = 0;

            for (int w = 0; w < vocabSize; w++) {
                int count = docWordMatrix[d][w];
                for (int c = 0; c < count; c++) {
                    int topic = random.nextInt(numTopics);
                    z[d][pos++] = topic;

                    topicWordCount[topic][w]++;
                    topicWordTotal[topic]++;

                    docTopicCount[d][topic]++;
                    docTopicTotal[d]++;
                }
            }
        }

        // Gibbs采样迭代
        logger.info("开始Gibbs采样，迭代次数: {}", numIterations);

        for (int iter = 0; iter < numIterations; iter++) {
            for (int d = 0; d < numDocs; d++) {
                int pos = 0;
                for (int w = 0; w < vocabSize; w++) {
                    int count = docWordMatrix[d][w];
                    for (int c = 0; c < count; c++) {
                        int topic = z[d][pos];

                        // 移除当前分配
                        topicWordCount[topic][w]--;
                        topicWordTotal[topic]--;
                        docTopicCount[d][topic]--;
                        docTopicTotal[d]--;

                        // 计算新主题的概率
                        double[] probs = new double[numTopics];
                        double totalProb = 0;

                        for (int k = 0; k < numTopics; k++) {
                            // P(topic|doc) * P(word|topic)
                            double docProb = (docTopicCount[d][k] + 0.1) / (docTopicTotal[d] + 0.1 * numTopics);
                            double wordProb = (topicWordCount[k][w] + 0.1) / (topicWordTotal[k] + 0.1 * vocabSize);
                            probs[k] = docProb * wordProb;
                            totalProb += probs[k];
                        }

                        // 采样新主题
                        double r = random.nextDouble() * totalProb;
                        double accum = 0;
                        int newTopic = 0;

                        for (int k = 0; k < numTopics; k++) {
                            accum += probs[k];
                            if (r < accum) {
                                newTopic = k;
                                break;
                            }
                        }

                        // 更新分配
                        z[d][pos] = newTopic;
                        topicWordCount[newTopic][w]++;
                        topicWordTotal[newTopic]++;
                        docTopicCount[d][newTopic]++;
                        docTopicTotal[d]++;

                        pos++;
                    }
                }
            }

            // 每100次迭代输出进度
            if ((iter + 1) % 100 == 0) {
                logger.debug("LDA迭代进度: {}/{}", iter + 1, numIterations);
            }
        }

        // 计算主题-词概率矩阵
        topicWordMatrix = new double[numTopics][vocabSize];
        for (int k = 0; k < numTopics; k++) {
            for (int w = 0; w < vocabSize; w++) {
                topicWordMatrix[k][w] = (topicWordCount[k][w] + 0.1) / (topicWordTotal[k] + 0.1 * vocabSize);
            }
        }

        // 计算文档-主题分布矩阵
        documentTopicMatrix = new int[numDocs][numTopics];
        for (int d = 0; d < numDocs; d++) {
            System.arraycopy(docTopicCount[d], 0, documentTopicMatrix[d], 0, numTopics);
        }
    }

    /**
     * 从模型中提取主题
     */
    private void extractTopicsFromModel(Map<String, Integer> vocabulary) {
        // 创建反向词汇表
        String[] reverseVocab = new String[vocabulary.size()];
        for (Map.Entry<String, Integer> entry : vocabulary.entrySet()) {
            reverseVocab[entry.getValue()] = entry.getKey();
        }

        topicKeywords = new String[numTopics][topWordsPerTopic];

        for (int k = 0; k < numTopics; k++) {
            Topic topic = new Topic(k);

            // 找出该主题概率最高的词
            PriorityQueue<WordProb> pq = new PriorityQueue<>(
                    (a, b) -> Double.compare(b.prob, a.prob)
            );

            for (int w = 0; w < vocabulary.size(); w++) {
                if (topicWordMatrix[k][w] > 0) {
                    pq.add(new WordProb(reverseVocab[w], topicWordMatrix[k][w]));
                }
            }

            List<String> keywords = new ArrayList<>();
            for (int i = 0; i < topWordsPerTopic && !pq.isEmpty(); i++) {
                WordProb wp = pq.poll();
                keywords.add(wp.word);
                topicKeywords[k][i] = wp.word;
            }

            topic.setKeywords(keywords);
            topicMap.put(k, topic);
        }
    }

    /**
     * 为论文分配主题（增强版）
     */
    private void assignTopicsToPapers() {
        if (documentTopicMatrix == null || papers.isEmpty()) return;

        for (int i = 0; i < papers.size() && i < documentTopicMatrix.length; i++) {
            Paper paper = papers.get(i);

            // 找到概率最高的主题
            int[] topicCounts = documentTopicMatrix[i];
            int maxTopic = 0;
            int maxCount = 0;

            for (int k = 0; k < topicCounts.length; k++) {
                if (topicCounts[k] > maxCount) {
                    maxCount = topicCounts[k];
                    maxTopic = k;
                }
            }

            paper.setTopicId(maxTopic);

            // 计算主题分布概率
            double[] distribution = new double[topicCounts.length];
            double total = Arrays.stream(topicCounts).sum();
            if (total > 0) {
                for (int k = 0; k < topicCounts.length; k++) {
                    distribution[k] = topicCounts[k] / total;
                }
            }
            paper.setTopicDistribution(distribution);
        }
    }

    /**
     * 创建8大默认主题（当LDA失败时）
     */
    private void createDefaultTopics() {
        logger.warn("使用8大默认主题分配");

        for (int i = 0; i < PREDEFINED_TOPIC_NAMES.length && i < numTopics; i++) {
            Topic topic = new Topic(i);
            String topicName = PREDEFINED_TOPIC_NAMES[i];
            topic.setName(topicName);
            topic.setTitle(topicName);

            // 设置默认关键词
            List<String> defaultKeywords = THEME_GUIDE_KEYWORDS.get(topicName);
            if (defaultKeywords != null) {
                List<String> topKeywords = defaultKeywords.size() > 10 ?
                        defaultKeywords.subList(0, 10) : defaultKeywords;
                topic.setKeywords(topKeywords);
            } else {
                topic.setKeywords(Arrays.asList(topicName, "人工智能", "AI"));
            }

            topic.generateRepresentativePhrase();
            topic.generateTopicTitle();
            topicMap.put(i, topic);
        }

        // 基于关键词匹配分配主题
        Random random = new Random(42);
        for (Paper paper : papers) {
            // 尝试基于关键词匹配
            Integer matchedTopic = matchPaperToPredefined(paper);
            if (matchedTopic != null) {
                paper.setTopicId(matchedTopic);
            } else {
                // 随机分配
                paper.setTopicId(random.nextInt(topicMap.size()));
            }
        }
    }

    /**
     * 基于关键词匹配论文到预定义主题
     */
    private Integer matchPaperToPredefined(Paper paper) {
        String text = (paper.getTitle() + " " + paper.getAbstractText() + " " + paper.getKeywords()).toLowerCase();

        int bestTopic = -1;
        int maxScore = 0;

        for (int topicId = 0; topicId < PREDEFINED_TOPIC_NAMES.length; topicId++) {
            String topicName = PREDEFINED_TOPIC_NAMES[topicId];
            List<String> keywords = THEME_GUIDE_KEYWORDS.get(topicName);
            if (keywords == null) continue;

            int score = 0;
            for (String keyword : keywords) {
                if (text.contains(keyword.toLowerCase())) {
                    score += 2;
                }
            }
            if (score > maxScore) {
                maxScore = score;
                bestTopic = topicId;
            }
        }

        return maxScore > 0 ? bestTopic : null;
    }

    // ==================== 模型持久化 ====================

    /**
     * 保存模型到文件
     */
    public void saveModel(String path) throws IOException {
        logger.info("保存主题模型到: {}", path);

        // 创建可序列化的数据副本
        Map<String, Object> modelData = new HashMap<>();
        modelData.put("numTopics", numTopics);

        // 只保存主题的基本信息，不保存复杂的引用关系
        Map<Integer, Map<String, Object>> serializableTopics = new HashMap<>();
        for (Map.Entry<Integer, Topic> entry : topicMap.entrySet()) {
            Topic topic = entry.getValue();
            Map<String, Object> topicInfo = new HashMap<>();
            topicInfo.put("id", topic.getId());
            topicInfo.put("name", topic.getName());
            topicInfo.put("keywords", new ArrayList<>(topic.getKeywords()));
            topicInfo.put("avgYear", topic.getAvgYear());
            topicInfo.put("title", topic.getTitle());
            serializableTopics.put(entry.getKey(), topicInfo);
        }
        modelData.put("topics", serializableTopics);

        // 保存主题关键词矩阵（如果是数组，可以直接序列化）
        if (topicKeywords != null) {
            modelData.put("topicKeywords", topicKeywords);
        }

        // 保存权重配置
        modelData.put("titleWeight", titleWeight);
        modelData.put("abstractWeight", abstractWeight);
        modelData.put("keywordWeight", keywordWeight);

        // 供 loadModel 后恢复每篇论文的 topicId（仅加载 topicMap 时 papers 仍为 null topic）
        if (documentTopicMatrix != null) {
            modelData.put("documentTopicMatrix", documentTopicMatrix);
        }

        try (ObjectOutputStream oos = new ObjectOutputStream(
                Files.newOutputStream(Paths.get(path)))) {
            oos.writeObject(modelData);
        }

        logger.info("✅ 主题模型保存成功");
    }

    @SuppressWarnings("unchecked")
    public void loadModel(String path) throws IOException, ClassNotFoundException {
        logger.info("加载主题模型从: {}", path);

        Path modelPath = Paths.get(path);
        if (!Files.exists(modelPath)) {
            logger.warn("模型文件不存在: {}", path);
            return;
        }

        try (ObjectInputStream ois = new ObjectInputStream(
                Files.newInputStream(modelPath))) {

            Map<String, Object> modelData = (Map<String, Object>) ois.readObject();

            this.numTopics = (int) modelData.getOrDefault("numTopics", 8);

            // 恢复主题信息
            Map<Integer, Map<String, Object>> serializableTopics =
                    (Map<Integer, Map<String, Object>>) modelData.get("topics");

            this.topicMap = new HashMap<>();
            for (Map.Entry<Integer, Map<String, Object>> entry : serializableTopics.entrySet()) {
                Map<String, Object> topicInfo = entry.getValue();
                Topic topic = new Topic((int) topicInfo.get("id"));
                topic.setName((String) topicInfo.get("name"));
                topic.setKeywords((List<String>) topicInfo.get("keywords"));
                topic.setAvgYear((double) topicInfo.get("avgYear"));
                topic.setTitle((String) topicInfo.get("title"));
                topic.generateRepresentativePhrase();
                topic.generateTopicTitle();
                this.topicMap.put(entry.getKey(), topic);
            }

            this.topicKeywords = (String[][]) modelData.get("topicKeywords");

            if (modelData.containsKey("titleWeight")) {
                this.titleWeight = (double) modelData.get("titleWeight");
                this.abstractWeight = (double) modelData.get("abstractWeight");
                this.keywordWeight = (double) modelData.get("keywordWeight");
            }

            Object dtm = modelData.get("documentTopicMatrix");
            if (dtm instanceof int[][]) {
                this.documentTopicMatrix = (int[][]) dtm;
            } else {
                this.documentTopicMatrix = null;
            }

            if (documentTopicMatrix != null && papers != null
                    && documentTopicMatrix.length == papers.size()) {
                assignTopicsToPapers();
                forcePredefinedTopicNames();
                enhanceTopicInfo();
                logger.info("已从模型快照恢复 {} 篇论文的主题分配", papers.size());
            } else {
                if (documentTopicMatrix != null) {
                    logger.warn("模型中的文档-主题矩阵行数({})与当前论文数({})不一致，将不恢复逐篇主题",
                            documentTopicMatrix != null ? documentTopicMatrix.length : 0,
                            papers != null ? papers.size() : 0);
                } else {
                    logger.warn("模型文件不含 documentTopicMatrix（旧版保存）；需完整重训才能为论文分配主题");
                }
                this.documentTopicMatrix = null;
            }

            logger.info("✅ 主题模型加载成功，共 {} 个主题", topicMap.size());
        }
    }

    /**
     * 是否每篇论文都已分配 {@link Paper#getTopicId()}（加载旧模型失败时为 false）。
     */
    public boolean areAllPapersAssignedTopics() {
        if (papers == null || papers.isEmpty()) {
            return false;
        }
        for (Paper p : papers) {
            if (p.getTopicId() == null) {
                return false;
            }
        }
        return true;
    }

    // ==================== 导出方法 ====================

    /**
     * 导出主题信息到CSV（增强版，包含标题和摘要）
     */
    public void exportTopicsToCSV(String path) throws IOException {
        logger.info("导出主题信息到: {}", path);

        try (BufferedWriter writer = Files.newBufferedWriter(Paths.get(path))) {
            // 写入表头
            writer.write("topic_id,topic_title,topic_name,representative_phrase,keywords,avg_year,paper_count,representative_papers,paper_titles,summary\n");

            for (Topic topic : topicMap.values()) {
                String keywords = String.join("; ", topic.getKeywords());
                String representativePapers = topic.getRepresentativePapers().stream()
                        .limit(3)
                        .collect(Collectors.joining("; "));
                String paperTitles = topic.getTopicTitles().stream()
                        .limit(5)
                        .collect(Collectors.joining("；"));
                int paperCount = countPapersInTopic(topic.getId());

                // 生成摘要
                String summary = topic.getSummary() != null ? topic.getSummary() : "";
                summary = summary.replace("\"", "\"\"").replace("\n", " ");

                writer.write(String.format("%d,\"%s\",\"%s\",\"%s\",\"%s\",%.2f,%d,\"%s\",\"%s\",\"%s\"\n",
                        topic.getId(),
                        topic.getTitle() != null ? topic.getTitle().replace("\"", "\"\"") : "",
                        topic.getName().replace("\"", "\"\""),
                        topic.getRepresentativePhrase().replace("\"", "\"\""),
                        keywords.replace("\"", "\"\""),
                        topic.getAvgYear(),
                        paperCount,
                        representativePapers.replace("\"", "\"\""),
                        paperTitles.replace("\"", "\"\""),
                        summary
                ));
            }
        }

        logger.info("✅ 主题信息导出完成");
    }

    /**
     * 导出论文-主题关系到CSV（增强版）
     */
    public void exportPaperTopicRelations(String path) throws IOException {
        logger.info("导出论文-主题关系到: {}", path);

        try (BufferedWriter writer = Files.newBufferedWriter(Paths.get(path))) {
            // 写入表头
            writer.write("paper_title,topic_id,topic_name,probability,title,keywords,language\n");

            for (Paper paper : papers) {
                Integer topicId = paper.getTopicId();
                if (topicId != null) {
                    Topic topic = topicMap.get(topicId);
                    String topicName = topic != null ? topic.getName() : "Unknown";
                    double probability = paper.getTopicDistribution() != null ?
                            paper.getTopicDistribution()[topicId] : 1.0;

                    // 检测论文语言
                    String text = paper.getTitle() + " " + paper.getAbstractText() + " " + paper.getKeywords();
                    String language = detectLanguage(text);

                    writer.write(String.format("\"%s\",%d,\"%s\",%.4f,\"%s\",\"%s\",\"%s\"\n",
                            paper.getTitle().replace("\"", "\"\""),
                            topicId,
                            topicName,
                            probability,
                            paper.getTitle().replace("\"", "\"\""),
                            paper.getKeywords() != null ? paper.getKeywords().replace("\"", "\"\"") : "",
                            language
                    ));
                }
            }
        }

        logger.info("✅ 论文-主题关系导出完成");
    }

    /**
     * 统计某个主题下的论文数量
     */
    private int countPapersInTopic(int topicId) {
        int count = 0;
        for (Paper paper : papers) {
            Integer tid = paper.getTopicId();
            if (tid != null && tid.intValue() == topicId) {
                count++;
            }
        }
        return count;
    }

    // ==================== Getter方法 ====================

    public Map<Integer, Topic> getTopicMap() {
        return topicMap;
    }

    public List<Paper> getPapersWithTopics() {
        return papers;
    }

    public int[][] getDocumentTopicMatrix() {
        return documentTopicMatrix;
    }

    public String[][] getTopicKeywords() {
        return topicKeywords;
    }

    // ==================== 内部类 ====================

    /**
     * 词-概率对
     */
    private static class WordProb {
        String word;
        double prob;

        WordProb(String word, double prob) {
            this.word = word;
            this.prob = prob;
        }
    }

    // ==================== 测试主方法 ====================

    public static void main(String[] args) {
        // 创建测试数据（中英文混合）
        List<Paper> testPapers = new ArrayList<>();

        // 为8大主题各创建2篇测试论文
        String[][] testData = {
                // 深度学习与神经网络
                {"深度学习在计算机视觉中的应用研究",
                        "本文研究深度学习在计算机视觉领域的应用，特别是卷积神经网络在图像分类任务中的表现。",
                        "深度学习,神经网络,CNN,图像分类"},

                // 自然语言处理与大模型
                {"BERT模型在自然语言处理中的应用",
                        "BERT模型基于Transformer架构，采用双向注意力机制，在多项NLP任务中取得了突破性进展。",
                        "BERT,NLP,Transformer,语言模型"},

                // 计算机视觉与多模态
                {"多模态视觉语言预训练模型研究",
                        "本文综述了多模态视觉语言预训练模型的最新进展，包括CLIP、ViLT等模型。",
                        "多模态,视觉语言,CLIP,ViT"},

                // 强化学习与智能体
                {"深度强化学习在游戏AI中的应用",
                        "深度强化学习在Atari游戏和围棋等复杂任务中取得了超越人类的表现。",
                        "强化学习,DRL,Q-learning,多智能体"},

                // 图神经网络与知识图谱
                {"图神经网络在推荐系统中的应用",
                        "图神经网络能够有效处理图结构数据，在推荐系统、社交网络分析中有广泛应用。",
                        "图神经网络,GNN,知识图谱,推荐系统"},

                // AI安全与可信计算
                {"对抗样本攻击与防御方法研究",
                        "深度学习模型容易受到对抗样本的攻击，本文研究了多种防御机制。",
                        "对抗攻击,鲁棒性,隐私保护,可解释AI"},

                // 分布式与边缘计算
                {"联邦学习在边缘计算中的应用",
                        "联邦学习能够在保护数据隐私的前提下进行分布式模型训练，适合边缘计算场景。",
                        "联邦学习,边缘计算,分布式训练,隐私保护"},

                // 软件工程与智能化开发
                {"基于大语言模型的代码生成技术",
                        "大语言模型在代码生成、程序合成等任务中展现出强大能力，改变了软件开发方式。",
                        "代码生成,大语言模型,程序合成,软件工程"}
        };

        for (int i = 0; i < testData.length; i++) {
            Paper paper = new Paper();
            paper.setTitle(testData[i][0]);
            paper.setAbstractText(testData[i][1]);
            paper.setKeywords(testData[i][2]);
            paper.setYear(2020 + i);
            testPapers.add(paper);
        }

        // 测试主题提取
        TopicExtractor extractor = new TopicExtractor(testPapers);
        extractor.setNumTopics(8);
        extractor.setNumIterations(500);
        extractor.setTopWordsPerTopic(8);
        extractor.setWeights(2.0, 1.0, 3.0);

        extractor.runTopicModeling();

        // 输出结果
        System.out.println("\n=== 主题提取结果（8大主题） ===");
        for (Topic topic : extractor.getTopicMap().values()) {
            System.out.println("主题" + topic.getId() + ": " + topic.getName());
            System.out.println("  关键词: " + String.join(", ", topic.getKeywords()));
        }

        System.out.println("\n=== 论文主题分配 ===");
        for (Paper paper : extractor.getPapersWithTopics()) {
            Topic topic = extractor.getTopicMap().get(paper.getTopicId());
            System.out.printf("《%s》 -> 主题%d: %s\n",
                    paper.getTitle(),
                    paper.getTopicId(),
                    topic != null ? topic.getName() : "Unknown");
        }
    }
}