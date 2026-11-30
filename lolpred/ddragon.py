"""Champion names, ids and icons, from Data Dragon (Riot's public static data CDN)."""
import json

import requests

from .config import Paths

VERSIONS_URL = "https://ddragon.leagueoflegends.com/api/versions.json"
CHAMPIONS_URL = "https://ddragon.leagueoflegends.com/cdn/{version}/data/en_US/champion.json"
ICON_URL = "https://ddragon.leagueoflegends.com/cdn/{version}/img/champion/{id}.png"


def champion_meta(paths: Paths) -> dict:
    """{"version": "16.21.1", "champions": {"222": {"id": "Jinx", "name": "Jinx"}, ...}}"""
    cache = paths.data / "ddragon_meta.json"
    if not cache.exists():
        version = requests.get(VERSIONS_URL, timeout=10).json()[0]
        data = requests.get(CHAMPIONS_URL.format(version=version), timeout=10).json()["data"]
        meta = {"version": version,
                "champions": {c["key"]: {"id": c["id"], "name": c["name"]} for c in data.values()}}
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(meta), encoding="utf-8")
    return json.loads(cache.read_text(encoding="utf-8"))


def champion_ids(paths: Paths) -> dict[str, int]:
    """Keys are lower-cased internal ids ("kaisa") and display names ("kai'sa")."""
    cache = paths.data / "ddragon_champions.json"
    if not cache.exists():
        version = requests.get(VERSIONS_URL, timeout=10).json()[0]
        data = requests.get(CHAMPIONS_URL.format(version=version), timeout=10).json()["data"]
        mapping = {}
        for c in data.values():
            mapping[c["id"].lower()] = int(c["key"])
            mapping[c["name"].lower()] = int(c["key"])
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(mapping, indent=0), encoding="utf-8")
    return json.loads(cache.read_text(encoding="utf-8"))


def live_champion_id(player: dict, ids: dict[str, int]) -> int | None:
    raw = player.get("rawChampionName", "").rsplit("_", 1)[-1].lower()
    return ids.get(raw) or ids.get(player.get("championName", "").lower())
