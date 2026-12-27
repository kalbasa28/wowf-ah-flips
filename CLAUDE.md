# AH flips: project rules

A self-running web page that finds auction house flips in WoW Forever for EU PvP Horde.
`README.md` covers how it works, deployment and settings. This file covers what must stay true when changing it.

## Commands

- Run: `python -m ahflips`, then open http://localhost:8321
- Test: `python -m unittest discover -t . tests` (about a second, no network)

## Flip rules that must not be broken

- Prices are the current minimum buyout per unit. Never calculate profit from a median, average or market price.
  Those are only for spotting spikes and thin stock.
- Profit each, Blackwater to Horde: Horde minimum x 0.95 - Blackwater minimum. Buying has no cut.
- Profit each, Horde to Blackwater: sell price x 0.85 - Horde minimum. The sell price is the lower of Alliance minimum x 0.95
  and Blackwater minimum.
- Never guess a missing price, and never use US data or another ruleset. If data cannot be trusted, raise `FeedError`
  and keep the last good list on the page.
- Listings that left an auction house include cancelled ones. Never call them sales. TSM decides volume.
- Estimates, unknown values and prices over 2 hours old must be marked as such on the page.
- Every number a person might tune lives in `ahflips/config.py`.
- When a rule changes, change its test and the README in the same pull request.

## Data sources

- Keep the visible "Data by Umbral Market" link, and a link from each item to its Umbral page.
- Download each auction house once per hourly scan. Do not shorten the waits in `ahflips/watcher.py` or raise the number
  of parallel lookups.
- Do not republish the data as a feed. The page has no login, so it must stay on a private network.
- Do not add wowfah.com (it bans automated collection) or metammo.com (its prices are not minimum buyouts).
- timesaver.gg sells gold. Read its price levels only; never link to it or recommend it.
- Parsers for web pages must return "unknown" when the layout changes, never a wrong number.

## Code

- Python 3.10+ standard library only. Plain JavaScript and CSS, no build step. Ask before adding a dependency.
- Money is whole copper everywhere. Format it only when showing it.
- `feeds.py` reads sources, `rules.py` judges, `scanner.py` covers the whole market, `watcher.py` handles timing and
  `server.py` serves. Keep network code out of the rules.
- On the page, put outside text in as text, never as HTML. The content security policy blocks inline scripts and styles.
- Item names link to Umbral, with a copy button beside each. Copying must work without HTTPS.
- Check page changes at desktop, about 850 px and phone width.
- Tests must not use the network.

## Git

- Work on a branch and open a pull request. Do not push to `main`.
- This repository is public. Never commit `.env`, passwords, server addresses or anything in `data/`.
- Do not commit game icons. The server downloads them when needed.
