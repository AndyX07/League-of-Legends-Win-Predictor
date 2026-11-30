"""The games the replay picker lists: your downloaded dataset, or any player's recent games."""
import threading

import numpy as np
import pandas as pd

from . import config
from .config import ROLES
from .ddragon import ICON_URL, champion_meta
from .graph import GameStore, NotAvailable, find_account, side

SORT_COLUMNS = {"newest": "game_creation", "comeback": "comeback_gold", "longest": "duration_s"}


class Catalog:
    def __init__(self, paths: config.Paths, store: GameStore):
        self.paths, self.store = paths, store
        self._dataset: pd.DataFrame | None = None
        self._meta: dict | None = None
        self._lock = threading.Lock()

    # ---- champions

    def _champion_meta(self) -> dict:
        with self._lock:
            if self._meta is None:
                try:
                    self._meta = champion_meta(self.paths)
                except Exception:  # offline: names fall back to numeric ids
                    self._meta = {}
            return self._meta

    def champion(self, champ_id) -> dict:
        meta = self._champion_meta()
        c = meta.get("champions", {}).get(str(champ_id))
        if not c:
            return {"id": int(champ_id), "name": f"Champion {champ_id}", "icon": None}
        return {"id": int(champ_id), "name": c["name"], "icon": ICON_URL.format(version=meta["version"], id=c["id"])}

    def champion_ids_matching(self, text: str) -> set[int]:
        text = text.strip().lower()
        return {int(key) for key, c in self._champion_meta().get("champions", {}).items()
                if text in c["name"].lower() or text in c["id"].lower()}

    # ---- your dataset

    def dataset(self) -> pd.DataFrame:
        """Every parsed game, plus whether the models trained on it and its biggest comeback."""
        with self._lock:
            if self._dataset is None:
                if not self.paths.matches.exists():
                    raise NotAvailable("No dataset yet. Run python -m lolpred.collect and lolpred.parse first.")
                m = pd.read_parquet(self.paths.matches)
                m["in_training"] = ~m["match_id"].map(config.is_test_match)
                m["comeback_gold"] = np.nan
                if self.paths.frames.exists():
                    f = pd.read_parquet(self.paths.frames, columns=["match_id", "gold_diff", "blue_win"])
                    # how far behind in gold the eventual winner ever was
                    deficit = pd.Series(np.where(f["blue_win"] == 1, -f["gold_diff"], f["gold_diff"]),
                                        index=f["match_id"]).groupby(level=0).max().clip(lower=0)
                    m["comeback_gold"] = m["match_id"].map(deficit)
                self._dataset = m
            return self._dataset

    def dataset_games(self, split: str = "test", sort: str = "newest", champion: str | None = None,
                      limit: int = 30, offset: int = 0) -> tuple[int, list[dict]]:
        d = self.dataset()
        if split == "test":
            d = d[~d["in_training"]]
        if champion:
            ids = self.champion_ids_matching(champion)
            cols = [f"{s}_{r}_champ" for s in ("blue", "red") for r in ROLES]
            d = d[d[cols].isin(ids).any(axis=1)]
        d = d.sort_values(SORT_COLUMNS[sort], ascending=False, na_position="last")
        page = d.iloc[offset:offset + limit]
        return len(d), [self._summary_from_row(r) for r in page.to_dict("records")]

    def _summary_from_row(self, r: dict) -> dict:
        return {"match_id": r["match_id"], "played_at": int(r["game_creation"]),
                "duration_s": int(r["duration_s"]), "patch": r["patch"],
                "winner": "blue" if r["blue_win"] else "red",
                "blue": [self.champion(r[f"blue_{role}_champ"]) for role in ROLES],
                "red": [self.champion(r[f"red_{role}_champ"]) for role in ROLES],
                "in_dataset": True, "in_training": bool(r["in_training"]),
                "comeback_gold": None if pd.isna(r["comeback_gold"]) else int(r["comeback_gold"]),
                "you": None}

    # ---- any player, via the Riot API

    def player_games(self, riot_id: str, count: int = 10) -> dict:
        client = self.store.client
        if client is None:
            raise NotAvailable("Looking up players needs RIOT_API_KEY in .env.")
        account = find_account(client, riot_id)
        ids = client.match_ids(account["puuid"], count=count)
        games = [self._summary_from_match(self.store.match(mid), account["puuid"]) for mid in ids]
        return {"riot_id": riot_id, "puuid": account["puuid"], "games": games}

    def _summary_from_match(self, match: dict, puuid: str | None = None) -> dict:
        info, mid = match["info"], match["metadata"]["matchId"]
        order = {r: i for i, r in enumerate(ROLES)}
        teams: dict[str, list] = {"blue": [], "red": []}
        for p in sorted(info["participants"], key=lambda p: order.get(p.get("teamPosition"), len(ROLES))):
            teams[side(p["teamId"])].append(self.champion(p["championId"]))
        me = next((p for p in info["participants"] if p["puuid"] == puuid), None)
        in_dataset = self.store.in_dataset(mid)
        return {"match_id": mid, "played_at": int(info["gameCreation"]), "duration_s": int(info["gameDuration"]),
                "patch": ".".join(info["gameVersion"].split(".")[:2]),
                "winner": side(next(t["teamId"] for t in info["teams"] if t["win"])),
                "blue": teams["blue"], "red": teams["red"],
                "in_dataset": in_dataset, "in_training": in_dataset and not config.is_test_match(mid),
                "comeback_gold": None,
                "you": me and {"side": side(me["teamId"]), "champion": self.champion(me["championId"]),
                               "win": bool(me["win"])}}
