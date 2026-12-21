"""Async HTTP client for the Vaynakh Dictionary REST API using a shared session."""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from urllib.parse import quote

import aiohttp

logger = logging.getLogger("NoxchoDictionary.client")


class DictionaryAPIClient:
    """Reuses a single aiohttp.ClientSession across all bot requests."""

    def __init__(self, base_url: str, timeout_seconds: float = 20.0) -> None:
        self.base_url = base_url.rstrip("/")
        self._timeout = aiohttp.ClientTimeout(total=timeout_seconds)
        self._session: aiohttp.ClientSession | None = None

    async def start(self) -> None:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=self._timeout)

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()
        self._session = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            await self.start()
        assert self._session is not None
        return self._session

    async def fetch_json(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        url = f"{self.base_url}{endpoint}"
        try:
            session = await self._get_session()
            async with session.get(url, params=params, headers={"Accept": "application/json"}) as resp:
                if resp.status == 200:
                    return await resp.json()
                logger.warning("API returned HTTP %s for %s", resp.status, resp.url)
                return None
        except asyncio.TimeoutError:
            logger.error("API timeout: %s", url)
            return None
        except Exception as exc:
            logger.error("API error for %s: %s", url, exc)
            return None

    async def search(
        self,
        query: str,
        lang: str = "all",
        limit: int = 5,
        offset: int = 0,
    ) -> dict[str, Any] | None:
        return await self.fetch_json(
            "/search",
            params={"q": query, "lang": lang, "limit": limit, "offset": offset},
        )

    async def search_many(self, words: list[str], lang: str = "all") -> list[tuple[str, dict[str, Any]]]:
        responses = await asyncio.gather(
            *(self.search(word, lang=lang, limit=1) for word in words),
            return_exceptions=False,
        )
        found: list[tuple[str, dict[str, Any]]] = []
        for word, data in zip(words, responses):
            if data and data.get("results"):
                found.append((word, data["results"][0]))
        return found

    async def random_word(self) -> dict[str, Any] | None:
        return await self.fetch_json("/random")

    async def random_many(self, count: int) -> list[dict[str, Any]]:
        results = await asyncio.gather(*(self.random_word() for _ in range(count)))
        return [item for item in results if item is not None]

    async def word_of_day(self) -> dict[str, Any] | None:
        return await self.fetch_json("/word-of-day")

    async def stats(self) -> dict[str, Any] | None:
        return await self.fetch_json("/stats")

    async def transliterate(self, text: str) -> dict[str, Any] | None:
        return await self.fetch_json("/transliterate", params={"text": text})

    async def categories(self) -> dict[str, Any] | None:
        data = await self.fetch_json("/categories")
        if data:
            return data
        stats = await self.stats()
        if not stats:
            return None
        cats = stats.get("top_categories") or stats.get("category_breakdown") or {}
        return {"categories": cats, "total_categories": len(cats)}

    async def category(self, category_name: str, limit: int = 10) -> dict[str, Any] | None:
        data = await self.fetch_json(
            f"/category/{quote(category_name, safe='')}",
            params={"limit": limit},
        )
        if data:
            return data
        fallback = await self.search(category_name, "all", limit)
        if not fallback:
            return None
        return {
            "category": category_name,
            "count": fallback.get("total", fallback.get("count", 0)),
            "words": fallback.get("results", []),
        }
