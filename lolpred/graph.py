"""The win-probability graph's data: a live game, a replayed one, and switching between them.

OverlayController owns one GraphState and at most one worker thread (the live poller or an
animated replay). The web server reads the state and asks the controller to switch modes.
"""
import math
import threading
import time

import joblib
import numpy as np
import pandas as pd

from . import config
from .config import BLUE
from .ddragon import champion_ids
from .draft_features import neutral_player_history
from .ingame_features import Event, live_events, live_row, timeline_series
from .live import draft_probability, fetch_live, my_team
from .parse import match_row
from .riot_api import RiotClient
from .storage import load_json_gz

MARKER_KINDS = {"dragon", "elder", "baron", "herald", "grub", "tower", "inhib"}


class NotAvailable(Exception):
    """A game or player that can't be loaded; the message is shown to the user."""


def side(team: int | None) -> str | None:
    return None if team is None else ("blue" if team == BLUE else "red")


def marker_events(events: list[Event]) -> list[dict]:
    return [{"t": round(e.t, 1), "kind": e.kind, "team": side(e.team), "detail": e.detail}
            for e in events if e.kind in MARKER_KINDS]


def predict(bundle: dict, rows: list[dict], p_draft: float) -> np.ndarray:
    X = pd.DataFrame(rows)
    X["p_draft"] = p_draft
    return bundle["model"].predict_proba(X.reindex(columns=bundle["features"]))[:, 1]


def finite(x: float | None) -> float | None:
    return None if x is None or math.isnan(x) else float(x)


DEFAULT_REPLAY_SPEED = 30


def now_ms() -> float:
    # Wall-clock time, so pages can work out the replay position themselves. Every view
    # (browser, window, OBS) runs on this computer, so they all share this clock.
    return time.time() * 1000


class GraphState:
    """What the page shows. Written by the live thread and by replay controls, read by the server.

    A replay has the whole game's points plus a playback record: where playback was
    (`position`, in game seconds) at `anchor_ms`, whether it's playing, and how fast. The
    current position is then position + seconds since anchor_ms × speed, so pages can
    animate smoothly on their own and every view stays in sync without the server ticking.
    """

    def __init__(self):
        self.lock = threading.Lock()
        self.reset("waiting", mode="live")

    def reset(self, status: str, **meta) -> None:
        with self.lock:
            self.status, self.meta = status, meta
            self.points, self.events, self.clock = [], [], 0.0
            self.playback: dict | None = None

    def _position(self, at_ms: float) -> float:
        pb = self.playback
        pos = pb["position"] + (at_ms - pb["anchor_ms"]) / 1000 * pb["speed"] if pb["playing"] else pb["position"]
        return min(max(pos, 0.0), pb["duration"])

    def start_playback(self, duration: float, speed: float | None) -> None:
        """Play from the start at `speed`x, or (no speed) show the whole game, paused at the end."""
        with self.lock:
            self.playback = {"playing": bool(speed), "speed": speed or DEFAULT_REPLAY_SPEED,
                             "position": 0.0 if speed else duration, "anchor_ms": now_ms(),
                             "duration": duration}

    def control_playback(self, play: bool | None = None, speed: float | None = None,
                         seek: float | None = None) -> None:
        """Pause/play, change speed or jump, continuing from wherever playback is right now."""
        with self.lock:
            if self.playback is None:
                raise NotAvailable("No replay is showing. Pick a game first.")
            pb, now = self.playback, now_ms()
            pos = self._position(now)
            if seek is not None:
                pos = min(max(seek, 0.0), pb["duration"])
            if play is not None:
                if play and pos >= pb["duration"]:
                    pos = 0.0  # pressing play at the end starts over, like a video player
                pb["playing"] = play
            if speed is not None:
                pb["speed"] = speed
            pb["position"], pb["anchor_ms"] = pos, now

    def set(self, **fields) -> None:
        with self.lock:
            for k, v in fields.items():
                setattr(self, k, v)

    def add_point(self, t: float, p: float) -> None:
        with self.lock:
            if not self.points or t > self.points[-1][0]:
                self.points.append((round(t, 1), round(p, 4)))
            self.clock = t

    def snapshot(self) -> dict:
        with self.lock:
            snap = {**self.meta, "status": self.status, "clock": self.clock,
                    "points": list(self.points), "events": list(self.events), "playback": None}
            if self.playback:
                pb, now = self.playback, now_ms()
                pos = self._position(now)
                if pb["playing"] and pos >= pb["duration"]:  # reached the end: stop there
                    pb.update(playing=False, position=pb["duration"], anchor_ms=now)
                snap.update(playback=dict(pb), clock=pos,
                            status="ended" if pos >= pb["duration"] else "replay")
            return snap


class Models:
    """Trained models and out-of-fold draft predictions, loaded once on first use."""

    def __init__(self, paths: config.Paths):
        self.paths = paths
        self._cache: dict = {}
        self._lock = threading.Lock()

    def _load(self, key, loader):
        with self._lock:
            if key not in self._cache:
                self._cache[key] = loader()
            return self._cache[key]

    def get(self, name: str) -> dict | None:
        path = self.paths.models / f"{name}.joblib"
        return self._load(name, lambda: joblib.load(path) if path.exists() else None)

    def draft_preds(self) -> dict[str, float]:
        path = self.paths.draft_preds
        return self._load("draft_preds", lambda: (
            dict(pd.read_parquet(path).itertuples(index=False)) if path.exists() else {}))


class GameStore:
    """Matches and timelines: from the downloaded dataset, else from the Riot API (kept in memory)."""

    def __init__(self, paths: config.Paths, client: RiotClient | None, keep: int = 200):
        self.paths, self.client, self.keep = paths, client, keep
        self._cache: dict[tuple[str, str], dict] = {}
        self._lock = threading.Lock()

    def in_dataset(self, match_id: str) -> bool:
        return (self.paths.matches_raw / f"{match_id}.json.gz").exists()

    def _get(self, kind: str, match_id: str) -> dict:
        folder = self.paths.matches_raw if kind == "match" else self.paths.timelines_raw
        path = folder / f"{match_id}.json.gz"
        if path.exists():
            return load_json_gz(path)
        with self._lock:
            if (kind, match_id) in self._cache:
                return self._cache[(kind, match_id)]
        if self.client is None:
            raise NotAvailable(f"{match_id} isn't in your dataset, and downloading it needs RIOT_API_KEY in .env.")
        data = self.client.match(match_id) if kind == "match" else self.client.timeline(match_id)
        if data is None:
            raise NotAvailable(f"Riot has no {kind} for {match_id}.")
        with self._lock:
            if len(self._cache) >= self.keep:
                self._cache.pop(next(iter(self._cache)))  # drop the oldest
            self._cache[(kind, match_id)] = data
        return data

    def match(self, match_id: str) -> dict:
        return self._get("match", match_id)

    def timeline(self, match_id: str) -> dict:
        return self._get("timeline", match_id)


# ---------------------------------------------------------------- live

class LiveTracker:
    """Turns successive Live Client API responses into graph points."""

    def __init__(self, state: GraphState, models: Models, paths: config.Paths, client: RiotClient | None = None):
        self.state, self.client = state, client
        self.ingame = models.get("ingame_live")
        if self.ingame is None:
            raise NotAvailable("No live model yet. Run python -m lolpred.train_ingame first.")
        self.draft = models.get("draft")
        self.champ_ids = champion_ids(paths) if self.draft else {}
        self.game_key, self.p_draft = None, math.nan

    def update(self, data: dict | None) -> None:
        if not data or not data.get("allPlayers"):
            if self.state.status == "live":
                self.state.set(status="ended")  # keep the finished game on screen
            return
        key = tuple(sorted((p["team"], p.get("championName", "")) for p in data["allPlayers"]))
        if key != self.game_key:  # new game
            self.game_key = key
            self.p_draft = (draft_probability(self.draft, data, self.champ_ids, self.client)
                            if self.draft else math.nan)
            self.state.reset("live", mode="live", label="Live game", my_team=side(my_team(data)),
                             p_draft=finite(self.p_draft))
            if not math.isnan(self.p_draft):
                self.state.add_point(0.0, self.p_draft)
        p = float(predict(self.ingame, [live_row(data)], self.p_draft)[0])
        self.state.add_point(data["gameData"]["gameTime"], p)
        self.state.set(status="live", events=marker_events(live_events(data)))


def live_loop(tracker: LiveTracker, interval: float, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            tracker.update(fetch_live())
        except Exception as exc:  # keep the overlay alive through odd responses
            print(f"live update failed: {exc!r}")
        stop.wait(interval)


# ---------------------------------------------------------------- replay

def replay_draft(models: Models, match: dict) -> float:
    """The out-of-fold draft prediction if this game is in the dataset, otherwise a fresh one."""
    mid = match["metadata"]["matchId"]
    if mid in models.draft_preds():
        return float(models.draft_preds()[mid])
    row, bundle = match_row(match), models.get("draft")
    if row is None or bundle is None:
        return math.nan
    model = bundle["model"]
    dense = neutral_player_history(1).reindex(columns=model.dense_cols)
    return float(model.predict(pd.DataFrame([row]), dense)[0])


def replay_graph(models: Models, match: dict, timeline: dict,
                 step_s: float = 10) -> tuple[list, list[dict], float]:
    """Graph points for a finished game. Uses the full model, since the timeline has gold."""
    bundle = models.get("ingame_full")
    if bundle is None:
        raise NotAvailable("No in-game model yet. Run python -m lolpred.train_ingame first.")
    rows, events = timeline_series(match, timeline, step_s)
    p_draft = replay_draft(models, match)
    probs = predict(bundle, rows, p_draft)
    points = [] if math.isnan(p_draft) else [(0.0, round(p_draft, 4))]
    points += [(round(r["minute"] * 60, 1), round(float(p), 4)) for r, p in zip(rows, probs)]
    # The model can't see the nexus fall, so a base race can end a game it still calls for the
    # other side. The result is known, so finish at 100% for the winner, like a broadcast graph.
    blue_won = next(t["win"] for t in match["info"]["teams"] if t["teamId"] == BLUE)
    points.append((points[-1][0] + 1, 1.0 if blue_won else 0.0))
    return points, marker_events(events), p_draft


def latest_game_of(client: RiotClient, riot_id: str) -> tuple[str, str]:
    """A player's most recent ranked solo game: (match id, their puuid)."""
    account = find_account(client, riot_id)
    ids = client.match_ids(account["puuid"], count=1)
    if not ids:
        raise NotAvailable(f"{riot_id} has no recent ranked solo games.")
    return ids[0], account["puuid"]


def find_account(client: RiotClient, riot_id: str) -> dict:
    name, _, tag = riot_id.partition("#")
    if not name or not tag:
        raise NotAvailable('Use the full Riot ID, like "Name#NA1".')
    account = client.account_by_riot_id(name, tag)
    if not account:
        raise NotAvailable(f"No account found for {riot_id}.")
    return account


# ---------------------------------------------------------------- switching modes

class OverlayController:
    def __init__(self, paths: config.Paths, store: GameStore, models: Models | None = None,
                 live_interval: float = 3):
        self.paths, self.store = paths, store
        self.models = models or Models(paths)
        self.live_interval = live_interval
        self.state = GraphState()
        self._worker: tuple[threading.Thread, threading.Event] | None = None
        self._lock = threading.Lock()

    def _stop_worker(self) -> None:
        if self._worker:
            thread, stop = self._worker
            stop.set()
            thread.join(timeout=5)
            self._worker = None

    def _start_worker(self, target, *args) -> None:
        stop = threading.Event()
        thread = threading.Thread(target=target, args=(*args, stop), daemon=True)
        self._worker = (thread, stop)
        thread.start()

    def start_live(self) -> None:
        """Follow the game running on this computer (waits until one starts)."""
        with self._lock:
            self._stop_worker()
            tracker = LiveTracker(self.state, self.models, self.paths, self.store.client)
            self.state.reset("waiting", mode="live", label="Live game")
            self._start_worker(live_loop, tracker, self.live_interval)

    def start_replay(self, match_id: str, speed: float | None = None, puuid: str | None = None) -> None:
        """Show a finished game: playing from the start at `speed`x, or (no speed) all at once."""
        match, timeline = self.store.match(match_id), self.store.timeline(match_id)
        points, events, p_draft = replay_graph(self.models, match, timeline)
        info = match["info"]
        team = next((p["teamId"] for p in info["participants"] if p["puuid"] == puuid), None)
        meta = {"mode": "replay", "match_id": match_id, "label": f"Replay {match_id}",
                "my_team": side(team), "p_draft": finite(p_draft),
                "winner": side(next(t["teamId"] for t in info["teams"] if t["win"]))}
        with self._lock:
            self._stop_worker()
            self.state.reset("replay", **meta)
            self.state.set(points=points, events=events)
            self.state.start_playback(points[-1][0], speed)

    def control_playback(self, play: bool | None = None, speed: float | None = None,
                         seek: float | None = None) -> None:
        self.state.control_playback(play, speed, seek)

    def stop(self) -> None:
        with self._lock:
            self._stop_worker()
