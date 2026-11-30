"""Crawl ranked solo-queue matches (and timelines) from the Riot API.

    python -m lolpred.collect --tiers GOLD PLATINUM EMERALD DIAMOND --players-per-tier 300
    python -m lolpred.collect --enrich-players        # rank + champion mastery for every player

Everything is cached on disk, so the crawl can be stopped and resumed at any time: listing
match ids saves its progress every 50 players, and each downloaded game is its own file.
"""
import argparse
import hashlib
import random
import time
from pathlib import Path

from . import config
from .riot_api import RiotClient
from .storage import load_json_gz, save_json_gz

CHECKPOINT_EVERY = 50  # players between progress saves while listing match ids


def collect_seeds(client: RiotClient, tiers: list[str], per_tier: int) -> dict[str, dict]:
    """Sample players from each tier so the dataset isn't dominated by one rank."""
    seeds: dict[str, dict] = {}
    for tier in tiers:
        if tier in config.APEX_TIERS:
            entries = client.apex_league(tier)
        else:
            entries = []
            per_division = per_tier // len(config.DIVISIONS) + 1
            for division in config.DIVISIONS:
                page, got = 1, []
                while len(got) < per_division:
                    batch = client.league_entries(tier, division, page)
                    if not batch:
                        break
                    got += [{**e, "tier": tier, "rank": division} for e in batch]
                    page += 1
                entries += got[:per_division]
        entries = [e for e in entries if e.get("puuid")]
        random.shuffle(entries)
        for e in entries[:per_tier]:
            seeds[e["puuid"]] = {"tier": e["tier"], "rank": e.get("rank", "I"),
                                 "lp": e.get("leaguePoints", 0)}
        print(f"  {tier}: {min(per_tier, len(entries))} players")
    return seeds


def player_list_id(puuids: list[str]) -> str:
    """Fingerprint of a player list, so progress from a different crawl is never reused."""
    return hashlib.sha1("".join(sorted(puuids)).encode()).hexdigest()[:16]


def collect_match_ids(client: RiotClient, puuids: list[str], per_player: int, days: int,
                      progress_path: Path, every: int = CHECKPOINT_EVERY) -> list[str]:
    """List each player's recent ranked games, saving progress every `every` players.

    If the crawl stops part-way (a crash, an expired key, Ctrl+C, a closed window), the next
    run continues from the last save instead of listing every player again.
    """
    fingerprint = player_list_id(puuids)
    progress = load_json_gz(progress_path) if progress_path.exists() else {}
    if progress and progress.get("players") != fingerprint:
        print("  ignoring saved progress from a different player list")
        progress = {}
    # Keep the first run's time window, so a resumed crawl covers the same 30 days.
    start_time = progress.get("start_time") or int(time.time()) - days * 86_400
    done: set[str] = set(progress.get("done", []))
    ids: set[str] = set(progress.get("ids", []))
    if done:
        print(f"  resuming: {len(done)}/{len(puuids)} players already listed, {len(ids)} match ids so far")

    def save() -> None:
        save_json_gz(progress_path, {"players": fingerprint, "start_time": start_time,
                                     "done": sorted(done), "ids": sorted(ids)})

    todo = [p for p in puuids if p not in done]
    try:
        for i, puuid in enumerate(todo, 1):
            ids.update(client.match_ids(puuid, count=min(per_player, 100), start_time=start_time))
            done.add(puuid)
            if i % every == 0:
                save()
                print(f"  {len(done)}/{len(puuids)} players -> {len(ids)} match ids (saved)")
    except BaseException:  # includes Ctrl+C; a closed window or power cut loses at most `every` players
        save()
        print(f"  stopped at {len(done)}/{len(puuids)} players; progress saved, run again to continue")
        raise
    return sorted(ids)


def download_matches(client: RiotClient, paths: config.Paths, match_ids: list[str],
                     timelines: bool) -> None:
    for i, mid in enumerate(match_ids, 1):
        mpath = paths.matches_raw / f"{mid}.json.gz"
        tpath = paths.timelines_raw / f"{mid}.json.gz"
        if not mpath.exists():
            match = client.match(mid)
            if match is None or match["info"].get("queueId") != config.RANKED_SOLO_QUEUE:
                continue
            save_json_gz(mpath, match)
        if timelines and not tpath.exists():
            timeline = client.timeline(mid)
            if timeline is not None:
                save_json_gz(tpath, timeline)
        if i % 100 == 0:
            print(f"  {i}/{len(match_ids)} matches")


def enrich_players(client: RiotClient, paths: config.Paths) -> None:
    """Current rank and champion mastery for every player seen in the downloaded matches."""
    puuids = set()
    for mpath in paths.matches_raw.glob("*.json.gz"):
        puuids.update(load_json_gz(mpath)["metadata"]["participants"])
    todo = [p for p in puuids if not (paths.players_raw / f"{p}.json.gz").exists()]
    print(f"Enriching {len(todo)} players ({len(puuids) - len(todo)} cached)")
    for i, puuid in enumerate(todo, 1):
        league = [e for e in client.league_by_puuid(puuid) if e.get("queueType") == "RANKED_SOLO_5x5"]
        masteries = [{"championId": m["championId"], "championPoints": m["championPoints"],
                      "championLevel": m.get("championLevel")} for m in client.masteries(puuid)]
        save_json_gz(paths.players_raw / f"{puuid}.json.gz",
                     {"league": league, "masteries": masteries})
        if i % 100 == 0:
            print(f"  {i}/{len(todo)} players")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", help="project root (default: this repo)")
    ap.add_argument("--tiers", nargs="+", default=["SILVER", "GOLD", "PLATINUM", "EMERALD", "DIAMOND"],
                    choices=config.TIERS)
    ap.add_argument("--players-per-tier", type=int, default=200)
    ap.add_argument("--matches-per-player", type=int, default=20)
    ap.add_argument("--days", type=int, default=30, help="only matches from the last N days")
    ap.add_argument("--no-timelines", action="store_true", help="skip timelines (draft model only)")
    ap.add_argument("--enrich-players", action="store_true",
                    help="only fetch rank + mastery for players in already-downloaded matches")
    args = ap.parse_args(argv)

    paths = config.get_paths(args.root)
    client = RiotClient()

    if args.enrich_players:
        enrich_players(client, paths)
        return

    seeds_path = paths.raw / "seeds.json.gz"
    seeds = load_json_gz(seeds_path) if seeds_path.exists() else {}
    if not seeds:
        print("Sampling players from the ladder...")
        seeds = collect_seeds(client, args.tiers, args.players_per_tier)
        save_json_gz(seeds_path, seeds)

    ids_path = paths.raw / "match_ids.json.gz"
    progress_path = paths.raw / "match_ids.partial.json.gz"
    match_ids = load_json_gz(ids_path) if ids_path.exists() else []
    if not match_ids:
        print(f"Listing match ids for {len(seeds)} players...")
        match_ids = collect_match_ids(client, list(seeds), args.matches_per_player, args.days, progress_path)
        save_json_gz(ids_path, match_ids)
        progress_path.unlink(missing_ok=True)  # the finished list replaces the partial one

    print(f"Downloading {len(match_ids)} matches...")
    download_matches(client, paths, match_ids, timelines=not args.no_timelines)
    print("Done. Next: python -m lolpred.parse")


if __name__ == "__main__":
    main()
