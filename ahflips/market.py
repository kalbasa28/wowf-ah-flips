"""One snapshot of the three auction houses, plus the history questions the rules ask."""
import statistics as st

from . import feeds
from .config import SIDES


class Market:
    def __init__(self, realm, known=None):
        """`known` = an earlier snapshot. Only houses with a newer scan than that are downloaded."""
        self.houses = {s: realm["houses"][s] for s in SIDES}
        self.rows, self.ts, self.scanned, self._days = {}, {}, {}, {}
        self.tsm_ts = known.tsm_ts if known else None
        for side in SIDES:
            if known and not known.outdated(realm, side):
                self.ts[side], self.rows[side], self.scanned[side] = known.ts[side], known.rows[side], known.scanned[side]
                continue
            self.ts[side], self.tsm_ts, self.rows[side] = feeds.house_prices(realm["set"], side, self.houses[side])
            # If the feed still served the old copy, leave the house marked as outdated.
            arrived = not known or self.ts[side] > known.ts[side]
            self.scanned[side] = realm["scanned"][side] if arrived else known.scanned[side]
        self.second_opinion = {s: feeds.goldscout(self.houses[s]) for s in ("horde", "neutral")}

    def outdated(self, realm, side):
        return realm["scanned"][side] > self.scanned[side]

    @property
    def mixed(self):
        """True while some houses have the new scan and others still have the old one."""
        return len(set(self.ts.values())) > 1

    def row(self, side, item):
        return self.rows[side].get(item)

    def last_14_days(self, side, item):
        """Full days only, as [min buyout, market value, median, units] or None."""
        if side not in self._days:
            self._days[side] = feeds.daily_history(self.houses[side])
        return (self._days[side].get(str(item)) or [])[-15:-1]

    def usual(self, side, item):
        """Middle daily market value over 14 days. Spike check only, never profit."""
        v = [d[1] for d in self.last_14_days(side, item) if d and d[1]]
        return st.median(v) if len(v) >= 3 else None

    def last_day(self, side, item):
        """Middle minimum buyout over the last 24 hours. Spike check only."""
        v = [p for t, p in feeds.hourly_history(item, self.houses[side]) if t >= self.ts[side] - 86400]
        return st.median(v) if len(v) >= 6 else None

    def hourly_swing(self, side, item):
        """Typical hour-to-hour move of the minimum buyout over 7 days."""
        v = [p for _, p in feeds.hourly_history(item, self.houses[side])]
        return st.median(abs(a - b) for a, b in zip(v, v[1:])) if len(v) >= 12 else None

    def paid_hours(self, item, keep):
        """Last 24 hourly scans, oldest first: did buying on Blackwater and selling on Horde pay?
        True, False, or None where a price is missing. `keep` = Horde cut and margin combined."""
        horde, bw = (dict(feeds.hourly_history(item, self.houses[s])) for s in ("horde", "neutral"))
        end = self.ts["horde"]
        horde[end], bw[end] = ((self.row(s, item) or {}).get("minp") for s in ("horde", "neutral"))
        hours = range(end - 23 * 3600, end + 1, 3600)
        return [horde[t] * keep >= bw[t] if horde.get(t) and bw.get(t) else None for t in hours]

    def disagreement(self, side, item, price):
        """GoldScout's price if it is over 15% away from ours."""
        g = self.second_opinion[side]["prices"].get(str(item))
        return g[0] if g and abs(g[0] - price) > 0.15 * price else None
