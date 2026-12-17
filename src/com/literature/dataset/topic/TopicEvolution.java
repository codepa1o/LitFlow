package com.literature.dataset.topic;

import com.literature.dataset.Paper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.BufferedWriter;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.time.Year;
import java.util.*;
import java.util.stream.Collectors;

/**
 * 主题演化分析类 - 优化版
 * 功能：分析8大主题随时间的变化趋势，处理缺失年份数据
 */
public class TopicEvolution {
    private static final Logger logger = LoggerFactory.getLogger(TopicEvolution.class);

    private List<Paper> papers;
    private Map<Integer, Topic> topicMap;

    // 年份范围
    private int minYear;
    private int maxYear;
    private int currentYear;

    // 主题强度数据 [主题ID][年份] = 强度值
    private Map<Integer, Map<Integer, Double>> topicStrength;

    // 主题论文数量 [主题ID][年份] = 论文数
    private Map<Integer, Map<Integer, Integer>> topicPaperCount;

    // 主题论文比例 [主题ID][年份] = 论文比例
    private Map<Integer, Map<Integer, Double>> topicPaperRatio;

    // 主题引用量 [主题ID][年份] = 引用总数
    private Map<Integer, Map<Integer, Integer>> topicCitations;

    // 主题演化阶段
    private Map<Integer, List<EvolutionStage>> evolutionStages;

    // 统计数据
    private int totalValidPapers;
    private int totalInvalidYearPapers;

    // 是否进行平滑处理
    private boolean enableSmoothing = true;
    private int smoothingWindow = 2; // 2年平滑窗口

    public TopicEvolution(List<Paper> papers, Map<Integer, Topic> topicMap) {
        this.papers = papers;
        this.topicMap = topicMap;
        this.topicStrength = new HashMap<>();
        this.topicPaperCount = new HashMap<>();
        this.topicPaperRatio = new HashMap<>();
        this.topicCitations = new HashMap<>();
        this.evolutionStages = new HashMap<>();
        this.currentYear = Year.now().getValue();

        // 初始化主题映射（确保每个主题都有数据容器）
        for (Integer topicId : topicMap.keySet()) {
            topicStrength.put(topicId, new HashMap<>());
            topicPaperCount.put(topicId, new HashMap<>());
            topicPaperRatio.put(topicId, new HashMap<>());
            topicCitations.put(topicId, new HashMap<>());
        }

        // 清洗年份数据
        cleanYearData();

        // 计算年份范围
        calculateYearRange();

        logger.info("TopicEvolution初始化完成，有效论文: {}篇，主题数: {}个，年份范围: {}-{}",
                totalValidPapers, topicMap.size(), minYear, maxYear);
    }

    /**
     * 清洗年份数据
     */
    private void cleanYearData() {
        List<Paper> validPapers = new ArrayList<>();

        for (Paper paper : papers) {
            Integer year = paper.getYear();

            // 验证年份
            if (year == null || year < 1900 || year > currentYear) {
                totalInvalidYearPapers++;
                logger.debug("过滤异常年份论文: {} (年份: {})", paper.getTitle(), year);
                continue;
            }

            validPapers.add(paper);
        }

        this.papers = validPapers;
        this.totalValidPapers = validPapers.size();

        logger.info("年份数据清洗完成: 有效论文 {} 篇, 过滤异常年份论文 {} 篇",
                totalValidPapers, totalInvalidYearPapers);
    }

    /**
     * 计算年份范围
     */
    private void calculateYearRange() {
        if (papers.isEmpty()) {
            minYear = currentYear - 10;
            maxYear = currentYear;
            return;
        }

        minYear = papers.stream()
                .mapToInt(p -> p.getYear() != null ? p.getYear() : currentYear)
                .min()
                .orElse(currentYear - 10);

        maxYear = papers.stream()
                .mapToInt(p -> p.getYear() != null ? p.getYear() : currentYear)
                .max()
                .orElse(currentYear);

        // 确保最大年份不超过当前年份
        if (maxYear > currentYear) {
            maxYear = currentYear;
        }

        logger.info("年份范围: {} - {} (当前年份: {})", minYear, maxYear, currentYear);
    }

    /**
     * 计算主题强度 - 优化版，处理缺失年份
     * @param normalize 是否归一化
     * @param fillMissing 是否填充缺失年份（用0或插值）
     */
    public void calculateTopicStrength(boolean normalize, boolean fillMissing) {
        logger.info("开始计算8大主题强度...");

        if (papers.isEmpty()) {
            logger.warn("没有有效论文数据，跳过主题强度计算");
            return;
        }

        // 按年份统计主题强度
        for (int year = minYear; year <= maxYear; year++) {
            final int currentYear = year;

            // 获取该年份的论文
            List<Paper> yearPapers = papers.stream()
                    .filter(p -> p.getYear() != null && p.getYear() == currentYear)
                    .collect(Collectors.toList());

            int yearTotalPapers = yearPapers.size();

            // 计算每个主题在该年份的指标
            for (Integer topicId : topicMap.keySet()) {
                if (yearPapers.isEmpty()) {
                    // 没有论文的年份，强度为0
                    topicStrength.get(topicId).put(year, 0.0);
                    topicPaperCount.get(topicId).put(year, 0);
                    topicPaperRatio.get(topicId).put(year, 0.0);
                    topicCitations.get(topicId).put(year, 0);
                    continue;
                }

                // 计算主题论文数和引用数
                int paperCount = 0;
                int citationCount = 0;
                double probabilitySum = 0.0;

                for (Paper paper : yearPapers) {
                    if (paper.getTopicId() != null && paper.getTopicId() == topicId) {
                        paperCount++;
                        citationCount += paper.getCitations() != null ? paper.getCitations() : 0;

                        double[] distribution = paper.getTopicDistribution();
                        if (distribution != null && topicId < distribution.length) {
                            probabilitySum += distribution[topicId];
                        } else {
                            // 如果没有分布信息，默认概率为1.0
                            probabilitySum += 1.0;
                        }
                    }
                }

                // 论文数量
                topicPaperCount.get(topicId).put(year, paperCount);

                // 论文比例
                double ratio = yearTotalPapers > 0 ? (double) paperCount / yearTotalPapers : 0.0;
                topicPaperRatio.get(topicId).put(year, ratio);

                // 引用总数
                topicCitations.get(topicId).put(year, citationCount);

                // 平均概率
                double avgProbability = paperCount > 0 ? probabilitySum / paperCount : 0.0;

                // 综合强度 = 论文比例 * 平均概率
                double strength = ratio * avgProbability;

                topicStrength.get(topicId).put(year, strength);
            }
        }

        // 填充缺失年份（如果需要）
        if (fillMissing) {
            fillMissingYears();
        }

        // 平滑处理（可选）
        if (enableSmoothing) {
            smoothData();
        }

        // 可选：归一化处理
        if (normalize) {
            normalizeStrengths();
        }

        // 打印统计信息
        printStrengthStatistics();

        logger.info("8大主题强度计算完成，覆盖年份: {} - {}", minYear, maxYear);
    }

    /**
     * 填充缺失年份（确保每年都有数据）
     */
    private void fillMissingYears() {
        logger.info("开始填充缺失年份数据...");

        for (Integer topicId : topicMap.keySet()) {
            Map<Integer, Double> strengths = topicStrength.get(topicId);
            Map<Integer, Integer> counts = topicPaperCount.get(topicId);

            // 找出有数据的年份
            List<Integer> yearsWithData = new ArrayList<>(strengths.keySet());
            Collections.sort(yearsWithData);

            if (yearsWithData.isEmpty()) {
                // 如果完全没有数据，所有年份设为0
                for (int year = minYear; year <= maxYear; year++) {
                    strengths.put(year, 0.0);
                    counts.put(year, 0);
                }
                continue;
            }

            // 线性插值填充缺失年份
            for (int year = minYear; year <= maxYear; year++) {
                if (!strengths.containsKey(year)) {
                    // 找到前后的数据点进行插值
                    Integer prevYear = null;
                    Integer nextYear = null;

                    for (int y : yearsWithData) {
                        if (y < year) prevYear = y;
                        if (y > year && nextYear == null) nextYear = y;
                    }

                    if (prevYear != null && nextYear != null) {
                        // 前后都有数据，线性插值
                        double prevStrength = strengths.get(prevYear);
                        double nextStrength = strengths.get(nextYear);
                        double interpolated = prevStrength +
                                (nextStrength - prevStrength) * (year - prevYear) / (nextYear - prevYear);
                        strengths.put(year, interpolated);

                        // 论文数也插值（取整）
                        int prevCount = counts.get(prevYear);
                        int nextCount = counts.get(nextYear);
                        int interpolatedCount = (int) Math.round(prevCount +
                                (nextCount - prevCount) * (year - prevYear) / (nextYear - prevYear));
                        counts.put(year, interpolatedCount);

                        logger.debug("主题{} 年份{} 插值: {}-{} -> {}",
                                topicId, year, prevYear, nextYear, String.format("%.3f", interpolated));
                    } else if (prevYear != null) {
                        // 只有前向数据，用前向数据
                        strengths.put(year, strengths.get(prevYear));
                        counts.put(year, counts.get(prevYear));
                    } else if (nextYear != null) {
                        // 只有后向数据，用后向数据
                        strengths.put(year, strengths.get(nextYear));
                        counts.put(year, counts.get(nextYear));
                    } else {
                        // 没有数据，设为0
                        strengths.put(year, 0.0);
                        counts.put(year, 0);
                    }
                }
            }
        }

        logger.info("缺失年份填充完成");
    }

    /**
     * 平滑数据（移动平均）
     */
    private void smoothData() {
        logger.info("开始数据平滑处理，窗口大小: {}年", smoothingWindow);

        for (Integer topicId : topicMap.keySet()) {
            Map<Integer, Double> strengths = topicStrength.get(topicId);
            Map<Integer, Double> smoothed = new HashMap<>();

            for (int year = minYear; year <= maxYear; year++) {
                double sum = 0.0;
                int count = 0;

                // 计算移动平均
                for (int offset = -smoothingWindow; offset <= smoothingWindow; offset++) {
                    int targetYear = year + offset;
                    if (targetYear >= minYear && targetYear <= maxYear) {
                        Double value = strengths.get(targetYear);
                        if (value != null) {
                            sum += value;
                            count++;
                        }
                    }
                }

                smoothed.put(year, count > 0 ? sum / count : 0.0);
            }

            // 更新平滑后的数据
            topicStrength.put(topicId, smoothed);
        }

        logger.info("数据平滑处理完成");
    }

    /**
     * 归一化主题强度（按年份）
     */
    private void normalizeStrengths() {
        for (int year = minYear; year <= maxYear; year++) {
            double maxStrength = 0.0;

            // 找出该年份的最大强度
            for (Integer topicId : topicMap.keySet()) {
                Double strength = topicStrength.get(topicId).get(year);
                if (strength != null && strength > maxStrength) {
                    maxStrength = strength;
                }
            }

            // 归一化
            if (maxStrength > 0) {
                for (Integer topicId : topicMap.keySet()) {
                    Double strength = topicStrength.get(topicId).get(year);
                    if (strength != null) {
                        topicStrength.get(topicId).put(year, strength / maxStrength);
                    }
                }
            }
        }
    }

    /**
     * 打印强度统计信息
     */
    private void printStrengthStatistics() {
        logger.info("主题强度统计:");
        for (Integer topicId : topicMap.keySet()) {
            Map<Integer, Double> strengths = topicStrength.get(topicId);
            double avgStrength = strengths.values().stream()
                    .mapToDouble(Double::doubleValue).average().orElse(0.0);
            double maxStrength = strengths.values().stream()
                    .mapToDouble(Double::doubleValue).max().orElse(0.0);

            logger.info("  主题{}: 平均强度={}, 最大强度={}, 非零年份数={}",
                    topicId, String.format("%.4f", avgStrength), String.format("%.4f", maxStrength),
                    strengths.values().stream().filter(v -> v > 0).count());
        }
    }

    // ==================== Getter方法 ====================

    /**
     * 返回用于演化分析的论文列表（已清洗年份）
     */
    public List<Paper> getPapers() {
        return papers;
    }

    public Map<Integer, Map<Integer, Double>> getTopicStrength() {
        return topicStrength;
    }

    public Map<Integer, Map<Integer, Integer>> getTopicPaperCount() {
        return topicPaperCount;
    }

    public Map<Integer, Map<Integer, Double>> getTopicPaperRatio() {
        return topicPaperRatio;
    }

    public Map<Integer, Map<Integer, Integer>> getTopicCitations() {
        return topicCitations;
    }

    public int getMinYear() {
        return minYear;
    }

    public int getMaxYear() {
        return maxYear;
    }

    public int getCurrentYear() {
        return currentYear;
    }

    public int getTotalValidPapers() {
        return totalValidPapers;
    }

    /**
     * 分析主题演化阶段（按滑动窗口统计趋势）
     */
    public void analyzeEvolutionStages(int windowYears) {
        evolutionStages.clear();
        for (Integer topicId : topicMap.keySet()) {
            List<EvolutionStage> stages = new ArrayList<>();
            Map<Integer, Double> strengths = topicStrength.get(topicId);
            List<Integer> years = new ArrayList<>(strengths.keySet());
            Collections.sort(years);

            for (int i = 0; i + windowYears <= years.size(); i++) {
                int startYear = years.get(i);
                int endYear = years.get(i + windowYears - 1);
                double avgStrength = 0;
                for (int y = startYear; y <= endYear; y++) {
                    Double v = strengths.get(y);
                    if (v != null) avgStrength += v;
                }
                avgStrength /= windowYears;
                stages.add(new EvolutionStage(topicId, startYear, endYear, avgStrength));
            }
            evolutionStages.put(topicId, stages);
        }
        logger.info("演化阶段分析完成，窗口={}年", windowYears);
    }

    /**
     * 生成演化分析报告文本
     */
    public String generateEvolutionReport() {
        StringBuilder sb = new StringBuilder();
        sb.append("========== 8大主题演化分析报告 ==========\n");
        sb.append("年份范围: ").append(minYear).append(" - ").append(maxYear).append("\n");
        sb.append("有效论文数: ").append(totalValidPapers).append("\n\n");

        for (Integer topicId : topicMap.keySet()) {
            Topic topic = topicMap.get(topicId);
            String name = topic != null ? topic.getName() : "主题" + topicId;
            Map<Integer, Double> strengths = topicStrength.get(topicId);
            if (strengths == null) continue;
            double avg = strengths.values().stream().mapToDouble(Double::doubleValue).average().orElse(0);
            long nonZero = strengths.values().stream().filter(v -> v > 0).count();
            sb.append(String.format("主题%d [%s]: 平均强度=%.4f, 非零年份=%d\n", topicId, name, avg, nonZero));
        }
        return sb.toString();
    }

    /**
     * 导出演化数据到CSV
     * @param full true=导出完整指标，false=仅主题强度
     */
    public void exportEvolutionData(String path, boolean full) throws IOException {
        List<Integer> years = new ArrayList<>();
        for (int y = minYear; y <= maxYear; y++) years.add(y);
        Collections.sort(years);

        try (BufferedWriter w = Files.newBufferedWriter(Paths.get(path))) {
            if (full) {
                w.write("year,topic_id,topic_name,strength,paper_count,paper_ratio,citations\n");
                for (int year : years) {
                    for (Integer topicId : topicMap.keySet()) {
                        Topic topic = topicMap.get(topicId);
                        String name = topic != null ? topic.getName() : "主题" + topicId;
                        Double s = topicStrength.get(topicId).get(year);
                        Integer c = topicPaperCount.get(topicId).get(year);
                        Double r = topicPaperRatio.get(topicId).get(year);
                        Integer cit = topicCitations.get(topicId).get(year);
                        w.write(String.format("%d,%d,\"%s\",%.6f,%d,%.4f,%d\n",
                                year, topicId, name.replace("\"", "\"\""),
                                s != null ? s : 0, c != null ? c : 0,
                                r != null ? r : 0, cit != null ? cit : 0));
                    }
                }
            } else {
                w.write("year");
                List<Integer> ids = new ArrayList<>(topicMap.keySet());
                Collections.sort(ids);
                for (int tid : ids) w.write(",topic_" + tid);
                w.write("\n");
                for (int year : years) {
                    w.write(String.valueOf(year));
                    for (int tid : ids) {
                        Double s = topicStrength.get(tid).get(year);
                        w.write("," + (s != null ? String.format("%.6f", s) : "0"));
                    }
                    w.write("\n");
                }
            }
        }
        logger.info("演化数据已导出: {}", path);
    }

    /**
     * 导出演化阶段到CSV
     */
    public void exportEvolutionStages(String path) throws IOException {
        try (BufferedWriter w = Files.newBufferedWriter(Paths.get(path))) {
            w.write("topic_id,topic_name,start_year,end_year,avg_strength\n");
            for (Map.Entry<Integer, List<EvolutionStage>> e : evolutionStages.entrySet()) {
                Topic topic = topicMap.get(e.getKey());
                String name = topic != null ? topic.getName() : "主题" + e.getKey();
                for (EvolutionStage stage : e.getValue()) {
                    w.write(String.format("%d,\"%s\",%d,%d,%.6f\n",
                            stage.topicId, name.replace("\"", "\"\""),
                            stage.startYear, stage.endYear, stage.avgStrength));
                }
            }
        }
        logger.info("演化阶段已导出: {}", path);
    }

    /**
     * 演化阶段（内部类）
     */
    public static class EvolutionStage {
        public final int topicId;
        public final int startYear;
        public final int endYear;
        public final double avgStrength;

        public EvolutionStage(int topicId, int startYear, int endYear, double avgStrength) {
            this.topicId = topicId;
            this.startYear = startYear;
            this.endYear = endYear;
            this.avgStrength = avgStrength;
        }
    }
}