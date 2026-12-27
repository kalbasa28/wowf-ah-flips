"""The automatic part: rescans, 24-hour history and the password. No network needed."""
import base64, tempfile, threading, time, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ahflips import feeds, server, watcher
from ahflips.config import Rules
from ahflips.scanner import build_report
from tests.test_rules import NOW, market

HOUR = 3600


def at(ts, alliance=None, **kw):
    m = market(**kw)
    m.ts, m.tsm_ts = {"horde": ts, "neutral": ts, "alliance": alliance or ts}, ts
    return m


class Offline(unittest.TestCase):
    def setUp(self):
        fake = {"exchange": lambda i, h: {"left": {"horde": 500}, "vendor_value": 100},
                "horde_ladder": lambda *a: [(60_000, 100)], "clean_cache": lambda: None,
                "hourly_history": lambda i, h: [(NOW - k * HOUR, 60_000 if h == 113 else 50_000) for k in range(48)]}
        for name, fn in fake.items():
            p = patch.object(feeds, name, fn); p.start(); self.addCleanup(p.stop)


class HistoryTest(Offline):
    def test_recheck_and_24_hour_limit(self):
        old = {"name": "Old", "buy": 1, "sell": 2, "units": 1, "total": 9, "risk": 0}
        history = [dict(ts=NOW - HOUR, to_horde=[{**old, "id": 1}], to_blackwater=[]),
                   dict(ts=NOW - 24 * HOUR, to_horde=[{**old, "id": 2}], to_blackwater=[])]
        report, kept = build_report(at(NOW, buy=59_000), Rules(), history)     # item 1 no longer pays
        self.assertEqual([h["ts"] for h in kept], [NOW, NOW - HOUR])
        self.assertEqual(report["to_horde"]["flips"], [])
        (item,) = report["to_horde"]["recent"]
        self.assertEqual((item["id"], item["now"]["on"], item["now"]["reason"]), (1, False, "loses money"))

    def test_second_pass_does_not_count_twice(self):
        _, first = build_report(at(NOW), Rules())
        report, kept = build_report(at(NOW), Rules(), first)
        self.assertEqual(len(kept), 1)
        self.assertEqual(len(report["to_horde"]["recent"][0]["seen"]), 1)


class WatcherTest(Offline):
    def setUp(self):
        super().setUp()
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup)
        self.now, self.fetched, self.live = NOW + 1200, [], dict.fromkeys(("horde", "neutral", "alliance"), NOW)
        rows = market().rows

        def prices(realm_set, side, house):
            self.fetched.append(side)
            return self.live[side], NOW, rows[side]
        realm = lambda: {"set": "A", "houses": {"horde": 113, "neutral": 116, "alliance": 110}, "scanned": dict(self.live)}
        for p in (patch.object(watcher, "REPORT", Path(d.name, "r.json")), patch.object(watcher, "HISTORY", Path(d.name, "h.json")),
                  patch.object(feeds, "house_prices", prices), patch.object(feeds, "pvp_houses", realm),
                  patch.object(feeds, "daily_history", lambda h: {"1": [[60_000] * 3 + [100]] * 16}),
                  patch.object(feeds, "goldscout", lambda h: {"prices": {}, "snapshot": 0})):
            p.start(); self.addCleanup(p.stop)
        clock = patch.object(watcher, "time", wraps=time).start(); self.addCleanup(patch.stopall)
        clock.time.side_effect = lambda: self.now
        self.w = watcher.Watcher()
        self.w.step()

    def step(self, minutes, **arrived):
        """Look again `minutes` past the next hour, after these houses got the new scan."""
        self.now, self.fetched[:] = NOW + HOUR + minutes * 60, []
        self.live.update({s: NOW + HOUR for s in arrived})
        self.w.step()
        return self.w.report["scan_ts"] - NOW, self.w.report["mixed"], list(self.fetched)

    def test_waits_for_all_three_and_downloads_each_once(self):
        self.assertEqual(self.step(10), (0, False, []))                               # nothing new: no download
        self.assertEqual(self.step(16, alliance=1), (0, False, ["alliance"]))         # one of three: keep the old list
        self.assertEqual(self.step(18), (0, False, []))
        self.assertEqual(self.step(20, horde=1, neutral=1), (HOUR, False, ["horde", "neutral"]))
        self.assertEqual(watcher.Watcher().report["scan_ts"], NOW + HOUR)             # survives a restart

    def test_late_house(self):
        self.step(16, horde=1, neutral=1)
        self.assertEqual(self.step(46), (0, True, []))            # 45 minutes past: publish with a warning
        self.assertLessEqual(self.w.pause(), 120)                 # and keep looking
        built = self.w.report["built"]
        self.assertEqual(self.step(48), (0, True, []))
        self.assertEqual(self.w.report["built"], built)           # but do not scan again for nothing
        self.assertEqual(self.step(50, alliance=1), (HOUR, False, ["alliance"]))


class IconTest(unittest.TestCase):
    def test_kept_after_first_download_and_names_are_checked(self):
        with tempfile.TemporaryDirectory() as d, patch.object(feeds, "ICONS", Path(d)), \
             patch.object(feeds.urllib.request, "urlopen") as get:
            get.return_value.__enter__.return_value.read.return_value = b"jpeg"
            self.assertEqual([feeds.icon("inv_misc_fish_68"), feeds.icon("inv_misc_fish_68")], [b"jpeg"] * 2)
            self.assertIsNone(feeds.icon("../report"))
            self.assertEqual(get.call_count, 1)


class PasswordTest(unittest.TestCase):
    def test_page_needs_the_password(self):
        with patch.object(server, "PASSWORD", "secret"):
            handler = server.make_handler(SimpleNamespace(status=lambda: {"report": None}, market=None))
            s = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            threading.Thread(target=s.serve_forever, daemon=True).start()
            self.addCleanup(s.server_close); self.addCleanup(s.shutdown)

            def get(path, password=None):
                head = {"Authorization": "Basic " + base64.b64encode(f"flips:{password}".encode()).decode()} if password else {}
                try:
                    with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{s.server_port}{path}", headers=head)) as r:
                        return r.status
                except urllib.error.HTTPError as e:
                    e.close()
                    return e.code
            self.assertEqual([get("/"), get("/api/report"), get("/api/check?item=1", "wrong")], [401] * 3)
            self.assertEqual([get("/", "secret"), get("/healthz"), get("/x", "secret")], [200, 200, 404])

    def test_refuses_to_open_up_without_a_password(self):
        with patch.object(server, "HOST", "0.0.0.0"), patch.object(server, "PASSWORD", ""), self.assertRaises(SystemExit):
            server.serve(None)


if __name__ == "__main__":
    unittest.main()
