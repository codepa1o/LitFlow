package com.literature.dataset;

import com.literature.dataset.topic.Topic;
import com.literature.dataset.topic.TopicExtractor;
import com.literature.dataset.embedding.SentenceEmbedding;
import com.literature.dataset.graph.Neo4jImporter;
import com.literature.dataset.topic.TopicNamingEnhancer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.*;
import java.nio.file.*;
import java.time.Year;
import java.util.*;
import java.nio.charset.StandardCharsets;
import java.util.stream.Collectors;

/**
 * 知识图谱构建器 - 基于8大计算机领域热门主题
 *
 * 主题列表（与MultiSourceDatasetBuilder保持一致）：
 * 1. 深度学习与神经网络
 * 2. 自然语言处理与大模型
 * 3. 计算机视觉与多模态
 * 4. 强化学习与智能体
 * 5. 图神经网络与知识图谱
 * 6. AI安全与可信计算
 * 7. 分布式与边缘计算
 * 8. 软件工程与智能化开发
 */
public class KnowledgeGraphBuilder {
    private static final Logger logger = LoggerFactory.getLogger(KnowledgeGraphBuilder.class);

    // ==================== 文件路径配置 ====================
    /** 主论文数据集（JSON），见 {@link com.literature.dataset.PaperDatasetLoader} */
    private static final String JSON_INPUT_PATH = "data/datasets/papers_dataset.json";
    private static final String TOPICS_OUTPUT_PATH = "data/processed/topics.csv";
    private static final String PAPER_TOPIC_PATH = "data/processed/paper_topic.csv";
    private static final String VECTORS_PATH = "data/processed/paper_vectors.ser";
    private static final String TOPIC_MODEL_PATH = "data/processed/topic_model.ser";
    private static final String STATS_OUTPUT_PATH = "data/processed/statistics.json";
    private static final String EVOLUTION_PATH = "data/evolution/topic_evolution.csv";
    private static final String EVOLUTION_STAGES_PATH = "data/evolution/evolution_stages.csv";

    // ==================== Neo4j配置 ====================
    private static final String NEO4J_URI = "bolt://localhost:7687";
    private static final String NEO4J_USER = "neo4j";
    private static final String NEO4J_PASSWORD = "mcy51700";

    // ==================== 主题建模配置 ====================
    private static final int NUM_TOPICS = 8;  // 8大主题
    private static final int NUM_ITERATIONS = 1000;
    private static final int TOP_WORDS_PER_TOPIC = 15;

    // ==================== 权重配置 ====================
    private static final double TITLE_WEIGHT = 2.0;      // 标题权重
    private static final double ABSTRACT_WEIGHT = 1.0;   // 摘要权重
    private static final double KEYWORD_WEIGHT = 3.0;    // 关键词权重（最高）

    // ==================== 开关配置 ====================
    private static final boolean SKIP_TOPIC_MODELING = false;
    private static final boolean SKIP_VECTORIZATION = false;
    private static final boolean SKIP_NEO4J_IMPORT = false;
    /** 为 false 时：若已有 {@code topic_model.ser} / {@code paper_vectors.ser} 则直接加载，显著省内存与时间；需全量重训时改为 true */
    private static final boolean FORCE_RETRAIN = false;

    /**
     * 8大主题预定义关键词（与MultiSourceDatasetBuilder完全一致）
     */
    private static final Map<String, List<String>> THEME_KEYWORDS = new LinkedHashMap<>();

    static {
        // 主题1：深度学习与神经网络
        THEME_KEYWORDS.put("深度学习与神经网络", Arrays.asList(
                "deep learning", "neural network", "CNN", "RNN", "LSTM", "transformer",
                "attention mechanism", "backpropagation", "convolutional", "recurrent",
                "autoencoder", "GAN", "VAE", "feedforward", "embedding",
                "neural architecture", "optimization", "gradient descent", "batch normalization"
        ));

        // 主题2：自然语言处理与大模型
        THEME_KEYWORDS.put("自然语言处理与大模型", Arrays.asList(
                "natural language processing", "NLP", "large language model", "LLM",
                "BERT", "GPT", "language model", "text understanding", "machine translation",
                "question answering", "summarization", "named entity recognition",
                "sentiment analysis", "pre-training", "fine-tuning", "prompt",
                "tokenization", "word embedding", "sequence to sequence"
        ));

        // 主题3：计算机视觉与多模态
        THEME_KEYWORDS.put("计算机视觉与多模态", Arrays.asList(
                "computer vision", "image recognition", "object detection", "semantic segmentation",
                "multimodal", "vision transformer", "ViT", "image classification",
                "video understanding", "action recognition", "3D vision", "point cloud",
                "visual question answering", "image generation", "cross-modal", "CLIP"
        ));

        // 主题4：强化学习与智能体
        THEME_KEYWORDS.put("强化学习与智能体", Arrays.asList(
                "reinforcement learning", "RL", "Q-learning", "policy gradient", "actor-critic",
                "multi-agent", "agent", "reward", "exploration", "MDP",
                "deep reinforcement learning", "DRL", "imitation learning", "offline RL",
                "autonomous agent", "decision making", "control policy"
        ));

        // 主题5：图神经网络与知识图谱
        THEME_KEYWORDS.put("图神经网络与知识图谱", Arrays.asList(
                "graph neural network", "GNN", "knowledge graph", "graph embedding",
                "link prediction", "node classification", "graph convolution", "GCN", "GAT",
                "knowledge representation", "reasoning", "relation extraction",
                "recommendation system", "heterogeneous graph", "message passing"
        ));

        // 主题6：AI安全与可信计算
        THEME_KEYWORDS.put("AI安全与可信计算", Arrays.asList(
                "adversarial attack", "adversarial robustness", "adversarial defense",
                "privacy preserving", "differential privacy", "federated learning privacy",
                "AI explainability", "interpretable AI", "fairness", "algorithmic bias",
                "backdoor attack", "model watermarking", "trustworthy AI", "AI safety"
        ));

        // 主题7：分布式与边缘计算
        THEME_KEYWORDS.put("分布式与边缘计算", Arrays.asList(
                "distributed computing", "edge computing", "cloud computing",
                "federated learning", "distributed training", "model parallelism",
                "edge AI", "on-device inference", "serverless", "microservice",
                "scalability", "load balancing", "distributed system"
        ));

        // 主题8：软件工程与智能化开发（含早期文献常用词，便于 2017–2020 年匹配）
        THEME_KEYWORDS.put("软件工程与智能化开发", Arrays.asList(
                "software engineering", "code generation", "program synthesis",
                "automated testing", "bug detection", "code review", "refactoring",
                "DevOps", "CI/CD", "static analysis", "software defect",
                "neural code", "code completion", "intelligent development",
                "program repair", "software repair", "test generation", "software quality",
                "software maintenance", "software evolution", "defect prediction",
                "软件工程", "代码生成", "程序合成", "软件质量", "缺陷预测"
        ));
    }

    public static void main(String[] args) {
        try {
            if (args.length > 0 && "neo4j-cleanup".equalsIgnoreCase(args[0])) {
                runNeo4jCleanupOnly();
                return;
            }
            runPipeline();
        } catch (Exception e) {
            logger.error("构建失败: {}", e.getMessage(), e);
            System.err.println("\n❌ 构建失败：" + e.getMessage());
            e.printStackTrace();
            System.exit(1);
        }
    }

    /**
     * 仅连接 Neo4j 并执行 {@link Neo4jImporter#cleanupLegacyGlobalAndOverview()}，
     * 不跑完整构建流水线。运行方式：{@code java ... KnowledgeGraphBuilder neo4j-cleanup}
     */
    private static void runNeo4jCleanupOnly() {
        logger.info("Neo4j 清理模式：删除仅 Global 类标签节点，其余节点移除 Global 标签；清理 VISUAL_REL、INTEGRATED_REL，去掉 kind='overview'");
        try (Neo4jImporter neo4j = new Neo4jImporter(NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD)) {
            if (!neo4j.testConnection()) {
                logger.error("Neo4j 连接失败，退出");
                System.exit(1);
            }
            neo4j.cleanupLegacyGlobalAndOverview();
        }
        logger.info("清理完成");
    }

    private static void runPipeline() throws IOException, ClassNotFoundException {
        logger.info("=========================================");
        logger.info("    知识图谱构建系统启动 - 8大主题版");
        logger.info("=========================================");
        logger.info("主题列表:");
        int themeIdx = 1;
        for (String theme : THEME_KEYWORDS.keySet()) {
            logger.info("  {}. {}", themeIdx++, theme);
        }

        long startTime = System.currentTimeMillis();

        // 创建数据目录
        createDirectories();

        // 1. 加载数据
        logger.info("\n【步骤1/5】加载 JSON 论文数据...");
        List<Paper> papers = PaperDatasetLoader.load(JSON_INPUT_PATH);
        if (papers.isEmpty()) {
            throw new RuntimeException("没有加载到任何论文，请检查 JSON 文件: " + JSON_INPUT_PATH);
        }
        logger.info("✅ 成功加载 {} 篇论文", papers.size());

        AuthorDatasetsExporter.exportFromPapers(papers, Paths.get("data/datasets"));

        // 2. 主题提取
        logger.info("\n【步骤2/5】主题建模与提取...");
        Map<Integer, Topic> topics = new HashMap<>();

        if (SKIP_TOPIC_MODELING) {
            logger.info("跳过主题建模，使用预定义8大主题");
            topics = createPredefinedTopics(papers);
        } else {
            TopicExtractor topicExtractor = new TopicExtractor(papers);
            topicExtractor.setNumTopics(NUM_TOPICS);
            topicExtractor.setNumIterations(NUM_ITERATIONS);
            topicExtractor.setTopWordsPerTopic(TOP_WORDS_PER_TOPIC);
            topicExtractor.setWeights(TITLE_WEIGHT, ABSTRACT_WEIGHT, KEYWORD_WEIGHT);

            File modelFile = new File(TOPIC_MODEL_PATH);
            if (!FORCE_RETRAIN && modelFile.exists()) {
                logger.info("加载已存在的主题模型: {}", TOPIC_MODEL_PATH);
                topicExtractor.loadModel(TOPIC_MODEL_PATH);
                if (!topicExtractor.areAllPapersAssignedTopics()) {
                    logger.warn("已加载模型但未为当前论文集分配主题（旧模型或论文集已变更），将重新训练并保存");
                    topicExtractor.runTopicModeling();
                    topicExtractor.saveModel(TOPIC_MODEL_PATH);
                }
            } else {
                logger.info("训练新的主题模型（8大主题）...");
                topicExtractor.runTopicModeling();
                topicExtractor.saveModel(TOPIC_MODEL_PATH);
            }

            topicExtractor.exportTopicsToCSV(TOPICS_OUTPUT_PATH);
            topicExtractor.exportPaperTopicRelations(PAPER_TOPIC_PATH);

            topics = topicExtractor.getTopicMap();
            papers = topicExtractor.getPapersWithTopics();
        }

        // 3. 向量化
        logger.info("\n【步骤3/5】论文向量化...");
        SentenceEmbedding embedding = new SentenceEmbedding(papers);

        if (!SKIP_VECTORIZATION) {
            File vectorsFile = new File(VECTORS_PATH);
            if (vectorsFile.exists() && !FORCE_RETRAIN) {
                logger.info("加载已存在的向量文件: {}", VECTORS_PATH);
                embedding.loadVectors(VECTORS_PATH);
            } else {
                logger.info("生成论文向量...");
                embedding.generateAllVectors();
                embedding.saveVectors(VECTORS_PATH);
            }
        }
        logger.info("✅ 向量化完成");

        // 4. 构建Neo4j图谱
        logger.info("\n【步骤4/5】构建Neo4j知识图谱...");

        if (!SKIP_NEO4J_IMPORT) {
            try (Neo4jImporter neo4j = new Neo4jImporter(NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD)) {
                if (testNeo4jConnection(neo4j)) {
                    logger.info("清空Neo4j数据库...");
                    neo4j.clearDatabase();

                    logger.info("创建约束和索引...");
                    neo4j.createConstraints();

                    logger.info("导入数据...");
                    neo4j.setPapers(papers);
                    neo4j.setTopics(topics);
                    neo4j.importAll();

                    neo4j.printStatistics();
                } else {
                    logger.warn("Neo4j连接失败，跳过导入");
                }
            }
            logger.info("✅ Neo4j图谱构建完成");
        }

        // 5. 测试语义检索
        logger.info("\n【步骤5/5】测试语义检索...");
        testSemanticSearch(embedding);

        // 6. 统计分析
        logger.info("\n生成最终统计报告...");
        printStatistics(papers, topics);
        exportStatisticsToJson(papers, topics, STATS_OUTPUT_PATH);

        long endTime = System.currentTimeMillis();
        double minutes = (endTime - startTime) / 60000.0;

        logger.info("\n=========================================");
        logger.info("    知识图谱构建成功完成！");
        logger.info("=========================================");
        logger.info(String.format("总耗时: %.2f 分钟", minutes));
        logger.info("论文总数: {}", papers.size());
        logger.info("主题数量: {}", topics.size());

        // 打印主题分布
        printTopicDistribution(papers, topics);
    }

    /**
     * 创建必要的目录
     */
    private static void createDirectories() {
        String[] dirs = {
                "data/datasets",
                "data/processed",
                "data/word_vectors",
                "data/evolution"
        };

        for (String dir : dirs) {
            Path path = Paths.get(dir);
            try {
                if (!Files.exists(path)) {
                    Files.createDirectories(path);
                    logger.info("创建目录: {}", dir);
                }
            } catch (IOException e) {
                logger.error("创建目录失败: {}", dir, e);
            }
        }
    }

    /**
     * 从 CSV 加载论文数据（历史兼容）。新项目请使用 {@link PaperDatasetLoader#load(String)}。
     */
    public static List<Paper> loadPapersFromCSV(String path) throws IOException {
        List<Paper> papers = new ArrayList<>();
        Path filePath = Paths.get(path);
        int currentYear = Year.now().getValue();
        int invalidYearCount = 0;
        int lineNumber = 1;

        if (!Files.exists(filePath)) {
            logger.error("CSV文件不存在: {}", path);
            return papers;
        }

        logger.info("开始读取CSV文件: {}", path);

        // 读取表头并解析列索引（支持中英文表头，避免列顺序不同导致引用数等错位）
        List<String> headerFields = new ArrayList<>();
        try (BufferedReader reader = Files.newBufferedReader(filePath, StandardCharsets.UTF_8)) {
            String headerLine = stripUtf8Bom(reader.readLine());
            if (headerLine != null && !headerLine.trim().isEmpty()) {
                headerFields = parseCSVLine(headerLine);
                logger.info("CSV表头: {}", headerLine);
            }
        }

        int colAbstract = findColumnIndex(headerFields, 0, "摘要", "abstract");
        int colAuthors = findColumnIndex(headerFields, 1, "作者", "authors", "author");
        int colCitations = findColumnIndex(headerFields, 2, "引用", "citation", "citations", "引用数");
        int colSource = findColumnIndex(headerFields, 3, "来源", "source");
        int colTitle = findColumnIndex(headerFields, 4, "标题", "title");
        int colUrl = findColumnIndex(headerFields, 5, "url", "链接");
        int colYear = findColumnIndex(headerFields, 6, "年份", "year");
        int colKeywords = findColumnIndex(headerFields, 8, "关键词", "keywords", "keyword");
        logger.info("列映射: 摘要={}, 作者={}, 引用数={}, 来源={}, 标题={}, URL={}, 年份={}, 关键词={}",
                colAbstract, colAuthors, colCitations, colSource, colTitle, colUrl, colYear, colKeywords);

        // 逐行解析CSV（支持引号内换行导致的多行记录）
        try (BufferedReader reader = Files.newBufferedReader(filePath, StandardCharsets.UTF_8)) {
            // 跳过表头
            reader.readLine();
            lineNumber = 2; // 第一条数据从第2行开始

            String line;
            int recordsProcessed = 0;
            int[] lineRef = new int[]{2, 2}; // [0]=下一行行号, [1]=当前记录起始行号

            while ((line = readLogicalCSVLine(reader, lineRef)) != null) {
                lineNumber = lineRef[1]; // 本条记录起始行号（用于日志）

                try {
                    // 使用 parseCSVLine 分割CSV行，正确处理引号内的逗号
                    List<String> fields = parseCSVLine(line);

                    // 至少需要 3 个字段（摘要、作者、标题或可推断标题）；其余列用空或默认值
                    if (fields.size() < 3) {
                        logger.debug("第{}行跳过: 字段数不足, 实际: {}", lineNumber, fields.size());
                        continue;
                    }

                    Paper paper = new Paper();

                    paper.setAbstractText(cleanCsvField(getField(fields, colAbstract)));
                    paper.setAuthors(CleanData.cleanAuthorCsvField(cleanCsvField(getField(fields, colAuthors))));
                    paper.setCitations(parseIntSafe(getField(fields, colCitations), 0));
                    paper.setSource(cleanCsvField(getField(fields, colSource)));
                    String title = cleanCsvField(getField(fields, colTitle));
                    paper.setTitle(title);
                    paper.setUrl(cleanCsvField(getField(fields, colUrl)));

                    int year = parseIntSafe(getField(fields, colYear), 2020);
                    if (year < 1900 || year > currentYear) {
                        invalidYearCount++;
                        paper.setYear(2020);
                    } else {
                        paper.setYear(year);
                    }

                    int yForDate = paper.getYear() != null ? paper.getYear() : 2020;
                    paper.setPublicationDate(CleanData.publicationDateFromYear(yForDate));

                    paper.setKeywords(cleanCsvField(getField(fields, colKeywords)));

                    // 标题为空时用摘要前 300 字作为标题，避免因缺列而整行丢弃
                    if (paper.getTitle() == null || paper.getTitle().isEmpty()) {
                        String ab = paper.getAbstractText();
                        if (ab != null && !ab.isEmpty()) {
                            paper.setTitle(ab.length() <= 300 ? ab : ab.substring(0, 300) + "...");
                        } else {
                            continue;
                        }
                    }
                    // 摘要为空时保留空字符串，不写入 "No abstract available"，Neo4j 中会显示为「暂无摘要」
                    if (paper.getAbstractText() == null || paper.getAbstractText().isEmpty()) {
                        paper.setAbstractText("");
                    }

                    papers.add(paper);
                    recordsProcessed++;

                    if (recordsProcessed % 100 == 0) {
                        logger.info("已处理 {} 条记录", recordsProcessed);
                    }

                } catch (Exception e) {
                    logger.warn("解析第{}行失败: {}", lineNumber, e.getMessage());
                }
            }

            logger.info("CSV解析完成，成功加载 {} 篇论文", papers.size());

        } catch (IOException e) {
            logger.error("读取CSV文件失败: {}", e.getMessage());
            throw e;
        }

        logger.info("修正异常年份论文: {} 篇", invalidYearCount);
        return papers;
    }

    /**
     * 根据表头查找列索引：表头某列包含任一关键词则返回该列索引，否则返回默认值
     * 用于兼容不同列顺序或中英文表头（如「引用数」/「citations」）
     */
    private static int findColumnIndex(List<String> headerFields, int defaultIndex, String... keywords) {
        if (headerFields == null || headerFields.isEmpty()) return defaultIndex;
        for (int i = 0; i < headerFields.size(); i++) {
            String h = headerFields.get(i);
            if (h == null) continue;
            String lower = h.trim().toLowerCase();
            for (String kw : keywords) {
                if (kw == null) continue;
                if (lower.contains(kw.toLowerCase()) || h.trim().contains(kw)) {
                    return i;
                }
            }
        }
        return defaultIndex;
    }

    /**
     * 安全获取 CSV 字段，索引越界时返回空字符串
     */
    private static String getField(List<String> fields, int index) {
        return (index >= 0 && index < fields.size()) ? fields.get(index) : "";
    }

    /** 去掉 UTF-8 BOM，避免表头首列被识别成「\uFEFF摘要」 */
    private static String stripUtf8Bom(String line) {
        if (line == null || line.isEmpty()) {
            return line;
        }
        if (line.charAt(0) == '\uFEFF') {
            return line.substring(1);
        }
        return line;
    }

    /**
     * 读取一条逻辑 CSV 行：若某字段在引号内包含换行，会继续读下一行直到引号闭合。
     * lineRef[0] = 下一行的物理行号，lineRef[1] = 本记录起始行号（用于日志）。
     */
    private static String readLogicalCSVLine(BufferedReader reader, int[] lineRef) throws IOException {
        int recordStart = lineRef[0];
        String first = reader.readLine();
        if (first == null) return null;
        int linesRead = 1;
        StringBuilder sb = new StringBuilder(first);
        while (countUnescapedQuotes(sb.toString()) % 2 != 0) {
            String next = reader.readLine();
            if (next == null) break;
            sb.append('\n').append(next);
            linesRead++;
        }
        lineRef[0] = recordStart + linesRead;
        lineRef[1] = recordStart;
        return sb.toString();
    }

    /** 统计字符串中未转义的引号个数（"" 视为转义，只计一次或不计） */
    private static int countUnescapedQuotes(String s) {
        int n = 0;
        for (int i = 0; i < s.length(); i++) {
            if (s.charAt(i) == '"') {
                if (i + 1 < s.length() && s.charAt(i + 1) == '"') i++;
                else n++;
            }
        }
        return n;
    }

    /**
     * 解析CSV行（处理引号内的逗号）
     */
    private static List<String> parseCSVLine(String line) {
        List<String> fields = new ArrayList<>();
        StringBuilder currentField = new StringBuilder();
        boolean inQuotes = false;

        for (int i = 0; i < line.length(); i++) {
            char c = line.charAt(i);

            if (c == '"') {
                if (i < line.length() - 1 && line.charAt(i + 1) == '"') {
                    currentField.append('"');
                    i++;
                } else {
                    inQuotes = !inQuotes;
                }
            } else if (c == ',' && !inQuotes) {
                fields.add(currentField.toString());
                currentField.setLength(0);
            } else {
                currentField.append(c);
            }
        }

        fields.add(currentField.toString());
        return fields;
    }

    /**
     * 安全解析整数
     */
    private static int parseIntSafe(String str, int defaultValue) {
        if (str == null || str.trim().isEmpty()) {
            return defaultValue;
        }
        try {
            return Integer.parseInt(str.trim());
        } catch (NumberFormatException e) {
            return defaultValue;
        }
    }

    /**
     * 清洗CSV字段
     */
    private static String cleanCsvField(String field) {
        if (field == null) return "";
        String cleaned = field.trim();
        if (cleaned.length() >= 2 && cleaned.startsWith("\"") && cleaned.endsWith("\"")) {
            cleaned = cleaned.substring(1, cleaned.length() - 1);
        }
        cleaned = cleaned.replace("\"\"", "\"");
        cleaned = cleaned.replaceAll("[\\x00-\\x1F\\x7F]", " ");
        cleaned = cleaned.replaceAll("\\s+", " ").trim();
        return cleaned;
    }

    /**
     * 创建预定义的8大主题
     */
    private static Map<Integer, Topic> createPredefinedTopics(List<Paper> papers) {
        Map<Integer, Topic> topics = new HashMap<>();

        int topicId = 0;
        for (Map.Entry<String, List<String>> entry : THEME_KEYWORDS.entrySet()) {
            String themeName = entry.getKey();
            List<String> keywords = entry.getValue();

            Topic topic = new Topic(topicId);
            topic.setName(themeName);
            topic.setTitle(themeName);

            // 取前15个关键词作为代表
            List<String> topKeywords = keywords.size() > 15 ?
                    keywords.subList(0, 15) : new ArrayList<>(keywords);
            topic.setKeywords(topKeywords);

            // 生成代表短语
            topic.generateRepresentativePhrase();
            topic.generateTopicTitle();

            topics.put(topicId, topic);
            logger.info("创建主题{}: {}", topicId, themeName);
            topicId++;
        }

        // 基于关键词匹配为论文分配主题
        logger.info("开始为{}篇论文分配8大主题...", papers.size());
        Map<Integer, Integer> topicCount = new HashMap<>();

        for (Paper paper : papers) {
            // 尝试基于关键词匹配
            Integer matchedTopic = matchPaperToTopic(paper);
            if (matchedTopic != null) {
                paper.setTopicId(matchedTopic);
                topicCount.put(matchedTopic, topicCount.getOrDefault(matchedTopic, 0) + 1);
            } else {
                // 随机分配
                Random random = new Random(42);
                int randomTopic = random.nextInt(topics.size());
                paper.setTopicId(randomTopic);
                topicCount.put(randomTopic, topicCount.getOrDefault(randomTopic, 0) + 1);
            }
        }

        // 输出分配结果
        logger.info("主题分配完成：");
        for (int i = 0; i < topics.size(); i++) {
            int count = topicCount.getOrDefault(i, 0);
            logger.info("  主题{} [{}]: {}篇论文", i, topics.get(i).getName(), count);
        }

        logger.info("已创建 {} 个预定义主题", topics.size());
        return topics;
    }

    /**
     * 基于关键词匹配论文到主题
     */
    private static Integer matchPaperToTopic(Paper paper) {
        String text = (paper.getTitle() + " " + paper.getAbstractText() + " " + paper.getKeywords()).toLowerCase();

        int bestTopic = -1;
        int maxScore = 0;

        int topicId = 0;
        for (Map.Entry<String, List<String>> entry : THEME_KEYWORDS.entrySet()) {
            int score = 0;
            for (String keyword : entry.getValue()) {
                if (text.contains(keyword.toLowerCase())) {
                    score += 2;
                }
            }
            if (score > maxScore) {
                maxScore = score;
                bestTopic = topicId;
            }
            topicId++;
        }

        return maxScore > 0 ? bestTopic : null;
    }

    /**
     * 测试Neo4j连接
     */
    private static boolean testNeo4jConnection(Neo4jImporter neo4j) {
        try {
            return neo4j.testConnection();
        } catch (Exception e) {
            logger.error("Neo4j连接测试失败: {}", e.getMessage());
            return false;
        }
    }

    /**
     * 测试语义检索
     */
    private static void testSemanticSearch(SentenceEmbedding embedding) {
        String[] testQueries = {
                "deep learning neural network transformer",
                "natural language processing large language model BERT",
                "computer vision object detection multimodal",
                "reinforcement learning multi-agent",
                "graph neural network knowledge graph",
                "adversarial robustness privacy fairness",
                "distributed computing federated learning edge",
                "software engineering code generation"
        };

        logger.info("语义检索测试结果（对应8大主题）:");
        for (String query : testQueries) {
            try {
                List<SentenceEmbedding.SearchResult> results = embedding.searchSimilar(query, 3);
                if (!results.isEmpty()) {
                    logger.info("  ▶ 查询: '{}'", query);
                    for (int i = 0; i < results.size(); i++) {
                        logger.info("    {}. {} (相似度: {}) [{}年]",
                                i + 1,
                                truncate(results.get(i).paper.getTitle(), 50),
                                String.format("%.4f", results.get(i).similarity),
                                results.get(i).paper.getYear());
                    }
                }
            } catch (Exception e) {
                logger.debug("查询失败 '{}': {}", query, e.getMessage());
            }
        }
    }

    /**
     * 截断字符串
     */
    private static String truncate(String str, int maxLength) {
        if (str == null || str.length() <= maxLength) return str;
        return str.substring(0, maxLength) + "...";
    }

    /**
     * 判断是否为有效的论文标题（用于代表论文展示，过滤 "0"、纯数字、过短或明显错位内容）
     */
    private static boolean isValidPaperTitle(String title) {
        if (title == null || (title = title.trim()).isEmpty()) return false;
        if (title.length() < 3) return false;
        if (title.equals("0") || title.matches("^\\d+$")) return false;
        if (title.startsWith(")") || title.startsWith("\"")) return false;
        return true;
    }

    /**
     * 导出统计信息到JSON
     */
    private static void exportStatisticsToJson(List<Paper> papers, Map<Integer, Topic> topics, String path)
            throws IOException {
        Map<String, Object> stats = new LinkedHashMap<>();
        stats.put("totalPapers", papers.size());
        stats.put("totalTopics", topics.size());
        stats.put("timestamp", new Date().toString());

        Map<String, Object> topicStats = new LinkedHashMap<>();
        for (Topic topic : topics.values()) {
            Map<String, Object> topicInfo = new LinkedHashMap<>();
            topicInfo.put("name", topic.getName());
            topicInfo.put("title", topic.getTitle());
            topicInfo.put("keywords", topic.getKeywords().size() > 5 ?
                    topic.getKeywords().subList(0, 5) : topic.getKeywords());
            topicStats.put(String.valueOf(topic.getId()), topicInfo);
        }
        stats.put("topics", topicStats);

        // 使用fastjson
        String json = com.alibaba.fastjson.JSON.toJSONString(stats, true);
        Files.write(Paths.get(path), json.getBytes(StandardCharsets.UTF_8));
        logger.info("统计信息已导出到: {}", path);
    }

    /**
     * 打印详细统计信息 - 恢复原有的美观框架
     */
    /**
     * 打印详细统计信息 - 包含主题识别内容
     */
    private static void printStatistics(List<Paper> papers, Map<Integer, Topic> topics) {
        logger.info("\n========== 详细统计信息 ==========");

        // 基础统计
        logger.info("📊 基础统计:");
        logger.info("  - 论文总数: {}", papers.size());
        logger.info("  - 主题数量: {}", topics.size());

        // 作者统计
        Set<String> allAuthors = new HashSet<>();
        for (Paper paper : papers) {
            if (paper.getAuthors() != null && !paper.getAuthors().isEmpty()) {
                String[] authors = paper.getAuthors().split("; ");
                allAuthors.addAll(Arrays.asList(authors));
            }
        }
        logger.info("  - 作者总数 (去重): {}", allAuthors.size());

        // 引用数统计
        logger.info("\n📈 引用数统计:");
        IntSummaryStatistics citationStats = papers.stream()
                .mapToInt(p -> p.getCitations() != null ? p.getCitations() : 0)
                .summaryStatistics();

        logger.info("  - 总引用数: {}", citationStats.getSum());
        logger.info("  - 平均引用: {}", String.format("%.2f", citationStats.getAverage()));
        logger.info("  - 最高引用: {}", citationStats.getMax());
        logger.info("  - 中位数引用: {}", calculateMedian(papers));

        // ========== 主题识别详细内容 ==========
        logger.info("\n========== 主题识别 ==========");
        logger.info("🔍 主题识别结果（8大主题分布与代表论文）:");
        logger.info("=".repeat(50));

        // 主题分布统计
        Map<Integer, Integer> topicCount = new HashMap<>();
        Map<Integer, Double> topicStrength = new HashMap<>();
        Map<Integer, List<String>> topicPapers = new HashMap<>();

        for (Paper paper : papers) {
            Integer topicId = paper.getTopicId();
            if (topicId != null) {
                topicCount.put(topicId, topicCount.getOrDefault(topicId, 0) + 1);

                // 收集该主题下的论文标题（仅有效标题：非空、非纯数字、长度>2）
                String title = paper.getTitle();
                if (isValidPaperTitle(title)) {
                    topicPapers.computeIfAbsent(topicId, k -> new ArrayList<>()).add(title);
                }

                // 计算主题强度（基于引用数）
                double strength = topicStrength.getOrDefault(topicId, 0.0);
                strength += paper.getCitations() != null ? paper.getCitations() : 0;
                topicStrength.put(topicId, strength);
            }
        }

        double totalPapers = papers.size();

        // 按主题ID排序输出
        List<Integer> sortedTopicIds = new ArrayList<>(topicCount.keySet());
        Collections.sort(sortedTopicIds);

        for (Integer topicId : sortedTopicIds) {
            int count = topicCount.getOrDefault(topicId, 0);
            double percentage = count * 100.0 / totalPapers;

            Topic topic = topics.get(topicId);
            String topicName = topic != null ? topic.getName() : "未知主题";

            logger.info("\n  📌 主题 {}: {}", topicId, topicName);
            logger.info("     论文数量: {}篇 ({}%)", count, String.format("%.1f", percentage));

            // 显示主题关键词
            if (topic != null && !topic.getKeywords().isEmpty()) {
                List<String> topKeywords = topic.getKeywords().stream()
                        .limit(8)
                        .collect(Collectors.toList());
                logger.info("     核心关键词: {}", String.join(", ", topKeywords));
            }

            // 显示代表论文（前3篇，仅显示有效标题）
            List<String> papersInTopic = topicPapers.get(topicId);
            if (papersInTopic != null && !papersInTopic.isEmpty()) {
                List<String> validTitles = papersInTopic.stream()
                        .filter(KnowledgeGraphBuilder::isValidPaperTitle)
                        .limit(3)
                        .collect(Collectors.toList());
                if (!validTitles.isEmpty()) {
                    logger.info("     代表论文（标题）:");
                    for (int i = 0; i < validTitles.size(); i++) {
                        logger.info("       {}. {}", i + 1, truncate(validTitles.get(i), 60));
                    }
                    if (papersInTopic.size() > 3) {
                        logger.info("       ... 等 {} 篇", papersInTopic.size());
                    }
                }
            }
        }

        // 主题强度排名
        logger.info("\n🏆 主题强度排名 (基于引用数):");
        List<Map.Entry<Integer, Double>> sortedByStrength = new ArrayList<>(topicStrength.entrySet());
        sortedByStrength.sort((a, b) -> Double.compare(b.getValue(), a.getValue()));

        // 显示全部 8 大主题的强度排名（不再只显示前5名）
        int strengthLimit = Math.min(8, sortedByStrength.size());
        for (int i = 0; i < strengthLimit; i++) {
            Map.Entry<Integer, Double> entry = sortedByStrength.get(i);
            int topicId = entry.getKey();
            double strength = entry.getValue();
            Topic topic = topics.get(topicId);
            String topicName = topic != null ? topic.getName() : "未知主题";

            logger.info("  第{}名: 主题{} - {} (引用总数: {})",
                    i+1, topicId, topicName, String.format("%.0f", strength));
        }

        // 主题演化趋势（简单判断）
        logger.info("\n📈 主题演化趋势预测:");
        int currentYear = Year.now().getValue();

        for (Integer topicId : sortedTopicIds) {
            Topic topic = topics.get(topicId);
            if (topic == null) continue;

            double avgYear = topic.getAvgYear();
            if (avgYear == 0) {
                // 如果没有平均年份数据，简单估算
                List<Paper> topicPaperList = papers.stream()
                        .filter(p -> topicId.equals(p.getTopicId()))
                        .collect(Collectors.toList());

                if (!topicPaperList.isEmpty()) {
                    avgYear = topicPaperList.stream()
                            .mapToInt(p -> p.getYear() != null ? p.getYear() : 2020)
                            .average()
                            .orElse(2020);
                } else {
                    avgYear = 2020;
                }
            }

            String trend;
            if (avgYear > currentYear - 1) {
                trend = "爆发式增长 🔥";
            } else if (avgYear > currentYear - 3) {
                trend = "快速上升 📈";
            } else if (avgYear > currentYear - 5) {
                trend = "平稳发展 📊";
            } else {
                trend = "趋于成熟 ✅";
            }

            logger.info("  主题{} [{}]: 平均年份 {}年 - {}",
                    topicId, topic.getName(), String.format("%.1f", avgYear), trend);
        }


        // 年份分布
        logger.info("\n📅 年份分布（近10年）:");
        Map<Integer, Integer> yearCount = new TreeMap<>();
        for (Paper paper : papers) {
            int year = paper.getYear() != null ? paper.getYear() : 2020;
            yearCount.put(year, yearCount.getOrDefault(year, 0) + 1);
        }

        yearCount.entrySet().stream()
                .sorted(Map.Entry.<Integer, Integer>comparingByKey().reversed())
                .limit(10)
                .forEach(e -> {
                    double percentage = e.getValue() * 100.0 / papers.size();
                    logger.info("  {}年: {}篇 ({}%)",
                            e.getKey(), e.getValue(), String.format("%.1f", percentage));
                });

        logger.info("=".repeat(50));
    }
    /**
     * 计算引用中位数
     */
    private static int calculateMedian(List<Paper> papers) {
        List<Integer> citations = papers.stream()
                .map(p -> p.getCitations() != null ? p.getCitations() : 0)
                .sorted()
                .collect(Collectors.toList());

        int size = citations.size();
        if (size == 0) return 0;
        if (size % 2 == 1) {
            return citations.get(size / 2);
        } else {
            return (citations.get(size / 2 - 1) + citations.get(size / 2)) / 2;
        }
    }

    /**
     * 打印主题分布（单独的方法，但已在 printStatistics 中包含）
     */
    private static void printTopicDistribution(List<Paper> papers, Map<Integer, Topic> topics) {
        // 这个方法现在在 printStatistics 中已经包含，可以留空或保留
        // 为了不重复输出，这里可以留空
    }
}