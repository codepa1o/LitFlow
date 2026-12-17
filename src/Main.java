/**
 * 《语诣集》文献知识图谱与分析项目 — 默认入口占位说明。
 * <p>
 * IDE 常把本类当作「一键运行」的入口；本项目真正的可执行主线在下列类中，
 * 请按毕业设计/演示需求选用对应 {@code main}：
 * </p>
 * <ul>
 *     <li><b>离线构建图谱</b>：{@link com.literature.dataset.KnowledgeGraphBuilder#main(String[])}
 *         — 读取 {@code data/datasets/papers_dataset.json}（或兼容 CSV），主题建模（LDA）、
 *         生成句向量（GloVe 平均池化）、导入 Neo4j、导出统计 JSON 等整条流水线。</li>
 *     <li><b>主题演化与时间序列 CSV</b>：{@link com.literature.dataset.topic.TopicEvolutionMain#main(String[])}
 *         — 对论文再做「主题×年份」均衡抽样，计算主题强度，写出 {@code data/evolution/topic_evolution.csv}
 *         等，供前端折线图。</li>
 *     <li><b>HTTP 检索与综述 API</b>：{@link com.literature.web.SearchServer#main(String[])}
 *         — JDK 内置 {@code HttpServer}，提供关键词 Neo4j 检索、语义检索、主题上下文、
 *         综述草稿（可选 LLM）及主题演化 JSON。</li>
 *     <li><b>多源文献抓取（生成原始 CSV）</b>：{@link com.literature.dataset.MultiSourceDatasetBuilder#main(String[])}
 *         — 从 arXiv、OpenAlex、CrossRef 等拉取元数据，去重、过滤后写出论文数据集 CSV
 *         （与后续 JSON 管线配合使用）。</li>
 *     <li><b>主题提取演示 / 工具</b>：{@link com.literature.dataset.topic.TopicExtractionDemo}、
 *         {@link com.literature.dataset.util.CSVRepairTool}。</li>
 * </ul>
 * <p>
 * 数据模型核心为 {@link com.literature.dataset.Paper}；统一加载入口见
 * {@link com.literature.dataset.PaperDatasetLoader#load(String)}。
 * </p>
 */
public class Main {

    /**
     * 若希望从这里启动，可把下面一行改成实际入口，例如：
     * {@code com.literature.web.SearchServer.main(args);}<br>
     * 当前仅打印指引，避免与 IDE 模板循环打印混淆。
     */
    public static void main(String[] args) {
        System.out.println("请运行具体业务入口类，参见 src/Main.java 顶部 JavaDoc 列表。");
        System.out.println("常用：KnowledgeGraphBuilder、SearchServer、TopicEvolutionMain、MultiSourceDatasetBuilder。");
    }
}
