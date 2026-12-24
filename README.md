# LADA Analytics

Game analytics for LADA's rec hockey teams: scores, shifts, ice time and average shift length for every skater, measured from the wide-cut game video on YouTube.

| Team | Folder | Site |
|---|---|---|
| LADA Turbo Kings (LADA team 24) | `teams/tk/` | https://analytics.ladaseattle.com/tk/ |
| LADA Blue Wings (LADA team 10) | `teams/bw/` | https://analytics.ladaseattle.com/bw/ |
| LADA Beerteam (LADA team 5) | `teams/bt/` | https://analytics.ladaseattle.com/bt/ |
| LADA Doofers (LADA team 17) | `teams/df/` | https://analytics.ladaseattle.com/df/ |
| LADA Y (LADA team 20) | `teams/y/` | https://analytics.ladaseattle.com/y/ |
| LADA R (LADA team 2) | `teams/r/` | https://analytics.ladaseattle.com/r/ |

## What's here

| Path | What it is |
|---|---|
| `docs/` | The published sites (GitHub Pages today, moving to S3 + CloudFront: `infra/site.yml`): each team's in `docs/<slug>/`, with game pages, a trends page (`trends.html`) and a JSON feed in `api/`, and a list of the teams at the root. Generated; don't edit by hand. |
| `API.md` | The JSON feed for apps (e.g. the LADA app): URLs, fields, conventions. |
| `api/` | The API beside the feed, `https://analytics.ladaseattle.com/api/v1/` once the site has moved: one player across teams, his clips, leaderboards, a team against one opponent, search. `CONTRACT.md` is its specification, `openapi.json` its description for clients, `app.py` the Lambda function, `store.py` the DynamoDB table's keys; tests in `api/tests/` (`python -m pytest api/tests -q`). |
| `infra/` | The AWS side as CloudFormation: `site.yml` (the bucket and the CloudFront distribution the site is served from), `api.yml` (the table, the function, the HTTP API), `deploy-ignore.txt` (drafts in `docs/` that a deploy leaves off the site). |
| `teams/<slug>/games/<date>-vs-<opp>/` | One folder per game: `game.json` (periods, penalty kills, video link, notes) and `shifts.csv` (one row per shift). |
| `teams/<slug>/roster.json` | Jersey number → surname, LADA player ids, team name, LADA team id and where its site goes. Add new players here. |
| `teams/<slug>/opponents.json` | Opponent code → full name. |
| `teams/<slug>/lada_games.json` | The team's games as LADA's API has shown them (ids, home/away, rink, lines, scores); the pipeline keeps it current and takes each game's LADA id from it. |
| `pipeline/` | The scripts that turn a game video into `shifts.csv`, and `build_site.py`, which renders `docs/`. They work on one team at a time, picked by `TEAM` (`tk` unless set). `regress.py` re-solves every archived game and diffs the published sheets, for checking a pipeline change; `backfill.py` brings every published game up to what publish now writes (stoppages after goals, time in offence and defence, roles and positioning) from its archived work folder, and rebuilds the sites. |
| `pipeline/deploy.py`, `load_db.py`, `deploy_api.py` | Publishing to AWS: upload `docs/` and check the live page; load a game into the API's table; create or update the API itself (an administrator's sign-in). |
| `pipeline/dns.py` | The name's DNS zone in Route 53: `show`, `serve pages\|cloudfront`, `validation`. `serve cloudfront` is the switch of the site to AWS, run only on the owner's word (profile `lada-admin`). |
| `RUNBOOK.md` | The manual steps behind the skill, for debugging or running by hand. |
| `WINDOWS.md`, `setup_windows.ps1` | Setting up a Windows PC with an NVIDIA GPU to run the pipeline (one command). |
| `.claude/skills/process-game/` | The Claude Code skill for the weekly run. |
| `MEASURED.md` | What the pipeline's parts cost, what was tried and dropped, and what is still open: read it before changing the pipeline. |

## Adding a game

The weekly run is driven by Claude Code. Open this repo and run the project skill:

> /process-game https://youtu.be/XXXXXXXXXXX vs RR

for Turbo Kings, or name the team: `/process-game https://youtu.be/XXXXXXXXXXX bw vs DB`.

The skill (`.claude/skills/process-game/SKILL.md`, with its `references/`) reads the SportNinja game sheet, asks for
the opponent, and runs `pipeline/run_game.py`: fetch → goals --brief (the goal and penalty checkers, beside the next
steps) → pk → absent → prepare → review → solve, and highlights once the checkers are back → gaps, round by round →
clips → publish, with the shot maps (`shotmap.py`) and the save clips (`saves.py`) beside them. The by-eye work goes
to subagents on briefs the code writes. Only the highlights' confirmation and the push wait for you.

A game takes a median 109 minutes from start to "ready to publish" on the Windows PC (65 to 149 on the 14 games of Nov
1 to 18, 2026), and a few hours more on an M-series Mac; `MEASURED.md` has it by stage.

On a Windows PC with an NVIDIA GPU, detection runs on CUDA in 12 to 17 minutes, against about two hours on the Mac. To
set one up, run this in PowerShell; `WINDOWS.md` has the details and the steps by hand:

```powershell
irm https://raw.githubusercontent.com/kondrat52/lada-analytics/main/setup_windows.ps1 | iex
```

To rebuild the sites after editing a game's files or a roster (`TEAM=bw` for one team only):

```sh
python pipeline/build_site.py
```

## Adding a team

1. `teams/<slug>/roster.json`: copy another team's, empty its `skaters`, `subs`, `goalies` and `lada_player_ids`
   (`{}`), and change the team name, `team_short`, `lada_team_id` (LADA's public `https://api.ladaseattle.com/api/v1/Team/<id>` gives a team's name)
   and `site_url` (`https://analytics.ladaseattle.com/<slug>/`). `teams/<slug>/opponents.json`: `{}`.
2. Players and LADA player ids: `python pipeline/lada_ids.py --write <slug>` (several slugs at once is fine). It signs
   in to LADA as you (LADA has to show you the team's roster) and fills in `skaters`, `subs` (LADA's Sub status),
   `goalies` (LADA's Goalie position) and `lada_player_ids`; the surname is the last word of LADA's name, so check
   them against the jerseys. It never changes what's already there. A spare who isn't on LADA's roster goes under
   `subs` by hand (the team's SportNinja roster has them; screenshots work). A player LADA lists under another number
   than his jersey's (Y's #87 Beregovoy is #67 on LADA) goes under his jersey number, with `"lada_numbers": {"87": 67}`
   so `lada_ids.py` matches him and doesn't add LADA's number. A player who wears two numbers (Beregovoy wears 67
   on the white jersey) is under both, with the same LADA id, and `"aliases": {"87": 67}` lists him once, under 67,
   on the season table, trends page and feed. Without `--write` it only compares.
3. `python pipeline/build_site.py`: the team gets its site, listed at the root, and its feed (empty until the first
   game) right away.
4. Process a game with `--team <slug>`. Check the jerseys and benches on a frame first: `rink.py` knows our two
   jerseys (light blue, white with blue trim) and each rink's benches.
5. The LADA app shows a team's game analytics once its feed URL (`<site_url>api`) is in `shiftSheetFeeds` in the
   app's `lib/src/shared/api_constants.dart`, keyed by LADA team id, and that app version is released.

## How the numbers are made

1. Detect every person on the rink in the 4K video (YOLO, 8 fps) and split teams by jersey color.
2. Track our skaters frame to frame, and read jersey numbers and names from close-up crops (OCR).
3. Check uncertain or swapped tracks by eye against a reference card of each player's gear.
4. Solve for who is on the ice every second, assuming 5 skaters (4 on a penalty kill), with changes happening at the bench.
5. Clean up: gaps under 15 s are merged, and hops under 20 s don't count as shifts.
6. Estimate stoppages from player motion (a still faceoff setup, then the puck-drop burst) for live play time.
7. Find goals and penalties from the game sheet and the board's period clock, pin each down by eye, and cut zoomed
   highlight clips with a virtual camera that follows the play or a chosen player. A goal inside an estimated
   stoppage moves that stoppage's start to just after the goal: the players slow down before the whistle, so the
   motion estimate starts it too early (209 of 304 goals on the 49 archived games fell inside one, a median 7 s after
   its start).
8. Map every detection onto the ice in feet through the rink's camera calibration (`pipeline/rinkcam.py`). Where the
   play is each second is the median position of everyone detected on the ice (6 or more): time in offence is live
   play with it past their blue line, time in defence behind ours (`pipeline/zones.py`). A rink without a calibration
   falls back to thirds of the camera picture, which reach past the blue lines and count 4 to 8 points more time in
   both ends; the trends page draws those games as rings.
9. Each skater's role in a game, from his tracked positions (`pipeline/positioning.py`): over live play outside our
   penalty kills (our power plays included) with 4 or more of ours tracked, the share of the time he was one of our
   two deepest. D at 0.6 and up, F at 0.4 and under, no role in between. The game page tags it.
10. Positioning, season numbers only (a single game doesn't repeat well enough): for defensemen their side, from the
    share of their time on the left side with the play in our end (worked out for each end of the camera picture and
    averaged, since the camera puts a skater on one side more at one end), and with the play in their end the share
    inside their blue line and the share 15 ft or more past it; for forwards their depth with the play in our end, the
    share as our highest forward in their end, goal side of the play on rushes against, their lane with the play in
    their end (the share in the left and in the right third of the ice, each end of the picture averaged) and, with
    the play in our end, the share outside our blue line and the share low in our zone (from the tops of the circles
    down). Each game keeps the seconds they rest on; the trends page shows the average of his games in a role, for a
    skater with 4 or more games in it: a small rink per defenseman and per forward, its bands and lanes shaded by the
    share of his time there, and a table of the forwards' other numbers.

Ice time is real elapsed time on the ice, including stoppages; live play time comes from the stoppage estimate.

## What is open

`MEASURED.md` has the items that used to be the TODO here, under the same numbers: what was measured, made and
dropped, and what is still open (the reviewers' effort level, read counts on a republish, a guest's LADA id, `trace
--apply` on a new game).
