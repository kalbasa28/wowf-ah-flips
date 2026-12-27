"""Runs the rules over the whole market and builds the report the web page shows."""
import statistics as st
import time
from concurrent.futures import ThreadPoolExecutor

from . import feeds
from .config import CUT
from .rules import (blackwater_price, cheap_units, earnings, is_spike, judge_to_blackwater,
                    judge_to_horde, max_buy)


def pool(fn, items):
    with ThreadPoolExecutor(3) as ex:       # few at a time: be gentle with the sources
        return [r for r in ex.map(fn, items) if r]


def best_first(rows):
    return sorted((r for r in rows if not r["drop"]), key=lambda r: (r["risk"], -r["daily"]))


def scan_to_horde(m, rules):
    """(every judged flip, how many were skipped as spikes)"""
    candidates, spikes = [], 0
    for item, src in m.rows["neutral"].items():
        dst = m.row("horde", item)
        if not dst or src["minp"] > max_buy(dst["minp"], "horde", rules.stop_margin / 2):
            continue
        if is_spike(m, "horde", item, src["minp"], dst["minp"]):
            spikes += 1
            continue
        # Best case from the price feed alone, so hopeless gaps need no page lookup.
        sold = dst["sold_per_day"] or 0
        cheap = cheap_units(src, max_buy(dst["minp"], "horde", rules.stop_margin))[0]
        _, total, daily = earnings(rules, sold, dst["minp"] * CUT["horde"] - src["minp"], cheap)
        if sold >= rules.min_sold and total >= rules.min_total:
            candidates.append((daily, item))
    candidates.sort(reverse=True)
    return pool(lambda c: judge_to_horde(m, rules, c[1]), candidates[:rules.max_lookups]), spikes


def scan_to_blackwater(m, rules):
    for side in ("horde", "alliance", "neutral"):
        m.last_14_days(side, 0)             # load the history once, before the threads need it
    items = [i for i, h in m.rows["horde"].items() if (a := m.row("alliance", i)) and
             blackwater_price(a["minp"], (m.row("neutral", i) or {}).get("minp")) * CUT["neutral"] - h["minp"]
             >= rules.min_each]
    return pool(lambda i: judge_to_blackwater(m, rules, i), items)


def verdict(rules, r):
    """(0 good to 4 bad, short text) for one bargain."""
    small = [d for d in r["drop"] if d.startswith("under ")]
    if not r["drop"]:
        return 0, "Flip"
    if len(small) < len(r["drop"]):
        return 4, "Avoid"
    if r["few"]:
        return 2, "Count first"          # cheap ones exist, but the feed cannot say how many
    return (1, "Bulk only") if r["total"] >= rules.min_total else (3, "Small profit")


def scan_bargains(m, rules, judged):
    """Items clearly cheaper on Blackwater than on both Horde and Alliance. A wider net than the
    flips list, so each one says whether it is worth it. `judged` = results that can be reused."""
    found = []
    for item, b in m.rows["neutral"].items():
        h, a = m.row("horde", item), m.row("alliance", item)
        if not h or not a or (h["sold_per_day"] or 0) < rules.cheap_sold:
            continue
        low = min(h["minp"], a["minp"])
        cheaper = 1 - b["minp"] / low
        if cheaper >= rules.cheap_percent / 100:
            found.append((cheaper, item, a["minp"]))
    found.sort(reverse=True)
    known = {r["id"]: r for r in judged}

    def look(f):
        cheaper, item, alliance = f
        r = known.get(item) or judge_to_horde(m, rules, item)
        group, text = verdict(rules, r)
        return {**r, "cheaper": cheaper, "alliance": alliance, "group": group, "verdict": text}
    rows = pool(look, found[:rules.cheap_lookups])
    return dict(items=rows, found=len(found))        # biggest discount first


def summary(rules, r, paid, past):
    """What the 24-hour list shows for one item. `past` = its flips in earlier scans, newest first."""
    seen = [{k: p[k] for k in ("ts", "buy", "sell", "units", "total", "net", "risk") if k in p} for p in past]
    totals = [p["total"] for p in seen if p.get("total")]
    hours = sum(p is True for p in paid)
    # Repeats and pays well, and is not mostly risk: that is what tells it from a one-off spike.
    big = bool(totals) and st.median(totals) >= rules.big_total and hours >= rules.big_hours \
        and min(p["risk"] for p in seen) < 2 and (r is None or bool(r["drop"]) or r["risk"] < 2)
    return dict(seen=seen, paid=paid, paid_hours=hours, big=big)


def section(m, rules, rows, direction, judge, history):
    """One direction of the report. `history` = earlier scans, newest first."""
    good, by_id = best_first(rows), {r["id"]: r for r in rows}
    past = {}
    for scan in [{"ts": min(m.ts.values()), direction: good}, *history]:
        for r in scan[direction]:
            past.setdefault(r["id"], []).append({**r, "ts": scan["ts"]})
    # Look again at everything that was a flip in the last 24 hours, even if this scan skipped it.
    again = [i for i in past if i not in by_id]
    by_id.update(zip(again, map(lambda i: judge(m, rules, i), again)))
    keep = CUT["horde"] / (1 + rules.stop_margin / 100)
    recent = []
    for i, seen in past.items():
        r = by_id[i]
        paid = m.paid_hours(i, keep) if direction == "to_horde" else []
        info = summary(rules, r, paid, seen)
        now = dict(on=bool(r) and not r["drop"], reason=(r["drop"] or [""])[0] if r else "not listed on both sides now",
                   buy=r and r["buy"], sell=r and r["sell"], max_buy=r and r["max_buy"])
        recent.append(dict(id=i, name=seen[0]["name"], direction=direction,
                           icon=(r or seen[0]).get("icon"), quality=(r or seen[0]).get("quality"), now=now, **info))
        if now["on"]:
            r.update(big=info["big"], paid_hours=info["paid_hours"])
    recent.sort(key=lambda x: (not x["big"], not x["now"]["on"], -x["seen"][0]["ts"], -len(x["seen"])))
    last = {r["id"] for r in history[0][direction]} if history else None
    for r in good:
        r["new"] = last is not None and r["id"] not in last
    good.sort(key=lambda r: (r["risk"], not r["big"], -r["daily"]))
    near = sorted((r for r in rows if len(r["drop"]) == 1 and r["daily"] > 0 and r["id"] not in past),
                  key=lambda r: -r["daily"])[:5]
    return dict(flips=good, recent=recent, near=near, checked=len(rows))


def build_report(m, rules, history=()):
    """(report for the page, history of the last 24 hours including this scan). Newest scan first."""
    ts, start = min(m.ts.values()), dict(feeds.traffic)
    earlier = [h for h in history if ts - 24 * 3600 < h["ts"] < ts]
    to_horde, spikes = scan_to_horde(m, rules)
    report = dict(scan_ts=ts, times=m.ts, mixed=m.mixed, tsm_ts=m.tsm_ts, scans_kept=len(earlier) + 1,
                  to_horde=section(m, rules, to_horde, "to_horde", judge_to_horde, earlier),
                  to_blackwater=section(m, rules, scan_to_blackwater(m, rules), "to_blackwater",
                                        judge_to_blackwater, earlier))
    report["to_horde"]["spikes"] = spikes
    report["bargains"] = scan_bargains(m, rules, to_horde)
    report["built"] = time.time()
    report["download"] = {k: feeds.traffic[k] - start[k] for k in start}
    entry = dict(ts=ts, **{d: report[d]["flips"] for d in ("to_horde", "to_blackwater")})
    return report, [entry, *earlier]
