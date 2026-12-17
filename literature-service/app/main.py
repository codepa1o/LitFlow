from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import __version__
from .config import Settings, get_settings
from .dataset import LiteratureDataset
from .graph import GraphStore
from .history import HistoryStore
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


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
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
    logger.info(
        "Literature service ready: papers=%s graph=%s llm=%s history=%s",
        len(dataset.papers),
        graph.ready,
        llm.configured,
        history.available,
    )
    try:
        yield
    finally:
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
    return {
        "status": "ok",
        "service": "litflow-api",
        "version": __version__,
        "papers": len(dataset.papers),
        "graphReady": graph.ready,
        "historyReady": history.available,
        "llmConfigured": llm.configured,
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
