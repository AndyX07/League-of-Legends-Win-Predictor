"""Train the in-game win-probability models.

    python -m lolpred.train_ingame

Trains two LightGBM models on one row per game-minute:
  ingame_full  every timeline feature, including gold and XP (best accuracy, offline use)
  ingame_live  only features the Live Client Data API provides (used by lolpred.live)
Both also get p_draft, the draft model's pre-game prediction, when it's available.
"""
import argparse

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd

from . import config
from .ingame_features import FULL_FEATURES, LIVE_FEATURES
from .metrics import calibration_plot, print_importance, report

REPORT_MINUTES = [5, 10, 15, 20, 25, 30, 35]


def monotone(features: list[str]) -> list[int]:
    """More of anything blue has can only help blue. Keeps predictions sane in rare states."""
    def sign(f):
        if f.startswith("blue_") or f.endswith("_diff") or f == "p_draft":
            return 1
        if f.startswith("red_"):
            return -1
        return 0
    return [sign(f) for f in features]


def make_model(features: list[str]) -> lgb.LGBMClassifier:
    return lgb.LGBMClassifier(n_estimators=600, learning_rate=0.05, num_leaves=63,
                              min_child_samples=200, subsample=0.8, subsample_freq=1,
                              colsample_bytree=0.8, monotone_constraints=monotone(features),
                              verbose=-1)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root")
    args = ap.parse_args(argv)
    paths = config.get_paths(args.root)

    frames = pd.read_parquet(paths.frames)
    extra = []
    if paths.draft_preds.exists():
        frames = frames.merge(pd.read_parquet(paths.draft_preds), on="match_id", how="left")
        extra = ["p_draft"]
    else:
        print("No draft predictions found; run train_draft first to add p_draft.")

    is_test = frames["match_id"].map(config.is_test_match).to_numpy()
    train, test = frames[~is_test], frames[is_test]
    print(f"{train['match_id'].nunique()} train / {test['match_id'].nunique()} test games, "
          f"{len(frames)} frames\n")

    if extra:
        start = test.groupby("match_id").first()
        report("draft only (before the game)", start["blue_win"], start["p_draft"])

    paths.models.mkdir(parents=True, exist_ok=True)
    for name, base in (("full", FULL_FEATURES), ("live", LIVE_FEATURES)):
        features = base + extra
        model = make_model(features).fit(train[features], train["blue_win"])
        p = model.predict_proba(test[features])[:, 1]
        print(f"\n== ingame_{name} ({len(features)} features)")
        report("all minutes", test["blue_win"], p)
        minute = np.floor(test["minute"]).to_numpy()
        for m in REPORT_MINUTES:
            mask = minute == m
            if mask.sum() > 0 and test["blue_win"][mask].nunique() > 1:
                report(f"at {m} min", test["blue_win"][mask], p[mask])
        print_importance(model, features)
        calibration_plot(test["blue_win"], p, paths.reports / f"calibration_ingame_{name}.png",
                         f"In-game model ({name})")
        joblib.dump({"model": model, "features": features}, paths.models / f"ingame_{name}.joblib")
    print(f"\nSaved models to {paths.models}, calibration plots to {paths.reports}")


if __name__ == "__main__":
    main()
