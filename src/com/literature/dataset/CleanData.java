package com.literature.dataset;

import java.time.Year;
import java.util.Locale;
import java.util.regex.Pattern;

/**
 * 文本清洗工具类
 * 用于主题提取、关键词提取等场景下的中英文文本预处理
 */
public final class CleanData {

    private CleanData() {}

    /** 与 Neo4jImporter.parseAuthorList 一致：按分号/逗号拆分作者 */
    private static final Pattern AUTHOR_TOKEN_SPLIT = Pattern.compile("\\s*[;,]\\s*");

    /**
     * 去掉作者名/字段首尾残留的英文或弯引号（CSV 误写 {@code "Apel""}、{@code Apel"} 等）。
     */
    public static String stripStrayEdgeQuotes(String s) {
        if (s == null || s.isEmpty()) {
            return "";
        }
        String t = s.trim();
        boolean changed;
        do {
            changed = false;
            if (!t.isEmpty() && isEdgeQuoteChar(t.charAt(0))) {
                t = t.substring(1).trim();
                changed = true;
            }
            if (!t.isEmpty() && isEdgeQuoteChar(t.charAt(t.length() - 1))) {
                t = t.substring(0, t.length() - 1).trim();
                changed = true;
            }
        } while (changed);
        return t;
    }

    /**
     * 清洗「作者」整列：按 ; / , 拆分后对每位 strip 残留引号，再用 "; " 拼回（与图导入解析一致）。
     */
    public static String cleanAuthorCsvField(String csvAuthors) {
        if (csvAuthors == null || csvAuthors.isEmpty()) {
            return "";
        }
        String[] parts = AUTHOR_TOKEN_SPLIT.split(csvAuthors.trim());
        StringBuilder sb = new StringBuilder();
        for (String p : parts) {
            String n = stripStrayEdgeQuotes(p);
            if (n.isEmpty()) {
                continue;
            }
            if (sb.length() > 0) {
                sb.append("; ");
            }
            sb.append(n);
        }
        return sb.toString();
    }

    private static boolean isEdgeQuoteChar(char ch) {
        return ch == '"' || ch == '\'' || ch == '\u201c' || ch == '\u201d'
                || ch == '\u2018' || ch == '\u2019' || ch == '\u00ab' || ch == '\u00bb';
    }

    /**
     * 由论文年份生成唯一 Neo4j 日期：每年 1 月 1 日（与 CSV「年份」列一致）。
     */
    public static String publicationDateFromYear(int year) {
        int maxY = Year.now().getValue() + 1;
        int y = year;
        if (y < 1900 || y > maxY) {
            y = 2020;
        }
        return String.format(Locale.ROOT, "%04d-01-01", y);
    }

    /**
     * 清洗文本：去首尾空白、归一化空白符、移除控制字符
     * @param text 原始文本，可为 null
     * @return 清洗后的文本，若输入为 null 则返回空字符串
     */
    public static String cleanText(String text) {
        if (text == null) {
            return "";
        }
        if (text.isEmpty()) {
            return "";
        }

        // 去除首尾空白
        text = text.trim();

        // 将各类空白符（空格、制表、换行、回车等）统一为单个空格
        text = text.replaceAll("\\s+", " ");

        // 移除控制字符（ASCII 0-31 及 127）
        text = text.replaceAll("[\\x00-\\x1F\\x7F]", "");

        return text.trim();
    }

    /**
     * 判断是否为「无摘要」占位串（含 CSV 残留引号、句号等变体）。
     */
    public static boolean isAbstractPlaceholder(String text) {
        if (text == null || text.isEmpty()) {
            return true;
        }
        String core = normalizeAbstractPlaceholderCore(cleanText(text));
        if (core.isEmpty()) {
            return true;
        }
        String c = core.toLowerCase(Locale.ROOT);
        return "no abstract available".equals(c)
                || "abstract not available".equals(c)
                || "n/a".equals(c);
    }

    /**
     * 去掉首尾引号、句号后再比较，避免 CSV 中出现 {@code No abstract available"} 仍无法识别。
     */
    private static String normalizeAbstractPlaceholderCore(String t) {
        if (t == null || t.isEmpty()) {
            return "";
        }
        String s = t.trim();
        while (s.length() >= 2) {
            char a = s.charAt(0);
            char b = s.charAt(s.length() - 1);
            if (isEdgeQuoteChar(a) && isEdgeQuoteChar(b)) {
                s = s.substring(1, s.length() - 1).trim();
                continue;
            }
            break;
        }
        // 单侧残留引号（如 CSV 解析后末尾多出 "）
        s = s.replaceAll("^[\"'\"\u201c\u201d\u2018\u2019\u00ab\u00bb]+", "")
                .replaceAll("[\"'\"\u201c\u201d\u2018\u2019\u00ab\u00bb]+$", "")
                .trim();
        s = s.replaceAll("\\.+$", "").trim();
        return s;
    }

}
