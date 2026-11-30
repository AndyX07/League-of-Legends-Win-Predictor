"""Train the pre-game (draft) model.

    python -m lolpred.train_draft
"""
import argparse

import joblib
import numpy as np
import pandas as pd

from . import config
from .ddragon import champion_ids
from .draft_features import enrichment_features, player_history_features
from .draft_model import DraftModel
from .metrics import calibration_plot, report


def extra_draft_features(matches: pd.DataFrame, paths: config.Paths) -> pd.DataFrame:
    """Player features for every match. None of them use the match's own result."""
    extra = [player_history_features(matches)]
    if paths.players.exists() and paths.masteries.exists():
        extra.append(enrichment_features(matches, pd.read_parquet(paths.players),
                                         pd.read_parquet(paths.masteries)))
    return pd.concat(extra, axis=1)


def print_weights(model: DraftModel, paths: config.Paths, top: int = 8) -> None:
    names = {}
    try:
        for key, champ in champion_ids(paths).items():
            names.setdefault(champ, key.title())  # first key per champion is its internal id
    except Exception:  # offline: fall back to numeric ids
        pass
    w = model.champion_weights().sort_values()

    def fmt(idx):
        role, champ = idx
        return f"{names.get(champ, champ)} ({role.lower()})"
    print("  strongest picks:", ", ".join(fmt(i) for i in w.index[::-1][:top]))
    print("  weakest picks:  ", ", ".join(fmt(i) for i in w.index[:top]))
    if model.dense_cols:
        print("  player feature weights (per standard deviation):")
        for name, v in model.player_weights().sort_values(key=abs, ascending=False).items():
            print(f"    {name:<32} {v:+.3f}")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root")
    ap.add_argument("--folds", type=int, default=5)
    args = ap.parse_args(argv)
    paths = config.get_paths(args.root)

    matches = pd.read_parquet(paths.matches).reset_index(drop=True)
    is_test = matches["match_id"].map(config.is_test_match).to_numpy()
    train, test = matches[~is_test], matches[is_test]
    print(f"{len(train)} train / {len(test)} test matches, "
          f"blue side wins {matches['blue_win'].mean():.1%} overall\n")

    dense = extra_draft_features(matches, paths)
    if any("rank" in c for c in dense.columns):
        print("Using rank + mastery features")
    no_players = dense.iloc[:, :0]

    report("coin flip", test["blue_win"], np.full(len(test), 0.5))
    picks_only = DraftModel().fit(train, no_players.loc[train.index])
    report("picks only", test["blue_win"], picks_only.predict(test, no_players.loc[test.index]))
    model = DraftModel().fit(train, dense.loc[train.index])
    p_test = model.predict(test, dense.loc[test.index])
    report("draft model (picks + players)", test["blue_win"], p_test)
    print_weights(model, paths)
    calibration_plot(test["blue_win"], p_test, paths.reports / "calibration_draft.png", "Draft model")

    # Out-of-fold p_draft for every training match, test-set predictions for the rest.
    folds = np.random.default_rng(1).permutation(len(train)) % args.folds
    p_oof = pd.Series(index=train.index, dtype=float)
    for k in range(args.folds):
        tr, va = train[folds != k], train[folds == k]
        p_oof.loc[va.index] = DraftModel().fit(tr, dense.loc[tr.index]).predict(va, dense.loc[va.index])
    preds = pd.concat([pd.DataFrame({"match_id": train["match_id"], "p_draft": p_oof}),
                       pd.DataFrame({"match_id": test["match_id"], "p_draft": p_test})])
    preds.to_parquet(paths.draft_preds, index=False)

    paths.models.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model}, paths.models / "draft.joblib")
    print(f"\nSaved {paths.models / 'draft.joblib'} and {paths.draft_preds}")


if __name__ == "__main__":
    main()
