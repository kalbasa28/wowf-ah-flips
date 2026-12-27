"""Talking to the data sources. Each function returns plain data; no flip rules in here."""
import calendar, gzip, html, json, re, time
import urllib.error, urllib.parse, urllib.request

from .config import CACHE, ICONS
from .money import parse_money

UMBRAL = "https://umbralmarket.com/api/forever/v1"
GOLDSCOUT = "https://api.wowgoldscout.com/v1/prices/eu"
EXCHANGE = "https://wowforeverexchange.com/prices"
ICON_SOURCE = "https://render.worldofwarcraft.com/eu/icons/56"      # Blizzard's own image server
TIMESAVER = "https://timesaver.gg/wow-forever/auction-prices"


traffic = {"requests": 0, "bytes": 0}      # downloads since the start, as sent over the network


class FeedError(Exception):
    """The data cannot be trusted or read. Never guess prices after this."""


def fetch(url, max_age):
    """Text of url, cached max_age seconds. One polite retry on 429, 5xx and timeouts."""
    CACHE.mkdir(parents=True, exist_ok=True)
    file = CACHE / (re.sub(r"\W+", "_", url)[-150:] + ".txt")
    if file.exists() and time.time() - file.stat().st_mtime < max_age:
        return file.read_text(encoding="utf8")
    req = urllib.request.Request(url, headers={"User-Agent": "wow-ah-flips/2.0", "Accept-Encoding": "gzip"})
    for attempt in (0, 1):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
                traffic["requests"] += 1
                traffic["bytes"] += len(body)
                if r.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
            break
        except urllib.error.HTTPError as e:
            if attempt or e.code not in (429, 500, 502, 503, 504):
                raise
            wait = e.headers.get("Retry-After") or ""
            time.sleep(min(int(wait) if wait.isdigit() else 5, 60))
        except (urllib.error.URLError, TimeoutError):
            if attempt:
                raise
            time.sleep(3)
    text = body.decode("utf8", "replace")
    tmp = file.with_suffix(f".{time.time_ns()}.tmp")     # never leave a half-written cache file
    tmp.write_text(text, encoding="utf8")
    tmp.replace(file)
    return text


def fetch_json(url, max_age):
    return json.loads(fetch(url, max_age))


def clean_cache(days=2):
    for f in CACHE.glob("*"):
        if time.time() - f.stat().st_mtime > days * 86400:
            f.unlink(missing_ok=True)


def visible_text(page):
    page = re.sub(r"<(script|style)[\s\S]*?</\1>", "", page)
    return re.sub(r"\s*\|[\s|]*", "|", html.unescape(re.sub(r"<[^>]+>", "|", page)))


# --- Umbral Market: prices, history, TSM sales figures ---

def pvp_houses():
    """The EU PvP realm set: {'set', 'houses': {side: id}, 'updated', ...}. Always live."""
    sets = [s for s in fetch_json(f"{UMBRAL}/houses?region=eu", 0)["sets"] if s["ruleset"] == "pvp"]
    if len(sets) != 1:
        raise FeedError("Could not identify the EU PvP auction houses.")
    return sets[0]


def house_prices(realm_set, side, house):
    """(scan time, TSM time, {item id: row}) for one whole auction house. Always live."""
    d = fetch_json(f"{UMBRAL}/items?region=eu&set={realm_set}&faction={side}", 0)
    if (d["region"], d["label"], d["house"]) != ("eu", "PvP", house):
        raise FeedError("The price feed returned the wrong auction house.")
    rows = (dict(zip(d["fields"], r)) for r in d["rows"])
    return d["ts"], d.get("tsm_ts"), {r["id"]: r for r in rows if not r["bkey"] and r["minp"]}


def daily_history(house):
    return fetch_json(f"{UMBRAL}/history?region=eu&house={house}", 3600)["items"]


def hourly_history(item, house):
    """[(time, minimum buyout)] for the last 7 days, oldest first. Empty if unavailable."""
    try:
        points = fetch_json(f"{UMBRAL}/history/{item}?region=eu&house={house}&period=7d", 1800)["points"]
    except Exception:
        return []
    return [(p[0], p[1]) for p in points if p[1]]


def search(name):
    return fetch_json(f"{UMBRAL}/search?q={urllib.parse.quote_plus(name)}", 600)["items"]


# --- Game icons ---

def icon(name):
    """JPEG bytes of a game icon, or None. Each is downloaded once and kept. A few items that are
    new in WoW Forever have no public icon; that is remembered too, as an empty file for a week."""
    if not re.fullmatch(r"[a-z0-9_-]{1,80}", name):
        return None
    file = ICONS / f"{name}.jpg"
    if file.exists():
        body = file.read_bytes()
        if body or time.time() - file.stat().st_mtime < 7 * 86400:
            return body or None
    try:
        req = urllib.request.Request(f"{ICON_SOURCE}/{name}.jpg", headers={"User-Agent": "wow-ah-flips/2.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            body = r.read(200_000)
    except urllib.error.HTTPError as e:
        if e.code not in (403, 404):
            return None
        body = b""
    except (urllib.error.URLError, TimeoutError):
        return None
    ICONS.mkdir(parents=True, exist_ok=True)
    tmp = file.with_suffix(f".{time.time_ns()}.tmp")
    tmp.write_bytes(body)
    tmp.replace(file)
    return body or None


# --- GoldScout: a second opinion on prices ---

def goldscout(house):
    try:
        return fetch_json(f"{GOLDSCOUT}/{house}", 600)
    except Exception:
        return {"prices": {}, "snapshot": 0}


# --- WoW Forever Exchange: listings that vanished in 24h, and vendor value ---

def exchange(item, houses):
    """'left' counts vanished listings per side. It includes cancels, so it is never "sales"."""
    out = {"left": {}, "vendor_value": None}
    try:
        page = fetch(f"{EXCHANGE}/{item}", 1800)
    except Exception:
        return out
    for tr in re.findall(r"<tr>.*?</tr>", page, re.S):
        for side, house in houses.items():
            if f'house=eu-{house}"' in tr:
                tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
                m = re.search(r"at least ([\d,]+)", tds[4]) if len(tds) > 4 else None
                out["left"][side] = int(m[1].replace(",", "")) if m else None
    m = re.search(r"sells to a vendor for\s*((?:\|?\s*\d+\|?\s*[gsc]\b)+)", visible_text(page))
    if m:
        out["vendor_value"] = parse_money(re.sub(r"[|\s]", "", m[1]))
    return out


# --- timesaver.gg: how many units sit at each Horde price ---

def page_time(stamp, near):
    """'Dec 31, 23:15' has no year: take the year that puts it closest to `near`."""
    year = time.gmtime(near).tm_year
    times = []
    for y in (year - 1, year, year + 1):
        try:
            times.append(calendar.timegm(time.strptime(f"{y} {stamp}", "%Y %b %d, %H:%M")))
        except ValueError:                               # 29 Feb in a normal year
            pass
    return min(times, key=lambda t: abs(t - near))


def horde_ladder(item, name, since):
    """[(price, units)], cheapest first, or None. Prices of 1g+ are cut to silver.
    The site can serve an old copy, so a page scanned before `since` is retried once, then refused."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower().replace("'", "")).strip("-")
    for max_age in (1800, 0):
        try:
            text = visible_text(fetch(f"{TIMESAVER}/{item}-{slug}", max_age))
        except Exception:
            return None
        stamp = re.search(r"\|EU PvP Horde\|· scanned\|(\w{3} \d+, \d\d:\d\d) UTC", text)
        if not stamp:                                    # another house or layout: do not trust it
            return None
        if page_time(stamp[1], since) >= since:
            break
        time.sleep(2)
    else:
        return None
    start = text.find("auctions, cheapest first")
    if start < 0:
        return None
    rows, total = [], 0
    pattern = (r"\|((?=\d)(?:[\d,]+ gold ?)?(?:\d+ silver ?)?(?:\d+ copper)?)\|"
               r"(?:Wall\|\d+\|%\|)?([\d,]+)\|([\d,]+)\|")
    for price, units, running in re.findall(pattern, text[start:]):
        units, running = int(units.replace(",", "")), int(running.replace(",", ""))
        if running != total + units:
            break
        total = running
        price = re.sub(r" (g)old| (s)ilver| (c)opper", lambda m: m[1] or m[2] or m[3], price.replace(",", ""))
        rows.append((parse_money(price), units))
    return rows or None
