from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import logging
import os
from pathlib import Path
from contextlib import asynccontextmanager, suppress
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import __version__
from .analytics import build_analytics_overview
from .auth import Actor, AuthenticationError, actor_from_authorization
from .config import Settings, get_settings
from .database import LiteratureRepository
from .dataset import LiteratureDataset
from .graph import GraphStore
from .history import HistoryStore
from .live_search import LivePaperSearchService
from .ingestion.models import normalize_raw_paper
from .ingestion.pipeline import rebuild_derivatives
from .ingestion.sources import SOURCE_REGISTRY
from .processing.exports import export_all
from .rag.indexer import enqueue_rag_for_records
from .rag.downloader import DownloadError, PdfDownloader
from .rag.repository import RagRepository
from .rag.service import RagService, create_rag_service, merge_allowed_paper_ids
from .research.matrix import DEFAULT_MATRIX_COLUMNS, normalize_columns
from .research.repository import ResearchRepository
from .survey import LlmConfig, generate_survey, load_llm_config
from .wechat import WechatBindingRepository, router as wechat_router

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)
logger = logging.getLogger(__name__)

Scope = Literal["personal", "public"]
RagScope = Literal["personal", "public", "all"]


class SearchRequest(BaseModel):
    query: str = Field(default="", max_length=500)
    limit: int = Field(default=10, ge=1, le=50)
    scope: Scope = "personal"


class GraphRequest(BaseModel):
    query: str = Field(default="", max_length=500)
    topic_id: int | None = None
    limit: int = Field(default=36, ge=12, le=60)
    scope: Scope = "personal"


class AnalyticsRequest(BaseModel):
    topic_id: int | None = Field(default=None, ge=0, le=100)
    from_year: int | None = Field(default=None, ge=1900, le=2100)
    scope: Scope = "personal"


class SurveyRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=300)
    k: int = Field(default=8, ge=1, le=15)
    focus: str = Field(default="", max_length=1000)
    style: str = Field(default="comprehensive", max_length=80)
    save: bool = True
    scope: Scope = "personal"
    fulltext: bool = False
    matrix_id: str | None = Field(default=None, max_length=120)


class IngestRunRequest(BaseModel):
    sources: list[str] = Field(default_factory=list, max_length=10)
    queries: list[str] = Field(default_factory=list, max_length=30)
    per_query_limit: int = Field(default=5, ge=1, le=100)
    max_results: int = Field(default=40, ge=1, le=500)


class LivePaperSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    sources: list[str] = Field(
        default_factory=lambda: ["openalex", "semantic_scholar", "arxiv"],
        min_length=1,
        max_length=3,
    )
    recent_years: int = Field(default=3, ge=1, le=10)
    from_year: int | None = Field(default=None, ge=1900, le=2100)
    to_year: int | None = Field(default=None, ge=1900, le=2100)
    limit_per_source: int = Field(default=5, ge=1, le=50)
    max_results: int = Field(default=15, ge=1, le=100)
    sort_by: Literal["relevance", "citations"] = "relevance"
    persist: bool = True


class AssignLibraryRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=200)
    paper_ids: list[str] = Field(default_factory=list, max_length=500)


class RagEvidenceRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    scope: RagScope = "personal"
    paper_ids: list[str] = Field(default_factory=list, max_length=500)
    limit: int = Field(default=6, ge=1, le=20)
    rerank: bool | None = None
    year_from: int | None = Field(default=None, ge=1900, le=2100)
    year_to: int | None = Field(default=None, ge=1900, le=2100)


class RagQueryRequest(RagEvidenceRequest):
    answer: bool = True


class RagIndexRequest(BaseModel):
    scope: RagScope = "personal"
    paper_ids: list[str] = Field(default_factory=list, max_length=500)
    reindex: bool = False


class RagUploadRequest(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    filename: str = Field(default="upload.pdf", min_length=1, max_length=255)
    content_base64: str = Field(min_length=1)
    year: int | None = Field(default=None, ge=1900, le=2100)
    abstract: str = Field(default="", max_length=20000)
    authors: str = Field(default="", max_length=2000)
    venue: str = Field(default="", max_length=500)


class CitationExpandRequest(BaseModel):
    seeds: list[str] = Field(min_length=1, max_length=20)
    direction: Literal["backward", "forward", "both"] = "both"
    limit_mode: Literal["limited", "all"] = "limited"
    limit_per_seed: int | None = Field(
        default=15,
        ge=1,
        le=1_000_000_000,
    )
    year_from: int | None = Field(default=None, ge=1900, le=2100)
    year_to: int | None = Field(default=None, ge=1900, le=2100)
    source: Literal["auto", "openalex", "semantic_scholar", "opencitations"] = "auto"
    scope: RagScope = "personal"


class CitationImportRequest(BaseModel):
    candidate_ids: list[str] = Field(min_length=1, max_length=100)
    index: bool = False


class CitationDecisionRequest(BaseModel):
    candidate_ids: list[str] = Field(min_length=1, max_length=100)
    decision: Literal["candidate", "ignored", "imported"] = "ignored"


class MatrixCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    research_question: str = Field(default="", max_length=2000)
    papers: list[str] = Field(min_length=1, max_length=40)
    custom_fields: list[str] = Field(default_factory=list, max_length=8)
    template: Literal["cs-ai"] = "cs-ai"
    scope: RagScope = "personal"


class MatrixCellUpdateRequest(BaseModel):
    value: str = Field(default="", max_length=12000)
    status: Literal["unverified", "verified", "not_applicable", "insufficient"]
    note: str = Field(default="", max_length=2000)


async def _load_dataset_from_repository(
    app: FastAPI,
    settings: Settings,
    repository: LiteratureRepository,
    *,
    force_graph: bool = False,
) -> LiteratureDataset:
    revision = await asyncio.to_thread(repository.get_revision)
    snapshot = await asyncio.to_thread(repository.load_snapshot)
    dataset = await asyncio.to_thread(LiteratureDataset, settings, snapshot)
    app.state.dataset = dataset
    app.state.revision = revision
    new_graph = GraphStore(settings, dataset)
    synced = await asyncio.to_thread(new_graph.connect_and_sync, force_graph)
    old_graph: GraphStore | None = getattr(app.state, "graph", None)
    if synced:
        if old_graph is not None:
            await asyncio.to_thread(old_graph.close)
        app.state.graph = new_graph
    elif old_graph is not None and old_graph.ready:
        await asyncio.to_thread(new_graph.close)
        old_graph.dataset = dataset
        app.state.graph = old_graph
        logger.warning(
            "Graph sync failed during reload; keeping existing graph connection: %s",
            new_graph.last_error,
        )
    else:
        if old_graph is not None:
            await asyncio.to_thread(old_graph.close)
        app.state.graph = new_graph
    return dataset


async def _dataset_refresh_loop(app: FastAPI) -> None:
    settings = get_settings()
    repository: LiteratureRepository = app.state.repo
    while True:
        await asyncio.sleep(max(2.0, settings.dataset_refresh_seconds))
        if not repository.available:
            continue
        try:
            revision = await asyncio.to_thread(repository.get_revision)
            if revision == getattr(app.state, "revision", 0):
                continue
            async with app.state.refresh_lock:
                revision = await asyncio.to_thread(repository.get_revision)
                if revision == getattr(app.state, "revision", 0):
                    continue
                logger.info("Dataset revision changed (%s), reloading from PostgreSQL", revision)
                await _load_dataset_from_repository(app, settings, repository)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Dataset refresh failed: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    repository = LiteratureRepository(settings.database_url)
    if repository.database_url:
        await asyncio.to_thread(repository.ensure_schema)
    if repository.available and await asyncio.to_thread(repository.count_papers) == 0:
        if settings.papers_path.is_file():
            seed_dataset = await asyncio.to_thread(LiteratureDataset, settings)
            await asyncio.to_thread(repository.seed_from_dataset, seed_dataset)
            await asyncio.to_thread(repository.update_topics_and_evolution, seed_dataset)
            logger.info("Seeded PostgreSQL from %s", settings.papers_path)
    llm = load_llm_config(settings)
    history = HistoryStore(settings.database_url)
    if history.database_url:
        await asyncio.to_thread(history.ensure_schema)
    graph: GraphStore | None = None
    refresh_task: asyncio.Task | None = None
    if settings.isolation_enabled:
        if not settings.auth_secret:
            logger.error("LITERATURE_AUTH_SECRET is not configured; literature APIs will reject requests")
        dataset = LiteratureDataset(
            settings,
            {"papers": [], "evolution": None, "deriveEvolution": True},
        )
    else:
        if repository.available and await asyncio.to_thread(repository.count_papers) > 0:
            logger.info("Loading literature dataset from PostgreSQL")
            snapshot = await asyncio.to_thread(repository.load_snapshot)
            dataset = await asyncio.to_thread(LiteratureDataset, settings, snapshot)
        else:
            logger.info("Loading literature dataset from %s", settings.data_dir)
            dataset = await asyncio.to_thread(LiteratureDataset, settings)
        graph = GraphStore(settings, dataset)
        await asyncio.to_thread(graph.connect_and_sync)
    app.state.settings = settings
    app.state.dataset = dataset
    app.state.graph = graph
    app.state.llm = llm
    app.state.history = history
    app.state.repo = repository
    rag_repository = RagRepository(
        settings.database_url,
        embedding_dim=settings.rag_embedding_dim,
    )
    rag_service = create_rag_service(settings, rag_repository)
    app.state.rag_repo = rag_repository
    app.state.rag_service = rag_service
    research_repository = ResearchRepository(settings.database_url)
    if research_repository.database_url:
        await asyncio.to_thread(research_repository.ensure_schema)
    app.state.research_repo = research_repository
    wechat_repository = WechatBindingRepository(
        settings.database_url,
        settings.wechat_credentials_key,
        enabled=settings.wechat_enabled,
    )
    if wechat_repository.configured:
        await asyncio.to_thread(wechat_repository.ensure_schema)
    app.state.wechat_repo = wechat_repository
    app.state.revision = await asyncio.to_thread(repository.get_revision) if repository.available else 0
    app.state.refresh_lock = asyncio.Lock()
    app.state.user_datasets = {}
    app.state.user_dataset_lock = asyncio.Lock()
    app.state.public_dataset = None
    app.state.public_dataset_lock = asyncio.Lock()
    if (
        not settings.isolation_enabled
        and repository.available
        and settings.dataset_refresh_seconds > 0
    ):
        refresh_task = asyncio.create_task(_dataset_refresh_loop(app))
    logger.info(
        "Literature service ready: isolated=%s papers=%s graph=%s llm=%s history=%s rag=%s storage=%s",
        settings.isolation_enabled,
        len(dataset.papers),
        bool(graph and graph.ready),
        llm.configured,
        history.available,
        rag_service.available,
        "postgres" if repository.available else "files",
    )
    try:
        yield
    finally:
        if refresh_task is not None:
            refresh_task.cancel()
            with suppress(asyncio.CancelledError):
                await refresh_task
        if graph is not None:
            await asyncio.to_thread(graph.close)


app = FastAPI(
    title="LitFlow API",
    version=__version__,
    lifespan=lifespan,
)
app.include_router(wechat_router)

_cors_origins = get_settings().cors_origins
if _cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(_cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )


def _actor(request: Request) -> Actor:
    settings: Settings = request.app.state.settings
    if not settings.auth_secret:
        raise HTTPException(status_code=503, detail="服务认证尚未配置")
    try:
        return actor_from_authorization(
            request.headers.get("authorization"),
            settings.auth_secret,
        )
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=401,
            detail="需要有效的登录身份",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def _require_admin(actor: Actor) -> None:
    if not actor.is_admin:
        raise HTTPException(status_code=403, detail="需要管理员权限")


async def _user_dataset(request: Request, actor: Actor) -> LiteratureDataset:
    settings: Settings = request.app.state.settings
    if not settings.isolation_enabled:
        return request.app.state.dataset
    repository: LiteratureRepository = request.app.state.repo
    cache: dict[str, tuple[tuple[int, int], LiteratureDataset]] = request.app.state.user_datasets
    if not repository.available:
        cached = cache.get(actor.user_id)
        if cached is not None:
            return cached[1]
        dataset = await asyncio.to_thread(
            LiteratureDataset,
            settings,
            {"papers": [], "evolution": None, "deriveEvolution": True},
        )
        cache[actor.user_id] = ((0, 0), dataset)
        return dataset
    async with request.app.state.user_dataset_lock:
        stamp = await asyncio.to_thread(repository.get_user_cache_stamp, actor.user_id)
        cached = cache.get(actor.user_id)
        if cached is not None and cached[0] == stamp:
            return cached[1]
        snapshot = await asyncio.to_thread(repository.load_user_snapshot, actor.user_id)
        dataset = await asyncio.to_thread(LiteratureDataset, settings, snapshot)
        cache.pop(actor.user_id, None)
        cache[actor.user_id] = (stamp, dataset)
        while len(cache) > 32:
            cache.pop(next(iter(cache)))
        return dataset


async def _public_dataset(request: Request) -> LiteratureDataset:
    settings: Settings = request.app.state.settings
    repository: LiteratureRepository = request.app.state.repo
    if not settings.isolation_enabled and not repository.available:
        return request.app.state.dataset
    if not repository.available:
        return LiteratureDataset(
            settings,
            {"papers": [], "evolution": None, "deriveEvolution": True},
        )
    async with request.app.state.public_dataset_lock:
        stamp = await asyncio.to_thread(repository.get_public_cache_stamp)
        cached = request.app.state.public_dataset
        if cached is not None and cached[0] == stamp:
            return cached[1]
        snapshot = await asyncio.to_thread(repository.load_public_snapshot)
        dataset = await asyncio.to_thread(LiteratureDataset, settings, snapshot)
        request.app.state.public_dataset = (stamp, dataset)
        return dataset


async def _scope_dataset(
    request: Request,
    actor: Actor,
    scope: Scope = "personal",
) -> LiteratureDataset:
    if scope == "public":
        return await _public_dataset(request)
    return await _user_dataset(request, actor)


async def _rag_allowed_paper_ids(
    request: Request,
    actor: Actor,
    scope: RagScope,
    requested: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    if scope != "all":
        dataset = await _scope_dataset(request, actor, scope)
        return _allowed_paper_ids(dataset, requested)

    personal = await _user_dataset(request, actor)
    public = await _public_dataset(request)
    allowed = merge_allowed_paper_ids(
        (paper.id for paper in personal.papers),
        (paper.id for paper in public.papers),
    )
    if not requested:
        return allowed, []
    requested_ids = list(dict.fromkeys(requested))
    allowed_set = set(allowed)
    return (
        [paper_id for paper_id in requested_ids if paper_id in allowed_set],
        [paper_id for paper_id in requested_ids if paper_id not in allowed_set],
    )


async def _research_scope_papers(
    request: Request,
    actor: Actor,
    scope: RagScope,
) -> list[Any]:
    if scope == "all":
        personal = await _user_dataset(request, actor)
        public = await _public_dataset(request)
        merged = {paper.id: paper for paper in public.papers}
        merged.update({paper.id: paper for paper in personal.papers})
        return list(merged.values())
    dataset = await _scope_dataset(request, actor, scope)
    return list(dataset.papers)


def _invalidate_user_dataset(request: Request, user_id: str) -> None:
    cache: dict[str, tuple[tuple[int, int], LiteratureDataset]] = request.app.state.user_datasets
    cache.pop(user_id, None)


def _allowed_paper_ids(
    dataset: LiteratureDataset,
    requested: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    available = [paper.id for paper in dataset.papers]
    available_set = set(available)
    if not requested:
        return available, []
    allowed = [
        paper_id
        for paper_id in dict.fromkeys(requested)
        if paper_id in available_set
    ]
    denied = [
        paper_id
        for paper_id in dict.fromkeys(requested)
        if paper_id not in available_set
    ]
    return allowed, denied


def _library_graph_stats(dataset: LiteratureDataset) -> dict[str, int]:
    authors = {name for paper in dataset.papers for name in paper.authors_list}
    topics = len([topic for topic in dataset.topics.values() if topic.paper_count > 0])
    relations = sum(
        int(paper.topic_id in dataset.topics) + len(paper.authors_list)
        for paper in dataset.papers
    )
    return {
        "papers": len(dataset.papers),
        "topics": topics,
        "authors": len(authors),
        "relations": relations,
    }


def _keyword_search(
    dataset: LiteratureDataset,
    graph: GraphStore | None,
    query: str,
    limit: int,
) -> dict[str, Any]:
    cleaned = query.strip()
    if not cleaned:
        return {"query": "", "topics": [], "source": "none"}
    if graph is not None and graph.ready:
        try:
            return graph.search_keyword(cleaned, limit)
        except Exception as exc:
            logger.warning("Neo4j keyword search failed, using local fallback: %s", exc)
    return dataset.keyword_search_local(cleaned, limit)


@app.get("/")
async def root() -> dict[str, Any]:
    return {
        "service": "litflow-api",
        "version": __version__,
        "docs": "/docs",
        "health": "/health",
        "api": "/api/v1",
    }


@app.get("/health")
async def health(request: Request) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    dataset: LiteratureDataset = request.app.state.dataset
    graph: GraphStore | None = request.app.state.graph
    llm: LlmConfig = request.app.state.llm
    history: HistoryStore = request.app.state.history
    repository: LiteratureRepository = request.app.state.repo
    return {
        "status": "ok",
        "service": "litflow-api",
        "version": __version__,
        "papers": len(dataset.papers),
        "graphReady": bool(graph and graph.ready),
        "historyReady": history.available,
        "ragEnabled": settings.rag_enabled,
        "ragReady": bool(request.app.state.rag_service.available),
        "ragParser": settings.rag_parser,
        "ragEmbeddingModel": request.app.state.rag_service.config.embedding_identity,
        "llmConfigured": llm.configured,
        "isolated": settings.isolation_enabled,
        "authConfigured": bool(settings.auth_secret),
        "storage": "postgres" if repository.available else "files",
        "revision": getattr(request.app.state, "revision", 0),
    }


@app.get("/api/v1/overview")
async def overview(
    request: Request,
    scope: Scope = Query(default="personal"),
) -> dict[str, Any]:
    actor = _actor(request)
    dataset = await _scope_dataset(request, actor, scope)
    graph: GraphStore | None = request.app.state.graph
    llm: LlmConfig = request.app.state.llm
    history: HistoryStore = request.app.state.history
    payload = dataset.overview()
    if request.app.state.settings.isolation_enabled:
        graph_ready = True
        graph_stats = _library_graph_stats(dataset)
        graph_error = ""
    else:
        graph_ready = bool(graph and graph.ready)
        graph_stats = (
            await asyncio.to_thread(graph.stats)
            if graph is not None and graph.ready
            else {"papers": 0, "topics": 0, "authors": 0, "relations": 0}
        )
        graph_error = "" if graph_ready else (graph.last_error if graph is not None else "")
    payload["graph"] = {
        "ready": graph_ready,
        "stats": graph_stats,
        "error": graph_error,
    }
    payload["llm"] = {"configured": llm.configured, "model": llm.model}
    payload["history"] = {"available": history.available}
    rag_service: RagService = request.app.state.rag_service
    payload["rag"] = {
        "enabled": rag_service.config.enabled,
        "available": rag_service.available,
        "parser": rag_service.config.parser,
        "embeddingModel": rag_service.config.embedding_identity,
        "rerankEnabled": bool(
            rag_service.config.rerank_enabled and rag_service.config.rerank_base_url
        ),
    }
    payload["service"] = {"version": __version__}
    payload["scope"] = scope
    return payload


@app.get("/api/v1/topics")
async def topics(
    request: Request,
    scope: Scope = Query(default="personal"),
) -> dict[str, Any]:
    dataset = await _scope_dataset(request, _actor(request), scope)
    return {
        "topics": [topic.to_dict() for topic in dataset.topics.values()],
        "scope": scope,
    }


@app.get("/api/v1/topics/evolution")
async def topic_evolution(
    request: Request,
    scope: Scope = Query(default="personal"),
) -> dict[str, Any]:
    dataset = await _scope_dataset(request, _actor(request), scope)
    payload = dataset.evolution_payload()
    payload["scope"] = scope
    return payload


@app.get("/api/topic-evolution")
async def legacy_topic_evolution(request: Request) -> dict[str, Any]:
    return await topic_evolution(request, "personal")


@app.post("/api/v1/search/keyword")
async def keyword_search(request: Request, body: SearchRequest) -> dict[str, Any]:
    dataset = await _scope_dataset(request, _actor(request), body.scope)
    graph = None if request.app.state.settings.isolation_enabled else request.app.state.graph
    payload = await asyncio.to_thread(
        _keyword_search, dataset, graph, body.query, body.limit
    )
    payload["scope"] = body.scope
    return payload


@app.get("/api/search")
async def legacy_keyword_search(
    request: Request,
    keyword: str = Query(default="", max_length=500),
) -> dict[str, Any]:
    dataset = await _user_dataset(request, _actor(request))
    graph = None if request.app.state.settings.isolation_enabled else request.app.state.graph
    return await asyncio.to_thread(_keyword_search, dataset, graph, keyword, 20)


@app.post("/api/v1/search/semantic")
async def semantic_search(request: Request, body: SearchRequest) -> dict[str, Any]:
    dataset = await _scope_dataset(request, _actor(request), body.scope)
    payload = await asyncio.to_thread(dataset.semantic_search, body.query, body.limit)
    payload["scope"] = body.scope
    return payload


@app.get("/api/semantic-search")
async def legacy_semantic_search(
    request: Request,
    q: str = Query(default="", max_length=500),
    k: int = Query(default=10, ge=1, le=50),
) -> dict[str, Any]:
    dataset = await _user_dataset(request, _actor(request))
    return await asyncio.to_thread(dataset.semantic_search, q, k)


@app.post("/api/v1/graph/explore")
async def graph_explore(request: Request, body: GraphRequest) -> dict[str, Any]:
    dataset = await _scope_dataset(request, _actor(request), body.scope)
    payload = await asyncio.to_thread(
        dataset.graph_explore,
        query=body.query,
        topic_id=body.topic_id,
        limit=body.limit,
    )
    payload["scope"] = body.scope
    return payload


@app.post("/api/v1/analytics/overview")
async def analytics_overview(request: Request, body: AnalyticsRequest) -> dict[str, Any]:
    actor = _actor(request)
    settings: Settings = request.app.state.settings
    repository: LiteratureRepository = request.app.state.repo
    dataset = await _scope_dataset(request, actor, body.scope)
    global_revision = int(getattr(request.app.state, "revision", 0))
    if body.scope == "public":
        public_revision = (
            await asyncio.to_thread(repository.get_public_revision)
            if repository.available
            else 0
        )
        dataset_revision = public_revision
        library_revision = public_revision
    elif settings.isolation_enabled and repository.available:
        dataset_revision = global_revision
        library_revision = await asyncio.to_thread(repository.get_user_revision, actor.user_id)
    else:
        dataset_revision = global_revision
        library_revision = global_revision
    return await asyncio.to_thread(
        build_analytics_overview,
        dataset,
        topic_id=body.topic_id,
        from_year=body.from_year,
        scope=body.scope,
        dataset_revision=dataset_revision,
        library_revision=library_revision,
    )


@app.get("/api/v1/context")
async def context(
    request: Request,
    topic: str = Query(default="", max_length=300),
    k: int = Query(default=8, ge=1, le=20),
    scope: Scope = Query(default="personal"),
) -> dict[str, Any]:
    dataset = await _scope_dataset(request, _actor(request), scope)
    payload = await asyncio.to_thread(dataset.build_context, topic, k)
    if isinstance(payload, dict):
        payload["scope"] = scope
    return payload


@app.get("/api/context")
async def legacy_context(
    request: Request,
    topic: str = Query(default="", max_length=300),
    k: int = Query(default=8, ge=1, le=20),
) -> dict[str, Any]:
    return await context(request, topic, k, "personal")


@app.post("/api/v1/survey-draft")
async def survey_draft(request: Request, body: SurveyRequest) -> dict[str, Any]:
    actor = _actor(request)
    dataset = await _scope_dataset(request, actor, body.scope)
    llm: LlmConfig = request.app.state.llm
    history: HistoryStore = request.app.state.history
    rag_service: RagService = request.app.state.rag_service
    rag_info: dict[str, Any] = {"requested": bool(body.fulltext), "used": False}
    fulltext_evidence: list[dict[str, Any]] = []
    if body.matrix_id:
        research_repository = _require_research_repository(request)
        matrix = await asyncio.to_thread(
            research_repository.get_matrix_project,
            actor.user_id,
            body.matrix_id,
        )
        if matrix is None:
            raise HTTPException(status_code=404, detail="未找到证据矩阵")
        columns = {item["key"]: item for item in matrix.get("columns") or []}
        for row in matrix.get("rows") or []:
            for column_key, cell in (row.get("cells") or {}).items():
                if cell.get("status") != "verified" or not str(cell.get("value") or "").strip():
                    continue
                column = columns.get(column_key, {"name": column_key})
                evidence_items = cell.get("evidence") or []
                page_values = [
                    int(item["pageStart"])
                    for item in evidence_items
                    if item.get("pageStart") is not None
                ]
                page_ends = [
                    int(item["pageEnd"])
                    for item in evidence_items
                    if item.get("pageEnd") is not None
                ]
                sections = []
                for item in evidence_items:
                    section = " · ".join(
                        part
                        for part in (item.get("section"), item.get("subsection"))
                        if part
                    )
                    if section and section not in sections:
                        sections.append(section)
                quote_lines = [
                    f"字段「{column.get('name') or column_key}」的人工确认结果："
                    f"{str(cell.get('value') or '').strip()}"
                ]
                if evidence_items:
                    quote_lines.append(
                        "对应原文证据："
                        + " / ".join(
                            str(item.get("quote") or "").strip()[:900]
                            for item in evidence_items[:2]
                            if str(item.get("quote") or "").strip()
                        )
                    )
                fulltext_evidence.append(
                    {
                        "paperId": row.get("paperId"),
                        "title": row.get("title"),
                        "year": row.get("year"),
                        "pageStart": min(page_values) if page_values else None,
                        "pageEnd": max(page_ends or page_values) if page_ends or page_values else None,
                        "section": "；".join(sections),
                        "quote": "\n".join(quote_lines)[:1800],
                        "sourceType": "verified_matrix_cell",
                        "columnKey": column_key,
                    }
                )
        if not fulltext_evidence:
            raise HTTPException(
                status_code=422,
                detail="证据矩阵还没有人工确认的非空单元格",
            )
        rag_info = {
            "requested": True,
            "used": True,
            "available": True,
            "matrixId": body.matrix_id,
            "matrixEvidenceCount": len(fulltext_evidence),
            "verifiedOnly": True,
        }
    elif body.fulltext:
        if rag_service.available:
            paper_ids = [paper.id for paper in dataset.papers]
            retrieval = await asyncio.to_thread(
                rag_service.retrieve,
                body.topic,
                paper_ids,
                limit=min(12, max(6, body.k)),
                rerank=None,
                scope=body.scope,
                viewer_user_id=actor.user_id,
            )
            fulltext_evidence = list(retrieval.get("evidence") or [])[:12]
            rag_info.update(
                {
                    "available": True,
                    "used": bool(fulltext_evidence),
                    "engine": retrieval.get("engine"),
                    "degraded": retrieval.get("degraded"),
                    "degradedReasons": retrieval.get("degradedReasons") or [],
                    "evidenceCount": len(fulltext_evidence),
                }
            )
        else:
            rag_info.update(
                {
                    "available": False,
                    "used": False,
                    "reason": rag_service.repository.last_error
                    or "RAG 未启用或存储不可用",
                }
            )
    try:
        draft = await generate_survey(
            dataset,
            llm,
            topic=body.topic,
            k=body.k,
            focus=body.focus,
            style=body.style,
            fulltext_evidence=fulltext_evidence,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    draft["id"] = None
    draft["saved"] = False
    draft["scope"] = body.scope
    draft["rag"] = rag_info
    if body.save and history.available:
        try:
            draft["id"] = await asyncio.to_thread(
                history.save,
                owner=actor.user_id,
                topic=draft["topic"],
                k=body.k,
                draft=draft,
            )
            draft["saved"] = True
        except Exception as exc:
            logger.warning("Failed to persist survey draft: %s", exc)
            history.available = False
            history.last_error = str(exc)
    return draft


@app.get("/api/survey-draft")
async def legacy_survey_draft(
    request: Request,
    topic: str = Query(default="", max_length=300),
    k: int = Query(default=8, ge=1, le=15),
) -> dict[str, Any]:
    actor = _actor(request)
    dataset = await _user_dataset(request, actor)
    llm: LlmConfig = request.app.state.llm
    if not topic.strip():
        return {
            "topic": "",
            "dryRun": True,
            "draftMarkdown": "",
            "structured": {},
            "papers": [],
        }
    return await generate_survey(dataset, llm, topic=topic, k=k)


@app.get("/api/v1/surveys")
async def list_surveys(
    request: Request,
    limit: int = Query(default=20, ge=1, le=50),
) -> dict[str, Any]:
    actor = _actor(request)
    history: HistoryStore = request.app.state.history
    if not history.available:
        return {
            "items": [],
            "available": False,
            "reason": history.last_error or "数据库历史记录未启用",
        }
    try:
        items = await asyncio.to_thread(history.list, owner=actor.user_id, limit=limit)
        return {"items": items, "available": True}
    except Exception as exc:
        logger.warning("Failed to list survey history: %s", exc)
        return {"items": [], "available": False, "reason": str(exc)}


@app.get("/api/v1/surveys/{draft_id}")
async def get_survey(request: Request, draft_id: str) -> dict[str, Any]:
    actor = _actor(request)
    history: HistoryStore = request.app.state.history
    if not history.available:
        raise HTTPException(status_code=503, detail="调查历史记录暂不可用")
    try:
        item = await asyncio.to_thread(
            history.get, owner=actor.user_id, draft_id=draft_id
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail="未找到该综述记录")
    return item


@app.post("/api/v1/ingest/runs", status_code=202)
async def create_ingest_run(
    request: Request,
    body: IngestRunRequest,
) -> dict[str, Any]:
    actor = _actor(request)
    repository: LiteratureRepository = request.app.state.repo
    if not repository.available:
        raise HTTPException(status_code=503, detail="PostgreSQL 数据层未启用")
    settings = request.app.state.settings
    sources = body.sources or list(settings.ingest_sources)
    queries = body.queries or list(settings.ingest_queries)
    normalized_sources = [item.strip().lower() for item in sources if item.strip()]
    invalid_sources = [
        item for item in normalized_sources if item not in SOURCE_REGISTRY
    ]
    if invalid_sources:
        raise HTTPException(
            status_code=422,
            detail=f"不支持的数据源: {', '.join(invalid_sources)}",
        )
    run_id = await asyncio.to_thread(
        repository.enqueue_run,
        kind="ingest",
        trigger="manual",
        sources=normalized_sources,
        queries=queries,
        params={
            "per_query_limit": body.per_query_limit,
            "max_results": body.max_results,
        },
        owner_user_id=actor.user_id,
    )
    return {"id": run_id, "status": "queued"}


@app.post("/api/v1/search/live")
async def live_paper_search(
    request: Request,
    body: LivePaperSearchRequest,
) -> dict[str, Any]:
    actor = _actor(request)
    repository: LiteratureRepository = request.app.state.repo
    settings: Settings = request.app.state.settings
    if body.persist and not repository.available:
        raise HTTPException(status_code=503, detail="PostgreSQL 数据层未启用，无法落库")
    service = LivePaperSearchService(
        settings,
        repository,
        rag_repository=request.app.state.rag_repo,
    )
    try:
        return await asyncio.to_thread(
            service.search,
            query=body.query,
            sources=body.sources,
            recent_years=body.recent_years,
            from_year=body.from_year,
            to_year=body.to_year,
            limit_per_source=body.limit_per_source,
            max_results=body.max_results,
            sort_by=body.sort_by,
            persist=body.persist,
            user_id=actor.user_id if settings.isolation_enabled else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/ingest/runs")
async def list_ingest_runs(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    actor = _actor(request)
    repository: LiteratureRepository = request.app.state.repo
    items = await asyncio.to_thread(
        repository.list_runs,
        limit,
        owner_user_id=actor.user_id if request.app.state.settings.isolation_enabled else None,
        include_system=actor.is_admin and request.app.state.settings.isolation_enabled,
    )
    return {"items": items, "available": repository.available}


@app.get("/api/v1/ingest/runs/{run_id}")
async def get_ingest_run(request: Request, run_id: str) -> dict[str, Any]:
    actor = _actor(request)
    repository: LiteratureRepository = request.app.state.repo
    if not repository.available:
        raise HTTPException(status_code=503, detail="PostgreSQL 数据层未启用")
    item = await asyncio.to_thread(
        repository.get_run,
        run_id,
        owner_user_id=actor.user_id if request.app.state.settings.isolation_enabled else None,
        include_system=actor.is_admin and request.app.state.settings.isolation_enabled,
    )
    if item is None:
        raise HTTPException(status_code=404, detail="未找到该采集任务")
    return item


@app.get("/api/v1/ingest/sources")
async def list_ingest_sources(request: Request) -> dict[str, Any]:
    _actor(request)
    repository: LiteratureRepository = request.app.state.repo
    settings = request.app.state.settings
    states = await asyncio.to_thread(repository.list_source_states)
    return {
        "configured": list(settings.ingest_sources),
        "available": sorted(SOURCE_REGISTRY),
        "states": states,
        "scheduler": {
            "enabled": settings.ingest_enabled,
            "schedule": f"{settings.ingest_schedule_hour:02d}:{settings.ingest_schedule_minute:02d}",
            "timezone": "Asia/Shanghai",
        },
    }


@app.get("/api/v1/library/papers")
async def list_library_papers(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    actor = _actor(request)
    repository: LiteratureRepository = request.app.state.repo
    if not repository.available:
        raise HTTPException(status_code=503, detail="PostgreSQL 数据层未启用")
    items = await asyncio.to_thread(repository.list_user_papers, actor.user_id, limit)
    return {
        "userId": actor.user_id,
        "items": items,
        "revision": await asyncio.to_thread(repository.get_user_revision, actor.user_id),
    }


@app.delete("/api/v1/library/papers/{paper_id}")
async def remove_library_paper(request: Request, paper_id: str) -> dict[str, Any]:
    actor = _actor(request)
    repository: LiteratureRepository = request.app.state.repo
    if not repository.available:
        raise HTTPException(status_code=503, detail="PostgreSQL 数据层未启用")
    deleted = await asyncio.to_thread(repository.remove_user_paper, actor.user_id, paper_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="文献库中未找到该论文")
    _invalidate_user_dataset(request, actor.user_id)
    return {"deleted": True, "paperId": paper_id}


@app.post("/api/v1/admin/library/assign")
async def assign_legacy_papers(
    request: Request,
    body: AssignLibraryRequest,
) -> dict[str, Any]:
    actor = _actor(request)
    _require_admin(actor)
    repository: LiteratureRepository = request.app.state.repo
    if not repository.available:
        raise HTTPException(status_code=503, detail="PostgreSQL 数据层未启用")
    target_user_id = "".join(ch for ch in body.user_id if ch.isprintable()).strip()
    if not target_user_id:
        raise HTTPException(status_code=422, detail="目标用户 ID 无效")
    added = await asyncio.to_thread(
        repository.assign_papers_to_user,
        target_user_id,
        body.paper_ids,
        added_via="migration",
    )
    _invalidate_user_dataset(request, target_user_id)
    return {"userId": target_user_id, "assigned": added}


@app.post("/api/v1/admin/rebuild-index", status_code=202)
async def rebuild_index(request: Request) -> dict[str, Any]:
    actor = _actor(request)
    _require_admin(actor)
    repository: LiteratureRepository = request.app.state.repo
    if not repository.available:
        raise HTTPException(status_code=503, detail="PostgreSQL 数据层未启用")
    run_id = await asyncio.to_thread(
        repository.enqueue_run,
        kind="rebuild_index",
        trigger="manual",
        sources=[],
        queries=[],
        params={},
        owner_user_id=actor.user_id if request.app.state.settings.isolation_enabled else None,
    )
    return {"id": run_id, "kind": "rebuild_index", "status": "queued"}


@app.post("/api/v1/admin/rebuild-graph", status_code=202)
async def rebuild_graph(request: Request) -> dict[str, Any]:
    actor = _actor(request)
    _require_admin(actor)
    repository: LiteratureRepository = request.app.state.repo
    if repository.available:
        run_id = await asyncio.to_thread(
            repository.enqueue_run,
            kind="rebuild_graph",
            trigger="manual",
            sources=[],
            queries=[],
            params={},
            owner_user_id=actor.user_id if request.app.state.settings.isolation_enabled else None,
        )
        return {"id": run_id, "kind": "rebuild_graph", "status": "queued"}
    settings = request.app.state.settings
    if settings.isolation_enabled:
        return {"status": "succeeded", "error": ""}
    dataset = request.app.state.dataset
    new_graph = GraphStore(settings, dataset)
    ok = await asyncio.to_thread(new_graph.connect_and_sync, True)
    old_graph: GraphStore = request.app.state.graph
    await asyncio.to_thread(old_graph.close)
    request.app.state.graph = new_graph
    return {"status": "succeeded" if ok else "failed", "error": new_graph.last_error}


@app.post("/api/v1/admin/reload")
async def reload_dataset(request: Request) -> dict[str, Any]:
    actor = _actor(request)
    _require_admin(actor)
    repository: LiteratureRepository = request.app.state.repo
    if not repository.available:
        raise HTTPException(status_code=503, detail="PostgreSQL 数据层未启用")
    if request.app.state.settings.isolation_enabled:
        _invalidate_user_dataset(request, actor.user_id)
        dataset = await _user_dataset(request, actor)
        return {
            "papers": len(dataset.papers),
            "revision": await asyncio.to_thread(repository.get_user_revision, actor.user_id),
        }
    settings = request.app.state.settings
    async with request.app.state.refresh_lock:
        dataset = await _load_dataset_from_repository(
            request.app,
            settings,
            repository,
            force_graph=False,
        )
    return {
        "papers": len(dataset.papers),
        "revision": getattr(request.app.state, "revision", 0),
    }


@app.post("/api/v1/admin/export")
async def export_dataset(request: Request) -> dict[str, Any]:
    actor = _actor(request)
    _require_admin(actor)
    repository: LiteratureRepository = request.app.state.repo
    if repository.available:
        run_id = await asyncio.to_thread(
            repository.enqueue_run,
            kind="export",
            trigger="manual",
            sources=[],
            queries=[],
            params={},
            owner_user_id=actor.user_id if request.app.state.settings.isolation_enabled else None,
        )
        return {"id": run_id, "kind": "export", "status": "queued"}
    settings = request.app.state.settings
    if settings.isolation_enabled:
        raise HTTPException(status_code=503, detail="用户文献导出需要 PostgreSQL 数据层")
    dataset = request.app.state.dataset
    result = await asyncio.to_thread(export_all, dataset, settings.export_dir)
    return {"status": "succeeded", **result}


def _require_research_repository(request: Request) -> ResearchRepository:
    repository: ResearchRepository = request.app.state.research_repo
    if not repository.available:
        raise HTTPException(
            status_code=503,
            detail=repository.last_error or "科研证据工作台数据层不可用",
        )
    return repository


@app.get("/api/v1/research/papers")
async def research_papers(
    request: Request,
    scope: RagScope = Query(default="personal"),
    limit: int = Query(default=200, ge=1, le=500),
) -> dict[str, Any]:
    actor = _actor(request)
    papers = await _research_scope_papers(request, actor, scope)
    papers.sort(
        key=lambda paper: (
            -(paper.year or 0),
            -(paper.citations or 0),
            paper.title.lower(),
        )
    )
    return {
        "scope": scope,
        "total": len(papers),
        "items": [
            {
                "id": paper.id,
                "title": paper.title,
                "year": paper.year,
                "authors": paper.authors,
                "doi": paper.doi,
                "venue": paper.venue,
                "citations": paper.citations,
                "url": paper.url,
            }
            for paper in papers[:limit]
        ],
    }


@app.post("/api/v1/research/citations", status_code=202)
async def create_citation_exploration(
    request: Request,
    body: CitationExpandRequest,
) -> dict[str, Any]:
    actor = _actor(request)
    repository = _require_research_repository(request)
    if (
        body.year_from is not None
        and body.year_to is not None
        and body.year_from > body.year_to
    ):
        raise HTTPException(status_code=422, detail="year_from 不能大于 year_to")
    if body.limit_mode == "limited" and body.limit_per_seed is None:
        raise HTTPException(status_code=422, detail="有限数量模式必须提供 limit_per_seed")
    limit_per_seed = None if body.limit_mode == "all" else body.limit_per_seed
    seeds = list(dict.fromkeys(body.seeds))
    allowed_ids, denied_ids = await _rag_allowed_paper_ids(
        request,
        actor,
        body.scope,
        seeds,
    )
    if denied_ids:
        raise HTTPException(status_code=403, detail="种子论文包含无权访问或不在当前范围的论文")
    seed_identities = await asyncio.to_thread(
        repository.load_seed_identities,
        allowed_ids[:20],
    )
    if not seed_identities:
        raise HTTPException(status_code=404, detail="没有找到可展开的种子论文")
    exploration = await asyncio.to_thread(
        repository.create_citation_exploration,
        owner_user_id=actor.user_id,
        scope=body.scope,
        seeds=seed_identities,
        direction=body.direction,
        limit_mode=body.limit_mode,
        limit_per_seed=limit_per_seed,
        year_from=body.year_from,
        year_to=body.year_to,
        source=body.source,
    )
    return exploration


@app.get("/api/v1/research/citations")
async def list_citation_explorations(
    request: Request,
    limit: int = Query(default=12, ge=1, le=50),
) -> dict[str, Any]:
    actor = _actor(request)
    repository = _require_research_repository(request)
    items = await asyncio.to_thread(
        repository.list_citation_explorations,
        actor.user_id,
        limit=limit,
    )
    return {"items": items}


@app.get("/api/v1/research/citations/{exploration_id}")
async def get_citation_exploration(
    request: Request,
    exploration_id: str,
) -> dict[str, Any]:
    actor = _actor(request)
    repository = _require_research_repository(request)
    exploration = await asyncio.to_thread(
        repository.get_citation_exploration,
        actor.user_id,
        exploration_id,
    )
    if exploration is None:
        raise HTTPException(status_code=404, detail="未找到引文探索记录")
    return exploration


@app.post("/api/v1/research/citations/{exploration_id}/import")
async def import_citation_candidates(
    request: Request,
    exploration_id: str,
    body: CitationImportRequest,
) -> dict[str, Any]:
    actor = _actor(request)
    research_repository = _require_research_repository(request)
    candidates = await asyncio.to_thread(
        research_repository.get_citation_candidates_for_import,
        actor.user_id,
        exploration_id,
        body.candidate_ids,
    )
    if candidates is None:
        raise HTTPException(status_code=404, detail="未找到引文探索记录")
    if not candidates:
        raise HTTPException(status_code=404, detail="未找到可导入的候选论文")
    normalized_records: list[dict[str, Any]] = []
    successful_candidate_ids: list[str] = []
    for candidate in candidates:
        record = dict(candidate.get("record") or {})
        record.pop("referenced_works", None)
        record["citations"] = candidate.get("citations", 0)
        normalized = normalize_raw_paper(record, default_source="citation_snowball")
        if normalized is None:
            continue
        normalized_records.append(normalized)
        successful_candidate_ids.append(str(candidate["id"]))
    if not normalized_records:
        raise HTTPException(status_code=422, detail="候选论文缺少可导入的标题")
    literature_repository: LiteratureRepository = request.app.state.repo
    if not literature_repository.available:
        raise HTTPException(status_code=503, detail="文献库 PostgreSQL 数据层未启用")
    stats = await asyncio.to_thread(
        literature_repository.upsert_papers,
        normalized_records,
        user_id=actor.user_id,
        added_via="citation_snowball",
        source_query=f"citation:{exploration_id}",
    )
    await asyncio.to_thread(
        rebuild_derivatives,
        request.app.state.settings,
        literature_repository,
        user_id=actor.user_id,
    )
    _invalidate_user_dataset(request, actor.user_id)
    paper_ids = [str(item) for item in stats.get("paperIds") or []]
    await asyncio.to_thread(
        research_repository.mark_citation_candidates_imported,
        exploration_id,
        successful_candidate_ids[: len(paper_ids)],
        paper_ids,
    )
    rag_result: dict[str, Any] = {
        "enabled": False,
        "queued": 0,
        "existing": 0,
        "jobIds": [],
    }
    if body.index:
        rag_result = await asyncio.to_thread(
            enqueue_rag_for_records,
            request.app.state.settings,
            normalized_records[: len(paper_ids)],
            rag_repository=request.app.state.rag_repo,
        )
    return {
        "explorationId": exploration_id,
        "imported": len(paper_ids),
        "paperIds": paper_ids,
        "inserted": stats.get("inserted", 0),
        "updated": stats.get("updated", 0),
        "revision": stats.get("revision"),
        "rag": rag_result,
        "candidateIds": successful_candidate_ids[: len(paper_ids)],
    }


@app.post("/api/v1/research/citations/{exploration_id}/decision")
async def decide_citation_candidates(
    request: Request,
    exploration_id: str,
    body: CitationDecisionRequest,
) -> dict[str, Any]:
    actor = _actor(request)
    repository = _require_research_repository(request)
    updated = await asyncio.to_thread(
        repository.decide_citation_candidates,
        actor.user_id,
        exploration_id,
        body.candidate_ids,
        body.decision,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="未找到探索记录或候选论文")
    return {"updated": updated, "decision": body.decision}


@app.get("/api/v1/research/matrices/templates")
async def matrix_templates(request: Request) -> dict[str, Any]:
    _actor(request)
    return {
        "items": [
            {
                "id": "cs-ai",
                "name": "计算机与 AI 论文通用模板",
                "columns": list(DEFAULT_MATRIX_COLUMNS),
            }
        ]
    }


@app.post("/api/v1/research/matrices", status_code=202)
async def create_matrix_project(
    request: Request,
    body: MatrixCreateRequest,
) -> dict[str, Any]:
    actor = _actor(request)
    repository = _require_research_repository(request)
    paper_ids = list(dict.fromkeys(body.papers))
    allowed_ids, denied_ids = await _rag_allowed_paper_ids(
        request,
        actor,
        body.scope,
        paper_ids,
    )
    if denied_ids:
        raise HTTPException(status_code=403, detail="证据矩阵包含无权访问或不在当前范围的论文")
    papers_by_id = {
        paper.id: paper
        for paper in await _research_scope_papers(request, actor, body.scope)
    }
    selected_papers = [
        {
            "id": paper_id,
            "title": papers_by_id[paper_id].title,
            "year": papers_by_id[paper_id].year,
        }
        for paper_id in allowed_ids[:40]
        if paper_id in papers_by_id
    ]
    if not selected_papers:
        raise HTTPException(status_code=404, detail="没有找到可对比的论文")
    custom_fields = [item.strip()[:80] for item in body.custom_fields if item.strip()]
    columns = normalize_columns(custom_fields)
    project = await asyncio.to_thread(
        repository.create_matrix_project,
        owner_user_id=actor.user_id,
        title=body.title,
        research_question=body.research_question,
        template=body.template,
        scope=body.scope,
        columns=columns,
        papers=selected_papers,
    )
    return project


@app.get("/api/v1/research/matrices")
async def list_matrix_projects(
    request: Request,
    limit: int = Query(default=20, ge=1, le=50),
) -> dict[str, Any]:
    actor = _actor(request)
    repository = _require_research_repository(request)
    items = await asyncio.to_thread(
        repository.list_matrix_projects,
        actor.user_id,
        limit=limit,
    )
    return {"items": items}


@app.get("/api/v1/research/matrices/{project_id}")
async def get_matrix_project(
    request: Request,
    project_id: str,
) -> dict[str, Any]:
    actor = _actor(request)
    repository = _require_research_repository(request)
    project = await asyncio.to_thread(
        repository.get_matrix_project,
        actor.user_id,
        project_id,
    )
    if project is None:
        raise HTTPException(status_code=404, detail="未找到证据矩阵")
    return project


@app.post("/api/v1/research/matrices/{project_id}/cells/{row_id}/{column_key}")
async def update_matrix_cell(
    request: Request,
    project_id: str,
    row_id: str,
    column_key: str,
    body: MatrixCellUpdateRequest,
) -> dict[str, Any]:
    actor = _actor(request)
    repository = _require_research_repository(request)
    cell = await asyncio.to_thread(
        repository.update_matrix_cell,
        owner_user_id=actor.user_id,
        project_id=project_id,
        row_id=row_id,
        column_key=column_key,
        value=body.value,
        status=body.status,
        note=body.note,
    )
    if cell is None:
        raise HTTPException(status_code=404, detail="未找到证据矩阵单元格")
    return cell


@app.post("/api/v1/research/matrices/{project_id}/retry", status_code=202)
async def retry_matrix_project(
    request: Request,
    project_id: str,
) -> dict[str, Any]:
    actor = _actor(request)
    repository = _require_research_repository(request)
    updated = await asyncio.to_thread(
        repository.retry_matrix_project,
        actor.user_id,
        project_id,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="未找到证据矩阵")
    return {"id": project_id, "status": "queued"}


def _require_rag_service(request: Request) -> RagService:
    service: RagService = request.app.state.rag_service
    if not service.config.enabled:
        raise HTTPException(status_code=503, detail="RAG 功能尚未启用")
    if not service.repository.available:
        raise HTTPException(
            status_code=503,
            detail=service.repository.last_error or "RAG 存储不可用",
        )
    return service


@app.get("/api/v1/rag/status")
async def rag_status(
    request: Request,
    scope: RagScope = Query(default="personal"),
    paper_id: str | None = Query(default=None, max_length=200),
) -> dict[str, Any]:
    actor = _actor(request)
    requested = [paper_id] if paper_id else None
    allowed_ids, denied_ids = await _rag_allowed_paper_ids(
        request,
        actor,
        scope,
        requested,
    )
    if paper_id and not allowed_ids:
        raise HTTPException(status_code=404, detail="论文不在当前可访问范围内")
    service: RagService = request.app.state.rag_service
    payload = await asyncio.to_thread(service.status, allowed_ids)
    payload["scope"] = scope
    payload["accessiblePapers"] = len(allowed_ids)
    if denied_ids:
        payload["deniedCount"] = len(denied_ids)
    return payload


@app.post("/api/v1/rag/index", status_code=202)
async def rag_index(
    request: Request,
    body: RagIndexRequest,
) -> dict[str, Any]:
    actor = _actor(request)
    service = _require_rag_service(request)
    if body.scope != "personal" and not actor.is_admin:
        raise HTTPException(status_code=403, detail="公共文献池索引需要管理员权限")
    requested = body.paper_ids or None
    allowed_ids, denied_ids = await _rag_allowed_paper_ids(
        request,
        actor,
        body.scope,
        requested,
    )
    if denied_ids:
        raise HTTPException(status_code=403, detail="请求包含无权访问或不在当前范围的论文")
    selected_ids = allowed_ids[:500]
    truncated = max(0, len(allowed_ids) - len(selected_ids))
    if not selected_ids:
        return {
            "scope": body.scope,
            "selected": 0,
            "queued": 0,
            "existing": 0,
            "truncated": 0,
            "jobIds": [],
        }
    result = await asyncio.to_thread(
        service.enqueue,
        selected_ids,
        reindex=body.reindex,
    )
    return {
        "scope": body.scope,
        "selected": len(selected_ids),
        "truncated": truncated,
        **result,
    }


@app.post("/api/v1/rag/evidence")
async def rag_evidence(
    request: Request,
    body: RagEvidenceRequest,
) -> dict[str, Any]:
    actor = _actor(request)
    service = _require_rag_service(request)
    if (
        body.year_from is not None
        and body.year_to is not None
        and body.year_from > body.year_to
    ):
        raise HTTPException(status_code=422, detail="year_from 不能大于 year_to")
    allowed_ids, denied_ids = await _rag_allowed_paper_ids(
        request,
        actor,
        body.scope,
        body.paper_ids or None,
    )
    if body.paper_ids and denied_ids:
        raise HTTPException(status_code=403, detail="请求包含无权访问或不在当前范围的论文")
    payload = await asyncio.to_thread(
        service.retrieve,
        body.query,
        allowed_ids,
        limit=body.limit,
        rerank=body.rerank,
        scope=body.scope,
        viewer_user_id=actor.user_id,
        year_from=body.year_from,
        year_to=body.year_to,
    )
    payload["scope"] = body.scope
    payload["accessiblePapers"] = len(allowed_ids)
    return payload


@app.post("/api/v1/rag/query")
async def rag_query(
    request: Request,
    body: RagQueryRequest,
) -> dict[str, Any]:
    actor = _actor(request)
    service = _require_rag_service(request)
    if (
        body.year_from is not None
        and body.year_to is not None
        and body.year_from > body.year_to
    ):
        raise HTTPException(status_code=422, detail="year_from 不能大于 year_to")
    allowed_ids, denied_ids = await _rag_allowed_paper_ids(
        request,
        actor,
        body.scope,
        body.paper_ids or None,
    )
    if body.paper_ids and denied_ids:
        raise HTTPException(status_code=403, detail="请求包含无权访问或不在当前范围的论文")
    llm: LlmConfig = request.app.state.llm
    if body.answer:
        payload = await service.answer(
            body.query,
            allowed_ids,
            llm,
            limit=body.limit,
            rerank=body.rerank,
            scope=body.scope,
            viewer_user_id=actor.user_id,
            year_from=body.year_from,
            year_to=body.year_to,
        )
    else:
        payload = await asyncio.to_thread(
            service.retrieve,
            body.query,
            allowed_ids,
            limit=body.limit,
            rerank=body.rerank,
            scope=body.scope,
            viewer_user_id=actor.user_id,
            year_from=body.year_from,
            year_to=body.year_to,
        )
        payload.update(
            {
                "answer": "",
                "citedRefIds": [],
                "invalidCitations": [],
                "model": llm.model,
            }
        )
    payload["scope"] = body.scope
    payload["accessiblePapers"] = len(allowed_ids)
    return payload


@app.post("/api/v1/rag/upload", status_code=202)
async def rag_upload(
    request: Request,
    body: RagUploadRequest,
) -> dict[str, Any]:
    actor = _actor(request)
    service = _require_rag_service(request)
    settings: Settings = request.app.state.settings
    repository: LiteratureRepository = request.app.state.repo
    if not repository.available:
        raise HTTPException(status_code=503, detail="PostgreSQL 数据层未启用")
    suffix = Path(body.filename).suffix.lower()
    if suffix not in {".pdf", ".txt", ".md"}:
        raise HTTPException(status_code=422, detail="仅支持 PDF、TXT 或 Markdown 文件")
    max_bytes = max(1, settings.rag_max_file_mb) * 1024 * 1024
    if len(body.content_base64) > (max_bytes * 4 // 3 + 1024):
        raise HTTPException(status_code=413, detail="上传文件超过大小限制")
    try:
        raw = base64.b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=422, detail="文件内容不是有效的 Base64") from exc
    if not raw:
        raise HTTPException(status_code=422, detail="上传文件为空")
    if len(raw) > max_bytes:
        raise HTTPException(status_code=413, detail="上传文件超过大小限制")
    title = body.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="论文标题不能为空")
    digest = hashlib.sha256(raw).hexdigest()
    identity = hashlib.sha1(f"{actor.user_id}|{digest}".encode("utf-8")).hexdigest()
    paper_id = f"p-upload-{identity[:16]}"
    authors_list = [
        part.strip()
        for part in body.authors.replace(";", ",").split(",")
        if part.strip()
    ]
    record = {
        "id": paper_id,
        "dedup_key": f"upload:{identity}",
        "doi": "",
        "title": title,
        "abstract": body.abstract.strip(),
        "authors": body.authors.strip(),
        "authors_json": authors_list,
        "citations": 0,
        "source": "User Upload",
        "url": "",
        "pdf_url": "",
        "year": body.year,
        "keywords": "",
        "keywords_json": [],
        "venue": body.venue.strip(),
        "affiliation": "",
        "author_relation_notes": "",
        "subdomain": "",
        "content_hash": digest,
        "raw_payload": {
            "upload": {
                "filename": Path(body.filename).name,
                "ownerUserId": actor.user_id,
            }
        },
    }
    try:
        stats = await asyncio.to_thread(
            repository.upsert_papers,
            [record],
            user_id=actor.user_id,
            added_via="upload",
            public_pool=False,
        )
        stored_ids = list(stats.get("paperIds") or [paper_id])
        stored_id = str(stored_ids[0])
        downloader = PdfDownloader(service.config)
        saved = await asyncio.to_thread(
            downloader.save_bytes,
            stored_id,
            raw,
            suffix=suffix,
        )
        await asyncio.to_thread(
            service.repository.update_document,
            stored_id,
            owner_user_id=actor.user_id,
            source_type="upload",
            source_url="",
            storage_path=saved.relative_path,
            sha256=saved.sha256,
            status="pending",
            error="",
        )
        queued = await asyncio.to_thread(
            service.enqueue,
            [stored_id],
            reindex=True,
            payload={
                "storage_path": saved.relative_path,
                "ownerUserId": actor.user_id,
            },
        )
    except DownloadError as exc:
        status_code = 413 if "超过" in str(exc) else 422
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    _invalidate_user_dataset(request, actor.user_id)
    return {
        "paperId": stored_id,
        "bytes": len(raw),
        "filename": Path(body.filename).name,
        "sourceType": "upload",
        **queued,
    }


@app.delete("/api/v1/rag/documents/{paper_id}")
async def rag_delete_document(request: Request, paper_id: str) -> dict[str, Any]:
    actor = _actor(request)
    service = _require_rag_service(request)
    if not actor.is_admin:
        dataset = await _user_dataset(request, actor)
        if paper_id not in {paper.id for paper in dataset.papers}:
            raise HTTPException(status_code=404, detail="文献库中未找到该论文")
    result = await asyncio.to_thread(service.delete_document, paper_id)
    return result
