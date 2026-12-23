# LitFlow 全文 RAG PoC 报告

> 验证日期：2026-12-22  
> 对应规划：[RAG 实现规划](RAG实现规划.md)  
> 任务清单：[TODO.md](../TODO.md)

> **运行配置更新（2026-12-22）：**当前部署已切换为 **DashScope
> `text-embedding-v4` + SiliconFlow `BAAI/bge-reranker-v2-m3` 远程 API**，
> 本地 `litflow-embedding` / `litflow-reranker` 容器及其模型缓存卷已移除。
> 下列本地 BGE-M3/TEI 数据保留作为 PoC 阶段验证记录；远程 API 路径已完成真实
> 向量、重排和索引重建验证。

## 1. 结论

P0 验证通过，Go：采用 **RAG-Anything 纯向量模式 + Docling + PostgreSQL/pgvector +
BGE-M3 + reranker + 现有 DeepSeek** 作为 LitFlow 首版全文 RAG 路线。

本次不是只做接口包装，而是在真实容器、真实 PostgreSQL/pgvector、真实 BGE-M3
TEI 服务、真实 Docling 解析和真实 DeepSeek 调用上跑通了完整链路：

- Markdown/PDF 上传、异步排队、解析、切块、BGE-M3 向量化、落库；
- 3 页 PDF 输出 3 个章节块，分别保留第 1/2/3 页与标题 / 2 Related Work / 3 Methods；
- 混合召回 `vector+lexical+rerank`，返回论文、页码、章节、原文和分数；
- DeepSeek 基于证据回答，后端校验并保留有效 `[E#]` 引用；
- 综述全文模式返回 `ragAugmented=true`、全文证据与结构化草稿；
- Gateway 扩展动作和 `literature_rag_answer` 工具能真实调用 RAG API；
- 个人库权限过滤在 SQL 召回前生效，公共范围只允许无所有者文档。

## 2. 实际验证环境

| 组件 | 实际版本/配置 |
| --- | --- |
| Python | 3.12 |
| RAG-Anything | `1.4.4` |
| LightRAG | `1.4.16` |
| Docling | `2.159.1` |
| PyTorch | `2.16.0+cpu` |
| PostgreSQL | `pgvector/pgvector:pg16`，`vector 0.8.4` |
| Embedding | TEI `cpu-1.8` + `BAAI/bge-m3`，1024 维 |
| Reranker | 生产默认配置为 `BAAI/bge-reranker-v2-m3`；本机 `.env` 因 Hugging Face 大权重下载不稳定，切换为同接口的 `cross-encoder/ms-marco-MiniLM-L6-v2` |
| 生成模型 | 现有 `deepseek-chat` 配置 |
| RAG Worker | 独立 `Dockerfile.rag` 镜像，不污染轻量 API 镜像 |
| 存储 | PostgreSQL `rag` schema：`rag.documents`、`rag.jobs`、`rag.chunks` |

说明：RAG-Anything `1.4.4` 的官方兼容范围是 `lightrag-hku<1.5`，实际解析到
`1.4.16`，不能强制升级到 LightRAG `1.5.x`。RAG Worker 镜像采用
`raganything --no-deps` + 显式安装 LightRAG/Docling/PyPDF 的方式，避免自动引入
MinerU 和 CUDA 依赖；PyTorch 固定从 CPU 索引安装。

## 3. 解析与索引验证

### 3.1 PDF 解析

构造了 3 页测试 PDF，包含标题、摘要、Related Work、表格文本、Methods 和
Reciprocal Rank Fusion 段落，通过 `/api/v1/rag/upload` 上传：

- 首次 Docling 解析需要下载 `docling-layout-heron` 与 Docling tableformer 模型，
  180 秒解析超时触发后任务自动回退重试；
- 第二次重试命中模型缓存，4.19 秒完成解析；
- 索引最终记录 `parser=rag-anything+docling`、`source_type=upload`；
- 生成 3 个 chunk，页码与章节分别为：
  - `page_start=1`，section=`Graph Retrieval for Scientific Evidence`
  - `page_start=2`，section=`2 Related Work`
  - `page_start=3`，section=`3 Methods`
- 章节标题在 Docling `content_list` 中不带 `text_level`，且会重复出现；解析适配器
  对连续重复短标题与编号标题做保守识别和去重，没有修改原 PDF 或框架源码。

重索引验证同样通过：`/api/v1/rag/index` 的 `reindex=true` 会复用
`rag.documents.storage_path` 和 `owner_user_id`，不误走摘要回退。

### 3.2 Markdown 与摘要回退

- Markdown 上传件可识别一级/二级标题，生成 section=`Graph RAG Test`、
  subsection=`Methods` 的 chunk；
- 没有全文/解析失败的论文使用“标题 + 摘要”生成单块索引，`source_type` 与
  `parser` 均标记为 `abstract_fallback`；
- 空 PDF 地址、无效 PDF、非 PDF 内容和超限文件均有明确失败或降级路径。

### 3.3 PDF 下载与安全

- 仅允许 HTTP(S) 开放获取 PDF；
- 重定向逐跳校验 DNS/IP，拒绝 loopback、私网、链路本地和保留地址；
- 默认最大 80 MB、300 页、180 秒解析超时；
- 校验 PDF magic、SHA-256 去重并持久化到 `rag_storage` 命名卷；
- 原始文档与解析模型缓存均使用 Docker 命名卷，容器重建后可复用。

## 4. 检索、重排与回答验证

实际 API 结果：

| 场景 | 引擎 | 结果 |
| --- | --- | --- |
| BGE-M3 查询“reciprocal rank fusion improves robustness” | `vector+lexical` | 命中上传文档，无降级，约 195 ms |
| 开启重排 | `vector+lexical+rerank` | 同类查询约 303–400 ms，Top-1 相关度约 0.993 |
| PDF 页码问答 | `vector+lexical+rerank` + DeepSeek | 回答正确引用第 3 页 Methods 的 `[E1]` |
| 无证据/模型未配置 | 降级 | 返回明确拒答或证据整理稿，不编造引用 |
| 单次 DeepSeek 瞬时失败 | 降级 | 返回证据整理结果并标记 `degraded`，重试后恢复 |

证据字段统一包含：`refId`、`paperId`、`chunkId`、`title`、`authors`、`year`、
`venue`、`url`、`pdfUrl`、`doi`、`pageStart`、`pageEnd`、`section`、`subsection`、
`quote`、`score`、`vectorScore`、`lexicalScore`、`rerankScore`、`sourceType`。

后端 `sanitize_answer_citations` 会移除模型输出中不存在的 `[E99]` 类引用，并返回
`citedRefIds` / `invalidCitations`；知识图谱和 RAG 使用的论文权限都先由服务端
解析可信用户，不接受前端伪造用户 ID。

## 5. 业务集成验证

### 综述全文模式

调用 `POST /api/v1/survey-draft`，`fulltext=true`：

- `rag.used=true`、`rag.evidenceCount=6`；
- 返回 `ragAugmented=true`、`fulltextEvidence` 和结构化综述草稿；
- 无全文证据时自动回退原摘要上下文，旧测试不受影响。

### Gateway 扩展与 Agent

- `literature_rag_answer` 工具注册成功；
- 通过 `LiteratureClient.action("rag_answer", ...)` 实际调用：
  - 返回回答并引用 `[E1]`；
  - 证据定位到 `p.3 / 3 Methods`；
- 扩展动作包含 `rag_status`、`rag_index`、`rag_upload`、`rag_evidence`、
  `rag_answer`；
- 工作台打包模块新增“智能问答”页签，支持状态、批量索引、上传PDF/文本、问答、
  rerank 开关与证据卡片；综述页增加全文证据开关。

## 6. 评测结果

使用真实索引的 3 页 PDF 和 3 条带页码真值的问题运行自定义评测：

```text
recallAtK=1.0
mrr=1.0
pageCitationAccuracy=1.0
meanLatencyMs=172.33
degraded=0
```

此外新增：

- 自定义离线评测模块 `app/rag/evaluation.py`：Recall@K、MRR、页码引用准确率、
  延迟和降级统计；
- `literature-service/scripts/build_rag_eval_dataset.py`：从种子语料可重复生成
  50 条单篇/多篇/无答案评测 JSONL，已生成到 `data/eval/rag_eval_cases.jsonl`；
- 自动化测试 **47 passed**：覆盖向量降级、章节页码切块、RAG-Anything 重复标题
  规范化、下载 SSRF/格式校验、混合融合/重排、引用清理、索引幂等、全文综述、
  Worker 重试、权限 scope 与提示词注入防护。

当前未在本地将 1225 篇种子论文全部跑一遍 BGE-M3 索引（会占用较长时间和模型/CPU
资源）；50 条评测集与评测入口已准备好，可在选定文献库上执行。

## 7. P5 可选增强结论

首版默认保持纯向量模式，以下能力作为可选扩展保留，不阻塞上线：

- **LightRAG 正文图谱抽取**：代码已保留 `RAG_GRAPH_EXTRACTION_ENABLED` 与
  `RAG_VECTOR_ONLY` 配置边界；首版不启用，因为会显著增加 LLM 调用成本。
- **图片/表格/公式**：解析层会把 table、equation、figure caption 转为可检索文本；
  图像级 VLM 检索、跨模态图像向量暂未启用。
- **Neo4j 文献图谱关联**：RAG 结果保留 `paperId`，继续只读复用现有文献图谱；
  两套图谱不混写。MinerU 仅保留可选解析适配器，不纳入默认镜像以控制镜像体积和
  自定义许可证风险。

## 8. 资源配置建议

- 仅启用 RAG-Anything/Docling Worker 和 BGE-M3：建议至少 16 GB 内存；
  本机 BGE-M3 常驻约 7 GB，RAG Worker 解析时约 0.6–1 GB；
- 同时启用 reranker 时建议再预留 1–2 GB；BGE-M3 与 reranker 都不支持时，
  RAG API 会降级为关键词召回并返回 `degraded=true`，不会静默伪造向量；
- 首次启动需下载 BGE-M3（约 2.27 GB）及 Docling 模型；模型下载后缓存在
  `embedding_cache` / `rag_storage` 命名卷，重建容器无需重新下载。

## 9. 已知限制与后续

1. 本机 `.env` 的 reranker 使用了轻量 `cross-encoder/ms-marco-MiniLM-L6-v2`；
   若网络允许，改回 `RAG_RERANK_MODEL=BAAI/bge-reranker-v2-m3` 并重建
   `litflow-reranker` 即可，代码与 API 无需修改。
2. 生产级 1225 篇全量消化、P95 压测和真实多用户并发未在本机全部铺开；
   建议灰度时先用 50 条评测集和选定用户文献库执行。
3. Docling 首次模型下载期间可能触发解析超时，这是预期重试路径；模型缓存完成后
   解析会恢复正常。
4. GraphRAG 内容实体图、VLM 图像级检索属于 P5 可选项，当前未纳入默认发布链路。
