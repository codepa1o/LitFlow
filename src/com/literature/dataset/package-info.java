/**
 * 文献数据集域模型与离线处理流水线。
 * <p>
 * <b>职责划分</b>：
 * </p>
 * <ul>
 *     <li>{@link com.literature.dataset.Paper} — 单篇论文的统一实体。</li>
 *     <li>{@link com.literature.dataset.PaperDatasetLoader} — JSON/CSV 加载与 CSV 缓存加速。</li>
 *     <li>{@link com.literature.dataset.CleanData} — 清洗、占位摘要识别、日期与作者字段规范化。</li>
 *     <li>{@link com.literature.dataset.KnowledgeGraphBuilder} — 「加载 → 主题 → 向量 → Neo4j → 统计」主流程。</li>
 *     <li>{@link com.literature.dataset.MultiSourceDatasetBuilder} — 从开放 API 抓取并落盘 CSV。</li>
 *     <li>{@link com.literature.dataset.AuthorDatasetsExporter} — 从论文推导作者合作网与机构侧数据。</li>
 * </ul>
 */
package com.literature.dataset;
