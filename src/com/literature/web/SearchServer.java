package com.literature.web;

import org.neo4j.driver.*;

import com.literature.dataset.context.TopicContextResult;
import com.literature.dataset.context.TopicContextService;
import com.literature.dataset.Paper;
import com.literature.dataset.embedding.SemanticSearchService;
import com.literature.dataset.embedding.SentenceEmbedding;
import com.literature.dataset.survey.SurveyDraftResult;
import com.literature.dataset.survey.SurveyDraftService;
import com.literature.dataset.survey.LlmChatClient;
import com.sun.net.httpserver.Headers;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpHandler;
import com.sun.net.httpserver.HttpServer;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.*;
import java.util.Locale;

/**
 * 极简 Web 查询服务
 *
 * 功能：
 * - 提供 /api/search?keyword=xxx 接口（Neo4j 关键词）
 * - 提供 /api/semantic-search?q=自然语言&k=10 接口（GloVe 句向量 + 余弦相似度）
 * - 提供 /api/context?topic=xxx&k=8 接口（从本地论文 JSON 筛选代表论文并聚合摘要生成上下文）
 * - 提供 /api/survey-draft?topic=xxx&k=8 接口（提示词模板 + 可选 OpenAI 兼容 LLM 生成分主题综述草稿）
 * - 提供 /api/topic-evolution 接口（读取 {@code data/evolution/topic_evolution.csv}，返回各年度主题强度折线图用 JSON）
 * - 按关键词在 Neo4j 中查找相关 Topic 与 Paper
 * - 返回 JSON：{ topics: [ { topicId, topicName, papers: [ {title, year, venue} ] } ] }
 *
 * 依赖：
 * - 仅使用 JDK 自带 HttpServer 与已有的 neo4j-java-driver
 *
 * 启动方式（示例）：
 *   public static void main(String[] args) throws IOException {
 *       SearchServer server = new SearchServer(8080, "bolt://localhost:7687", "neo4j", "your_password");
 *       server.start();
 *   }
 *
 * 浏览器访问：启动后打开 {@code http://localhost:端口/} 或 {@code /search.html} 即检索页（不再仅返回纯文本提示）。
 * 可选：将 {@code echarts.min.js} 放入 classpath 根（如 {@code src/main/resources/echarts.min.js}），由 {@code GET /echarts.min.js} 提供，首页可离线加载图表。
 */
public class SearchServer {

    private static final String DEFAULT_PAPERS_JSON = "data/datasets/papers_dataset.json";
    private static final String DEFAULT_VECTORS = "data/processed/paper_vectors.ser";
    private static final String DEFAULT_TOPIC_EVOLUTION_CSV = "data/evolution/topic_evolution.csv";

    /** 与 {@link com.literature.dataset.graph.Neo4jImporter} 中主题顺序、配色一致（topic_0 … topic_7） */
    private static final String[] TOPIC_EVOLUTION_NAMES = {
            "深度学习与神经网络",
            "自然语言处理与大模型",
            "计算机视觉与多模态",
            "强化学习与智能体",
            "图神经网络与知识图谱",
            "AI安全与可信计算",
            "分布式与边缘计算",
            "软件工程与智能化开发"
    };

    private static final String[] TOPIC_EVOLUTION_COLORS = {
            "#FF6B6B",
            "#4ECDC4",
            "#45B7D1",
            "#96CEB4",
            "#FFE194",
            "#E6B89C",
            "#C06C84",
            "#6C5B7B"
    };

    private final int port;
    private final Driver driver;
    private final TopicContextService topicContextService;
    private final SemanticSearchService semanticSearch;
    private final SurveyDraftService surveyDraftService;

    public SearchServer(int port, String uri, String user, String password) {
        this(port, uri, user, password, DEFAULT_PAPERS_JSON, DEFAULT_VECTORS);
    }

    public SearchServer(int port, String uri, String user, String password, String papersDatasetPath, String vectorsSer) {
        this.port = port;
        this.driver = GraphDatabase.driver(uri, AuthTokens.basic(user, password));
        this.topicContextService = new TopicContextService(papersDatasetPath);
        this.semanticSearch = SemanticSearchService.tryLoad(papersDatasetPath, vectorsSer);
        LlmChatClient llmChatClient = new LlmChatClient();
        this.surveyDraftService = new SurveyDraftService(topicContextService, llmChatClient);
        if (!semanticSearch.isReady()) {
            System.err.println("[SearchServer] 语义检索未就绪: " + semanticSearch.getErrorMessage());
        } else {
            System.out.println("[SearchServer] 语义检索已加载 (GloVe: " + semanticSearch.hasGloveVectors() + ")");
        }
    }

    public void start() throws IOException {
        HttpServer server = HttpServer.create(new InetSocketAddress(port), 0);

        byte[] indexHtml = loadSearchHtmlOrFallback();

        server.createContext("/api/search", new SearchHandler(driver));
        server.createContext("/api/semantic-search", new SemanticSearchHandler(semanticSearch));
        server.createContext("/api/context", new TopicContextHandler(topicContextService));
        server.createContext("/api/survey-draft", new SurveyDraftHandler(surveyDraftService));
        server.createContext("/api/topic-evolution", new TopicEvolutionHandler());
        server.createContext("/echarts.min.js", new ClasspathAssetHandler("/echarts.min.js", "application/javascript; charset=UTF-8"));
        server.createContext("/", new IndexHtmlHandler(indexHtml));

        server.setExecutor(null);
        server.start();

        System.out.println("SearchServer 已启动: http://localhost:" + port + "/  （检索页）");
        System.out.println("  关键词: GET /api/search?keyword=...");
        System.out.println("  语义:   GET /api/semantic-search?q=...&k=10");
        System.out.println("  主题演化: GET /api/topic-evolution  （CSV → JSON，供首页折线图）");
        System.out.println("  ECharts:  GET /echarts.min.js  （可选：放入 classpath 资源根后离线加载图表）");
        System.out.println("  综述:   GET /api/survey-draft?topic=...&k=8  （需 OPENAI_API_KEY 调用 LLM；未配置则返回提示词草稿）");
    }

    /** 解析相对于进程工作目录或 {@code user.dir} 的数据文件路径 */
    private static Path resolveOptionalDataFile(String relative) {
        Path p = Paths.get(relative);
        if (Files.isRegularFile(p)) {
            return p.toAbsolutePath().normalize();
        }
        p = Paths.get(System.getProperty("user.dir", "."), relative);
        if (Files.isRegularFile(p)) {
            return p.toAbsolutePath().normalize();
        }
        return null;
    }

    private static String formatEvolutionDouble(double v) {
        if (Double.isNaN(v) || Double.isInfinite(v)) {
            return "0";
        }
        return String.format(Locale.US, "%.6f", v).replaceAll("0+$", "").replaceAll("\\.$", "");
    }

    /**
     * 读取 {@code topic_evolution.csv}（year, topic_0, …）并生成前端可用的 JSON。
     */
    private static String topicEvolutionCsvToJson(Path csvPath) throws IOException {
        List<String> raw = Files.readAllLines(csvPath, StandardCharsets.UTF_8);
        List<String> lines = new ArrayList<>();
        for (String ln : raw) {
            if (ln != null && !ln.isBlank()) {
                lines.add(ln);
            }
        }
        String src = escapeJson(csvPath.toString());
        if (lines.isEmpty()) {
            return "{\"years\":[],\"series\":[],\"sourcePath\":\"" + src + "\"}";
        }
        String[] headers = lines.get(0).replace("\uFEFF", "").trim().split(",", -1);
        int yearCol = -1;
        List<int[]> topicMeta = new ArrayList<>();
        for (int i = 0; i < headers.length; i++) {
            String c = headers[i].trim();
            if ("year".equalsIgnoreCase(c)) {
                yearCol = i;
            } else if (c.matches("(?i)topic_\\d+")) {
                int topicId = Integer.parseInt(c.replaceFirst("(?i)topic_", ""));
                topicMeta.add(new int[]{topicId, i});
            }
        }
        topicMeta.sort(Comparator.comparingInt(a -> a[0]));
        if (yearCol < 0 || topicMeta.isEmpty()) {
            throw new IOException("CSV 表头需包含 year 与 topic_0 等列: " + csvPath);
        }

        List<Integer> years = new ArrayList<>();
        List<List<Double>> valuesByTopic = new ArrayList<>();
        for (int i = 0; i < topicMeta.size(); i++) {
            valuesByTopic.add(new ArrayList<>());
        }
        for (int li = 1; li < lines.size(); li++) {
            String[] parts = lines.get(li).split(",", -1);
            if (parts.length <= yearCol) {
                continue;
            }
            int year = Integer.parseInt(parts[yearCol].trim());
            years.add(year);
            for (int t = 0; t < topicMeta.size(); t++) {
                int col = topicMeta.get(t)[1];
                double v = 0.0;
                if (col < parts.length) {
                    String cell = parts[col].trim();
                    if (!cell.isEmpty()) {
                        v = Double.parseDouble(cell);
                    }
                }
                valuesByTopic.get(t).add(v);
            }
        }

        StringBuilder sb = new StringBuilder();
        sb.append("{\"years\":[");
        for (int i = 0; i < years.size(); i++) {
            if (i > 0) {
                sb.append(",");
            }
            sb.append(years.get(i));
        }
        sb.append("],\"series\":[");
        for (int t = 0; t < topicMeta.size(); t++) {
            if (t > 0) {
                sb.append(",");
            }
            int topicId = topicMeta.get(t)[0];
            String name = topicId >= 0 && topicId < TOPIC_EVOLUTION_NAMES.length
                    ? TOPIC_EVOLUTION_NAMES[topicId]
                    : ("主题 " + topicId);
            String color = topicId >= 0 && topicId < TOPIC_EVOLUTION_COLORS.length
                    ? TOPIC_EVOLUTION_COLORS[topicId]
                    : "#888888";
            sb.append("{\"topicId\":").append(topicId);
            sb.append(",\"name\":\"").append(escapeJson(name)).append("\"");
            sb.append(",\"color\":\"").append(color).append("\"");
            sb.append(",\"values\":[");
            List<Double> vals = valuesByTopic.get(t);
            for (int i = 0; i < vals.size(); i++) {
                if (i > 0) {
                    sb.append(",");
                }
                sb.append(formatEvolutionDouble(vals.get(i)));
            }
            sb.append("]}");
        }
        sb.append("],\"sourcePath\":\"").append(src).append("\"}");
        return sb.toString();
    }

    /** 优先项目根目录 search.html，其次 classpath /search.html（如 src/main/resources） */
    private static byte[] loadSearchHtmlOrFallback() {
        try {
            Path[] candidates = new Path[]{
                    Paths.get("search.html"),
                    Paths.get(System.getProperty("user.dir", "."), "search.html")
            };
            for (Path p : candidates) {
                if (Files.isRegularFile(p)) {
                    byte[] bytes = Files.readAllBytes(p);
                    System.out.println("[SearchServer] 首页 HTML: " + p.toAbsolutePath());
                    return bytes;
                }
            }
            try (InputStream in = SearchServer.class.getResourceAsStream("/search.html")) {
                if (in != null) {
                    byte[] bytes = in.readAllBytes();
                    System.out.println("[SearchServer] 首页 HTML: classpath /search.html");
                    return bytes;
                }
            }
        } catch (IOException e) {
            System.err.println("[SearchServer] 读取 search.html 失败: " + e.getMessage());
        }
        System.err.println("[SearchServer] 未找到 search.html，使用内置简易页");
        return fallbackIndexHtml().getBytes(StandardCharsets.UTF_8);
    }

    private static String fallbackIndexHtml() {
        return "<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"UTF-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
                + "<title>SearchServer</title><style>body{font-family:sans-serif;max-width:640px;margin:40px auto;padding:0 16px;line-height:1.6;color:#333}</style></head><body>"
                + "<h1>SearchServer 已运行</h1>"
                + "<p>未在磁盘或 classpath 找到 <code>search.html</code>。请将项目根目录下的 <code>search.html</code> 放在启动工作目录，或加入 <code>src/main/resources/search.html</code> 后重新编译。</p>"
                + "<p>也可直接调用 JSON 接口，例如：</p><ul>"
                + "<li><a href=\"/api/search?keyword=%E6%B7%B1%E5%BA%A6%E5%AD%A6%E4%B9%A0\">/api/search?keyword=深度学习</a></li>"
                + "<li><a href=\"/api/semantic-search?q=GNN&k=5\">/api/semantic-search?q=GNN&amp;k=5</a></li>"
                + "<li><a href=\"/api/context?topic=%E8%87%AA%E7%84%B6%E8%AF%AD%E8%A8%80%E5%A4%84%E7%90%86&k=8\">/api/context?topic=自然语言处理&amp;k=8</a></li>"
                + "</ul></body></html>";
    }

    private static class SearchHandler implements HttpHandler {
        private final Driver driver;

        SearchHandler(Driver driver) {
            this.driver = driver;
        }

        @Override
        public void handle(HttpExchange exchange) throws IOException {
            // 允许跨域，方便直接用本地 HTML 访问
            Headers headers = exchange.getResponseHeaders();
            headers.add("Access-Control-Allow-Origin", "*");
            headers.add("Access-Control-Allow-Methods", "GET, OPTIONS");
            headers.add("Access-Control-Allow-Headers", "Content-Type");

            if ("OPTIONS".equalsIgnoreCase(exchange.getRequestMethod())) {
                exchange.sendResponseHeaders(204, -1);
                return;
            }

            if (!"GET".equalsIgnoreCase(exchange.getRequestMethod())) {
                writeJson(exchange, 405, "{\"error\":\"Method not allowed\"}");
                return;
            }

            URI uri = exchange.getRequestURI();
            String query = uri.getRawQuery();
            String keyword = "";
            if (query != null) {
                for (String part : query.split("&")) {
                    String[] kv = part.split("=", 2);
                    if (kv.length == 2 && "keyword".equalsIgnoreCase(decode(kv[0]))) {
                        keyword = decode(kv[1]).trim();
                        break;
                    }
                }
            }

            if (keyword.isEmpty()) {
                writeJson(exchange, 200, "{\"topics\":[]}");
                return;
            }

            String json;
            try {
                json = searchTopics(keyword);
            } catch (Exception e) {
                e.printStackTrace();
                json = "{\"error\":\"" + escapeJson(e.getMessage()) + "\"}";
                writeJson(exchange, 500, json);
                return;
            }

            writeJson(exchange, 200, json);
        }

        private String searchTopics(String keyword) {
            // 主题顺序：Topic.hotness、Topic.influence（构建见 Neo4jImporter#createTopicEvolutionGraph）
            // 主题内论文顺序：BELONGS_TO.probability、引用数、年份（同边属性来自主题建模分布）
            // Paper.venue 可能已 REMOVE，coalesce 占位
            String cypher =
                    "MATCH (p:Paper)-[r:BELONGS_TO]->(t:Topic) "
                    + "WHERE toLower(t.name) CONTAINS toLower($kw) "
                    + "   OR toLower(p.title) CONTAINS toLower($kw) "
                    + "WITH t, p, r "
                    + "ORDER BY t.id, coalesce(r.probability, 0.0) DESC, coalesce(p.citations, 0) DESC, "
                    + "         coalesce(p.year, 0) DESC, toLower(p.title) "
                    + "WITH t, collect({"
                    + "  title: p.title, "
                    + "  year: p.year, "
                    + "  venue: coalesce(p.venue, ''), "
                    + "  membershipStrength: coalesce(r.probability, 0.0) "
                    + "})[0..20] AS papers "
                    + "RETURN t.id AS topicId, "
                    + "       t.name AS topicName, "
                    + "       coalesce(t.hotness, 0.0) AS topicHotness, "
                    + "       coalesce(t.influence, 0.0) AS topicInfluence, "
                    + "       papers "
                    + "ORDER BY coalesce(t.hotness, 0.0) DESC, coalesce(t.influence, 0.0) DESC, t.id ASC "
                    + "LIMIT 20";

            try (Session session = driver.session()) {
                return session.executeRead(tx -> {
                    List<Map<String, Object>> topics = new ArrayList<>();
                    Result r = tx.run(cypher, Values.parameters("kw", keyword));
                    while (r.hasNext()) {
                        org.neo4j.driver.Record rec = r.next();
                        Map<String, Object> t = new LinkedHashMap<>();
                        Value idVal = rec.get("topicId");
                        t.put("topicId", idVal.isNull() ? -1 : (int) idVal.asLong());
                        Value nameVal = rec.get("topicName");
                        t.put("topicName", nameVal.isNull() ? "" : nameVal.asString());
                        Value hotVal = rec.get("topicHotness");
                        t.put("topicHotness", hotVal.isNull() ? 0.0 : hotVal.asDouble());
                        Value infVal = rec.get("topicInfluence");
                        t.put("topicInfluence", infVal.isNull() ? 0.0 : infVal.asDouble());
                        List<Map<String, Object>> paperMaps = rec.get("papers").asList(Value::asMap);
                        List<Map<String, Object>> papers = new ArrayList<>();
                        for (Map<String, Object> pm : paperMaps) {
                            Map<String, Object> p = new LinkedHashMap<>();
                            p.put("title", String.valueOf(pm.getOrDefault("title", "")));
                            Object y = pm.get("year");
                            if (y instanceof Number) {
                                p.put("year", ((Number) y).intValue());
                            } else {
                                p.put("year", null);
                            }
                            Object vn = pm.get("venue");
                            p.put("venue", vn == null ? "" : String.valueOf(vn));
                            Object ms = pm.get("membershipStrength");
                            if (ms instanceof Number) {
                                p.put("membershipStrength", ((Number) ms).doubleValue());
                            } else {
                                p.put("membershipStrength", 0.0);
                            }
                            papers.add(p);
                        }
                        t.put("papers", papers);
                        topics.add(t);
                    }
                    return toJson(topics);
                });
            }
        }

        private static String toJson(List<Map<String, Object>> topics) {
            StringBuilder sb = new StringBuilder();
            sb.append("{\"topics\":[");
            for (int i = 0; i < topics.size(); i++) {
                if (i > 0) sb.append(",");
                Map<String, Object> t = topics.get(i);
                sb.append("{\"topicId\":").append(t.get("topicId"));
                sb.append(",\"topicName\":\"").append(escapeJson(String.valueOf(t.get("topicName")))).append("\"");
                Object th = t.get("topicHotness");
                sb.append(",\"topicHotness\":").append(th instanceof Number ? formatJsonDouble(((Number) th).doubleValue()) : "0");
                Object ti = t.get("topicInfluence");
                sb.append(",\"topicInfluence\":").append(ti instanceof Number ? formatJsonDouble(((Number) ti).doubleValue()) : "0");
                sb.append(",\"papers\":[");
                @SuppressWarnings("unchecked")
                List<Map<String, Object>> papers = (List<Map<String, Object>>) t.get("papers");
                for (int j = 0; j < papers.size(); j++) {
                    if (j > 0) sb.append(",");
                    Map<String, Object> p = papers.get(j);
                    sb.append("{\"title\":\"").append(escapeJson(String.valueOf(p.get("title")))).append("\"");
                    Object year = p.get("year");
                    sb.append(",\"year\":").append(year == null ? "null" : year.toString());
                    sb.append(",\"venue\":\"").append(escapeJson(String.valueOf(p.get("venue")))).append("\"");
                    Object ms = p.get("membershipStrength");
                    sb.append(",\"membershipStrength\":").append(ms instanceof Number ? formatJsonDouble(((Number) ms).doubleValue()) : "0");
                    sb.append("}");
                }
                sb.append("]}");
            }
            sb.append("]}");
            return sb.toString();
        }

        private static void writeJson(HttpExchange exchange, int status, String body) throws IOException {
            byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().set("Content-Type", "application/json; charset=UTF-8");
            exchange.sendResponseHeaders(status, bytes.length);
            try (OutputStream os = exchange.getResponseBody()) {
                os.write(bytes);
            }
        }

        private static String decode(String s) {
            try {
                return java.net.URLDecoder.decode(s, StandardCharsets.UTF_8.name());
            } catch (Exception e) {
                return s;
            }
        }

        private static String escapeJson(String s) {
            if (s == null) return "";
            return s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n").replace("\r", "\\r");
        }

        /** JSON 数字：避免科学计数法，保留最多 6 位小数 */
        private static String formatJsonDouble(double v) {
            if (Double.isNaN(v) || Double.isInfinite(v)) {
                return "0";
            }
            return String.format(Locale.US, "%.6f", v).replaceAll("0+$", "").replaceAll("\\.$", "");
        }
    }

    /**
     * 自然语言语义检索：GloVe 平均池化句向量 + 与论文向量的余弦相似度
     */
    private static class SemanticSearchHandler implements HttpHandler {
        private final SemanticSearchService semanticSearch;

        SemanticSearchHandler(SemanticSearchService semanticSearch) {
            this.semanticSearch = semanticSearch;
        }

        @Override
        public void handle(HttpExchange exchange) throws IOException {
            Headers headers = exchange.getResponseHeaders();
            headers.add("Access-Control-Allow-Origin", "*");
            headers.add("Access-Control-Allow-Methods", "GET, OPTIONS");
            headers.add("Access-Control-Allow-Headers", "Content-Type");

            if ("OPTIONS".equalsIgnoreCase(exchange.getRequestMethod())) {
                exchange.sendResponseHeaders(204, -1);
                return;
            }

            if (!"GET".equalsIgnoreCase(exchange.getRequestMethod())) {
                writeJson(exchange, 405, "{\"error\":\"Method not allowed\"}");
                return;
            }

            if (!semanticSearch.isReady()) {
                String err = semanticSearch.getErrorMessage() != null ? semanticSearch.getErrorMessage() : "unknown";
                writeJson(exchange, 503, "{\"error\":\"" + escapeJson(err) + "\"}");
                return;
            }

            Map<String, String> params = parseQueryParams(exchange.getRequestURI());
            String q = params.getOrDefault("q", "").trim();
            int k = 10;
            try {
                String kRaw = params.getOrDefault("k", "10").trim();
                if (!kRaw.isEmpty()) k = Integer.parseInt(kRaw);
            } catch (NumberFormatException ignored) {
                k = 10;
            }
            k = Math.max(1, Math.min(k, 50));

            if (q.isEmpty()) {
                writeJson(exchange, 200, "{\"query\":\"\",\"papers\":[],\"glove\":" + semanticSearch.hasGloveVectors() + "}");
                return;
            }

            try {
                List<SentenceEmbedding.SearchResult> results = semanticSearch.search(q, k);
                String json = toSemanticJson(q, results, semanticSearch.hasGloveVectors());
                writeJson(exchange, 200, json);
            } catch (Exception e) {
                e.printStackTrace();
                writeJson(exchange, 500, "{\"error\":\"" + escapeJson(e.getMessage()) + "\"}");
            }
        }

        private static String toSemanticJson(String query, List<SentenceEmbedding.SearchResult> results, boolean glove) {
            StringBuilder sb = new StringBuilder();
            sb.append("{\"query\":\"").append(escapeJson(query)).append("\"");
            sb.append(",\"glove\":").append(glove);
            sb.append(",\"papers\":[");
            for (int i = 0; i < results.size(); i++) {
                if (i > 0) sb.append(",");
                SentenceEmbedding.SearchResult sr = results.get(i);
                Paper p = sr.paper;
                sb.append("{");
                sb.append("\"title\":\"").append(escapeJson(String.valueOf(p.getTitle()))).append("\"");
                sb.append(",\"similarity\":").append(String.format(java.util.Locale.US, "%.6f", sr.similarity));
                Object y = p.getYear();
                sb.append(",\"year\":").append(y == null ? "null" : y.toString());
                sb.append(",\"authors\":\"").append(escapeJson(String.valueOf(p.getAuthors()))).append("\"");
                sb.append(",\"source\":\"").append(escapeJson(String.valueOf(p.getSource()))).append("\"");
                sb.append(",\"url\":\"").append(escapeJson(String.valueOf(p.getUrl()))).append("\"");
                String ab = p.getAbstractText();
                if (ab != null && ab.length() > 320) {
                    ab = ab.substring(0, 320) + "…";
                }
                sb.append(",\"abstract\":\"").append(escapeJson(ab != null ? ab : "")).append("\"");
                sb.append("}");
            }
            sb.append("]}");
            return sb.toString();
        }

        private static String escapeJson(String s) {
            if (s == null) return "";
            return s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n").replace("\r", "\\r");
        }
    }

    /**
     * 从本地论文 JSON 中筛选代表论文摘要，拼接上下文（供后续大模型输入使用）
     */
    private static class TopicContextHandler implements HttpHandler {
        private final TopicContextService topicContextService;

        TopicContextHandler(TopicContextService topicContextService) {
            this.topicContextService = topicContextService;
        }

        @Override
        public void handle(HttpExchange exchange) throws IOException {
            Headers headers = exchange.getResponseHeaders();
            headers.add("Access-Control-Allow-Origin", "*");
            headers.add("Access-Control-Allow-Methods", "GET, OPTIONS");
            headers.add("Access-Control-Allow-Headers", "Content-Type");

            if ("OPTIONS".equalsIgnoreCase(exchange.getRequestMethod())) {
                exchange.sendResponseHeaders(204, -1);
                return;
            }

            if (!"GET".equalsIgnoreCase(exchange.getRequestMethod())) {
                writeJson(exchange, 405, "{\"error\":\"Method not allowed\"}");
                return;
            }

            Map<String, String> queryParams = parseQueryParams(exchange.getRequestURI());
            String topic = queryParams.getOrDefault("topic", "").trim();
            String kRaw = queryParams.getOrDefault("k", "").trim();
            int k = 8;
            if (!kRaw.isEmpty()) {
                try {
                    k = Integer.parseInt(kRaw);
                } catch (NumberFormatException ignored) {
                    k = 8;
                }
            }
            k = Math.max(1, Math.min(20, k));

            if (topic.isEmpty()) {
                writeJson(exchange, 200, "{\"topic\":\"\",\"context\":\"\",\"papers\":[]}");
                return;
            }

            try {
                TopicContextResult result = topicContextService.generateContext(topic, k);
                String json = toContextJson(result);
                writeJson(exchange, 200, json);
            } catch (Exception e) {
                e.printStackTrace();
                String json = "{\"error\":\"" + escapeJson(e.getMessage()) + "\"}";
                writeJson(exchange, 500, json);
            }
        }

        private static String toContextJson(TopicContextResult result) {
            StringBuilder sb = new StringBuilder();
            sb.append("{");
            sb.append("\"topic\":\"").append(escapeJson(result.getTopic())).append("\"");
            sb.append(",\"context\":\"").append(escapeJson(result.getContextText())).append("\"");
            sb.append(",\"papers\":[");
            List<Paper> papers = result.getRepresentativePapers();
            for (int i = 0; i < papers.size(); i++) {
                if (i > 0) sb.append(",");
                Paper p = papers.get(i);
                sb.append("{");
                sb.append("\"title\":\"").append(escapeJson(String.valueOf(p.getTitle()))).append("\"");
                sb.append(",\"year\":").append(p.getYear() == null ? "null" : p.getYear());
                sb.append(",\"citations\":").append(p.getCitations() == null ? "null" : p.getCitations());
                sb.append(",\"source\":\"").append(escapeJson(String.valueOf(p.getSource()))).append("\"");
                sb.append(",\"url\":\"").append(escapeJson(String.valueOf(p.getUrl()))).append("\"");
                sb.append("}");
            }
            sb.append("]");
            sb.append("}");
            return sb.toString();
        }
    }

    /**
     * LLM 分主题综述草稿：Markdown 正文 + 代表论文证据列表；未配置 API Key 时返回可复制提示词。
     */
    private static class SurveyDraftHandler implements HttpHandler {
        private final SurveyDraftService surveyDraftService;

        SurveyDraftHandler(SurveyDraftService surveyDraftService) {
            this.surveyDraftService = surveyDraftService;
        }

        @Override
        public void handle(HttpExchange exchange) throws IOException {
            Headers headers = exchange.getResponseHeaders();
            headers.add("Access-Control-Allow-Origin", "*");
            headers.add("Access-Control-Allow-Methods", "GET, OPTIONS");
            headers.add("Access-Control-Allow-Headers", "Content-Type");

            if ("OPTIONS".equalsIgnoreCase(exchange.getRequestMethod())) {
                exchange.sendResponseHeaders(204, -1);
                return;
            }

            if (!"GET".equalsIgnoreCase(exchange.getRequestMethod())) {
                writeJson(exchange, 405, "{\"error\":\"Method not allowed\"}");
                return;
            }

            Map<String, String> queryParams = parseQueryParams(exchange.getRequestURI());
            String topic = queryParams.getOrDefault("topic", "").trim();
            String kRaw = queryParams.getOrDefault("k", "").trim();
            int k = 8;
            if (!kRaw.isEmpty()) {
                try {
                    k = Integer.parseInt(kRaw);
                } catch (NumberFormatException ignored) {
                    k = 8;
                }
            }
            k = Math.max(1, Math.min(15, k));

            if (topic.isEmpty()) {
                writeJson(exchange, 200, "{\"topic\":\"\",\"draftMarkdown\":\"\",\"dryRun\":true,\"structured\":{},\"papers\":[]}");
                return;
            }

            try {
                SurveyDraftResult r = surveyDraftService.generate(topic, k);
                writeJson(exchange, 200, toSurveyDraftJson(r));
            } catch (Exception e) {
                e.printStackTrace();
                writeJson(exchange, 500, "{\"error\":\"" + escapeJson(e.getMessage()) + "\"}");
            }
        }

        private static String toSurveyDraftJson(SurveyDraftResult r) {
            StringBuilder sb = new StringBuilder();
            sb.append("{");
            sb.append("\"topic\":\"").append(escapeJson(r.getTopic())).append("\"");
            sb.append(",\"dryRun\":").append(r.isDryRun());
            sb.append(",\"model\":\"").append(escapeJson(r.getModel())).append("\"");
            if (r.getError() != null) {
                sb.append(",\"error\":\"").append(escapeJson(r.getError())).append("\"");
            }
            sb.append(",\"draftMarkdown\":\"").append(escapeJson(r.getDraftMarkdown())).append("\"");
            sb.append(",\"userPromptForCopy\":\"").append(escapeJson(r.getUserPromptForCopy())).append("\"");
            sb.append(",\"structured\":");
            String st = r.getStructuredJson();
            sb.append(st != null && !st.isEmpty() ? st : "{}");
            sb.append(",\"papers\":[");
            List<Paper> papers = r.getRepresentativePapers();
            for (int i = 0; i < papers.size(); i++) {
                if (i > 0) sb.append(",");
                Paper p = papers.get(i);
                sb.append("{");
                sb.append("\"refId\":\"S").append(i + 1).append("\"");
                sb.append(",\"title\":\"").append(escapeJson(String.valueOf(p.getTitle()))).append("\"");
                sb.append(",\"year\":").append(p.getYear() == null ? "null" : p.getYear());
                sb.append(",\"url\":\"").append(escapeJson(String.valueOf(p.getUrl()))).append("\"");
                String ab = p.getAbstractText();
                if (ab != null && ab.length() > 400) {
                    ab = ab.substring(0, 400) + "…";
                }
                sb.append(",\"abstractSnippet\":\"").append(escapeJson(ab != null ? ab : "")).append("\"");
                sb.append("}");
            }
            sb.append("]}");
            return sb.toString();
        }
    }

    /**
     * 从 classpath 提供单个静态文件（如首页可选的同源 ECharts 脚本）。
     */
    private static class ClasspathAssetHandler implements HttpHandler {
        private final String resourcePath;
        private final String contentType;
        private volatile byte[] cached;

        ClasspathAssetHandler(String classpathResource, String contentType) {
            String p = classpathResource.startsWith("/") ? classpathResource : "/" + classpathResource;
            this.resourcePath = p;
            this.contentType = contentType;
        }

        @Override
        public void handle(HttpExchange exchange) throws IOException {
            Headers headers = exchange.getResponseHeaders();
            headers.add("Access-Control-Allow-Origin", "*");

            if (!"GET".equalsIgnoreCase(exchange.getRequestMethod())
                    && !"HEAD".equalsIgnoreCase(exchange.getRequestMethod())) {
                exchange.sendResponseHeaders(405, -1);
                return;
            }

            byte[] bytes = cached;
            if (bytes == null) {
                try (InputStream in = SearchServer.class.getResourceAsStream(resourcePath)) {
                    if (in == null) {
                        byte[] n = ("Classpath 资源不存在: " + resourcePath + "\n").getBytes(StandardCharsets.UTF_8);
                        headers.set("Content-Type", "text/plain; charset=UTF-8");
                        exchange.sendResponseHeaders(404, n.length);
                        try (OutputStream os = exchange.getResponseBody()) {
                            if ("GET".equalsIgnoreCase(exchange.getRequestMethod())) {
                                os.write(n);
                            }
                        }
                        return;
                    }
                    bytes = in.readAllBytes();
                    cached = bytes;
                }
            }

            headers.set("Content-Type", contentType);
            headers.set("Cache-Control", "public, max-age=86400");
            if ("HEAD".equalsIgnoreCase(exchange.getRequestMethod())) {
                exchange.sendResponseHeaders(200, bytes.length);
                return;
            }
            exchange.sendResponseHeaders(200, bytes.length);
            try (OutputStream os = exchange.getResponseBody()) {
                os.write(bytes);
            }
        }
    }

    private static class TopicEvolutionHandler implements HttpHandler {
        @Override
        public void handle(HttpExchange exchange) throws IOException {
            Headers headers = exchange.getResponseHeaders();
            headers.add("Access-Control-Allow-Origin", "*");
            headers.add("Access-Control-Allow-Methods", "GET, OPTIONS");
            headers.add("Access-Control-Allow-Headers", "Content-Type");

            if ("OPTIONS".equalsIgnoreCase(exchange.getRequestMethod())) {
                exchange.sendResponseHeaders(204, -1);
                return;
            }

            if (!"GET".equalsIgnoreCase(exchange.getRequestMethod())) {
                writeJson(exchange, 405, "{\"error\":\"Method not allowed\"}");
                return;
            }

            Path csv = resolveOptionalDataFile(DEFAULT_TOPIC_EVOLUTION_CSV);
            if (csv == null) {
                writeJson(exchange, 503, "{\"error\":\""
                        + escapeJson("未找到 " + DEFAULT_TOPIC_EVOLUTION_CSV
                        + "，请先运行知识图谱/主题分析流水线生成该文件。") + "\"}");
                return;
            }
            try {
                String json = topicEvolutionCsvToJson(csv);
                writeJson(exchange, 200, json);
            } catch (Exception e) {
                e.printStackTrace();
                writeJson(exchange, 500, "{\"error\":\"" + escapeJson(e.getMessage()) + "\"}");
            }
        }
    }

    /**
     * 根路径返回检索页 HTML；其它路径（如 /favicon.ico）返回 404。
     */
    private static class IndexHtmlHandler implements HttpHandler {
        private final byte[] indexHtml;

        IndexHtmlHandler(byte[] indexHtml) {
            this.indexHtml = indexHtml;
        }

        @Override
        public void handle(HttpExchange exchange) throws IOException {
            String path = exchange.getRequestURI().getPath();
            if (path == null || path.isEmpty()) {
                path = "/";
            }

            if (!"GET".equalsIgnoreCase(exchange.getRequestMethod())
                    && !"HEAD".equalsIgnoreCase(exchange.getRequestMethod())) {
                exchange.sendResponseHeaders(405, -1);
                return;
            }

            boolean isIndex = "/".equals(path) || "/index.html".equals(path) || "/search.html".equals(path);
            if (!isIndex) {
                byte[] n = "Not Found\n".getBytes(StandardCharsets.UTF_8);
                exchange.getResponseHeaders().set("Content-Type", "text/plain; charset=UTF-8");
                exchange.sendResponseHeaders(404, n.length);
                try (OutputStream os = exchange.getResponseBody()) {
                    if ("GET".equalsIgnoreCase(exchange.getRequestMethod())) {
                        os.write(n);
                    }
                }
                return;
            }

            exchange.getResponseHeaders().set("Content-Type", "text/html; charset=UTF-8");
            exchange.getResponseHeaders().set("Cache-Control", "no-cache");
            if ("HEAD".equalsIgnoreCase(exchange.getRequestMethod())) {
                exchange.sendResponseHeaders(200, indexHtml.length);
                return;
            }
            exchange.sendResponseHeaders(200, indexHtml.length);
            try (OutputStream os = exchange.getResponseBody()) {
                os.write(indexHtml);
            }
        }
    }

    public static void main(String[] args) throws IOException {
        // 端口与 Neo4j 连接配置，可按需修改
        String uri = "bolt://localhost:7687";
        String user = "neo4j";
        String password = "mcy51700"; // TODO: 根据你的实际密码修改
        int port = 8082;

        SearchServer server = new SearchServer(port, uri, user, password);
        server.start();
    }

    private static Map<String, String> parseQueryParams(URI uri) {
        String query = uri.getRawQuery();
        Map<String, String> params = new LinkedHashMap<>();
        if (query == null || query.isEmpty()) {
            return params;
        }
        for (String part : query.split("&")) {
            String[] kv = part.split("=", 2);
            if (kv.length == 2) {
                params.put(decode(kv[0]), decode(kv[1]));
            } else if (kv.length == 1) {
                params.put(decode(kv[0]), "");
            }
        }
        return params;
    }

    private static String decode(String s) {
        try {
            return java.net.URLDecoder.decode(s, StandardCharsets.UTF_8.name());
        } catch (Exception e) {
            return s;
        }
    }

    private static void writeJson(HttpExchange exchange, int status, String body) throws IOException {
        addCorsHeaders(exchange);
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json; charset=UTF-8");
        exchange.sendResponseHeaders(status, bytes.length);
        try (OutputStream os = exchange.getResponseBody()) {
            os.write(bytes);
        }
    }

    private static void addCorsHeaders(HttpExchange exchange) {
        Headers headers = exchange.getResponseHeaders();
        headers.set("Access-Control-Allow-Origin", "*");
        headers.set("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
        headers.set("Access-Control-Allow-Headers", "Content-Type, Authorization");
    }

    private static String escapeJson(String s) {
        if (s == null) return "";
        return s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n").replace("\r", "\\r");
    }
}

