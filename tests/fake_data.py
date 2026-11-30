"""Synthetic match-v5 / timeline / live-client JSON with the same shape as Riot's.

Champion strength, player skill and a per-game "momentum" drive the outcome, so the
models have real signal to find. Used to test the pipeline without an API key.
"""
import json
from pathlib import Path

import numpy as np

from lolpred.config import BLUE, RED, ROLES, get_paths
from lolpred.storage import save_json_gz

N_CHAMPS, N_PLAYERS = 60, 400


def _match(rng, i, strength, skill, mains):
    match_id = f"NA1_{1_000_000 + i}"
    puuids = rng.choice(N_PLAYERS, 10, replace=False)
    participants, logit = [], 0.0
    used = set()
    for slot, p in enumerate(puuids):
        team = BLUE if slot < 5 else RED
        role = ROLES[slot % 5]
        options = [c for c in mains[p] if c not in used] or [c for c in range(1, N_CHAMPS + 1) if c not in used]
        champ = int(rng.choice(options))
        used.add(champ)
        sign = 1 if team == BLUE else -1
        logit += sign * (strength[champ] + skill[p])
        participants.append({"participantId": slot + 1, "puuid": f"P{p}", "teamId": team,
                             "teamPosition": role, "championId": champ,
                             "gameEndedInEarlySurrender": False})
    blue_win = bool(rng.random() < 1 / (1 + np.exp(-logit)))
    for p in participants:
        p["win"] = blue_win if p["teamId"] == BLUE else not blue_win
    duration = int(rng.integers(20 * 60, 40 * 60))
    match = {"metadata": {"matchId": match_id, "participants": [p["puuid"] for p in participants]},
             "info": {"queueId": 420, "gameCreation": 1_700_000_000_000 + i * 60_000,
                      "gameDuration": duration,
                      "gameVersion": "25.20.1.1" if i % 2 else "25.21.1.1",
                      "participants": participants,
                      "teams": [{"teamId": BLUE, "win": blue_win}, {"teamId": RED, "win": not blue_win}]}}
    return match, _timeline(rng, participants, blue_win, duration)


def _timeline(rng, participants, blue_win, duration):
    adv = (1 if blue_win else -1) * rng.uniform(0, 1.5)
    gold = {p["participantId"]: 500.0 for p in participants}
    cs = dict.fromkeys(gold, 0)
    team_of = {p["participantId"]: p["teamId"] for p in participants}

    def favoured(p_base=0.5):
        return BLUE if rng.random() < p_base + 0.15 * adv else RED

    def pid_of(team):
        return int(rng.choice([p for p, t in team_of.items() if t == team]))

    frames = []
    for minute in range(duration // 60 + 2):
        ts = min(minute * 60_000, duration * 1000)
        events = []
        if minute > 0:
            for pid in gold:
                sign = 1 if team_of[pid] == BLUE else -1
                gold[pid] += 350 + 25 * adv * sign * min(1, minute / 15) + rng.normal(0, 60)
                cs[pid] += int(rng.integers(4, 9))
            for _ in range(rng.poisson(0.7)):
                killer = favoured()
                events.append({"type": "CHAMPION_KILL", "timestamp": ts - 1000,
                               "killerId": pid_of(killer), "victimId": pid_of(RED if killer == BLUE else BLUE)})
            if 5 <= minute < 14 and rng.random() < 0.5:
                events.append({"type": "TURRET_PLATE_DESTROYED", "timestamp": ts - 900,
                               "teamId": RED if favoured() == BLUE else BLUE})
            if minute >= 12 and rng.random() < 0.25:
                events.append({"type": "BUILDING_KILL", "timestamp": ts - 800, "buildingType": "TOWER_BUILDING",
                               "teamId": RED if favoured() == BLUE else BLUE})
            if minute >= 25 and rng.random() < 0.1:
                events.append({"type": "BUILDING_KILL", "timestamp": ts - 700, "buildingType": "INHIBITOR_BUILDING",
                               "teamId": RED if favoured() == BLUE else BLUE})
            monster = {6: ("HORDE", None), 15: ("RIFTHERALD", None), 25: ("BARON_NASHOR", None),
                       35: ("DRAGON", "ELDER_DRAGON")}.get(minute)
            if minute in (5, 10, 15, 20, 30):
                monster = ("DRAGON", "FIRE_DRAGON")
            if monster:
                team = favoured()
                events.append({"type": "ELITE_MONSTER_KILL", "timestamp": ts - 500, "killerId": pid_of(team),
                               "killerTeamId": team, "monsterType": monster[0], "monsterSubType": monster[1]})
        frames.append({"timestamp": ts, "events": events, "participantFrames": {
            str(pid): {"totalGold": int(gold[pid]), "xp": int(gold[pid] * 0.9),
                       "level": min(18, 1 + int(gold[pid] // 900)), "minionsKilled": cs[pid],
                       "jungleMinionsKilled": 0} for pid in gold}})
        if ts >= duration * 1000:
            break
    return {"info": {"participants": [{"participantId": p["participantId"], "puuid": p["puuid"]}
                                      for p in participants], "frames": frames}}


def write_fake_dataset(root: Path, n_matches: int = 1500, seed: int = 0) -> None:
    rng = np.random.default_rng(seed)
    paths = get_paths(root)
    strength = {c: rng.normal(0, 0.15) for c in range(1, N_CHAMPS + 1)}
    skill = rng.normal(0, 0.2, N_PLAYERS)
    mains = {p: list(rng.choice(np.arange(1, N_CHAMPS + 1), 3, replace=False)) for p in range(N_PLAYERS)}
    for i in range(n_matches):
        match, timeline = _match(rng, i, strength, skill, mains)
        mid = match["metadata"]["matchId"]
        save_json_gz(paths.matches_raw / f"{mid}.json.gz", match)
        save_json_gz(paths.timelines_raw / f"{mid}.json.gz", timeline)
    for p in range(0, N_PLAYERS, 2):  # half the players "enriched"
        tier = ["SILVER", "GOLD", "PLATINUM"][p % 3]
        save_json_gz(paths.players_raw / f"P{p}.json.gz", {
            "league": [{"queueType": "RANKED_SOLO_5x5", "tier": tier, "rank": "II", "leaguePoints": 40}],
            "masteries": [{"championId": int(c), "championPoints": 50_000} for c in mains[p]]})
    # Data Dragon caches so nothing needs the internet in tests
    paths.data.mkdir(parents=True, exist_ok=True)
    (paths.data / "ddragon_champions.json").write_text(
        json.dumps({f"champ{c}": c for c in range(1, N_CHAMPS + 1)}), encoding="utf-8")
    (paths.data / "ddragon_meta.json").write_text(json.dumps({
        "version": "0.0.1",
        "champions": {str(c): {"id": f"Champ{c}", "name": f"Champ{c}"} for c in range(1, N_CHAMPS + 1)}}),
        encoding="utf-8")


def fake_live_game() -> dict:
    players = []
    for i in range(10):
        team = "ORDER" if i < 5 else "CHAOS"
        players.append({"riotId": f"P{i}#NA1", "riotIdGameName": f"P{i}", "summonerName": f"P{i}#NA1",
                        "team": team, "position": ROLES[i % 5], "championName": f"Champ{i + 1}",
                        "rawChampionName": f"game_character_displayname_Champ{i + 1}",
                        "level": 11 if team == "ORDER" else 10,
                        "scores": {"kills": 0, "deaths": 0, "assists": 0, "creepScore": 120}})
    return {"activePlayer": {"riotId": "P0#NA1"}, "allPlayers": players,
            "events": {"Events": [
                {"EventName": "GameStart", "EventTime": 0.0},
                {"EventName": "ChampionKill", "EventTime": 300.0, "KillerName": "P0", "VictimName": "P5"},
                {"EventName": "DragonKill", "EventTime": 610.0, "DragonType": "Fire", "KillerName": "P1"},
                # building names as a real ranked game's Live Client data has them
                {"EventName": "TurretKilled", "EventTime": 800.0, "TurretKilled": "Turret_TChaos_L1_P3_2254202041_0",
                 "KillerName": "P0"},
                {"EventName": "InhibKilled", "EventTime": 850.0, "InhibKilled": "Inhib_TChaos_L1_P1_1931666598_0",
                 "KillerName": "Minion_T100L1S12N0123"}]},
            "gameData": {"gameTime": 900.5}}
