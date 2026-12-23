from __future__ import annotations

import hashlib
import math
import re
import time
from collections.abc import Sequence
from typing import Any

import httpx

from .config import RagConfig

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+(?:[-'][A-Za-z0-9_]+)*|[\u4e00-\u9fff]")


class EmbeddingError(RuntimeError):
    pass


class RerankError(RuntimeError):
    pass


def _normalize(vector: Sequence[float], expected_dim: int) -> list[float]:
    values = [float(value) for value in vector]
    if len(values) != expected_dim:
        raise EmbeddingError(
            f"embedding dimension mismatch: expected {expected_dim}, received {len(values)}"
        )
    norm = math.sqrt(sum(value * value for value in values))
    if norm <= 1e-12:
        return [0.0] * expected_dim
    return [value / norm for value in values]


class HashingEmbedder:
    """无模型环境下的确定性向量实现，用于测试和显式配置的离线降级。"""

    def __init__(self, dim: int = 1024) -> None:
        if dim <= 0:
            raise ValueError("dim must be positive")
        self.dim = dim
        self.model = f"hash-blake2b-{dim}"

    @staticmethod
    def _features(text: str) -> list[tuple[str, float]]:
        tokens = [token.lower() for token in _TOKEN_RE.findall(text or "")]
        features: list[tuple[str, float]] = []
        for token in tokens:
            features.append((f"w:{token}", 1.0))
        for size, weight in ((2, 0.55), (3, 0.35)):
            for index in range(max(0, len(tokens) - size + 1)):
                gram = "".join(tokens[index : index + size])
                if any("\u4e00" <= char <= "\u9fff" for char in gram) or size == 2:
                    features.append((f"g{size}:{gram}", weight))
        return features

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            values = [0.0] * self.dim
            for feature, weight in self._features(text):
                digest = hashlib.blake2b(
                    feature.encode("utf-8"),
                    digest_size=8,
                ).digest()
                index = int.from_bytes(digest[:4], "little") % self.dim
                sign = 1.0 if digest[4] & 1 else -1.0
                values[index] += sign * weight
            norm = math.sqrt(sum(value * value for value in values))
            if norm > 1e-12:
                values = [value / norm for value in values]
            vectors.append(values)
        return vectors


class HttpEmbedder:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        dim: int,
        timeout_seconds: float,
        batch_size: int = 16,
        max_batch_tokens: int = 3000,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.dim = dim
        self.timeout_seconds = timeout_seconds
        self.batch_size = max(1, min(batch_size, 64))
        self.max_batch_tokens = max(256, max_batch_tokens)

    @staticmethod
    def _approx_tokens(text: str) -> int:
        return max(1, len(text or "") // 3)

    def _iter_batches(self, texts: list[str]) -> list[list[str]]:
        batches: list[list[str]] = []
        current: list[str] = []
        current_tokens = 0
        for text in texts:
            tokens = self._approx_tokens(text)
            if current and (
                len(current) >= self.batch_size
                or current_tokens + tokens > self.max_batch_tokens
            ):
                batches.append(current)
                current = []
                current_tokens = 0
            current.append(text)
            current_tokens += tokens
        if current:
            batches.append(current)
        return batches

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    @staticmethod
    def _parse_vectors(body: Any) -> list[list[float]]:
        if isinstance(body, list):
            if body and isinstance(body[0], dict):
                rows = sorted(body, key=lambda item: int(item.get("index", 0)))
                return [list(row.get("embedding") or []) for row in rows]
            return [list(row) for row in body]
        if isinstance(body, dict):
            for key in ("embeddings", "vectors"):
                value = body.get(key)
                if isinstance(value, list):
                    if value and isinstance(value[0], dict):
                        rows = sorted(value, key=lambda item: int(item.get("index", 0)))
                        return [list(row.get("embedding") or []) for row in rows]
                    if value and isinstance(value[0], (list, tuple)):
                        return [list(row) for row in value]
            data = body.get("data")
            if isinstance(data, list):
                rows = sorted(data, key=lambda item: int(item.get("index", 0)))
                return [list(row.get("embedding") or []) for row in rows]
        raise EmbeddingError("embedding service returned an unsupported payload")

    def _request_batch(self, texts: list[str]) -> list[list[float]]:
        endpoint = self.base_url
        if not endpoint.endswith(("/embed", "/embeddings")):
            embed_url = endpoint + "/embed"
        else:
            embed_url = endpoint
        payload = {"inputs": texts, "truncate": True}
        try:
            with httpx.Client(
                timeout=self.timeout_seconds,
                headers=self._headers(),
            ) as client:
                response = client.post(embed_url, json=payload)
                if response.status_code in {400, 404, 405}:
                    openai_payload = {"model": self.model, "input": texts}
                    response = client.post(
                        endpoint.rstrip("/") + "/v1/embeddings",
                        json=openai_payload,
                    )
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"embedding request failed: {exc}") from exc
        if response.status_code < 200 or response.status_code >= 300:
            raise EmbeddingError(
                f"embedding service returned HTTP {response.status_code}: "
                f"{response.text[:240]}"
            )
        try:
            body = response.json()
        except ValueError as exc:
            raise EmbeddingError("embedding service returned invalid JSON") from exc
        vectors = self._parse_vectors(body)
        if len(vectors) != len(texts):
            raise EmbeddingError(
                f"embedding count mismatch: expected {len(texts)}, received {len(vectors)}"
            )
        return [_normalize(vector, self.dim) for vector in vectors]

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors: list[list[float]] = []
        for batch in self._iter_batches(list(texts)):
            vectors.extend(self._request_batch(batch))
        return vectors


class OpenAICompatibleEmbedder:
    """兼容 DashScope Compatible Mode 与 OpenAI /v1/embeddings 的远程客户端。"""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        dim: int,
        timeout_seconds: float,
        provider: str = "openai",
        batch_size: int = 10,
        max_retries: int = 4,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.dim = dim
        self.timeout_seconds = timeout_seconds
        self.provider = provider
        self.batch_size = max(1, min(batch_size, 10))
        self.max_retries = max(1, min(max_retries, 8))

    def _endpoint(self) -> str:
        if self.base_url.endswith("/embeddings"):
            return self.base_url
        if self.base_url.endswith(("/v1", "/v2")):
            return self.base_url + "/embeddings"
        return self.base_url + "/v1/embeddings"

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise EmbeddingError("embedding API key is required")
        return {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _batches(self, texts: Sequence[str]) -> list[list[str]]:
        items = list(texts)
        return [
            items[offset : offset + self.batch_size]
            for offset in range(0, len(items), self.batch_size)
        ]

    def _request_batch(self, client: httpx.Client, texts: list[str]) -> list[list[float]]:
        payload: dict[str, Any] = {
            "model": self.model,
            "input": texts,
            "encoding_format": "float",
        }
        # DashScope 与 OpenAI text-embedding-3 系列支持显式输出维度；若兼容服务拒绝
        # dimensions，则回退为标准请求，再由本地维度校验保证不会静默混用。
        if self.provider in {"dashscope", "openai"}:
            payload["dimensions"] = self.dim
        endpoint = self._endpoint()
        last_error = ""
        tried_without_dimensions = False
        for attempt in range(self.max_retries):
            try:
                response = client.post(endpoint, json=payload)
                if (
                    response.status_code in {400, 422}
                    and "dimensions" in payload
                    and not tried_without_dimensions
                ):
                    payload = {key: value for key, value in payload.items() if key != "dimensions"}
                    tried_without_dimensions = True
                    response = client.post(endpoint, json=payload)
                if response.status_code == 200:
                    try:
                        body = response.json()
                    except ValueError as exc:
                        raise EmbeddingError(
                            "embedding API returned invalid JSON"
                        ) from exc
                    vectors = HttpEmbedder._parse_vectors(body)
                    if len(vectors) != len(texts):
                        raise EmbeddingError(
                            "embedding count mismatch: "
                            f"expected {len(texts)}, received {len(vectors)}"
                        )
                    return [_normalize(vector, self.dim) for vector in vectors]
                if response.status_code not in {408, 429, 500, 502, 503, 504}:
                    raise EmbeddingError(
                        f"{self.provider} embedding API returned HTTP "
                        f"{response.status_code}: {response.text[:240]}"
                    )
                last_error = (
                    f"HTTP {response.status_code}: {response.text[:180]}"
                )
            except EmbeddingError:
                raise
            except httpx.HTTPError as exc:
                last_error = str(exc)
            if attempt + 1 < self.max_retries:
                time.sleep(min(8.0, 0.8 * (2**attempt)))
        raise EmbeddingError(
            f"{self.provider} embedding request failed: {last_error or 'unknown error'}"
        )

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors: list[list[float]] = []
        headers = self._headers()
        try:
            with httpx.Client(
                timeout=self.timeout_seconds,
                headers=headers,
            ) as client:
                for batch in self._batches(texts):
                    vectors.extend(self._request_batch(client, batch))
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"embedding request failed: {exc}") from exc
        return vectors


class EmbeddingClient:
    def __init__(self, config: RagConfig) -> None:
        self.config = config
        self.provider = config.effective_embedding_provider
        if self.provider != "hash" and not config.embedding_base_url:
            raise EmbeddingError(
                f"RAG_EMBEDDING_BASE_URL is required for {self.provider} provider"
            )
        if self.provider == "http":
            self._impl: HashingEmbedder | HttpEmbedder | OpenAICompatibleEmbedder = HttpEmbedder(
                base_url=config.embedding_base_url,
                api_key=config.embedding_api_key,
                model=config.embedding_model,
                dim=config.embedding_dim,
                timeout_seconds=config.embedding_timeout_seconds,
            )
        elif self.provider in {"dashscope", "openai"}:
            self._impl = OpenAICompatibleEmbedder(
                base_url=config.embedding_base_url,
                api_key=config.embedding_api_key,
                model=config.embedding_model,
                dim=config.embedding_dim,
                timeout_seconds=config.embedding_timeout_seconds,
                provider=self.provider,
            )
        else:
            self._impl = HashingEmbedder(dim=config.embedding_dim)

    @property
    def model(self) -> str:
        return self._impl.model

    @property
    def dim(self) -> int:
        return self.config.embedding_dim

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return self._impl.embed(texts)

    def embed_query(self, query: str) -> list[float]:
        vectors = self.embed([query])
        if not vectors:
            raise EmbeddingError("embedding service returned no vector")
        return vectors[0]


class RerankClient:
    def __init__(self, config: RagConfig) -> None:
        self.enabled = bool(config.rerank_enabled and config.rerank_base_url)
        self.provider = (getattr(config, "rerank_provider", "tei") or "tei").lower()
        self.base_url = config.rerank_base_url.rstrip("/")
        self.api_key = config.rerank_api_key
        self.model = config.rerank_model
        self.timeout_seconds = config.rerank_timeout_seconds
        self.max_batch_tokens = 3000

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def rerank(self, query: str, texts: Sequence[str]) -> list[float] | None:
        if not self.enabled or not texts:
            return None
        endpoint = self.base_url
        if not endpoint.endswith("/rerank"):
            endpoint += "/rerank"
        provider = self.provider
        remote_documents_style = provider in {
            "siliconflow",
            "siliconflow_api",
            "jina",
            "cohere",
            "openai",
            "openai_compatible",
        }
        items = list(texts)
        batches: list[list[str]] = []
        current: list[str] = []
        current_tokens = 0
        for text in items:
            tokens = max(1, len(text or "") // 3)
            if current and current_tokens + tokens > self.max_batch_tokens:
                batches.append(current)
                current = []
                current_tokens = 0
            current.append(text)
            current_tokens += tokens
        if current:
            batches.append(current)
        scores: list[float] = []
        try:
            with httpx.Client(timeout=self.timeout_seconds, headers=self._headers()) as client:
                for batch in batches:
                    if remote_documents_style:
                        payload = {
                            "model": self.model,
                            "query": query,
                            "documents": batch,
                            "top_n": len(batch),
                            "return_documents": False,
                        }
                    else:
                        payload = {
                            "query": query,
                            "texts": batch,
                            "truncate": True,
                        }
                    response = None
                    last_error = ""
                    for attempt in range(4):
                        response = client.post(endpoint, json=payload)
                        if (
                            response.status_code in {400, 422}
                            and remote_documents_style
                            and "return_documents" in payload
                        ):
                            payload = {
                                "model": self.model,
                                "query": query,
                                "documents": batch,
                            }
                            response = client.post(endpoint, json=payload)
                        if response.status_code == 200:
                            break
                        if response.status_code not in {408, 429, 500, 502, 503, 504}:
                            break
                        last_error = f"HTTP {response.status_code}"
                        time.sleep(min(8.0, 0.8 * (2**attempt)))
                    if response is None:
                        raise RerankError(
                            f"rerank request failed: {last_error or 'no response'}"
                        )
                    if response.status_code < 200 or response.status_code >= 300:
                        raise RerankError(
                            f"rerank service returned HTTP {response.status_code}: "
                            f"{response.text[:240]}"
                        )
                    try:
                        body = response.json()
                    except ValueError as exc:
                        raise RerankError("rerank service returned invalid JSON") from exc
                    rows: Any = body
                    if isinstance(body, dict):
                        rows = (
                            body.get("results")
                            or body.get("data")
                            or body.get("scores")
                        )
                    if not isinstance(rows, list) or len(rows) != len(batch):
                        raise RerankError("rerank service returned an unsupported payload")
                    batch_scores = [0.0] * len(batch)
                    for position, row in enumerate(rows):
                        if isinstance(row, dict):
                            index = int(row.get("index", position))
                            if 0 <= index < len(batch_scores):
                                batch_scores[index] = float(
                                    row.get("score", row.get("relevance_score", 0.0))
                                )
                        else:
                            batch_scores[position] = float(row)
                    scores.extend(batch_scores)
        except httpx.HTTPError as exc:
            raise RerankError(f"rerank request failed: {exc}") from exc
        return scores
