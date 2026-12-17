package com.literature.dataset.topic;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.*;

/**
 * 主题命名增强器
 * 功能：基于关键词和领域知识库生成更有意义的主题名称
 */
public class TopicNamingEnhancer {
    private static final Logger logger = LoggerFactory.getLogger(TopicNamingEnhancer.class);

    // 8大主题领域术语库（中文）- 与MultiSourceDatasetBuilder完全一致
    private static final Map<String, List<String>> DOMAIN_TERMS_ZH = new LinkedHashMap<>();

    // 8大主题领域术语库（英文）
    private static final Map<String, List<String>> DOMAIN_TERMS_EN = new LinkedHashMap<>();

    // 主题命名模板
    private static final List<String> NAMING_TEMPLATES = Arrays.asList(
            "%s研究",
            "%s相关技术",
            "%s理论与应用",
            "基于%s的方法",
            "%s在%s中的应用",
            "%s与%s融合",
            "%s前沿进展",
            "%s综述"
    );

    // 8大主题名称数组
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

    // 停用词表（英文）
    private static final Set<String> STOP_WORDS_EN = new HashSet<>(Arrays.asList(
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

    // 停用词表（中文）
    private static final Set<String> STOP_WORDS_ZH = new HashSet<>(Arrays.asList(
            "的", "了", "是", "我", "你", "他", "我们", "你们", "他们", "这个", "那个",
            "在", "有", "就", "不", "和", "也", "都", "研究", "方法", "提出", "基于",
            "通过", "利用", "本文", "一种", "进行", "分析", "实现", "应用", "结果",
            "表明", "发现", "具有", "可以", "问题", "任务", "模型", "数据", "算法"
    ));

    static {
        // 初始化8大中文术语库
        DOMAIN_TERMS_ZH.put("深度学习与神经网络", Arrays.asList(
                "深度学习", "神经网络", "卷积神经网络", "循环神经网络", "LSTM",
                "transformer", "注意力机制", "反向传播", "自编码器", "GAN",
                "deep learning", "neural network", "cnn", "rnn", "attention"
        ));

        DOMAIN_TERMS_ZH.put("自然语言处理与大模型", Arrays.asList(
                "自然语言处理", "大语言模型", "BERT", "GPT", "语言模型",
                "文本理解", "机器翻译", "问答系统", "情感分析", "预训练",
                "nlp", "llm", "language model", "fine-tuning", "prompt"
        ));

        DOMAIN_TERMS_ZH.put("计算机视觉与多模态", Arrays.asList(
                "计算机视觉", "目标检测", "图像分割", "多模态", "视觉transformer",
                "图像分类", "视频理解", "三维视觉", "图像生成", "跨模态",
                "computer vision", "object detection", "segmentation", "multimodal", "vit"
        ));

        DOMAIN_TERMS_ZH.put("强化学习与智能体", Arrays.asList(
                "强化学习", "Q学习", "策略梯度", "多智能体", "深度强化学习",
                "模仿学习", "自主智能体", "决策制定", "奖励机制", "探索利用",
                "reinforcement learning", "rl", "multi-agent", "drl", "policy gradient"
        ));

        DOMAIN_TERMS_ZH.put("图神经网络与知识图谱", Arrays.asList(
                "图神经网络", "知识图谱", "图嵌入", "链接预测", "节点分类",
                "图卷积网络", "图注意力网络", "知识表示", "推理", "关系抽取",
                "gnn", "knowledge graph", "graph embedding", "gcn", "gat"
        ));

        DOMAIN_TERMS_ZH.put("AI安全与可信计算", Arrays.asList(
                "对抗攻击", "鲁棒性", "隐私保护", "差分隐私", "可解释AI",
                "公平性", "算法偏见", "后门攻击", "可信AI", "AI安全",
                "adversarial", "privacy", "explainable", "fairness", "trustworthy"
        ));

        DOMAIN_TERMS_ZH.put("分布式与边缘计算", Arrays.asList(
                "分布式计算", "边缘计算", "云计算", "联邦学习", "分布式训练",
                "边缘AI", "端侧推理", "可扩展性", "负载均衡", "分布式系统",
                "distributed", "edge computing", "federated learning", "scalability"
        ));

        DOMAIN_TERMS_ZH.put("软件工程与智能化开发", Arrays.asList(
                "软件工程", "代码生成", "程序合成", "自动化测试", "缺陷检测",
                "代码审查", "重构", "DevOps", "静态分析", "智能开发",
                "code generation", "software engineering", "program synthesis", "devops"
        ));

        // 初始化英文术语库（作为备选）
        DOMAIN_TERMS_EN.put("Deep Learning", Arrays.asList(
                "deep learning", "neural network", "cnn", "rnn", "lstm", "transformer"
        ));

        DOMAIN_TERMS_EN.put("NLP & LLM", Arrays.asList(
                "nlp", "large language model", "llm", "bert", "gpt", "transformer"
        ));

        DOMAIN_TERMS_EN.put("Computer Vision", Arrays.asList(
                "computer vision", "object detection", "segmentation", "multimodal", "vit"
        ));

        DOMAIN_TERMS_EN.put("Reinforcement Learning", Arrays.asList(
                "reinforcement learning", "rl", "multi-agent", "drl", "policy gradient"
        ));

        DOMAIN_TERMS_EN.put("Graph Neural Networks", Arrays.asList(
                "gnn", "knowledge graph", "graph embedding", "gcn", "gat"
        ));

        DOMAIN_TERMS_EN.put("AI Security", Arrays.asList(
                "adversarial", "robustness", "privacy", "explainable", "fairness"
        ));

        DOMAIN_TERMS_EN.put("Distributed Computing", Arrays.asList(
                "distributed", "edge computing", "federated learning", "scalability"
        ));

        DOMAIN_TERMS_EN.put("Software Engineering", Arrays.asList(
                "software engineering", "code generation", "program synthesis", "devops"
        ));
    }

    /**
     * 获取8大主题列表
     */
    public static List<String> getPredefinedTopics() {
        return Arrays.asList(PREDEFINED_TOPIC_NAMES);
    }

    /**
     * 检查主题名称是否已经是预定义主题
     */
    public static boolean isPredefinedTopic(String topicName) {
        for (String predefined : PREDEFINED_TOPIC_NAMES) {
            if (predefined.equals(topicName)) {
                return true;
            }
        }
        return false;
    }

    /**
     * 增强主题命名（主方法）- 优先使用预定义主题
     * @param topic 主题对象
     * @param keywords 关键词列表
     * @return 增强后的主题名称
     */
    public static String enhanceTopicName(Topic topic, List<String> keywords) {
        // 如果已经有预定义主题名称，直接返回
        if (topic.getName() != null && isPredefinedTopic(topic.getName())) {
            return topic.getName();
        }

        if (keywords == null || keywords.isEmpty()) {
            return "主题" + topic.getId();
        }

        // 1. 尝试匹配8大主题领域术语
        String domainMatch = matchDomainTerm(keywords);
        if (domainMatch != null) {
            return domainMatch;
        }

        // 2. 尝试构建复合名称
        String compoundName = buildCompoundName(keywords);
        if (compoundName != null) {
            return compoundName;
        }

        // 3. 尝试从代表论文标题中提取主题
        String fromPapers = extractFromPaperTitles(topic);
        if (fromPapers != null) {
            return fromPapers;
        }

        // 4. 使用默认命名
        return generateDefaultName(keywords);
    }

    /**
     * 匹配8大主题领域术语
     */
    private static String matchDomainTerm(List<String> keywords) {
        String allKeywords = String.join(" ", keywords).toLowerCase();

        // 先匹配中文术语库
        for (Map.Entry<String, List<String>> entry : DOMAIN_TERMS_ZH.entrySet()) {
            int matchCount = 0;
            for (String term : entry.getValue()) {
                if (allKeywords.contains(term.toLowerCase())) {
                    matchCount++;
                }
            }
            // 如果匹配到至少2个术语，认为匹配成功
            if (matchCount >= 2) {
                return entry.getKey();
            }
        }

        // 再匹配英文术语库
        for (Map.Entry<String, List<String>> entry : DOMAIN_TERMS_EN.entrySet()) {
            int matchCount = 0;
            for (String term : entry.getValue()) {
                if (allKeywords.contains(term.toLowerCase())) {
                    matchCount++;
                }
            }
            if (matchCount >= 2) {
                return entry.getKey();
            }
        }

        return null;
    }

    /**
     * 构建复合名称
     */
    private static String buildCompoundName(List<String> keywords) {
        if (keywords.size() < 2) {
            return null;
        }

        String first = keywords.get(0);
        String second = keywords.get(1);

        // 判断词性
        boolean firstIsTech = isTechniqueTerm(first);
        boolean secondIsTech = isTechniqueTerm(second);
        boolean secondIsApp = isApplicationTerm(second);

        if (firstIsTech && secondIsTech) {
            return first + "与" + second + "融合研究";
        } else if (firstIsTech && secondIsApp) {
            return first + "在" + second + "中的应用";
        } else if (firstIsTech) {
            return first + "相关技术研究";
        } else {
            return first + "研究";
        }
    }

    /**
     * 从代表论文标题中提取主题名称
     */
    private static String extractFromPaperTitles(Topic topic) {
        if (topic.getRankedPapers() == null || topic.getRankedPapers().isEmpty()) {
            return null;
        }

        // 收集代表论文标题中的共同关键词
        Map<String, Integer> titleWordCount = new HashMap<>();
        int numPapers = Math.min(3, topic.getRankedPapers().size());

        for (Topic.RepresentativePaper paper : topic.getRankedPapers().subList(0, numPapers)) {
            String title = paper.getTitle().toLowerCase();
            // 按空白符和标点分割
            String[] words = title.split("[\\s+\\p{Punct}]+");
            for (String word : words) {
                word = word.trim();
                if (word.length() > 2) {
                    // 检查是否是停用词
                    boolean isStopWord = STOP_WORDS_EN.contains(word) || STOP_WORDS_ZH.contains(word);
                    if (!isStopWord) {
                        titleWordCount.put(word, titleWordCount.getOrDefault(word, 0) + 1);
                    }
                }
            }
        }

        // 找出出现频率最高的词
        if (!titleWordCount.isEmpty()) {
            String commonWord = titleWordCount.entrySet().stream()
                    .max((a, b) -> Integer.compare(a.getValue(), b.getValue()))
                    .map(Map.Entry::getKey)
                    .orElse(null);

            if (commonWord != null) {
                return commonWord + "相关研究";
            }
        }

        return null;
    }

    /**
     * 生成默认名称
     */
    private static String generateDefaultName(List<String> keywords) {
        if (keywords.isEmpty()) {
            return "未命名主题";
        }

        String first = keywords.get(0);
        String second = keywords.size() > 1 ? keywords.get(1) : null;

        if (second != null) {
            // 随机选择一个模板
            int templateIdx = new Random().nextInt(NAMING_TEMPLATES.size());
            String template = NAMING_TEMPLATES.get(templateIdx);

            if (template.contains("%s与%s")) {
                return String.format(template, first, second);
            } else {
                return String.format(template, first);
            }
        } else {
            return first + "研究";
        }
    }

    /**
     * 判断是否为技术术语
     */
    private static boolean isTechniqueTerm(String word) {
        String[] techniqueIndicators = {
                "网络", "模型", "算法", "学习", "神经网络", "卷积", "注意力",
                "transformer", "bert", "cnn", "rnn", "lstm", "gan", "vae",
                "框架", "方法", "技术", "机制", "network", "model", "algorithm",
                "learning", "neural", "convolution", "attention"
        };

        String lowerWord = word.toLowerCase();
        for (String indicator : techniqueIndicators) {
            if (lowerWord.contains(indicator)) {
                return true;
            }
        }
        return false;
    }

    /**
     * 判断是否为应用领域术语
     */
    private static boolean isApplicationTerm(String word) {
        String[] appIndicators = {
                "识别", "检测", "分类", "预测", "分割", "生成", "翻译",
                "问答", "推荐", "诊断", "分析", "挖掘", "检索", "理解",
                "recognition", "detection", "classification", "prediction",
                "segmentation", "generation", "translation", "recommendation",
                "diagnosis", "analysis", "mining", "retrieval", "understanding"
        };

        String lowerWord = word.toLowerCase();
        for (String indicator : appIndicators) {
            if (lowerWord.contains(indicator)) {
                return true;
            }
        }
        return false;
    }

    /**
     * 生成主题详细描述（包含标题和摘要）
     * @param topic 主题对象
     * @return 格式化的主题描述
     */
    public static String generateTopicDescription(Topic topic) {
        StringBuilder desc = new StringBuilder();

        desc.append("╔══════════════════════════════════════════════════════════════════════╗\n");
        desc.append(String.format("║ 主题 %d: %s\n", topic.getId(), topic.getTitle()));
        desc.append("╠══════════════════════════════════════════════════════════════════════╣\n");

        // 主题名称
        desc.append("║ 主题名称: ").append(topic.getName()).append("\n");

        // 代表短语
        desc.append("║ 代表短语: ").append(topic.getRepresentativePhrase()).append("\n");

        // 核心关键词（带权重）
        desc.append("║ 核心关键词:\n");
        String[] weightedKeywords = topic.getKeywordsWithWeights().split(", ");
        for (int i = 0; i < Math.min(5, weightedKeywords.length); i++) {
            desc.append("║   ").append(weightedKeywords[i]).append("\n");
        }

        // 主题下的论文标题列表
        if (topic.getTopicTitles() != null && !topic.getTopicTitles().isEmpty()) {
            desc.append("║ 主题论文标题（前5篇）:\n");
            int titleCount = 0;
            for (String title : topic.getTopicTitles()) {
                if (titleCount++ >= 5) break;
                desc.append("║   ").append(titleCount).append(". 《").append(title).append("》\n");
            }
        }

        // 代表论文（包含摘要）
        if (topic.getRankedPapers() != null && !topic.getRankedPapers().isEmpty()) {
            desc.append("║ 代表论文（按相关性排序）:\n");
            int rank = 1;
            int numPapers = Math.min(3, topic.getRankedPapers().size());
            for (Topic.RepresentativePaper paper : topic.getRankedPapers().subList(0, numPapers)) {
                desc.append(String.format("║   %d. 《%s》 (得分: %.3f, %d年)\n",
                        rank++, paper.getTitle(), paper.getScore(), paper.getYear()));

                // 添加论文关键词
                if (paper.getKeywords() != null && !paper.getKeywords().isEmpty()) {
                    List<String> paperKeywords = paper.getKeywords().size() > 3 ?
                            paper.getKeywords().subList(0, 3) : paper.getKeywords();
                    desc.append("║      关键词: ").append(String.join("、", paperKeywords)).append("\n");
                }

                // 添加论文摘要预览
                if (paper.getAbstractText() != null && !paper.getAbstractText().isEmpty()) {
                    String abstractPreview = paper.getAbstractText().length() > 80
                            ? paper.getAbstractText().substring(0, 80) + "..."
                            : paper.getAbstractText();
                    desc.append("║      摘要: ").append(abstractPreview).append("\n");
                }
            }
        }

        // 统计信息
        desc.append(String.format("║ 平均年份: %.1f年\n", topic.getAvgYear()));
        desc.append(String.format("║ 论文数量: %d篇\n", topic.getRankedPapers() != null ?
                topic.getRankedPapers().size() : 0));

        // 完整摘要
        if (topic.getSummary() != null && !topic.getSummary().isEmpty()) {
            desc.append("╠══════════════════════════════════════════════════════════════════════╣\n");
            desc.append("║ 主题摘要:\n");
            String[] summaryLines = topic.getSummary().split("\n");
            for (String line : summaryLines) {
                desc.append("║ ").append(line).append("\n");
            }
        }

        desc.append("╚══════════════════════════════════════════════════════════════════════╝");

        return desc.toString();
    }

    /**
     * 生成简短主题摘要（用于列表显示）- 包含标题
     */
    public static String generateTopicSummary(Topic topic) {
        return String.format("[%d] %s - %s (%s) - %d篇论文",
                topic.getId(),
                topic.getTitle() != null ? topic.getTitle() : "未命名主题",
                topic.getName() != null ? topic.getName() : "未知主题",
                topic.getRepresentativePhrase() != null ? topic.getRepresentativePhrase() : "无代表短语",
                topic.getRankedPapers() != null ? topic.getRankedPapers().size() : 0
        );
    }

    /**
     * 获取主题对应的预定义关键词
     */
    public static List<String> getPredefinedKeywordsForTopic(String topicName) {
        return DOMAIN_TERMS_ZH.getOrDefault(topicName, new ArrayList<>());
    }
}