package com.literature.dataset;

import com.alibaba.fastjson.JSON;
import com.alibaba.fastjson.JSONArray;
import com.alibaba.fastjson.JSONObject;
import com.opencsv.CSVWriter;
import org.apache.hc.client5.http.classic.methods.HttpGet;
import org.apache.hc.client5.http.impl.classic.CloseableHttpClient;
import org.apache.hc.client5.http.impl.classic.CloseableHttpResponse;
import org.apache.hc.client5.http.impl.classic.HttpClients;
import org.apache.hc.core5.http.HttpEntity;
import org.apache.hc.core5.http.io.entity.EntityUtils;
import org.dom4j.Document;
import org.dom4j.Element;
import org.dom4j.io.SAXReader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.FileWriter;
import java.io.IOException;
import java.io.InputStream;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;
import java.util.regex.Pattern;

/**
 * 3000篇+ 计算机领域热门主题学术文献抓取系统（8大关联主题）
 * 数据源：arXiv、Semantic Scholar、OpenAlex、CrossRef、Zenodo、Figshare（PubMed 已移除，避免生物医学噪声）
 * 元数据：摘要/作者/引用数/来源/标题/URL/年份/作者组织机构/关键词/作者关系网/细分领域
 */
public class MultiSourceDatasetBuilder {
    // ===================== 核心配置 =====================
    // 用户需求：无需 3000，生成 1500 即可
    private static final int TOTAL_TARGET = 1500;
    /** 预抓取上限（过滤后仍需保证 1500 篇，冗余要足够） */
    private static final int GRAB_RESERVE = 5200;
    private static final String OUTPUT_CSV_PATH = "ai_hardware_papers_dataset.csv";
    // 主题分析与知识图谱输出
    private static final String TOPIC_SUMMARY_JSON_PATH = "topic_summary.json";
    private static final String TOPIC_EVOLUTION_CSV_PATH = "topic_evolution.csv";
    private static final String TOPIC_KG_NODES_CSV_PATH = "topic_kg_nodes.csv";
    private static final String TOPIC_KG_EDGES_CSV_PATH = "topic_kg_edges.csv";

    // ===================== 8大主题关键词配置（计算机领域热门且相互关联） =====================
    private static final Map<String, List<String>> THEME_KEYWORDS = new LinkedHashMap<>(); // 保持顺序

    static {
        // 主题1：深度学习与神经网络（与NLP、CV、RL等均有关联）
        THEME_KEYWORDS.put("深度学习与神经网络", Arrays.asList(
                "deep learning", "neural network", "CNN", "RNN", "LSTM", "transformer",
                "attention mechanism", "backpropagation", "convolutional", "recurrent",
                "autoencoder", "GAN", "VAE", "feedforward", "embedding",
                "neural architecture", "optimization", "gradient descent", "batch normalization"
        ));

        // 主题2：自然语言处理与大模型（与深度学习、多模态关联）
        THEME_KEYWORDS.put("自然语言处理与大模型", Arrays.asList(
                "natural language processing", "NLP", "large language model", "LLM",
                "BERT", "GPT", "language model", "text understanding", "machine translation",
                "question answering", "summarization", "named entity recognition",
                "sentiment analysis", "pre-training", "fine-tuning", "prompt",
                "tokenization", "word embedding", "sequence to sequence"
        ));

        // 主题3：计算机视觉与多模态（与深度学习、NLP交叉）
        THEME_KEYWORDS.put("计算机视觉与多模态", Arrays.asList(
                "computer vision", "image recognition", "object detection", "semantic segmentation",
                "multimodal", "vision transformer", "ViT", "image classification",
                "video understanding", "action recognition", "3D vision", "point cloud",
                "visual question answering", "image generation", "cross-modal", "CLIP"
        ));

        // 主题4：强化学习与智能体（与深度学习、决策系统关联）
        THEME_KEYWORDS.put("强化学习与智能体", Arrays.asList(
                "reinforcement learning", "RL", "Q-learning", "policy gradient", "actor-critic",
                "multi-agent", "agent", "reward", "exploration", "MDP",
                "deep reinforcement learning", "DRL", "imitation learning", "offline RL",
                "autonomous agent", "decision making", "control policy"
        ));

        // 主题5：图神经网络与知识图谱（与NLP、推荐、推理关联）
        THEME_KEYWORDS.put("图神经网络与知识图谱", Arrays.asList(
                "graph neural network", "GNN", "knowledge graph", "graph embedding",
                "link prediction", "node classification", "graph convolution", "GCN", "GAT",
                "knowledge representation", "reasoning", "relation extraction",
                "recommendation system", "heterogeneous graph", "message passing"
        ));

        // 主题6：AI安全与可信计算（与深度学习、隐私、系统关联）
        THEME_KEYWORDS.put("AI安全与可信计算", Arrays.asList(
                "adversarial attack", "adversarial robustness", "adversarial defense",
                "privacy preserving", "differential privacy", "federated learning privacy",
                "AI explainability", "interpretable AI", "fairness", "algorithmic bias",
                "backdoor attack", "model watermarking", "trustworthy AI", "AI safety"
        ));

        // 主题7：AI安全与可信计算（与系统、ML部署关联）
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
                "software maintenance", "defect prediction"
        ));
    }

    // 细分领域分类关键词库（与主题映射）
    private static final Map<String, List<String>> SUBFIELD_KEYWORDS = THEME_KEYWORDS;

    /** arXiv 类目标记：domain.suffix */
    private static final Pattern ARXIV_CATEGORY_TOKEN = Pattern.compile("^[a-z][a-z0-9-]*(\\.[A-Za-z0-9-]+)+$");

    /**
     * 与计算机/AI 数据集无关的 arXiv 学科（交叉列出这些类别的论文通常以物理/生物/金融为主问题）
     */
    private static boolean isNonCsArxivCategory(String catLower) {
        return catLower.startsWith("astro-ph")
                || catLower.startsWith("physics.")
                || catLower.startsWith("cond-mat")
                || catLower.startsWith("gr-qc")
                || catLower.startsWith("hep-")
                || catLower.startsWith("nucl-")
                || catLower.startsWith("q-bio")
                || catLower.startsWith("q-fin")
                || catLower.startsWith("math-ph")
                || catLower.startsWith("nlin.")
                || catLower.startsWith("chem-")
                || catLower.startsWith("econ.")
                || (catLower.startsWith("stat.") && !catLower.equals("stat.ml"));
    }


    private static final Pattern OFF_TOPIC_TEXT = Pattern.compile(
            "(?i)\\b("
                    + "medicine|medical|clinical|patient|hospital|diagnos(e|is)|therapy|treatment|"
                    + "oncology|cancer|tumou?r|cardio|cardiac|radiolog(y|ic)|mri|ct scan|ultrasound|"
                    + "patholog(y|ical)|histopatholog|chemotherapy|radiotherapy|prognosis|biomarker|"
                    + "healthcare|electronic health record|ehr|pubmed|biomedical|disease|rehabilitat(e|ion)|"
                    + "agricultur(e|al)|crop|soybean|rice|wheat|maize|irrigation|fertiliz(er|ation)|"
                    + "soil|livestock|pest|plant disease|yield prediction|"
                    + "astrophysic(s|al)|supernova|telescope|light curve|photonic|quantum optics|"
                    + "non-hermitian|condensed matter|particle physics"
                    + ")\\b"
    );

    // 文本分析停用词（英文）
    private static final Set<String> STOP_WORDS = new HashSet<>(Arrays.asList(
            "the", "and", "for", "with", "that", "this", "from", "into", "such",
            "have", "has", "are", "our", "their", "these", "those", "can", "cannot",
            "able", "also", "while", "where", "when", "than", "then",
            "between", "within", "without", "across", "about", "over", "under",
            "onto", "into", "onto", "of", "in", "on", "at", "by", "to", "as",
            "is", "was", "be", "been", "being", "or", "an", "a", "we", "they",
            "it", "its", "our", "their", "via", "using", "based", "approach",
            "method", "framework", "system", "results", "paper", "show", "propose",
            "new", "novel", "state", "art", "task", "tasks"
    ));

    // 多关键词搜索组合（用于API查询，覆盖8大主题）
    private static final List<String> SEARCH_QUERIES = Arrays.asList(
            // 深度学习与神经网络
            "deep learning neural network",
            "transformer attention mechanism",
            "CNN RNN deep learning",
            // 自然语言处理与大模型
            "large language model NLP",
            "BERT GPT natural language",
            "text understanding language model",
            // 计算机视觉与多模态
            "computer vision object detection",
            "multimodal vision transformer",
            "image segmentation deep learning",
            // 强化学习与智能体
            "reinforcement learning agent",
            "deep reinforcement learning",
            "multi-agent reinforcement learning",
            // 图神经网络与知识图谱
            "graph neural network GNN",
            "knowledge graph embedding",
            "graph convolution link prediction",
            // AI安全与可信计算
            "adversarial robustness defense",
            "privacy preserving machine learning",
            "explainable AI fairness",
            // 分布式与边缘计算
            "distributed training federated learning",
            "edge computing edge AI",
            "distributed system scalability",
            // 软件工程与智能化开发
            "code generation program synthesis",
            "automated testing software engineering",
            "neural code completion"
    );

    // API配置
    private static final int SINGLE_KEYWORD_MAX = 200;
    private static final int SINGLE_PAGE_SIZE = 80;
    // 1500 篇模式：进一步降低请求间隔以加速（如遇限流可再调大）
    private static final long BASE_INTERVAL = 200;
    private static final int MAX_RETRY = 3;

    // API地址配置
    private static final String ARXIV_API = "https://export.arxiv.org/api/query?search_query=all:%s&max_results=%d&start=%d&sortBy=submittedDate&sortOrder=descending";
    private static final String SEMANTIC_SCHOLAR_API = "https://api.semanticscholar.org/graph/v1/paper/search?query=%s&limit=%d&offset=%d&fields=title,authors,year,abstract,url,citationCount,influentialCitationCount,fieldsOfStudy,tldr,publicationDate,journal,venue";
    private static final String OPENALEX_API = "https://api.openalex.org/works?search=%s&per_page=%d&page=%d&sort=publication_date:desc";
    private static final String CROSSREF_API = "https://api.crossref.org/works?query=%s&rows=%d&offset=%d&select=DOI,title,author,abstract,published,subject,URL,type,created";
    private static final String ZENODO_API = "https://zenodo.org/api/records?q=%s&size=%d&page=%d&sort=mostrecent";
    private static final String FIGSHARE_API = "https://api.figshare.com/v2/articles/search?q=%s&page_size=%d&page=%d&order=published_date&order_direction=desc";
    private static final String PUBMED_API = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&term=%s&retmax=%d&retstart=%d&sort=pub+date&retmode=json";
    private static final String PUBMED_DETAIL_API = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed&id=%s&retmode=json";

    // 日志配置 + UA池
    private static final Logger logger = LoggerFactory.getLogger(MultiSourceDatasetBuilder.class);
    private static final List<String> USER_AGENTS = Arrays.asList(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:120.0) Gecko/20100101 Firefox/120.0"
    );

    // ===================== 数据模型 =====================
    static class Literature {
        String abstractText;
        String authors;
        int citations;
        String source;
        String title;
        String url;
        int year;
        String authorAffiliations;
        String keywords;
        String authorNetwork;
        String subfield;  // 对应8大主题
        String venue;      // 期刊/会议
        String doi;        // DOI号

        public Literature() {}

        public Literature(String abstractText, String authors, int citations, String source,
                          String title, String url, int year, String authorAffiliations,
                          String keywords, String authorNetwork, String subfield, String venue, String doi) {
            this.abstractText = abstractText;
            this.authors = authors;
            this.citations = citations;
            this.source = source;
            this.title = title;
            this.url = url;
            this.year = year;
            this.authorAffiliations = authorAffiliations;
            this.keywords = keywords;
            this.authorNetwork = authorNetwork;
            this.subfield = subfield;
            this.venue = venue;
            this.doi = doi;
        }

        public String[] toCsvRow() {
            return new String[]{
                    wrapWithQuotes(cleanText(safeValue(abstractText, ""))),
                    wrapWithQuotes(cleanText(safeValue(authors, "Unknown author(s)"))),
                    String.valueOf(citations),
                    wrapWithQuotes(cleanText(safeValue(source, "Unknown source"))),
                    wrapWithQuotes(cleanText(safeValue(title, "Untitled paper"))),
                    wrapWithQuotes(cleanText(safeValue(url, "No URL available"))),
                    String.valueOf(year < 2015 || year > 2026 ? 2020 : year),  // 调整年份范围
                    wrapWithQuotes(cleanText(safeValue(authorAffiliations, "Unknown affiliation"))),
                    wrapWithQuotes(cleanText(safeValue(keywords, "No keywords available"))),
                    wrapWithQuotes(cleanText(safeValue(authorNetwork, "No co-authors available"))),
                    wrapWithQuotes(cleanText(safeValue(subfield, "未分类"))),
                    wrapWithQuotes(cleanText(safeValue(venue, "Unknown venue"))),
                    wrapWithQuotes(cleanText(safeValue(doi, "")))
            };
        }

        private String safeValue(String value, String defaultValue) {
            if (value == null || value.trim().isEmpty() || value.equals("null")) {
                return defaultValue;
            }
            return value;
        }

        // 文本清洗核心方法
        private String cleanText(String text) {
            if (text == null) return "";

            return text.replaceAll("[\\x00-\\x08\\x0B\\x0C\\x0E-\\x1F\\x7F]", "")
                    .replaceAll("[\\uFFFD]", "")
                    .replaceAll("[\\u0000-\\u0019]", "")
                    .replace("\"", "\"\"")
                    .replace("\n", " ").replace("\r", " ").replace("\t", " ")
                    .trim().replaceAll("\\s+", " ")
                    .replaceAll("\\p{C}", "");
        }

        private String wrapWithQuotes(String content) {
            return "\"" + content + "\"";
        }
    }

    // ===================== 主程序入口 =====================

    /**
     * 多线程/多源抓取入口：按配置的开放 API 拉取文献、去重过滤、主题打分，达到目标篇数后写出 CSV
     * 及主题摘要/演化/知识图谱边缘表等派生文件（路径见本类顶部常量）。
     * 需网络与各平台速率限制容忍；结果再经清洗可转为 JSON 供 {@link KnowledgeGraphBuilder} 消费。
     */
    public static void main(String[] args) {
        List<Literature> allLiteratures = new ArrayList<>();
        int totalCollected = 0;
        Random random = new Random();

        try {
            logger.info("===== 开始抓取3000+篇计算机领域8大主题文献 =====");
            System.out.println("===== 开始抓取3000+篇计算机领域8大主题文献 =====");
            System.out.printf("目标：去重后≥%d篇，覆盖8大主题\n", TOTAL_TARGET);

            // 数据源优先级配置（按学术权威性排序）
            // 加速模式：优先高质量且速度较快的数据源，减少慢源带来的长等待
            String[] dataSources = {
                    "arXiv",
                    "OpenAlex",
                    "CrossRef"
            };
            int perSourceTarget = GRAB_RESERVE / dataSources.length + 150;

            // 遍历所有数据源抓取
            for (String dataSource : dataSources) {
                logger.info("\n【开始抓取数据源】{}", dataSource);
                System.out.printf("\n【开始抓取数据源】%s\n", dataSource);

                List<Literature> sourceLits = new ArrayList<>();

                // 使用多个搜索词轮流查询，确保覆盖所有主题
                for (String searchQuery : SEARCH_QUERIES) {
                    if (sourceLits.size() >= perSourceTarget) break;

                    int remainingNeeded = perSourceTarget - sourceLits.size();
                    List<Literature> batchLits = new ArrayList<>();

                    switch (dataSource) {
                        case "arXiv":
                            batchLits = fetchFromArXiv(searchQuery, Math.min(200, remainingNeeded));
                            break;
                        case "SemanticScholar":
                            batchLits = fetchFromSemanticScholar(searchQuery, Math.min(200, remainingNeeded));
                            break;
                        case "OpenAlex":
                            batchLits = fetchFromOpenAlex(searchQuery, Math.min(200, remainingNeeded));
                            break;
                        case "CrossRef":
                            batchLits = fetchFromCrossref(searchQuery, Math.min(150, remainingNeeded));
                            break;
                        case "Zenodo":
                            batchLits = fetchFromZenodo(searchQuery, Math.min(100, remainingNeeded));
                            break;
                        case "Figshare":
                            batchLits = fetchFromFigshare(searchQuery, Math.min(100, remainingNeeded));
                            break;
                    }

                    sourceLits.addAll(batchLits);
                    System.out.printf("  搜索词 '%s' 获取 %d 篇\n", searchQuery, batchLits.size());

                    // 随机休眠防封禁
                    TimeUnit.MILLISECONDS.sleep(BASE_INTERVAL + random.nextInt(300));
                }

                allLiteratures.addAll(sourceLits);
                totalCollected += sourceLits.size();
                logger.info("【数据源完成】{} 收集：{}篇 | 累计：{}篇", dataSource, sourceLits.size(), totalCollected);
                System.out.printf("【数据源完成】%s 收集：%d篇 | 累计：%d篇\n", dataSource, sourceLits.size(), totalCollected);
            }

            // 数据处理流程
            logger.info("\n===== 开始数据清洗 =====");
            System.out.println("\n===== 开始数据清洗 =====");
            allLiteratures = cleanAllData(allLiteratures);
            logger.info("清洗后剩余：{}篇", allLiteratures.size());
            System.out.printf("清洗后剩余：%d篇\n", allLiteratures.size());

            logger.info("\n===== 学科域过滤（计算机/AI 核心，剔除医学/农业/物理主问题等噪声） =====");
            System.out.println("\n===== 学科域过滤（计算机/AI 核心） =====");
            int beforeDomain = allLiteratures.size();
            allLiteratures = filterToCsAiCorpus(allLiteratures);
            logger.info("学科过滤：{} -> {} 篇", beforeDomain, allLiteratures.size());
            System.out.printf("学科过滤：%d -> %d 篇\n", beforeDomain, allLiteratures.size());

            //logger.info("\n===== 开始8大主题分类 =====");
            System.out.println("\n===== 开始8大主题分类 =====");
            for (Literature lit : allLiteratures) {
                lit.subfield = classifyTheme(lit);
            }//分类的目的

            logger.info("\n===== 开始去重 =====");
            System.out.println("\n===== 开始去重 =====");
            List<Literature> uniqueLiteratures = deduplicate(allLiteratures);
            logger.info("去重后剩余：{}篇", uniqueLiteratures.size());
            System.out.printf("去重后剩余：%d篇\n", uniqueLiteratures.size());//去重去的是什么
            // 裁剪到目标数量，尽量保持各主题平衡
            if (uniqueLiteratures.size() > TOTAL_TARGET) {
                uniqueLiteratures = balanceThemes(uniqueLiteratures, TOTAL_TARGET);
            }
//主题平衡的标准
            // 写入CSV
            writeToCsv(uniqueLiteratures);

            // 统计输出
            printStatistics(uniqueLiteratures);

            // 生成 8 大主题的关键词与代表论文摘要
            generateTopicSummaries(uniqueLiteratures);
            // 构建主题随时间演化的数据
            generateTopicEvolution(uniqueLiteratures);
            // 构建主题知识图谱节点与边
            exportTopicKnowledgeGraph(uniqueLiteratures);

            logger.info("\n===== 抓取任务全部完成 =====");
            System.out.println("\n===== 抓取任务全部完成 =====");
            System.out.printf("最终有效文献数：%d篇（目标：%d篇）\n", uniqueLiteratures.size(), TOTAL_TARGET);
            System.out.printf("输出文件路径：%s\n", OUTPUT_CSV_PATH);

        } catch (Exception e) {
            logger.error("抓取出错：{}", e.getMessage(), e);
            System.err.println("\n抓取出错：" + e.getMessage());
            e.printStackTrace();
        }
    }

    // ===================== 主题分类方法 =====================
    /**
     * 根据标题、摘要、关键词判断文献属于哪个主题
     */
    private static String classifyTheme(Literature lit) {
        // 仅用标题+摘要：关键词字段曾拼接检索词，会系统性抬高「深度学习」等主题的匹配分
        String fullText = ((lit.title != null ? lit.title : "") + " " + (lit.abstractText != null ? lit.abstractText : ""))
                .toLowerCase(Locale.ROOT);

        // 记录每个主题的匹配分数
        Map<String, Integer> themeScores = new HashMap<>();

        for (Map.Entry<String, List<String>> entry : THEME_KEYWORDS.entrySet()) {
            String theme = entry.getKey();
            int score = 0;

            for (String keyword : entry.getValue()) {
                if (fullText.contains(keyword.toLowerCase())) {
                    score += 2;  // 直接关键词匹配
                }
                // 检查是否包含关键词的词根形式（简单处理）
                String[] words = keyword.toLowerCase().split("\\s+");
                for (String word : words) {
                    if (word.length() > 4 && fullText.contains(word)) {
                        score += 1;
                    }
                }
            }

            if (score > 0) {
                themeScores.put(theme, score);
            }
        }

        // 返回得分最高的主题
        if (themeScores.isEmpty()) {
            return "未分类";
        }

        return themeScores.entrySet().stream()
                .max(Map.Entry.comparingByValue())
                .map(Map.Entry::getKey)
                .orElse("未分类");
    }

    /**
     * 平衡各主题文献数量
     */
    private static List<Literature> balanceThemes(List<Literature> literatures, int targetCount) {
        Map<String, List<Literature>> themeGroups = new HashMap<>();

        // 按主题分组
        for (Literature lit : literatures) {
            themeGroups.computeIfAbsent(lit.subfield, k -> new ArrayList<>()).add(lit);
        }

        // 计算每个主题的目标数量（大致平均）
        int themeCount = themeGroups.size();
        int basePerTheme = targetCount / themeCount;
        int remainder = targetCount % themeCount;

        List<Literature> balanced = new ArrayList<>();
        List<String> themes = new ArrayList<>(themeGroups.keySet());

        // 按主题大小排序（大的优先）
        themes.sort((t1, t2) -> themeGroups.get(t2).size() - themeGroups.get(t1).size());

        for (int i = 0; i < themes.size(); i++) {
            String theme = themes.get(i);
            List<Literature> themeLits = themeGroups.get(theme);

            int takeCount = basePerTheme + (i < remainder ? 1 : 0);
            takeCount = Math.min(takeCount, themeLits.size());

            // 按引用数排序，取质量最高的
            themeLits.sort((a, b) -> b.citations - a.citations);
            balanced.addAll(themeLits.subList(0, takeCount));
        }

        if (balanced.size() < targetCount && !themes.isEmpty()) {
            String largestTheme = themes.get(0);
            List<Literature> largestGroup = themeGroups.get(largestTheme);
            int additionalNeeded = targetCount - balanced.size();

            if (largestGroup.size() > basePerTheme) {
                int startIdx = basePerTheme + (0 < remainder ? 1 : 0);
                int endIdx = Math.min(startIdx + additionalNeeded, largestGroup.size());
                balanced.addAll(largestGroup.subList(startIdx, endIdx));
            }
        }

        return balanced;
    }

    // ===================== 通用工具方法 =====================

    private static List<Literature> fetchWithRetry(Supplier<List<Literature>> fetchFunc) {
        for (int i = 0; i < MAX_RETRY; i++) {
            try {
                return fetchFunc.get();
            } catch (Exception e) {
                logger.warn("抓取失败（重试{}/{}）：{}", i + 1, MAX_RETRY, e.getMessage());
                System.err.printf("  抓取失败（重试%d/%d）：%s\n", i + 1, MAX_RETRY, e.getMessage());
                try {
                    TimeUnit.MILLISECONDS.sleep(BASE_INTERVAL * (i + 1));
                } catch (InterruptedException ie) {
                    Thread.currentThread().interrupt();
                }
            }
        }
        return new ArrayList<>();
    }

    private static List<String> arxivCategoriesFromKeywords(String keywords) {
        if (keywords == null || keywords.isEmpty()) {
            return Collections.emptyList();
        }
        List<String> out = new ArrayList<>();
        for (String part : keywords.split(",")) {
            String p = part.trim();
            if (ARXIV_CATEGORY_TOKEN.matcher(p).matches()) {
                out.add(p.toLowerCase(Locale.ROOT));
            }
        }
        return out;
    }

    private static boolean isLikelyArxivRecord(Literature lit) {
        if (lit == null) return false;
        if ("arXiv".equalsIgnoreCase(lit.source)) return true;
        String u = lit.url;
        return u != null && u.toLowerCase(Locale.ROOT).contains("arxiv.org/abs");
    }

    private static boolean hasStrongMlOrCsSurfaceSignal(Literature lit) {
        String t = ((lit.title != null ? lit.title : "") + " " + (lit.abstractText != null ? lit.abstractText : ""))
                .toLowerCase(Locale.ROOT);
        if (t.contains("machine learning")) return true;
        if (t.contains("deep learning")) return true;
        if (t.contains("neural network")) return true;
        if (t.contains("convolutional neural")) return true;
        if (t.contains("transformer")) return true;
        if (t.contains("language model")) return true;
        if (t.contains("large language model")) return true;
        if (t.contains("reinforcement learning")) return true;
        if (t.contains("graph neural")) return true;
        if (t.contains("federated learning")) return true;
        if (t.contains("knowledge graph") && (t.contains("embedding") || t.contains("reasoning") || t.contains("graph")))
            return true;
        if (t.contains("adversarial") && t.contains("model")) return true;
        if (t.contains("diffusion model")) return true;
        if (t.contains("self-supervised")) return true;
        if (t.contains("representation learning")) return true;
        if (t.contains("edge computing") || t.contains("edge ai")) return true;
        if (t.contains("distributed training") || t.contains("distributed system")) return true;
        if (t.contains("software engineering") || t.contains("code generation") || t.contains("program synthesis"))
            return true;
        return false;
    }

    private static boolean passesCsAiCorpusFilter(Literature lit) {
        if (lit == null) return false;

        String title = lit.title != null ? lit.title : "";
        String abs = lit.abstractText != null ? lit.abstractText : "";
        String titleAbs = (title + " " + abs);
        if (OFF_TOPIC_TEXT.matcher(titleAbs).find() && !hasStrongMlOrCsSurfaceSignal(lit)) {
            return false;
        }

        String kw = lit.keywords != null ? lit.keywords : "";
        String kwLower = kw.toLowerCase(Locale.ROOT);

        // 对 arXiv 记录：优先用学科类别做硬过滤
        if (isLikelyArxivRecord(lit)) {
            List<String> cats = arxivCategoriesFromKeywords(kw);
            if (cats.isEmpty()) {
                // 没有类别就只能用表面信号兜底
                return hasStrongMlOrCsSurfaceSignal(lit);
            }

            // primary category 需要是 cs.* 或 stat.ML
            String primary = cats.get(0);
            boolean primaryOk = primary.startsWith("cs.") || "stat.ml".equals(primary);
            if (!primaryOk) return false;

            // 若出现明显的非 CS 类别（如 physics/q-bio），认为主问题偏离
            for (String c : cats) {
                if (isNonCsArxivCategory(c)) {
                    return false;
                }
            }
            return true;
        }

        // 非 arXiv：用“Computer Science”字段 + 表面信号过滤
        if ("Semantic Scholar".equals(lit.source)) {
            if (!kwLower.contains("computer science")) return false;
            return hasStrongMlOrCsSurfaceSignal(lit);
        }
        if ("OpenAlex".equals(lit.source)) {
            if (!kwLower.contains("computer science")) return false;
            return hasStrongMlOrCsSurfaceSignal(lit);
        }

        // CrossRef/Zenodo/Figshare：字段不稳定，依赖标题/摘要强信号
        return hasStrongMlOrCsSurfaceSignal(lit);
    }

    private static List<Literature> filterToCsAiCorpus(List<Literature> literatures) {
        List<Literature> out = new ArrayList<>();
        for (Literature lit : literatures) {
            if (passesCsAiCorpusFilter(lit)) {
                out.add(lit);
            }
        }
        return out;
    }


    private static String decodeOpenAlexAbstract(JSONObject paper) {
        if (paper == null) return "";
        String direct = paper.getString("abstract");
        if (direct != null && !direct.trim().isEmpty()) {
            return direct;
        }
        JSONObject inv = paper.getJSONObject("abstract_inverted_index");
        if (inv == null || inv.isEmpty()) {
            return "";
        }

        Map<Integer, String> posToToken = new HashMap<>();
        int maxPos = -1;
        for (String token : inv.keySet()) {
            JSONArray positions = inv.getJSONArray(token);
            if (positions == null) continue;
            for (int i = 0; i < positions.size(); i++) {
                Integer p = positions.getInteger(i);
                if (p == null || p < 0) continue;
                posToToken.put(p, token);
                if (p > maxPos) maxPos = p;
            }
        }
        if (maxPos < 0) return "";

        StringBuilder sb = new StringBuilder();
        for (int p = 0; p <= maxPos; p++) {
            String token = posToToken.get(p);
            if (token == null) continue;
            if (sb.length() > 0) sb.append(' ');
            sb.append(token);
        }
        return sb.toString();
    }

    /**
     * 批量数据清洗
     */
    private static List<Literature> cleanAllData(List<Literature> literatures) {
        List<Literature> cleaned = new ArrayList<>();
        for (Literature lit : literatures) {
            if (lit == null) continue;
            if (lit.title == null || lit.title.trim().isEmpty()) continue;
            if (lit.abstractText == null || lit.abstractText.trim().isEmpty()) continue;
            if (lit.year < 2015 || lit.year > 2026) continue; // 只保留近10年文献

            lit.abstractText = new Literature().cleanText(lit.abstractText);
            lit.title = new Literature().cleanText(lit.title);
            lit.authors = new Literature().cleanText(lit.authors);
            lit.keywords = new Literature().cleanText(lit.keywords);

            cleaned.add(lit);
        }
        return cleaned;
    }

    /**
     * 基于标题+作者的去重逻辑
     */
    private static List<Literature> deduplicate(List<Literature> literatures) {
        Set<String> uniqueKeys = new HashSet<>();
        List<Literature> uniqueLits = new ArrayList<>();

        for (Literature lit : literatures) {
            String key = lit.title.trim().toLowerCase().replaceAll("\\s+", "")
                    + "_" + (lit.authors.length() > 50 ? lit.authors.substring(0, 50) : lit.authors);

            if (!uniqueKeys.contains(key)) {
                uniqueKeys.add(key);
                uniqueLits.add(lit);
            }
        }
        return uniqueLits;
    }

    /**
     * CSV文件写入
     */
    private static void writeToCsv(List<Literature> literatures) throws IOException {
        String[] headers = {
                "摘要", "作者", "引用数", "来源", "标题", "URL", "年份",
                "作者组织机构", "关键词", "作者关系网", "细分领域(8大主题)", "期刊/会议", "DOI"
        };

        try (CSVWriter writer = new CSVWriter(
                new FileWriter(OUTPUT_CSV_PATH, StandardCharsets.UTF_8),
                CSVWriter.DEFAULT_SEPARATOR,
                CSVWriter.NO_QUOTE_CHARACTER,
                CSVWriter.DEFAULT_ESCAPE_CHARACTER,
                CSVWriter.DEFAULT_LINE_END
        )) {
            writer.writeNext(headers);
            for (Literature lit : literatures) {
                writer.writeNext(lit.toCsvRow());
            }
            logger.info("CSV文件写入完成：{}", OUTPUT_CSV_PATH);
        } catch (IOException e) {
            logger.error("CSV写入失败：{}", e.getMessage());
            throw e;
        }
    }

    /**
     * 提取作者机构信息（简化版）
     */
    private static String extractAffiliationsFromAuthors(String authors, String source) {
        return "Various institutions (" + source + ")";
    }

    /**
     * 统计信息打印
     */
    private static void printStatistics(List<Literature> literatures) {
        // 数据源统计
        Map<String, Integer> sourceStats = new HashMap<>();
        // 8大主题统计
        Map<String, Integer> themeStats = new HashMap<>();
        // 年份统计
        Map<Integer, Integer> yearStats = new HashMap<>();

        for (Literature lit : literatures) {
            sourceStats.put(lit.source, sourceStats.getOrDefault(lit.source, 0) + 1);
            themeStats.put(lit.subfield, themeStats.getOrDefault(lit.subfield, 0) + 1);
            yearStats.put(lit.year, yearStats.getOrDefault(lit.year, 0) + 1);
        }

        System.out.println("\n===== 数据源分布 =====");
        for (Map.Entry<String, Integer> entry : sourceStats.entrySet()) {
            System.out.printf("  %s: %d篇 (%.1f%%)\n",
                    entry.getKey(), entry.getValue(), entry.getValue() * 100.0 / literatures.size());
        }

        System.out.println("\n===== 8大主题分布 =====");
        for (Map.Entry<String, Integer> entry : themeStats.entrySet()) {
            System.out.printf("  %s: %d篇 (%.1f%%)\n",
                    entry.getKey(), entry.getValue(), entry.getValue() * 100.0 / literatures.size());
        }

        System.out.println("\n===== 年份分布 =====");
        List<Integer> years = new ArrayList<>(yearStats.keySet());
        Collections.sort(years);
        for (Integer year : years) {
            System.out.printf("  %d年: %d篇\n", year, yearStats.get(year));
        }

        // 平均引用数
        double avgCitations = literatures.stream().mapToInt(l -> l.citations).average().orElse(0);
        System.out.printf("\n平均引用数: %.2f\n", avgCitations);
    }

    // ===================== 主题分析与知识图谱构建 =====================

    /**
     * 为每个主题生成关键词列表与代表论文（标题作为代表短语），输出 JSON 文件。
     */
    private static void generateTopicSummaries(List<Literature> literatures) throws IOException {
        Map<String, List<Literature>> themeGroups = new HashMap<>();
        for (Literature lit : literatures) {
            themeGroups.computeIfAbsent(lit.subfield, k -> new ArrayList<>()).add(lit);
        }

        JSONArray topicsArr = new JSONArray();

        for (Map.Entry<String, List<Literature>> entry : themeGroups.entrySet()) {
            String theme = entry.getKey();
            List<Literature> group = entry.getValue();
            if (group.isEmpty()) continue;

            // 1）基于正文与关键词提取高频词
            Map<String, Integer> freq = new HashMap<>();
            for (Literature lit : group) {
                StringBuilder sb = new StringBuilder();
                if (lit.title != null) sb.append(lit.title).append(" ");
                if (lit.abstractText != null) sb.append(lit.abstractText).append(" ");
                if (lit.keywords != null) sb.append(lit.keywords);
                String text = sb.toString().toLowerCase();

                String[] tokens = text.split("[^a-zA-Z0-9]+");
                for (String token : tokens) {
                    if (token == null || token.length() < 3) continue;
                    if (STOP_WORDS.contains(token)) continue;
                    freq.put(token, freq.getOrDefault(token, 0) + 1);
                }
            }

            List<Map.Entry<String, Integer>> sortedTokens = new ArrayList<>(freq.entrySet());
            sortedTokens.sort((a, b) -> b.getValue() - a.getValue());

            List<String> autoKeywords = new ArrayList<>();
            int maxAuto = 20;
            for (int i = 0; i < sortedTokens.size() && i < maxAuto; i++) {
                autoKeywords.add(sortedTokens.get(i).getKey());
            }

            // 2）代表论文：按与该主题关键词的匹配得分 + 引用数排序，取前若干标题
            List<Literature> sortedGroup = new ArrayList<>(group);
            sortedGroup.sort((a, b) -> {
                int scoreB = computeThemeScoreForTheme(b, theme);
                int scoreA = computeThemeScoreForTheme(a, theme);
                if (scoreB != scoreA) {
                    return scoreB - scoreA;
                }
                return Integer.compare(b.citations, a.citations);
            });

            List<String> representativeTitles = new ArrayList<>();
            int maxRep = Math.min(8, sortedGroup.size());
            for (int i = 0; i < maxRep; i++) {
                representativeTitles.add(sortedGroup.get(i).title);
            }

            JSONObject topicObj = new JSONObject();
            topicObj.put("topic", theme);
            topicObj.put("predefined_keywords", THEME_KEYWORDS.getOrDefault(theme, Collections.emptyList()));
            topicObj.put("auto_keywords", autoKeywords);
            topicObj.put("representative_titles", representativeTitles);
            topicObj.put("paper_count", group.size());

            topicsArr.add(topicObj);
        }

        JSONObject root = new JSONObject();
        root.put("topics", topicsArr);

        try (FileWriter fw = new FileWriter(TOPIC_SUMMARY_JSON_PATH, StandardCharsets.UTF_8)) {
            fw.write(root.toJSONString());
        }
        System.out.printf("\n主题关键词与代表论文摘要已输出到：%s\n", TOPIC_SUMMARY_JSON_PATH);
    }

    /**
     * 计算某篇文献相对于指定主题的匹配得分（与 classifyTheme 中的逻辑保持一致）。
     */
    private static int computeThemeScoreForTheme(Literature lit, String theme) {
        String fullText = ((lit.title != null ? lit.title : "") + " " + (lit.abstractText != null ? lit.abstractText : ""))
                .toLowerCase(Locale.ROOT);
        int score = 0;
        List<String> keywords = THEME_KEYWORDS.getOrDefault(theme, Collections.emptyList());
        for (String keyword : keywords) {
            if (fullText.contains(keyword.toLowerCase())) {
                score += 2;
            }
            String[] words = keyword.toLowerCase().split("\\s+");
            for (String word : words) {
                if (word.length() > 4 && fullText.contains(word)) {
                    score += 1;
                }
            }
        }
        return score;
    }

    /**
     * 统计每年/每主题的文献数量，输出 CSV 用于绘制主题演化曲线或柱状图。
     */
    private static void generateTopicEvolution(List<Literature> literatures) throws IOException {
        // year -> (theme -> count)
        Map<Integer, Map<String, Integer>> stats = new HashMap<>();
        for (Literature lit : literatures) {
            stats.computeIfAbsent(lit.year, y -> new HashMap<>())
                    .put(lit.subfield,
                            stats.get(lit.year).getOrDefault(lit.subfield, 0) + 1);
        }

        List<Integer> years = new ArrayList<>(stats.keySet());
        Collections.sort(years);

        try (CSVWriter writer = new CSVWriter(
                new FileWriter(TOPIC_EVOLUTION_CSV_PATH, StandardCharsets.UTF_8),
                CSVWriter.DEFAULT_SEPARATOR,
                CSVWriter.DEFAULT_QUOTE_CHARACTER,
                CSVWriter.DEFAULT_ESCAPE_CHARACTER,
                CSVWriter.DEFAULT_LINE_END
        )) {
            writer.writeNext(new String[]{"Year", "Topic", "PaperCount"});
            for (Integer year : years) {
                Map<String, Integer> themeCounts = stats.get(year);
                for (Map.Entry<String, Integer> e : themeCounts.entrySet()) {
                    writer.writeNext(new String[]{
                            String.valueOf(year),
                            e.getKey(),
                            String.valueOf(e.getValue())
                    });
                }
            }
        }
        System.out.printf("\n主题演化统计已输出到：%s\n", TOPIC_EVOLUTION_CSV_PATH);
    }

    /**
     * 构建主题知识图谱，输出节点表与边表（CSV）。
     * 节点类型：Topic / Keyword / Paper / Author / Year
     * 关系：topic_has_keyword / topic_has_paper / paper_authored_by / paper_in_year / topic_related_to
     */
    private static void exportTopicKnowledgeGraph(List<Literature> literatures) throws IOException {
        List<String[]> nodeRows = new ArrayList<>();
        List<String[]> edgeRows = new ArrayList<>();

        nodeRows.add(new String[]{"id", "type", "name", "extra"});
        edgeRows.add(new String[]{"source", "target", "relation", "extra"});

        Map<String, String> topicIdMap = new LinkedHashMap<>();
        Map<String, String> keywordIdMap = new LinkedHashMap<>();
        Map<String, String> authorIdMap = new LinkedHashMap<>();
        Map<Integer, String> yearIdMap = new LinkedHashMap<>();
        Map<String, String> paperIdMap = new LinkedHashMap<>();

        Map<String, Set<String>> topicToKeywordIds = new HashMap<>();

        int topicIdx = 1;
        for (String topicName : THEME_KEYWORDS.keySet()) {
            String id = "T" + topicIdx++;
            topicIdMap.put(topicName, id);
            nodeRows.add(new String[]{id, "Topic", topicName, ""});
        }

        int paperIdx = 1;
        int keywordIdx = 1;
        int authorIdx = 1;
        int yearIdx = 1;

        for (Literature lit : literatures) {
            if (lit.title == null || lit.title.trim().isEmpty()) continue;
            String paperKey = lit.title + "|" + lit.url;
            String paperId = "P" + paperIdx++;
            paperIdMap.put(paperKey, paperId);
            String extraPaper = "url=" + (lit.url == null ? "" : lit.url) +
                    ";year=" + lit.year +
                    ";doi=" + (lit.doi == null ? "" : lit.doi);
            nodeRows.add(new String[]{paperId, "Paper", lit.title, extraPaper});

            // Year 节点
            String yearNodeId = yearIdMap.get(lit.year);
            if (yearNodeId == null) {
                yearNodeId = "Y" + yearIdx++;
                yearIdMap.put(lit.year, yearNodeId);
                nodeRows.add(new String[]{yearNodeId, "Year", String.valueOf(lit.year), ""});
            }
            edgeRows.add(new String[]{paperId, yearNodeId, "paper_in_year", ""});

            // Topic -> Paper
            String topicNodeId = topicIdMap.get(lit.subfield);
            if (topicNodeId != null) {
                edgeRows.add(new String[]{topicNodeId, paperId, "topic_has_paper", ""});
            }

            // Authors
            if (lit.authors != null) {
                String[] authors = lit.authors.split(";");
                for (String raw : authors) {
                    String name = raw.trim();
                    if (name.isEmpty()) continue;
                    String authorId = authorIdMap.get(name);
                    if (authorId == null) {
                        authorId = "A" + authorIdx++;
                        authorIdMap.put(name, authorId);
                        nodeRows.add(new String[]{authorId, "Author", name, ""});
                    }
                    edgeRows.add(new String[]{paperId, authorId, "paper_authored_by", ""});
                }
            }

            // Keywords
            if (lit.keywords != null && topicNodeId != null) {
                String[] kws = lit.keywords.split(",");
                for (String rawKw : kws) {
                    String kw = rawKw.trim();
                    if (kw.isEmpty() || kw.length() < 2) continue;
                    String kwId = keywordIdMap.get(kw);
                    if (kwId == null) {
                        kwId = "K" + keywordIdx++;
                        keywordIdMap.put(kw, kwId);
                        nodeRows.add(new String[]{kwId, "Keyword", kw, ""});
                    }
                    edgeRows.add(new String[]{topicNodeId, kwId, "topic_has_keyword", ""});
                    topicToKeywordIds.computeIfAbsent(topicNodeId, k -> new HashSet<>()).add(kwId);
                }
            }
        }

        // 根据共享关键词构建 topic_related_to 关系（简单 Jaccard 相似度阈值）
        List<String> topicNodeIds = new ArrayList<>(topicToKeywordIds.keySet());
        for (int i = 0; i < topicNodeIds.size(); i++) {
            for (int j = i + 1; j < topicNodeIds.size(); j++) {
                String t1 = topicNodeIds.get(i);
                String t2 = topicNodeIds.get(j);
                Set<String> s1 = topicToKeywordIds.getOrDefault(t1, Collections.emptySet());
                Set<String> s2 = topicToKeywordIds.getOrDefault(t2, Collections.emptySet());
                if (s1.isEmpty() || s2.isEmpty()) continue;
                Set<String> inter = new HashSet<>(s1);
                inter.retainAll(s2);
                Set<String> union = new HashSet<>(s1);
                union.addAll(s2);
                double jaccard = union.isEmpty() ? 0.0 : (inter.size() * 1.0 / union.size());
                if (jaccard >= 0.15 && inter.size() >= 5) {
                    edgeRows.add(new String[]{t1, t2, "topic_related_to", String.format("jaccard=%.3f", jaccard)});
                }
            }
        }

        try (CSVWriter nodeWriter = new CSVWriter(
                new FileWriter(TOPIC_KG_NODES_CSV_PATH, StandardCharsets.UTF_8),
                CSVWriter.DEFAULT_SEPARATOR,
                CSVWriter.DEFAULT_QUOTE_CHARACTER,
                CSVWriter.DEFAULT_ESCAPE_CHARACTER,
                CSVWriter.DEFAULT_LINE_END
        )) {
            for (String[] row : nodeRows) {
                nodeWriter.writeNext(row);
            }
        }

        try (CSVWriter edgeWriter = new CSVWriter(
                new FileWriter(TOPIC_KG_EDGES_CSV_PATH, StandardCharsets.UTF_8),
                CSVWriter.DEFAULT_SEPARATOR,
                CSVWriter.DEFAULT_QUOTE_CHARACTER,
                CSVWriter.DEFAULT_ESCAPE_CHARACTER,
                CSVWriter.DEFAULT_LINE_END
        )) {
            for (String[] row : edgeRows) {
                edgeWriter.writeNext(row);
            }
        }

        System.out.printf("\n主题知识图谱节点已输出到：%s\n", TOPIC_KG_NODES_CSV_PATH);
        System.out.printf("主题知识图谱边已输出到：%s\n", TOPIC_KG_EDGES_CSV_PATH);
    }

    // ===================== 各数据源抓取方法 =====================
    /**
     * 1. arXiv数据源
     */
    private static List<Literature> fetchFromArXiv(String keyword, int needCount) {
        return fetchWithRetry(() -> {
            List<Literature> literatures = new ArrayList<>();
            try {
                String encodedKeyword = URLEncoder.encode(keyword, StandardCharsets.UTF_8)
                        .replace("+", "%20");
                int start = 0;
                Random random = new Random();

                while (literatures.size() < needCount) {
                    final int fetchCount = Math.min(SINGLE_PAGE_SIZE, needCount - literatures.size());
                    String apiUrl = String.format(ARXIV_API, encodedKeyword, fetchCount, start);

                    SAXReader reader = new SAXReader();
                    Document doc = reader.read(apiUrl);
                    Element root = doc.getRootElement();
                    List<Element> entries = root.elements("entry");

                    if (entries == null || entries.isEmpty()) break;

                    for (Element entry : entries) {
                        Literature lit = new Literature();
                        lit.title = entry.elementText("title");
                        lit.abstractText = entry.elementText("summary");
                        lit.url = entry.elementText("id");
                        lit.source = "arXiv";
                        lit.citations = 0;

                        // 提取DOI
                        List<Element> links = entry.elements("link");
                        for (Element link : links) {
                            if ("doi".equals(link.attributeValue("title"))) {
                                lit.doi = link.attributeValue("href");
                                if (lit.doi != null) {
                                    lit.doi = lit.doi.replace("https://doi.org/", "");
                                }
                                break;
                            }
                        }

                        String published = entry.elementText("published");
                        lit.year = published != null && published.length() >= 4 ?
                                Integer.parseInt(published.substring(0, 4)) : 2020;

                        // 期刊/会议
                        lit.venue = entry.elementText("journal_ref");
                        if (lit.venue == null || lit.venue.isEmpty()) {
                            List<Element> categories = entry.elements("category");
                            if (categories != null && !categories.isEmpty()) {
                                lit.venue = categories.get(0).attributeValue("term");
                            }
                        }

                        // 作者处理
                        List<Element> authors = entry.elements("author");
                        if (authors != null && !authors.isEmpty()) {
                            StringBuilder authorStr = new StringBuilder();
                            StringBuilder coAuthorStr = new StringBuilder();
                            for (int j = 0; j < authors.size(); j++) {
                                String name = authors.get(j).elementText("name");
                                if (name != null && !name.isEmpty()) {
                                    authorStr.append(name).append("; ");
                                    if (j > 0) coAuthorStr.append(name).append("; ");
                                }
                            }
                            lit.authors = authorStr.toString().replaceAll("; $", "");
                            lit.authorNetwork = coAuthorStr.toString().replaceAll("; $", "");
                        } else {
                            lit.authors = "Unknown author(s)";
                            lit.authorNetwork = "No co-authors available";
                        }

                        // 关键词处理
                        List<Element> tags = entry.elements("category");
                        StringBuilder keywordStr = new StringBuilder();
                        if (tags != null && !tags.isEmpty()) {
                            for (Element tag : tags) {
                                String term = tag.attributeValue("term");
                                if (term != null) keywordStr.append(term).append(", ");
                            }
                        }
                        lit.keywords = keywordStr.length() > 0
                                ? keywordStr.toString().replaceAll(", $", "")
                                : "No keywords available";
                        lit.authorAffiliations = extractAffiliationsFromAuthors(lit.authors, "arXiv");

                        literatures.add(lit);
                    }

                    start += fetchCount;
                    TimeUnit.MILLISECONDS.sleep(BASE_INTERVAL + random.nextInt(300));
                }
            } catch (Exception e) {
                logger.error("arXiv抓取出错: {}", e.getMessage());
                throw new RuntimeException(e);
            }
            return literatures;
        });
    }

    /**
     * 2. Semantic Scholar数据源
     */
    private static List<Literature> fetchFromSemanticScholar(String keyword, int needCount) {
        return fetchWithRetry(() -> {
            List<Literature> literatures = new ArrayList<>();
            try {
                String encodedKeyword = URLEncoder.encode(keyword, StandardCharsets.UTF_8);
                int offset = 0;
                Random random = new Random();

                try (CloseableHttpClient client = HttpClients.createDefault()) {
                    while (literatures.size() < needCount) {
                        int fetchCount = Math.min(SINGLE_PAGE_SIZE, needCount - literatures.size());
                        String apiUrl = String.format(SEMANTIC_SCHOLAR_API, encodedKeyword, fetchCount, offset);

                        HttpGet request = new HttpGet(apiUrl);
                        request.setHeader("User-Agent", USER_AGENTS.get(random.nextInt(USER_AGENTS.size())));
                        request.setHeader("Accept", "application/json");

                        try (CloseableHttpResponse response = client.execute(request)) {
                            if (response.getCode() != 200) break;

                            HttpEntity entity = response.getEntity();
                            if (entity == null) break;

                            String jsonStr = EntityUtils.toString(entity, StandardCharsets.UTF_8);
                            JSONObject json = JSON.parseObject(jsonStr);
                            JSONArray data = json.getJSONArray("data");

                            if (data == null || data.isEmpty()) break;

                            for (int i = 0; i < data.size(); i++) {
                                JSONObject paper = data.getJSONObject(i);
                                Literature lit = new Literature();

                                lit.title = paper.getString("title");
                                lit.abstractText = paper.getString("abstract");
                                if (lit.abstractText == null) {
                                    JSONObject tldr = paper.getJSONObject("tldr");
                                    lit.abstractText = tldr != null ? tldr.getString("text") : "";
                                }

                                lit.url = paper.getString("url");
                                lit.source = "Semantic Scholar";
                                lit.citations = paper.getInteger("citationCount") != null ?
                                        paper.getInteger("citationCount") : 0;
                                lit.doi = paper.getString("doi");
                                lit.year = paper.getInteger("year") != null ?
                                        paper.getInteger("year") : 2020;

                                // 期刊/会议
                                JSONObject journal = paper.getJSONObject("journal");
                                if (journal != null) {
                                    lit.venue = journal.getString("name");
                                }
                                if (lit.venue == null) {
                                    lit.venue = paper.getString("venue");
                                }

                                // 作者处理
                                JSONArray authors = paper.getJSONArray("authors");
                                if (authors != null && !authors.isEmpty()) {
                                    StringBuilder authorStr = new StringBuilder();
                                    StringBuilder coAuthorStr = new StringBuilder();

                                    for (int j = 0; j < authors.size(); j++) {
                                        JSONObject author = authors.getJSONObject(j);
                                        String name = author.getString("name");
                                        if (name != null) {
                                            authorStr.append(name).append("; ");
                                            if (j > 0) coAuthorStr.append(name).append("; ");
                                        }
                                    }

                                    lit.authors = authorStr.toString().replaceAll("; $", "");
                                    lit.authorNetwork = coAuthorStr.toString().replaceAll("; $", "");
                                } else {
                                    lit.authors = "Unknown author(s)";
                                    lit.authorNetwork = "No co-authors available";
                                }

                                // 关键词处理
                                JSONArray fields = paper.getJSONArray("fieldsOfStudy");
                                StringBuilder keywordStr = new StringBuilder();
                                if (fields != null && !fields.isEmpty()) {
                                    for (int j = 0; j < fields.size(); j++) {
                                        keywordStr.append(fields.getString(j)).append(", ");
                                    }
                                }
                                lit.keywords = keywordStr.length() > 0
                                        ? keywordStr.toString().replaceAll(", $", "")
                                        : "No keywords available";
                                lit.authorAffiliations = extractAffiliationsFromAuthors(lit.authors, "Semantic Scholar");

                                literatures.add(lit);
                            }
                        }

                        offset += fetchCount;
                        TimeUnit.MILLISECONDS.sleep(BASE_INTERVAL + random.nextInt(300));
                    }
                }
            } catch (Exception e) {
                logger.error("Semantic Scholar抓取出错: {}", e.getMessage());
                throw new RuntimeException(e);
            }
            return literatures;
        });
    }

    /**
     * 3. OpenAlex数据源
     */
    private static List<Literature> fetchFromOpenAlex(String keyword, int needCount) {
        return fetchWithRetry(() -> {
            List<Literature> literatures = new ArrayList<>();
            try {
                String encodedKeyword = URLEncoder.encode(keyword, StandardCharsets.UTF_8);
                int page = 1;
                Random random = new Random();

                try (CloseableHttpClient client = HttpClients.createDefault()) {
                    while (literatures.size() < needCount) {
                        int fetchCount = Math.min(SINGLE_PAGE_SIZE, needCount - literatures.size());
                        String apiUrl = String.format(OPENALEX_API, encodedKeyword, fetchCount, page);

                        HttpGet request = new HttpGet(apiUrl);
                        request.setHeader("User-Agent", USER_AGENTS.get(random.nextInt(USER_AGENTS.size())));
                        request.setHeader("Accept", "application/json");

                        try (CloseableHttpResponse response = client.execute(request)) {
                            if (response.getCode() != 200) break;

                            HttpEntity entity = response.getEntity();
                            if (entity == null) break;

                            String jsonStr = EntityUtils.toString(entity, StandardCharsets.UTF_8);
                            JSONObject json = JSON.parseObject(jsonStr);
                            JSONArray results = json.getJSONArray("results");

                            if (results == null || results.isEmpty()) break;

                            for (int i = 0; i < results.size(); i++) {
                                JSONObject paper = results.getJSONObject(i);
                                Literature lit = new Literature();

                                lit.title = paper.getString("title");
                                lit.abstractText = decodeOpenAlexAbstract(paper);
                                lit.url = paper.getString("url");
                                lit.source = "OpenAlex";
                                lit.citations = paper.getInteger("cited_by_count") != null ?
                                        paper.getInteger("cited_by_count") : 0;
                                lit.doi = paper.getString("doi");
                                lit.year = paper.getInteger("publication_year") != null ?
                                        paper.getInteger("publication_year") : 2020;

                                // 期刊/会议
                                JSONObject primaryLocation = paper.getJSONObject("primary_location");
                                if (primaryLocation != null) {
                                    JSONObject source = primaryLocation.getJSONObject("source");
                                    if (source != null) {
                                        lit.venue = source.getString("display_name");
                                    }
                                }

                                // 作者处理
                                JSONArray authors = paper.getJSONArray("authorships");
                                if (authors != null && !authors.isEmpty()) {
                                    StringBuilder authorStr = new StringBuilder();
                                    StringBuilder coAuthorStr = new StringBuilder();
                                    StringBuilder affStr = new StringBuilder();

                                    for (int j = 0; j < authors.size(); j++) {
                                        JSONObject author = authors.getJSONObject(j);
                                        JSONObject authorName = author.getJSONObject("author");
                                        String name = authorName != null ? authorName.getString("display_name") : null;

                                        if (name != null && !name.isEmpty()) {
                                            authorStr.append(name).append("; ");
                                            if (j > 0) coAuthorStr.append(name).append("; ");
                                        }

                                        JSONArray insts = author.getJSONArray("institutions");
                                        if (insts != null && !insts.isEmpty()) {
                                            for (int k = 0; k < insts.size(); k++) {
                                                String instName = insts.getJSONObject(k).getString("display_name");
                                                if (instName != null) affStr.append(instName).append("; ");
                                            }
                                        }
                                    }

                                    lit.authors = authorStr.toString().replaceAll("; $", "");
                                    lit.authorNetwork = coAuthorStr.toString().replaceAll("; $", "");
                                    lit.authorAffiliations = affStr.toString().isEmpty() ?
                                            "Various institutions (OpenAlex)" : affStr.toString().replaceAll("; $", "");
                                } else {
                                    lit.authors = "Unknown author(s)";
                                    lit.authorNetwork = "No co-authors available";
                                    lit.authorAffiliations = "Various institutions (OpenAlex)";
                                }

                                // 关键词处理
                                JSONArray concepts = paper.getJSONArray("concepts");
                                StringBuilder keywordStr = new StringBuilder();
                                if (concepts != null && !concepts.isEmpty()) {
                                    for (int j = 0; j < concepts.size(); j++) {
                                        keywordStr.append(concepts.getJSONObject(j).getString("display_name")).append(", ");
                                    }
                                }
                                lit.keywords = keywordStr.length() > 0
                                        ? keywordStr.toString().replaceAll(", $", "")
                                        : "No keywords available";

                                literatures.add(lit);
                            }
                        }

                        page++;
                        TimeUnit.MILLISECONDS.sleep(BASE_INTERVAL + random.nextInt(300));
                    }
                }
            } catch (Exception e) {
                logger.error("OpenAlex抓取出错: {}", e.getMessage());
                throw new RuntimeException(e);
            }
            return literatures;
        });
    }

    /**
     * 4. CrossRef数据源
     */
    private static List<Literature> fetchFromCrossref(String keyword, int needCount) {
        return fetchWithRetry(() -> {
            List<Literature> literatures = new ArrayList<>();
            try {
                String encodedKeyword = URLEncoder.encode(keyword, StandardCharsets.UTF_8);
                int offset = 0;
                Random random = new Random();

                try (CloseableHttpClient client = HttpClients.createDefault()) {
                    while (literatures.size() < needCount) {
                        int fetchCount = Math.min(SINGLE_PAGE_SIZE, needCount - literatures.size());
                        String apiUrl = String.format(CROSSREF_API, encodedKeyword, fetchCount, offset);

                        HttpGet request = new HttpGet(apiUrl);
                        request.setHeader("User-Agent", USER_AGENTS.get(random.nextInt(USER_AGENTS.size())));
                        request.setHeader("Accept", "application/json");

                        try (CloseableHttpResponse response = client.execute(request)) {
                            if (response.getCode() != 200) break;

                            HttpEntity entity = response.getEntity();
                            if (entity == null) break;

                            String jsonStr = EntityUtils.toString(entity, StandardCharsets.UTF_8);
                            JSONObject json = JSON.parseObject(jsonStr);
                            JSONObject message = json.getJSONObject("message");
                            JSONArray items = message.getJSONArray("items");

                            if (items == null || items.isEmpty()) break;

                            for (int i = 0; i < items.size(); i++) {
                                JSONObject item = items.getJSONObject(i);
                                Literature lit = new Literature();

                                // 标题处理
                                JSONArray titleArray = item.getJSONArray("title");
                                lit.title = titleArray != null && !titleArray.isEmpty() ?
                                        titleArray.getString(0) : item.getString("title");

                                lit.abstractText = item.getString("abstract");
                                if (lit.abstractText == null) {
                                    lit.abstractText = "";
                                }
                                lit.url = item.getString("URL");
                                lit.source = "CrossRef";
                                lit.citations = 0;
                                lit.doi = item.getString("DOI");

                                // 期刊/会议
                                JSONArray container = item.getJSONArray("container-title");
                                if (container != null && !container.isEmpty()) {
                                    lit.venue = container.getString(0);
                                }

                                // 年份处理
                                JSONObject published = item.getJSONObject("published");
                                if (published != null) {
                                    JSONObject dateParts = published.getJSONObject("date-parts");
                                    if (dateParts != null) {
                                        JSONArray parts = dateParts.getJSONArray("0");
                                        if (parts != null && parts.size() > 0) {
                                            lit.year = parts.getInteger(0);
                                        }
                                    }
                                }
                                if (lit.year == 0) {
                                    lit.year = 2020;
                                }

                                // 作者处理
                                JSONArray authors = item.getJSONArray("author");
                                if (authors != null && !authors.isEmpty()) {
                                    StringBuilder authorStr = new StringBuilder();
                                    StringBuilder coAuthorStr = new StringBuilder();

                                    for (int j = 0; j < authors.size(); j++) {
                                        JSONObject author = authors.getJSONObject(j);
                                        String given = author.getString("given");
                                        String family = author.getString("family");
                                        String name = (given != null ? given + " " : "") + (family != null ? family : "");

                                        if (!name.trim().isEmpty()) {
                                            authorStr.append(name).append("; ");
                                            if (j > 0) coAuthorStr.append(name).append("; ");
                                        }
                                    }

                                    lit.authors = authorStr.toString().replaceAll("; $", "");
                                    lit.authorNetwork = coAuthorStr.toString().replaceAll("; $", "");
                                } else {
                                    lit.authors = "Unknown author(s)";
                                    lit.authorNetwork = "No co-authors available";
                                }

                                // 关键词处理
                                JSONArray subjects = item.getJSONArray("subject");
                                StringBuilder keywordStr = new StringBuilder();
                                if (subjects != null && !subjects.isEmpty()) {
                                    for (int j = 0; j < subjects.size(); j++) {
                                        keywordStr.append(subjects.getString(j)).append(", ");
                                    }
                                }
                                lit.keywords = keywordStr.length() > 0
                                        ? keywordStr.toString().replaceAll(", $", "")
                                        : "No keywords available";
                                lit.authorAffiliations = extractAffiliationsFromAuthors(lit.authors, "CrossRef");

                                literatures.add(lit);
                            }
                        }

                        offset += fetchCount;
                        TimeUnit.MILLISECONDS.sleep(BASE_INTERVAL + random.nextInt(300));
                    }
                }
            } catch (Exception e) {
                logger.error("CrossRef抓取出错: {}", e.getMessage());
                throw new RuntimeException(e);
            }
            return literatures;
        });
    }

    /**
     * 5. Zenodo数据源
     */
    private static List<Literature> fetchFromZenodo(String keyword, int needCount) {
        return fetchWithRetry(() -> {
            List<Literature> literatures = new ArrayList<>();
            try {
                String encodedKeyword = URLEncoder.encode(keyword, StandardCharsets.UTF_8);
                int page = 1;
                Random random = new Random();

                try (CloseableHttpClient client = HttpClients.createDefault()) {
                    while (literatures.size() < needCount) {
                        int fetchCount = Math.min(SINGLE_PAGE_SIZE, needCount - literatures.size());
                        String apiUrl = String.format(ZENODO_API, encodedKeyword, fetchCount, page);

                        HttpGet request = new HttpGet(apiUrl);
                        request.setHeader("User-Agent", USER_AGENTS.get(random.nextInt(USER_AGENTS.size())));
                        request.setHeader("Accept", "application/json");

                        try (CloseableHttpResponse response = client.execute(request)) {
                            if (response.getCode() != 200) break;

                            HttpEntity entity = response.getEntity();
                            if (entity == null) break;

                            String jsonStr = EntityUtils.toString(entity, StandardCharsets.UTF_8);
                            JSONObject json = JSON.parseObject(jsonStr);
                            JSONArray hits = json.getJSONArray("hits");

                            if (hits == null || hits.isEmpty()) break;

                            for (int i = 0; i < hits.size(); i++) {
                                JSONObject hit = hits.getJSONObject(i);
                                JSONObject metadata = hit.getJSONObject("metadata");
                                if (metadata == null) continue;

                                Literature lit = new Literature();

                                lit.title = metadata.getString("title");
                                lit.abstractText = metadata.getString("description") != null ?
                                        metadata.getString("description") : "";
                                lit.url = hit.getString("links") != null ?
                                        hit.getJSONObject("links").getString("html") : "";
                                lit.source = "Zenodo";
                                lit.citations = 0;
                                lit.doi = metadata.getString("doi");
                                lit.venue = "Zenodo";

                                // 年份处理
                                String published = metadata.getString("publication_date");
                                lit.year = published != null && published.length() >= 4 ?
                                        Integer.parseInt(published.substring(0, 4)) : 2020;

                                // 作者处理
                                JSONArray creators = metadata.getJSONArray("creators");
                                if (creators != null && !creators.isEmpty()) {
                                    StringBuilder authorStr = new StringBuilder();
                                    StringBuilder coAuthorStr = new StringBuilder();

                                    for (int j = 0; j < creators.size(); j++) {
                                        JSONObject creator = creators.getJSONObject(j);
                                        String name = creator.getString("name");
                                        if (name != null) {
                                            authorStr.append(name).append("; ");
                                            if (j > 0) coAuthorStr.append(name).append("; ");
                                        }
                                    }

                                    lit.authors = authorStr.toString().replaceAll("; $", "");
                                    lit.authorNetwork = coAuthorStr.toString().replaceAll("; $", "");
                                } else {
                                    lit.authors = "Unknown author(s)";
                                    lit.authorNetwork = "No co-authors available";
                                }

                                // 关键词处理
                                JSONArray keywords = metadata.getJSONArray("keywords");
                                StringBuilder keywordStr = new StringBuilder();
                                if (keywords != null && !keywords.isEmpty()) {
                                    for (int j = 0; j < keywords.size(); j++) {
                                        keywordStr.append(keywords.getString(j)).append(", ");
                                    }
                                }
                                lit.keywords = keywordStr.length() > 0
                                        ? keywordStr.toString().replaceAll(", $", "")
                                        : "No keywords available";
                                lit.authorAffiliations = extractAffiliationsFromAuthors(lit.authors, "Zenodo");

                                literatures.add(lit);
                            }
                        }

                        page++;
                        TimeUnit.MILLISECONDS.sleep(BASE_INTERVAL + random.nextInt(300));
                    }
                }
            } catch (Exception e) {
                logger.error("Zenodo抓取出错: {}", e.getMessage());
                throw new RuntimeException(e);
            }
            return literatures;
        });
    }

    /**
     * 6. Figshare数据源
     */
    private static List<Literature> fetchFromFigshare(String keyword, int needCount) {
        return fetchWithRetry(() -> {
            List<Literature> literatures = new ArrayList<>();
            try {
                String encodedKeyword = URLEncoder.encode(keyword, StandardCharsets.UTF_8);
                int page = 1;
                Random random = new Random();

                try (CloseableHttpClient client = HttpClients.createDefault()) {
                    while (literatures.size() < needCount) {
                        int fetchCount = Math.min(SINGLE_PAGE_SIZE, needCount - literatures.size());
                        String apiUrl = String.format(FIGSHARE_API, encodedKeyword, fetchCount, page);

                        HttpGet request = new HttpGet(apiUrl);
                        request.setHeader("User-Agent", USER_AGENTS.get(random.nextInt(USER_AGENTS.size())));
                        request.setHeader("Accept", "application/json");

                        try (CloseableHttpResponse response = client.execute(request)) {
                            if (response.getCode() != 200) break;

                            HttpEntity entity = response.getEntity();
                            if (entity == null) break;

                            String jsonStr = EntityUtils.toString(entity, StandardCharsets.UTF_8);
                            JSONArray papers = JSON.parseArray(jsonStr);

                            if (papers == null || papers.isEmpty()) break;

                            for (int i = 0; i < papers.size(); i++) {
                                JSONObject paper = papers.getJSONObject(i);
                                Literature lit = new Literature();

                                lit.title = paper.getString("title");
                                lit.abstractText = paper.getString("description") != null ?
                                        paper.getString("description") : "";
                                lit.url = paper.getString("url");
                                lit.source = "Figshare";
                                lit.citations = 0;
                                lit.doi = paper.getString("doi");
                                lit.venue = "Figshare";

                                // 年份处理
                                String published = paper.getString("published_date");
                                lit.year = published != null && published.length() >= 4 ?
                                        Integer.parseInt(published.substring(0, 4)) : 2020;

                                // 作者处理
                                JSONArray authors = paper.getJSONArray("authors");
                                if (authors != null && !authors.isEmpty()) {
                                    StringBuilder authorStr = new StringBuilder();
                                    StringBuilder coAuthorStr = new StringBuilder();

                                    for (int j = 0; j < authors.size(); j++) {
                                        JSONObject author = authors.getJSONObject(j);
                                        String name = author.getString("full_name");
                                        if (name != null) {
                                            authorStr.append(name).append("; ");
                                            if (j > 0) coAuthorStr.append(name).append("; ");
                                        }
                                    }

                                    lit.authors = authorStr.toString().replaceAll("; $", "");
                                    lit.authorNetwork = coAuthorStr.toString().replaceAll("; $", "");
                                } else {
                                    lit.authors = "Unknown author(s)";
                                    lit.authorNetwork = "No co-authors available";
                                }

                                // 关键词处理
                                JSONArray keywords = paper.getJSONArray("tags");
                                StringBuilder keywordStr = new StringBuilder();
                                if (keywords != null && !keywords.isEmpty()) {
                                    for (int j = 0; j < keywords.size(); j++) {
                                        keywordStr.append(keywords.getString(j)).append(", ");
                                    }
                                }
                                lit.keywords = keywordStr.length() > 0
                                        ? keywordStr.toString().replaceAll(", $", "")
                                        : "No keywords available";
                                lit.authorAffiliations = extractAffiliationsFromAuthors(lit.authors, "Figshare");

                                literatures.add(lit);
                            }
                        }

                        page++;
                        TimeUnit.MILLISECONDS.sleep(BASE_INTERVAL + random.nextInt(300));
                    }
                }
            } catch (Exception e) {
                logger.error("Figshare抓取出错: {}", e.getMessage());
                throw new RuntimeException(e);
            }
            return literatures;
        });
    }

    /**
     * 7. PubMed数据源
     */
    private static List<Literature> fetchFromPubMed(String keyword, int needCount) {
        return fetchWithRetry(() -> {
            List<Literature> literatures = new ArrayList<>();
            try {
                String encodedKeyword = URLEncoder.encode(keyword, StandardCharsets.UTF_8);
                int retstart = 0;
                Random random = new Random();

                try (CloseableHttpClient client = HttpClients.createDefault()) {
                    // 第一步：获取文献ID列表
                    String searchUrl = String.format(PUBMED_API, encodedKeyword, needCount * 2, retstart);
                    HttpGet searchRequest = new HttpGet(searchUrl);
                    searchRequest.setHeader("User-Agent", USER_AGENTS.get(random.nextInt(USER_AGENTS.size())));

                    List<String> ids = new ArrayList<>();
                    try (CloseableHttpResponse searchResponse = client.execute(searchRequest)) {
                        if (searchResponse.getCode() != 200) return literatures;

                        HttpEntity entity = searchResponse.getEntity();
                        if (entity == null) return literatures;

                        String jsonStr = EntityUtils.toString(entity, StandardCharsets.UTF_8);
                        JSONObject json = JSON.parseObject(jsonStr);
                        JSONObject result = json.getJSONObject("esearchresult");
                        JSONArray idArray = result.getJSONArray("idlist");

                        if (idArray != null && !idArray.isEmpty()) {
                            for (int i = 0; i < idArray.size(); i++) {
                                ids.add(idArray.getString(i));
                            }
                        }
                    }

                    // 第二步：根据ID获取详情
                    if (ids.isEmpty()) return literatures;

                    // 分批获取详情（PubMed限制）
                    int batchSize = 50;
                    for (int batchStart = 0; batchStart < ids.size() && literatures.size() < needCount; batchStart += batchSize) {
                        int batchEnd = Math.min(batchStart + batchSize, ids.size());
                        List<String> batchIds = ids.subList(batchStart, batchEnd);

                        String idStr = String.join(",", batchIds);
                        String detailUrl = String.format(PUBMED_DETAIL_API, idStr);
                        HttpGet detailRequest = new HttpGet(detailUrl);
                        detailRequest.setHeader("User-Agent", USER_AGENTS.get(random.nextInt(USER_AGENTS.size())));

                        try (CloseableHttpResponse detailResponse = client.execute(detailRequest)) {
                            if (detailResponse.getCode() != 200) continue;

                            HttpEntity entity = detailResponse.getEntity();
                            if (entity == null) continue;

                            String jsonStr = EntityUtils.toString(entity, StandardCharsets.UTF_8);
                            JSONObject json = JSON.parseObject(jsonStr);
                            JSONObject result = json.getJSONObject("result");

                            for (String id : batchIds) {
                                if (!result.containsKey(id)) continue;

                                JSONObject paper = result.getJSONObject(id);
                                Literature lit = new Literature();

                                lit.title = paper.getString("title");
                                lit.abstractText = paper.getString("abstract") != null ?
                                        paper.getString("abstract") : "";
                                lit.url = "https://pubmed.ncbi.nlm.nih.gov/" + id + "/";
                                lit.source = "PubMed";
                                lit.citations = 0;
                                lit.doi = paper.getString("elocationid");
                                lit.venue = paper.getString("source");
                                lit.year = paper.getInteger("pubdate") != null ?
                                        paper.getInteger("pubdate") : 2020;

                                // 作者处理
                                JSONArray authors = paper.getJSONArray("authors");
                                if (authors != null && !authors.isEmpty()) {
                                    StringBuilder authorStr = new StringBuilder();
                                    StringBuilder coAuthorStr = new StringBuilder();

                                    for (int j = 0; j < authors.size(); j++) {
                                        JSONObject author = authors.getJSONObject(j);
                                        String name = author.getString("name");
                                        if (name != null) {
                                            authorStr.append(name).append("; ");
                                            if (j > 0) coAuthorStr.append(name).append("; ");
                                        }
                                    }

                                    lit.authors = authorStr.toString().replaceAll("; $", "");
                                    lit.authorNetwork = coAuthorStr.toString().replaceAll("; $", "");
                                } else {
                                    lit.authors = "Unknown author(s)";
                                    lit.authorNetwork = "No co-authors available";
                                }

                                lit.keywords = "medical AI, " + keyword;
                                lit.authorAffiliations = extractAffiliationsFromAuthors(lit.authors, "PubMed");

                                literatures.add(lit);
                                if (literatures.size() >= needCount) break;
                            }
                        }

                        TimeUnit.MILLISECONDS.sleep(BASE_INTERVAL);
                    }
                }
            } catch (Exception e) {
                logger.error("PubMed抓取出错: {}", e.getMessage());
                throw new RuntimeException(e);
            }
            return literatures;
        });
    }
}