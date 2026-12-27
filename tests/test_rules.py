"""Run with: python -m unittest discover -t . tests   (no network needed)"""
import calendar, unittest
from unittest.mock import patch

from ahflips import feeds, rules, scanner
from ahflips.config import Rules
from ahflips.market import Market
from ahflips.money import money, parse_money

NOW = calendar.timegm((2026, 12, 27, 21, 0, 0))


def market(buy=50_000, sell=60_000, **horde):
    """A tiny market with one item, id 1, whose price has been steady."""
    m = Market.__new__(Market)
    base = dict(id=1, name="Test Item", qty=100, sold_per_day=200, sale_rate=.8, avg_sale=60_000)
    m.houses = {"horde": 113, "neutral": 116, "alliance": 110}
    m.ts = dict.fromkeys(m.houses, NOW)
    m.rows = {"neutral": {1: {**base, "minp": buy, "mkt": buy, "med": buy}},
              "horde": {1: {**base, "minp": sell, "mkt": sell, "med": sell, **horde}}, "alliance": {}}
    m._days = {s: {"1": [[sell, sell, sell, 100]] * 16} for s in m.houses}
    m.second_opinion = {s: {"prices": {}, "snapshot": 0} for s in m.houses}
    return m


def judge(m, vendor_value=100, **own):
    with patch.object(feeds, "exchange", return_value={"left": {"horde": 500}, "vendor_value": vendor_value}), \
         patch.object(feeds, "horde_ladder", return_value=[(m.rows["horde"][1]["minp"], 100)]), \
         patch.object(feeds, "hourly_history", return_value=[(NOW - h * 3600, m.rows["horde"][1]["minp"]) for h in range(24)]):
        return rules.judge_to_horde(m, Rules(), 1, **own)


class MoneyTest(unittest.TestCase):
    def test_round_trip(self):
        self.assertEqual(parse_money("5g 80s"), 58_000)
        self.assertEqual(money(25_846), "2g 58s")
        for bad in ("5.8g", "", "abc", "5g80"):
            with self.assertRaises(ValueError):
                parse_money(bad)


class ToHordeTest(unittest.TestCase):
    def test_good_flip(self):
        r = judge(market())
        self.assertEqual(r["drop"], [])
        self.assertEqual(r["profit"], 60_000 * .95 - 50_000)
        self.assertEqual(r["units"], 50)              # 25% of 200 sales, and 100 cheap units exist
        self.assertEqual(r["max_buy"], int(57_000 / 1.04))

    def test_own_prices_beat_the_feed(self):
        self.assertIn("loses money", judge(market(), buy=58_000)["drop"])
        self.assertEqual(judge(market(), count=7)["units"], 7)

    def test_spike_is_dropped(self):
        self.assertIn("sell price is a spike", judge(market(), sell=100_000)["drop"])

    def test_slow_seller_needs_real_sales(self):
        self.assertIn("slow seller, loses money at TSM's average sale", judge(market(sold_per_day=10, avg_sale=40_000))["drop"])

    def test_unknown_volume_is_dropped(self):
        self.assertIn("volume unknown", judge(market(sold_per_day=None))["drop"])


class BigHitterTest(unittest.TestCase):
    def big(self, total=110_000, hours=3, risk=0):
        past = [{"ts": NOW, "buy": 1, "sell": 2, "units": 24, "total": total, "risk": risk}]
        return scanner.summary(Rules(), None, [True] * hours + [False] * (24 - hours), past)["big"]

    def test_needs_repeats_profit_and_low_risk(self):
        self.assertTrue(self.big())
        self.assertFalse(self.big(hours=2))
        self.assertFalse(self.big(total=30_000))
        self.assertFalse(self.big(risk=2))


class BargainTest(unittest.TestCase):
    def test_must_be_cheaper_than_both(self):
        for alliance, found in ((60_000, 1), (52_000, 0)):
            m = market()
            m.rows["alliance"][1] = {**m.rows["horde"][1], "minp": alliance}
            with patch.object(scanner, "judge_to_horde", lambda *a: judge(m)):
                self.assertEqual(scanner.scan_bargains(m, Rules(), [])["found"], found)

    def test_verdicts(self):
        r = dict(drop=[], few=False, total=20_000)
        small = "under 1g profit on the first 20"
        for change, text in (({}, "Flip"), ({"drop": [small]}, "Bulk only"), ({"drop": [small], "total": 5}, "Small profit"),
                             ({"drop": [small], "few": True}, "Count first"), ({"drop": ["sell price is a spike", small]}, "Avoid")):
            self.assertEqual(scanner.verdict(Rules(), {**r, **change})[1], text)


class PageTimeTest(unittest.TestCase):
    def test_new_year(self):
        eve = calendar.timegm((2026, 12, 31, 23, 0, 0))
        self.assertEqual(feeds.page_time("Jan 1, 00:15", eve), eve + 75 * 60)


if __name__ == "__main__":
    unittest.main()
