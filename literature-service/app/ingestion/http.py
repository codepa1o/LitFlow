from __future__ import annotations

import logging
import time
from typing import Any
from urllib.parse import urlencode

import httpx

logger = logging.getLogger(__name__)


class RetryHttpClient:
    """Small synchronous HTTP client with source-friendly retry/backoff."""

    def __init__(
        self,
        *,
        timeout: float = 25.0,
        max_retries: int = 3,
        backoff_seconds: float = 1.5,
        deadline_monotonic: float | None = None,
        client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.timeout = timeout
        self.max_retries = max(1, max_retries)
        self.backoff_seconds = max(0.0, backoff_seconds)
        self.deadline_monotonic = deadline_monotonic
        self._owns_client = client is None
        self.client = client or httpx.Client(
            timeout=timeout,
            transport=transport,
            follow_redirects=True,
            headers={
                "User-Agent": "LitFlow/1.0 (academic literature service)",
                "Accept": "application/json, application/atom+xml, text/xml;q=0.9, */*;q=0.5",
            },
        )

    def _remaining_seconds(self) -> float | None:
        if self.deadline_monotonic is None:
            return None
        return self.deadline_monotonic - time.monotonic()

    def _sleep_before_retry(self, wait_seconds: float) -> bool:
        remaining = self._remaining_seconds()
        if remaining is not None and (
            remaining <= 0.05 or wait_seconds >= remaining - 0.05
        ):
            return False
        if wait_seconds > 0:
            time.sleep(wait_seconds)
        return True

    def get(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            remaining = self._remaining_seconds()
            if remaining is not None and remaining <= 0.02:
                if last_exc is not None:
                    raise last_exc
                raise TimeoutError("HTTP request time budget exhausted")
            request_timeout = (
                self.timeout
                if remaining is None
                else max(0.05, min(self.timeout, remaining))
            )
            try:
                response = self.client.get(
                    url,
                    params=params,
                    headers=headers,
                    timeout=request_timeout,
                )
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt + 1 < self.max_retries:
                    wait = min(self.backoff_seconds * (2**attempt), 30.0)
                    if self._sleep_before_retry(wait):
                        continue
                raise
            if response.status_code == 429 or 500 <= response.status_code < 600:
                retry_after = response.headers.get("Retry-After")
                wait = self.backoff_seconds * (2**attempt)
                if retry_after:
                    try:
                        wait = max(wait, float(retry_after))
                    except ValueError:
                        pass
                wait = min(wait, 30.0)
                if attempt + 1 < self.max_retries:
                    logger.warning(
                        "HTTP %s from %s (attempt %s/%s), retrying in %.1fs",
                        response.status_code,
                        url,
                        attempt + 1,
                        self.max_retries,
                        wait,
                    )
                    if self._sleep_before_retry(wait):
                        continue
                    logger.warning(
                        "HTTP %s from %s: retry skipped because the time budget is exhausted",
                        response.status_code,
                        url,
                    )
            response.raise_for_status()
            return response
        if last_exc is not None:
            raise last_exc
        raise RuntimeError(f"HTTP request failed: {url}?{urlencode(params or {})}")

    def close(self) -> None:
        if self._owns_client:
            self.client.close()
