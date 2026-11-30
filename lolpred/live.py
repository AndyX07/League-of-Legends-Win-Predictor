"""Live win probability for the game you're currently playing or spectating.

    python -m lolpred.live                     # polls the game client every 10 s
    python -m lolpred.live --from-file x.json  # replay a saved allgamedata response

Reads the Live Client Data API that the League client serves on
https://127.0.0.1:2999 while a game is running. It shows your client's view of the game,
so enemy gold is not available; that's why this uses the ingame_live model.
"""
import argparse
import json
import time

import joblib
import numpy as np
import pandas as pd
import requests
import urllib3

from . import config
from .config import ROLES
from .ddragon import champion_ids, live_champion_id
from .draft_features import enrichment_features, neutral_player_history
from .ingame_features import live_row, live_team
from .parse import rank_score
from .riot_api import RiotClient

LIVE_URL = "https://127.0.0.1:2999/liveclientdata/allgamedata"
# The client uses a self-signed certificate on localhost.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def fetch_live() -> dict | None:
    try:
        r = requests.get(LIVE_URL, verify=False, timeout=2)
        return r.json() if r.status_code == 200 else None
    except (requests.RequestException, ValueError):
        return None


def assign_roles(players: list[dict]) -> list[str]:
    """Use the client's position when it's valid and unique, otherwise fill in list order."""
    roles = [p.get("position") if p.get("position") in ROLES else None for p in players]
    seen = set()
    for i, r in enumerate(roles):
        if r in seen:
            roles[i] = None
        seen.add(r)
    free = [r for r in ROLES if r not in roles]
    return [r if r else free.pop(0) for r in roles]


def draft_frame(data: dict, champ_ids: dict) -> pd.DataFrame:
    row = {"match_id": "live", "game_creation": 0, "blue_win": 0}
    for side, team in (("blue", "ORDER"), ("red", "CHAOS")):
        players = [p for p in data["allPlayers"] if p["team"] == team][:5]
        for p, role in zip(players, assign_roles(players)):
            row[f"{side}_{role}_champ"] = live_champion_id(p, champ_ids) or -1
            row[f"{side}_{role}_puuid"] = p.get("riotId") or p.get("summonerName", "")
    return pd.DataFrame([row])


def live_enrichment(frame: pd.DataFrame, client: RiotClient) -> pd.DataFrame:
    """Rank + mastery for the 10 players, looked up by Riot ID."""
    players, masteries = [], []
    for side in ("blue", "red"):
        for r in ROLES:
            riot_id = frame.at[0, f"{side}_{r}_puuid"]
            if "#" not in riot_id:
                continue
            account = client.account_by_riot_id(*riot_id.split("#", 1))
            if not account:
                continue
            league = [e for e in client.league_by_puuid(account["puuid"])
                      if e.get("queueType") == "RANKED_SOLO_5x5"]
            players.append({"puuid": riot_id, "rank_score": rank_score(league[0]) if league else None})
            masteries += [{"puuid": riot_id, "champ": m["championId"], "points": m["championPoints"]}
                          for m in client.masteries(account["puuid"])]
    return enrichment_features(frame, pd.DataFrame(players, columns=["puuid", "rank_score"]),
                               pd.DataFrame(masteries, columns=["puuid", "champ", "points"]))


def draft_probability(bundle: dict, data: dict, champ_ids: dict, client: RiotClient | None) -> float:
    model = bundle["model"]
    frame = draft_frame(data, champ_ids)
    # We have no match history for these players: use the same neutral values a player
    # with no games in the training data gets.
    dense = neutral_player_history(1)
    if client and any("rank_diff" in c for c in model.dense_cols):
        dense = pd.concat([dense, live_enrichment(frame, client)], axis=1)
    dense = dense.reindex(columns=model.dense_cols)  # anything still missing -> NaN -> average
    return float(model.predict(frame, dense)[0])


def my_team(data: dict) -> int | None:
    me = data.get("activePlayer", {})
    names = {me.get("riotId"), me.get("summonerName")} - {None}
    for p in data["allPlayers"]:
        if names & {p.get("riotId"), p.get("summonerName")}:
            return live_team(p)
    return None


def bar(p: float, width: int = 30) -> str:
    n = round(p * width)
    return "#" * n + "-" * (width - n)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root")
    ap.add_argument("--interval", type=float, default=10)
    ap.add_argument("--from-file", help="read a saved allgamedata JSON instead of the client")
    ap.add_argument("--no-enrich", action="store_true", help="don't look up rank/mastery with the API key")
    args = ap.parse_args(argv)
    paths = config.get_paths(args.root)

    ingame = joblib.load(paths.models / "ingame_live.joblib")
    draft_path = paths.models / "draft.joblib"
    draft = joblib.load(draft_path) if draft_path.exists() else None
    client = RiotClient() if config.API_KEY and not args.no_enrich and not args.from_file else None
    champ_ids = champion_ids(paths) if draft else {}

    game_key, p_draft, waiting = None, np.nan, False
    while True:
        if args.from_file:
            with open(args.from_file, encoding="utf-8") as f:
                data = json.load(f)
        else:
            data = fetch_live()
        if not data or not data.get("allPlayers"):
            if not waiting:
                print("Waiting for a game (the Live Client API only runs while you're in one)...")
                waiting = True
            time.sleep(args.interval)
            continue
        waiting = False

        key = tuple(sorted((p["team"], p.get("championName", "")) for p in data["allPlayers"]))
        if key != game_key:  # new game
            game_key = key
            team = my_team(data)
            if team:
                print(f"You are on {'BLUE' if team == config.BLUE else 'RED'} side.")
            if draft:
                p_draft = draft_probability(draft, data, champ_ids, client)
                print(f"Draft prediction: BLUE {p_draft:.1%}  {bar(p_draft)}  {1 - p_draft:.1%} RED")

        row = live_row(data)
        row["p_draft"] = p_draft
        p = float(ingame["model"].predict_proba(pd.DataFrame([row]).reindex(columns=ingame["features"]))[0, 1])
        secs = int(row["minute"] * 60)
        print(f"[{secs // 60:02d}:{secs % 60:02d}] BLUE {p:5.1%}  {bar(p)}  {1 - p:5.1%} RED   "
              f"kills {row['blue_kills']}-{row['red_kills']}  towers {row['blue_towers']}-{row['red_towers']}  "
              f"drakes {row['blue_dragons']}-{row['red_dragons']}  barons {row['blue_barons']}-{row['red_barons']}")
        if args.from_file:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
