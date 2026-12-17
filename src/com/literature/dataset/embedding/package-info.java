/**
 * 句向量与语义检索服务层。
 * <p>
 * {@link com.literature.dataset.embedding.SentenceEmbedding}
 * 在可选 GloVe 词向量上按词平均池化得到篇章向量，支持序列化缓存与相似度检索。<br>
 * {@link com.literature.dataset.embedding.SemanticSearchService}
 * 封装「数据集路径 + {@code paper_vectors.ser}」的加载逻辑，供 Web 层与安全失败提示复用。
 */
package com.literature.dataset.embedding;
