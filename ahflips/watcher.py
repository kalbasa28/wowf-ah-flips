"""Waits for new prices and rescans by itself."""
import json, threading, time, traceback

from . import feeds
from .config import DATA, SIDES, Rules
from .market import Market
from .scanner import build_report

REPORT, HISTORY = DATA / "report.json", DATA / "history.json"
HOUR = 3600


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return default


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")       # never leave a half-written file
    tmp.write_text(json.dumps(data), encoding="utf8")
    tmp.replace(path)


class Watcher:
    def __init__(self, rules=Rules()):
        self.rules, self.market, self.error, self.checked = rules, None, None, None
        self.waiting, self.spent = None, {"requests": 0, "bytes": 0}      # new prices, not yet complete
        self.scanning = False
        self.recheck = []                # times to look again for Horde stock levels
        self.report, self.history = load(REPORT, None), load(HISTORY, [])

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                self.step()
                self.error = None
            except Exception as e:       # keep the last good report and say what went wrong
                traceback.print_exc()
                self.error = f"{type(e).__name__}: {e}"
            finally:
                self.scanning = False
            time.sleep(self.pause())

    def step(self):
        realm = feeds.pvp_houses()
        self.checked = time.time()
        known = self.waiting or self.market
        if known is None or any(known.outdated(realm, s) for s in SIDES):
            self.scanning = True
            before = dict(feeds.traffic)
            self.waiting = Market(realm, known)
            for k in before:
                self.spent[k] += feeds.traffic[k] - before[k]
        new = self.waiting
        if new and (self.market is None or new.ts != self.market.ts):
            # Houses can update minutes apart. Wait until all three match. If one is still missing
            # 45 minutes past the hour, publish with a warning; its prices follow when they arrive.
            if self.market and new.mixed and time.time() - max(new.ts.values()) < 0.75 * HOUR:
                return
            self.publish(new, self.spent)
            self.waiting, self.spent = None, {"requests": 0, "bytes": 0}
            feeds.clean_cache()
            # The Horde stock levels come from another site that updates a little later.
            self.recheck = [time.time() + 600, time.time() + 1500]
        elif self.recheck and time.time() > self.recheck[0]:
            self.recheck.pop(0)
            if any(r["ahead"] is None for r in self.report["to_horde"]["flips"]):
                self.publish(self.market, self.report["download"])

    def publish(self, market, downloaded):
        """Judge everything, then save and show it. `downloaded` = traffic already spent on this scan."""
        self.scanning = True
        report, history = build_report(market, self.rules, self.history)
        report["download"] = {k: v + downloaded[k] for k, v in report["download"].items()}
        save(HISTORY, history)
        save(REPORT, report)
        self.market, self.report, self.history = market, report, history
        print(time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "scan of",
              time.strftime("%H:%M", time.gmtime(report["scan_ts"])), "published:",
              len(report["to_horde"]["flips"]), "to Horde,", len(report["to_blackwater"]["flips"]), "to Blackwater,",
              f"{report['download']['requests']} downloads, {report['download']['bytes'] / 1e6:.1f} MB", flush=True)

    def pause(self):
        """Prices are hourly and appear about 15 minutes past, so mostly sleep. Every 2 minutes once due."""
        if self.error or not self.market:
            return 120
        now = time.time()
        due = min(self.market.ts.values()) + HOUR + 600
        if now > due + 2 * HOUR:
            return 600                   # the feed looks stuck: ask less often
        wait = [due - now] + [t - now + 1 for t in self.recheck]
        return max(120, min(wait))

    def status(self):
        return dict(report=self.report, error=self.error, scanning=self.scanning, checked=self.checked, now=time.time())
