"use strict";
const $ = s => document.querySelector(s);
const form = $("#check form");
const VIEWS = ["to_horde", "bargains", "to_blackwater"];
let state = null, direction = VIEWS.find(v => "#" + v === location.hash) || VIEWS[0], shown = "";

/* Small helpers. Text always goes in as text, never as HTML. */
function el(tag, props = {}, ...kids) {
  const n = Object.assign(document.createElement(tag), props);
  n.append(...kids.flat().filter(k => k != null && k !== ""));
  return n;
}
function coins(c) {          // 25846 -> {g: 2, s: 58, c: 0}. Copper only shows under 1g.
  const v = Math.abs(Math.round(c)), g = Math.floor(v / 1e4);
  return {g, s: Math.floor(v / 100) % 100, c: g ? 0 : v % 100};
}
const amount = (n, unit) => [n.toLocaleString("en"), el("span", {className: "coin " + unit}, unit)];
function money(c) {
  if (c == null) return "?";
  const v = coins(c), used = [..."gsc"].filter(u => v[u]);
  if (!used.length) used.push("c");
  return el("span", {className: "money"}, Math.round(c) < 0 ? "−" : "", used.flatMap((u, i) => [i ? " " : "", ...amount(v[u], u)]));
}
/* In tables every price shows two coins, zeros included, so the columns line up. */
function moneyCell(c, digits) {
  if (c == null) return "?";
  const v = coins(c), [big, small] = v.g ? ["g", "s"] : ["s", "c"], minus = Math.round(c) < 0 ? "−" : "";
  const left = el("span", {className: "slot"}, v[big] ? [minus, ...amount(v[big], big)] : ""), right = el("span", {className: "slot"}, v[big] ? "" : minus, ...amount(v[small], small));
  left.style.minWidth = `calc(${digits}ch + .9em)`;
  right.style.minWidth = "calc(2ch + 1.1em)";
  return el("span", {className: "money"}, left, right);
}
const bigDigits = values => Math.max(0, ...values.filter(c => c != null).map(c => { const v = coins(c), n = v.g || v.s; return n ? n.toLocaleString("en").length + (c < 0) : 0; }));
const clock = t => new Date(t * 1000).toLocaleString("en-GB", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC"}) + " UTC";
const age = t => { const m = Math.max(0, Math.round((Date.now() / 1000 - t) / 60)); return m < 120 ? `${m} min ago` : m < 2880 ? `${Math.round(m / 60)} hours ago` : `${Math.round(m / 1440)} days ago`; };
/* Item icon in a frame of its quality colour. Some items new in WoW Forever have no public icon. */
function icon(r) {
  const img = el("img", {src: `icon/${r.icon || "inv_misc_questionmark"}.jpg`, alt: "", loading: "lazy", className: "icon q" + (r.quality ?? 1)});
  img.onerror = () => { img.onerror = null; img.src = "icon/inv_misc_questionmark.jpg"; };
  return img;
}
function drawing(className, d) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), path = document.createElementNS(svg.namespaceURI, "path");
  svg.setAttribute("class", className);
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("aria-hidden", "true");
  path.setAttribute("d", d);
  svg.append(path);
  return svg;
}
const spoken = el("div", {className: "spoken", ariaLive: "polite"});      // tells screen readers what the tick shows
document.body.append(spoken);

/* Umbral opens its PvE prices unless told otherwise. Set A is its name for the PvP realms. */
const UMBRAL_HOUSE = "region=eu&set=A&faction=neutral";
/* The name links to Umbral Market, on EU PvP Blackwater. The button beside it copies the name and turns into a tick for two seconds. */
function itemName(r) {
  const name = el("a", {className: "q" + (r.quality ?? 1), href: `https://umbralmarket.com/forever/item/${r.id}?${UMBRAL_HOUSE}`, target: "_blank", rel: "noopener", title: "Open PvP Blackwater prices on Umbral Market"}, r.name);
  let timer;
  const copy = el("button", {type: "button", className: "copy", title: "Copy name", ariaLabel: `Copy ${r.name}`},
    drawing("sheets", "M6 6h7.500v7.500H6zM10 6V2.500H2.500V10H6"), drawing("tick", "M2.500 8.500 6.500 12.500 13.500 4"));
  copy.onclick = e => {
    e.preventDefault();                                  // do not open or close the row it sits in
    const selection = getSelection();
    selection.selectAllChildren(name);                   // the clipboard API needs HTTPS, this does not
    if (!document.execCommand("copy")) return;           // still selected, so Ctrl+C works
    selection.removeAllRanges();
    copy.classList.add("copied");
    spoken.textContent = `Copied ${r.name}`;
    clearTimeout(timer);
    timer = setTimeout(() => { copy.classList.remove("copied"); spoken.textContent = ""; }, 2000);
  };
  return el("span", {className: "itemname"}, name, copy);
}
const RISK = ["Low", "Some", "High"];
const upper = s => s[0].toUpperCase() + s.slice(1);

/* One sentence on what to do. */
function plan(r) {
  return r.direction === "to_horde"
    ? el("p", {}, "Buy on Blackwater at ", money(r.buy), ", and no higher than ", money(r.max_buy), ". List on Horde just under ", money(r.sell),
        ` for ${r.hours}h. You lose money if Horde drops below `, money(r.break_even), ". Buying ", r.units.toLocaleString("en"), " costs about ", money(r.units * r.buy), ".")
    : el("p", {}, "Buy on Horde at ", money(r.buy), ", and no higher than ", money(r.max_buy), ". List on Blackwater at ", money(r.sell),
        " for 24h. Alliance pays ", money(r.alliance), " at home. Buy more only after these sell.");
}
function risks(r) {
  const notes = r.warn.map(w => w.text);
  if (r.direction === "to_horde") {
    if (r.cheap_estimated && !r.few) notes.push(`about ${r.cheap.toLocaleString("en")} of ${r.bw_stock.toLocaleString("en")} on Blackwater look cheap enough (estimate)`);
    notes.push(r.ahead == null ? "Horde stock ahead of you not known" : `${r.ahead.toLocaleString("en")} of ${r.horde_stock.toLocaleString("en")} on Horde at or under your sell price`);
  } else notes.push(`${r.listed} listed on Blackwater, at most ${r.left ?? 0} sold there in 24h`, `the gap paid on ${r.good_days} of ${r.known_days} days`);
  return [...new Set(notes)].map(upper).join(". ") + ".";
}

/* Table columns. `gold` = a price; otherwise `show` is what you see and `value` what it sorts by.
   `low` = the first click sorts lowest first. */
const VERDICT = ["risk0", "risk0", "risk1", "quiet", "risk2"];
const whole = n => Math.round(n).toLocaleString("en");
const units = r => r.few ? null : r.units;
const RISKS = {label: "Risk", low: true, value: r => r.risk, show: r => el("span", {className: "risk" + r.risk}, RISK[r.risk])};
const COLUMNS = {
  to_horde: [{label: "Total profit", gold: r => r.total}, {label: "Buy up to", value: units}, {label: "Buy", gold: r => r.buy}, {label: "Sell", gold: r => r.sell},
    {label: "Profit each", gold: r => r.profit}, {label: "Max buy", gold: r => r.max_buy}, {label: "List for", value: r => r.hours, show: r => r.hours + "h"},
    {label: "Sold a day", value: r => r.sold}, RISKS],
  bargains: [{label: "Cheaper by", value: r => r.cheaper, show: r => Math.round(r.cheaper * 100) + "%"}, {label: "Blackwater", gold: r => r.buy}, {label: "Horde", gold: r => r.sell},
    {label: "Alliance", gold: r => r.alliance}, {label: "Sold a day", value: r => r.sold}, {label: "Profit each", gold: r => r.profit}, {label: "Buy up to", value: units},
    {label: "Total profit", gold: r => r.few ? null : r.total}, {label: "Max buy", gold: r => r.max_buy},
    {label: "Worth it?", low: true, value: r => r.group, show: r => el("span", {className: VERDICT[r.group]}, r.verdict)}],
  to_blackwater: [{label: "Profit after lost deposits", gold: r => r.net}, {label: "Start with", value: units}, {label: "Buy", gold: r => r.buy}, {label: "Sell", gold: r => r.sell},
    {label: "Profit if sold first time", gold: r => r.profit}, {label: "Max buy", gold: r => r.max_buy}, {label: "24h deposit", gold: r => r.deposit},
    {label: "Best chance in 24h", value: r => r.chance, show: r => Math.round(r.chance * 100) + "%"}, RISKS],
};
const ITEM = {label: "Item", low: true, value: r => r.name};
const RECENT = [ITEM, {label: "Hours it paid", value: r => r.paid_hours}, {label: "Last profit", value: r => r.seen[0].total ?? r.seen[0].net},
  {label: "Times on the list", value: r => r.seen.length}, {label: "Flip now", value: r => +r.now.on}];

/* Sorting. Nothing chosen = the order the server sends. Kept per list until the page is reloaded. */
const chosen = {};
const valueOf = col => col.gold || col.value;
function sorted(rows, list, cols) {
  const pick = chosen[list], col = pick && cols.find(c => c.label === pick.label);
  if (!col) return rows;
  const value = valueOf(col);
  return [...rows].sort((x, y) => {
    const a = value(x), b = value(y);
    if (a == null || b == null) return (a == null) - (b == null);        // unknown always last
    return (typeof a === "string" ? a.localeCompare(b) : a - b) * (pick.up ? 1 : -1);
  });
}
/* First click: best guess at direction. Second: the other way. Third: back to the default. */
function sortBy(list, col) {
  const pick = chosen[list], up = !!col.low;
  if (pick?.label !== col.label) chosen[list] = {label: col.label, up};
  else if (pick.up === up) pick.up = !up;
  else delete chosen[list];
  draw();
  document.querySelector(`[data-sort="${list}/${col.label}"]`)?.focus({preventScroll: true});
}
function sortMenu(list, cols, always) {
  const pick = chosen[list];
  const menu = el("select", {onchange: () => {
    const [label, dir] = menu.value.split("|");
    if (label) chosen[list] = {label, up: dir === "up"}; else delete chosen[list];
    draw();
  }}, el("option", {value: ""}, "Default order"), cols.flatMap(c => (c.low ? ["up", "down"] : ["down", "up"]).map(dir =>
    el("option", {value: `${c.label}|${dir}`, selected: pick?.label === c.label && pick.up === (dir === "up")},
      `${c.label}, ${c.label === "Item" ? (dir === "up" ? "A to Z" : "Z to A") : c === RISKS ? (dir === "up" ? "low first" : "high first")
        : c.label === "Worth it?" ? (dir === "up" ? "best first" : "worst first") : c.label === "Flip now" ? (dir === "up" ? "no first" : "yes first") : (dir === "up" ? "lowest first" : "highest first")}`))));
  return el("label", {className: always ? "sort" : "sort narrow"}, "Sort by ", menu);
}

function table(rows) {
  const cols = COLUMNS[direction], all = [ITEM, ...cols];
  const digits = new Map(cols.filter(c => c.gold).map(c => [c, bigDigits(rows.map(c.gold))]));
  const show = (c, r) => c.gold ? moneyCell(c.gold(r), digits.get(c)) : c.show ? c.show(r) : c.value(r) == null ? "?" : whole(c.value(r));
  const body = sorted(rows, direction, all).flatMap(r => {
    const cells = cols.map(c => { const td = el("td", {}, show(c, r)); td.dataset.label = c.label; return td; });
    const check = el("button", {type: "button", className: "link", onclick: () => prefill(r)}, "Check my prices");
    const tags = [r.big ? bigTag() : "", r.new ? el("span", {className: "tag"}, "New") : ""].filter(Boolean);
    return [el("tr", {}, el("td", {}, el("div", {className: "item"}, icon(r), el("div", {}, itemName(r), tags.length ? el("div", {className: "tags"}, tags) : ""))), cells),
      el("tr", {className: "why"}, el("td", {colSpan: all.length}, (r.verdict && r.drop.length ? upper(r.drop.join(", ")) + ". " : "") + risks(r) + " ", check))];
  });
  const head = all.map(c => {
    const pick = chosen[direction]?.label === c.label ? chosen[direction] : null;
    const button = el("button", {type: "button", title: "Sort by " + c.label.toLowerCase(), onclick: () => sortBy(direction, c)},
      c.label, el("span", {className: "arrow", ariaHidden: "true"}, pick ? (pick.up ? "▲" : "▼") : ""));
    button.dataset.sort = `${direction}/${c.label}`;
    const th = el("th", {scope: "col"}, button);
    if (pick) th.ariaSort = pick.up ? "ascending" : "descending";
    return th;
  });
  return el("div", {}, sortMenu(direction, all), el("table", {}, el("thead", {}, el("tr", {}, head)), el("tbody", {}, body)));
}

const bigTag = () => el("span", {className: "big", title: "Pays 5g or more, and its price gap keeps coming back"}, "Big hitter");
const hhmm = t => new Date(t * 1000).toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit", timeZone: "UTC"});
function recent(x) {
  const n = x.now, watch = x.big && !n.on && n.max_buy;
  return el("details", {}, el("summary", {},
      el("span", {className: "name"}, icon(x), itemName(x), x.big ? bigTag() : ""),
      x.paid.length ? el("span", {className: "hours", role: "img", ariaLabel: `Price gap paid in ${x.paid_hours} of the last 24 hours`},
        x.paid.map(p => el("i", {className: p ? "on" : p === null ? "none" : ""}))) : "",
      el("span", {className: n.on ? "risk0" : "quiet"}, n.on ? "Flip now" : "Not now: " + n.reason)),
    el("p", {}, n.buy ? ["Now: buy ", money(n.buy), ", sell ", money(n.sell), ". "] : "",
      watch ? ["Worth another look when Blackwater is at ", money(n.max_buy), " or less. "] : "",
      x.paid.length ? `The price gap paid in ${x.paid_hours} of the last 24 hours.` : ""),
    el("ul", {}, x.seen.map(s => el("li", {}, `${hhmm(s.ts)} UTC: buy `, money(s.buy), ", sell ", money(s.sell), ", ",
      s.total != null ? [money(s.total), ` on ${s.units}`] : [money(s.net), " each"], `, ${RISK[s.risk].toLowerCase()} risk`))));
}

function draw() {
  const d = state.report?.[direction];
  if (!d) return $("#report").replaceChildren(el("div", {className: "best"}, el("div", {}, el("strong", {}, "First scan is running"), el("p", {}, "This takes a minute or two. The page fills in by itself."))));
  if (direction === "bargains") return drawBargains(d);
  const [best, ...more] = d.flips, out = [];
  if (best) out.push(el("div", {className: "best notice"}, icon(best), el("div", {},
    best.big ? el("p", {}, bigTag()) : "", el("strong", {}, itemName(best), " ", direction === "to_horde" ? [money(best.total), ` on ${best.units}`] : [money(best.net), " each"]), plan(best))));
  else out.push(el("div", {className: "best"}, el("div", {}, el("strong", {}, "No good flips right now"), el("p", {}, "Nothing in this scan passed every rule."))));
  if (d.flips.length) out.push(el("h2", {}, more.length ? `${d.flips.length} flips, safest first` : "Details"), table(d.flips.slice(0, 10)));
  if (d.recent.length) out.push(el("h2", {}, "Flips from the last 24 hours, rechecked"),
    el("p", {className: "quiet"}, `${state.report.scans_kept} of 24 hourly scans kept so far. `
      + (direction === "to_horde" ? "Each bar is an hour, newest on the right. Filled means the price gap paid at least 4%." : "")),
    sortMenu(direction + "/recent", RECENT.filter(c => direction === "to_horde" || c.label !== "Hours it paid"), true),
    el("div", {className: "recent"}, sorted(d.recent, direction + "/recent", RECENT).map(recent)));
  if (d.near.length) out.push(el("h2", {}, "Just missed, not flips"),
    el("ul", {className: "near"}, d.near.map(n => el("li", {}, icon(n), el("span", {}, itemName(n), ": ", money(n.buy), " to ", money(n.sell), `, ${Math.round(n.sold || 0).toLocaleString("en")} sold a day. ${upper(n.drop[0])}.`)))));
  $("#report").replaceChildren(...out);
}
function drawBargains(d) {
  const n = d.items.length;
  $("#report").replaceChildren(
    el("h2", {}, n ? `${n} items at least 10% cheaper on Blackwater` : "Nothing is 10% cheaper on Blackwater right now"),
    el("p", {className: "quiet"}, "Cheaper than both Horde and Alliance, with 10 or more sold a day. Biggest discount first. A big discount is not always a good buy, so check the last column."
      + (d.found > n ? ` ${d.found - n} smaller discounts are not shown.` : "")),
    n ? table(d.items) : "",
    n ? el("p", {className: "quiet"}, "Flip: passes every rule. Bulk only: pays 1g or more, but only if you buy a lot. Count first: cheap ones exist, but the scan cannot tell how many. Avoid: likely to lose money.") : "");
}
function drawStatus() {
  const r = state.report, notes = [];
  if (r) {
    const stale = Date.now() / 1000 - r.scan_ts > 7200;
    $("#freshness").textContent = `Prices from ${clock(r.scan_ts)}, ${age(r.scan_ts)}` + (state.scanning ? ". Scanning now…" : "");
    if (stale) notes.push("These prices are over 2 hours old, so treat them as unconfirmed.");
    if (r.mixed) notes.push("The auction houses were scanned at different times.");
    $("#sources").textContent = `TSM region sales figures from ${clock(r.tsm_ts)}. Also used: WoW Forever Exchange, timesaver.gg price levels, GoldScout. All flips are to confirm in game. This scan downloaded ${(r.download.bytes / 1e6).toFixed(1)} MB in ${r.download.requests} requests.`;
  } else $("#freshness").textContent = "Waiting for the first scan";
  if (state.error) notes.push(`The last update failed and will be tried again. ${state.error}`);
  if (state.offline) notes.push("Cannot reach your server. Showing the last list it sent.");
  $("#notice").hidden = !notes.length;
  $("#notice").textContent = notes.join(" ");
}

/* Check a price */
const checkKind = () => direction === "to_blackwater" ? "to_blackwater" : "to_horde";      // bargains are sold on Horde
function setDirection(d) {
  direction = d;
  history.replaceState(null, "", d === VIEWS[0] ? location.pathname : "#" + d);
  document.querySelectorAll("nav button").forEach(b => b.setAttribute("aria-pressed", b.dataset.direction === d));
  document.querySelectorAll("[data-for]").forEach(l => { l.hidden = l.dataset.for !== checkKind(); l.querySelector("input").disabled = l.hidden; });
  form.reset(); $("#verdict").replaceChildren();
  if (state) draw();
}
function prefill(r) {
  form.reset(); form.item.value = r.name; $("#verdict").replaceChildren();
  $("#check").scrollIntoView({behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
  form.blackwater.focus({preventScroll: true});
}
form.addEventListener("submit", async e => {
  e.preventDefault();
  const button = form.querySelector("button"), q = new URLSearchParams(new FormData(form));
  q.set("direction", checkKind()); button.disabled = true;
  let out;
  try {
    const res = await fetch("api/check?" + q), r = await res.json();
    if (!res.ok) out = el("p", {className: "risk2"}, r.error);
    else {
      const skip = r.drop.length > 0;
      out = el("div", {className: "best"}, icon(r), el("div", {}, el("strong", {className: skip ? "risk2" : "risk0"}, skip ? "Skip " : `Buy up to ${r.units} `, itemName(r)),
        skip ? el("p", {}, upper(r.drop.join(", ")) + ". Profit each: ", money(r.profit), ". Worth it only at ", money(r.max_buy), " or less.") : plan(r),
        skip ? "" : el("p", {}, "Profit: ", money(r.total ?? r.net), r.total == null ? " each after likely lost deposits." : " in total."),
        el("p", {className: "quiet"}, r.warn.map(w => upper(w.text)).join(". "))));
    }
  } catch { out = el("p", {className: "risk2"}, "Cannot reach your server."); }
  $("#verdict").replaceChildren(out); button.disabled = false;
});

async function refresh() {
  try {
    const res = await fetch("api/report");
    if (!res.ok) throw 0;
    state = await res.json();
  } catch { state = {...(state || {}), offline: true}; }
  const key = String(state.report?.built);
  if (key !== shown) { shown = key; draw(); }     // redraw only when there is a new list
  drawStatus();
  clearTimeout(refresh.timer);
  refresh.timer = setTimeout(refresh, state.report && !state.offline ? 60000 : 10000);
}
document.querySelectorAll("nav button").forEach(b => b.addEventListener("click", () => setDirection(b.dataset.direction)));
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
setDirection(direction);
refresh();
