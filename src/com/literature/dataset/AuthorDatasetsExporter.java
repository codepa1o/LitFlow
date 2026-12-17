package com.literature.dataset;

import com.alibaba.fastjson.JSON;
import com.alibaba.fastjson.JSONArray;
import com.alibaba.fastjson.JSONObject;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import com.opencsv.CSVWriter;

import java.io.IOException;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import java.util.regex.Pattern;

/**
 * 从论文列表导出「作者共现关系网」与「作者—机构」独立 JSON 与 CSV 数据集（供可视化或外部分析）。
 */
public final class AuthorDatasetsExporter {

    private static final Logger logger = LoggerFactory.getLogger(AuthorDatasetsExporter.class);
    private static final Pattern AUTHOR_SPLIT = Pattern.compile("\\s*[;,]\\s*");
    private static final String NETWORK_FILE = "author_collaboration_network.json";
    private static final String NETWORK_CSV_FILE = "author_collaboration_network.csv";
    private static final String ORG_FILE = "author_organization.json";
    private static final String ORG_CSV_FILE = "author_organization.csv";

    private AuthorDatasetsExporter() {}

    public static void exportFromPapers(List<Paper> papers, Path outputDir) throws IOException {
        if (papers == null || papers.isEmpty()) {
            logger.warn("论文列表为空，跳过作者数据集导出");
            return;
        }
        Files.createDirectories(outputDir);
        exportCollaborationNetwork(papers, outputDir.resolve(NETWORK_FILE));
        exportAuthorOrganizations(papers, outputDir.resolve(ORG_FILE));
        logger.info("作者关系网与机构数据集（JSON/CSV）已写入目录: {}", outputDir.toAbsolutePath());
    }

    private static List<String> parseAuthorNames(String authorsStr) {
        List<String> list = new ArrayList<>();
        if (authorsStr == null || authorsStr.isEmpty()) {
            return list;
        }
        for (String s : AUTHOR_SPLIT.split(authorsStr)) {
            String name = CleanData.stripStrayEdgeQuotes(s.trim());
            if (!name.isEmpty()) {
                list.add(name);
            }
        }
        return list;
    }

    private static void exportCollaborationNetwork(List<Paper> papers, Path out) throws IOException {
        Map<String, Integer> nodePaperCount = new HashMap<>();
        Map<String, Integer> edgeWeight = new LinkedHashMap<>();
        Map<String, Set<String>> edgeSampleTitles = new HashMap<>();

        for (Paper p : papers) {
            List<String> authors = parseAuthorNames(p.getAuthors());
            String title = p.getTitle() != null ? p.getTitle() : "";
            for (String a : authors) {
                nodePaperCount.merge(a, 1, Integer::sum);
            }
            for (int i = 0; i < authors.size(); i++) {
                for (int j = i + 1; j < authors.size(); j++) {
                    String x = authors.get(i);
                    String y = authors.get(j);
                    String left = x.compareTo(y) <= 0 ? x : y;
                    String right = x.compareTo(y) <= 0 ? y : x;
                    String key = left + "\t" + right;
                    edgeWeight.merge(key, 1, Integer::sum);
                    if (!title.isEmpty()) {
                        edgeSampleTitles.computeIfAbsent(key, k -> new LinkedHashSet<>()).add(title);
                    }
                }
            }
        }

        JSONArray nodes = new JSONArray();
        List<String> sortedAuthors = new ArrayList<>(nodePaperCount.keySet());
        Collections.sort(sortedAuthors);
        for (String name : sortedAuthors) {
            JSONObject n = new JSONObject(true);
            n.put("id", name);
            n.put("label", name);
            n.put("paperCount", nodePaperCount.get(name));
            nodes.add(n);
        }

        JSONArray edges = new JSONArray();
        for (Map.Entry<String, Integer> e : edgeWeight.entrySet()) {
            String[] parts = e.getKey().split("\t", 2);
            if (parts.length != 2) {
                continue;
            }
            JSONObject edge = new JSONObject(true);
            edge.put("source", parts[0]);
            edge.put("target", parts[1]);
            edge.put("weight", e.getValue());
            Set<String> samples = edgeSampleTitles.get(e.getKey());
            if (samples != null && !samples.isEmpty()) {
                JSONArray titles = new JSONArray();
                int n = 0;
                for (String t : samples) {
                    titles.add(t);
                    if (++n >= 5) {
                        break;
                    }
                }
                edge.put("samplePaperTitles", titles);
            }
            edges.add(edge);
        }

        JSONObject root = new JSONObject(true);
        root.put("description", "作者共现关系网：同一篇论文中的作者两两连边，weight 为合作论文篇数");
        root.put("nodeCount", nodes.size());
        root.put("edgeCount", edges.size());
        root.put("nodes", nodes);
        root.put("edges", edges);
        Files.writeString(out, JSON.toJSONString(root, true), StandardCharsets.UTF_8);

        Path csvOut = out.getParent().resolve(NETWORK_CSV_FILE);
        writeCollaborationNetworkCsv(csvOut, edges);
    }

    private static void exportAuthorOrganizations(List<Paper> papers, Path out) throws IOException {
        JSONArray records = new JSONArray();
        for (Paper p : papers) {
            String org = p.getAffiliationText();
            if (org == null || org.trim().isEmpty()) {
                continue;
            }
            org = org.trim();
            List<String> authors = parseAuthorNames(p.getAuthors());
            String title = p.getTitle() != null ? p.getTitle() : "";
            Integer year = p.getYear();
            for (String author : authors) {
                JSONObject row = new JSONObject(true);
                row.put("author", author);
                row.put("organization", org);
                row.put("paperTitle", title);
                if (year != null) {
                    row.put("year", year);
                }
                records.add(row);
            }
        }

        JSONObject root = new JSONObject(true);
        root.put("description", "作者—机构数据集：每条为一位作者在其论文上的机构元数据（机构字段为论文级时多作者共享同一条说明）");
        root.put("recordCount", records.size());
        root.put("records", records);
        Files.writeString(out, JSON.toJSONString(root, true), StandardCharsets.UTF_8);

        Path csvOut = out.getParent().resolve(ORG_CSV_FILE);
        writeAuthorOrganizationCsv(csvOut, records);
    }

    private static void writeCollaborationNetworkCsv(Path csvPath, JSONArray edges) throws IOException {
        try (OutputStream os = Files.newOutputStream(csvPath);
             OutputStreamWriter osw = new OutputStreamWriter(os, StandardCharsets.UTF_8);
             CSVWriter w = new CSVWriter(osw, CSVWriter.DEFAULT_SEPARATOR, CSVWriter.DEFAULT_QUOTE_CHARACTER,
                     CSVWriter.DEFAULT_ESCAPE_CHARACTER, CSVWriter.DEFAULT_LINE_END)) {
            osw.write('\uFEFF');
            w.writeNext(new String[]{"source", "target", "weight", "samplePaperTitles"});
            for (int i = 0; i < edges.size(); i++) {
                JSONObject e = edges.getJSONObject(i);
                JSONArray titles = e.getJSONArray("samplePaperTitles");
                String joined = "";
                if (titles != null && !titles.isEmpty()) {
                    StringBuilder sb = new StringBuilder();
                    for (int j = 0; j < titles.size(); j++) {
                        if (j > 0) {
                            sb.append(" | ");
                        }
                        sb.append(titles.getString(j));
                    }
                    joined = sb.toString();
                }
                Integer wt = e.getInteger("weight");
                w.writeNext(new String[]{
                        e.getString("source"),
                        e.getString("target"),
                        wt != null ? String.valueOf(wt) : "0",
                        joined
                });
            }
        }
    }

    private static void writeAuthorOrganizationCsv(Path csvPath, JSONArray records) throws IOException {
        try (OutputStream os = Files.newOutputStream(csvPath);
             OutputStreamWriter osw = new OutputStreamWriter(os, StandardCharsets.UTF_8);
             CSVWriter w = new CSVWriter(osw, CSVWriter.DEFAULT_SEPARATOR, CSVWriter.DEFAULT_QUOTE_CHARACTER,
                     CSVWriter.DEFAULT_ESCAPE_CHARACTER, CSVWriter.DEFAULT_LINE_END)) {
            osw.write('\uFEFF');
            w.writeNext(new String[]{"author", "organization", "paperTitle", "year"});
            for (int i = 0; i < records.size(); i++) {
                JSONObject r = records.getJSONObject(i);
                Integer yr = r.getInteger("year");
                w.writeNext(new String[]{
                        r.getString("author"),
                        r.getString("organization"),
                        r.getString("paperTitle"),
                        yr != null ? String.valueOf(yr) : ""
                });
            }
        }
    }
}
