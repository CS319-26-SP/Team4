import asyncio
import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

import httpx

from core.config import settings
from services import crossref_client
from services.crossref_client import CrossrefLookupResult
from services.reference_checker import check_references
from services.references import ParsedRef, validate_references


def _response(status_code: int, *, json_body: dict | None = None, headers: dict | None = None, url: str = "https://api.crossref.org/works") -> httpx.Response:
    return httpx.Response(
        status_code,
        request=httpx.Request("GET", url),
        json=json_body,
        headers=headers,
    )


@asynccontextmanager
async def _fake_crossref_client():
    yield object()


class CrossrefClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._saved = {
            "crossref_contact_email": settings.crossref_contact_email,
            "crossref_rate_limit_per_second": settings.crossref_rate_limit_per_second,
            "crossref_concurrency_limit": settings.crossref_concurrency_limit,
            "crossref_retry_count": settings.crossref_retry_count,
            "crossref_retry_backoff_seconds": list(settings.crossref_retry_backoff_seconds),
        }
        settings.crossref_contact_email = "tests@example.com"
        settings.crossref_rate_limit_per_second = 1000000
        settings.crossref_concurrency_limit = 1
        settings.crossref_retry_count = 3
        settings.crossref_retry_backoff_seconds = [2.0, 4.0, 8.0]
        crossref_client._crossref_last_call_at = 0.0
        crossref_client._crossref_semaphores.clear()

    def tearDown(self) -> None:
        settings.crossref_contact_email = self._saved["crossref_contact_email"]
        settings.crossref_rate_limit_per_second = self._saved["crossref_rate_limit_per_second"]
        settings.crossref_concurrency_limit = self._saved["crossref_concurrency_limit"]
        settings.crossref_retry_count = self._saved["crossref_retry_count"]
        settings.crossref_retry_backoff_seconds = self._saved["crossref_retry_backoff_seconds"]
        crossref_client._crossref_last_call_at = 0.0
        crossref_client._crossref_semaphores.clear()

    async def test_search_retries_429_then_succeeds(self) -> None:
        client = AsyncMock(spec=httpx.AsyncClient)
        client.get = AsyncMock(
            side_effect=[
                _response(429),
                _response(429),
                _response(200, json_body={"message": {"items": [{"title": ["Recovered title"], "DOI": "10.1/test"}]}}),
            ]
        )

        with (
            patch("services.crossref_client._wait_for_rate_slot", new=AsyncMock()),
            patch("services.crossref_client.asyncio.sleep", new=AsyncMock()) as sleep_mock,
        ):
            result = await crossref_client.search_bibliographic(client, "Recovered title")

        self.assertEqual(result.status, "ok")
        self.assertEqual(result.item["DOI"], "10.1/test")
        self.assertEqual([call.args[0] for call in sleep_mock.await_args_list], [2.0, 4.0])

    async def test_search_429_exhausted_returns_unverified(self) -> None:
        client = AsyncMock(spec=httpx.AsyncClient)
        client.get = AsyncMock(side_effect=[_response(429), _response(429), _response(429), _response(429)])

        with (
            patch("services.crossref_client._wait_for_rate_slot", new=AsyncMock()),
            patch("services.crossref_client.asyncio.sleep", new=AsyncMock()),
        ):
            result = await crossref_client.search_bibliographic(client, "Still rate limited")

        self.assertEqual(result.status, "unverified")
        self.assertIn("rate-limited", result.reason)
        self.assertEqual(client.get.await_count, 4)

    async def test_concurrency_gate_serializes_parallel_requests(self) -> None:
        entered = asyncio.Event()
        release = asyncio.Event()
        current_inflight = 0
        max_inflight = 0

        async def fake_get(*args, **kwargs):
            nonlocal current_inflight, max_inflight
            current_inflight += 1
            max_inflight = max(max_inflight, current_inflight)
            entered.set()
            await release.wait()
            current_inflight -= 1
            return _response(200, json_body={"message": {"items": [{"title": ["Serialized"]}]}})

        client = AsyncMock(spec=httpx.AsyncClient)
        client.get = AsyncMock(side_effect=fake_get)

        with patch("services.crossref_client._wait_for_rate_slot", new=AsyncMock()):
            first = asyncio.create_task(crossref_client.search_bibliographic(client, "first"))
            await entered.wait()
            second = asyncio.create_task(crossref_client.search_bibliographic(client, "second"))
            await asyncio.sleep(0)
            self.assertEqual(max_inflight, 1)
            self.assertEqual(current_inflight, 1)
            release.set()
            await asyncio.gather(first, second)

        self.assertEqual(max_inflight, 1)

    async def test_reference_checker_maps_rate_limit_to_unverified(self) -> None:
        with (
            patch("services.reference_checker.crossref_client", _fake_crossref_client),
            patch(
                "services.reference_checker.search_bibliographic",
                new=AsyncMock(
                    return_value=CrossrefLookupResult(
                        status="unverified",
                        reason="Crossref rate-limited after 3 retries (2s, 4s, 8s).",
                    )
                ),
            ),
        ):
            findings = await check_references(
                "\\begin{thebibliography}{1}\\bibitem{geom} \"The geometry of the space of persistence diagrams\".\\end{thebibliography}"
            )

        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].status, "unverified")
        self.assertIn("rate-limited", findings[0].reason)

    async def test_pipeline_reference_validation_maps_rate_limit_to_unverified(self) -> None:
        refs = [
            ParsedRef(
                citation_key="geom",
                raw="The geometry of the space of persistence diagrams",
                title="The geometry of the space of persistence diagrams",
            )
        ]

        with (
            patch("services.references.crossref_client", _fake_crossref_client),
            patch(
                "services.references.search_bibliographic",
                new=AsyncMock(
                    return_value=CrossrefLookupResult(
                        status="unverified",
                        reason="Crossref rate-limited after 3 retries (2s, 4s, 8s).",
                    )
                ),
            ),
        ):
            results = await validate_references(refs)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "unverified")
        self.assertIn("rate-limited", results[0].reason)


if __name__ == "__main__":
    unittest.main()
