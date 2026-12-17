package com.literature.dataset.embedding;

import com.literature.dataset.Paper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.*;
import java.nio.file.*;
import java.util.*;

/**
 * 句子向量化（使用预训练词向量 + 平均池化）
 * 替代方案：可以使用Deeplearning4j加载BERT模型，但需要较大内存
 */
public class SentenceEmbedding {
    private static final Logger logger = LoggerFactory.getLogger(SentenceEmbedding.class);

    private Map<String, float[]> wordVectors;
    private int vectorSize;
    private List<Paper> papers;
    private List<double[]> paperVectors;

    // 预训练词向量文件路径（需要下载）
    private static final String WORD_VECTORS_PATH = "data/word_vectors/glove.6B.100d.txt";

    public SentenceEmbedding(List<Paper> papers) {
        this.papers = papers;
        int n = papers != null ? papers.size() : 0;
        this.paperVectors = new ArrayList<>(Math.max(16, n));
        loadWordVectors();
    }

    /**
     * 与 {@link #sentenceToVector(String)} 一致的分词规则，用于收集语料词形。
     */
    private static void collectTokensFromText(String text, Set<String> into) {
        if (text == null || text.trim().isEmpty()) {
            return;
        }
        String[] words = text.toLowerCase(Locale.ROOT)
                .replaceAll("[^\\p{L}\\p{N}\\s]", " ")
                .trim()
                .split("\\s+");
        for (String w : words) {
            if (!w.isEmpty()) {
                into.add(w);
            }
        }
    }

    /**
     * 仅加载「当前语料中出现过」的 GloVe 词条，避免整表约 40 万词进堆导致 OOM / 虚拟内存不足。
     * 仍会完整扫描一遍 GloVe 文件，但常驻内存只有交集部分。
     */
    private void loadWordVectors() {
        Path path = Paths.get(WORD_VECTORS_PATH);

        if (!Files.exists(path)) {
            logger.warn("词向量文件不存在，将使用随机向量。请下载GloVe向量: https://nlp.stanford.edu/projects/glove/");
            wordVectors = new HashMap<>();
            vectorSize = 100;
            return;
        }

        Set<String> corpusTokens = new HashSet<>(estimateTokenSetCapacity(papers));
        for (Paper p : papers) {
            collectTokensFromText(p.getTitle(), corpusTokens);
            collectTokensFromText(p.getAbstractText(), corpusTokens);
        }
        logger.info("语料去重词形数（用于筛选 GloVe）: {}", corpusTokens.size());

        int expectedHits = Math.max(16, Math.min(corpusTokens.size(), 400_000));
        wordVectors = new HashMap<>((int) (expectedHits / 0.75f) + 1);

        try (BufferedReader reader = Files.newBufferedReader(path)) {
            String line;
            int matched = 0;
            int lines = 0;
            while ((line = reader.readLine()) != null) {
                lines++;
                int sp = line.indexOf(' ');
                if (sp < 1) {
                    continue;
                }
                String word = line.substring(0, sp);
                if (!corpusTokens.contains(word)) {
                    continue;
                }
                String tail = line.substring(sp + 1).trim();
                if (tail.isEmpty()) {
                    continue;
                }
                String[] parts = tail.split(" ");
                float[] vector = new float[parts.length];
                for (int i = 0; i < parts.length; i++) {
                    vector[i] = Float.parseFloat(parts[i]);
                }
                wordVectors.put(word, vector);
                matched++;
                if (vectorSize == 0) {
                    vectorSize = vector.length;
                }
            }
            corpusTokens.clear();
            if (vectorSize == 0) {
                vectorSize = 100;
                logger.warn("语料与 GloVe 无交集或解析失败，维度按 {} 处理，检索将大量依赖伪向量", vectorSize);
            } else {
                logger.info("已扫描 GloVe 行数 {}，载入与语料相交的词向量 {} 个，维度: {}", lines, matched, vectorSize);
            }
        } catch (IOException e) {
            logger.error("加载词向量失败: {}", e.getMessage());
            wordVectors = new HashMap<>();
            vectorSize = 100;
        }
    }

    private static int estimateTokenSetCapacity(List<Paper> papers) {
        if (papers == null || papers.isEmpty()) {
            return 16;
        }
        long est = (long) papers.size() * 40L;
        return (int) Math.min(500_000L, Math.max(8192L, est));
    }

    /**
     * 将句子转为向量（平均词向量）
     * <p>无 GloVe 命中时（如纯中文、专有名词）使用与查询字符串绑定的确定性伪向量，避免每次随机导致不稳定，
     * 且与「全余弦打平后稳定排序总为同一顺序」的问题区分开。</p>
     */
    public double[] sentenceToVector(String sentence) {
        if (sentence == null || sentence.trim().isEmpty()) {
            return new double[vectorSize];
        }

        String raw = sentence.trim();
        // 保留 Unicode 字母与数字（含中文），仅去掉标点
        String[] words = raw.toLowerCase(Locale.ROOT)
                .replaceAll("[^\\p{L}\\p{N}\\s]", " ")
                .trim()
                .split("\\s+");
        double[] sum = new double[vectorSize];
        int validWords = 0;

        for (String word : words) {
            if (word.isEmpty()) continue;
            float[] vec = wordVectors.get(word);
            if (vec != null) {
                for (int i = 0; i < Math.min(vec.length, sum.length); i++) {
                    sum[i] += vec[i];
                }
                validWords++;
            }
        }

        if (validWords > 0) {
            for (int i = 0; i < sum.length; i++) {
                sum[i] /= validWords;
            }
            return sum;
        }
        return deterministicEmbeddingFromQuery(raw);
    }

    /**
     * 无词表命中时：用查询串种子生成 L2 归一化向量，使不同查询得到不同向量；同一查询结果稳定。
     */
    private double[] deterministicEmbeddingFromQuery(String rawQuery) {
        long seed = rawQuery.hashCode();
        Random rnd = new Random(seed);
        double[] v = new double[vectorSize];
        for (int i = 0; i < vectorSize; i++) {
            v[i] = rnd.nextGaussian();
        }
        double n = norm2(v);
        if (n < 1e-9) {
            return v;
        }
        for (int i = 0; i < v.length; i++) {
            v[i] /= n;
        }
        return v;
    }

    /**
     * 为所有论文生成向量
     */
    public void generateAllVectors() {
        int n = papers.size();
        logger.info("开始为 {} 篇论文生成向量（单线程顺序，降低内存峰值）...", n);

        paperVectors.clear();
        paperVectors.isEmpty();
        for (int i = 0; i < n; i++) {
            Paper paper = papers.get(i);
            String t1 = paper.getTitle();
            String t2 = paper.getAbstractText();
            String text = (t1 == null ? "" : t1) + " " + (t2 == null ? "" : t2);
            try {
                paperVectors.add(sentenceToVector(text));
            } catch (Exception e) {
                logger.error("向量生成失败 (第 {} 篇): {}", i + 1, e.getMessage());
                paperVectors.add(new double[vectorSize]);
            }
            if ((i + 1) % 2000 == 0 || i + 1 == n) {
                logger.info("已生成向量 {}/{}", i + 1, n);
            }
        }
        logger.info("向量生成完成");
    }

    /**
     * 余弦相似度（手写，避免 Transforms.cosineSim 在向量 rank 不一致时误返回 0）
     */
    public double cosineSimilarity(double[] a, double[] b) {
        if (a.length != b.length) {
            logger.warn("向量维度不一致: {} vs {}", a.length, b.length);
            return 0.0;
        }
        double dot = 0.0, na = 0.0, nb = 0.0;
        for (int i = 0; i < a.length; i++) {
            dot += a[i] * b[i];
            na += a[i] * a[i];
            nb += b[i] * b[i];
        }
        if (na == 0.0 || nb == 0.0) {
            return 0.0;
        }
        return dot / (Math.sqrt(na) * Math.sqrt(nb));
    }

    private static double norm2(double[] v) {
        double sum = 0.0;
        for (double x : v) {
            sum += x * x;
        }
        return Math.sqrt(sum);
    }

    /**
     * 搜索相似论文
     */
    public List<SearchResult> searchSimilar(String query, int topK) {
        double[] queryVec = sentenceToVector(query);
        List<SearchResult> results = new ArrayList<>();

        for (int i = 0; i < papers.size(); i++) {
            double similarity = cosineSimilarity(queryVec, paperVectors.get(i));
            results.add(new SearchResult(papers.get(i), similarity, i));
        }

        // 主键：相似度降序；次键：引用、年份、原始下标，避免「全 0 余弦」时稳定排序永远固定同一顺序
        results.sort((a, b) -> {
            int c = Double.compare(b.similarity, a.similarity);
            if (c != 0) return c;
            c = Integer.compare(safeCitations(b.paper), safeCitations(a.paper));
            if (c != 0) return c;
            c = Integer.compare(safeYear(b.paper), safeYear(a.paper));
            if (c != 0) return c;
            return Integer.compare(a.listIndex, b.listIndex);
        });
        return results.subList(0, Math.min(topK, results.size()));
    }

    private static int safeCitations(Paper p) {
        return p.getCitations() != null ? p.getCitations() : 0;
    }

    private static int safeYear(Paper p) {
        return p.getYear() != null ? p.getYear() : 0;
    }

    /**
     * 搜索结果内部类
     */
    public static class SearchResult {
        public Paper paper;
        public double similarity;
        /** 论文在构造 SentenceEmbedding 时的下标，仅用于全平局时的稳定次序 */
        public final int listIndex;

        public SearchResult(Paper paper, double similarity, int listIndex) {
            this.paper = paper;
            this.similarity = similarity;
            this.listIndex = listIndex;
        }
    }

    /**
     * 导出向量到文件
     */
    public void saveVectors(String path) throws IOException {
        try (ObjectOutputStream oos = new ObjectOutputStream(
                Files.newOutputStream(Paths.get(path)))) {
            double[][] vectors = new double[paperVectors.size()][];
            for (int i = 0; i < paperVectors.size(); i++) {
                vectors[i] = paperVectors.get(i);
            }
            oos.writeObject(vectors);
        }
        logger.info("向量已保存到: {}", path);
    }

    /**
     * 从文件加载向量
     */
    @SuppressWarnings("unchecked")
    public void loadVectors(String path) throws IOException, ClassNotFoundException {
        try (ObjectInputStream ois = new ObjectInputStream(
                Files.newInputStream(Paths.get(path)))) {
            double[][] vectors = (double[][]) ois.readObject();
            if (vectors.length != papers.size()) {
                throw new IOException("向量条数 (" + vectors.length + ") 与论文条数 (" + papers.size() + ") 不一致，请重新运行向量化");
            }
            paperVectors.clear();
            for (double[] vec : vectors) {
                paperVectors.add(vec);
            }
        }
        logger.info("已从 {} 加载向量", path);
    }

    public int paperCount() {
        return papers.size();
    }

    public int vectorCount() {
        return paperVectors.size();
    }

    /** 是否存在 GloVe 词向量文件（缺失时查询向量会退化，检索质量下降） */
    public static boolean hasWordVectorsFile() {
        return Files.exists(Paths.get(WORD_VECTORS_PATH));
    }
}