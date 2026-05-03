from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx

from core.config import settings


CRX_BASE_URL = "https://api.crossref.org/works"
_RETRIABLE_STATUS_CODES = {429, 500, 502, 503, 504}
_crossref_rate_lock = asyncio.Lock()
_crossref_last_call_at: float = 0.0
_crossref_semaphores: dict[int, asyncio.Semaphore] = {}


@dataclass(slots=True)
class CrossrefLookupResult:
    status: str
    item: dict | None = None
    reason: str = ""
    status_code: int | None = None


def _contact_email() -> str:
    return settings.crossref_contact_email or settings.overleaf_email or "noreply@example.com"


def _retry_delays() -> list[float]:
    count = max(0, int(settings.crossref_retry_count))
    configured = [float(delay) for delay in settings.crossref_retry_backoff_seconds]
    delays = configured[:count]
    while len(delays) < count:
        delays.append(delays[-1] * 2 if delays else 2.0)
    return delays


def _user_agent() -> str:
    return f"OverleafReviewAgent/1.0 (mailto:{_contact_email()})"


def _with_mailto(params: dict | None = None) -> dict:
    merged = dict(params or {})
    merged.setdefault("mailto", _contact_email())
    return merged


def _get_concurrency_semaphore() -> asyncio.Semaphore:
    limit = max(1, int(settings.crossref_concurrency_limit))
    semaphore = _crossref_semaphores.get(limit)
    if semaphore is None:
        semaphore = asyncio.Semaphore(limit)
        _crossref_semaphores.clear()
        _crossref_semaphores[limit] = semaphore
    return semaphore


async def _wait_for_rate_slot() -> None:
    global _crossref_last_call_at
    min_interval = 1.0 / max(1.0, float(settings.crossref_rate_limit_per_second))
    async with _crossref_rate_lock:
        gap = _crossref_last_call_at + min_interval - time.monotonic()
        if gap > 0:
            await asyncio.sleep(gap)
        _crossref_last_call_at = time.monotonic()


def _retry_after_seconds(response: httpx.Response) -> float | None:
    retry_after = response.headers.get("Retry-After")
    if retry_after is None:
        return None
    try:
        return max(0.0, float(retry_after))
    except ValueError:
        return None


def _retriable_failure_reason(status_code: int, retry_count: int, delays: list[float]) -> str:
    joined = ", ".join(str(int(delay)) if delay.is_integer() else str(delay) for delay in delays[:retry_count])
    if status_code == 429:
        return f"Crossref rate-limited after {retry_count} retries ({joined}s)."
    return f"Crossref returned HTTP {status_code} after {retry_count} retries ({joined}s)."


@asynccontextmanager
async def crossref_client(timeout: float = 15.0):
    async with httpx.AsyncClient(timeout=timeout, headers={"User-Agent": _user_agent()}) as client:
        yield client


async def _request_message(
    client: httpx.AsyncClient,
    *,
    path: str = "",
    params: dict | None = None,
) -> CrossrefLookupResult:
    url = f"{CRX_BASE_URL}/{path.lstrip('/')}" if path else CRX_BASE_URL
    delays = _retry_delays()
    retry_count = len(delays)

    for attempt in range(retry_count + 1):
        async with _get_concurrency_semaphore():
            await _wait_for_rate_slot()
            try:
                response = await client.get(url, params=_with_mailto(params))
            except httpx.HTTPError as exc:
                if attempt < retry_count:
                    await asyncio.sleep(delays[attempt])
                    continue
                return CrossrefLookupResult(
                    status="unverified",
                    reason=f"Crossref request failed after {retry_count} retries: {exc}",
                )

        if response.status_code == 200:
            try:
                payload = response.json().get("message")
            except ValueError as exc:
                return CrossrefLookupResult(
                    status="unverified",
                    reason=f"Crossref returned invalid JSON: {exc}",
                    status_code=200,
                )
            return CrossrefLookupResult(status="ok", item=payload or {}, status_code=200)

        if response.status_code == 404:
            return CrossrefLookupResult(status="not_found", status_code=404)

        if response.status_code in _RETRIABLE_STATUS_CODES:
            if attempt < retry_count:
                delay = _retry_after_seconds(response)
                await asyncio.sleep(delay if delay is not None else delays[attempt])
                continue
            return CrossrefLookupResult(
                status="unverified",
                reason=_retriable_failure_reason(response.status_code, retry_count, delays),
                status_code=response.status_code,
            )

        return CrossrefLookupResult(
            status="unverified",
            reason=f"Crossref request failed with HTTP {response.status_code}.",
            status_code=response.status_code,
        )

    return CrossrefLookupResult(status="unverified", reason="Crossref request exhausted without a result.")


async def lookup_work_by_doi(client: httpx.AsyncClient, doi: str) -> CrossrefLookupResult:
    result = await _request_message(client, path=doi.strip())
    if result.status != "ok":
        return result
    return CrossrefLookupResult(status="ok", item=result.item or {}, status_code=result.status_code)


async def search_bibliographic(
    client: httpx.AsyncClient,
    query: str,
    *,
    rows: int = 5,
) -> CrossrefLookupResult:
    result = await _request_message(
        client,
        params={
            "query.bibliographic": query,
            "rows": rows,
        },
    )
    if result.status != "ok":
        return result

    items = (result.item or {}).get("items", [])
    if not items:
        return CrossrefLookupResult(status="not_found", status_code=result.status_code)
    return CrossrefLookupResult(status="ok", item=items[0], status_code=result.status_code)
