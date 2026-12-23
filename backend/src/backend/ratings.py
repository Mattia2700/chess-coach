import asyncio
import re
from datetime import datetime, timezone

import httpx
from fastapi import HTTPException

from .schemas import ProfileRating, RatingCategory, RatingProvider


class RatingLookup:
    def __init__(self):
        self._cache: dict[tuple, tuple[float, ProfileRating]] = {}
        self._lock = asyncio.Lock()

    async def fetch(
        self, provider: RatingProvider, username: str, category: RatingCategory
    ) -> ProfileRating:
        username = username.strip()
        if provider == RatingProvider.MANUAL:
            raise HTTPException(422, "choose Chess.com or Lichess for profile lookup")
        if not re.fullmatch(r"[A-Za-z0-9_-]{2,25}", username):
            raise HTTPException(422, "invalid username")
        key = (provider, username.lower(), category)
        async with self._lock:
            now = asyncio.get_running_loop().time()
            cached = self._cache.get(key)
            if cached and now - cached[0] < 300:
                return cached[1]
            if provider == RatingProvider.CHESSCOM:
                url = f"https://api.chess.com/pub/player/{username}/stats"
            else:
                url = f"https://lichess.org/api/user/{username}"
            try:
                async with httpx.AsyncClient(
                    timeout=10, follow_redirects=False
                ) as client:
                    response = await client.get(
                        url,
                        headers={
                            "User-Agent": "ChessCoach/0.1 (local chess training app)",
                            "Accept": "application/json",
                        },
                    )
                if response.status_code == 404:
                    raise HTTPException(404, "player not found")
                if response.status_code == 429:
                    raise HTTPException(503, "rating service is busy; try again later")
                response.raise_for_status()
                data = response.json()
                if provider == RatingProvider.CHESSCOM:
                    perf = data.get(f"chess_{category}", {}).get("last", {})
                    provisional = perf.get("rd", 0) > 110
                else:
                    perf = data.get("perfs", {}).get(category, {})
                    if not perf.get("games"):
                        raise HTTPException(422, f"no {category} games on this profile")
                    provisional = bool(perf.get("prov", False))
                rating = perf.get("rating")
                if type(rating) is not int or not 0 <= rating <= 5000:
                    raise HTTPException(422, f"no published {category} rating")
            except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
                raise HTTPException(
                    502, "rating lookup unavailable; try again or enter a manual rating"
                ) from exc
            profile = ProfileRating(
                provider=provider,
                username=username,
                category=category,
                rating=rating,
                provisional=provisional,
                fetched_at=datetime.now(timezone.utc),
            )
            if len(self._cache) >= 256:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = (asyncio.get_running_loop().time(), profile)
            return profile


rating_lookup = RatingLookup()
