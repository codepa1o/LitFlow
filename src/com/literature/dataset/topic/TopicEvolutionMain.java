package com.literature.dataset.topic;

import com.literature.dataset.Paper;
import com.literature.dataset.PaperDatasetLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.*;

/**
 * 主题演化分析主程序
 * 从 JSON 论文数据集读取真实数据，生成8大主题演化图表
 */
public class TopicEvolutionMain {
    private static final Logger logger = LoggerFactory.getLogger(TopicEvolutionMain.class);

    // 使用原始数据集，由 Java 内部进行按主题均衡抽样
    private static final String ORIGINAL_PAPERS_JSON_PATH = "data/datasets/papers_dataset.json";

    // 每个主题在每个年份最多使用的论文数（防止某一主题在某几年极端占优）
    private static final int MAX_PAPERS_PER_TOPIC_PER_YEAR = 20;

    public static void main(String[] args) {
        try {
            System.out.println("=".repeat(80));
            System.out.println("8大主题演化分析系统启动");
            System.out.println("=".repeat(80));

            // 1. 从 JSON 加载论文数据（使用原始数据集）
            System.out.println("\n【步骤1】加载 JSON 论文数据...");
            String pathToUse = ORIGINAL_PAPERS_JSON_PATH;
            List<Paper> papers = PaperDatasetLoader.load(pathToUse);
            if (papers.isEmpty()) {
                System.err.println("错误：没有加载到任何论文数据");
                return;
            }
            System.out.println("✅ 成功加载 " + papers.size() + " 篇论文");

            // 2. 运行主题建模
            System.out.println("\n【步骤2】运行主题建模...");
            TopicExtractor extractor = new TopicExtractor(papers);
            extractor.setNumTopics(8);
            extractor.setNumIterations(1000);
            extractor.setTopWordsPerTopic(15);
            extractor.setWeights(2.0, 1.0, 3.0);

            extractor.runTopicModeling();

            Map<Integer, Topic> topics = extractor.getTopicMap();
            papers = extractor.getPapersWithTopics();

            // 基于 TopicExtractor 的分配结果，对论文按「主题-年份」做有限下采样：
            // 真实分布保留，但限制某一主题在某一年占比过高
            System.out.println("\n【步骤2.1】按 主题×年份 做有限均衡抽样，用于演化分析...");
            papers = balancePapersByTopicAndYear(papers, MAX_PAPERS_PER_TOPIC_PER_YEAR);

            System.out.println("✅ 主题建模完成，生成 " + topics.size() + " 个主题");

            // 3. 主题演化分析
            System.out.println("\n【步骤3】主题演化分析...");
            TopicEvolution evolution = new TopicEvolution(papers, topics);

            // 计算主题强度（填充缺失年份，不归一化以便查看原始数据）
            evolution.calculateTopicStrength(false, true);

            // 输出统计信息
            System.out.println("\n📊 主题强度统计：");
            for (int topicId = 0; topicId < 8; topicId++) {
                Topic topic = topics.get(topicId);
                Map<Integer, Double> strengths = evolution.getTopicStrength().get(topicId);

                double avgStrength = strengths.values().stream()
                        .mapToDouble(Double::doubleValue).average().orElse(0.0);
                long nonZeroYears = strengths.values().stream()
                        .filter(v -> v > 0).count();

                System.out.printf("  主题%d [%s]: 平均强度=%.4f, 非零年份=%d/%d\n",
                        topicId, topic != null ? topic.getName() : "未知",
                        avgStrength, nonZeroYears, strengths.size());
            }

            // 4. 生成可视化图表（仅折线图、气泡图、时间线、列表视图，不再生成柱状图和堆叠面积图）
            System.out.println("\n【步骤4】生成可视化图表...");

            // 创建输出目录
            Files.createDirectories(Paths.get("data/evolution"));

            TopicEvolutionVisualizer visualizer = new TopicEvolutionVisualizer(evolution, topics);

            // 生成折线图
            visualizer.generateLineChartHTML("data/evolution/line_chart_8topics.html");
            System.out.println("  ✅ 折线图生成完成");

            // 生成主题气泡图
            visualizer.generateBubbleChartHTML("data/evolution/bubble_chart_topics.html");
            System.out.println("  ✅ 主题气泡图生成完成");

            // 生成时间线视图
            visualizer.generateTimelineBarHTML("data/evolution/timeline_topics.html");
            System.out.println("  ✅ 主题时间线视图生成完成");

            // 生成主题-论文列表视图
            visualizer.generateTopicPaperListHTML("data/evolution/topic_paper_list.html");
            System.out.println("  ✅ 主题-论文列表视图生成完成");

            // 5. 导出数据
            System.out.println("\n【步骤5】导出演化数据...");

            // 导出完整数据
            evolution.exportEvolutionData("data/evolution/topic_evolution_complete.csv", true);
            System.out.println("  ✅ 完整数据导出完成");

            // 导出简化数据
            evolution.exportEvolutionData("data/evolution/topic_evolution.csv", false);
            System.out.println("  ✅ 简化数据导出完成");

            // 6. 生成报告
            System.out.println("\n" + "=".repeat(80));
            System.out.println("8大主题演化分析完成！");
            System.out.println("=".repeat(80));

            System.out.println("\n📁 生成文件位置：");
            System.out.println("   data/evolution/line_chart_8topics.html   （折线图）");
            System.out.println("   data/evolution/bubble_chart_topics.html  （主题气泡图）");
            System.out.println("   data/evolution/timeline_topics.html      （时间线视图）");
            System.out.println("   data/evolution/topic_paper_list.html     （主题-论文列表视图）");
            System.out.println("   data/evolution/topic_evolution.csv");
            System.out.println("   data/evolution/topic_evolution_complete.csv");

            System.out.println("\n请用浏览器直接打开上述 HTML 文件查看主题随时间变化曲线");

        } catch (Exception e) {
            logger.error("运行失败: {}", e.getMessage(), e);
            System.err.println("\n❌ 运行失败：" + e.getMessage());
            e.printStackTrace();
        }
    }

    /**
     * 按「主题 × 年份」对论文做有限下采样：
     * - 真实分布：不人为补足缺少的主题/年份，只在极端多的地方做裁剪
     * - 若某主题在某一年论文数超过 maxPerTopicPerYear，则按时间顺序均匀抽样
     * - 其它情况全部保留
     */
    private static List<Paper> balancePapersByTopicAndYear(List<Paper> papers, int maxPerTopicPerYear) {
        // topicId -> (year -> papers)
        Map<Integer, Map<Integer, List<Paper>>> byTopicYear = new HashMap<>();
        for (Paper p : papers) {
            Integer tid = p.getTopicId();
            Integer year = p.getYear();
            if (tid == null || tid < 0 || tid >= 8 || year == null) continue;
            byTopicYear
                    .computeIfAbsent(tid, k -> new HashMap<>())
                    .computeIfAbsent(year, k -> new ArrayList<>())
                    .add(p);
        }

        List<Paper> balanced = new ArrayList<>();
        for (int topicId = 0; topicId < 8; topicId++) {
            Map<Integer, List<Paper>> byYear = byTopicYear.get(topicId);
            if (byYear == null || byYear.isEmpty()) continue;

            for (Map.Entry<Integer, List<Paper>> e : byYear.entrySet()) {
                int year = e.getKey();
                List<Paper> list = e.getValue();
                list.sort(Comparator.comparing(p -> p.getYear() != null ? p.getYear() : 0));

                int nTotal = list.size();
                if (nTotal <= maxPerTopicPerYear) {
                    balanced.addAll(list);
                    System.out.printf("  主题%d [%s] 年份%d: 原始 %d 篇，全部保留%n",
                            topicId,
                            topicSafeName(topicId),
                            year,
                            nTotal);
                } else {
                    double step = (double) nTotal / maxPerTopicPerYear;
                    List<Paper> selected = new ArrayList<>(maxPerTopicPerYear);
                    for (int i = 0; i < maxPerTopicPerYear; i++) {
                        int idx = (int) Math.floor(i * step);
                        if (idx >= nTotal) idx = nTotal - 1;
                        selected.add(list.get(idx));
                    }
                    balanced.addAll(selected);
                    System.out.printf("  主题%d [%s] 年份%d: 原始 %d 篇，选取 %d 篇%n",
                            topicId,
                            topicSafeName(topicId),
                            year,
                            nTotal,
                            selected.size());
                }
            }
        }
        System.out.println("  总计用于演化分析的论文数: " + balanced.size());
        return balanced;
    }

    private static String topicSafeName(int topicId) {
        if (topicId < 0 || topicId >= Paper.TOPIC_NAMES.length) return "未知主题";
        return Paper.TOPIC_NAMES[topicId];
    }
}