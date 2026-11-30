"""Paths, API settings and constants shared by every step of the pipeline."""
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

API_KEY = os.getenv("RIOT_API_KEY", "")
PLATFORM = os.getenv("RIOT_PLATFORM", "na1")      # league-v4, champion-mastery-v4
REGION = os.getenv("RIOT_REGION", "americas")     # match-v5, account-v1
# "count:seconds" pairs. Default is a development key's limit.
RATE_LIMITS = os.getenv("RIOT_RATE_LIMITS", "20:1,100:120")

RANKED_SOLO_QUEUE = 420
ROLES = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]
BLUE, RED = 100, 200
SIDES = {"blue": BLUE, "red": RED}
MIN_GAME_SECONDS = 5 * 60   # anything shorter is a remake

TIERS = ["IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "EMERALD",
         "DIAMOND", "MASTER", "GRANDMASTER", "CHALLENGER"]
APEX_TIERS = {"MASTER", "GRANDMASTER", "CHALLENGER"}
DIVISIONS = ["IV", "III", "II", "I"]


@dataclass(frozen=True)
class Paths:
    root: Path

    @property
    def data(self) -> Path: return self.root / "data"
    @property
    def raw(self) -> Path: return self.data / "raw"
    @property
    def matches_raw(self) -> Path: return self.raw / "matches"
    @property
    def timelines_raw(self) -> Path: return self.raw / "timelines"
    @property
    def players_raw(self) -> Path: return self.raw / "players"
    @property
    def processed(self) -> Path: return self.data / "processed"
    @property
    def models(self) -> Path: return self.root / "models"
    @property
    def reports(self) -> Path: return self.root / "reports"

    # processed tables
    @property
    def matches(self) -> Path: return self.processed / "matches.parquet"
    @property
    def frames(self) -> Path: return self.processed / "frames.parquet"
    @property
    def players(self) -> Path: return self.processed / "players.parquet"
    @property
    def masteries(self) -> Path: return self.processed / "masteries.parquet"
    @property
    def draft_preds(self) -> Path: return self.processed / "draft_preds.parquet"


def get_paths(root: str | Path | None = None) -> Paths:
    return Paths(Path(root) if root else PROJECT_ROOT)


def is_test_match(match_id: str, test_fraction: float = 0.2) -> bool:
    """Deterministic train/test split by match, shared by the draft and in-game models.

    Splitting by match (never by frame) keeps minutes of the same game from leaking
    between train and test.
    """
    h = int(hashlib.md5(match_id.encode()).hexdigest(), 16)
    return (h % 10_000) < test_fraction * 10_000
