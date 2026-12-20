from __future__ import annotations

import asyncio
import logging
import os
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
from .ingestion.sources import SOURCE_REGISTRY
from .processing.exports import export_all
from .survey import LlmConfig, generate_survey, load_llm_config

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)
logger = logging.getLogger(__name__)

Scope = Literal["personal", "public"]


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
        "Literature service ready: isolated=%s papers=%s graph=%s llm=%s history=%s storage=%s",
        settings.isolation_enabled,
        len(dataset.papers),
        bool(graph and graph.ready),
        llm.configured,
        history.available,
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


def _invalidate_user_dataset(request: Request, user_id: str) -> None:
    cache: dict[str, tuple[tuple[int, int], LiteratureDataset]] = request.app.state.user_datasets
    cache.pop(user_id, None)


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
    try:
        draft = await generate_survey(
            dataset,
            llm,
            topic=body.topic,
            k=body.k,
            focus=body.focus,
            style=body.style,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    draft["id"] = None
    draft["saved"] = False
    draft["scope"] = body.scope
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
    service = LivePaperSearchService(settings, repository)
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
