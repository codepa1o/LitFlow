// 移除左侧「Global」节点标签（Neo4j Browser 执行，逐段运行即可）
// 1) 若某节点只有 :Global（汇总点），整节点删除（含关系）
MATCH (n:Global)
WHERE size(labels(n)) = 1
DETACH DELETE n;

// 2) 其余仍带 :Global 的节点（如 Paper:Global）只去掉 Global 标签，保留节点与其它标签
MATCH (n:Global)
REMOVE n:Global
RETURN count(n) AS nodesStrippedOfGlobal;

// 3) 验证：不应再出现 Global
CALL db.labels() YIELD label
WHERE label = 'Global'
RETURN label;
