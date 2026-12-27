# AH flips

A small web service that finds auction house flips in WoW Forever (EU PvP, Horde).
It waits for each hourly price scan, applies the flip rules, and shows the result on one
private page you can bookmark. Nothing needs to be started by hand after deployment.

- **Language:** Python 3.10 or newer, standard library only. No packages, database, API keys or build step.
- **Shape:** one process, one port, one data folder.
- **It never** logs in to the game, buys, sells or posts anything. It only reads public price data.

## Requirements

Measured on 27 Dec 2026 with Python 3.13 on Windows. Linux should be similar.

| Resource | Measured | Plan for |
|---|---|---|
| Memory | about 210 MB between scans, 326 MB peak | 512 MB (the limit in `compose.yaml`) |
| Processor | about 1 s of processor time per scan, idle otherwise | 1 shared core |
| Scan time | 33 s with nothing cached | under 2 minutes |
| Download | 148 requests, 8.8 MB (compressed) for a full scan | about 220 MB a day |
| Disk: item icons | about 2.5 KB each, downloaded once | 10 MB |
| Disk: cache | 32 MB after one scan | 200 MB (files older than 2 days are deleted) |
| Disk: 24-hour history | about 3 KB per scan | under 1 MB |
| Docker image | not measured | about 200 MB |

Traffic to visitors is negligible: the page and one report are tens of KB, refreshed once a minute.
Run **one instance only**. Two would double the load on the data sources and overwrite each other's files.

### Network

Inbound: one TCP port, 8321 by default.
Outbound HTTPS (443) to these hosts:

| Host | Used for | If it is down |
|---|---|---|
| `umbralmarket.com` | prices, price history, TSM sales figures | no new scan; the last list stays up with an error message |
| `wowforeverexchange.com` | vendor values, listings that left in 24h | no deposit figures; Horde to Blackwater finds nothing |
| `timesaver.gg` | units at each Horde price | "Horde stock ahead of you not known" |
| `api.wowgoldscout.com` | second opinion on prices | that cross-check is skipped |
| `render.worldofwarcraft.com` | item icons, from Blizzard's image server | a question mark icon, or none, for items not seen before |

## Deploy with Docker (recommended)

1. Clone this repository on the server.
2. Create the settings file and put a long random password in it:

   ```sh
   cp .env.example .env
   chmod 600 .env
   nano .env
   ```

3. Start it:

   ```sh
   docker compose up -d --build
   ```

4. Check it. The first list appears within about two minutes:

   ```sh
   curl http://127.0.0.1:8321/healthz
   docker compose logs -f
   ```

   A good log line looks like
   `2026-12-27 21:36 UTC scan of 21:00 published: 3 to Horde, 2 to Blackwater, 148 downloads, 8.8 MB`.

The container runs as an unprivileged user with a read-only file system and restarts by itself.
Its data lives in the Docker volume `data`.

### Reaching the page

The page listens on `127.0.0.1` of the server only, until you choose one of these:

- **Own domain (best for a bookmark):** put a reverse proxy with HTTPS in front. With Caddy, this is all of it:

  ```
  flips.example.com {
      reverse_proxy 127.0.0.1:8321
  }
  ```

- **VPN such as Tailscale or WireGuard:** set `AH_BIND` to the server's VPN address.
- **Home network only:** set `AH_BIND` to the server's local address, such as `192.168.1.20`.

Do not open the port straight to the internet. The password would travel unencrypted without HTTPS.
There is also no limit on password attempts, so use a long random one.

The browser asks for the user name (`flips` unless changed) and the password once, and can save them.

## Deploy without Docker

Needs Python 3.10+. Put the folder in `/opt/ah-flips`, then create `/etc/systemd/system/ah-flips.service`:

```ini
[Unit]
Description=AH flips
After=network-online.target
Wants=network-online.target

[Service]
WorkingDirectory=/opt/ah-flips
ExecStart=/usr/bin/python3 -m ahflips
Environment=AH_DATA=/var/lib/ah-flips PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EnvironmentFile=/etc/ah-flips.env
DynamicUser=yes
StateDirectory=ah-flips
Restart=always
RestartSec=10
MemoryMax=512M

[Install]
WantedBy=multi-user.target
```

Put `AH_PASSWORD=...` in `/etc/ah-flips.env` (mode 600), then run `systemctl enable --now ah-flips`.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `AH_PASSWORD` | empty | Password for the page. Required unless it only listens on this machine |
| `AH_USER` | `flips` | User name for the page |
| `AH_HOST` | `127.0.0.1` | Address to listen on. The Docker image uses `0.0.0.0` inside the container |
| `AH_PORT` | `8321` | Port to listen on |
| `AH_DATA` | `./data` | Folder for the cache, last report and history |
| `AH_BIND`, `AH_PUBLIC_PORT` | `127.0.0.1`, `8321` | Docker Compose only: where the page is published on the server |

The flip rules (margins, minimum profit, big hitter limits) are at the top of `ahflips/config.py`.
Restart, or rebuild with Docker, after changing them.

## How it works

1. **Wait.** Prices are published hourly, usually 15 to 20 minutes past. The service sleeps until 10 minutes past the
   next scan is due, then asks every 2 minutes. The three auction houses can update minutes apart, so it
   waits until all three match, and downloads each one once. If one is still missing 45 minutes past the hour, it
   publishes with a warning on the page, then updates the list when the late one arrives.
2. **Scan.** It downloads the Horde, Blackwater and Alliance auction houses once each, finds every price gap, and
   looks up details only for items that could pass.
3. **Judge.** Each item goes through the rules in both directions. Failing one rule is enough to drop it.
4. **Recheck.** Every flip from the last 24 hours is judged again on the new prices, with the reason if it no longer pays.
5. **Publish.** The page picks up the new list within a minute, without a reload.
6. **Second look.** Horde price levels come from a slower site, so if any are missing it tries again about 10 and 25 minutes later.

If a scan fails, the last list stays up with a message, and the service tries again every 2 minutes.
Prices over 2 hours old are marked unconfirmed. It never fills a gap with a guessed price.

### What the page adds to the rules

- **Risk** counts serious warnings: none is Low, one or two is Some, three or more is High. Flips are listed by risk
  first, then big hitters, then expected gold a day.
- **Big hitter** marks Blackwater to Horde flips that pay well and keep coming back. All of these must be true:
  - it passed every rule in at least one scan of the last 24 hours
  - its typical total profit is 5g or more
  - its price gap paid at least 4% in 3 or more of the last 24 hours
  - it is not High risk

  The hourly gaps come from the feed's own price history, so this works from the first scan.
- **Cheap on Blackwater** is a wider net than the flips list: everything at least 10% cheaper on Blackwater than on both
  Horde and Alliance, with 10 or more sold a day, biggest discount first. The last column says if it is worth it:
  - *Flip*: passes every rule
  - *Bulk only*: 1g or more in total, but only when buying a lot
  - *Count first*: cheap ones exist, but the feed cannot tell how many
  - *Small profit*: under 1g in total
  - *Avoid*: fails a rule that matters, such as a price spike
- **Check in-game prices** runs the same rules on prices you type in, and answers buy or skip.

### Files

| Path | Contents |
|---|---|
| `ahflips/config.py` | every rule number and setting |
| `ahflips/feeds.py` | reading the data sources |
| `ahflips/market.py` | one snapshot of the auction houses |
| `ahflips/rules.py` | the flip rules |
| `ahflips/scanner.py` | whole-market scan, bargains, 24-hour recheck, big hitters |
| `ahflips/watcher.py` | waiting for new prices, saving results |
| `ahflips/server.py` | web server, password, price check |
| `web/` | the page. `market.svg` is original artwork |
| `data/report.json`, `data/history.json` | last list, last 24 hours of flips |
| `data/cache/`, `data/icons/` | downloaded pages and item icons, safe to delete |

### Addresses

| Path | Returns | Password |
|---|---|---|
| `/` | the page | yes |
| `/api/report` | last report and status as JSON | yes |
| `/api/check` | verdict for one item | yes |
| `/icon/<name>.jpg` | an item icon, kept on this server after the first request | yes |
| `/healthz` | `{"ok": true}` while the web server runs | no |

`/healthz` does not tell you whether scans succeed. To monitor that, alert when `error` in `/api/report` stays
filled, or when `report.scan_ts` (Unix seconds) is more than 3 hours old.

## Upkeep

- **Update:** `git pull`, then `docker compose up -d --build`. The history is kept.
- **Back up:** not needed. A lost data folder only costs the 24-hour history.
- **Test:** `python -m unittest discover -t . tests` takes about a second and needs no network.
- **Reset:** `docker compose down -v` also deletes the history.

| Problem | Likely cause |
|---|---|
| "First scan is running" for over 5 minutes | outbound HTTPS is blocked; see `docker compose logs` |
| Prices over 2 hours old | the feed is late or down; compare with umbralmarket.com |
| Compose or the service refuses to start | `AH_PASSWORD` is missing |
| Every item says "Horde stock ahead of you not known" | timesaver.gg is behind or changed its page layout |
| Horde to Blackwater is always empty | wowforeverexchange.com changed its page layout or blocks the server |

## Rules from the data sources

- Umbral Market is free to use if the "Data by Umbral Market" link stays visible. Keep it on the page.
- Do not resell its data or offer it as your own feed. That is one more reason to keep the page behind a password.
- The item icons belong to Blizzard Entertainment. They are fetched as needed and are not part of this project's files.
- Be gentle: do not shorten the waiting times in `ahflips/watcher.py` or raise the number of parallel lookups.
