from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float, minimum: float, maximum: float) -> float:
    raw = os.getenv(name)
    try:
        value = float(raw) if raw not in (None, "") else default
    except ValueError:
        value = default
    return max(minimum, min(value, maximum))


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name)
    try:
        value = int(raw) if raw not in (None, "") else default
    except ValueError:
        value = default
    return max(minimum, min(value, maximum))


@dataclass(frozen=True)
class Settings:
    root: Path
    data_dir: Path
    export_dir: Path
    papers_path: Path
    paper_topics_path: Path
    topics_path: Path
    evolution_path: Path
    glove_subset_path: Path
    llm_config_path: Path | None
    neo4j_uri: str
    neo4j_user: str
    neo4j_password: str
    neo4j_enabled: bool
    database_url: str
    isolation_enabled: bool
    auth_secret: str
    auth_token_ttl_seconds: int
    wechat_enabled: bool
    wechat_credentials_key: str
    llm_timeout_seconds: float
    cors_origins: tuple[str, ...]
    dataset_refresh_seconds: float
    ingest_enabled: bool
    ingest_schedule_hour: int
    ingest_schedule_minute: int
    ingest_sources: tuple[str, ...]
    ingest_max_results: int
    ingest_per_query_limit: int
    ingest_queries: tuple[str, ...]
    live_search_http_timeout_seconds: float
    live_search_total_timeout_seconds: float
    live_search_max_attempts: int
    live_search_backoff_seconds: float
    live_search_arxiv_min_interval_seconds: float
    rag_enabled: bool
    rag_parser: str
    rag_vector_only: bool
    rag_graph_extraction_enabled: bool
    rag_storage_dir: Path
    rag_embedding_provider: str
    rag_embedding_base_url: str
    rag_embedding_api_key: str
    rag_embedding_model: str
    rag_embedding_dim: int
    rag_embedding_timeout_seconds: float
    rag_rerank_enabled: bool
    rag_rerank_provider: str
    rag_rerank_base_url: str
    rag_rerank_api_key: str
    rag_rerank_model: str
    rag_rerank_timeout_seconds: float
    rag_chunk_tokens: int
    rag_chunk_overlap: int
    rag_top_k: int
    rag_top_n: int
    rag_max_file_mb: int
    rag_max_pages: int
    rag_parse_timeout_seconds: int
    rag_download_timeout_seconds: float
    rag_job_poll_seconds: float
    rag_job_max_attempts: int
    rag_job_retry_base_seconds: float
    rag_allow_private_hosts: bool

    def topic_evolution_path(self) -> Path:
        return self.evolution_path


def _resolve_optional_file(value: str | None, default: Path) -> Path | None:
    candidate = Path(value).expanduser() if value else default
    return candidate if candidate.is_file() else None


def get_settings() -> Settings:
    root = Path(os.getenv("LITERATURE_ROOT", Path(__file__).resolve().parents[2])).resolve()
    data_dir = Path(os.getenv("LITERATURE_DATA_DIR", root / "data")).resolve()
    default_llm = root / "llm_config.properties"
    if not default_llm.is_file():
        default_llm = data_dir / "llm_config.properties"
    origins = tuple(
        item.strip()
        for item in os.getenv("LITERATURE_CORS_ORIGINS", "").split(",")
        if item.strip()
    )
    return Settings(
        root=root,
        data_dir=data_dir,
        export_dir=Path(os.getenv("EXPORT_DIR", root / "output")).resolve(),
        papers_path=data_dir / "datasets" / "papers_dataset.json",
        paper_topics_path=data_dir / "processed" / "paper_topic.csv",
        topics_path=data_dir / "processed" / "topics.csv",
        evolution_path=data_dir / "evolution" / "topic_evolution.csv",
        glove_subset_path=data_dir / "processed" / "glove_subset.npz",
        llm_config_path=_resolve_optional_file(os.getenv("LLM_CONFIG_PATH"), default_llm),
        neo4j_uri=os.getenv("NEO4J_URI", "bolt://localhost:7687"),
        neo4j_user=os.getenv("NEO4J_USER", "neo4j"),
        neo4j_password=os.getenv("NEO4J_PASSWORD", ""),
        neo4j_enabled=_env_bool("NEO4J_ENABLED", True),
        database_url=os.getenv("DATABASE_URL", "").strip(),
        isolation_enabled=_env_bool("LITERATURE_ISOLATION_ENABLED", True),
        auth_secret=os.getenv("LITERATURE_AUTH_SECRET", "").strip(),
        auth_token_ttl_seconds=_env_int("LITERATURE_AUTH_TOKEN_TTL_SECONDS", 60, 5, 300),
        wechat_enabled=_env_bool("WECHAT_ENABLED", True),
        wechat_credentials_key=os.getenv("WECHAT_CREDENTIALS_KEY", "").strip(),
        llm_timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "25")),
        cors_origins=origins,
        dataset_refresh_seconds=float(os.getenv("DATASET_REFRESH_SECONDS", "10")),
        ingest_enabled=_env_bool("INGEST_ENABLED", True),
        ingest_schedule_hour=int(os.getenv("INGEST_SCHEDULE_HOUR", "3")),
        ingest_schedule_minute=int(os.getenv("INGEST_SCHEDULE_MINUTE", "0")),
        ingest_sources=tuple(
            item.strip().lower()
            for item in os.getenv(
                "INGEST_SOURCES",
                "arxiv,openalex,crossref",
            ).split(",")
            if item.strip()
        ),
        ingest_max_results=max(1, int(os.getenv("INGEST_MAX_RESULTS", "40"))),
        ingest_per_query_limit=max(1, int(os.getenv("INGEST_PER_QUERY_LIMIT", "5"))),
        ingest_queries=tuple(
            item.strip()
            for item in os.getenv("INGEST_QUERIES", "").split("|")
            if item.strip()
        ),
        live_search_http_timeout_seconds=_env_float(
            "LIVE_SEARCH_HTTP_TIMEOUT_SECONDS",
            7.0,
            1.0,
            15.0,
        ),
        live_search_total_timeout_seconds=_env_float(
            "LIVE_SEARCH_TOTAL_TIMEOUT_SECONDS",
            18.0,
            2.0,
            24.0,
        ),
        live_search_max_attempts=_env_int(
            "LIVE_SEARCH_MAX_ATTEMPTS",
            2,
            1,
            4,
        ),
        live_search_backoff_seconds=_env_float(
            "LIVE_SEARCH_BACKOFF_SECONDS",
            1.0,
            0.0,
            5.0,
        ),
        live_search_arxiv_min_interval_seconds=_env_float(
            "LIVE_SEARCH_ARXIV_MIN_INTERVAL_SECONDS",
            3.0,
            0.0,
            10.0,
        ),
        rag_enabled=_env_bool("RAG_ENABLED", False),
        rag_parser=os.getenv("RAG_PARSER", "docling").strip().lower() or "docling",
        rag_vector_only=_env_bool("RAG_VECTOR_ONLY", True),
        rag_graph_extraction_enabled=_env_bool(
            "RAG_GRAPH_EXTRACTION_ENABLED",
            False,
        ),
        rag_storage_dir=Path(
            os.getenv("RAG_STORAGE_DIR", root / "rag_storage")
        ).resolve(),
        rag_embedding_provider=(
            os.getenv("RAG_EMBEDDING_PROVIDER", "auto").strip().lower() or "auto"
        ),
        rag_embedding_base_url=os.getenv("RAG_EMBEDDING_BASE_URL", "").strip().rstrip("/"),
        rag_embedding_api_key=os.getenv("RAG_EMBEDDING_API_KEY", "").strip(),
        rag_embedding_model=(
            os.getenv("RAG_EMBEDDING_MODEL", "BAAI/bge-m3").strip()
            or "BAAI/bge-m3"
        ),
        rag_embedding_dim=_env_int("RAG_EMBEDDING_DIM", 1024, 64, 4096),
        rag_embedding_timeout_seconds=_env_float(
            "RAG_EMBEDDING_TIMEOUT_SECONDS",
            30.0,
            2.0,
            120.0,
        ),
        rag_rerank_enabled=_env_bool("RAG_RERANK_ENABLED", True),
        rag_rerank_provider=(
            os.getenv("RAG_RERANK_PROVIDER", "tei").strip().lower() or "tei"
        ),
        rag_rerank_base_url=os.getenv("RAG_RERANK_BASE_URL", "").strip().rstrip("/"),
        rag_rerank_api_key=os.getenv("RAG_RERANK_API_KEY", "").strip(),
        rag_rerank_model=(
            os.getenv("RAG_RERANK_MODEL", "BAAI/bge-reranker-v2-m3").strip()
            or "BAAI/bge-reranker-v2-m3"
        ),
        rag_rerank_timeout_seconds=_env_float(
            "RAG_RERANK_TIMEOUT_SECONDS",
            20.0,
            2.0,
            120.0,
        ),
        rag_chunk_tokens=_env_int("RAG_CHUNK_TOKENS", 800, 200, 2000),
        rag_chunk_overlap=_env_int("RAG_CHUNK_OVERLAP", 100, 0, 400),
        rag_top_k=_env_int("RAG_TOP_K", 20, 5, 100),
        rag_top_n=_env_int("RAG_TOP_N", 6, 1, 20),
        rag_max_file_mb=_env_int("RAG_MAX_FILE_MB", 80, 5, 500),
        rag_max_pages=_env_int("RAG_MAX_PAGES", 300, 1, 2000),
        rag_parse_timeout_seconds=_env_int(
            "RAG_PARSE_TIMEOUT_SECONDS",
            180,
            10,
            1800,
        ),
        rag_download_timeout_seconds=_env_float(
            "RAG_DOWNLOAD_TIMEOUT_SECONDS",
            30.0,
            3.0,
            180.0,
        ),
        rag_job_poll_seconds=_env_float("RAG_JOB_POLL_SECONDS", 3.0, 0.5, 60.0),
        rag_job_max_attempts=_env_int("RAG_JOB_MAX_ATTEMPTS", 8, 1, 20),
        rag_job_retry_base_seconds=_env_float(
            "RAG_JOB_RETRY_BASE_SECONDS",
            15.0,
            1.0,
            600.0,
        ),
        rag_allow_private_hosts=_env_bool("RAG_ALLOW_PRIVATE_HOSTS", False),
    )
