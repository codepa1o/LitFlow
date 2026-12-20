from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Mapping

from deerflow_extension_api import extension
from deerflow_extension_api.plugins import (
    BackendAction,
    BrowserAssets,
    ModelTool,
    PluginContribution,
)

DEFAULT_SERVICE_URL = "http://litflow-api:8090"


def _service_authorization(user_id: str, *, is_admin: bool) -> str:
    secret = os.getenv("LITERATURE_AUTH_SECRET", "").strip()
    if not secret:
        raise RuntimeError("LITERATURE_AUTH_SECRET is not configured")
    issued_at = int(time.time())
    payload = {
        "v": 1,
        "aud": "litflow-api",
        "sub": user_id,
        "role": "admin" if is_admin else "user",
        "iat": issued_at,
        "exp": issued_at + 60,
    }
    encoded_payload = base64.urlsafe_b64encode(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).rstrip(b"=").decode("ascii")
    signature = hmac.new(
        secret.encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    encoded_signature = base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")
    return f"Bearer {encoded_payload}.{encoded_signature}"


def _make_action_handler(client: "LiteratureClient", action_name: str):
    async def handler(payload: Mapping[str, Any], context: Any) -> Any:
        return await client.action(action_name, payload, context)

    return handler


def _text(payload: Mapping[str, Any], key: str, maximum: int, *, required: bool = False) -> str:
    value = payload.get(key, "")
    if not isinstance(value, str) or len(value) > maximum:
        raise ValueError(f"Invalid field: {key}")
    cleaned = value.strip()
    if required and not cleaned:
        raise ValueError(f"{key} is required")
    return cleaned


def _integer(
    payload: Mapping[str, Any],
    key: str,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    value = payload.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Invalid field: {key}")
    return max(minimum, min(maximum, value))


def _optional_topic_id(payload: Mapping[str, Any]) -> int | None:
    value = payload.get("topic_id")
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 100:
        raise ValueError("Invalid field: topic_id")
    return value


def _optional_integer(
    payload: Mapping[str, Any],
    key: str,
    minimum: int,
    maximum: int,
) -> int | None:
    value = payload.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(f"Invalid field: {key}")
    return value


def _scope(payload: Mapping[str, Any]) -> str:
    value = payload.get("scope", "personal")
    if value not in {"personal", "public"}:
        raise ValueError("Invalid field: scope")
    return value


def _live_sources(payload: Mapping[str, Any]) -> list[str]:
    value = payload.get("sources")
    if value is None:
        return ["openalex", "semantic_scholar", "arxiv"]
    if not isinstance(value, list) or not value or len(value) > 3:
        raise ValueError("Invalid field: sources")
    aliases = {
        "openalex": "openalex",
        "semantic": "semantic_scholar",
        "semantic_scholar": "semantic_scholar",
        "s2": "semantic_scholar",
        "arxiv": "arxiv",
    }
    selected: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError("Invalid field: sources")
        canonical = aliases.get(item.strip().lower().replace("-", "_"))
        if canonical is None:
            raise ValueError("sources only allows openalex, semantic_scholar and arxiv")
        if canonical not in selected:
            selected.append(canonical)
    return selected


class LiteratureClient:
    def __init__(self, service_url: str, timeout: float = 27.0) -> None:
        parsed = urllib.parse.urlparse(service_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("service_url must be an absolute http(s) URL")
        self.service_url = service_url.rstrip("/")
        self.timeout = max(2.0, min(timeout, 60.0))
        try:
            live_timeout = float(
                os.getenv("LIVE_SEARCH_CLIENT_TIMEOUT_SECONDS", "25")
            )
        except ValueError:
            live_timeout = 25.0
        self.live_search_timeout = max(
            2.0,
            min(self.timeout, live_timeout, 25.0),
        )

    def _request_sync(
        self,
        method: str,
        path: str,
        payload: Mapping[str, Any] | None = None,
        *,
        user_id: str | None = None,
        is_admin: bool = False,
        timeout: float | None = None,
    ) -> Any:
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if not user_id:
            raise PermissionError("An authenticated user is required")
        headers["Authorization"] = _service_authorization(user_id, is_admin=is_admin)
        request = urllib.request.Request(
            self.service_url + path,
            data=data,
            headers=headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                body = response.read(4 * 1024 * 1024)
        except urllib.error.HTTPError as exc:
            detail = exc.read(2048).decode("utf-8", errors="replace")
            raise RuntimeError(f"Literature service returned HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Literature service is unavailable: {exc.reason}") from exc
        except TimeoutError as exc:
            raise RuntimeError("Literature service request timed out") from exc
        if not body:
            return {}
        try:
            return json.loads(body.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise RuntimeError("Literature service returned invalid JSON") from exc

    async def request(
        self,
        method: str,
        path: str,
        payload: Mapping[str, Any] | None = None,
        *,
        user_id: str | None = None,
        is_admin: bool = False,
        timeout: float | None = None,
    ) -> Any:
        return await asyncio.to_thread(
            self._request_sync,
            method,
            path,
            payload,
            user_id=user_id,
            is_admin=is_admin,
            timeout=timeout,
        )

    async def action(self, name: str, payload: Mapping[str, Any], context) -> Any:
        principal = getattr(context, "principal", None)
        user_id = getattr(principal, "user_id", None)
        is_admin = bool(getattr(principal, "is_admin", False))
        if not user_id:
            raise PermissionError("An authenticated user is required")

        async def call(
            method: str,
            path: str,
            request_payload: Mapping[str, Any] | None = None,
            *,
            timeout: float | None = None,
        ) -> Any:
            return await self.request(
                method,
                path,
                request_payload,
                user_id=user_id,
                is_admin=is_admin,
                timeout=timeout,
            )

        scope = _scope(payload)
        scope_query = urllib.parse.urlencode({"scope": scope})
        if name == "overview":
            return await call("GET", f"/api/v1/overview?{scope_query}")
        if name == "health":
            return await call("GET", "/health")
        if name == "topic_evolution":
            return await call("GET", f"/api/v1/topics/evolution?{scope_query}")
        if name == "topics":
            return await call("GET", f"/api/v1/topics?{scope_query}")
        if name == "keyword_search":
            return await call(
                "POST",
                "/api/v1/search/keyword",
                {
                    "query": _text(payload, "query", 500, required=True),
                    "limit": _integer(payload, "limit", 10, 1, 50),
                    "scope": scope,
                },
            )
        if name == "semantic_search":
            return await call(
                "POST",
                "/api/v1/search/semantic",
                {
                    "query": _text(payload, "query", 500, required=True),
                    "limit": _integer(payload, "limit", 10, 1, 50),
                    "scope": scope,
                },
            )
        if name == "live_paper_search":
            request_payload: dict[str, Any] = {
                "query": _text(payload, "query", 500, required=True),
                "sources": _live_sources(payload),
                "recent_years": _integer(payload, "recent_years", 3, 1, 10),
                "limit_per_source": _integer(payload, "limit_per_source", 5, 1, 10),
                "max_results": _integer(payload, "max_results", 15, 1, 20),
                "sort_by": payload.get("sort_by", "relevance"),
                "persist": True,
            }
            from_year = _optional_integer(payload, "from_year", 1900, 2100)
            to_year = _optional_integer(payload, "to_year", 1900, 2100)
            if from_year is not None:
                request_payload["from_year"] = from_year
            if to_year is not None:
                request_payload["to_year"] = to_year
            if request_payload["sort_by"] not in {"relevance", "citations"}:
                raise ValueError("Invalid field: sort_by")
            return await asyncio.wait_for(
                call(
                    "POST",
                    "/api/v1/search/live",
                    request_payload,
                    timeout=self.live_search_timeout,
                ),
                timeout=self.live_search_timeout,
            )
        if name == "analytics_overview":
            request_payload: dict[str, Any] = {"scope": scope}
            selected_topic = _optional_topic_id(payload)
            selected_year = _optional_integer(payload, "from_year", 1900, 2100)
            if selected_topic is not None:
                request_payload["topic_id"] = selected_topic
            if selected_year is not None:
                request_payload["from_year"] = selected_year
            return await call(
                "POST",
                "/api/v1/analytics/overview",
                request_payload,
            )
        if name == "graph_explore":
            return await call(
                "POST",
                "/api/v1/graph/explore",
                {
                    "query": _text(payload, "query", 500),
                    "topic_id": _optional_topic_id(payload),
                    "limit": _integer(payload, "limit", 36, 12, 60),
                    "scope": scope,
                },
            )
        if name == "generate_survey":
            return await call(
                "POST",
                "/api/v1/survey-draft",
                {
                    "topic": _text(payload, "topic", 300, required=True),
                    "k": _integer(payload, "k", 8, 1, 15),
                    "focus": _text(payload, "focus", 1000),
                    "style": _text(payload, "style", 80) or "comprehensive",
                    "save": True,
                    "scope": scope,
                },
                timeout=min(self.timeout, 28.0),
            )
        if name == "list_surveys":
            query = urllib.parse.urlencode(
                {"limit": _integer(payload, "limit", 20, 1, 50)}
            )
            return await call(
                "GET",
                f"/api/v1/surveys?{query}",
            )
        if name == "get_survey":
            draft_id = _text(payload, "id", 80, required=True)
            if not all(ch.isalnum() or ch in "-_" for ch in draft_id):
                raise ValueError("Invalid field: id")
            return await call(
                "GET",
                f"/api/v1/surveys/{urllib.parse.quote(draft_id)}",
            )
        raise ValueError(f"Unknown literature action: {name}")


def _compact_search(result: Mapping[str, Any]) -> dict[str, Any]:
    if "topics" in result:
        topics = []
        for topic in result.get("topics", [])[:5]:
            papers = []
            for paper in topic.get("papers", [])[:6]:
                papers.append(
                    {
                        "id": paper.get("id"),
                        "title": paper.get("title"),
                        "year": paper.get("year"),
                        "citations": paper.get("citations"),
                        "venue": paper.get("venue"),
                        "url": paper.get("url"),
                        "topic": paper.get("topicName"),
                    }
                )
            topics.append(
                {
                    "topic": topic.get("topicName"),
                    "total": topic.get("total"),
                    "papers": papers,
                }
            )
        return {"query": result.get("query"), "source": result.get("source"), "topics": topics}
    papers = []
    for paper in result.get("papers", [])[:8]:
        papers.append(
            {
                "id": paper.get("id"),
                "title": paper.get("title"),
                "year": paper.get("year"),
                "citations": paper.get("citations"),
                "similarity": paper.get("similarity"),
                "topic": paper.get("topicName"),
                "url": paper.get("url"),
                "abstractSnippet": str(paper.get("abstract", ""))[:240],
            }
        )
    return {
        "query": result.get("query"),
        "engine": result.get("engine"),
        "papers": papers,
    }


def _compact_live_search(result: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "query": result.get("query"),
        "sourcesRequested": result.get("sourcesRequested"),
        "sourcesUsed": result.get("sourcesUsed"),
        "yearRange": result.get("yearRange"),
        "sortBy": result.get("sortBy"),
        "total": result.get("total"),
        "filteredOutOfRange": result.get("filteredOutOfRange"),
        "items": [
            {
                "title": item.get("title"),
                "year": item.get("year"),
                "citations": item.get("citations"),
                "doi": item.get("doi"),
                "pdf_url": item.get("pdf_url"),
                "sources": item.get("sources"),
            }
            for item in result.get("items", [])
        ],
        "errors": result.get("errors", {}),
        "persistence": result.get("persistence"),
    }


def _make_tools(client: LiteratureClient) -> tuple[ModelTool, ...]:
    async def literature_search(payload: Mapping[str, Any], context) -> str:
        query = _text(payload, "query", 500, required=True)
        mode = payload.get("mode", "keyword")
        if mode not in {"keyword", "semantic"}:
            raise ValueError("mode must be keyword or semantic")
        limit = _integer(payload, "limit", 8, 1, 20)
        action = "keyword_search" if mode == "keyword" else "semantic_search"
        result = await client.action(action, {"query": query, "limit": limit}, context)
        return json.dumps(_compact_search(result), ensure_ascii=False)

    async def live_paper_search(payload: Mapping[str, Any], context) -> str:
        result = await client.action("live_paper_search", payload, context)
        return json.dumps(_compact_live_search(result), ensure_ascii=False)

    async def topic_evolution(payload: Mapping[str, Any], context) -> str:
        topic_filter = _text(payload, "topic", 100).lower()
        data = await client.action("topic_evolution", {}, context)
        years = data.get("years", [])
        series = []
        for item in data.get("series", []):
            name = str(item.get("name", ""))
            if topic_filter and topic_filter not in name.lower():
                continue
            values = item.get("values", [])
            if not values:
                continue
            first = float(values[0])
            last = float(values[-1])
            series.append(
                {
                    "topic": name,
                    "values": [round(float(value), 4) for value in values],
                    "first": round(first, 4),
                    "last": round(last, 4),
                    "delta": round(last - first, 4),
                    "trend": "up" if last > first else "down" if last < first else "flat",
                }
            )
        return json.dumps({"years": years, "series": series}, ensure_ascii=False)

    async def literature_graph(payload: Mapping[str, Any], context) -> str:
        result = await client.action(
            "graph_explore",
            {
                "query": _text(payload, "query", 300),
                "topic_id": _optional_topic_id(payload),
                "limit": _integer(payload, "limit", 24, 12, 40),
            },
            context,
        )
        nodes = [
            {
                "id": node.get("id"),
                "label": node.get("label"),
                "type": node.get("type"),
                "meta": node.get("meta"),
            }
            for node in result.get("nodes", [])[:40]
        ]
        return json.dumps(
            {
                "query": result.get("query"),
                "stats": result.get("stats"),
                "nodes": nodes,
                "edges": result.get("edges", [])[:80],
            },
            ensure_ascii=False,
        )

    async def generate_survey(payload: Mapping[str, Any], context) -> str:
        result = await client.action(
            "generate_survey",
            {
                "topic": _text(payload, "topic", 300, required=True),
                "k": _integer(payload, "k", 8, 1, 15),
                "focus": _text(payload, "focus", 1000),
                "style": _text(payload, "style", 80) or "comprehensive",
            },
            context,
        )
        markdown = str(result.get("draftMarkdown", ""))
        if len(markdown) > 30000:
            markdown = markdown[:30000] + "\n\n…（输出过长已截断）"
        return json.dumps(
            {
                "topic": result.get("topic"),
                "dryRun": result.get("dryRun"),
                "model": result.get("model"),
                "error": result.get("error"),
                "draftMarkdown": markdown,
                "papers": [
                    {
                        "refId": paper.get("refId"),
                        "title": paper.get("title"),
                        "year": paper.get("year"),
                        "url": paper.get("url"),
                    }
                    for paper in result.get("papers", [])[:15]
                ],
                "saved": result.get("saved"),
                "id": result.get("id"),
            },
            ensure_ascii=False,
        )

    return (
        ModelTool(
            "literature_search",
            "Search the local research-paper knowledge graph or semantic index. "
            "Use keyword mode for topic/title/author/abstract matches and semantic mode "
            "for natural-language research questions. Returns traceable paper metadata.",
            {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "maxLength": 500},
                    "mode": {"type": "string", "enum": ["keyword", "semantic"]},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
            literature_search,
        ),
        ModelTool(
            "live_paper_search",
            "Live-search OpenAlex, Semantic Scholar and/or arXiv for current external papers, "
            "enforce the selected sources and publication-year range, and persist the returned "
            "papers into the LitFlow PostgreSQL corpus. Use this instead of literature_search "
            "when the user asks to search recent/live external literature or names these sources. "
            "For Chinese '近三年', set recent_years=3 and omit from_year/to_year; the server uses "
            "the current calendar year and the two preceding calendar years. If the user gives "
            "explicit years, pass from_year and to_year together. Missing citation counts are "
            "returned as null. pdf_url is only an open-access link supplied by a selected source. "
            "Call this tool ONCE per user request with the user's main topic query and the "
            "requested sources; do not split the request into per-source or follow-up searches. "
            "A tool timeout or transport error is not an input validation error: do not retry "
            "with a different query, source subset or argument set in the same request. "
            "Use the defaults limit_per_source=5 and max_results=15 unless the user asks for a "
            "specific count. If one source returns an error (for example Semantic Scholar 429), "
            "report it as unavailable and use the remaining sources' results without retrying "
            "that source in this request. Use sort_by='relevance' unless the user explicitly "
            "requests citation ordering. Answer directly in chat with a table of title, year, "
            "citations, DOI and pdf_url; do not write a file unless the user asks for one. "
            "Report persistence counts from this single successful tool response only; never "
            "sum counts across attempts or claim records were stored after a failed or timed-out "
            "tool call. Never invent citation counts, DOIs or PDF links.",
            {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 1, "maxLength": 500},
                    "sources": {
                        "type": "array",
                        "items": {
                            "type": "string",
                            "enum": ["openalex", "semantic_scholar", "arxiv"],
                        },
                        "minItems": 1,
                        "maxItems": 3,
                        "uniqueItems": True,
                    },
                    "recent_years": {"type": "integer", "minimum": 1, "maximum": 10},
                    "from_year": {"type": "integer", "minimum": 1900, "maximum": 2100},
                    "to_year": {"type": "integer", "minimum": 1900, "maximum": 2100},
                    "limit_per_source": {"type": "integer", "minimum": 1, "maximum": 10},
                    "max_results": {"type": "integer", "minimum": 1, "maximum": 20},
                    "sort_by": {
                        "type": "string",
                        "enum": ["relevance", "citations"],
                    },
                },
                "required": ["query"],
                "additionalProperties": False,
            },
            live_paper_search,
        ),
        ModelTool(
            "topic_evolution",
            "Read annual research-topic evolution series from the literature dataset. "
            "Optionally filter by a topic name. Returns first/last values, deltas and trends.",
            {
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "maxLength": 100},
                },
                "additionalProperties": False,
            },
            topic_evolution,
        ),
        ModelTool(
            "literature_graph",
            "Explore a bounded subgraph of research topics, representative papers and authors. "
            "Useful for explaining relationships and finding key authors around a topic.",
            {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "maxLength": 300},
                    "topic_id": {"type": "integer", "minimum": 0, "maximum": 100},
                    "limit": {"type": "integer", "minimum": 12, "maximum": 40},
                },
                "additionalProperties": False,
            },
            literature_graph,
        ),
        ModelTool(
            "generate_literature_survey",
            "Generate an evidence-grounded survey draft from the local paper corpus. "
            "Returns Markdown, a JSON-side evidence list and optional saved draft id. "
            "The tool only uses retrieved paper evidence; verify claims before presenting them as fact.",
            {
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "maxLength": 300},
                    "k": {"type": "integer", "minimum": 1, "maximum": 15},
                    "focus": {"type": "string", "maxLength": 1000},
                    "style": {
                        "type": "string",
                        "enum": ["comprehensive", "progress", "comparison", "trends"],
                    },
                },
                "required": ["topic"],
                "additionalProperties": False,
            },
            generate_survey,
        ),
    )


@extension(api="0.2.9", name="literature")
def install(registry, config):
    enabled = config.get("enabled", True)
    if type(enabled) is not bool:
        raise ValueError("config.enabled must be a boolean")
    service_url = config.get("service_url") or os.getenv(
        "LITERATURE_SERVICE_URL", DEFAULT_SERVICE_URL
    )
    if not isinstance(service_url, str):
        raise ValueError("config.service_url must be a string")
    timeout = config.get("timeout_seconds", 27)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise ValueError("config.timeout_seconds must be a number")
    client = LiteratureClient(service_url, float(timeout))
    action_names = (
        "overview",
        "analytics_overview",
        "health",
        "topics",
        "topic_evolution",
        "keyword_search",
        "semantic_search",
        "live_paper_search",
        "graph_explore",
        "generate_survey",
        "list_surveys",
        "get_survey",
    )
    contribution = PluginContribution(
        namespace="research.literature",
        title="LitFlow 文献知识图谱 / LitFlow — Literature Knowledge Graph",
        description=(
            "LitFlow：在 LitFlow 工作台内完成主题演化分析、论文检索、知识图谱探索和"
            "证据化综述生成，并允许 Agent 通过工具调用文献领域能力。"
        ),
        enabled=enabled,
        frontend=BrowserAssets("literature.v1", Path(__file__).parent),
        backend=tuple(
            BackendAction(
                name,
                _make_action_handler(client, name),
            )
            for name in action_names
        ),
        tools=_make_tools(client),
    )
    if registry.plugin(contribution) is not True:
        raise RuntimeError("This host does not support full-stack literature plugins")
