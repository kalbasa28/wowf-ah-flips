"""Every number you might want to change, in one place."""
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Rules:
    stop_margin: float = 4        # percent profit on the buy price where the list stops (soft)
    share: float = 25             # percent of a day's sales you expect to get
    first_units: int = 20         # this many units must already make min_total
    min_total: int = 10_000       # copper: least profit on the first units (1g)
    min_sold: float = 3           # sold per day, hard floor
    slow_sold: float = 30         # under this many sales a day an item needs extra proof
    min_each: int = 10_000        # copper: least profit each, Horde to Blackwater (1g)
    big_total: int = 50_000       # copper: a big hitter makes at least this per buy (5g)...
    big_hours: int = 3            # ...and its price gap paid in this many of the last 24 hours
    cheap_percent: float = 10     # bargains: this much cheaper on Blackwater than on both others
    cheap_sold: float = 10        # bargains: sold per day, at least
    cheap_lookups: int = 60       # bargains: most items to check per scan
    max_lookups: int = 100        # most items to check per scan, best earners first


CUT = {"horde": 0.95, "neutral": 0.85}       # what you keep after the auction house cut
# Deposit as a share of vendor value, by listing hours.
DEPOSIT = {"horde": {2: 0.05, 8: 0.20, 24: 0.60}, "neutral": {2: 0.25, 8: 1.00, 24: 3.00}}
LABEL = {"horde": "Horde", "neutral": "Blackwater", "alliance": "Alliance"}
SIDES = ("horde", "neutral", "alliance")

HOST = os.environ.get("AH_HOST", "127.0.0.1")
PORT = int(os.environ.get("AH_PORT", "8321"))
USER = os.environ.get("AH_USER", "flips")
PASSWORD = os.environ.get("AH_PASSWORD", "")
DATA = Path(os.environ.get("AH_DATA", Path(__file__).resolve().parent.parent / "data"))
CACHE, ICONS = DATA / "cache", DATA / "icons"
WEB = Path(__file__).resolve().parent.parent / "web"
