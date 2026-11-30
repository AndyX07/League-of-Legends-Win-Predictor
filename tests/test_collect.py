import pytest

from lolpred import collect
from lolpred.collect import collect_match_ids
from lolpred.config import get_paths
from lolpred.storage import load_json_gz, save_json_gz

PLAYERS = [f"p{i:03d}" for i in range(120)]


class FakeClient:
    """Stands in for RiotClient: 3 match ids per player (one shared by everyone); can crash."""

    def __init__(self, crash_after: int | None = None, on_call=None):
        self.calls: list[tuple[str, int]] = []
        self.crash_after, self.on_call = crash_after, on_call

    def match_ids(self, puuid, count, start_time):
        if self.crash_after is not None and len(self.calls) >= self.crash_after:
            raise RuntimeError("Riot API: 401, key expired")
        self.calls.append((puuid, start_time))
        if self.on_call:
            self.on_call(len(self.calls))
        return [f"NA1_{puuid}_1", f"NA1_{puuid}_2", "NA1_shared"]

    def match(self, match_id):  # used by main(); returning nothing skips the download
        return None


def test_listing_saves_progress_every_50_players(tmp_path):
    path, seen = tmp_path / "progress.json.gz", {}

    def peek(n):  # what's on disk partway through, as a hard crash would find it
        if n in (49, 60, 110):
            seen[n] = len(load_json_gz(path)["done"]) if path.exists() else 0

    collect_match_ids(FakeClient(on_call=peek), PLAYERS, 20, 30, path)
    assert seen == {49: 0, 60: 50, 110: 100}


def test_resumes_after_a_crash_without_redoing_players(tmp_path):
    path = tmp_path / "progress.json.gz"
    with pytest.raises(RuntimeError):
        collect_match_ids(FakeClient(crash_after=73), PLAYERS, 20, 30, path)
    saved = load_json_gz(path)
    assert len(saved["done"]) == 73  # saved on the error too, not just at the last multiple of 50

    resumed = FakeClient()
    ids = collect_match_ids(resumed, PLAYERS, 20, 30, path)
    assert len(resumed.calls) == 47 and not {p for p, _ in resumed.calls} & set(saved["done"])
    assert {t for _, t in resumed.calls} == {saved["start_time"]}  # same 30-day window as the first run
    uninterrupted = collect_match_ids(FakeClient(), PLAYERS, 20, 30, tmp_path / "other.json.gz")
    assert ids == uninterrupted and len(ids) == 2 * len(PLAYERS) + 1


def test_ignores_progress_from_a_different_player_list(tmp_path):
    path = tmp_path / "progress.json.gz"
    with pytest.raises(RuntimeError):
        collect_match_ids(FakeClient(crash_after=10), PLAYERS, 20, 30, path)
    new_players = [f"q{i}" for i in range(5)]
    client = FakeClient()
    ids = collect_match_ids(client, new_players, 20, 30, path)
    assert len(client.calls) == 5 and not any(i.startswith("NA1_p") for i in ids)


def test_main_resumes_then_replaces_progress_with_the_finished_list(tmp_path, monkeypatch):
    paths = get_paths(tmp_path)
    save_json_gz(paths.raw / "seeds.json.gz", {p: {"tier": "GOLD", "rank": "I", "lp": 0} for p in PLAYERS})
    progress = paths.raw / "match_ids.partial.json.gz"

    monkeypatch.setattr(collect, "RiotClient", lambda: FakeClient(crash_after=60))
    with pytest.raises(RuntimeError):
        collect.main(["--root", str(tmp_path)])
    assert progress.exists() and not (paths.raw / "match_ids.json.gz").exists()

    resumed = FakeClient()
    monkeypatch.setattr(collect, "RiotClient", lambda: resumed)
    collect.main(["--root", str(tmp_path)])
    assert len(resumed.calls) == 60
    assert len(load_json_gz(paths.raw / "match_ids.json.gz")) == 2 * len(PLAYERS) + 1
    assert not progress.exists()
