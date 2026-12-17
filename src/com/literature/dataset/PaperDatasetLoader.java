package com.literature.dataset;

import com.alibaba.fastjson.JSON;
import com.alibaba.fastjson.JSONArray;
import com.alibaba.fastjson.JSONObject;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * 论文主数据集加载：优先 JSON；{@code .csv} 会在同目录生成/复用 {@code 原名 + ".papers_cache.json"}，
 * 仅在 CSV 比缓存新时重新解析，避免每次运行全量读 CSV。
 */
public final class PaperDatasetLoader {

    private static final Logger logger = LoggerFactory.getLogger(PaperDatasetLoader.class);

    /** 与 CSV 同名的处理结果缓存后缀（UTF-8 JSON，结构为 {@code { "papers": [ ... ] }}） */
    public static final String CSV_PAPERS_CACHE_SUFFIX = ".papers_cache.json";

    private PaperDatasetLoader() {}

    public static List<Paper> load(String path) throws IOException {
        if (path == null || path.trim().isEmpty()) {
            logger.error("论文数据路径为空");
            return new ArrayList<>();
        }
        String trimmed = path.trim();
        String lower = trimmed.toLowerCase(Locale.ROOT);
        if (lower.endsWith(".json")) {
            return loadFromJson(trimmed);
        }
        if (lower.endsWith(".csv")) {
            return loadCsvWithOptionalCache(trimmed);
        }
        return KnowledgeGraphBuilder.loadPapersFromCSV(trimmed);
    }

    /**
     * 若存在与 CSV 同目录、且修改时间不早于 CSV 的 {@link #CSV_PAPERS_CACHE_SUFFIX} 缓存，则直接读 JSON；
     * 否则解析 CSV 并写出缓存供下次启动复用。
     */
    private static List<Paper> loadCsvWithOptionalCache(String csvPath) throws IOException {
        Path csv = Paths.get(csvPath);
        Path cache = csv.resolveSibling(csv.getFileName().toString() + CSV_PAPERS_CACHE_SUFFIX);

        if (Files.isRegularFile(cache) && Files.isRegularFile(csv)) {
            long csvM = Files.getLastModifiedTime(csv).toMillis();
            long cacheM = Files.getLastModifiedTime(cache).toMillis();
            if (cacheM >= csvM) {
                logger.info("CSV 未变更，从缓存加载论文: {}", cache);
                return loadFromJson(cache.toString());
            }
            logger.info("CSV 已更新或缓存过旧，重新解析并刷新缓存: {}", csvPath);
        } else if (Files.isRegularFile(cache)) {
            logger.info("CSV 不存在但存在缓存，尝试从缓存加载: {}", cache);
            return loadFromJson(cache.toString());
        }

        List<Paper> papers = KnowledgeGraphBuilder.loadPapersFromCSV(csvPath);
        if (!papers.isEmpty()) {
            savePapersJsonRoot(cache, papers);
            logger.info("已写入论文缓存 ({} 条): {}", papers.size(), cache.toAbsolutePath());
        }
        return papers;
    }

    /**
     * 将论文列表写成与 {@link #loadFromJson(String)} 兼容的根对象（{@code papers} 数组）。
     */
    public static void savePapersJsonRoot(Path outPath, List<Paper> papers) throws IOException {
        if (outPath == null || papers == null) {
            return;
        }
        Path parent = outPath.getParent();
        if (parent != null) {
            Files.createDirectories(parent);
        }
        JSONArray arr = new JSONArray();
        for (Paper p : papers) {
            JSONObject o = new JSONObject();
            o.put("title", nz(p.getTitle()));
            o.put("abstract", nz(p.getAbstractText()));
            o.put("authors", nz(p.getAuthors()));
            o.put("citations", p.getCitations() != null ? p.getCitations() : 0);
            o.put("source", nz(p.getSource()));
            o.put("url", nz(p.getUrl()));
            o.put("year", p.getYear() != null ? p.getYear() : 2020);
            o.put("keywords", nz(p.getKeywords()));
            o.put("affiliationText", nz(p.getAffiliationText()));
            o.put("authorRelationNotes", nz(p.getAuthorRelationNotes()));
            o.put("venue", nz(p.getVenue()));
            arr.add(o);
        }
        JSONObject root = new JSONObject();
        root.put("papers", arr);
        Files.writeString(outPath, root.toJSONString(), StandardCharsets.UTF_8);
    }

    private static String nz(String s) {
        return s == null ? "" : s;
    }

    /**
     * 从 JSON 加载论文列表。支持根为 {@code { "papers": [ {...}, ... ] }} 或根为数组 {@code [ {...}, ... ]}。
     * 单篇字段兼容：title/标题、abstract/abstractText/摘要、authors（字符串或数组）、
     * citations/引用数、source/来源、url、year/年份、keywords/关键词、
     * affiliationText/affiliations/作者组织机构、authorRelationNotes/authorRelations/作者关系网、venue/期刊。
     */
    public static List<Paper> loadFromJson(String path) throws IOException {
        List<Paper> papers = new ArrayList<>();
        Path filePath = Paths.get(path);
        if (!Files.exists(filePath)) {
            logger.error("JSON 文件不存在: {}", path);
            return papers;
        }

        String text = stripUtf8Bom(Files.readString(filePath, StandardCharsets.UTF_8));
        if (text.trim().isEmpty()) {
            logger.warn("JSON 文件为空: {}", path);
            return papers;
        }

        Object root = JSON.parse(text);
        JSONArray arr;
        if (root instanceof JSONArray) {
            arr = (JSONArray) root;
        } else if (root instanceof JSONObject) {
            JSONObject obj = (JSONObject) root;
            if (obj.containsKey("papers")) {
                arr = obj.getJSONArray("papers");
            } else {
                logger.error("JSON 根对象缺少 \"papers\" 数组: {}", path);
                return papers;
            }
        } else {
            logger.error("无法解析的 JSON 根类型: {}", path);
            return papers;
        }

        logger.info("开始读取 JSON 论文数据: {} ({} 条原始记录)", path, arr.size());

        for (int i = 0; i < arr.size(); i++) {
            if (!(arr.get(i) instanceof JSONObject)) {
                continue;
            }
            JSONObject o = arr.getJSONObject(i);
            try {
                Paper paper = paperFromJsonObject(o);
                if (paper.getTitle() == null || paper.getTitle().isEmpty()) {
                    String ab = paper.getAbstractText();
                    if (ab != null && !ab.isEmpty()) {
                        paper.setTitle(ab.length() <= 300 ? ab : ab.substring(0, 300) + "...");
                    } else {
                        continue;
                    }
                }
                if (paper.getAbstractText() == null || paper.getAbstractText().isEmpty()) {
                    paper.setAbstractText("");
                }
                papers.add(paper);
            } catch (Exception e) {
                logger.warn("解析 JSON 第 {} 条论文失败: {}", i + 1, e.getMessage());
            }
        }

        logger.info("JSON 解析完成，成功加载 {} 篇论文", papers.size());
        return papers;
    }

    private static Paper paperFromJsonObject(JSONObject o) {
        Paper paper = new Paper();

        paper.setTitle(firstString(o, "title", "标题"));
        paper.setAbstractText(firstString(o, "abstract", "abstractText", "摘要"));
        paper.setAuthors(authorsField(o));
        paper.setCitations(firstInt(o, 0, "citations", "引用数"));
        paper.setSource(firstString(o, "source", "来源"));
        paper.setUrl(firstString(o, "url", "URL", "链接"));
        paper.setKeywords(firstString(o, "keywords", "关键词"));

        int year = firstInt(o, 2020, "year", "年份");
        paper.setYear(year);
        int yForDate = paper.getYear() != null ? paper.getYear() : 2020;
        paper.setPublicationDate(CleanData.publicationDateFromYear(yForDate));

        paper.setAffiliationText(firstString(o, "affiliationText", "affiliations", "作者组织机构", "organization"));
        paper.setAuthorRelationNotes(firstString(o, "authorRelationNotes", "authorRelations", "作者关系网"));
        paper.setVenue(firstString(o, "venue", "journal", "期刊", "期刊/会议"));

        return paper;
    }

    private static String authorsField(JSONObject o) {
        Object raw = firstPresent(o, "authors", "author", "作者");
        if (raw == null) {
            return "";
        }
        if (raw instanceof JSONArray) {
            JSONArray arr = (JSONArray) raw;
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < arr.size(); i++) {
                Object el = arr.get(i);
                if (el == null) {
                    continue;
                }
                String s = el instanceof String ? (String) el : String.valueOf(el);
                if (s.trim().isEmpty()) {
                    continue;
                }
                if (sb.length() > 0) {
                    sb.append("; ");
                }
                sb.append(s.trim());
            }
            return CleanData.cleanAuthorCsvField(sb.toString());
        }
        if (raw instanceof String) {
            return CleanData.cleanAuthorCsvField((String) raw);
        }
        return CleanData.cleanAuthorCsvField(String.valueOf(raw));
    }

    private static Object firstPresent(JSONObject o, String... keys) {
        for (String k : keys) {
            if (o.containsKey(k) && o.get(k) != null) {
                return o.get(k);
            }
        }
        return null;
    }

    private static String firstString(JSONObject o, String... keys) {
        Object v = firstPresent(o, keys);
        if (v == null) {
            return "";
        }
        String s = v instanceof String ? (String) v : String.valueOf(v);
        return s == null ? "" : s.trim();
    }

    private static int firstInt(JSONObject o, int defaultVal, String... keys) {
        Object v = firstPresent(o, keys);
        if (v == null) {
            return defaultVal;
        }
        if (v instanceof Number) {
            return ((Number) v).intValue();
        }
        String s = String.valueOf(v).trim();
        if (s.isEmpty()) {
            return defaultVal;
        }
        try {
            return Integer.parseInt(s);
        } catch (NumberFormatException e) {
            return defaultVal;
        }
    }

    private static String stripUtf8Bom(String s) {
        if (s == null || s.isEmpty()) {
            return s;
        }
        if (s.charAt(0) == '\uFEFF') {
            return s.substring(1);
        }
        return s;
    }
}
