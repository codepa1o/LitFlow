# LitFlow TODO

> 更新日期：2026-12-22  
> 详细设计见 [RAG 实现规划](docs/RAG实现规划.md)，验证结果见 [RAG PoC 报告](docs/RAG_PoC报告.md)。

## 当前优先：论文全文 RAG

### 已确定的路线

- [x] 完成 GitHub 与官方文档调研，比较 RAG-Anything、LightRAG、RAGFlow、WeKnora、LlamaIndex、Haystack、GraphRAG 等方案。
- [x] 确定首版技术路线：**RAG-Anything（纯向量模式）+ Docling + PostgreSQL/pgvector + 远程 Embedding/Rerank API + 现有 DeepSeek**；当前运行配置为 DashScope `text-embedding-v4` + SiliconFlow `BAAI/bge-reranker-v2-m3`。
- [x] 确定集成边界：RAG 作为 `literature-service` 内部能力接入 Worker、综述、Agent 工具和工作台，不引入独立 RAG 平台，不重复实现用户与知识库体系。
- [x] 完成 P0 PoC 并通过 Go / No-Go 评审。

### P0：方案验证

- [x] 固定并验证 `raganything==1.4.4`、`lightrag-hku==1.4.16`、Python 3.12、`docling==2.159.1` 与 CPU PyTorch 的兼容性。
- [x] 用多页 PDF、Markdown、缺失 `pdf_url` 的摘要回退样本完成解析、页码、章节与降级验证，并准备 50 条种子评测集。
- [x] 确定 Docling 为默认解析器、PyPDF 为轻量回退、MinerU 作为可选适配器不纳入默认镜像；记录许可证与资源约束。
- [x] 验证纯向量模式：关闭正文图谱抽取，只使用 chunk 向量/关键词证据。
- [x] 验证 PostgreSQL `rag.documents/rag.jobs/rag.chunks` 稳定保留 `paper_id`、页码、章节、字符区间与内容哈希。
- [x] 验证检索前按当前用户可访问 `paper_id` 过滤，个人库与公共库不串数据。
- [x] 测量远程 Embedding、reranker、索引与查询的延迟和资源消耗；PoC 阶段同时验证过本地 BGE-M3/TEI 路径。
- [x] 输出 PoC 结论、资源建议、已知限制与 Go / No-Go 条件。

### P1：数据层与索引流水线

- [x] 新增 `rag.documents`、`rag.jobs`、`rag.chunks`、pgvector 扩展、索引和中文表注释。
- [x] 新增 `litflow-rag-worker` 独立镜像与异步消费者，支持 `index_document`（含强制重建）和 `delete_document`。
- [x] 实现开放获取 PDF 下载：大小限制、超时、重试、MIME/PDF magic 校验、SHA-256 去重、SSRF 防护和失败降级。
- [x] 实现原文、解析产物与模型缓存持久化卷，容器重启后可复用。
- [x] 接入 Docling（RAG-Anything `DoclingParser`）并统一为 `content_list`；保留 MinerU 可选适配器与 PyPDF 回退。
- [x] 实现章节/页码感知切块，保留 `paper_id`、页码、章节、字符区间、内容哈希与版本。
- [x] 接入 DashScope/OpenAI 兼容 Embedding API（当前为 `text-embedding-v4`，1024 维），支持批量、429/5xx 重试、维度校验与模型版本标识；本地 TEI 仅作为可选兼容 provider。
- [x] 将向量写入 PostgreSQL `rag.chunks`；无 PDF 或解析失败时回退“标题 + 摘要”单块索引。
- [x] 实现任务幂等、失败重试、Worker 重启恢复、索引删除、重建和 `storage_path/owner` 继承。
- [x] 增加索引状态、任务统计、上传、删除与重建接口。

### P2：证据检索与重排

- [x] 封装 RAG 证据检索服务，生成由 LitFlow 控制，RAG 层只返回证据。
- [x] 实现向量召回 Top-K、关键词召回、RRF 融合、reranker、重复片段去重与论文多样性控制。
- [x] 证据对象统一返回 `paperId`、`chunkId`、标题、页码、章节、原文片段、分数与来源类型。
- [x] 在 SQL 检索前应用个人库/公共池范围过滤，私有上传按 `owner_user_id` 隔离。
- [x] 增加无证据、Embedding 不可用、reranker 不可用与 LLM 不可用时的明确降级响应。
- [x] 完成检索延迟、页码召回、权限隔离、引用清理和重复片段测试。

### P3：LitFlow 业务集成

- [x] 新增 `POST /api/v1/rag/evidence`；保留现有 `/api/v1/search/semantic` 作为论文发现接口。
- [x] 新增 `POST /api/v1/rag/query`，统一组装提示词、调用现有 DeepSeek 并返回 `[E#]` 引用证据。
- [x] 改造 `survey.py`：增加全文证据模式，无全文/RAG 未启用时自动回退摘要模式。
- [x] 在 `extensions/deerflow-extension-literature` 增加 `literature_rag_answer` Agent 工具和全套 RAG 后端动作。
- [x] 工作台新增“智能问答”页签，支持索引状态、批量索引、PDF/TXT/Markdown 上传、问答与证据卡片。
- [x] 综述工作台增加“全文证据模式”开关和全文证据面板。
- [x] 所有引用在展示前由后端校验，非法 `[E#]` 标记被移除并返回校验结果。

### P4：评测、上线与加固

- [x] 建立 50 条种子评测集 `data/eval/rag_eval_cases.jsonl`（单篇、同主题多篇、无答案），并提供可重复生成脚本。
- [x] 实现自定义离线评测 `app/rag/evaluation.py` 与 CLI，覆盖 Recall@K、MRR、页码引用准确率、延迟、降级；3 条 PDF 页码评测全部为 1.0。
- [x] 完成解析失败/超时重试、SSRF、PDF 格式与大小、提示词注入、权限 scope、引用清理和 Worker 重试测试。
- [x] 实现 `RAG_ENABLED`、`RAG_VECTOR_ONLY`、`RAG_GRAPH_EXTRACTION_ENABLED` 等灰度/扩展开关。
- [ ] 可选：在生产环境执行 1225 篇全量远程 Embedding 消化、并发压测与 P95/长稳报告。
- [ ] 可选：安装并接入 Ragas 生成额外评测报告（当前评测使用自定义指标 harness）。
- [ ] 可选 P5：在选定高价值主题上启用 LightRAG 正文图谱抽取、图片/表格 VLM 检索；与现有 Neo4j 文献图谱保持只读关联。

## 暂不做

- 不把 RAGFlow 或 WeKnora 作为首版核心平台依赖。
- 不在第一阶段为每篇论文自动构建 LLM 实体关系图。
- 不为每个用户重复索引同一篇公共论文。
- 不用 MinerU 作为唯一解析器，不把自定义许可证组件作为默认强依赖。
- 不将 RAG 服务的端口直接暴露到宿主机公网。
