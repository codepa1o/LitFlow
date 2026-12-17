from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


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
    )
