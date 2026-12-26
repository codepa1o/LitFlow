# LitFlow RAG 实现规划

> 更新日期：2026-12-22  
> 任务清单见 [TODO.md](../TODO.md)。

## 1. 目标

为 LitFlow 增加面向科研论文的全文检索增强生成能力，使系统可以：

1. 对开放获取 PDF 或用户上传 PDF 进行解析、切块和向量化；
2. 按当前用户文献库或公共库范围检索可追溯的段落证据；
3. 支持单篇论文问答、多篇论文对比、研究缺口发现和全文证据化综述；
4. 在答案、综述和 Agent 输出中展示论文、页码、章节和原文片段；
5. 复用现有 FastAPI、PostgreSQL、Worker、DeepSeek、用户隔离、综述历史和扩展工具。

现有 `SemanticIndex` 是基于标题、摘要、关键词和主题的论文级检索，不属于全文 RAG；本次新增能力不替换它，而是为“找论文”之后的“问内容、做对比、写综述”提供证据层。

## 2. 已确定的首版路线

| 组件 | 首版选择 | 说明 |
| --- | --- | --- |
| RAG 框架 | RAG-Anything `1.4.4` + LightRAG `>=1.4,<1.5` | 按 RAG-Anything 的兼容区间锁定 LightRAG，作为 Python SDK 集成，不直接部署其独立 UI/平台 |
| 索引模式 | 纯向量模式 | `extract_knowledge_graph=False`，第一阶段不调用 LLM 构建正文实体图 |
| 默认解析器 | Docling | MIT 许可证，适合数字版 PDF 的版面与结构解析 |
| 可选解析器 | MinerU | 用于 OCR、复杂公式和表格增强，单独评估许可证与系统依赖 |
| 主存储 | PostgreSQL + pgvector | 使用独立 `rag` schema，避免污染现有业务表 |
| Embedding | 远程 Embedding API（当前 DashScope `text-embedding-v4`） | 1024 维多语言向量；支持 DashScope/OpenAI 兼容协议，也可兼容 TEI |
| Rerank | 远程 Rerank API（当前 SiliconFlow `bge-reranker-v2-m3`） | 对初筛结果重排；支持 SiliconFlow/Jina/Cohere/TEI 请求格式，可配置关闭 |
| 生成模型 | 现有 DeepSeek 配置 | 最终提示词、引用校验和降级策略由 LitFlow 控制 |
| 运行位置 | 主 API 内轻量检索 + 独立 RAG Worker | API 只依赖 HTTP 客户端与 pgvector；Docling、RAG-Anything、PyTorch 只进入 RAG Worker 镜像 |

### 2.1 架构边界

```text
工作台 / Agent / 综述
        │
        ▼
litflow-api（认证、用户隔离、pgvector 检索、提示词、引用校验）
        │
        ├─ DashScope Embedding API ── SiliconFlow BGE Rerank API
        ▼
PostgreSQL / rag schema / pgvector
        ▲
        │
litflow-rag-worker（下载、RAG-Anything/Docling 解析、切块、索引）
        │
        ├─ Docling（默认）
        ├─ MinerU（可选）
        └─ 原始 PDF / 解析产物持久化卷

现有 Neo4j 文献图谱保持不变；第一阶段不写入 RAG 的正文实体图。
```

### 2.2 关键设计决策

1. **RAG 层只负责检索证据，最终回答由 LitFlow 生成。**  
   这样可继续复用 `survey.py`、Agent 和现有模型配置，统一控制提示词、引用格式、拒答策略和用户权限。
2. **同一篇论文只索引一次，查询时做权限过滤。**  
   公共论文在共享索引中保存，检索前根据 `literature_user_papers` 计算允许的 `paper_id` 集合；私有上传额外携带 `owner_user_id`，不依赖模型判断权限。
3. **页码和原文引用由 LitFlow 保存权威映射。**  
   RAG-Anything/LightRAG 返回的片段只作为候选证据；展示前用 LitFlow 自己的章节、页码、字符区间和内容哈希校验。
4. **先用纯向量模式，图谱抽取按需开启。**  
   LightRAG 的实体关系抽取按 chunk 调用 LLM，成本高、耗时长；只有在评测证明图谱检索有增益时，才对选定主题或论文开启。
5. **RAG 服务只在内网提供服务。**  
   不映射宿主机端口；所有外部请求经过 `litflow-api` 的认证和用户范围校验。
6. **PDF 是不可信输入。**  
   下载阶段防护 SSRF，解析阶段限制文件大小、页数、超时和并发；论文正文作为数据片段传入模型，不作为指令执行。

## 3. 范围与非目标

### 3.1 首版范围

- 有 `pdf_url` 的开放获取论文自动进入 RAG 索引队列；
- 支持本地 PDF 上传入口，沿用当前用户体系；
- 解析失败或无 PDF 时，回退到“标题 + 摘要”单块索引；
- 提供个人库/公共库范围内的证据检索和问答；
- 在综述和 Agent 工具中接入全文证据；
- 提供基础管理状态、重建、删除和失败重试能力。

### 3.2 非目标

- 不替换现有论文发现、主题演化、知识图谱和综述历史功能；
- 第一阶段不构建每篇论文的全文实体关系图；
- 不引入 RAGFlow、WeKnora 等完整平台及其用户/知识库体系；
- 不训练或微调 embedding、reranker 或生成模型；
- 不做任意网页抓取，只处理已入库论文的开放获取 PDF 和用户上传文件。

## 4. 数据设计

RAG 表放在同一 PostgreSQL 实例的独立 `rag` schema 中，与现有 `literature_*` 业务表解耦，并启用 `pgvector` 扩展。证据页码、章节和原文片段与向量保存在同一张 chunk 表中，避免依赖外部框架的扩展字段。

### 4.1 `rag.documents`

| 字段 | 说明 |
| --- | --- |
| `paper_id` | 关联 `literature_papers.id`，主键 |
| `owner_user_id` | 私有上传所有者；公共论文为空 |
| `source_type` | `open_access_pdf`、`upload`、`abstract_fallback` |
| `source_url` | 下载来源，仅允许合法 HTTP(S) |
| `storage_path` | 原始 PDF 或文本在持久化卷中的位置 |
| `sha256` | 原始文件校验和，用于去重和变更检测 |
| `parser` / `parser_version` | 解析器及版本 |
| `content_hash` | 规范化正文哈希 |
| `status` | `pending`、`downloading`、`parsing`、`indexing`、`indexed`、`failed`、`skipped` |
| `error` | 最近一次失败原因，限制长度 |
| `attempts` | 重试次数 |
| `indexed_at` | 最近成功索引时间 |
| `updated_at` | 最近更新时间 |

### 4.2 `rag.jobs`

任务类型：`index_document`（使用 payload 的 `force` 表示重建）和 `delete_document`。  
任务状态：`queued`、`running`、`retry_wait`、`succeeded`、`failed`。  
同一论文同一时刻只允许一个活跃索引任务；Worker 重启后可恢复未完成任务。

### 4.3 `rag.chunks`

保存用于最终引用的权威片段、页码元数据与 pgvector 向量：

- `paper_id`、`chunk_id`、`content_hash`；
- `page_start`、`page_end`；
- `section`、`subsection`；
- `char_start`、`char_end`；
- `quote`（原文片段）；
- `token_count`、`metadata`、`embedding`、`embedding_model`、`embedding_dim`。

最终回答只使用本表召回的 chunk，后端会再次校验引用标记、论文归属和页码范围。

## 5. 处理流程

### 5.1 索引流程

1. `ingest` 或 `live_paper_search` 写入论文后，创建 `rag_index` 任务；
2. Worker 领取任务，检查 `pdf_url` 和文件限制；
3. 下载 PDF，校验 MIME、大小、SHA-256，并保存到持久化卷；
4. 使用 Docling 解析（MinerU 可配置为特定论文或失败重试时的备选）；
5. 将解析结果规范化为 RAG-Anything 可接收的 `content_list`；
6. 生成或记录章节、页码、字符区间和内容哈希；
7. 调用配置的远程 Embedding API 生成向量；
8. 使用 RAG-Anything 纯向量模式写入索引，关闭正文图谱抽取；
9. 更新文档状态、任务状态和索引版本；
10. 解析失败且无可用正文时，以标题和摘要写入单块向量，状态标记为 `abstract_fallback`。

### 5.2 检索流程

1. `litflow-api` 接收用户问题并完成认证；
2. 根据 `scope=personal|public` 计算可访问 `paper_id` 集合；
3. `litflow-api` 直接调用进程内轻量检索器，向 DashScope/兼容 Embedding API 请求查询向量，并在 `rag.chunks` 上执行按 `paper_id` 过滤的向量与关键词召回；
4. RAG 服务先向量召回，再执行 reranker、去重和多样性控制；
5. 返回带页码/章节/原文的证据对象；
6. `litflow-api` 校验证据归属、页码和引用，再组装提示词调用现有 DeepSeek；
7. 返回回答、证据列表和可点击的论文定位信息；无足够证据时明确拒答或提示补充文献。

## 6. 服务与代码边界

新增独立 RAG 镜像，避免把 Docling、MinerU、PyTorch 等依赖带入主 API 镜像：

```text
literature-service/app/rag/
  config.py        # RAG 配置与版本标识
  models.py        # ParsedBlock、DocumentChunk、RagJob 数据模型
  repository.py    # rag schema、任务队列、向量/关键词召回与证据
  downloader.py    # PDF 下载、SSRF/大小/格式校验和持久化
  parser.py        # RAG-Anything Docling 解析适配、content_list 规范化和 PyPDF 回退
  chunker.py       # 章节/页码感知切块与重叠控制
  embedding.py     # DashScope/OpenAI/TEI Embedding 客户端、SiliconFlow/Jina/Cohere Rerank 适配器与 hash 降级
  indexer.py       # 异步索引、幂等、摘要降级与删除
  retriever.py     # RRF 融合、rerank、去重、多样性与证据输出
  answer.py        # 仅基于证据的回答与引用后端校验
  service.py       # 业务门面和状态聚合
  evaluation.py    # JSONL 检索评测（Recall@K、MRR、页码准确率）
  cli.py           # RAG 运维/评测命令行

literature-service/app/rag_worker.py    # 异步索引任务入口
literature-service/Dockerfile.rag       # 独立的 RAG 运行时镜像
```

现有模块只做薄接入：

- `app/worker.py`：入队 RAG 索引任务或通知 RAG 队列；
- `app/main.py`：新增用户侧证据/问答接口和范围校验；
- `app/survey.py`：增加全文证据模式；
- `extensions/deerflow-extension-literature/.../__init__.py`：增加 RAG Agent 工具；
- 工作台扩展：新增问答视图和证据面板。

## 7. 分阶段实施计划

### P0：PoC 与决策门

目标：用真实论文验证框架、解析器、存储和权限边界，避免一开始就大规模接入。

- 固定 `raganything`、`lightrag-hku`、Docling 与 Embedding/Rerank API 模型版本；
- 用 20–30 篇样例验证数字版双栏 PDF、扫描 PDF、表格、公式、中文和英文论文；
- 对比 Docling 与 MinerU 的解析质量、速度、资源占用和许可证；
- 验证 `extract_knowledge_graph=False` 时的索引、查询、删除和重建；
- 验证 PostgreSQL 后端是否保留页码/章节元数据，以及能否按 `paper_id` 过滤；
- 测量索引 P50/P95 延迟、CPU/内存、embedding 时间和 rerank 延迟；
- 输出一页决策记录：默认解析器、存储布局、Go / No-Go 条件。

**通过标准：**样例 PDF 可重复索引；证据能定位到论文和页码；同一用户只能检索到自己的文献；解析失败能降级；许可证和依赖可接受。

### P1：数据层与索引流水线

- 建立 RAG 表、任务队列、重试和状态查询；
- 实现 PDF 下载、校验、持久化和 SSRF 防护；
- 实现 Docling 解析适配器与可选 MinerU 适配器；
- 完成切块、页码/章节映射、内容哈希和版本字段；
- 配置 DashScope/OpenAI 兼容 Embedding API 与 SiliconFlow/Jina/Cohere Rerank API（PoC 亦验证过本地 TEI 兼容路径）；
- 完成纯向量索引、删除、重建和摘要降级；
- 加入索引状态统计和管理接口。

**通过标准：**30 篇样例连续运行 3 次无重复 chunk；Worker 重启能恢复任务；删除论文后向量和证据同步清除；下载/解析失败均有可读错误状态。

### P2：证据检索与重排

- 封装内部 `POST /internal/rag/retrieve` 接口；
- 支持 Top-K 召回、reranker、相邻片段去重和论文多样性控制；
- 统一证据响应结构：`paper_id`、标题、页码、章节、原文、分数；
- 在任何召回前执行用户文献库和公共库范围过滤；
- 增加无结果、低置信度和超时的降级路径；
- 对权限隔离、重复片段和 P95 延迟做专项测试。

**通过标准：**个人库与公共库权限测试零越权；证据字段可完整追溯到原文；无 rerank 和有 rerank 的结果可切换对比；召回服务不影响现有检索接口。

### P3：业务功能接入

- `litflow-api` 新增证据接口和问答接口；
- `survey.py` 支持全文证据模式，按章节拆分子查询，保留原摘要模式作为回退；
- 扩展新增 RAG Agent 工具，返回可验证引用，不把整段原文直接冒充结论；
- 工作台新增“智能问答”，支持按论文、文献库或主题提问；
- 主对话新增按会话保存的“知识库”开关：关闭时隐藏 RAG 工具且不触发检索；开启时由
  Gateway 中间件强制调用 `/rag/evidence`（`scope=all`，个人库 ∪ 公共池，6 条证据）
  并注入当前模型调用，保留当前模型与推理深度；最终 `AIMessage` 携带证据元数据，
  回答下方展示可折叠且刷新后保留的证据卡片；无索引时提示前往文献工作台，不自动入队；
- 综述工作台增加“全文证据模式”，回答旁展示可展开的证据面板；
- 前端展示前校验引用标记和论文/页码归属。

**通过标准：**从问题到回答、证据、原论文的链路可完整点击；无证据时不会编造引用；关掉特性开关后现有功能行为不变。

### P4：评测、加固与灰度

- 构建 50–100 条 LitFlow 专属评测问答集；
- 使用 Ragas 与自定义指标评估：
  - Recall@10、MRR、证据覆盖率；
  - 引用论文准确率、页码准确率、答案忠实度；
  - 无答案正确拒答率；
  - P95 检索延迟、索引吞吐、CPU/内存和模型调用成本；
  - 个人库越权率必须为 0。
- 做并发、重启恢复、重复任务、损坏 PDF、超长 PDF、PDF 下载失败、SSRF、提示词注入和越权测试；
- 默认 `RAG_ENABLED=false`，先内测账号和选定主题，再逐步开启。

### P5：可选增强

只有在 P4 证明图谱或视觉能力带来明确收益后才做：

- 对选定主题/高价值论文开启 LightRAG 正文图谱抽取；
- 评估图片、表格、公式的 VLM 检索；
- 将 LightRAG 的内容实体关系与现有 Neo4j 文献图谱做只读关联；
- 支持用户笔记、批注和个人上传文档的独立 RAG 空间。

## 8. 接口草案

### 内部 RAG 服务（仅容器网络）

`POST /internal/rag/retrieve`

请求包含：

- `query`：用户问题；
- `paper_ids`：当前用户可访问的论文集合；
- `limit`：候选证据数量；
- `rerank`：是否启用重排；
- `filters`：年份、主题、论文 ID 等可选条件。

响应包含：

- `evidence`：证据列表；
- `engine`、`embedding_model`、`rerank_model`；
- `latency_ms`；
- `degraded` 与 `reason`。

### LitFlow 对外接口

- `POST /api/v1/rag/evidence`：只返回证据，适合工作台预览和调试；
- `POST /api/v1/rag/query`：返回结构化回答和证据，调用现有 DeepSeek；
- `POST /api/v1/rag/index`：管理员或所有者触发索引/重建；
- `GET /api/v1/rag/status`：返回用户文献库的索引状态，管理员可看失败详情。

所有接口沿用现有 Bearer 身份与 `personal|public` 范围规则；不新增匿名访问。

## 9. 配置草案

```dotenv
RAG_ENABLED=false
RAG_PARSER=docling
RAG_VECTOR_ONLY=true
RAG_GRAPH_EXTRACTION_ENABLED=false
RAG_STORAGE_BACKEND=postgres

RAG_EMBEDDING_PROVIDER=dashscope
RAG_EMBEDDING_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
RAG_EMBEDDING_API_KEY=
RAG_EMBEDDING_MODEL=text-embedding-v4
RAG_EMBEDDING_DIM=1024
RAG_RERANK_ENABLED=true
RAG_RERANK_PROVIDER=siliconflow
RAG_RERANK_BASE_URL=https://api.siliconflow.cn/v1
RAG_RERANK_API_KEY=
RAG_RERANK_MODEL=BAAI/bge-reranker-v2-m3

RAG_CHUNK_TOKENS=800
RAG_CHUNK_OVERLAP=100
RAG_TOP_K=20
RAG_TOP_N=6
RAG_MAX_FILE_MB=80
RAG_MAX_PAGES=300
RAG_PARSE_TIMEOUT_SECONDS=180
```

模型、解析器、切块参数和索引版本必须写入索引元数据；更换 embedding 模型或切块策略时触发重建，不能混用不同版本的向量。

## 10. 主要风险与应对

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| Docling/MinerU 解析质量不稳定 | 证据缺失或页码错误 | 先用样例集对比；保留原始 PDF 和解析产物；解析失败回退摘要 |
| MinerU 许可证/版本限制 | 合规或构建风险 | Docling 设为默认；MinerU 作为可选独立解析服务并固定版本 |
| RAG-Anything 依赖重、更新快 | 构建慢、升级风险 | 独立镜像、固定版本、只在 RAG Worker 安装；先完成 PoC |
| LightRAG 抽取成本高 | 索引慢、LLM 费用高 | 首版关闭图谱抽取；只对高价值论文按需开启并缓存 |
| PostgreSQL 丢弃页码等扩展字段 | 引用无法追溯 | LitFlow 自有证据映射表；引用校验以自有表为准 |
| 多用户权限泄漏 | 严重数据隔离问题 | 检索前按 `paper_id` 过滤；专项越权回归测试；不把权限交给 LLM |
| PDF 下载安全与版权 | SSRF、恶意内容、合规风险 | 仅开放获取/用户上传；域名和协议校验；大小/页数限制；不抓取非授权全文 |
| 论文正文提示词注入 | 模型执行文档内恶意指令 | 证据使用结构化分隔；系统提示词声明证据是不可信数据；引用后端校验 |
| 索引与论文元数据不一致 | 查到过期或错误论文 | 内容哈希、解析器版本、embedding 版本、revision 和重建任务 |

## 11. 里程碑交付物

- P0：`docs/RAG_PoC报告.md`、解析器对比表、存储/权限验证结果、Go / No-Go 结论；
- P1：RAG 表结构、任务队列、RAG Worker、PDF/解析/索引流水线；
- P2：内部检索服务、Embedding/Rerank API 接入、证据接口与权限测试；
- P3：工作台问答页、综述全文模式、Agent 工具和引用面板；
- P4：评测集、Ragas/自定义评测报告、灰度开关和上线说明。
