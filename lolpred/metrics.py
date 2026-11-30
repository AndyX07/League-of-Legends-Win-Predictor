from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score  # noqa: E402


def report(name: str, y, p) -> dict:
    y, p = np.asarray(y), np.clip(np.asarray(p), 1e-6, 1 - 1e-6)
    out = {"n": len(y), "accuracy": accuracy_score(y, p > 0.5), "log_loss": log_loss(y, p, labels=[0, 1]),
           "brier": brier_score_loss(y, p),
           "auc": roc_auc_score(y, p) if len(set(y)) > 1 else float("nan")}
    print(f"{name:<34} n={out['n']:>7}  acc={out['accuracy']:.3f}  auc={out['auc']:.3f}  "
          f"logloss={out['log_loss']:.4f}  brier={out['brier']:.4f}")
    return out


def calibration_plot(y, p, path: Path, title: str, bins: int = 10) -> None:
    """Predicted vs. actual win rate. A well-calibrated model sits on the diagonal."""
    y, p = np.asarray(y), np.asarray(p)
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    xs, ys, ns = [], [], []
    for b in range(bins):
        mask = idx == b
        if mask.sum() > 0:
            xs.append(p[mask].mean())
            ys.append(y[mask].mean())
            ns.append(mask.sum())
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(5, 5))
    ax.plot([0, 1], [0, 1], "--", color="grey", lw=1)
    ax.plot(xs, ys, "o-")
    for x, yv, n in zip(xs, ys, ns):
        ax.annotate(str(n), (x, yv), textcoords="offset points", xytext=(4, -10), fontsize=7)
    ax.set(xlabel="predicted blue win probability", ylabel="actual blue win rate", title=title,
           xlim=(0, 1), ylim=(0, 1))
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def print_importance(model, features: list[str], top: int = 15) -> None:
    gain = model.booster_.feature_importance(importance_type="gain")
    total = gain.sum() or 1
    print("  top features (share of gain):")
    for name, g in sorted(zip(features, gain), key=lambda t: -t[1])[:top]:
        print(f"    {name:<32} {g / total:6.1%}")
