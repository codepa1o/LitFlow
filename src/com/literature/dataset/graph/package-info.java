/**
 * Neo4j 图数据库写入与维护。
 * <p>
 * {@link com.literature.dataset.graph.Neo4jImporter}
 * 在清空/约束建立后批量创建 Paper、Topic、Author（及 BELONGS_TO 等）关系，
 * 并写入热度、演化边等可视化与查询所需属性；亦提供历史 Global 演示节点清理能力。
 */
package com.literature.dataset.graph;
