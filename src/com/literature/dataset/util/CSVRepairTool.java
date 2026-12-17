package com.literature.dataset.util;

import java.io.*;
import java.nio.file.*;
import java.util.*;

/**
 * CSV 行修复：处理「字段内双引号包裹且含换行」时被错误按物理行切分的情况，
 * 合并为逻辑行后再输出，便于 {@link com.literature.dataset.KnowledgeGraphBuilder#loadPapersFromCSV(String)}
 * 或外部表格工具正确解析。
 */
public class CSVRepairTool {

    /**
     * 读取整个文件为行列表后，从第二行起根据引号状态合并跨行字段，写出到 {@code outputPath}。
     */
    public static void repairCSV(String inputPath, String outputPath) throws IOException {
        List<String> lines = Files.readAllLines(Paths.get(inputPath));
        List<String> repaired = new ArrayList<>();

        // 复制表头
        if (!lines.isEmpty()) {
            repaired.add(lines.get(0));
        }

        StringBuilder currentLine = new StringBuilder();
        boolean inQuotes = false;

        for (int i = 1; i < lines.size(); i++) {
            String line = lines.get(i);

            for (char c : line.toCharArray()) {
                if (c == '"') {
                    inQuotes = !inQuotes;
                }
                currentLine.append(c);
            }

            if (!inQuotes) {
                // 引号已闭合，这是一行的结束
                repaired.add(currentLine.toString());
                currentLine = new StringBuilder();
            } else {
                // 还在引号内，添加换行符
                currentLine.append('\n');
            }
        }

        // 处理最后可能未闭合的行
        if (currentLine.length() > 0) {
            repaired.add(currentLine.toString() + "\"");
        }

        Files.write(Paths.get(outputPath), repaired);
        System.out.println("CSV修复完成，保存到: " + outputPath);
    }

    /** 默认 IO 路径演示；生产环境请改用命令行参数传入。 */
    public static void main(String[] args) throws IOException {
        repairCSV("3000_literature_dataset.csv", "repaired_literature_dataset.csv");
    }
}