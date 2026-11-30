"""Draft features: who picked what, and who is playing it.

Groups of features (all from blue's point of view, so positive = good for blue):
  picks              onehot()              +1/-1 per (role, champion). Logistic regression
                                           learns each champion's strength in each role from these.
  player history     {role}_player_*       games and win rate on that champion before this match
  rank / mastery     {role}_rank_diff,     needs `collect --enrich-players`
                     {role}_mastery_diff

Champion win-rate, lane-counter and synergy features were tried and dropped: on 24.5k real
games, counters and synergy were noise (synergy was slightly anti-predictive) and made the
model overfit.
"""
from collections import defaultdict

import numpy as np
import pandas as pd
from scipy import sparse

from .config import ROLES

SIDES = ("blue", "red")


def smoothed(wins: float, games: float, prior: float, k: float) -> float:
    """Bayesian average: a player with few games stays near the prior."""
    return (wins + k * prior) / (games + k)


def player_history_features(matches: pd.DataFrame, k: float = 10) -> pd.DataFrame:
    """Each player's record before this match, using only games earlier in the dataset.

    Only past games are used, so nothing leaks from the match being predicted. A player with
    no history gets games=0 and win rate 0.5, which is also what live prediction sees.
    """
    order = matches.sort_values("game_creation").index
    overall = defaultdict(lambda: [0, 0])
    on_champ = defaultdict(lambda: [0, 0])
    rows = {}
    for idx, m in zip(order, matches.loc[order].to_dict("records")):
        feats, wrs = {}, {"blue": [], "red": []}
        per_side = {}
        for side in SIDES:
            for r in ROLES:
                puuid, champ = m[f"{side}_{r}_puuid"], m[f"{side}_{r}_champ"]
                cw, cg = on_champ[(puuid, champ)]
                ow, og = overall[puuid]
                per_side[(side, r)] = (np.log1p(cg), smoothed(cw, cg, 0.5, k))
                wrs[side].append(smoothed(ow, og, 0.5, k))
        for r in ROLES:
            (gb, wb), (gr, wr) = per_side[("blue", r)], per_side[("red", r)]
            feats[f"{r}_player_champ_games_diff"] = gb - gr
            feats[f"{r}_player_champ_wr_diff"] = wb - wr
        feats["player_wr_diff"] = np.mean(wrs["blue"]) - np.mean(wrs["red"])
        rows[idx] = feats
        for side in SIDES:
            win = m["blue_win"] if side == "blue" else 1 - m["blue_win"]
            for r in ROLES:
                puuid, champ = m[f"{side}_{r}_puuid"], m[f"{side}_{r}_champ"]
                for rec in (overall[puuid], on_champ[(puuid, champ)]):
                    rec[0] += win
                    rec[1] += 1
    return pd.DataFrame.from_dict(rows, orient="index").loc[matches.index]


def neutral_player_history(n: int) -> pd.DataFrame:
    """What player_history_features gives players with no games: every difference is 0."""
    cols = ([f"{r}_player_champ_games_diff" for r in ROLES] + [f"{r}_player_champ_wr_diff" for r in ROLES]
            + ["player_wr_diff"])
    return pd.DataFrame(0.0, index=range(n), columns=cols)


def enrichment_features(matches: pd.DataFrame, players: pd.DataFrame,
                        masteries: pd.DataFrame) -> pd.DataFrame:
    """Rank and champion mastery differences per role. NaN when a player wasn't fetched."""
    rank = players.set_index("puuid")["rank_score"].to_dict()
    known = set(players["puuid"])
    points = {(p, c): v for p, c, v in masteries[["puuid", "champ", "points"]].itertuples(index=False)}

    def mastery(puuid, champ):
        if puuid not in known:
            return np.nan
        return np.log1p(points.get((puuid, champ), 0))

    f = pd.DataFrame(index=matches.index)
    for r in ROLES:
        bp, rp = matches[f"blue_{r}_puuid"], matches[f"red_{r}_puuid"]
        bc, rc = matches[f"blue_{r}_champ"], matches[f"red_{r}_champ"]
        f[f"{r}_rank_diff"] = bp.map(rank).astype(float) - rp.map(rank).astype(float)
        f[f"{r}_mastery_diff"] = ([mastery(p, c) for p, c in zip(bp, bc)]
                                  - np.array([mastery(p, c) for p, c in zip(rp, rc)]))

    def team_rank(side):  # mean over the players we know, NaN if none
        return pd.concat([matches[f"{side}_{r}_puuid"].map(rank).astype(float) for r in ROLES], axis=1).mean(axis=1)
    f["rank_mean_diff"] = team_rank("blue") - team_rank("red")
    return f


# ---- sparse role-specific picks

def build_vocab(matches: pd.DataFrame) -> dict:
    keys = {(r, c) for side in SIDES for r in ROLES for c in matches[f"{side}_{r}_champ"].unique()}
    return {key: i for i, key in enumerate(sorted(keys))}


def onehot(matches: pd.DataFrame, vocab: dict) -> sparse.csr_matrix:
    """+1 if blue picked champion c in role r, -1 if red did. Unknown champions are dropped."""
    rows, cols, vals = [], [], []
    for side, sign in (("blue", 1.0), ("red", -1.0)):
        for r in ROLES:
            for i, c in enumerate(matches[f"{side}_{r}_champ"].to_numpy()):
                j = vocab.get((r, c))
                if j is not None:
                    rows.append(i)
                    cols.append(j)
                    vals.append(sign)
    return sparse.csr_matrix((vals, (rows, cols)), shape=(len(matches), len(vocab)))
