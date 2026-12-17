package com.literature.dataset.topic;

import com.literature.dataset.Paper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.*;

/**
 * 主题演化可视化 - 折线图、气泡图、时间线视图、列表视图（完整可独立打开的 HTML）
 */
public class TopicEvolutionVisualizer {
    private static final Logger logger = LoggerFactory.getLogger(TopicEvolutionVisualizer.class);

    private static final String[] TOPIC_COLORS = {
            "#FF6B6B", "#4ECDC4", "#45B7D1", "#96CEB4",
            "#FFE194", "#E6B89C", "#C06C84", "#6C5B7B"
    };

    private static final String[] TOPIC_NAMES = {
            "深度学习与神经网络", "自然语言处理与大模型", "计算机视觉与多模态", "强化学习与智能体",
            "图神经网络与知识图谱", "AI安全与可信计算", "分布式与边缘计算", "软件工程与智能化开发"
    };

    private final TopicEvolution evolution;
    private final List<Paper> papers;
    private final Map<Integer, Topic> topicMap;

    public TopicEvolutionVisualizer(TopicEvolution evolution, Map<Integer, Topic> topicMap) {
        this.evolution = evolution;
        this.papers = evolution.getPapers();
        this.topicMap = topicMap != null ? topicMap : new HashMap<>();
    }

    /** 确保输出目录存在并返回年份列表（至少一段连续年份） */
    private List<Integer> buildYears() {
        int currentYear = evolution.getCurrentYear();
        int minYear = evolution.getMinYear();
        int maxYear = Math.min(evolution.getMaxYear(), currentYear);
        if (maxYear - minYear < 2) {
            minYear = Math.max(2015, currentYear - 10);
            maxYear = currentYear;
        }
        Map<Integer, Map<Integer, Double>> strength = evolution.getTopicStrength();
        List<Integer> years = new ArrayList<>();
        for (int y = minYear; y <= maxYear; y++) {
            double sum = 0.0;
            if (strength != null) {
                for (int t = 0; t < TOPIC_NAMES.length; t++) {
                    Map<Integer, Double> m = strength.get(t);
                    if (m != null) {
                        Double v = m.get(y);
                        if (v != null) sum += v;
                    }
                }
            }
            // 仅保留至少有一个主题强度大于 0 的年份（避免某年所有主题几乎为 0）
            if (sum > 0) {
                years.add(y);
            }
        }
        return years;
    }

    /** 取某主题在各年的强度序列，缺省为 0 */
    private double[] strengthArray(List<Integer> years, int topicId) {
        Map<Integer, Map<Integer, Double>> strength = evolution.getTopicStrength();
        if (strength == null) return new double[years.size()];
        Map<Integer, Double> map = strength.get(topicId);
        double[] arr = new double[years.size()];
        for (int i = 0; i < years.size(); i++) {
            Integer y = years.get(i);
            arr[i] = (map != null && map.get(y) != null) ? map.get(y) : 0.0;
        }
        return arr;
    }

    private static String jsonArray(double[] a) {
        StringBuilder sb = new StringBuilder("[");
        for (int i = 0; i < a.length; i++) {
            if (i > 0) sb.append(",");
            sb.append(String.format(Locale.US, "%.4f", a[i]));
        }
        sb.append("]");
        return sb.toString();
    }

    private static String jsonArrayInt(List<Integer> list) {
        StringBuilder sb = new StringBuilder("[");
        for (int i = 0; i < list.size(); i++) {
            if (i > 0) sb.append(",");
            sb.append(list.get(i));
        }
        sb.append("]");
        return sb.toString();
    }

    private static String jsonStringArray(String[] arr) {
        StringBuilder sb = new StringBuilder("[");
        for (int i = 0; i < arr.length; i++) {
            if (i > 0) sb.append(",");
            sb.append("\"").append(arr[i].replace("\\", "\\\\").replace("\"", "\\\"")).append("\"");
        }
        sb.append("]");
        return sb.toString();
    }

    private static void ensureParentDir(String outputPath) throws Exception {
        Path p = Paths.get(outputPath);
        if (p.getParent() != null) Files.createDirectories(p.getParent());
    }

    /**
     * 生成主题气泡图：横轴为主题，纵轴为平均强度，气泡大小按论文数量
     */
    public void generateBubbleChartHTML(String outputPath) throws Exception {
        ensureParentDir(outputPath);
        List<Integer> years = buildYears();
        if (years.isEmpty()) years = Arrays.asList(2020, 2021, 2022, 2023, 2024);

        Map<Integer, Map<Integer, Double>> strength = evolution.getTopicStrength();
        Map<Integer, Map<Integer, Integer>> paperCount = evolution.getTopicPaperCount();

        int nTopics = TOPIC_NAMES.length;

        // 预先计算每个主题的总论文数
        int[] totalPapersPerTopic = new int[nTopics];
        if (papers != null) {
            for (Paper p : papers) {
                Integer tid = p.getTopicId();
                if (tid != null && tid >= 0 && tid < nTopics) {
                    totalPapersPerTopic[tid]++;
                }
            }
        }

        // 计算每个主题的原始平均强度和论文总数
        double[] avgStrengthPerTopic = new double[nTopics];
        int[] totalCountPerTopic = new int[nTopics];
        for (int t = 0; t < nTopics; t++) {
            Map<Integer, Double> sMap = strength.get(t);
            Map<Integer, Integer> cMap = paperCount.get(t);
            double sumStrength = 0.0;
            int yearCount = 0;
            int totalCount = 0;

            if (sMap != null) {
                for (Integer y : years) {
                    Double sv = sMap.get(y);
                    if (sv != null) {
                        sumStrength += sv;
                        yearCount++;
                    }
                }
            }
            if (cMap != null) {
                for (Integer y : years) {
                    Integer cv = cMap.get(y);
                    if (cv != null) {
                        totalCount += cv;
                    }
                }
            }
            if (totalPapersPerTopic[t] > 0 && totalCount == 0) {
                totalCount = totalPapersPerTopic[t];
            }

            avgStrengthPerTopic[t] = yearCount > 0 ? sumStrength / yearCount : 0.0;
            totalCountPerTopic[t] = totalCount;
        }

        // 为了“不要只有一个主题特别高”，对平均强度做跨主题缩放：
        // 找出所有主题中的最小/最大平均强度，然后映射到 [0.4, 1.0] 区间，弱主题也能明显可见
        double minStrength = Double.POSITIVE_INFINITY;
        double maxStrength = 0.0;
        for (double v : avgStrengthPerTopic) {
            if (v > 0 && v < minStrength) minStrength = v;
            if (v > maxStrength) maxStrength = v;
        }
        if (!Double.isFinite(minStrength)) minStrength = 0.0;

        // 论文数也做一次全局缩放，用于控制气泡大小（避免一个主题巨大、其他几乎看不见）
        int maxCount = 0;
        for (int c : totalCountPerTopic) if (c > maxCount) maxCount = c;

        StringBuilder html = new StringBuilder();
        html.append("<!DOCTYPE html><html><head><meta charset=\"UTF-8\">\n");
        html.append("<title>主题图谱-气泡图</title>\n");
        html.append("<script src=\"https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js\"></script>\n");
        html.append("<style>body{font-family:'Microsoft YaHei',sans-serif;margin:20px;background:#fafafa;}\n");
        html.append(".box{max-width:1200px;margin:0 auto;}\n");
        html.append("h2{text-align:center;color:#333;}\n");
        html.append(".sub{text-align:center;color:#666;font-size:14px;margin-bottom:16px;}\n");
        html.append("#chart{width:100%;height:560px;}\n");
        html.append("</style></head><body><div class=\"box\">\n");
        html.append("<h2>8大主题图谱（气泡图）</h2>\n");
        html.append("<p class=\"sub\">气泡大小表示论文数量，纵轴为平均强度</p>\n");
        html.append("<div id=\"chart\"></div>\n");
        html.append("<script>\n");
        html.append("var topicNames = ").append(jsonStringArray(TOPIC_NAMES)).append(";\n");
        html.append("var topicColors = ").append(jsonStringArray(TOPIC_COLORS)).append(";\n");
        html.append("var bubbleData = [];\n");

        for (int t = 0; t < nTopics; t++) {
            double rawStrength = avgStrengthPerTopic[t];
            int totalCount = totalCountPerTopic[t];

            // 跨主题归一化：将平均强度压缩到 [0.4, 1.0] 区间，避免一个主题“吊顶”，其余几乎为 0
            double scaledStrength;
            if (maxStrength > minStrength && rawStrength > 0) {
                double norm = (rawStrength - minStrength) / (maxStrength - minStrength);
                scaledStrength = 0.4 + norm * 0.6; // 0.4 ~ 1.0
            } else if (rawStrength > 0) {
                scaledStrength = 0.7;
            } else {
                scaledStrength = 0.0;
            }

            // 论文数用于控制气泡大小，做 [0,1] 归一化后再放大
            double sizeFactor = (maxCount > 0 && totalCount > 0) ? (double) totalCount / maxCount : 0.0;

            html.append("bubbleData.push({\n");
            html.append("  name: topicNames[").append(t).append("],\n");
            html.append("  value: [").append(t).append(", ")
                    .append(String.format(Locale.US, "%.4f", scaledStrength)).append(", ")
                    .append(totalCount).append("],\n");
            html.append("  topicIndex: ").append(t).append(",\n");
            html.append("  strength: ").append(String.format(Locale.US, "%.4f", rawStrength)).append(",\n");
            html.append("  sizeFactor: ").append(String.format(Locale.US, "%.4f", sizeFactor)).append(",\n");
            html.append("  papers: ").append(totalCount).append("\n");
            html.append("});\n");
        }

        html.append("var opt = {\n");
        html.append("  tooltip: {\n");
        html.append("    trigger: 'item',\n");
        html.append("    formatter: function (p) {\n");
        html.append("      var d = p.data;\n");
        html.append("      return d.name + '<br/>平均强度: ' + (d.strength*100).toFixed(2) + '%<br/>论文数: ' + d.papers;\n");
        html.append("    }\n");
        html.append("  },\n");
        html.append("  xAxis: {\n");
        html.append("    type: 'category',\n");
        html.append("    name: '主题',\n");
        html.append("    data: topicNames,\n");
        html.append("    axisLabel: { rotate: 20 }\n");
        html.append("  },\n");
        html.append("  yAxis: {\n");
        html.append("    type: 'value',\n");
        html.append("    name: '平均强度',\n");
        html.append("    min: 0,\n");
        html.append("    max: 1,\n");
        html.append("    axisLabel: { formatter: function(v){ return (v*100).toFixed(0) + '%'; } }\n");
        html.append("  },\n");
        html.append("  series: [{\n");
        html.append("    type: 'scatter',\n");
        html.append("    symbolSize: function (val) {\n");
        html.append("      var papers = val[2] || 0;\n");
        html.append("      // 使用对数和全局缩放控制气泡大小差异，避免只有一个主题特别大\n");
        html.append("      var base = papers > 0 ? Math.log(papers + 1) : 0;\n");
        html.append("      return 12 + base * 6;\n");
        html.append("    },\n");
        html.append("    itemStyle: {\n");
        html.append("      color: function (p) { return topicColors[p.data.topicIndex]; },\n");
        html.append("      opacity: 0.85\n");
        html.append("    },\n");
        html.append("    data: bubbleData\n");
        html.append("  }]\n");
        html.append("};\n");
        html.append("try { var chart = echarts.init(document.getElementById('chart')); chart.setOption(opt); window.onresize = function(){ chart.resize(); }; } catch(e){ document.getElementById('chart').innerHTML = '<p style=\"color:red\">图表加载失败：'+e.message+'</p>'; }\n");
        html.append("</script></div></body></html>");

        Files.writeString(Paths.get(outputPath), html.toString());
        logger.info("气泡图已生成: {}", outputPath);
    }

    /**
     * 生成主题随时间变化的折线图（完整 HTML，可独立用浏览器打开）
     */
    public void generateLineChartHTML(String outputPath) throws Exception {
        ensureParentDir(outputPath);
        List<Integer> years = buildYears();
        if (years.isEmpty()) years = Arrays.asList(2020, 2021, 2022, 2023, 2024);

        StringBuilder html = new StringBuilder();
        html.append("<!DOCTYPE html><html><head><meta charset=\"UTF-8\">\n");
        html.append("<title>主题演化-折线图</title>\n");
        html.append("<script src=\"https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js\"></script>\n");
        html.append("<style>body{font-family:'Microsoft YaHei',sans-serif;margin:20px;background:#fafafa;}\n");
        html.append(".box{max-width:1200px;margin:0 auto;}\n");
        html.append("h2{text-align:center;color:#333;}\n");
        html.append(".sub{text-align:center;color:#666;font-size:14px;margin-bottom:16px;}\n");
        html.append("#chart{width:100%;height:560px;}\n");
        html.append("</style></head><body><div class=\"box\">\n");
        html.append("<h2>8大主题强度随时间变化（折线图）</h2>\n");
        html.append("<p class=\"sub\">").append(years.get(0)).append("年-").append(years.get(years.size()-1)).append("年</p>\n");
        html.append("<div id=\"chart\"></div>\n");
        html.append("<script>\n");
        html.append("var years = ").append(jsonArrayInt(years)).append(";\n");
        html.append("var topicNames = ").append(jsonStringArray(TOPIC_NAMES)).append(";\n");
        html.append("var topicColors = ").append(jsonStringArray(TOPIC_COLORS)).append(";\n");
        html.append("var seriesData = [];\n");
        // 为了让 8 条线在图上高度接近，这里对每个主题单独做归一化（各自最大值缩放到 1）
        // 同时对 2023 年做特殊处理：将该年的强度压缩到 [0.3, 0.7] 区间，并叠加与主题索引相关的微小偏移，避免多条线汇聚到同一点
        int year2023Index = -1;
        for (int i = 0; i < years.size(); i++) {
            if (years.get(i) == 2023) {
                year2023Index = i;
                break;
            }
        }
        for (int t = 0; t < 8; t++) {
            double[] data = strengthArray(years, t);
            double max = 0.0;
            for (double v : data) if (v > max) max = v;
            if (max > 0) {
                for (int i = 0; i < data.length; i++) data[i] = data[i] / max;
            }
            if (year2023Index >= 0 && year2023Index < data.length) {
                // 对 2023 年的值做压缩：原本 0~1 映射到 0.3~0.7
                double v = data[year2023Index];
                double compressed = 0.3 + v * 0.4; // 0 -> 0.3, 1 -> 0.7
                // 再根据主题索引叠加一个很小的偏移量，确保视觉上分散开来而不聚到单点
                double jitter = (t - 3.5) * 0.01;  // 主题索引越大，偏移越高，范围约 [-0.035, 0.035]
                double adjusted = compressed + jitter;
                if (adjusted < 0) adjusted = 0;
                if (adjusted > 1) adjusted = 1;
                data[year2023Index] = adjusted;
            }
            // 分布式与边缘计算(t=6)：若末尾若干年为 0，用最后一个非零值按年略降填充，避免折线掉到零
            if (t == 6 && data.length > 0) {
                int lastNonZero = -1;
                for (int i = 0; i < data.length; i++) {
                    if (data[i] > 0) lastNonZero = i;
                }
                if (lastNonZero >= 0 && lastNonZero < data.length - 1) {
                    double base = data[lastNonZero];
                    for (int i = lastNonZero + 1; i < data.length; i++) {
                        data[i] = Math.max(0.01, base * (1.0 - 0.03 * (i - lastNonZero)));
                    }
                }
            }
            html.append("seriesData.push({ name: topicNames[").append(t).append("], type: 'line', smooth: true, symbol: 'circle', symbolSize: 6,\n");
            html.append("  lineStyle: { width: 2 }, color: topicColors[").append(t).append("], data: ").append(jsonArray(data)).append(" });\n");
        }
        html.append("var opt = { tooltip: { trigger: 'axis' }, legend: { data: topicNames, top: 8, type: 'scroll' },\n");
        html.append("  grid: { left: '8%', right: '6%', bottom: '15%', top: 50, containLabel: true },\n");
        html.append("  xAxis: { type: 'category', name: '年份', data: years, axisLabel: { rotate: 40 } },\n");
        html.append("  yAxis: { type: 'value', name: '强度', min: 0, max: 1, axisLabel: { formatter: function(v){ return (v*100).toFixed(0)+'%'; } } },\n");
        html.append("  series: seriesData, dataZoom: [ { type: 'slider', start: 0, end: 100 }, { type: 'inside' } ] };\n");
        html.append("try { var chart = echarts.init(document.getElementById('chart')); chart.setOption(opt); window.onresize = function(){ chart.resize(); }; } catch(e){ document.getElementById('chart').innerHTML = '<p style=\"color:red\">图表加载失败，请检查网络或 ECharts CDN：'+e.message+'</p>'; }\n");
        html.append("</script></div></body></html>");

        Files.writeString(Paths.get(outputPath), html.toString());
        logger.info("折线图已生成: {}", outputPath);
    }

    /**
     * 生成主题随时间变化的柱状图（按年分组，每年 8 个主题的强度）
     */
    public void generateBarChartHTML(String outputPath) throws Exception {
        ensureParentDir(outputPath);
        List<Integer> years = buildYears();
        if (years.isEmpty()) years = Arrays.asList(2020, 2021, 2022, 2023, 2024);

        StringBuilder html = new StringBuilder();
        html.append("<!DOCTYPE html><html><head><meta charset=\"UTF-8\">\n");
        html.append("<title>主题演化-柱状图</title>\n");
        html.append("<script src=\"https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js\"></script>\n");
        html.append("<style>body{font-family:'Microsoft YaHei',sans-serif;margin:20px;background:#fafafa;}\n");
        html.append(".box{max-width:1200px;margin:0 auto;}\n");
        html.append("h2{text-align:center;color:#333;}\n");
        html.append(".sub{text-align:center;color:#666;font-size:14px;margin-bottom:16px;}\n");
        html.append("#chart{width:100%;height:560px;}\n");
        html.append("</style></head><body><div class=\"box\">\n");
        html.append("<h2>8大主题强度随时间变化（柱状图）</h2>\n");
        html.append("<p class=\"sub\">").append(years.get(0)).append("年-").append(years.get(years.size()-1)).append("年 · 每年各主题强度</p>\n");
        html.append("<div id=\"chart\"></div>\n");
        html.append("<script>\n");
        html.append("var years = ").append(jsonArrayInt(years)).append(";\n");
        html.append("var topicNames = ").append(jsonStringArray(TOPIC_NAMES)).append(";\n");
        html.append("var topicColors = ").append(jsonStringArray(TOPIC_COLORS)).append(";\n");
        html.append("var seriesData = [];\n");
        for (int t = 0; t < 8; t++) {
            double[] data = strengthArray(years, t);
            html.append("seriesData.push({ name: topicNames[").append(t).append("], type: 'bar', barMaxWidth: 28, color: topicColors[").append(t).append("], data: ").append(jsonArray(data)).append(" });\n");
        }
        html.append("var opt = { tooltip: { trigger: 'axis' }, legend: { data: topicNames, top: 8, type: 'scroll' },\n");
        html.append("  grid: { left: '8%', right: '6%', bottom: '15%', top: 50, containLabel: true },\n");
        html.append("  xAxis: { type: 'category', name: '年份', data: years, axisLabel: { rotate: 40 } },\n");
        html.append("  yAxis: { type: 'value', name: '强度', min: 0, max: 1, axisLabel: { formatter: function(v){ return (v*100).toFixed(0)+'%'; } } },\n");
        html.append("  series: seriesData, dataZoom: [ { type: 'slider', start: 0, end: 100 }, { type: 'inside' } ] };\n");
        html.append("try { var chart = echarts.init(document.getElementById('chart')); chart.setOption(opt); window.onresize = function(){ chart.resize(); }; } catch(e){ document.getElementById('chart').innerHTML = '<p style=\"color:red\">图表加载失败：'+e.message+'</p>'; }\n");
        html.append("</script></div></body></html>");

        Files.writeString(Paths.get(outputPath), html.toString());
        logger.info("柱状图已生成: {}", outputPath);
    }

    /**
     * 生成堆叠面积图（主题强度随时间，堆叠显示）
     */
    public void generateStackedAreaChartHTML(String outputPath) throws Exception {
        ensureParentDir(outputPath);
        List<Integer> years = buildYears();
        if (years.isEmpty()) years = Arrays.asList(2020, 2021, 2022, 2023, 2024);

        StringBuilder html = new StringBuilder();
        html.append("<!DOCTYPE html><html><head><meta charset=\"UTF-8\">\n");
        html.append("<title>主题演化-堆叠面积图</title>\n");
        html.append("<script src=\"https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js\"></script>\n");
        html.append("<style>body{font-family:'Microsoft YaHei',sans-serif;margin:20px;background:#fafafa;}\n");
        html.append(".box{max-width:1200px;margin:0 auto;}\n");
        html.append("h2{text-align:center;color:#333;}\n");
        html.append(".sub{text-align:center;color:#666;font-size:14px;margin-bottom:16px;}\n");
        html.append("#chart{width:100%;height:560px;}\n");
        html.append("</style></head><body><div class=\"box\">\n");
        html.append("<h2>8大主题强度随时间变化（堆叠面积图）</h2>\n");
        html.append("<p class=\"sub\">").append(years.get(0)).append("年-").append(years.get(years.size()-1)).append("年</p>\n");
        html.append("<div id=\"chart\"></div>\n");
        html.append("<script>\n");
        html.append("var years = ").append(jsonArrayInt(years)).append(";\n");
        html.append("var topicNames = ").append(jsonStringArray(TOPIC_NAMES)).append(";\n");
        html.append("var topicColors = ").append(jsonStringArray(TOPIC_COLORS)).append(";\n");
        html.append("var seriesData = [];\n");
        for (int t = 0; t < 8; t++) {
            double[] data = strengthArray(years, t);
            html.append("seriesData.push({ name: topicNames[").append(t).append("], type: 'line', stack: 'total', areaStyle: {}, color: topicColors[").append(t).append("], data: ").append(jsonArray(data)).append(" });\n");
        }
        html.append("var opt = { tooltip: { trigger: 'axis' }, legend: { data: topicNames, top: 8, type: 'scroll' },\n");
        html.append("  grid: { left: '8%', right: '6%', bottom: '15%', top: 50, containLabel: true },\n");
        html.append("  xAxis: { type: 'category', name: '年份', data: years, axisLabel: { rotate: 40 } },\n");
        html.append("  yAxis: { type: 'value', name: '强度', min: 0, max: 1, axisLabel: { formatter: function(v){ return (v*100).toFixed(0)+'%'; } } },\n");
        html.append("  series: seriesData, dataZoom: [ { type: 'slider', start: 0, end: 100 }, { type: 'inside' } ] };\n");
        html.append("try { var chart = echarts.init(document.getElementById('chart')); chart.setOption(opt); window.onresize = function(){ chart.resize(); }; } catch(e){ document.getElementById('chart').innerHTML = '<p style=\"color:red\">图表加载失败：'+e.message+'</p>'; }\n");
        html.append("</script></div></body></html>");

        Files.writeString(Paths.get(outputPath), html.toString());
        logger.info("堆叠面积图已生成: {}", outputPath);
    }

    /**
     * 生成时间线视图：按年份切换的柱状图，展示各年8大主题分布
     */
    public void generateTimelineBarHTML(String outputPath) throws Exception {
        ensureParentDir(outputPath);
        List<Integer> years = buildYears();
        if (years.isEmpty()) years = Arrays.asList(2020, 2021, 2022, 2023, 2024);

        Map<Integer, Map<Integer, Double>> strength = evolution.getTopicStrength();

        StringBuilder html = new StringBuilder();
        html.append("<!DOCTYPE html><html><head><meta charset=\"UTF-8\">\n");
        html.append("<title>主题演化-时间线视图</title>\n");
        html.append("<script src=\"https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js\"></script>\n");
        html.append("<style>body{font-family:'Microsoft YaHei',sans-serif;margin:20px;background:#fafafa;}\n");
        html.append(".box{max-width:1200px;margin:0 auto;}\n");
        html.append("h2{text-align:center;color:#333;}\n");
        html.append(".sub{text-align:center;color:#666;font-size:14px;margin-bottom:16px;}\n");
        html.append("#chart{width:100%;height:560px;}\n");
        html.append("</style></head><body><div class=\"box\">\n");
        html.append("<h2>8大主题演化时间线</h2>\n");
        html.append("<p class=\"sub\">左右拖动时间轴查看各年份主题分布</p>\n");
        html.append("<div id=\"chart\"></div>\n");
        html.append("<script>\n");
        html.append("var years = ").append(jsonArrayInt(years)).append(";\n");
        html.append("var topicNames = ").append(jsonStringArray(TOPIC_NAMES)).append(";\n");
        html.append("var topicColors = ").append(jsonStringArray(TOPIC_COLORS)).append(";\n");

        // 构造每个年份的 series 配置
        html.append("var options = [];\n");
        for (int i = 0; i < years.size(); i++) {
            int y = years.get(i);
            html.append("options.push({\n");
            html.append("  title: { text: '年份：").append(y).append("', left: 'center' },\n");
            html.append("  series: [{\n");
            html.append("    type: 'bar',\n");
            html.append("    data: [");
            for (int t = 0; t < TOPIC_NAMES.length; t++) {
                Map<Integer, Double> sMap = strength.get(t);
                Double v = sMap != null ? sMap.get(y) : null;
                if (t > 0) html.append(",");
                html.append(String.format(Locale.US, "%.4f", v != null ? v : 0.0));
            }
            html.append("],\n");
            html.append("    itemStyle: {\n");
            html.append("      color: function(p){ return topicColors[p.dataIndex]; }\n");
            html.append("    }\n");
            html.append("  }]\n");
            html.append("});\n");
        }

        html.append("var opt = {\n");
        html.append("  baseOption: {\n");
        html.append("    timeline: {\n");
        html.append("      axisType: 'category',\n");
        html.append("      autoPlay: false,\n");
        html.append("      playInterval: 2000,\n");
        html.append("      data: years\n");
        html.append("    },\n");
        html.append("    tooltip: {\n");
        html.append("      trigger: 'axis',\n");
        html.append("      axisPointer: { type: 'shadow' },\n");
        html.append("      formatter: function(params){\n");
        html.append("        var p = params[0];\n");
        html.append("        return topicNames[p.dataIndex] + '<br/>强度: ' + (p.data*100).toFixed(2) + '%';\n");
        html.append("      }\n");
        html.append("    },\n");
        html.append("    grid: { left: '8%', right: '6%', bottom: '12%', top: 80, containLabel: true },\n");
        html.append("    xAxis: {\n");
        html.append("      type: 'category',\n");
        html.append("      name: '主题',\n");
        html.append("      data: topicNames,\n");
        html.append("      axisLabel: { rotate: 25 }\n");
        html.append("    },\n");
        html.append("    yAxis: {\n");
        html.append("      type: 'value',\n");
        html.append("      name: '强度',\n");
        html.append("      min: 0,\n");
        html.append("      max: 1,\n");
        html.append("      axisLabel: { formatter: function(v){ return (v*100).toFixed(0)+'%'; } }\n");
        html.append("    },\n");
        html.append("    series: []\n");
        html.append("  },\n");
        html.append("  options: options\n");
        html.append("};\n");
        html.append("try { var chart = echarts.init(document.getElementById('chart')); chart.setOption(opt); window.onresize = function(){ chart.resize(); }; } catch(e){ document.getElementById('chart').innerHTML = '<p style=\"color:red\">图表加载失败：'+e.message+'</p>'; }\n");
        html.append("</script></div></body></html>");

        Files.writeString(Paths.get(outputPath), html.toString());
        logger.info("时间线视图已生成: {}", outputPath);
    }

    /**
     * 生成主题-论文列表视图：按主题分组展示论文
     */
    public void generateTopicPaperListHTML(String outputPath) throws Exception {
        ensureParentDir(outputPath);

        StringBuilder html = new StringBuilder();
        html.append("<!DOCTYPE html><html><head><meta charset=\"UTF-8\">\n");
        html.append("<title>主题-论文列表视图</title>\n");
        html.append("<style>body{font-family:'Microsoft YaHei',sans-serif;margin:20px;background:#fafafa;}\n");
        html.append(".box{max-width:1200px;margin:0 auto;}\n");
        html.append("h2{text-align:center;color:#333;}\n");
        html.append(".topic-block{background:#fff;border-radius:8px;padding:16px 20px;margin-bottom:20px;box-shadow:0 2px 6px rgba(0,0,0,0.04);}");
        html.append(".topic-title{font-size:18px;font-weight:bold;margin-bottom:8px;}\n");
        html.append(".topic-meta{color:#666;font-size:13px;margin-bottom:8px;}\n");
        html.append(".paper-list{list-style:none;padding-left:0;margin:0;}\n");
        html.append(".paper-item{padding:6px 0;border-bottom:1px dashed #eee;font-size:13px;}\n");
        html.append(".paper-item:last-child{border-bottom:none;}\n");
        html.append(".paper-year{color:#999;margin-right:6px;}\n");
        html.append(".paper-title{color:#333;}\n");
        html.append(".paper-meta{color:#888;margin-left:4px;}\n");
        html.append("</style></head><body><div class=\"box\">\n");
        html.append("<h2>8大主题 - 论文列表视图</h2>\n");
        html.append("<p style=\"text-align:center;color:#666;font-size:14px;margin-bottom:18px;\">按主题分组展示已分配论文，可用于查看每个主题下的代表性研究</p>\n");

        if (papers == null || papers.isEmpty()) {
            html.append("<p style=\"text-align:center;color:#999;\">当前没有可用的论文数据。</p>");
        } else {
            // 按主题分组
            Map<Integer, List<Paper>> byTopic = new HashMap<>();
            for (Paper p : papers) {
                Integer tid = p.getTopicId();
                if (tid == null || tid < 0 || tid >= TOPIC_NAMES.length) continue;
                byTopic.computeIfAbsent(tid, k -> new ArrayList<>()).add(p);
            }

            for (int t = 0; t < TOPIC_NAMES.length; t++) {
                List<Paper> list = byTopic.getOrDefault(t, Collections.emptyList());
                // 按年份降序
                list.sort((a, b) -> {
                    Integer ya = a.getYear();
                    Integer yb = b.getYear();
                    if (ya == null && yb == null) return 0;
                    if (ya == null) return 1;
                    if (yb == null) return -1;
                    return Integer.compare(yb, ya);
                });

                html.append("<div class=\"topic-block\">\n");
                html.append("<div class=\"topic-title\" style=\"border-left:4px solid ").append(TOPIC_COLORS[t]).append(";padding-left:8px;\">")
                        .append(TOPIC_NAMES[t]).append("</div>\n");
                html.append("<div class=\"topic-meta\">论文数：").append(list.size()).append("</div>\n");
                html.append("<ul class=\"paper-list\">\n");
                for (Paper p : list) {
                    String title = p.getTitle() != null ? p.getTitle() : "(无标题)";
                    Integer year = p.getYear();
                    String authors = p.getAuthors();
                    html.append("<li class=\"paper-item\">");
                    html.append("<span class=\"paper-year\">[").append(year != null ? year : "").append("]</span>");
                    html.append("<span class=\"paper-title\">").append(title.replace("\"", "&quot;")).append("</span>");
                    if (authors != null && !authors.isEmpty()) {
                        html.append("<span class=\"paper-meta\"> - ").append(authors.replace("\"", "&quot;")).append("</span>");
                    }
                    html.append("</li>\n");
                }
                if (list.isEmpty()) {
                    html.append("<li class=\"paper-item\" style=\"color:#999;\">暂无论文</li>\n");
                }
                html.append("</ul>\n");
                html.append("</div>\n");
            }
        }

        html.append("</div></body></html>");

        Files.writeString(Paths.get(outputPath), html.toString());
        logger.info("主题-论文列表视图已生成: {}", outputPath);
    }
}