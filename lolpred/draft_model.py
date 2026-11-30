"""The draft model, in its own module so saved models load from any command.
"""
import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from .draft_features import build_vocab, onehot

DEFAULT_C = 0.003


class DraftModel:
    """Logistic regression on +1/-1 picks per (role, champion) plus standardised player features."""

    def __init__(self, C: float = DEFAULT_C):
        self.C = C

    def _design(self, matches: pd.DataFrame, dense: pd.DataFrame) -> sparse.csr_matrix:
        X = onehot(matches, self.vocab)
        if self.dense_cols:
            # Standardised, so a missing value (NaN -> 0) means "average".
            D = np.nan_to_num(self.scaler.transform(dense[self.dense_cols].to_numpy(dtype=float)))
            X = sparse.hstack([X, sparse.csr_matrix(D)]).tocsr()
        return X

    def fit(self, matches: pd.DataFrame, dense: pd.DataFrame) -> "DraftModel":
        self.vocab = build_vocab(matches)
        self.dense_cols = list(dense.columns)
        if self.dense_cols:
            self.scaler = StandardScaler().fit(dense.to_numpy(dtype=float))  # ignores NaN
        self.model = LogisticRegression(C=self.C, max_iter=3000).fit(
            self._design(matches, dense), matches["blue_win"])
        return self

    def predict(self, matches: pd.DataFrame, dense: pd.DataFrame) -> np.ndarray:
        """Probability that blue wins."""
        return self.model.predict_proba(self._design(matches, dense))[:, 1]

    def champion_weights(self) -> pd.Series:
        coef = self.model.coef_[0][: len(self.vocab)]
        return pd.Series(coef, index=pd.MultiIndex.from_tuples(list(self.vocab), names=["role", "champ"]))

    def player_weights(self) -> pd.Series:
        return pd.Series(self.model.coef_[0][len(self.vocab):], index=self.dense_cols)
