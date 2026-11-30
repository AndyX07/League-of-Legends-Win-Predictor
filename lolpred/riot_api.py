"""Small Riot API client with per-host rate limiting and retry on 429/5xx."""
import threading
import time
from collections import defaultdict, deque
from urllib.parse import quote

import requests

from . import config


def parse_limits(spec: str) -> list[tuple[int, float]]:
    return [(int(c), float(s)) for c, s in (part.split(":") for part in spec.split(","))]


class RateLimiter:
    """Sliding-window limiter honouring several windows at once (e.g. 20/1s and 100/120s)."""

    def __init__(self, limits: list[tuple[int, float]]):
        self.limits = limits
        self.calls: deque[float] = deque()
        self.longest = max(s for _, s in limits)
        self.lock = threading.Lock()  # the overlay's web server calls the API from several threads

    def wait(self) -> None:
        while True:
            with self.lock:
                now = time.monotonic()
                while self.calls and now - self.calls[0] > self.longest:
                    self.calls.popleft()
                sleep_for = 0.0
                for count, seconds in self.limits:
                    recent = [t for t in self.calls if now - t < seconds]
                    if len(recent) >= count:
                        sleep_for = max(sleep_for, seconds - (now - recent[-count]) + 0.05)
                if sleep_for <= 0:
                    self.calls.append(now)
                    return
            time.sleep(sleep_for)


class RiotClient:
    def __init__(self, api_key: str = config.API_KEY, platform: str = config.PLATFORM,
                 region: str = config.REGION, limits: str = config.RATE_LIMITS):
        if not api_key:
            raise RuntimeError("RIOT_API_KEY is not set. Copy .env.example to .env and add your key.")
        self.platform, self.region = platform, region
        self.session = requests.Session()
        self.session.headers["X-Riot-Token"] = api_key
        parsed = parse_limits(limits)
        # App rate limits are enforced per routing value, so each host gets its own limiter.
        self.limiters = defaultdict(lambda: RateLimiter(parsed))

    def _get(self, host: str, path: str, params: dict | None = None):
        url = f"https://{host}.api.riotgames.com{path}"
        for attempt in range(6):
            self.limiters[host].wait()
            try:
                r = self.session.get(url, params=params, timeout=20)
            except requests.RequestException:
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return None
            if r.status_code == 429:
                time.sleep(float(r.headers.get("Retry-After", 10)))
                continue
            if r.status_code >= 500:
                time.sleep(2 ** attempt)
                continue
            r.raise_for_status()
        raise RuntimeError(f"Giving up on {url}")

    # --- league-v4 (platform routing) ---
    def league_entries(self, tier: str, division: str, page: int = 1,
                       queue: str = "RANKED_SOLO_5x5") -> list[dict]:
        return self._get(self.platform, f"/lol/league/v4/entries/{queue}/{tier}/{division}",
                         {"page": page}) or []

    def apex_league(self, tier: str, queue: str = "RANKED_SOLO_5x5") -> list[dict]:
        kind = {"CHALLENGER": "challengerleagues", "GRANDMASTER": "grandmasterleagues",
                "MASTER": "masterleagues"}[tier]
        league = self._get(self.platform, f"/lol/league/v4/{kind}/by-queue/{queue}") or {}
        return [{**e, "tier": tier} for e in league.get("entries", [])]

    def league_by_puuid(self, puuid: str) -> list[dict]:
        return self._get(self.platform, f"/lol/league/v4/entries/by-puuid/{puuid}") or []

    # --- champion-mastery-v4 (platform routing) ---
    def masteries(self, puuid: str) -> list[dict]:
        return self._get(self.platform,
                         f"/lol/champion-mastery/v4/champion-masteries/by-puuid/{puuid}") or []

    # --- match-v5 / account-v1 (regional routing) ---
    def match_ids(self, puuid: str, queue: int = config.RANKED_SOLO_QUEUE, start: int = 0,
                  count: int = 100, start_time: int | None = None) -> list[str]:
        params = {"queue": queue, "start": start, "count": count}
        if start_time:
            params["startTime"] = start_time
        return self._get(self.region, f"/lol/match/v5/matches/by-puuid/{puuid}/ids", params) or []

    def match(self, match_id: str) -> dict | None:
        return self._get(self.region, f"/lol/match/v5/matches/{match_id}")

    def timeline(self, match_id: str) -> dict | None:
        return self._get(self.region, f"/lol/match/v5/matches/{match_id}/timeline")

    def account_by_riot_id(self, game_name: str, tag_line: str) -> dict | None:
        return self._get(self.region, f"/riot/account/v1/accounts/by-riot-id/"
                                      f"{quote(game_name)}/{quote(tag_line)}")
