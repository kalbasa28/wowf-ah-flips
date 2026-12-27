"""The flip rules. Each judge_* function returns one result dict: prices, profit,
`drop` (reasons it is not a flip) and `warn` (risks, each {'text', 'serious'})."""
import math, time

from . import feeds
from .config import CUT, DEPOSIT, LABEL
from .money import money


def warning(text, serious=True):
    return {"text": text, "serious": serious}


def utc(ts):
    return time.strftime("%d %b %H:%M", time.gmtime(ts)) if ts else "?"


def risk(r):
    """0 = low, 1 = some, 2 = high. Flips are listed by risk first, then by gold a day."""
    n = sum(w["serious"] for w in r["warn"])
    return 0 if n == 0 else 1 if n <= 2 else 2


def max_buy(sell, side, margin):
    """Highest buy price that still leaves `margin` percent profit."""
    return int(sell * CUT[side] / (1 + margin / 100))


def is_spike(m, side, item, buy, sell):
    """Sell price over 1.5x its 14-day usual, unless the buy price is close to nothing."""
    usual = m.usual(side, item)
    return bool(usual) and sell > 1.5 * usual and buy > 0.1 * usual


def cheap_units(row, top):
    """(estimated units at or under `top`, share of stock): half the stock if the median is under
    it, 15% if only the cheapest 15% are."""
    share = .5 if row.get("med") and row["med"] <= top else .15 if row["mkt"] <= top else 0
    return max(1, int(row["qty"] * share)), share


def earnings(rules, sold, profit, cheap, rate=None, deposit=None):
    """(units to buy, their total profit, expected gold a day). `cheap` None = no limit.
    My share of a day's sales, capped by the cheap stock, minus deposits lost on failed listings."""
    units = sold * rules.share / 100
    if cheap is not None:
        units = min(units, cheap)
    lost = (deposit or 0) * (1 / max(rate, 0.05) - 1) if rate else 0
    buy = max(1, int(units))
    return buy, buy * (profit - lost), units * (profit - lost)


# --- Blackwater to Horde ---

def judge_to_horde(m, rules, item, buy=None, sell=None, sold=None, count=None):
    """Judge one flip. buy, sell, sold and count are your own figures and beat the feed's.
    Returns None if a price is missing."""
    side = "horde"
    src, dst = m.row("neutral", item), m.row(side, item)
    own_buy = buy is not None
    buy, sell = buy or (src and src["minp"]), sell or (dst and dst["minp"])
    if not buy or not sell:
        return None
    any_row, stats = src or dst or {}, dst or {}
    ex = feeds.exchange(item, m.houses)
    profit = sell * CUT[side] - buy
    drop, warn = [], []
    tsm_sold, rate, avg = stats.get("sold_per_day"), stats.get("sale_rate"), stats.get("avg_sale")
    left = ex["left"].get(side)
    r = dict(id=item, name=any_row.get("name", str(item)), direction="to_horde", buy=buy, sell=sell, profit=profit,
             max_buy=max(0, max_buy(sell, side, rules.stop_margin)), break_even=math.ceil(buy / CUT[side]),
             icon=any_row.get("icon"), quality=any_row.get("q"), few=False,
             rate=rate, sold=sold if sold is not None else tsm_sold, drop=drop, warn=warn)

    # Volume. TSM decides; vanished listings include cancels, so they only warn.
    if sold is None and tsm_sold and left is not None and left < tsm_sold / 2:
        warn.append(warning(f"only {left} left the Horde auction house in 24h"))
    if avg and sell > 1.5 * avg:
        warn.append(warning(f"TSM region average sale is only {money(avg)}"))
    if rate and rate < 0.3:
        warn.append(warning(f"only {rate:.0%} of listings sell"))
    if profit <= 0:
        drop.append("loses money")
    if r["sold"] is None:
        drop.append("volume unknown")
    elif r["sold"] < rules.min_sold:
        drop.append("hardly ever sells")
    elif r["sold"] < rules.slow_sold and profit > 0:
        # One silly listing can fake a big profit, so a slow seller needs real sales behind it.
        if not avg:
            drop.append("slow seller with no TSM sale price")
        elif avg * CUT[side] <= buy:
            drop.append("slow seller, loses money at TSM's average sale")

    # Is the sell price normal?
    usual = m.usual(side, item)
    if usual is None:
        warn.append(warning("under 3 days of price history"))
    elif sell > 1.2 * usual:
        if is_spike(m, side, item, buy, sell):
            drop.append("sell price is a spike")
        warn.append(warning(f"sell price is {sell / usual:.1f}x its 14-day usual"))
    elif sell < 0.7 * usual:
        warn.append(warning(f"price is falling: now {sell / usual:.0%} of its 14-day usual"))
    if not drop:
        day = m.last_day(side, item)
        if day is None:
            warn.append(warning("last 24 hours not checked"))
        elif sell > 1.5 * day and buy > 0.1 * day:
            drop.append("price jumped in the last 24 hours")
    if not drop:
        swing = m.hourly_swing(side, item)
        if swing is None:
            warn.append(warning("hourly price swing not checked"))
        elif profit < swing:
            drop.append("profit below hourly swing")

    # Buying: how many are cheap enough?
    cheap, estimated = count, False
    if count is None and not own_buy:
        cheap, share = cheap_units(src, r["max_buy"])
        estimated = True
        if not share and profit > 0:
            r["few"] = True
            warn.append(warning("only the first few are cheap enough"))
    r.update(cheap=cheap, cheap_estimated=estimated, bw_stock=src["qty"] if src else 0)

    # Selling: how many are ahead of me?
    r["horde_stock"], r["ahead"] = dst["qty"] if dst else 0, None
    if dst:
        ladder = feeds.horde_ladder(item, r["name"], m.ts[side]) if not drop else None
        if ladder and (ladder[-1][0] > sell or sum(q for _, q in ladder) >= dst["qty"]):
            r["ahead"] = sum(q for p, q in ladder if p <= sell)
            if r["sold"] and r["ahead"] > r["sold"] / 2:
                warn.append(warning(f"{r['ahead']:,} already at or under your sell price, about "
                                    f"{r['ahead'] / r['sold']:.1f} days of sales"))
        elif r["sold"] and dst["mkt"] <= 1.05 * sell and dst["qty"] * .15 > r["sold"] / 2:
            warn.append(warning("over half a day's sales already listed near your sell price"))

    # Fast seller: the market buys at least my amount every 2 hours, so take the smallest deposit.
    mine = (r["sold"] or 0) * rules.share / 100
    if cheap is not None:
        mine = min(mine, cheap)
    r["hours"] = 2 if r["sold"] and r["sold"] / 12 >= max(1, mine) else 8
    r["deposit"] = None
    if ex["vendor_value"] is not None:
        r["deposit"] = ex["vendor_value"] * DEPOSIT[side][r["hours"]]
        if r["deposit"] > profit > 0:
            warn.append(warning("one failed listing costs more than one sale earns"))
    r["units"], r["total"], r["daily"] = earnings(rules, r["sold"] or 0, profit, cheap, rate, r["deposit"])
    if not drop and r["total"] * min(1, rules.first_units / r["units"]) < rules.min_total:
        drop.append(f"under {money(rules.min_total)} profit on the first {rules.first_units}")
    # Soft stop: down to half the stop margin still shows if it earns 1g a day or more.
    if profit > 0 and buy > r["max_buy"] and (
            buy > max_buy(sell, side, rules.stop_margin / 2) or r["daily"] < 10_000):
        drop.append(f"margin under {rules.stop_margin:g}%")
    for s, price in ((side, sell), ("neutral", buy)):
        other = m.disagreement(s, item, price)
        if other:       # often just an older scan, so it does not count towards the risk
            warn.append(warning(f"GoldScout had {LABEL[s]} at {money(other)}, "
                                f"{utc(m.second_opinion[s]['snapshot'])}", serious=False))
    if profit <= 0:
        r["units"] = 0
    r["risk"] = risk(r)
    return r


# --- Horde to Blackwater (strict) ---

def blackwater_price(alliance, blackwater):
    """What an Alliance player would pay on Blackwater: 5% under their own auction house,
    and not above Blackwater's current lowest."""
    return min(v for v in (alliance and alliance * .95, blackwater) if v)


def lasting_gap(m, item):
    """(days that would have paid 20%+, days known) over the last 14 full days."""
    good = known = 0
    horde, alliance, bw = (m.last_14_days(s, item) for s in ("horde", "alliance", "neutral"))
    for h, a, b in zip(horde, alliance, bw or [None] * 14):
        if h and a and h[1] and a[1]:
            known += 1
            good += blackwater_price(a[1], b and b[1]) * CUT["neutral"] >= 1.2 * h[1]
    return good, known


def judge_to_blackwater(m, rules, item, own=None):
    """Judge one flip. own = {side: your price}. Returns None if a price is missing."""
    own = own or {}
    h, a, b = (m.row(s, item) for s in ("horde", "alliance", "neutral"))
    buy, alliance, bw = (own.get(s) or (row and row["minp"])
                         for s, row in (("horde", h), ("alliance", a), ("neutral", b)))
    if not h or not buy or not alliance:
        return None
    sell = blackwater_price(alliance, bw)
    profit = sell * CUT["neutral"] - buy
    good, known = lasting_gap(m, item)
    drop, warn = [], []
    r = dict(id=item, name=h["name"], direction="to_blackwater", icon=h.get("icon"), quality=h.get("q"), buy=buy, alliance=alliance, sell=sell, profit=profit,
             good_days=good, known_days=known, listed=b["qty"] if b else 0, sold=h["sold_per_day"] or 0,
             rate=h["sale_rate"], hours=24, left=None, deposit=None, net=None, chance=None, units=0, daily=0,
             max_buy=max(0, int(sell * CUT["neutral"] - rules.min_each)), drop=drop, warn=warn, risk=0)
    if profit < rules.min_each:
        drop.append("loses money" if profit <= 0 else f"under {money(rules.min_each)} profit each")
    if r["sold"] < rules.min_sold:
        drop.append("hardly ever sells on TSM")
    if known < 8 or good < .7 * known:
        drop.append(f"gap not lasting ({good} of {known} days)")
    if drop:
        return r

    day = m.last_day("neutral", item)
    if day and sell > 1.5 * day:
        drop.append("Blackwater price jumped in the last 24 hours")
    ex = feeds.exchange(item, m.houses)
    left = r["left"] = ex["left"].get("neutral") or 0
    if not left:
        drop.append("no sign of sales on Blackwater")
        return r
    # Every listing there is taken as equally likely to sell next. 24h loses the least deposit per
    # sale, because each hour costs the same and a sale at any point returns the whole deposit.
    pace = min(r["sold"], left)
    r["chance"] = 1 - math.exp(-pace / (r["listed"] + 1))
    r["net"] = profit
    if ex["vendor_value"] is None:
        warn.append(warning("deposit unknown"))
    else:
        r["deposit"] = ex["vendor_value"] * DEPOSIT["neutral"][24]
        lost = r["deposit"] * (1 / r["chance"] - 1)
        r["net"] = profit - lost
        r["max_buy"] = max(0, int(r["max_buy"] - lost))
        if r["net"] < rules.min_each:
            drop.append(f"only {money(r['net'])} each after lost deposits")
        elif r["deposit"] > r["net"]:
            warn.append(warning("one failed listing costs more than one sale earns"))
    ladder = feeds.horde_ladder(item, h["name"], m.ts["horde"]) if "horde" not in own else None
    cheap = sum(q for p, q in ladder if p <= r["max_buy"]) if ladder else cheap_units(h, r["max_buy"])[0]
    share = pace * rules.share / 100
    r["units"] = max(1, int(min(share, cheap)))
    if r["listed"] / left > 2:
        warn.append(warning(f"at least {r['listed'] / left:.0f} days of stock already on Blackwater"))
    if not b:
        warn.append(warning("none on Blackwater now, so the sell price rests on Alliance's price alone"))
    r["daily"] = share * r["net"] * r["chance"]
    r["risk"] = risk(r)
    return r
