from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import __version__
from .config import Settings, get_settings
from .database import LiteratureRepository
from .dataset import LiteratureDataset
from .graph import GraphStore
from .history import HistoryStore
from .ingestion.sources import SOURCE_REGISTRY
from .processing.exports import export_all
from .survey import LlmConfig, generate_survey, load_llm_config

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)
logger = logging.getLogger(__name__)


class SearchRequest(BaseModel):
    query: str = Field(default="", max_length=500)
    limit: int = Field(default=10, ge=1, le=50)


class GraphRequest(BaseModel):
    query: str = Field(default="", max_length=500)
    topic_id: int | None = None
    limit: int = Field(default=36, ge=12, le=60)


class SurveyRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=300)
    k: int = Field(default=8, ge=1, le=15)
    focus: str = Field(default="", max_length=1000)
    style: str = Field(default="comprehensive", max_length=80)
    save: bool = True


class IngestRunRequest(BaseModel):
    sources: list[str] = Field(default_factory=list, max_length=10)
    queries: list[str] = Field(default_factory=list, max_length=30)
    per_query_limit: int = Field(default=5, ge=1, le=100)
    max_results: int = Field(default=40, ge=1, le=500)


async def _load_dataset_from_repository(
    app: FastAPI,
    settings: Settings,
    repository: LiteratureRepository,
    *,
    force_graph: bool = False,
) -> LiteratureDataset:
    snapshot = await asyncio.to_thread(repository.load_snapshot)
    dataset = await asyncio.to_thread(LiteratureDataset, settings, snapshot)
    new_graph = GraphStore(settings, dataset)
    synced = await asyncio.to_thread(new_graph.connect_and_sync, force_graph)
    old_graph: GraphStore | None = getattr(app.state, "graph", None)
    app.state.dataset = dataset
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
    app.state.revision = await asyncio.to_thread(repository.get_revision)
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
    if repository.available and await asyncio.to_thread(repository.count_papers) > 0:
        logger.info("Loading literature dataset from PostgreSQL")
        snapshot = await asyncio.to_thread(repository.load_snapshot)
        dataset = await asyncio.to_thread(LiteratureDataset, settings, snapshot)
    else:
        logger.info("Loading literature dataset from %s", settings.data_dir)
        dataset = await asyncio.to_thread(LiteratureDataset, settings)
    graph = GraphStore(settings, dataset)
    await asyncio.to_thread(graph.connect_and_sync)
    llm = load_llm_config(settings)
    history = HistoryStore(settings.database_url)
    if history.database_url:
        await asyncio.to_thread(history.ensure_schema)
    app.state.settings = settings
    app.state.dataset = dataset
    app.state.graph = graph
    app.state.llm = llm
    app.state.history = history
    app.state.repo = repository
    app.state.revision = await asyncio.to_thread(repository.get_revision) if repository.available else 0
    app.state.refresh_lock = asyncio.Lock()
    refresh_task: asyncio.Task | None = None
    if repository.available and settings.dataset_refresh_seconds > 0:
        refresh_task = asyncio.create_task(_dataset_refresh_loop(app))
    logger.info(
        "Literature service ready: papers=%s graph=%s llm=%s history=%s storage=%s",
        len(dataset.papers),
        graph.ready,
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
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Literature-User"],
    )


def _state(request: Request) -> tuple[LiteratureDataset, GraphStore, LlmConfig, HistoryStore]:
    return (
        request.app.state.dataset,
        request.app.state.graph,
        request.app.state.llm,
        request.app.state.history,
    )


def _owner(request: Request) -> str:
    raw = request.headers.get("X-Literature-User", "local-user")
    cleaned = "".join(ch for ch in raw if ch.isprintable())[:200].strip()
    return cleaned or "local-user"


def _keyword_search(
    dataset: LiteratureDataset,
    graph: GraphStore,
    query: str,
    limit: int,
) -> dict[str, Any]:
    cleaned = query.strip()
    if not cleaned:
        return {"query": "", "topics": [], "source": "none"}
    if graph.ready:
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
    dataset, graph, llm, history = _state(request)
    repository: LiteratureRepository = request.app.state.repo
    return {
        "status": "ok",
        "service": "litflow-api",
        "version": __version__,
        "papers": len(dataset.papers),
        "graphReady": graph.ready,
        "historyReady": history.available,
        "llmConfigured": llm.configured,
        "storage": "postgres" if repository.available else "files",
        "revision": getattr(request.app.state, "revision", 0),
    }


@app.get("/api/v1/overview")
async def overview(request: Request) -> dict[str, Any]:
    dataset, graph, llm, history = _state(request)
    payload = dataset.overview()
    graph_stats = (
        await asyncio.to_thread(graph.stats)
        if graph.ready
        else {"papers": 0, "topics": 0, "authors": 0, "relations": 0}
    )
    payload["graph"] = {
        "ready": graph.ready,
        "stats": graph_stats,
        "error": "" if graph.ready else graph.last_error,
    }
    payload["llm"] = {"configured": llm.configured, "model": llm.model}
    payload["history"] = {"available": history.available}
    payload["service"] = {"version": __version__}
    return payload


@app.get("/api/v1/topics")
async def topics(request: Request) -> dict[str, Any]:
    dataset, _, _, _ = _state(request)
    return {"topics": [topic.to_dict() for topic in dataset.topics.values()]}


@app.get("/api/v1/topics/evolution")
async def topic_evolution(request: Request) -> dict[str, Any]:
    dataset, _, _, _ = _state(request)
    return dataset.evolution_payload()


@app.get("/api/topic-evolution")
async def legacy_topic_evolution(request: Request) -> dict[str, Any]:
    return await topic_evolution(request)


@app.post("/api/v1/search/keyword")
async def keyword_search(request: Request, body: SearchRequest) -> dict[str, Any]:
    dataset, graph, _, _ = _state(request)
    return await asyncio.to_thread(
        _keyword_search, dataset, graph, body.query, body.limit
    )


@app.get("/api/search")
async def legacy_keyword_search(
    request: Request,
    keyword: str = Query(default="", max_length=500),
) -> dict[str, Any]:
    dataset, graph, _, _ = _state(request)
    return await asyncio.to_thread(_keyword_search, dataset, graph, keyword, 20)


@app.post("/api/v1/search/semantic")
async def semantic_search(request: Request, body: SearchRequest) -> dict[str, Any]:
    dataset, _, _, _ = _state(request)
    return await asyncio.to_thread(dataset.semantic_search, body.query, body.limit)


@app.get("/api/semantic-search")
async def legacy_semantic_search(
    request: Request,
    q: str = Query(default="", max_length=500),
    k: int = Query(default=10, ge=1, le=50),
) -> dict[str, Any]:
    dataset, _, _, _ = _state(request)
    return await asyncio.to_thread(dataset.semantic_search, q, k)


@app.post("/api/v1/graph/explore")
async def graph_explore(request: Request, body: GraphRequest) -> dict[str, Any]:
    dataset, _, _, _ = _state(request)
    return await asyncio.to_thread(
        dataset.graph_explore,
        query=body.query,
        topic_id=body.topic_id,
        limit=body.limit,
    )


@app.get("/api/v1/context")
async def context(
    request: Request,
    topic: str = Query(default="", max_length=300),
    k: int = Query(default=8, ge=1, le=20),
) -> dict[str, Any]:
    dataset, _, _, _ = _state(request)
    return await asyncio.to_thread(dataset.build_context, topic, k)


@app.get("/api/context")
async def legacy_context(
    request: Request,
    topic: str = Query(default="", max_length=300),
    k: int = Query(default=8, ge=1, le=20),
) -> dict[str, Any]:
    return await context(request, topic, k)


@app.post("/api/v1/survey-draft")
async def survey_draft(request: Request, body: SurveyRequest) -> dict[str, Any]:
    dataset, _, llm, history = _state(request)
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
    if body.save and history.available:
        try:
            draft["id"] = await asyncio.to_thread(
                history.save,
                owner=_owner(request),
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
    dataset, _, llm, _ = _state(request)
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
    _, _, _, history = _state(request)
    if not history.available:
        return {
            "items": [],
            "available": False,
            "reason": history.last_error or "数据库历史记录未启用",
        }
    try:
        items = await asyncio.to_thread(history.list, owner=_owner(request), limit=limit)
        return {"items": items, "available": True}
    except Exception as exc:
        logger.warning("Failed to list survey history: %s", exc)
        return {"items": [], "available": False, "reason": str(exc)}


@app.get("/api/v1/surveys/{draft_id}")
async def get_survey(request: Request, draft_id: str) -> dict[str, Any]:
    _, _, _, history = _state(request)
    if not history.available:
        raise HTTPException(status_code=503, detail="调查历史记录暂不可用")
    try:
        item = await asyncio.to_thread(
            history.get, owner=_owner(request), draft_id=draft_id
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
    )
    return {"id": run_id, "status": "queued"}


@app.get("/api/v1/ingest/runs")
async def list_ingest_runs(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    repository: LiteratureRepository = request.app.state.repo
    items = await asyncio.to_thread(repository.list_runs, limit)
    return {"items": items, "available": repository.available}


@app.get("/api/v1/ingest/runs/{run_id}")
async def get_ingest_run(request: Request, run_id: str) -> dict[str, Any]:
    repository: LiteratureRepository = request.app.state.repo
    if not repository.available:
        raise HTTPException(status_code=503, detail="PostgreSQL 数据层未启用")
    item = await asyncio.to_thread(repository.get_run, run_id)
    if item is None:
        raise HTTPException(status_code=404, detail="未找到该采集任务")
    return item


@app.get("/api/v1/ingest/sources")
async def list_ingest_sources(request: Request) -> dict[str, Any]:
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


@app.post("/api/v1/admin/rebuild-index", status_code=202)
async def rebuild_index(request: Request) -> dict[str, Any]:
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
    )
    return {"id": run_id, "kind": "rebuild_index", "status": "queued"}


@app.post("/api/v1/admin/rebuild-graph", status_code=202)
async def rebuild_graph(request: Request) -> dict[str, Any]:
    repository: LiteratureRepository = request.app.state.repo
    if repository.available:
        run_id = await asyncio.to_thread(
            repository.enqueue_run,
            kind="rebuild_graph",
            trigger="manual",
            sources=[],
            queries=[],
            params={},
        )
        return {"id": run_id, "kind": "rebuild_graph", "status": "queued"}
    settings = request.app.state.settings
    dataset = request.app.state.dataset
    new_graph = GraphStore(settings, dataset)
    ok = await asyncio.to_thread(new_graph.connect_and_sync, True)
    old_graph: GraphStore = request.app.state.graph
    await asyncio.to_thread(old_graph.close)
    request.app.state.graph = new_graph
    return {"status": "succeeded" if ok else "failed", "error": new_graph.last_error}


@app.post("/api/v1/admin/reload")
async def reload_dataset(request: Request) -> dict[str, Any]:
    repository: LiteratureRepository = request.app.state.repo
    if not repository.available:
        raise HTTPException(status_code=503, detail="PostgreSQL 数据层未启用")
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
    repository: LiteratureRepository = request.app.state.repo
    if repository.available:
        run_id = await asyncio.to_thread(
            repository.enqueue_run,
            kind="export",
            trigger="manual",
            sources=[],
            queries=[],
            params={},
        )
        return {"id": run_id, "kind": "export", "status": "queued"}
    settings = request.app.state.settings
    dataset = request.app.state.dataset
    result = await asyncio.to_thread(export_all, dataset, settings.export_dir)
    return {"status": "succeeded", **result}
