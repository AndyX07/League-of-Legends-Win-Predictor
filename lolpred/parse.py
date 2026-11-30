"""Turn raw API JSON into tidy tables in data/processed/.

    python -m lolpred.parse

matches.parquet    one row per game: patch, picks per side/role, player puuids, winner
frames.parquet     one row per game-minute with in-game features (needs timelines)
players.parquet    current solo-queue rank per player (needs collect --enrich-players)
masteries.parquet  champion mastery per player/champion (same)
"""
import argparse
import os
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

from . import config
from .config import BLUE, ROLES
from .ingame_features import frames_from_timeline
from .storage import load_json_gz


def match_row(match: dict) -> dict | None:
    info = match["info"]
    if info.get("queueId") != config.RANKED_SOLO_QUEUE:
        return None
    if info.get("gameDuration", 0) < config.MIN_GAME_SECONDS:
        return None
    if any(p.get("gameEndedInEarlySurrender") for p in info["participants"]):
        return None  # remake
    row = {"match_id": match["metadata"]["matchId"],
           "game_creation": info["gameCreation"],
           "duration_s": info["gameDuration"],
           "patch": ".".join(info["gameVersion"].split(".")[:2]),
           "blue_win": int(next(t["win"] for t in info["teams"] if t["teamId"] == BLUE))}
    for p in info["participants"]:
        side = "blue" if p["teamId"] == BLUE else "red"
        role = p.get("teamPosition")
        key = f"{side}_{role}"
        if role not in ROLES or f"{key}_champ" in row:
            return None  # missing or duplicated role assignment
        row[f"{key}_champ"] = p["championId"]
        row[f"{key}_puuid"] = p["puuid"]
    return row if len(info["participants"]) == 10 else None


def _process(args) -> tuple[dict | None, list[dict]]:
    mpath, tpath = args
    match = load_json_gz(mpath)
    row = match_row(match)
    if row is None or not tpath.exists():
        return row, []
    return row, frames_from_timeline(match, load_json_gz(tpath))


def rank_score(entry: dict) -> float:
    """IRON IV 0 LP = 0, each division = 1, each 100 LP = 1. Apex tiers keep counting LP."""
    tier = config.TIERS.index(entry["tier"])
    division = config.DIVISIONS.index(entry["rank"]) if entry["tier"] not in config.APEX_TIERS else 0
    return tier * 4 + division + entry.get("leaguePoints", 0) / 100


def parse_players(paths: config.Paths) -> None:
    files = list(paths.players_raw.glob("*.json.gz"))
    if not files:
        return
    players, masteries = [], []
    for f in files:
        puuid = f.name.removesuffix(".json.gz")
        d = load_json_gz(f)
        solo = d["league"][0] if d["league"] else None
        players.append({"puuid": puuid, "rank_score": rank_score(solo) if solo else None})
        masteries += [{"puuid": puuid, "champ": m["championId"], "points": m["championPoints"]}
                      for m in d["masteries"]]
    pd.DataFrame(players).to_parquet(paths.players, index=False)
    pd.DataFrame(masteries, columns=["puuid", "champ", "points"]).to_parquet(paths.masteries, index=False)
    print(f"players: {len(players)} rows, masteries: {len(masteries)} rows")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    args = ap.parse_args(argv)
    paths = config.get_paths(args.root)
    paths.processed.mkdir(parents=True, exist_ok=True)

    jobs = [(m, paths.timelines_raw / m.name) for m in sorted(paths.matches_raw.glob("*.json.gz"))]
    print(f"Parsing {len(jobs)} matches with {args.workers} workers...")
    rows, frames = [], []
    with ProcessPoolExecutor(args.workers) as pool:
        for row, fr in pool.map(_process, jobs, chunksize=64):
            if row is not None:
                rows.append(row)
                frames += fr

    matches = pd.DataFrame(rows).sort_values("game_creation").reset_index(drop=True)
    matches.to_parquet(paths.matches, index=False)
    print(f"matches: {len(matches)} rows (dropped {len(jobs) - len(matches)} remakes/invalid)")
    if frames:
        pd.DataFrame(frames).to_parquet(paths.frames, index=False)
        print(f"frames: {len(frames)} rows")
    parse_players(paths)


if __name__ == "__main__":
    main()
