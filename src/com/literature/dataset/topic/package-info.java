/**
 * 主题相关：LDA 风格主题建模、主题元数据、演化分析与可视化入口。
 * <p>
 * {@link com.literature.dataset.topic.TopicExtractor} 读取多篇 {@link com.literature.dataset.Paper}，
 * 融合标题/摘要/关键词加权文本，迭代得到文档-主题分布与主题-词分布，再与预设八大领域名称对齐。<br>
 * {@link com.literature.dataset.topic.TopicEvolution}、{@link com.literature.dataset.topic.TopicEvolutionVisualizer}
 * 与时间序列导出配合 {@link com.literature.dataset.topic.TopicEvolutionMain} 使用。<br>
 * {@link com.literature.dataset.topic.KeywordExtractor}、{@link com.literature.dataset.topic.TopicNamingEnhancer}
 * 为主题命名与展示提供辅助信号。
 */
package com.literature.dataset.topic;
