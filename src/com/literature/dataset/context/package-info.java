/**
 * 主题为粒度的检索上下文拼装（不进 Neo4j，直接扫本地论文 JSON）。
 * <p>
 * {@link com.literature.dataset.context.TopicContextService}
 * 按用户输入的关键词对论文标题、摘要、关键词打分，截取 Top-K 代表文献并拼接可读上下文文本。<br>
 * {@link com.literature.dataset.context.TopicContextResult}
 * 为一次调用返回主题名、上下文正文与代表论文列表的不可变成果对象。
 */
package com.literature.dataset.context;
