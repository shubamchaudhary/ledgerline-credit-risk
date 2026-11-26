import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".local"
DATABASE = STATE / "portfolio.sqlite"
SERVING_DATABASE = ROOT / "data/serving/portfolio.db"


def portfolio_path():
    return SERVING_DATABASE if os.getenv("VERCEL") == "1" else DATABASE
