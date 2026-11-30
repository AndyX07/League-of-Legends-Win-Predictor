"""Would more data help? Retrain on growing slices of the training set and compare.

    python -m lolpred.learning_curve

Both models are trained on 10%, 25%, 50% and 100% of the training matches and scored on
the same test matches. If test log loss is still falling between 50% and 100%, more data
will help; if it has flattened out, it won't.
"""
import argparse

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.metrics import accuracy_score, log_loss  # noqa: E402

from . import config  # noqa: E402
from .ingame_features import FULL_FEATURES  # noqa: E402
from .draft_model import DraftModel  # noqa: E402
from .train_draft import extra_draft_features  # noqa: E402
from .train_ingame import make_model as make_ingame_model  # noqa: E402

FRACTIONS = [0.1, 0.25, 0.5, 1.0]
COIN_FLIP = np.log(2)  # log loss of always predicting 50%
MEANINGFUL_GAIN = 0.001


def draft_logloss(train: pd.DataFrame, test: pd.DataFrame, dense: pd.DataFrame) -> float:
    model = DraftModel().fit(train, dense.loc[train.index])
    return log_loss(test["blue_win"], model.predict(test, dense.loc[test.index]), labels=[0, 1])


def ingame_scores(train: pd.DataFrame, test: pd.DataFrame) -> tuple[float, float]:
    """Log loss over all minutes, and accuracy at 15 minutes."""
    model = make_ingame_model(FULL_FEATURES).fit(train[FULL_FEATURES], train["blue_win"])
    p = model.predict_proba(test[FULL_FEATURES])[:, 1]
    at15 = np.floor(test["minute"]).to_numpy() == 15
    return (log_loss(test["blue_win"], p, labels=[0, 1]),
            accuracy_score(test["blue_win"][at15], p[at15] > 0.5))


def verdict(name: str, losses: list[float]) -> str:
    gain = losses[-2] - losses[-1]
    if gain > MEANINGFUL_GAIN:
        return f"{name}: still improving (log loss -{gain:.4f} from the last doubling) -> more data should help"
    return f"{name}: flat (log loss change {-gain:+.4f} from the last doubling) -> more data won't help much"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root")
    args = ap.parse_args(argv)
    paths = config.get_paths(args.root)

    matches = pd.read_parquet(paths.matches).reset_index(drop=True)
    is_test = matches["match_id"].map(config.is_test_match).to_numpy()
    train, test = matches[~is_test], matches[is_test]
    dense = extra_draft_features(matches, paths)

    frames = pd.read_parquet(paths.frames) if paths.frames.exists() else None
    if frames is not None:
        frame_test = frames["match_id"].map(config.is_test_match).to_numpy()
        frames_train, frames_test = frames[~frame_test], frames[frame_test]

    # Nested slices: the 25% slice contains the 10% slice, and so on.
    order = np.random.default_rng(0).permutation(train["match_id"].to_numpy())
    rows = []
    print(f"Test set: {len(test)} matches\n")
    print(f"{'fraction':>8} {'matches':>8} {'draft logloss':>14} {'in-game logloss':>16} {'in-game acc@15':>15}")
    for frac in FRACTIONS:
        ids = set(order[: max(1, int(len(order) * frac))])
        tr = train[train["match_id"].isin(ids)]
        row = {"fraction": frac, "matches": len(tr), "draft": draft_logloss(tr, test, dense)}
        if frames is not None:
            row["ingame"], row["acc15"] = ingame_scores(frames_train[frames_train["match_id"].isin(ids)],
                                                        frames_test)
        rows.append(row)
        print(f"{frac:>8.0%} {row['matches']:>8} {row['draft']:>14.4f} "
              f"{row.get('ingame', float('nan')):>16.4f} {row.get('acc15', float('nan')):>15.3f}")

    print()
    print(verdict("Draft model", [r["draft"] for r in rows]))
    if frames is not None:
        print(verdict("In-game model", [r["ingame"] for r in rows]))
    print("(Lower log loss is better. A coin flip scores 0.6931. With a small test set,\n"
          " changes under about 0.002 can be noise.)")

    n = [r["matches"] for r in rows]
    panels = [("Draft model", [r["draft"] for r in rows])]
    if frames is not None:
        panels.append(("In-game model (all minutes)", [r["ingame"] for r in rows]))
    fig, axes = plt.subplots(1, len(panels), figsize=(5 * len(panels), 4), squeeze=False)
    for ax, (title, losses) in zip(axes[0], panels):
        ax.plot(n, losses, "o-")
        if title.startswith("Draft"):
            ax.axhline(COIN_FLIP, ls="--", color="grey", lw=1, label="coin flip")
            ax.legend()
        ax.set(xscale="log", xlabel="training matches", ylabel="test log loss (lower is better)", title=title)
    fig.tight_layout()
    paths.reports.mkdir(parents=True, exist_ok=True)
    fig.savefig(paths.reports / "learning_curve.png", dpi=120)
    plt.close(fig)
    print(f"\nPlot saved to {paths.reports / 'learning_curve.png'}")


if __name__ == "__main__":
    main()
