package com.literature.dataset.graph;

import com.literature.dataset.CleanData;
import com.literature.dataset.Paper;
import com.literature.dataset.topic.Topic;
import org.neo4j.driver.*;
import org.neo4j.driver.summary.SummaryCounters;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.*;
import java.util.regex.Pattern;

/**
 * Neo4j 批量导入器：把内存中的 {@link com.literature.dataset.Paper} 与
 * {@link com.literature.dataset.topic.Topic} 写成图节点与关系（Paper、Topic、Author、BELONGS_TO 等），
 * 并计算主题热度/影响、可选演化子图边，供 {@link com.literature.web.SearchServer} 的 Cypher 查询与前端可视化使用。
 */
public class Neo4jImporter implements AutoCloseable {
    private static final Logger logger = LoggerFactory.getLogger(Neo4jImporter.class);

    private final Driver driver;
    private List<Paper> papers;
    private Map<Integer, Topic> topics;

    // 8大主题颜色映射（用于可视化）
    private static final String[] TOPIC_COLORS = {
            "#FF6B6B", // 红色 - 深度学习与神经网络
            "#4ECDC4", // 青色 - 自然语言处理与大模型
            "#45B7D1", // 蓝色 - 计算机视觉与多模态
            "#96CEB4", // 绿色 - 强化学习与智能体
            "#FFE194", // 黄色 - 图神经网络与知识图谱
            "#E6B89C", // 橙色 - AI安全与可信计算
            "#C06C84", // 紫色 - 分布式与边缘计算
            "#6C5B7B"  // 深紫 - 软件工程与智能化开发
    };

    public Neo4jImporter(String uri, String user, String password) {
        this.driver = GraphDatabase.driver(uri, AuthTokens.basic(user, password));
    }

    public boolean testConnection() {
        try (Session session = driver.session()) {
            session.run("RETURN 1").single();
            logger.info("✅ Neo4j连接测试成功");
            return true;
        } catch (Exception e) {
            logger.error("❌ Neo4j连接测试失败: {}", e.getMessage());
            return false;
        }
    }

    public void setPapers(List<Paper> papers) {
        this.papers = papers;
    }

    public void setTopics(Map<Integer, Topic> topics) {
        this.topics = topics;
    }

    public void clearDatabase() {
        try (Session session = driver.session()) {
            session.executeWrite(tx -> {
                tx.run("MATCH (n) DETACH DELETE n");
                return null;
            });
            logger.info("🗑️ 数据库已清空");
        }
    }

    /**
     * 清理历史数据：删除「仅含 global 类标签」的节点（典型为旧版演示汇总点）、
     * 对其余节点仅移除 global/Global/GLOBAL 标签以保留 Paper/Author 等业务实体；
     * 分批删除演示用关系层 {@code VISUAL_REL}、{@code INTEGRATED_REL}，
     * 并去掉关系上遗留的 {@code kind = 'overview'}。
     */
    public void cleanupLegacyGlobalAndOverview() {
        try (Session session = driver.session()) {
            deleteRelationshipsInBatches(
                    session,
                    "MATCH ()-[r:VISUAL_REL]-() WITH r LIMIT $lim DELETE r RETURN count(*) AS c",
                    50_000);
            deleteRelationshipsInBatches(
                    session,
                    "MATCH ()-[r:INTEGRATED_REL]-() WITH r LIMIT $lim DELETE r RETURN count(*) AS c",
                    50_000);

            session.executeWrite(tx -> {
                tx.run("MATCH ()-[r]->() WHERE r.kind = 'overview' REMOVE r.kind");
                return null;
            });

            long deletedGlobalOnlyNodes = deleteNodesInBatches(
                    session,
                    "MATCH (n) WHERE size(labels(n)) > 0 "
                            + "AND all(l IN labels(n) WHERE toLower(l) = 'global') "
                            + "WITH n LIMIT $lim DETACH DELETE n",
                    50_000);

            long nodesWithGlobalLikeBefore = session.executeRead(tx -> {
                Result res = tx.run(
                        "MATCH (n) WHERE any(l IN labels(n) WHERE toLower(l) = 'global') RETURN count(n) AS c");
                return res.single().get("c").asLong();
            });

            int globalLabelNamesRemoved = removeAllGlobalLikeLabelsFromGraph(session);

            long globalLikeLeft = session.executeRead(tx -> {
                Result res = tx.run(
                        "MATCH (n) WHERE any(l IN labels(n) WHERE toLower(l) = 'global') RETURN count(n) AS c");
                return res.single().get("c").asLong();
            });
            if (globalLikeLeft > 0) {
                logger.warn("清理后仍有 {} 个带 global 类标签的节点；请在 Neo4j Browser 确认库名与 bolt 地址是否一致", globalLikeLeft);
            } else {
                logger.info(
                        "🧹 已删除 {} 个仅 Global 类标签节点；已从 {} 个曾带 Global 类标签的节点上剥离标签（共 {} 种标签名写法）；已清理 VISUAL_REL、INTEGRATED_REL 及 kind='overview'",
                        deletedGlobalOnlyNodes,
                        nodesWithGlobalLikeBefore,
                        globalLabelNamesRemoved);
            }
        }
    }

    /**
     * 从图库元数据中找出所有名称（忽略大小写）为 {@code global} 的标签，并依次 {@code REMOVE}，
     * 以便 Neo4j Browser 左侧「Node labels」中不再出现 Global。
     * 标签名来自 {@code CALL db.labels()}，仅剥离标签不删业务节点上除 Global 外的其它标签。
     */
    private static int removeAllGlobalLikeLabelsFromGraph(Session session) {
        List<String> labelNames = session.executeRead(tx -> {
            Result res = tx.run(
                    "CALL db.labels() YIELD label "
                            + "WHERE toLower(label) = 'global' "
                            + "RETURN label ORDER BY label");
            List<String> names = new ArrayList<>();
            while (res.hasNext()) {
                names.add(res.next().get("label").asString());
            }
            return names;
        });
        if (labelNames.isEmpty()) {
            return 0;
        }
        session.executeWrite(tx -> {
            for (String raw : labelNames) {
                String escaped = raw.replace("`", "``");
                tx.run("MATCH (n:`" + escaped + "`) REMOVE n:`" + escaped + "`");
            }
            return null;
        });
        logger.info("已从图库移除 Global 类标签名（大小写及任意写法）共 {} 种: {}", labelNames.size(), labelNames);
        return labelNames.size();
    }

    /** 反复执行「WITH … LIMIT $lim DELETE」直到没有匹配。 */
    private static void deleteRelationshipsInBatches(Session session, String cypher, int batchSize) {
        long deleted;
        do {
            deleted = session.executeWrite(tx -> {
                Result res = tx.run(cypher, Values.parameters("lim", batchSize));
                if (!res.hasNext()) {
                    return 0L;
                }
                return res.single().get("c").asLong();
            });
        } while (deleted > 0);
    }

    /**
     * 分批 {@code DETACH DELETE}，通过 {@link SummaryCounters#nodesDeleted()} 累计删除数
     *（Driver 5.x 中为 {@code int}，此处提升为 {@code long}）。
     */
    private static long deleteNodesInBatches(Session session, String cypher, int batchSize) {
        long total = 0;
        long deleted;
        do {
            deleted = session.executeWrite(tx -> {
                Result res = tx.run(cypher, Values.parameters("lim", batchSize));
                SummaryCounters cc = res.consume().counters();
                return cc != null ? (long) cc.nodesDeleted() : 0L;
            });
            total += deleted;
        } while (deleted > 0);
        return total;
    }

    public void createConstraints() {
        try (Session session = driver.session()) {
            session.executeWrite(tx -> {
                tx.run("CREATE CONSTRAINT IF NOT EXISTS FOR (p:Paper) REQUIRE p.title IS UNIQUE");
                tx.run("CREATE CONSTRAINT IF NOT EXISTS FOR (t:Topic) REQUIRE t.id IS UNIQUE");
                tx.run("CREATE CONSTRAINT IF NOT EXISTS FOR (a:Author) REQUIRE a.name IS UNIQUE");
                tx.run("CREATE CONSTRAINT IF NOT EXISTS FOR (v:Venue) REQUIRE v.name IS UNIQUE");
                tx.run("CREATE INDEX IF NOT EXISTS FOR (p:Paper) ON (p.year)");
                tx.run("CREATE INDEX IF NOT EXISTS FOR (p:Paper) ON (p.citations)");
                return null;
            });
            logger.info("🔧 约束和索引创建完成");
        }
    }

    /**
     * ==================== 图1: 作者合作网络图 ====================
     * 展示学者之间的合作关系和影响力
     */
    private void createAuthorCollaborationGraph(Session session) {
        logger.info("\n【图1/3】开始构建作者合作网络图...");
        logger.info("=".repeat(50));

        int authorCount = 0;
        int relationCount = 0;
        int topicRelationCount = 0;

        // 统计每个作者的论文数和引用数
        Map<String, AuthorStats> authorStats = new HashMap<>();
        Map<String, Set<Integer>> authorTopicMap = new HashMap<>();
        Set<String> coauthorPairs = new HashSet<>();

        // 仅统计作者共现对，不创建作者合作边
        for (Paper paper : papers) {
            List<String> authorList = parseAuthorList(paper.getAuthors());
            if (authorList.isEmpty()) {
                continue;
            }

            for (String cleanName : authorList) {
                AuthorStats stats = authorStats.getOrDefault(cleanName, new AuthorStats());
                stats.paperCount++;
                authorStats.put(cleanName, stats);

                if (paper.getTopicId() != null && paper.getTopicId() >= 0) {
                    authorTopicMap.computeIfAbsent(cleanName, k -> new HashSet<>()).add(paper.getTopicId());
                }
            }

            for (int i = 0; i < authorList.size(); i++) {
                for (int j = i + 1; j < authorList.size(); j++) {
                    String a = authorList.get(i);
                    String b = authorList.get(j);
                    String left = a.compareTo(b) <= 0 ? a : b;
                    String right = a.compareTo(b) <= 0 ? b : a;
                    coauthorPairs.add(left + "\t" + right);
                }
            }
        }
        relationCount = coauthorPairs.size();

        // 创建作者节点（带统计信息）
        session.executeWrite(tx -> {
            for (Map.Entry<String, AuthorStats> entry : authorStats.entrySet()) {
                tx.run(
                        "MERGE (a:Author {name: $name}) " +
                                "SET a.papers = $papers, " +
                                "    a.label = '学者'",
                        Values.parameters(
                                "name", entry.getKey(),
                                "papers", entry.getValue().paperCount
                        )
                );
            }
            return null;
        });
        authorCount = authorStats.size();

        // RESEARCH_WITH 仅在已有合作对上计算共享主题，避免作者全量两两组合导致 O(N^2)
        final int[] researchCounter = new int[]{0};
        session.executeWrite(tx -> {
            for (String pairKey : coauthorPairs) {
                String[] pair = pairKey.split("\t", 2);
                if (pair.length != 2) {
                    continue;
                }
                String author1 = pair[0];
                String author2 = pair[1];

                Set<Integer> topics1 = authorTopicMap.getOrDefault(author1, Collections.emptySet());
                Set<Integer> topics2 = authorTopicMap.getOrDefault(author2, Collections.emptySet());

                Set<Integer> sharedTopics = new HashSet<>(topics1);
                sharedTopics.retainAll(topics2);
                if (sharedTopics.isEmpty()) {
                    continue;
                }

                Set<Integer> unionTopics = new HashSet<>(topics1);
                unionTopics.addAll(topics2);
                double similarity = unionTopics.isEmpty() ? 0.0 : (double) sharedTopics.size() / unionTopics.size();

                List<Integer> sortedSharedTopics = new ArrayList<>(sharedTopics);
                Collections.sort(sortedSharedTopics);

                tx.run(
                        "MATCH (a1:Author {name: $author1}) " +
                                "MATCH (a2:Author {name: $author2}) " +
                                "MERGE (a1)-[r1:RESEARCH_WITH]->(a2) " +
                                "SET r1.shared_topics = $sharedTopics, " +
                                "    r1.shared_topic_count = $sharedCount, " +
                                "    r1.topic_similarity = $similarity, " +
                                "    r1.kind = 'topic_overlap' " +
                                "MERGE (a2)-[r2:RESEARCH_WITH]->(a1) " +
                                "SET r2.shared_topics = $sharedTopics, " +
                                "    r2.shared_topic_count = $sharedCount, " +
                                "    r2.topic_similarity = $similarity, " +
                                "    r2.kind = 'topic_overlap'",
                        Values.parameters(
                                "author1", author1,
                                "author2", author2,
                                "sharedTopics", sortedSharedTopics,
                                "sharedCount", sortedSharedTopics.size(),
                                "similarity", similarity
                        )
                );
                researchCounter[0] += 2;
            }
            return null;
        });
        topicRelationCount = researchCounter[0];

        logger.info("✅ 图1: 作者合作网络图构建完成");
        logger.info("   - 👥 作者节点数: {}", authorCount);
        logger.info("   - 🔗 作者共现对数(不建边): {}", relationCount);
        logger.info("   - 🧭 主题关联关系数: {}", topicRelationCount);
        logger.info("   - 特点: RESEARCH_WITH 表示研究主题重叠（含 shared_topics、topic_similarity）");
    }

    /**
     * ==================== 图2: 主题演化图 ====================
     * 展示研究主题的演化趋势和关联（8大主题）
     */
    private void createTopicEvolutionGraph(Session session) {
        logger.info("\n【图2/3】开始构建主题演化图...");
        logger.info("=".repeat(50));

        List<Topic> topicList = new ArrayList<>(topics.values());
        int relationCount = 0;

        // 创建主题节点（增强属性）
        for (int idx = 0; idx < topicList.size(); idx++) {
            Topic topic = topicList.get(idx);

            // 计算主题热度（基于论文数和引用数）
            double hotness = calculateTopicHotness(topic);

            // 确定发展趋势
            String trend = determineTopicTrend(topic);

            // 统计该主题下的论文总数
            int paperCount = countPapersInTopic(topic.getId());

            // 计算主题影响力（基于引用数）
            double influence = calculateTopicInfluence(topic);

            // 获取主题颜色
            String color = TOPIC_COLORS[idx % TOPIC_COLORS.length];

            // 获取主题名称（使用增强后的名称）
            String topicName = topic.getName() != null ? topic.getName() :
                    (topic.getTitle() != null ? topic.getTitle() : "主题" + topic.getId());

            session.executeWrite(tx -> {
                tx.run(
                        "MERGE (t:Topic {id: $id}) " +
                                "SET t.name = $name, " +
                                "    t.title = $title, " +
                                "    t.keywords = $keywords, " +
                                "    t.paperCount = $paperCount, " +
                                "    t.avgYear = $avgYear, " +
                                "    t.trend = $trend, " +
                                "    t.hotness = $hotness, " +
                                "    t.influence = $influence, " +
                                "    t.color = $color, " +
                                "    t.label = '研究主题'",
                        Values.parameters(
                                "id", topic.getId(),
                                "name", topicName,
                                "title", topic.getTitle() != null ? topic.getTitle() : topicName,
                                "keywords", String.join(", ", topic.getKeywords()),
                                "paperCount", paperCount,
                                "avgYear", topic.getAvgYear(),
                                "trend", trend,
                                "hotness", hotness,
                                "influence", influence,
                                "color", color
                        )
                );
                return null;
            });
        }

        // 创建主题演化关系（双向）
        for (int i = 0; i < topicList.size(); i++) {
            for (int j = i + 1; j < topicList.size(); j++) {
                Topic t1 = topicList.get(i);
                Topic t2 = topicList.get(j);

                double similarity = calculateTopicSimilarity(t1, t2);

                if (similarity > 0.2) { // 降低阈值，增加关系数量
                    // 根据年份判断演化方向；仅创建 EVOLVED_TO/INFLUENCED_BY，不创建 RELATED_TO
                    String relationType1;
                    String relationType2;
                    if (t1.getAvgYear() < t2.getAvgYear() - 1) {
                        relationType1 = "EVOLVED_TO";
                        relationType2 = "INFLUENCED_BY";
                    } else if (t2.getAvgYear() < t1.getAvgYear() - 1) {
                        relationType1 = "INFLUENCED_BY";
                        relationType2 = "EVOLVED_TO";
                    } else {
                        // 时间相近但语义相似：双向 RELATED_TO，属性与演化边一致，便于 Browser 总览全图
                        Set<String> sharedKeywordsPeer = findSharedKeywords(t1, t2);
                        final double simPeer = similarity;
                        final String sharedKwPeer = String.join(", ", sharedKeywordsPeer);
                        final int avgYearPeer = (int) Math.round((t1.getAvgYear() + t2.getAvgYear()) / 2);

                        session.executeWrite(tx -> {
                            tx.run(
                                    "MATCH (t1:Topic {id: $id1}) " +
                                            "MATCH (t2:Topic {id: $id2}) " +
                                            "MERGE (t1)-[r:RELATED_TO {similarity: $sim}]->(t2) " +
                                            "SET r.shared_keywords = $shared, " +
                                            "    r.year = $year, " +
                                            "    r.kind = $kind",
                                    Values.parameters(
                                            "id1", t1.getId(),
                                            "id2", t2.getId(),
                                            "sim", simPeer,
                                            "shared", sharedKwPeer,
                                            "year", avgYearPeer,
                                            "kind", "contemporary"
                                    )
                            );
                            tx.run(
                                    "MATCH (t1:Topic {id: $id1}) " +
                                            "MATCH (t2:Topic {id: $id2}) " +
                                            "MERGE (t2)-[r:RELATED_TO {similarity: $sim}]->(t1) " +
                                            "SET r.shared_keywords = $shared, " +
                                            "    r.year = $year, " +
                                            "    r.kind = $kind",
                                    Values.parameters(
                                            "id1", t1.getId(),
                                            "id2", t2.getId(),
                                            "sim", simPeer,
                                            "shared", sharedKwPeer,
                                            "year", avgYearPeer,
                                            "kind", "contemporary"
                                    )
                            );
                            return null;
                        });
                        relationCount += 2;
                        continue;
                    }

                    // 找出共享的关键词
                    Set<String> sharedKeywords = findSharedKeywords(t1, t2);
                    final double sim = similarity;
                    final String sharedKwStr = String.join(", ", sharedKeywords);
                    final int avgYear = (int)Math.round((t1.getAvgYear() + t2.getAvgYear()) / 2);
                    final String finalRelationType1 = relationType1;
                    final String finalRelationType2 = relationType2;

                    session.executeWrite(tx -> {
                        tx.run(
                                "MATCH (t1:Topic {id: $id1}) " +
                                        "MATCH (t2:Topic {id: $id2}) " +
                                        "MERGE (t1)-[r:" + finalRelationType1 + " {similarity: $sim}]->(t2) " +
                                        "SET r.shared_keywords = $shared, " +
                                        "    r.year = $year, " +
                                        "    r.kind = $kind",
                                Values.parameters(
                                        "id1", t1.getId(),
                                        "id2", t2.getId(),
                                        "sim", sim,
                                        "shared", sharedKwStr,
                                        "year", avgYear,
                                        "kind", "evolution"
                                )
                        );
                        tx.run(
                                "MATCH (t1:Topic {id: $id1}) " +
                                        "MATCH (t2:Topic {id: $id2}) " +
                                        "MERGE (t2)-[r:" + finalRelationType2 + " {similarity: $sim}]->(t1) " +
                                        "SET r.shared_keywords = $shared, " +
                                        "    r.year = $year, " +
                                        "    r.kind = $kind",
                                Values.parameters(
                                        "id1", t1.getId(),
                                        "id2", t2.getId(),
                                        "sim", sim,
                                        "shared", sharedKwStr,
                                        "year", avgYear,
                                        "kind", "evolution"
                                )
                        );
                        return null;
                    });

                    relationCount += 2; // 两个方向的关系
                }
            }
        }

        logger.info("✅ 图2: 主题演化图构建完成");
        logger.info("   - 🏷️  主题节点数: {}", topicList.size());
        logger.info("   - 🔄 演化关系数: {}", relationCount);
        logger.info("   - 特点: 不同颜色代表8大主题；EVOLVED_TO/INFLUENCED_BY 表示演化，RELATED_TO 表示同期相近主题（边属性含 similarity、shared_keywords、year、kind）");

        // 输出8大主题示例
        logger.info("\n📊 8大主题列表:");
        for (int i = 0; i < Math.min(8, topicList.size()); i++) {
            Topic t = topicList.get(i);
            logger.info("   - 主题{}: {} (热度:{}, 趋势:{})",
                    t.getId(), t.getName(),
                    String.format("%.2f", calculateTopicHotness(t)),
                    determineTopicTrend(t));
        }
    }

    /**
     * ==================== 图3: 综合知识图谱 ====================
     * 连接论文、作者、主题和会议/期刊的完整知识网络
     */
    private void createIntegratedGraph(Session session) {
        logger.info("\n【图3/3】开始构建综合知识图谱...");
        logger.info("=".repeat(50));

        int paperCount = 0;
        int authorRelationCount = 0;
        int topicRelationCount = 0;
        int venueRelationCount = 0;

        Set<String> venueNames = new HashSet<>();

        for (Paper paper : papers) {
            // 会议/期刊；时间仅由论文年份生成 publishedDate（yyyy-01-01）
            String venueName = extractVenue(paper.getSource(), paper.getUrl());
            final int paperYear = paper.getYear() != null ? paper.getYear() : 2020;
            final String publishedIso = CleanData.publicationDateFromYear(paperYear);

            venueNames.add(venueName);

            // 研究领域：优先使用主题建模结果（LDA 分配的 topicId），无有效结果时再按关键词推断
            String field;
            int fieldTopicId;
            if (paper.getTopicId() != null && paper.getTopicId() >= 0 && paper.getTopicId() < Paper.TOPIC_NAMES.length) {
                field = Paper.TOPIC_NAMES[paper.getTopicId()];
                fieldTopicId = paper.getTopicId();
            } else {
                field = detectField(paper);
                fieldTopicId = mapFieldToTopicId(field);
            }

            // 创建论文节点（增强属性，不含 venueType、不含 abstract）
            session.executeWrite(tx -> {
                tx.run(
                        "MERGE (p:Paper {title: $title}) " +
                                "SET p.year = $year, " +
                                "    p.citations = $citations, " +
                                "    p.field = $field, " +
                                "    p.fieldTopicId = $fieldTopicId, " +
                                "    p.label = '学术论文', " +
                                "    p.publishedDate = date($publishedIso) " +
                                "REMOVE p.venue",
                        Values.parameters(
                                "title", paper.getTitle(),
                                "year", paperYear,
                                "citations", paper.getCitations() != null ? paper.getCitations() : 0,
                                "field", field,
                                "fieldTopicId", fieldTopicId,
                                "publishedIso", publishedIso
                        )
                );
                return null;
            });

            paperCount++;

            session.executeWrite(tx -> {
                tx.run(
                        "MERGE (v:Venue {name: $name}) " +
                                "SET v.label = '会议/期刊' " +
                                "REMOVE v.type, v.typicalPeriod",
                        Values.parameters("name", venueName)
                );
                return null;
            });

            // 论文与会议/期刊双向：与 AUTHORED 一致，便于从 Venue 反查 Paper（可视化亦为双向）
            session.executeWrite(tx -> {
                tx.run(
                        "MATCH (p:Paper {title: $paperTitle}) " +
                                "MATCH (v:Venue {name: $venueName}) " +
                                "MERGE (p)-[r1:PUBLISHED_IN]->(v) " +
                                "SET r1.year = $year, r1.publishedDate = date($publishedIso) " +
                                "MERGE (v)-[r2:PUBLISHED_IN]->(p) " +
                                "SET r2.year = $year, r2.publishedDate = date($publishedIso)",
                        Values.parameters(
                                "paperTitle", paper.getTitle(),
                                "venueName", venueName,
                                "year", paperYear,
                                "publishedIso", publishedIso
                        )
                );
                return null;
            });

            venueRelationCount += 2;

            // 连接作者（双向）
            List<String> authors = parseAuthorList(paper.getAuthors());
            if (!authors.isEmpty()) {
                for (int i = 0; i < authors.size(); i++) {
                    String authorName = authors.get(i);

                    final int order = i + 1;
                    final String contribution = determineContribution(order, authors.size());

                    // 作者与论文双向箭头：仅用 AUTHORED，创建 (Author)-[:AUTHORED]->(Paper) 与 (Paper)-[:AUTHORED]->(Author)
                    session.executeWrite(tx -> {
                        tx.run(
                                "MATCH (p:Paper {title: $paperTitle}) " +
                                        "MATCH (a:Author {name: $authorName}) " +
                                        "MERGE (a)-[r1:AUTHORED {order: $order, contribution: $contrib}]->(p) " +
                                        "MERGE (p)-[r2:AUTHORED {order: $order, contribution: $contrib}]->(a)",
                                Values.parameters(
                                        "paperTitle", paper.getTitle(),
                                        "authorName", authorName,
                                        "order", order,
                                        "contrib", contribution
                                )
                        );
                        return null;
                    });

                    authorRelationCount += 2; // 双向两条边
                }
            }

            // 连接主题（双向）：每篇论文与 8 大主题全部建立 BELONGS_TO，概率来自主题分布或主主题默认
            for (Integer topicId : topics.keySet()) {
                double probability = 0.0;
                if (paper.getTopicDistribution() != null && topicId < paper.getTopicDistribution().length) {
                    probability = paper.getTopicDistribution()[topicId];
                }
                if (probability <= 0.0 && topicId.equals(paper.getTopicId())) {
                    probability = 0.8; // 无分布时主主题给默认概率
                }

                final double prob = probability;

                session.executeWrite(tx -> {
                    tx.run(
                            "MATCH (p:Paper {title: $paperTitle}) " +
                                    "MATCH (t:Topic {id: $topicId}) " +
                                    "MERGE (p)-[r1:BELONGS_TO {probability: $prob}]->(t) " +
                                    "MERGE (t)-[r2:BELONGS_TO {probability: $prob}]->(p)",
                            Values.parameters(
                                    "paperTitle", paper.getTitle(),
                                    "topicId", topicId,
                                    "prob", prob
                            )
                    );
                    return null;
                });

                topicRelationCount += 2;
            }
        }

        // Venue 仅保留 name、type、label，已删除 paperCount/totalCitations/avgCitations
        // （避免数据源引用数为 0 时全部为 0.0，且用户要求删除）

        logger.info("✅ 图3: 综合知识图谱构建完成");
        logger.info("   - 📄 论文节点数: {}", paperCount);
        logger.info("   - 🏢 会议/期刊节点数: {}", venueNames.size());
        logger.info("   - 👥 作者-论文关系(双向): {}", authorRelationCount);
        logger.info("   - 🏷️  论文-主题关系(双向): {}", topicRelationCount);
        logger.info("   - 📚 论文-会议关系(双向): {}", venueRelationCount);
        logger.info("   - 特点: 蓝色-论文、红色-作者、绿色-主题、紫色-会议/期刊，所有关系均为双向");
    }

    // ==================== 辅助方法 ====================

    private static class AuthorStats {
        int paperCount = 0;
    }


    private double calculateTopicHotness(Topic topic) {
        int paperCount = countPapersInTopic(topic.getId());
        double yearFactor = (topic.getAvgYear() - 2015) / 10.0;
        yearFactor = Math.max(0, Math.min(1, yearFactor));
        return Math.min(1.0, (paperCount / 100.0) * (0.5 + yearFactor));
    }

    private double calculateTopicInfluence(Topic topic) {
        int paperCount = countPapersInTopic(topic.getId());
        int totalCitations = 0;
        for (Paper paper : papers) {
            Integer tid = paper.getTopicId();
            if (tid != null && tid == topic.getId()) {
                totalCitations += paper.getCitations() != null ? paper.getCitations() : 0;
            }
        }
        double citationFactor = paperCount > 0 ? Math.log10(totalCitations + 1) / 3.0 : 0;
        return Math.min(1.0, citationFactor);
    }

    private String determineTopicTrend(Topic topic) {
        double avgYear = topic.getAvgYear();
        int currentYear = java.time.Year.now().getValue();

        if (avgYear > currentYear - 1) return "爆发式增长 🔥";
        if (avgYear > currentYear - 3) return "快速上升 📈";
        if (avgYear > currentYear - 5) return "平稳发展 📊";
        return "趋于成熟 ✅";
    }

    private int countPapersInTopic(int topicId) {
        int count = 0;
        for (Paper paper : papers) {
            if (topicId == paper.getTopicId()) {
                count++;
            }
        }
        return count;
    }

    private double calculateTopicSimilarity(Topic t1, Topic t2) {
        Set<String> keywords1 = new HashSet<>(t1.getKeywords());
        Set<String> keywords2 = new HashSet<>(t2.getKeywords());

        Set<String> intersection = new HashSet<>(keywords1);
        intersection.retainAll(keywords2);

        Set<String> union = new HashSet<>(keywords1);
        union.addAll(keywords2);

        return union.isEmpty() ? 0 : (double) intersection.size() / union.size();
    }

    private Set<String> findSharedKeywords(Topic t1, Topic t2) {
        Set<String> keywords1 = new HashSet<>(t1.getKeywords());
        Set<String> keywords2 = new HashSet<>(t2.getKeywords());
        Set<String> shared = new HashSet<>(keywords1);
        shared.retainAll(keywords2);
        return shared;
    }

    private String extractVenue(String source, String url) {
        if (source != null && !source.isEmpty()) {
            // 预印本
            if (source.contains("arXiv") || source.contains("arxiv")) return "arXiv";
            if (source.contains("medRxiv") || source.contains("medrxiv")) return "medRxiv";
            if (source.contains("bioRxiv") || source.contains("biorxiv")) return "bioRxiv";

            // 机器学习/人工智能顶会
            if (source.contains("NeurIPS") || source.contains("nips")) return "NeurIPS";
            if (source.contains("ICML")) return "ICML";
            if (source.contains("ICLR")) return "ICLR";

            // 计算机视觉顶会
            if (source.contains("CVPR")) return "CVPR";
            if (source.contains("ICCV")) return "ICCV";
            if (source.contains("ECCV")) return "ECCV";

            // 自然语言处理顶会
            if (source.contains("ACL")) return "ACL";
            if (source.contains("EMNLP")) return "EMNLP";
            if (source.contains("NAACL")) return "NAACL";

            // 数据挖掘/数据库
            if (source.contains("KDD")) return "KDD";
            if (source.contains("SIGMOD")) return "SIGMOD";
            if (source.contains("VLDB")) return "VLDB";
            if (source.contains("ICDE")) return "ICDE";

            // 顶刊
            if (source.contains("Nature") || source.contains("nature")) return "Nature";
            if (source.contains("Science") || source.contains("science")) return "Science";
            if (source.contains("Cell") || source.contains("cell")) return "Cell";

            // IEEE/ACM系列
            if (source.contains("IEEE") || source.contains("ieee")) return "IEEE Transactions";
            if (source.contains("ACM") || source.contains("acm")) return "ACM Transactions";

            // 出版商
            if (source.contains("Elsevier") || source.contains("elsevier")) return "Elsevier";
            if (source.contains("Springer") || source.contains("springer")) return "Springer";
            if (source.contains("MDPI") || source.contains("mdpi")) return "MDPI";
            if (source.contains("Frontiers") || source.contains("frontiers")) return "Frontiers";

            // 如果包含常见关键词但未匹配，返回原名称
            if (source.length() < 50) {
                return source;
            }
        }

        // 从URL中提取
        if (url != null && !url.isEmpty()) {
            if (url.contains("arxiv.org")) return "arXiv";
            if (url.contains("semanticscholar.org")) return "Semantic Scholar";
            if (url.contains("openalex.org")) return "OpenAlex";
            if (url.contains("crossref.org")) return "CrossRef";
            if (url.contains("zenodo.org")) return "Zenodo";
            if (url.contains("figshare.com")) return "Figshare";
            if (url.contains("pubmed.ncbi.nlm.nih.gov")) return "PubMed";
        }

        return "Unknown";
    }

    private String detectField(Paper paper) {
        String text = (paper.getTitle() + " " + paper.getAbstractText() + " " + paper.getKeywords()).toLowerCase();

        // 与8大主题对应
        if (text.contains("deep learning") || text.contains("neural network") ||
                text.contains("cnn") || text.contains("rnn") || text.contains("transformer") ||
                text.contains("深度学习") || text.contains("神经网络"))
            return "深度学习与神经网络";

        if (text.contains("nlp") || text.contains("language model") ||
                text.contains("bert") || text.contains("gpt") || text.contains("llm") ||
                text.contains("自然语言处理") || text.contains("大模型"))
            return "自然语言处理与大模型";

        if (text.contains("computer vision") || text.contains("object detection") ||
                text.contains("image") || text.contains("multimodal") || text.contains("vit") ||
                text.contains("计算机视觉") || text.contains("图像"))
            return "计算机视觉与多模态";

        if (text.contains("reinforcement learning") || text.contains("rl") ||
                text.contains("multi-agent") || text.contains("强化学习") || text.contains("智能体"))
            return "强化学习与智能体";

        if (text.contains("graph neural") || text.contains("gnn") ||
                text.contains("knowledge graph") || text.contains("图神经") || text.contains("知识图谱"))
            return "图神经网络与知识图谱";

        if (text.contains("adversarial") || text.contains("privacy") ||
                text.contains("explainable") || text.contains("fairness") ||
                text.contains("对抗") || text.contains("隐私") || text.contains("可解释"))
            return "AI安全与可信计算";

        if (text.contains("distributed") || text.contains("edge computing") ||
                text.contains("federated learning") || text.contains("分布式") || text.contains("边缘计算"))
            return "分布式与边缘计算";

        if (text.contains("software engineering") || text.contains("code generation") ||
                text.contains("program synthesis") || text.contains("软件工程") || text.contains("代码生成"))
            return "软件工程与智能化开发";

        // 未命中上述 8 大主题关键词时，记为「未分类」（非 8 大主题之一，fieldTopicId 为 -1）
        return "未分类";
    }

    private int mapFieldToTopicId(String field) {
        switch (field) {
            case "深度学习与神经网络": return 0;
            case "自然语言处理与大模型": return 1;
            case "计算机视觉与多模态": return 2;
            case "强化学习与智能体": return 3;
            case "图神经网络与知识图谱": return 4;
            case "AI安全与可信计算": return 5;
            case "分布式与边缘计算": return 6;
            case "软件工程与智能化开发": return 7;
            case "未分类":
            case "其他":  // 兼容旧数据
            default: return -1;
        }
    }

    private String determineContribution(int order, int totalAuthors) {
        if (order == 1) return "第一作者/核心贡献";
        if (order == totalAuthors) return "通讯作者";
        if (order <= 3) return "主要贡献者";
        return "合作作者";
    }

    /**
     * 格式化摘要写入 Neo4j：空或占位符 "No abstract available" 记为「暂无摘要」，避免英文占位符
     */
    private static String formatAbstractForNeo4j(String abstractText) {
        if (abstractText == null || abstractText.isEmpty()) return "（暂无摘要）";
        String t = abstractText.trim();
        if (t.isEmpty() || "no abstract available".equalsIgnoreCase(t)) return "（暂无摘要）";
        return t.length() <= 200 ? t : t.substring(0, 200);
    }

    /** 作者列分隔符：支持 "; "、", "、";"、","，兼容常见 CSV 作者格式 */
    private static final Pattern AUTHOR_SPLIT = Pattern.compile("\\s*[;,]\\s*");

    /**
     * 解析作者字符串为列表（支持多种分隔符），去空并 trim
     */
    private static List<String> parseAuthorList(String authorsStr) {
        List<String> list = new ArrayList<>();
        if (authorsStr == null || authorsStr.isEmpty()) return list;
        for (String s : AUTHOR_SPLIT.split(authorsStr)) {
            String name = CleanData.stripStrayEdgeQuotes(s.trim());
            if (!name.isEmpty()) list.add(name);
        }
        return list;
    }

    /**
     * 构建总览可视化关系（VISUAL_REL）
     * 说明：
     * - 不替换原始业务关系，只额外生成一层“易读关系”
     * - 目标：在 Neo4j Browser 中更直观地看清“论文-主题-作者-期刊”的主干结构
     */
    private void createVisualizationOverviewGraph(Session session) {
        logger.info("\n【增强】开始构建总览可视化关系图...");
        logger.info("=".repeat(50));

        session.executeWrite(tx -> {
            tx.run("MATCH ()-[r:VISUAL_REL]-() DELETE r");
            return null;
        });

        // 1) 作者主题关联主干（作者-作者）
        long authorLinks = session.executeWrite(tx ->
                tx.run(
                        "MATCH (a1:Author)-[r:RESEARCH_WITH]-(a2:Author) " +
                                "WHERE id(a1) < id(a2) " +
                                "MERGE (a1)-[vr:VISUAL_REL {relation:'作者合作'}]->(a2) " +
                                "SET vr.weight = coalesce(r.shared_topic_count, 1), " +
                                "    vr.detail = '共享主题数' " +
                                "RETURN count(vr) AS c"
                ).single().get("c").asLong()
        );

        // 2) 论文主主题（仅保留每篇论文概率最高的主题，减少“毛刺边”）
        long paperTopicLinks = session.executeWrite(tx ->
                tx.run(
                        "MATCH (p:Paper)-[r:BELONGS_TO]->(t:Topic) " +
                                "WITH p, t, coalesce(r.probability, 0.0) AS prob " +
                                "ORDER BY p.title, prob DESC " +
                                "WITH p, collect({topic:t, prob:prob})[0] AS top " +
                                "WHERE top IS NOT NULL " +
                                "WITH p, top.prob AS topProb, top.topic AS topTopic " +
                                "MERGE (p)-[vr:VISUAL_REL {relation:'主属主题'}]->(topTopic) " +
                                "SET vr.weight = round(topProb * 1000) / 1000.0, " +
                                "    vr.detail = '主题归属强度' " +
                                "RETURN count(vr) AS c"
                ).single().get("c").asLong()
        );

        // 3) 作者-论文（仅前三作者，避免图过密）
        long authorPaperLinks = session.executeWrite(tx ->
                tx.run(
                        "MATCH (a:Author)-[r:AUTHORED]->(p:Paper) " +
                                "WHERE coalesce(r.order, 999) <= 3 " +
                                "MERGE (a)-[vr:VISUAL_REL {relation:'作者贡献'}]->(p) " +
                                "SET vr.weight = CASE " +
                                "        WHEN coalesce(r.order, 999) = 1 THEN 1.0 " +
                                "        WHEN coalesce(r.order, 999) = 2 THEN 0.8 " +
                                "        ELSE 0.6 END, " +
                                "    vr.order = r.order, " +
                                "    vr.detail = coalesce(r.contribution, '作者贡献') " +
                                "RETURN count(vr) AS c"
                ).single().get("c").asLong()
        );

        // 4) 论文-期刊/会议
        long paperVenueLinks = session.executeWrite(tx ->
                tx.run(
                        "MATCH (p:Paper)-[:PUBLISHED_IN]->(v:Venue) " +
                                "MERGE (p)-[vr:VISUAL_REL {relation:'发表在'}]->(v) " +
                                "SET vr.weight = 1.0, " +
                                "    vr.detail = '发表关系' " +
                                "RETURN count(vr) AS c"
                ).single().get("c").asLong()
        );

        // 5) 主题-主题（合并演化/关联语义）
        long topicLinks = session.executeWrite(tx ->
                tx.run(
                        "MATCH (t1:Topic)-[r]->(t2:Topic) " +
                                "WHERE type(r) IN ['EVOLVED_TO', 'INFLUENCED_BY', 'RELATED_TO'] " +
                                "  AND coalesce(r.similarity, 0.0) >= 0.2 " +
                                "MERGE (t1)-[vr:VISUAL_REL {relation:'主题关联'}]->(t2) " +
                                "SET vr.weight = coalesce(r.similarity, 0.0), " +
                                "    vr.detail = type(r) " +
                                "RETURN count(vr) AS c"
                ).single().get("c").asLong()
        );

        logger.info("✅ 总览可视化关系图构建完成");
        logger.info("   - 作者合作可视化关系: {}", authorLinks);
        logger.info("   - 论文主主题关系: {}", paperTopicLinks);
        logger.info("   - 作者贡献关系(前三作者): {}", authorPaperLinks);
        logger.info("   - 论文发表关系: {}", paperVenueLinks);
        logger.info("   - 主题关联关系: {}", topicLinks);
        logger.info("   - 用法: Neo4j Browser 执行 MATCH (n)-[r:VISUAL_REL]->(m) RETURN n,r,m LIMIT 500");
    }

    /**
     * 构建统一关系层（UNIFIED_REL）
     * 说明：
     * - 将现有所有业务关系复制为统一关系类型 UNIFIED_REL
     * - 复制源关系的全部属性，并补充 source_type/source_element_id
     * - 作者关系（RESEARCH_WITH / AUTHORED）会自动纳入同一层
     */
    private void createUnifiedRelationshipGraph(Session session) {
        logger.info("\n【增强】开始构建统一关系图（UNIFIED_REL）...");
        logger.info("=".repeat(50));

        session.executeWrite(tx -> {
            tx.run("MATCH ()-[r:UNIFIED_REL]-() DELETE r");
            return null;
        });

        long unifiedCount = session.executeWrite(tx ->
                tx.run(
                        "MATCH ()-[r]->() " +
                                "WHERE type(r) <> 'UNIFIED_REL' " +
                                "WITH startNode(r) AS s, endNode(r) AS e, r, type(r) AS rt, elementId(r) AS rid " +
                                "MERGE (s)-[u:UNIFIED_REL {source_element_id: rid}]->(e) " +
                                "SET u += properties(r), " +
                                "    u.source_type = rt, " +
                                "    u.kind = 'all_in_one' " +
                                "RETURN count(u) AS c"
                ).single().get("c").asLong()
        );

        logger.info("✅ 统一关系图构建完成");
        logger.info("   - UNIFIED_REL 关系数: {}", unifiedCount);
        logger.info("   - 用法: Neo4j Browser 执行 MATCH (n)-[r:UNIFIED_REL]->(m) RETURN n,r,m LIMIT 800");
    }

    // ==================== 主导入方法 ====================

    public void importAll() {
        try (Session session = driver.session()) {
            logger.info("\n" + "=".repeat(70));
            logger.info("🚀 开始构建知识图谱（共3个核心图，所有关系均为双向）");
            logger.info("=".repeat(70));

            // 清空数据库
            clearDatabase();

            // 创建约束
            createConstraints();

            // 按顺序构建三个子图
            // 必须先创建作者节点，因为后面的关系会引用它们
            createAuthorCollaborationGraph(session);  // 图1: 作者合作网络

            // 然后创建主题节点
            createTopicEvolutionGraph(session);       // 图2: 主题演化图

            // 最后创建综合关系（需要作者和主题节点都已存在）
            createIntegratedGraph(session);            // 图3: 综合知识图谱

            // 已按需求移除（仅保留业务关系层，不生成演示用冗余关系）：
            // - INTEGRATED_REL 四类节点汇总层
            // - UNIFIED_REL、VISUAL_REL

            // 打印统计信息
            printStatistics();

            logger.info("\n" + "=".repeat(70));
            logger.info("✅ 知识图谱构建完成！（Author/Paper/Topic/Venue 与 AUTHORED、BELONGS_TO 等原始关系）");
            logger.info("=".repeat(70));
        }
    }

    public void printStatistics() {
        try (Session session = driver.session()) {
            logger.info("\n📊 知识图谱最终统计");
            logger.info("=".repeat(50));

            Map<String, Object> stats = session.executeRead(tx -> {
                Map<String, Object> result = new HashMap<>();

                Result authorCount = tx.run("MATCH (a:Author) RETURN count(a) as count");
                result.put("authors", authorCount.single().get("count").asLong());

                Result paperCount = tx.run("MATCH (p:Paper) RETURN count(p) as count");
                result.put("papers", paperCount.single().get("count").asLong());

                Result topicCount = tx.run("MATCH (t:Topic) RETURN count(t) as count");
                result.put("topics", topicCount.single().get("count").asLong());

                Result venueCount = tx.run("MATCH (v:Venue) RETURN count(v) as count");
                result.put("venues", venueCount.single().get("count").asLong());

                Result relationCount = tx.run("MATCH ()-[r]->() RETURN count(r) as count");
                result.put("relations", relationCount.single().get("count").asLong());

                // 获取合作关系最多的作者
                Result topAuthors = tx.run(
                        "MATCH (a:Author)-[r:RESEARCH_WITH]-() " +
                                "RETURN a.name, count(r) as total " +
                                "ORDER BY total DESC LIMIT 3"
                );
                List<Map<String, Object>> topAuthorList = new ArrayList<>();
                while (topAuthors.hasNext()) {
                    org.neo4j.driver.Record record = topAuthors.next();
                    Map<String, Object> authorInfo = new HashMap<>();
                    authorInfo.put("name", record.get("a.name").asString());
                    authorInfo.put("cooperations", record.get("total").asLong());
                    topAuthorList.add(authorInfo);
                }
                result.put("topAuthors", topAuthorList);

                // 获取最热门的主题
                Result hotTopics = tx.run(
                        "MATCH (t:Topic) RETURN t.name, t.hotness, t.paperCount " +
                                "ORDER BY t.hotness DESC LIMIT 8"
                );
                List<Map<String, Object>> hotTopicList = new ArrayList<>();
                while (hotTopics.hasNext()) {
                    org.neo4j.driver.Record record = hotTopics.next();
                    Map<String, Object> topicInfo = new HashMap<>();
                    topicInfo.put("name", record.get("t.name").asString());
                    topicInfo.put("hotness", record.get("t.hotness").asDouble());
                    topicInfo.put("paperCount", record.get("t.paperCount").asLong());
                    hotTopicList.add(topicInfo);
                }
                result.put("hotTopics", hotTopicList);

                // 获取会议/期刊（不含时间）
                Result topVenues = tx.run(
                        "MATCH (v:Venue) RETURN v.name ORDER BY v.name LIMIT 8"
                );
                List<Map<String, Object>> topVenueList = new ArrayList<>();
                while (topVenues.hasNext()) {
                    org.neo4j.driver.Record record = topVenues.next();
                    Map<String, Object> venueInfo = new HashMap<>();
                    venueInfo.put("name", record.get("v.name").asString());
                    topVenueList.add(venueInfo);
                }
                result.put("topVenues", topVenueList);

                return result;
            });

            logger.info("【节点统计】");
            logger.info("  图1 - 👥 作者节点: {} 个", stats.get("authors"));
            logger.info("  图3 - 📄 论文节点: {} 个", stats.get("papers"));
            logger.info("  图2 - 🏷️  主题节点: {} 个", stats.get("topics"));
            logger.info("  图3 - 🏢 会议/期刊节点: {} 个", stats.get("venues"));
            logger.info("  🔗 关系总数 (双向): {} 个", stats.get("relations"));

            logger.info("\n【图1亮点 - 明星学者】");
            List<Map<String, Object>> topAuthors = (List<Map<String, Object>>) stats.get("topAuthors");
            for (int i = 0; i < topAuthors.size(); i++) {
                Map<String, Object> author = topAuthors.get(i);
                logger.info("  🏆 {}: {} (合作{}次)",
                        i+1, author.get("name"), author.get("cooperations"));
            }

            logger.info("\n【图2亮点 - 8大主题热度】");
            List<Map<String, Object>> hotTopics = (List<Map<String, Object>>) stats.get("hotTopics");
            for (int i = 0; i < hotTopics.size(); i++) {
                Map<String, Object> topic = hotTopics.get(i);
                logger.info("  🔥 {}: {} (热度:{}, {}篇论文)",
                        i+1, topic.get("name"), String.format("%.2f", ((Number) topic.get("hotness")).doubleValue()), topic.get("paperCount"));
            }

            logger.info("\n【图3亮点 - 会议/期刊】");
            List<Map<String, Object>> topVenues = (List<Map<String, Object>>) stats.get("topVenues");
            for (int i = 0; i < topVenues.size(); i++) {
                Map<String, Object> venue = topVenues.get(i);
                logger.info("  📚 {}: {}", i+1, venue.get("name"));
            }

            logger.info("\n【图3亮点 - 高引用论文】");
            List<org.neo4j.driver.Record> topPapers = session.executeRead(tx ->
                    tx.run("MATCH (p:Paper) RETURN p.title, p.citations ORDER BY p.citations DESC LIMIT 3").list()
            );
            for (int i = 0; i < topPapers.size(); i++) {
                org.neo4j.driver.Record record = topPapers.get(i);
                logger.info("  📚 {}. 《{}》 - {}次引用",
                        i+1,
                        truncate(record.get("p.title").asString(), 40),
                        record.get("p.citations").asLong());
            }

            logger.info("=".repeat(50));
        }
    }

    private String truncate(String str, int maxLength) {
        if (str == null || str.length() <= maxLength) return str;
        return str.substring(0, maxLength) + "...";
    }

    public List<org.neo4j.driver.Record> runQuery(String query, Map<String, Object> parameters) {
        try (Session session = driver.session()) {
            return session.executeRead(tx -> {
                Result result = tx.run(query, parameters);
                return result.list();
            });
        }
    }

    @Override
    public void close() {
        if (driver != null) {
            driver.close();
            logger.info("Neo4j连接已关闭");
        }
    }
}