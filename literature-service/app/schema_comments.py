from __future__ import annotations

from collections.abc import Iterable
from typing import Any


CORE_SCHEMA_TABLES = (
    "literature_papers",
    "literature_topics",
    "literature_paper_topics",
    "literature_topic_evolution",
    "literature_ingest_runs",
    "literature_source_state",
    "literature_meta",
    "literature_user_papers",
    "literature_user_libraries",
    "literature_user_paper_state",
    "literature_search_history",
)

HISTORY_SCHEMA_TABLES = ("literature_survey_drafts",)

SCHEMA_COMMENTS: dict[str, tuple[str, dict[str, str]]] = {
    "literature_papers": (
        "论文主数据表，保存去重后的论文元数据、来源链接与原始载荷。",
        {
            "id": "论文内部唯一标识（主键）。",
            "dedup_key": "论文去重键，优先为 doi:{小写 DOI}，否则为 title:{标题哈希}:{年份}。",
            "doi": "规范化 DOI，小写并去除链接前缀；缺失时为空字符串。",
            "title": "论文标题，已清洗边缘引号和控制字符。",
            "title_hash": "规范化标题的 SHA-256 哈希，用于标题归并和去重。",
            "abstract": "论文摘要，占位摘要清洗后为空字符串。",
            "authors": "分号分隔的作者显示文本。",
            "authors_json": "作者姓名列表（JSON 数组）。",
            "citations": "被引用次数，采用各数据源返回口径。",
            "source": "论文元数据来源，如 arXiv、OpenAlex、Semantic Scholar、CrossRef 等。",
            "url": "论文详情页或落地页链接。",
            "pdf_url": "开放获取 PDF 直链，缺失时为空字符串。",
            "year": "论文发表年份。",
            "keywords": "逗号分隔的关键词显示文本。",
            "keywords_json": "关键词列表（JSON 数组）。",
            "venue": "期刊或会议名称。",
            "affiliation": "作者或论文所属机构信息。",
            "author_relation_notes": "作者关系补充说明（预留字段）。",
            "subdomain": "细分子领域或主题名称。",
            "content_hash": "标题、摘要、作者和年份组成的 SHA-1 内容哈希。",
            "raw_payload": "数据源返回的原始元数据（JSON 对象）。",
            "public_pool": "是否属于所有登录用户可读取的公共文献池；个人检索入库默认保持 FALSE。",
            "public_at": "论文首次进入公共文献池的时间；未公开时为空。",
            "created_at": "记录创建时间。",
            "updated_at": "记录最近更新时间。",
        },
    ),
    "literature_topics": (
        "主题定义与统计表，保存 8 个研究主题及论文数、热度、影响力等聚合指标。",
        {
            "id": "主题主键，使用 0-7 的固定主题编号。",
            "name": "主题名称，用于分类匹配和统计。",
            "color": "主题展示颜色（十六进制色值）。",
            "title": "主题展示标题。",
            "keywords": "主题关键词列表（JSON 数组）。",
            "paper_count": "属于该主题的论文数量。",
            "avg_year": "主题内论文的平均发表年份。",
            "total_citations": "主题内论文的总被引用次数。",
            "hotness": "主题热度分数（0-100）。",
            "influence": "主题影响力分数（0-100）。",
        },
    ),
    "literature_paper_topics": (
        "论文与主题归属关系表，每篇论文仅对应一个主主题及隶属度。",
        {
            "paper_id": "论文 ID，指向 literature_papers.id；主键约束每篇论文只有一个主主题。",
            "topic_id": "主题 ID，指向 literature_topics.id。",
            "probability": "论文归属该主题的隶属度，范围 0-1。",
        },
    ),
    "literature_topic_evolution": (
        "主题年度演化表，保存各主题逐年指标序列。",
        {
            "year": "统计年份。",
            "topic_id": "主题 ID，指向 literature_topics.id。",
            "value": "该主题在该年份的演化指标值；派生口径为当年该主题论文占比（0-1）。",
        },
    ),
    "literature_ingest_runs": (
        "后台任务队列表，记录采集、索引重建、图谱重建和导出任务及其执行结果。",
        {
            "id": "后台任务唯一标识（主键）。",
            "kind": "任务类型：ingest（采集）、rebuild_index（重建索引）、rebuild_graph（重建图谱）、export（导出）。",
            "trigger": "触发方式：manual（手动）、schedule（定时调度）。",
            "status": "任务状态：queued（排队）、running（执行中）、succeeded（成功）、failed（失败）。",
            "sources": "任务涉及的数据源名称列表（JSON 数组）。",
            "queries": "任务使用的查询词列表（JSON 数组）。",
            "params": "任务附加参数（JSON 对象）。",
            "fetched": "从数据源获取的原始记录数。",
            "inserted": "新写入或加入用户文献库的记录数。",
            "updated": "更新的已有记录数。",
            "skipped": "因去重或过滤跳过的记录数。",
            "error": "任务错误信息，成功时为空字符串。",
            "created_at": "任务创建（入队）时间。",
            "started_at": "任务开始执行时间。",
            "finished_at": "任务结束时间。",
            "owner_user_id": "任务所属用户 ID，对应 Gateway SQLite users.id；为空表示系统级任务。",
        },
    ),
    "literature_source_state": (
        "数据源同步状态表，记录各外部数据源最近一次同步结果与错误信息。",
        {
            "source": "数据源唯一标识（主键），如 arxiv、openalex、crossref。",
            "last_status": "最近一次同步状态：ok（成功）或 failed（失败）。",
            "last_error": "最近一次同步错误摘要，成功时为空字符串。",
            "last_synced_at": "最近一次同步完成时间。",
            "metadata": "数据源同步附加信息（JSON 对象，如抓取数量和查询数）。",
        },
    ),
    "literature_meta": (
        "系统元数据表，以键值形式保存数据集与论文库的版本号等信息。",
        {
            "key": "元数据键名，如 dataset_revision、papers_revision。",
            "value": "元数据值（JSONB，如版本号）。",
            "updated_at": "元数据最近更新时间。",
        },
    ),
    "literature_user_papers": (
        "用户文献库成员表，记录每个用户加入文献库的论文及来源线索。",
        {
            "user_id": "用户 ID，对应 Gateway SQLite users.id。",
            "paper_id": "论文 ID，指向 literature_papers.id。",
            "added_at": "论文加入用户文献库的时间。",
            "last_seen_at": "最近一次检索再次命中该论文的时间。",
            "added_via": "加入方式：import、live_search、ingest、migration。",
            "source_query": "发现或加入该论文的检索词（最多 500 字符）。",
            "source_thread_id": "触发入藏的对话线程 ID（最多 200 字符）。",
            "source_run_id": "触发入藏的采集任务 ID（最多 200 字符）。",
        },
    ),
    "literature_user_libraries": (
        "用户文献库版本表，记录每个用户文献库的修订号，用于缓存失效与热刷新。",
        {
            "user_id": "用户 ID（主键），对应 Gateway SQLite users.id。",
            "revision": "用户文献库修订号，成员增删或更新时递增，用于缓存失效和热刷新。",
            "updated_at": "修订号最近更新时间。",
        },
    ),
    "literature_user_paper_state": (
        "用户论文状态表，保存用户对文献库中单篇论文的置顶、阅读状态、标签和笔记。",
        {
            "user_id": "用户 ID，对应 Gateway SQLite users.id。",
            "paper_id": "论文 ID，与 user_id 共同关联 literature_user_papers。",
            "pinned": "是否置顶该论文。",
            "reading_status": "用户自定义的阅读状态。",
            "tags": "用户自定义标签（JSON 数组）。",
            "notes": "用户个人笔记。",
            "updated_at": "状态最近更新时间。",
        },
    ),
    "literature_search_history": (
        "用户检索历史表，记录检索条件、结果数量和持久化统计。",
        {
            "id": "检索历史自增主键。",
            "user_id": "发起检索的用户 ID，对应 Gateway SQLite users.id。",
            "query": "用户输入的检索词（最多 500 字符）。",
            "sources": "本次检索使用的数据源列表（JSON 数组）。",
            "year_from": "起始年份（包含）；为空表示不限制。",
            "year_to": "结束年份（包含）；为空表示不限制。",
            "result_count": "本次检索返回的结果数量。",
            "inserted": "本次检索新加入用户文献库的论文数。",
            "updated": "本次检索更新的已有文献库论文数。",
            "persisted": "本次检索结果是否已持久化到用户文献库。",
            "created_at": "检索记录创建时间。",
        },
    ),
    "literature_survey_drafts": (
        "综述草稿历史表，按用户保存生成的 Markdown 草稿、结构化内容和证据论文。",
        {
            "id": "综述草稿唯一标识（主键）。",
            "owner": "草稿所属用户 ID，对应 Gateway SQLite users.id。",
            "topic": "综述主题或用户输入的研究问题。",
            "k": "生成综述时请求选取的代表论文数量。",
            "dry_run": "是否为试运行或证据整理模式；false 表示已由 LLM 生成结构化综述。",
            "model": "生成综述所用的 LLM 模型名称。",
            "error": "生成失败时的错误信息，成功时为空字符串。",
            "draft_markdown": "渲染后的 Markdown 综述正文。",
            "prompt_for_copy": "生成综述时使用的用户提示词，可复制用于复现或继续编辑。",
            "structured": "结构化综述内容（JSON 对象，含标题、章节、研究空白和参考文献等）。",
            "papers": "综述采用的证据论文列表（JSON 数组）。",
            "scope": "综述使用的证据范围：personal（个人文献库）或 public（公共文献池）。",
            "created_at": "草稿保存时间。",
        },
    ),
}


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _quote_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def apply_schema_comments(cursor: Any, table_names: Iterable[str]) -> None:
    for table_name in table_names:
        table_comment, column_comments = SCHEMA_COMMENTS[table_name]
        cursor.execute(
            f"COMMENT ON TABLE {_quote_identifier(table_name)} "
            f"IS {_quote_literal(table_comment)}"
        )
        for column_name, column_comment in column_comments.items():
            cursor.execute(
                f"COMMENT ON COLUMN {_quote_identifier(table_name)}."
                f"{_quote_identifier(column_name)} IS {_quote_literal(column_comment)}"
            )
