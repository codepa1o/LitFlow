package com.literature.dataset.embedding;

import com.literature.dataset.PaperDatasetLoader;
import com.literature.dataset.Paper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.Collections;
import java.util.List;

/**
 * 从主论文数据集（JSON，路径亦可为历史 CSV）与 {@code paper_vectors.ser} 加载句向量，提供自然语言语义检索。
 * 启动前需已运行 {@link com.literature.dataset.KnowledgeGraphBuilder} 生成向量文件。
 */
public class SemanticSearchService {
    private static final Logger logger = LoggerFactory.getLogger(SemanticSearchService.class);

    private final SentenceEmbedding embedding;
    private final String errorMessage;

    private SemanticSearchService(SentenceEmbedding embedding, String errorMessage) {
        this.embedding = embedding;
        this.errorMessage = errorMessage;
    }

    public static SemanticSearchService tryLoad(String papersDatasetPath, String vectorsPath) {
        try {
            if (!Files.exists(Paths.get(papersDatasetPath))) {
                return new SemanticSearchService(null, "论文数据集文件不存在: " + papersDatasetPath);
            }
            if (!Files.exists(Paths.get(vectorsPath))) {
                return new SemanticSearchService(null, "向量文件不存在，请先运行 KnowledgeGraphBuilder 生成: " + vectorsPath);
            }
            List<Paper> papers = PaperDatasetLoader.load(papersDatasetPath);
            if (papers.isEmpty()) {
                return new SemanticSearchService(null, "数据集中未加载到论文");
            }
            SentenceEmbedding emb = new SentenceEmbedding(papers);
            emb.loadVectors(vectorsPath);
            if (!SentenceEmbedding.hasWordVectorsFile()) {
                logger.warn("未检测到 GloVe 词向量文件 (data/word_vectors/glove.6B.100d.txt)，语义检索可能不稳定");
            }
            return new SemanticSearchService(emb, null);
        } catch (IOException | ClassNotFoundException e) {
            logger.error("语义检索资源加载失败", e);
            return new SemanticSearchService(null, "加载失败: " + e.getMessage());
        }
    }

    public boolean isReady() {
        return embedding != null;
    }

    public String getErrorMessage() {
        return errorMessage;
    }

    public boolean hasGloveVectors() {
        return SentenceEmbedding.hasWordVectorsFile();
    }

    public List<SentenceEmbedding.SearchResult> search(String query, int topK) {
        if (!isReady()) {
            throw new IllegalStateException(errorMessage != null ? errorMessage : "语义检索未初始化");
        }
        if (query == null || query.trim().isEmpty()) {
            return Collections.emptyList();
        }
        int k = Math.max(1, Math.min(topK, 100));
        return embedding.searchSimilar(query.trim(), k);
    }
}
