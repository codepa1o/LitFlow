/**
 * Web 演示层：仅依赖 JDK HttpServer + Neo4j Driver，无 Spring。
 * <p>
 * {@link com.literature.web.SearchServer}
 * 注册多条路由：Neo4j 关键词聚合、语义检索、主题上下文、综述草稿、主题演化 CSV 转 JSON、
 * 可选静态资源（{@code search.html}、{@code echarts.min.js}）。本包不修改核心数据集逻辑，
 * 只编排已有 {@code dataset}、{@code embedding}、{@code context}、{@code survey} 组件。
 */
package com.literature.web;
