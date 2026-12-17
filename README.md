# LitFlow

**LitFlow** 是面向科研文献的知识图谱与智能综述平台。项目已集成进 DeerFlow 工作台，
统一入口为 `http://localhost:2026/workspace`，左侧“能力中心”下方新增
**LitFlow 文献知识图谱** 入口。后端领域能力提供 Python/FastAPI 实现
（`literature-service/`），Neo4j 与 PostgreSQL 通过项目根目录 `docker-compose.yml`
启动（Docker 项目名 `litflow`，容器 `litflow-api` / `litflow-neo4j` /
`litflow-postgres`）；原 Java 服务保留用于回滚对照。

启动与验收步骤见 `docs/DeerFlow集成与启动说明.md`，DeerFlow 扩展源码位于
`extensions/deerflow-extension-literature/`。为保持兼容，内部技术标识
`literature-service`、`deerflow-extension-literature` 与扩展命名空间
`research.literature` 保持不变。

## 仓库结构

- `literature-service/`：当前 FastAPI 文献领域服务（Docker 构建源）
- `extensions/deerflow-extension-literature/`：DeerFlow 工作台扩展
- `docker-compose.yml`、`.env.example`、`llm_config.properties.example`：启动与配置模板
- `src/`、`pom.xml`、`search.html`：遗留 Java 实现（仅回滚对照，按 Maven 构建）
- `tools/`、`scripts/`：数据集清洗、导入与维护脚本
- `docs/`：架构说明、论文、开题报告与集成文档
- `data/`：仅跟踪当前服务与遗留 Java 直接加载的最小运行数据

以下内容属于生成或临时产物，已从版本控制排除：

- `output/`、根目录 `topic_summary.json` / `topic_kg_*.csv` / `topic_evolution.csv`
- `data/word_vectors/`（约 4.5GB 原始 GloVe，本地放置或由脚本重新生成）
- `data/datasets/author_*`、`data/evolution/*.html`、缓存与备份 CSV
- `target/`、`literature-service/.venv/`、日志、`.env` 与 `llm_config.properties`

---

# 文献数据集说明（原始来源 · 清洗流程 · 字段）

本文档说明 **原始数据如何获取**、**各数据源**、**清洗与补全脚本**、以及 **清洗后主 CSV 的字段含义**。实现代码以 `src/com/literature/dataset/MultiSourceDatasetBuilder.java` 与 `tools/` 下脚本为准。

---

## 一、原始数据如何产生（下载/抓取记录）

主输出文件默认名为 **`ai_hardware_papers_dataset.csv`**，由 Java 类 **`MultiSourceDatasetBuilder`** 运行后生成（目标规模等常量见源码，如 `TOTAL_TARGET`、`OUTPUT_CSV_PATH`）。

### 1. 检索与主题设计

- 围绕 **8 大计算机相关主题**（如深度学习、NLP、CV、GNN 等）配置英文 **关键词与组合查询**（`THEME_KEYWORDS`、`SEARCH_QUERIES`）。
- 对每条候选文献做 **细分领域映射**（`细分领域(8大主题)`），并与停用词等逻辑一并用于筛选与去重。

### 2. 对接的数据源与 API（程序化访问）

| 数据源 | 用途概要 | 代码中的 API 入口（示例） |
|--------|----------|---------------------------|
| **arXiv** | 预印本元数据与摘要 | `https://export.arxiv.org/api/query?...` |
| **Semantic Scholar** | 论文检索、摘要、引用等 | `https://api.semanticscholar.org/graph/v1/paper/search?...` |
| **OpenAlex** | 开放学术图谱作品检索 | `https://api.openalex.org/works?...` |
| **CrossRef** | DOI、题录、部分摘要等 | `https://api.crossref.org/works?...` |
| **PubMed** | 生物医学等文献检索与摘要 | `eutils.ncbi.nlm.nih.gov`（检索 + `esummary` 详情） |
| **Zenodo** | 开放数据集/记录 | `https://zenodo.org/api/records?...` |
| **Figshare** | 开放存储文章检索 | `https://api.figshare.com/v2/articles/search?...` |

> **合规提示**：各接口均有 **速率限制与使用条款**。生产环境应控制并发、加重试与退避；Semantic Scholar 建议申请 **API Key**（环境变量见下文 `refetch_abstracts_arxiv.py` 说明）以降低 429 限流。

### 3. 抓取结果落盘

- 默认写出 **`ai_hardware_papers_dataset.csv`**（UTF-8，建议带 BOM 以便 Excel 打开中文）。
- 同类构建流程还可产出主题分析相关文件（如 `topic_summary.json`、`topic_evolution.csv`、知识图谱节点/边 CSV 等，见 `MultiSourceDatasetBuilder` 中路径常量）。

---

## 二、清洗后的数据文件（CSV）

| 文件 | 说明 |
|------|------|
| **`ai_hardware_papers_dataset.csv`** | **主数据集**：当前规范为 **12 列**（见下节字段表）。 |
| **`ai_hardware_papers_dataset_balanced.csv`** | 按「细分领域」抽样/均衡后的版本（见 `tools/balance_ai_hardware_dataset.py`）。 |
| **`ai_hardware_papers_dataset_clean_utf8.csv`** | 若运行旧版文本清洗脚本会生成（见 `tools/clean_ai_hardware_papers_dataset.py`）。 |
| **`ai_hardware_papers_dataset_final.csv`** | 在 clean 版本基础上再修正个别坏行并 **增加 DOI 列**（见 `tools/fix_ai_hardware_papers_dataset_clean.py`）。 |
| **备份文件** | 如 `*.bak`、`*.before_abstract_refetch.bak` 等，为脚本自动备份，**勿当作唯一权威版本**。 |

**字段说明的独立表**：见同仓库 **`docs/data_dictionary.csv`**（可用 Excel 打开，与下列说明一致）。

---

## 三、字段说明（`ai_hardware_papers_dataset.csv` 12 列）

| 序号 | 字段名 | 含义 |
|------|--------|------|
| 1 | **摘要** | 论文摘要文本；缺失时可能为空或曾为占位串（可用补全脚本刷新）。 |
| 2 | **作者** | 作者列表，通常分号分隔。 |
| 3 | **引用数** | 引用次数（整数，来源因平台而异）。 |
| 4 | **来源** | 记录来自哪一类数据源（如 arXiv、Semantic Scholar、OpenAlex 等）。 |
| 5 | **标题** | 论文标题。 |
| 6 | **URL** | 论文或平台详情页链接；部分 OpenAlex 记录可能为「No URL available」。 |
| 7 | **年份** | 出版或发表年份。 |
| 8 | **作者组织机构** | 机构说明或占位说明（依源站字段）。 |
| 9 | **关键词** | 关键词或主题标签，可能含逗号。 |
| 10 | **作者关系网** | 合著或关系相关占位/简讯（依构建逻辑）。 |
| 11 | **细分领域(8大主题)** | 映射到 8 大主题之一的**中文主题名**。 |
| 12 | **期刊/会议** | 期刊或会议名称，预印本可能为 arXiv 分类等。 |

若使用 **`ai_hardware_papers_dataset_final.csv`**，在表头末尾会多一列 **DOI**（第 13 列）。

---

## 四、数据清洗与补全脚本（`tools/`）

建议阅读各文件顶部 **模块文档字符串（docstring）** 与行内注释。

| 脚本 | 作用 |
|------|------|
| **`repair_papers_csv.py`** | 修复因摘要/关键词内逗号被误拆导致的 **列错位**；输出 UTF-8 BOM；会先备份 `*.bak`。 |
| **`refetch_abstracts_arxiv.py`** | 对占位摘要行，依次尝试 **arXiv API**、**Semantic Scholar（URL 中论文 ID / 标题搜索）** 补摘要；可 `--out` 避免覆盖被 Excel 占用的文件；支持 `SEMANTIC_SCHOLAR_API_KEY` / `S2_API_KEY`。 |
| **`clean_ai_hardware_papers_dataset.py`** | 早期 **按行正则解析** 的清洗，输出 `ai_hardware_papers_dataset_clean_utf8.csv`；适用于特定历史格式。 |
| **`fix_ai_hardware_papers_dataset_clean.py`** | 在 clean 结果上 **修正极端坏行** 并写出 **含 DOI 列** 的 `ai_hardware_papers_dataset_final.csv`。 |
| **`balance_ai_hardware_dataset.py`** | 按 **细分领域** 做篇数均衡，生成 `ai_hardware_papers_dataset_balanced.csv`。 |
| **`inspect_csv_row.py`** | 调试：打印 CSV 表头列数与首行各列预览。 |

**典型顺序（按需）**：

1. 列错位修复：`python tools/repair_papers_csv.py`  
2. 摘要补全：`python tools/refetch_abstracts_arxiv.py`（或加 `--out`）  
3. 可选均衡：`python tools/balance_ai_hardware_dataset.py`  

---

## 五、与代码的对应关系

- **抓取与 CSV 写出**：`src/com/literature/dataset/MultiSourceDatasetBuilder.java`  
- **知识图谱/检索等**：见 `src/` 其余包与 `data/`、`output/` 下生成物  

若论文或答辩材料中需写「数据来源」，请直接引用本节 **数据源与 API 表**，并说明遵守各平台 robots/API 使用政策。
