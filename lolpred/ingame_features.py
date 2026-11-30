"""In-game features: one row per minute of every game.

Feature sets:
  LIVE_FEATURES  only what the Live Client Data API exposes for all 10 players
                 (no gold or XP for enemies, no turret plates)
  FULL_FEATURES  everything in the timeline, for the most accurate offline model
"""
from collections import Counter, defaultdict
from dataclasses import dataclass

from .config import BLUE, RED, ROLES

BARON_BUFF_S = 180
ELDER_BUFF_S = 150
INHIB_RESPAWN_S = 300

# Elemental drakes by their in-game soul names. Timelines say "FIRE_DRAGON" (stored as "fire");
# the live client's DragonType is mapped the same way, under either name.
DRAGON_ELEMENTS = {"fire": "infernal", "infernal": "infernal", "earth": "mountain", "mountain": "mountain",
                   "water": "ocean", "ocean": "ocean", "air": "cloud", "cloud": "cloud",
                   "hextech": "hextech", "chemtech": "chemtech"}
ELEMENTS = ["infernal", "mountain", "ocean", "cloud", "hextech", "chemtech"]

# Each soul gives a different buff, so the model sees which one a team has. (Per-drake-type
# counts were tried too and made the model slightly worse on 24.5k games, so drakes are just counted.)
OBJECTIVES = (["kills", "towers", "dragons", "soul", "elders", "elder_active", "barons",
               "baron_active", "heralds", "grubs", "open_inhibs"]
              + [f"{el}_soul" for el in ELEMENTS])
LIVE_FEATURES = (["minute", "level_diff", "cs_diff", "kill_diff", "tower_diff", "dragon_diff"]
                 + [f"{side}_{k}" for side in ("blue", "red") for k in OBJECTIVES])
FULL_FEATURES = (LIVE_FEATURES + ["gold_diff", "xp_diff", "blue_plates", "red_plates"]
                 + [f"{role}_gold_diff" for role in ROLES])


def other(team: int) -> int:
    return RED if team == BLUE else BLUE


@dataclass
class Event:
    t: float    # seconds since game start
    kind: str   # kill | tower | inhib | plate | dragon | elder | baron | herald | grub
    team: int   # team that gets credit for it
    detail: str = ""  # dragon element ("fire", "hextech", ...) for the graph's markers


class GameState:
    """Running objective totals. Feed it events in time order, read features at any time."""

    def __init__(self):
        self.counts = {BLUE: Counter(), RED: Counter()}
        self.times = {BLUE: defaultdict(list), RED: defaultdict(list)}
        self.drakes: dict[int, list[str | None]] = {BLUE: [], RED: []}  # elements, in the order taken

    def apply(self, ev: Event) -> None:
        self.counts[ev.team][ev.kind] += 1
        if ev.kind in ("baron", "elder", "inhib"):
            self.times[ev.team][ev.kind].append(ev.t)
        if ev.kind == "dragon":
            self.drakes[ev.team].append(DRAGON_ELEMENTS.get(ev.detail))

    def soul(self, team: int) -> str | None:
        """The soul a team has. From the 3rd drake on, every drake is the map's soul element, so
        a team's 4th drake is always its soul's element."""
        return self.drakes[team][3] if len(self.drakes[team]) >= 4 else None

    def _active(self, team: int, kind: str, t: float, window: float) -> int:
        return sum(0 <= t - x < window for x in self.times[team][kind])

    def features(self, t: float) -> dict:
        f = {}
        for side, team in (("blue", BLUE), ("red", RED)):
            c = self.counts[team]
            f[f"{side}_kills"] = c["kill"]
            f[f"{side}_towers"] = c["tower"]
            f[f"{side}_plates"] = c["plate"]
            f[f"{side}_dragons"] = c["dragon"]
            f[f"{side}_soul"] = int(c["dragon"] >= 4)
            f[f"{side}_elders"] = c["elder"]
            f[f"{side}_elder_active"] = int(self._active(team, "elder", t, ELDER_BUFF_S) > 0)
            f[f"{side}_barons"] = c["baron"]
            f[f"{side}_baron_active"] = int(self._active(team, "baron", t, BARON_BUFF_S) > 0)
            f[f"{side}_heralds"] = c["herald"]
            f[f"{side}_grubs"] = c["grub"]
            soul = self.soul(team)
            for el in ELEMENTS:
                f[f"{side}_{el}_soul"] = int(soul == el)
            # enemy inhibitors this side currently has down (they respawn after 5 minutes)
            f[f"{side}_open_inhibs"] = self._active(team, "inhib", t, INHIB_RESPAWN_S)
        f["kill_diff"] = f["blue_kills"] - f["red_kills"]
        f["tower_diff"] = f["blue_towers"] - f["red_towers"]
        f["dragon_diff"] = f["blue_dragons"] - f["red_dragons"]
        return f


def stat_features(players: list[dict]) -> dict:
    """players: dicts with team, role, level, cs and (timeline only) gold, xp."""
    def total(team, key):
        return sum(p[key] for p in players if p["team"] == team)

    f = {"level_diff": total(BLUE, "level") - total(RED, "level"),
         "cs_diff": total(BLUE, "cs") - total(RED, "cs")}
    if all("gold" in p for p in players):
        f["gold_diff"] = total(BLUE, "gold") - total(RED, "gold")
        f["xp_diff"] = total(BLUE, "xp") - total(RED, "xp")
        for role in ROLES:
            gold = {p["team"]: p["gold"] for p in players if p.get("role") == role}
            f[f"{role}_gold_diff"] = gold.get(BLUE, 0) - gold.get(RED, 0)
    return f


def live_cs(cs: int) -> int:
    # The Live Client API only updates creepScore in steps of 10. Rounding the training
    # data the same way keeps the live model's inputs consistent.
    return cs // 10 * 10


# ---------------------------------------------------------------- match-v5 timelines

MONSTERS = {"BARON_NASHOR": "baron", "RIFTHERALD": "herald", "HORDE": "grub"}


def timeline_events(timeline: dict, team_of: dict[int, int]) -> list[Event]:
    events = []
    for frame in timeline["info"]["frames"]:
        for e in frame.get("events", []):
            t, typ = e["timestamp"] / 1000, e["type"]
            if typ == "CHAMPION_KILL":
                # Credit by victim so executions (killerId 0) still count.
                victim = team_of.get(e.get("victimId"))
                if victim:
                    events.append(Event(t, "kill", other(victim)))
            elif typ == "BUILDING_KILL":
                # teamId is the team that LOST the building
                kind = {"TOWER_BUILDING": "tower", "INHIBITOR_BUILDING": "inhib"}.get(e.get("buildingType"))
                if kind and e.get("teamId") in (BLUE, RED):
                    events.append(Event(t, kind, other(e["teamId"])))
            elif typ == "TURRET_PLATE_DESTROYED":
                if e.get("teamId") in (BLUE, RED):
                    events.append(Event(t, "plate", other(e["teamId"])))
            elif typ == "ELITE_MONSTER_KILL":
                team = e.get("killerTeamId")
                if team not in (BLUE, RED):
                    team = team_of.get(e.get("killerId"))
                if e.get("monsterType") == "DRAGON":
                    sub = e.get("monsterSubType") or ""
                    kind = "elder" if sub == "ELDER_DRAGON" else "dragon"
                    detail = sub.removesuffix("_DRAGON").lower()
                else:
                    kind, detail = MONSTERS.get(e.get("monsterType")), ""
                if kind and team:
                    events.append(Event(t, kind, team, detail))
    return sorted(events, key=lambda ev: ev.t)


def participant_maps(match: dict, timeline: dict) -> tuple[dict[int, int], dict[int, str]]:
    """Timeline participant id -> team, and -> role."""
    by_puuid = {p["puuid"]: p for p in match["info"]["participants"]}
    # Map timeline participant ids through puuid rather than assuming 1-5 are blue.
    tl_participants = timeline["info"].get("participants") or [
        {"participantId": p["participantId"], "puuid": p["puuid"]} for p in match["info"]["participants"]]
    team_of, role_of = {}, {}
    for p in tl_participants:
        mp = by_puuid.get(p["puuid"])
        if mp:
            team_of[p["participantId"]] = mp["teamId"]
            role_of[p["participantId"]] = mp.get("teamPosition")
    return team_of, role_of


def _frame_stats(frame: dict, team_of: dict) -> dict[int, dict]:
    return {int(pid): {"level": pf["level"], "cs": pf["minionsKilled"] + pf["jungleMinionsKilled"],
                       "gold": pf["totalGold"], "xp": pf["xp"]}
            for pid, pf in frame["participantFrames"].items() if int(pid) in team_of}


def _players(stats: dict[int, dict], team_of: dict, role_of: dict) -> list[dict]:
    return [{"team": team_of[pid], "role": role_of[pid], "level": s["level"], "cs": live_cs(int(s["cs"])),
             "gold": s["gold"], "xp": s["xp"]} for pid, s in stats.items()]


def frames_from_timeline(match: dict, timeline: dict) -> list[dict]:
    """Training rows: one per one-minute timeline frame."""
    info = match["info"]
    team_of, role_of = participant_maps(match, timeline)
    blue_win = int(next(t["win"] for t in info["teams"] if t["teamId"] == BLUE))
    match_id = match["metadata"]["matchId"]
    events = timeline_events(timeline, team_of)
    state, i, rows = GameState(), 0, []
    for frame in timeline["info"]["frames"]:
        t = frame["timestamp"] / 1000
        while i < len(events) and events[i].t <= t:
            state.apply(events[i])
            i += 1
        if t < 60:
            continue
        players = _players(_frame_stats(frame, team_of), team_of, role_of)
        rows.append({"match_id": match_id, "minute": t / 60, **state.features(t),
                     **stat_features(players), "blue_win": blue_win})
    return rows


def timeline_series(match: dict, timeline: dict, step_s: float = 10) -> tuple[list[dict], list[Event]]:
    """Feature rows every step_s seconds for drawing a finished game's win-probability graph.

    Timeline frames are a minute apart, so player stats are interpolated between them while
    kills and objectives apply at the second they happened.
    """
    team_of, role_of = participant_maps(match, timeline)
    events = timeline_events(timeline, team_of)
    snaps = [(f["timestamp"] / 1000, _frame_stats(f, team_of)) for f in timeline["info"]["frames"]]
    end = snaps[-1][0]
    times = [t for t in range(60, int(end), int(step_s))] + [end]
    state, i, j, rows = GameState(), 0, 0, []
    for t in times:
        while i < len(events) and events[i].t <= t:
            state.apply(events[i])
            i += 1
        while j + 1 < len(snaps) - 1 and snaps[j + 1][0] <= t:
            j += 1
        (t0, s0), (t1, s1) = snaps[j], snaps[min(j + 1, len(snaps) - 1)]
        w = 0.0 if t1 <= t0 else min(1.0, max(0.0, (t - t0) / (t1 - t0)))
        stats = {pid: {k: s0[pid][k] + w * (s1.get(pid, s0[pid])[k] - s0[pid][k]) for k in s0[pid]}
                 for pid in s0}
        rows.append({"minute": t / 60, **state.features(t),
                     **stat_features(_players(stats, team_of, role_of))})
    return rows, events


# ---------------------------------------------------------------- Live Client Data API

LIVE_MONSTERS = {"BaronKill": "baron", "HeraldKill": "herald", "HordeKill": "grub"}


def structure_owner(name: str) -> int | None:
    """The team a tower or inhibitor belongs to, from its live-client name.

    The live client names them like 'Turret_TOrder_L2_P3_1509986696_0' and
    'Inhib_TChaos_L1_P1_1931666598_0' (checked in a real ranked game): Order is blue, Chaos is
    red. Older clients used 'Turret_T1_L_03_A' / 'Barracks_T2_R1' (T1 blue, T2 red).
    """
    if "_TOrder_" in name or "_T1_" in name or name.startswith("Barracks_T1"):
        return BLUE
    if "_TChaos_" in name or "_T2_" in name or name.startswith("Barracks_T2"):
        return RED
    return None


def live_team(p: dict) -> int:
    return BLUE if p["team"] == "ORDER" else RED


def live_events(data: dict) -> list[Event]:
    """Kills and objectives so far, from the allgamedata JSON."""
    team_of_name = {}
    for p in data["allPlayers"]:
        for key in ("summonerName", "riotId", "riotIdGameName"):
            if p.get(key):
                team_of_name[p[key]] = live_team(p)

    events = []
    for e in data.get("events", {}).get("Events", []):
        name, et = e.get("EventName"), e.get("EventTime", 0)
        if name == "ChampionKill":
            victim = team_of_name.get(e.get("VictimName"))
            if victim:
                events.append(Event(et, "kill", other(victim)))
        elif name in ("TurretKilled", "InhibKilled"):
            owner = structure_owner(e.get(name, ""))
            if owner:
                events.append(Event(et, "tower" if name == "TurretKilled" else "inhib", other(owner)))
        elif name == "DragonKill" or name in LIVE_MONSTERS:
            team = team_of_name.get(e.get("KillerName"))
            if name == "DragonKill":
                kind = "elder" if e.get("DragonType") == "Elder" else "dragon"
                detail = str(e.get("DragonType", "")).lower()
            else:
                kind, detail = LIVE_MONSTERS[name], ""
            if team:
                events.append(Event(et, kind, team, detail))
    return sorted(events, key=lambda ev: ev.t)


def live_row(data: dict) -> dict:
    """allgamedata JSON from https://127.0.0.1:2999/liveclientdata/allgamedata -> one feature row."""
    t = data["gameData"]["gameTime"]
    state = GameState()
    for ev in live_events(data):
        state.apply(ev)
    players = [{"team": live_team(p), "role": p.get("position") or None, "level": p["level"],
                "cs": live_cs(p["scores"]["creepScore"])} for p in data["allPlayers"]]
    return {"minute": t / 60, **state.features(t), **stat_features(players)}
