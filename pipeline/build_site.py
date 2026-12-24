"""build_site.py : render docs/ (GitHub Pages) from each team's teams/<slug>/games/*/game.json + shifts.csv, into
the team's site folder docs/<slug>/.
<site>/index.html            season totals (sortable) + list of games
<site>/games/<id>/index.html one analytics page per game
<site>/api/*.json            JSON feed for apps (see build_feed.py / API.md)
docs/index.html              the teams, linking to their sites (only when building every team)
Builds every team, or only $TEAM when it is set. A team without games yet gets a page saying so and an empty feed,
so an app can list its feed before the first game."""
import os, sys, json, glob, html, subprocess

if not os.environ.get("TEAM"):   # each team in its own process: roster.py holds one team's names
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from roster import REPO, teams, listed, site_of, final_score
    for slug in teams():
        subprocess.run([sys.executable, os.path.abspath(__file__)], env=dict(os.environ, TEAM=slug), check=True)
    open(f"{REPO}/docs/.nojekyll", "w").write("")
    def record(t):
        """A team's number of games and its W–L(–T) record."""
        r = [final_score(json.load(open(f, encoding="utf-8")), t)["result"]
             for f in glob.glob(f"{REPO}/teams/{t}/games/*/game.json")]
        return len(r), f"{r.count('W')}–{r.count('L')}" + (f"–{r.count('T')}" if r.count("T") else "")
    played = sorted(((t, *record(t)) for t in listed()),
                    key=lambda tn: (not tn[1], tn[0] != "tk", site_of(tn[0])[0]))   # Turbo Kings first, no games last
    links = "\n".join(f"<li><a href='{t}/'><span class='t'>{html.escape(site_of(t)[0])}</span>"
                      f"<span class='d'>{f'{n} game' + ('' if n == 1 else 's') + f' · {rec}' if n else 'No games yet'}"
                      f"</span></a></li>"
                      for t, n, rec in played)
    # the home page and the page a missing address gets (GitHub Pages and CloudFront both serve /404.html)
    page = lambda title, body, robots="": (f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{title}</title>{robots}
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Big+Shoulders+Display:wght@700;800&family=Barlow:wght@400;500;600&family=Barlow+Condensed:wght@500;600&display=swap">
<style>
/* the colours are the game page's (report_template.html): the LADA jersey's */
:root {{ --ice:#f2f6fc; --board:#fff; --ink:#0b2452; --muted:#566a8c; --rule:#d2deef; --team:#2466b8; --redline:#c8323c;
  --display:"Big Shoulders Display","Arial Narrow",sans-serif; --body:"Barlow","Helvetica Neue",Arial,sans-serif; --data:"Barlow Condensed","Arial Narrow",sans-serif; }}
@media (prefers-color-scheme: dark) {{ :root {{ --ice:#07122a; --board:#0d1f42; --ink:#e8effa; --muted:#93a7c6; --rule:#1f3a66; --team:#7db2f2; --redline:#ef6a72; color-scheme:dark; }} }}
* {{ box-sizing:border-box; }} body {{ margin:0; background:var(--ice); color:var(--ink); font:400 16px/1.5 var(--body); }}
.wrap {{ max-width:960px; margin:0 auto; padding-inline:20px; padding-block:28px 56px; display:grid; gap:28px; }}
header {{ border-bottom:3px solid var(--redline); padding-bottom:14px; display:grid; gap:6px; }}
.eyebrow {{ font:600 13px/1.2 var(--data); letter-spacing:.12em; text-transform:uppercase; color:var(--muted); }}
h1 {{ font:800 clamp(34px,6vw,56px)/.95 var(--display); margin:0; }}
ul {{ list-style:none; margin:0; padding:0; display:grid; gap:8px; }}
ul a {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:baseline; gap:4px 16px; padding:12px 14px; background:var(--board); border:1px solid var(--rule); border-radius:4px; color:var(--ink); text-decoration:none; }}
ul a:hover, ul a:focus-visible {{ border-color:var(--team); outline:none; }}
.t {{ font:700 22px/1.1 var(--display); }} .d {{ font:500 15px/1.3 var(--data); letter-spacing:.04em; color:var(--muted); }}
p.note {{ color:var(--muted); margin:0; max-width:70ch; }} header p.note {{ max-width:none; text-wrap:balance; }}
</style></head><body><div class="wrap">
{body}
</div></body></html>""")
    open(f"{REPO}/docs/index.html", "w").write(page("LADA Analytics", f"""<header><div class="eyebrow">LADA Seattle · Rec hockey</div><h1>Analytics</h1>
<p class="note">Scores, ice time and shifts for every skater, measured from each week's wide-cut game video.</p></header>
<ul>{links}</ul>"""))
    open(f"{REPO}/docs/404.html", "w").write(page("Page not found · LADA Analytics", """<header><div class="eyebrow">LADA Seattle · Rec hockey</div><h1>Page not found</h1>
<p class="note">Nothing lives at this address.</p></header>
<ul><li><a href="/"><span class="t">LADA Analytics</span><span class="d">All teams</span></a></li></ul>""",
                                               '<meta name="robots" content="noindex">'))
    sys.exit()

import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_report import build
from build_feed import season_table, game_doc, write_feed
import build_trends
from roster import (ALIASES, TEAM, SLUG, GAMES_DIR, SITE_DIR, NOINDEX, CLUB, opponent_name, guest_key, number_of, name_of,
                    is_sub, final_score)

fmt = lambda s: f"{int(round(s)) // 60}:{int(round(s)) % 60:02d}"

games, allsh, docs, pm = [], [], {}, {}   # pm: season +/- per player key
for gd in sorted(glob.glob(f"{GAMES_DIR}/*/")):
    game, A, data = build(gd, f"{SITE_DIR}/games/{os.path.basename(os.path.normpath(gd))}/index.html")
    docs[game["id"]] = game_doc(game, A, data["players"], data["highlights"])
    for p in data["players"]:
        k = guest_key(p["num"], game)
        pm[ALIASES.get(k, k)] = pm.get(ALIASES.get(k, k), 0) + p["plus_minus"]
    A = A.assign(game=game["id"], player=[ALIASES.get(k, k) for k in (guest_key(p, game) for p in A.player)])
    # shifts cut off by the recording ending mid-play don't count as short shifts
    cut = game["periods"][-1]["end"] if game.get("video_ends_early") else None
    A["cut"] = (A.t1 >= cut - 1) if cut else False
    games.append(game); allsh.append(A)
season = season_table(pd.concat(allsh)).assign(plus_minus=pd.Series(pm)) if games else pd.DataFrame()


def cell(v, text=None):
    """td with a numeric sort key; missing values sort last."""
    ok = v == v and v is not None and not (isinstance(v, float) and np.isinf(v))
    return f"<td data-v='{float(v) if ok else ''}'>{text if text is not None else (v if ok else '–')}</td>"


signed = lambda x: ("+" if x > 0 else "−" if x < 0 else "±") + str(abs(int(x)))
sub_tag = lambda p: "<span class='sub'>sub</span>" if is_sub(p) else ""
rows = "\n".join(
    f"<tr><td class='l num' data-v='{number_of(p)}'>{number_of(p)}</td><td class='l name' data-v='{html.escape(name_of(p))}'>"
    f"{html.escape(name_of(p))}{sub_tag(p)}</td>{cell(int(r.gp))}{cell(int(r.shifts))}{cell(r.toi, fmt(r.toi))}"
    f"{cell(r.toi_gp, fmt(r.toi_gp))}{cell(r.play if r.play > 0 else None, fmt(r.play) if r.play > 0 else '–')}"
    f"{cell(int(r.plus_minus), signed(r.plus_minus))}{cell(r.avg, fmt(r.avg))}{cell(r.longest, fmt(r.longest))}"
    f"{cell(r.shortest if r.shortest == r.shortest else None, fmt(r.shortest) if r.shortest == r.shortest else '–')}</tr>"
    for p, r in season.iterrows())


def score_tag(g):
    """W/L/T and the score on a game card; a score from the video alone (no game sheet or LADA score) gets a *."""
    sc = final_score(g)
    return (f"<span class='sc'><span class='res {sc['result']}'>{sc['result']}</span>"
            f"<span class='n'>{sc['gf']}–{sc['ga']}{'' if sc['official'] else '*'}</span></span>")


cards = "\n".join(
    f"<li><a href='games/{g['id']}/'><span class='d'>{html.escape(g['eyebrow'])}</span>"
    f"<span class='t'>vs {html.escape(opponent_name(g))}</span>{score_tag(g)}</a></li>"
    for g in sorted(games, key=lambda g: g["date"], reverse=True))
unofficial = ("<p class='note'>* Goals on video: the game sheet has no final score yet.</p>"
              if any(not final_score(g)["official"] for g in games) else "")

SORT_JS = """<script>
// sort the season table by any column; numbers compare by their data-v key, missing values always last
(() => {
  const t = document.getElementById("season"), ths = [...t.tHead.rows[0].cells], body = t.tBodies[0];
  let col = 5, dir = -1;
  const sort = () => {
    const text = ths[col].dataset.text;
    const rows = [...body.rows].sort((a, b) => {
      const x = a.cells[col].dataset.v, y = b.cells[col].dataset.v;
      if (x === "" || y === "") return (x === "") - (y === "");
      return (text ? x.localeCompare(y) : x - y) * dir;
    });
    rows.forEach(r => body.appendChild(r));
    ths.forEach((th, i) => th.setAttribute("aria-sort", i === col ? (dir < 0 ? "descending" : "ascending") : "none"));
  };
  ths.forEach((th, i) => {
    const go = () => { dir = col === i ? -dir : (i < 2 ? 1 : -1); col = i; sort(); };
    th.addEventListener("click", go);
    th.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
  });
})();
</script>
"""

main = (f"""<section><h2>Games</h2><ul class="games">{cards}</ul>{unofficial}</section>
<section><h2>Season</h2><div class="tablebox"><table id="season"><thead><tr><th class="l" tabindex="0">#</th><th class="l" tabindex="0" data-text="1">Player</th><th tabindex="0">GP</th><th tabindex="0">Shifts</th><th tabindex="0">Ice time</th><th tabindex="0" aria-sort="descending">Per game</th><th tabindex="0">Live play</th><th tabindex="0" title="Goals for minus goals against while on the ice (goals on video)">+/−</th><th tabindex="0">Avg shift</th><th tabindex="0">Longest</th><th tabindex="0">Shortest</th></tr></thead>
<tbody>{rows}</tbody></table></div></section>""" if games else
        "<section><h2>Games</h2><p class='note'>No games yet. Games show up here once their video is "
        "processed.</p></section>")

page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{html.escape(TEAM)} Analytics</title>{NOINDEX}
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Big+Shoulders+Display:wght@700;800&family=Barlow:wght@400;500;600&family=Barlow+Condensed:wght@500;600&display=swap">
<style>
/* the colours are the game page's (report_template.html): the LADA jersey's */
:root {{ --ice:#f2f6fc; --board:#fff; --ink:#0b2452; --muted:#566a8c; --rule:#d2deef; --team:#2466b8; --redline:#c8323c; --blueline:#1f4fa3; --fade-top:#4a88d8; --fade-bottom:#174f9f;
  --display:"Big Shoulders Display","Arial Narrow",sans-serif; --body:"Barlow","Helvetica Neue",Arial,sans-serif; --data:"Barlow Condensed","Arial Narrow",sans-serif; }}
@media (prefers-color-scheme: dark) {{ :root {{ --ice:#07122a; --board:#0d1f42; --ink:#e8effa; --muted:#93a7c6; --rule:#1f3a66; --team:#7db2f2; --redline:#ef6a72; --blueline:#7fa6ea; --fade-top:#a5cbfa; --fade-bottom:#5e9ae6; color-scheme:dark; }} }}
* {{ box-sizing:border-box; }} body {{ margin:0; background:var(--ice); color:var(--ink); font:400 16px/1.5 var(--body); }}
.wrap {{ max-width:960px; margin:0 auto; padding-inline:20px; padding-block:28px 56px; display:grid; gap:28px; }}
header {{ border-bottom:3px solid var(--redline); padding-bottom:14px; display:grid; gap:6px; }}
.eyebrow {{ font:600 13px/1.2 var(--data); letter-spacing:.12em; text-transform:uppercase; color:var(--muted); }}
h1 {{ font:800 clamp(34px,6vw,56px)/.95 var(--display); margin:0; }} h1 span {{ color:var(--team); }}
@supports ((-webkit-background-clip:text) or (background-clip:text)) {{ h1 span {{ background:linear-gradient(180deg, var(--fade-top) 15%, var(--fade-bottom) 85%); -webkit-background-clip:text; background-clip:text; color:transparent; }} }}
@media (forced-colors: active) {{ h1 span {{ background:none; color:CanvasText; }} }}
h2 {{ font:700 26px/1.1 var(--display); letter-spacing:.02em; text-transform:uppercase; margin:0; }}
section {{ display:grid; gap:12px; min-width:0; }}
ul.games {{ list-style:none; margin:0; padding:0; display:grid; gap:8px; }}
ul.games a {{ display:grid; grid-template-columns:1fr auto auto; grid-template-areas:"d t sc"; align-items:baseline; gap:4px 16px; padding:12px 14px; background:var(--board); border:1px solid var(--rule); border-radius:4px; color:var(--ink); text-decoration:none; }}
ul.games a:hover, ul.games a:focus-visible {{ border-color:var(--team); outline:none; }}
ul.games .d {{ grid-area:d; font:500 15px/1.3 var(--data); letter-spacing:.04em; color:var(--muted); }}
ul.games .t {{ grid-area:t; text-align:right; }} ul.games .t, ul.games .sc {{ font:700 20px/1.1 var(--display); }}
ul.games .sc {{ grid-area:sc; font-variant-numeric:tabular-nums; white-space:nowrap; }}
@media (max-width:720px) {{ ul.games a {{ grid-template-columns:1fr auto; grid-template-areas:"d d" "t sc"; gap:2px 12px; }} ul.games .t {{ text-align:left; }} }}
.res {{ display:inline-block; width:2em; text-align:center; text-indent:.1em; font:600 12px/1 var(--data); letter-spacing:.1em; padding:3px 0; margin-right:6px; border:1px solid currentColor; border-radius:3px; vertical-align:3px; }}
.sc .n {{ display:inline-block; min-width:1.45em; text-align:right; }}
.res.W {{ color:var(--team); }} .res.L {{ color:var(--redline); }} .res.T {{ color:var(--muted); }}
.tablebox {{ overflow-x:auto; background:var(--board); border:1px solid var(--rule); border-radius:4px; }}
table {{ border-collapse:collapse; width:100%; min-width:620px; font-variant-numeric:tabular-nums; }}
th, td {{ padding:8px 10px; text-align:right; white-space:nowrap; border-bottom:1px solid var(--rule); }}
th {{ font:600 12px/1.2 var(--data); letter-spacing:.1em; text-transform:uppercase; color:var(--muted); cursor:pointer; user-select:none; }}
th[aria-sort="descending"]::after {{ content:" ▼"; }} th[aria-sort="ascending"]::after {{ content:" ▲"; }}
th:focus-visible {{ outline:2px solid var(--team); outline-offset:2px; }}
td {{ font:500 16px/1.2 var(--data); }} .l {{ text-align:left; }} td.num {{ font:800 20px/1 var(--display); color:var(--team); width:3.2em; }} td.name {{ font:500 16px/1.2 var(--body); }}
.sub {{ font:600 11px/1 var(--data); letter-spacing:.1em; text-transform:uppercase; color:var(--muted); margin-left:6px; }}
/* where the table scrolls sideways, the number and the name stay (as on the game page) */
@media (max-width:780px) {{
  #season tr > .l {{ position:sticky; left:0; z-index:1; background:var(--board); background-clip:padding-box; }}
  #season tr > .l:nth-child(2) {{ left:38px; }} #season tr > .l:nth-child(2)::before {{ content:""; position:absolute; top:0; right:0; bottom:-1px; width:1px; background:var(--rule); }}
  #season td.num {{ width:44px; min-width:44px; padding-right:4px; }}
}}
p.note {{ color:var(--muted); margin:0; max-width:70ch; }} header p.note {{ max-width:none; text-wrap:balance; }}
.eyebrow a {{ color:var(--blueline); }}
.teams {{ display:inline-flex; flex-wrap:wrap; justify-self:start; max-width:100%; margin-bottom:10px; border:1px solid var(--rule); border-radius:4px; overflow:hidden; background:var(--board); }}
.teams a {{ font:600 13px/1 var(--data); letter-spacing:.08em; text-transform:uppercase; padding:9px 14px; color:var(--muted); text-decoration:none; }}
.teams a {{ box-shadow:-1px 0 0 var(--rule), 0 -1px 0 var(--rule); }} .teams a:hover {{ color:var(--ink); }}
.teams a[aria-current="page"] {{ background:var(--team); color:var(--board); }}
.teams a:focus-visible {{ outline:2px solid var(--blueline); outline-offset:-2px; }}
</style></head><body><div class="wrap">
<header>{build_trends.team_nav("index.html")}<div class="eyebrow">{CLUB}{' · <a href="trends.html">Trends</a>' if games else ''}</div><h1><span>{html.escape(TEAM)}</span> analytics</h1>
<p class="note">Scores, ice time and shifts for every skater, measured from each week's wide-cut game video.</p></header>
{main}
</div>
{SORT_JS if games else ''}</body></html>"""
os.makedirs(SITE_DIR, exist_ok=True)
open(f"{SITE_DIR}/index.html", "w").write(page)
write_feed(SITE_DIR, games, docs, season)
build_trends.build(GAMES_DIR, SITE_DIR)
print(f"{SLUG}: built {len(games)} game(s) -> {os.path.relpath(SITE_DIR)}/ (+ api/ feed{', trends.html' if games else ''})")
