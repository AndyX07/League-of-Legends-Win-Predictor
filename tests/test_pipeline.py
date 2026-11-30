import http.client
import json
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import joblib
import pandas as pd
import pytest
import uvicorn
from fastapi.testclient import TestClient

from lolpred import learning_curve, live, parse, train_ingame
from lolpred.catalog import Catalog
from lolpred.config import BLUE, RED, get_paths
from lolpred.draft_features import smoothed
from lolpred.graph import GameStore, GraphState, LiveTracker, Models, OverlayController, replay_graph
from lolpred.ingame_features import (ELEMENTS, FULL_FEATURES, Event, GameState, frames_from_timeline,
                                     live_row, structure_owner, timeline_series)
from lolpred.server import WEB_DIST, create_app, openapi_schema
from tests.fake_data import fake_live_game, write_fake_dataset

PROJECT = Path(__file__).resolve().parent.parent


def test_game_state_buffs_and_soul():
    s = GameState()
    for t in (300, 600, 900, 1200):
        s.apply(Event(t, "dragon", BLUE))
    s.apply(Event(1500, "baron", RED))
    s.apply(Event(1550, "inhib", RED))
    f = s.features(1600)
    assert f["blue_soul"] == 1 and f["red_soul"] == 0
    assert f["red_baron_active"] == 1 and f["red_open_inhibs"] == 1
    later = s.features(1500 + 180)
    assert later["red_baron_active"] == 0 and later["red_open_inhibs"] == 1
    assert s.features(1550 + 300)["red_open_inhibs"] == 0


def test_soul_type_is_the_element_of_the_teams_fourth_drake():
    s = GameState()
    for t, element in [(300, "fire"), (600, "water"), (900, "earth"), (1100, "earth")]:
        s.apply(Event(t, "dragon", BLUE, element))
    s.apply(Event(1000, "dragon", RED, "earth"))
    s.apply(Event(1500, "elder", BLUE, "elder"))  # elder doesn't count toward soul
    f = s.features(1600)
    assert f["blue_soul"] == 1 and f["blue_mountain_soul"] == 1
    assert sum(f[f"blue_{el}_soul"] for el in ELEMENTS) == 1
    assert f["red_soul"] == 0 and sum(f[f"red_{el}_soul"] for el in ELEMENTS) == 0
    # the live client may name drakes either way ("Earth" or "Mountain")
    live = GameState()
    for name in ("Fire", "Ocean", "Mountain", "Mountain"):
        live.apply(Event(0, "dragon", RED, name.lower()))
    assert live.features(1)["red_mountain_soul"] == 1


def test_structure_owner():
    # names from a real ranked game's Live Client data
    assert structure_owner("Turret_TOrder_L2_P3_1509986696_0") == BLUE
    assert structure_owner("Turret_TChaos_L1_P3_2254202041_0") == RED
    assert structure_owner("Inhib_TChaos_L1_P1_1931666598_0") == RED
    assert structure_owner("Inhib_TOrder_L1_P1_2786523670_0") == BLUE
    # older clients' naming
    assert structure_owner("Turret_T1_L_03_A") == BLUE
    assert structure_owner("Turret_T2_C_05_A") == RED
    assert structure_owner("Barracks_T2_R1") == RED
    assert structure_owner("SRU_Dragon_Fire") is None


def test_smoothing_pulls_small_samples_to_prior():
    assert smoothed(1, 1, 0.5, 50) == pytest.approx(0.5098, abs=1e-3)


def test_live_row_credits_events():
    row = live_row(fake_live_game())
    assert row["blue_kills"] == 1 and row["blue_dragons"] == 1 and row["blue_towers"] == 1
    assert row["blue_open_inhibs"] == 1  # credited to blue even though a minion took it
    assert row["level_diff"] == 5 and row["cs_diff"] == 0


def test_timeline_series_matches_frames_on_the_minute(tmp_path):
    write_fake_dataset(tmp_path, n_matches=3)
    paths = get_paths(tmp_path)
    store = GameStore(paths, client=None)
    mid = next(paths.matches_raw.glob("*.json.gz")).name.removesuffix(".json.gz")
    match, timeline = store.match(mid), store.timeline(mid)
    rows, events = timeline_series(match, timeline, step_s=10)
    frames = {round(r["minute"] * 60): r for r in frames_from_timeline(match, timeline)}
    assert set(FULL_FEATURES) <= set(rows[0])
    for r in rows:  # at whole minutes the interpolated series equals the training rows
        t = round(r["minute"] * 60)
        if t in frames and t % 60 == 0:
            assert all(r[k] == pytest.approx(frames[t][k]) for k in FULL_FEATURES)
    assert all(e.detail for e in events if e.kind == "dragon")


def test_api_schema_matches_the_ui_types():
    """overlay-ui/openapi.json (from which the TypeScript types are generated) must be current."""
    saved = json.loads((PROJECT / "overlay-ui" / "openapi.json").read_text(encoding="utf-8"))
    assert saved == json.loads(json.dumps(openapi_schema())), (
        "API changed: run `python -m lolpred.overlay --dump-openapi overlay-ui/openapi.json`, "
        "then `npm run gen:api` in overlay-ui")


def test_full_pipeline(tmp_path, capsys):
    write_fake_dataset(tmp_path)
    root = ["--root", str(tmp_path)]
    parse.main(root + ["--workers", "2"])
    # Train the draft model the way a user does (python -m), so the saved model must load from
    # other modules too; a class pickled from __main__ wouldn't.
    subprocess.run([sys.executable, "-m", "lolpred.train_draft", *root], check=True, capture_output=True)
    train_ingame.main(root)

    paths = get_paths(tmp_path)
    frames = pd.read_parquet(paths.frames)
    model = joblib.load(paths.models / "ingame_full.joblib")
    assert len(frames) > 1000 and "p_draft" in model["features"]

    learning_curve.main(root)
    assert (paths.reports / "learning_curve.png").exists()

    # graph: replay of a finished game, every 10 s, with objective markers
    models, store = Models(paths), GameStore(paths, client=None)
    mid = frames["match_id"].iloc[0]
    match = store.match(mid)
    points, events, p_draft = replay_graph(models, match, store.timeline(mid))
    assert points[0] == (0.0, round(p_draft, 4)) and len(points) > 100
    assert points[-1][1] == (1.0 if match["info"]["teams"][0]["win"] else 0.0)  # ends on the result
    assert all(0 <= p <= 1 for _, p in points) and {"dragon", "grub"} <= {e["kind"] for e in events}

    # graph: live tracker fed one Live Client API response
    state = GraphState()
    LiveTracker(state, models, paths).update(fake_live_game())
    snap = state.snapshot()
    assert snap["status"] == "live" and snap["my_team"] == "blue"
    assert [t for t, _ in snap["points"]] == [0.0, 900.5]
    assert {e["kind"] for e in snap["events"]} == {"dragon", "tower", "inhib"}

    check_api(paths, models, store, mid)

    live_file = tmp_path / "live.json"
    live_file.write_text(json.dumps(fake_live_game()), encoding="utf-8")
    live.main(root + ["--from-file", str(live_file)])
    out = capsys.readouterr().out
    assert "Draft prediction" in out and "[15:00] BLUE" in out


def check_api(paths, models, store, mid):
    controller = OverlayController(paths, store, models)
    api = TestClient(create_app(controller, Catalog(paths, store)))
    try:
        state = api.get("/api/state").json()
        assert state["mode"] == "live" and state["status"] == "waiting"

        games = api.get("/api/games", params={"split": "all", "sort": "comeback", "limit": 200}).json()
        assert games["total"] == len(pd.read_parquet(paths.matches))
        comebacks = [g["comeback_gold"] for g in games["games"]]
        assert comebacks == sorted(comebacks, reverse=True)
        assert games["games"][0]["blue"][0]["name"].startswith("Champ")
        test_only = api.get("/api/games").json()
        assert 0 < test_only["total"] < games["total"] and not any(g["in_training"] for g in test_only["games"])
        jinx = api.get("/api/games", params={"split": "all", "champion": "champ7", "limit": 200}).json()
        assert jinx["total"] > 0 and all(any(c["id"] == 7 for c in g["blue"] + g["red"]) for g in jinx["games"])

        # without a speed: the whole game, paused at the end
        shown = api.post("/api/replay", json={"match_id": mid}).json()
        assert shown["mode"] == "replay" and shown["status"] == "ended" and shown["match_id"] == mid
        duration = shown["playback"]["duration"]
        assert shown["playback"]["playing"] is False and shown["clock"] == duration == shown["points"][-1][0]

        # with a speed: plays from the start; pause, seek, change speed, play past the end
        playing = api.post("/api/replay", json={"match_id": mid, "speed": 60}).json()
        assert playing["status"] == "replay" and playing["playback"]["playing"] and playing["clock"] < 5
        assert playing["points"] == shown["points"]  # the whole game; pages only draw up to the position
        time.sleep(0.5)
        assert 20 < api.get("/api/state").json()["clock"] < 60  # about 30 s of game in 0.5 s at 60x

        paused = api.post("/api/playback", json={"play": False}).json()
        time.sleep(0.3)
        assert api.get("/api/state").json()["clock"] == paused["clock"]
        assert api.post("/api/playback", json={"seek": 600}).json()["clock"] == 600
        faster = api.post("/api/playback", json={"play": True, "speed": 120}).json()
        assert faster["playback"]["speed"] == 120 and faster["playback"]["playing"]
        assert api.post("/api/playback", json={"seek": duration - 1}).json()["status"] == "replay"
        time.sleep(0.2)
        ended = api.get("/api/state").json()
        assert ended["status"] == "ended" and not ended["playback"]["playing"] and ended["clock"] == duration
        assert api.post("/api/playback", json={"play": True}).json()["clock"] < 5  # play at the end restarts
        assert api.post("/api/playback", json={"speed": 0}).status_code == 422

        assert api.post("/api/live").json()["mode"] == "live"
        assert api.get("/api/state").json()["playback"] is None
        not_replay = api.post("/api/playback", json={"play": True})
        assert not_replay.status_code == 404 and "No replay" in not_replay.json()["detail"]
        missing = api.post("/api/replay", json={"match_id": "NA1_1"})
        assert missing.status_code == 404 and "RIOT_API_KEY" in missing.json()["detail"]
        assert api.post("/api/replay", json={"match_id": "../etc"}).status_code == 422
        no_key = api.get("/api/player-games", params={"riot_id": "Someone#NA1"})
        assert no_key.status_code == 404 and "RIOT_API_KEY" in no_key.json()["detail"]
    finally:
        controller.stop()


def test_server_serves_built_react_app_and_nothing_else():
    if not (WEB_DIST / "index.html").exists():
        pytest.skip("overlay UI not built (cd overlay-ui && npm run build)")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(None, None), host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    try:
        def get(path):  # raw request, so "../" isn't normalised away before it reaches the server
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", path)
            res = conn.getresponse()
            return res.status, res.getheader("content-type") or "", res.read().decode(errors="replace"), \
                res.getheader("cache-control") or ""

        # every file must be re-checked on load, or a new build won't show up after a refresh
        status, _, index, cache = get("/")
        assert status == 200 and '<div id="root">' in index and cache == "no-cache"
        for asset in re.findall(r'(assets/[^"]+\.(?:js|css))', index):
            status, ctype, _, cache = get("/" + asset)
            assert status == 200 and ctype.startswith(("text/javascript", "application/javascript", "text/css"))
            assert cache == "no-cache"
        assert get("/../../overlay.py")[0] == 404
        assert get("/assets/../../overlay.py")[0] == 404
    finally:
        server.should_exit = True
