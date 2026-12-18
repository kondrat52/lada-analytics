# LADA, SportNinja and the roster files

## LADA's public API (`https://api.ladaseattle.com/api/v1`)

| Call | Gives |
|---|---|
| `team/<lada_team_id>` | the team's name |
| `team/<id>/game/next/30` | upcoming games: id, date, opponent, `playHome`, `rinkName`, planned `lines` (LADA player ids) |
| `team/<id>/game/last` | only the single most recent game: id, date, score, `boxscoreLink` (no `last/5`) |
| `game/<game id>` | one game: `playHome`, `rinkId`, score, `lines`, `boxscoreLink` |
| `game/<game id>/opponentGames` | the games against that opponent, with ids |
| `team/<id>/Player` | the roster, but only signed in (`lada_ids.py`) |
| `Team/<id>/Schedule/<season>`, `Season/<id>` | a whole season's schedule; needs a season id, not yet found |

Because "last" shows one game, a game published a week late would have no way to find its id. So fetch and publish
keep `teams/<slug>/lada_games.json`, every game the API has shown for the team, and publish takes `lada_game_id`
from it by date. `run_game.py schedule --team <slug>` prints that view: date, home/away, rink, id, whether a
game page exists, and the planned lines translated to jersey numbers, with any LADA id that `roster.json`
doesn't know (a player worth asking about; the lines are a plan, not attendance, and never say whose an id is).
When neither has the game (a game older than the team's last one, before the cache existed), publish probes
`game/<id>` around the ids of the other teams' games near that date: LADA hands ids out in schedule order, so
Beerteam's Sep 13 game (32949) sat four ids past Blue Wings' Sep 13 game (32945). If that fails too, look in
`opponentGames` of any game against that opponent and put the id in `game.json` as `"lada_game_id"`, then
`$PY pipeline/build_site.py`.

`lada_game_id` is what the LADA app uses to link a game to its analytics page; `opponent_name` in `game.json` (or the
team's `opponents.json`) is the name shown. LADA's exact spelling of an opponent is what finds its logo in the
app; a different spelling shows initials. The user's spelling wins for the code and name on the site.

## Player ids: `lada_ids.py`

Only the user can run it: it signs in to LADA as them (password typed hidden, never stored). Give them the exact
line, with a `cd` to the repo:

```sh
cd ~/lada-analytics && ~/.venvs/hockey/Scripts/python.exe pipeline/lada_ids.py --write <slug>
```

On the Windows PC the user's terminal is Windows PowerShell 5.1, which rejects `&&`; give them this form there:

```powershell
cd ~\lada-analytics; ~\.venvs\hockey\Scripts\python.exe pipeline\lada_ids.py --write <slug>
```

Not through the session's `!` prefix: that runs bash with no stdin, so the email prompt dies with EOFError (and the
PowerShell form above loses its backslashes there). Ask for it in the user's own PowerShell window. A sub from
another LADA team comes back "no match" (Akulov #37, Nov 15) and keeps no id; `--write` also adds every LADA roster
player missing from `roster.json`, so mark the new numbers absent in the next game unless they played.

It matches every `roster.json` player to LADA's roster by number and surname and prints same / NEW / DIFFERS /
WRONG / no match. With `--write` it adds the NEW ids and LADA's players whose numbers `roster.json` lacks (surname =
the last word of LADA's name, goalies by position, spares by Sub status), never changing what's there: fix WRONG and
DIFFERS by hand. A sub who isn't on LADA's roster gets no id. A "no match" can be a player LADA lists under
another number: put him under his jersey number with `"lada_numbers": {"<jersey>": <LADA's number>}` (Y's #87
Beregovoy is LADA's #67). A team's first game: if `roster.json` has no players, ask the user to run this first.

A player can wear different numbers on the two jerseys: Beregovoy is BEREGOVOY 87 on Y's light blue and 67 on the
white. `unknown` finds it (138 reads of 67 with his nameplate). He is in `roster.json` under both numbers with the
same LADA id, and the number he didn't wear goes on that game's absent list. `"aliases": {"87": 67}` makes 67 his
primary number: the game pages keep the number he wore, and the season table, trends page and feed totals list him
once, under 67.

Flounders own two jerseys: white with light-blue trim on Oct 4 (rinks.md) and black with light-blue and cream
stripes against Y on Oct 19, where nothing of theirs passed the white test.

## SportNinja game sheets

LADA's game record has `boxscoreLink`; its last path segment is the SportNinja game id, and SportNinja's API is
public: `https://metal-api.sportninja.net/v1/games/<id>` has both teams, the score, the periods with shots per
side, every goal (`goals`: period, clock, the shot's player id, assists), every penalty (`offenses`: player,
type, severity, minutes) and both rosters with `player_number` and `is_playing` (`/rosters` alone gives just
those). `run_game.py sheet $W` turns that into the printed sheet and `W/sheet.json`: `us` (home or visiting),
`score`, `shots` per period as `[ours, theirs]`, `goals` with `scorer` and `assists` as jersey numbers,
`penalties`, `played`, the roster numbers the sheet doesn't mark as playing, and the SportNinja and LADA ids (so
`--lada` or `--sn` is needed once at most). Before fetch the folder's name gives the team. The goals' and penalties'
video seconds come from the board's clock (`goals`, `pk`, the briefs). The user may also hand you the scoresheet PDF
from the SportNinja app; its file name is the SportNinja id ("Game #aioe8TXnLIrFmOVD scoresheet.pdf" → `sheet --sn
aioe8TXnLIrFmOVD`), so the PDF itself needn't be read. `is_playing` is the scorekeeper's and can be wrong (Y's Shakhov
#78 was marked not playing with SHAKHOV 78 on his back all game; Potepalov #15 was marked playing and never
seen; on Sep 21 Mischenko #72 was marked not playing and played from the 2nd period), so the video decides.
Check the sheet's goalie too: on TK's Oct 17 game a sub goalie, Dmitriyev #4, was marked playing and Fisenko #58 not,
while #4 is also skater Sokolov's number on our roster. Mark both #4 (Sokolov didn't play) and #58 absent, leave the
sub goalie out of `roster.json`, and tell the reviewers with `--note` that the #4 in goalie pads is our goalie. An
opponent's number can also pass our jersey test: Roadrunners' #4 ORR wears grey-white with light-blue stripes, and
his crops were most of the 88 reads of "4".
A roster number's reads can all be an opponent's: on Beerteam's Nov 14 game the 170 reads of "12" and the 80 of "54"
were Cluster Pucks' BERRY and PIZANO, whose white with navy and yellow trim passes the light-blue crop test, while our
own #54 that night was Pfeifer (the sheet's name; `roster.json` has Semenov there) in a dark green jersey the test
can't see (`references/review.md`). `absent --suggest` compares the sheet's names with roster.json's: there it calls
#54 a check (Pfeifer against Semenov), prints the plates on each played or check number's crops (BERRY x50 on #12's,
PIZAND x39 on #54's) and sheets each check's crops as `W/check_<N>.jpg`. Marking players absent no longer hands a
near-namesake's plate to someone else (`reads.RIVALS`): on that game PIZANO had become 70 name reads of #27.
A goalie can come as a skater: on Y's Nov 9 game TK's goalie Fisenko #58 (DF's spare goalie too) played forward for
Y and scored three of our four goals; he went under `subs` with his LADA id from TK's `roster.json`. Bronnikov #74,
the same night, has two LADA ids in our rosters (BW's `subs` 20353, TK's `skaters` 20411); Y took TK's.

A game LADA's schedule view doesn't show (older than the cache, or skipped in mid-season, as Doofers' Sep 27 and
Oct 4 were): publish probes ids itself, but `sheet` doesn't; it stops and asks for `--sn` or `--lada`. The ids have
mostly sat between or right after the team's cached ones (Beerteam's Oct 4 was 32973 between 32972 and 32974; LADA
R's and Y's Oct 5 right after their Sep 28 games), so try `game/<id>` there first, then next to the other teams'
games that day (Doofers' Sep 13, 32947, between Blue Wings' 32945/32946 and Beerteam's 32949).
`game/<any game's id against the same opponent>/opponentGames` lists every game against them with its id, date,
score and `boxscoreLink`. Once you have the id, `sheet $W --lada <id>` adds the game to `lada_games.json` (dated from
the record's `dayTime`) and publish finds it by date.

## The ready list (Igor's video pipeline)

Igor Shakhov's pipeline downloads a game from LiveBarn, trims it and uploads the wide cut to YouTube (whether the 4K
stream is there yet is ours to check, below). Since Dec 6, 2026 it lists those games at `GET <url>/games/ready` (bearer token; `?since=` a UTC
time ending in Z, inclusive), oldest first, each with the video's id, URL and resolution and the game's SportNinja id,
teams, date, rink and start; the contract is the private issue IgorShakhov/hockey-video-pipeline#101. It syncs Turbo
Kings and Y by itself (LiveBarn's monthly quota) and takes any other game when Igor runs `/process <SportNinja id>`
in his bot, so for a game it lacks give the user that id to pass on (`game/<LADA id>`'s `boxscoreLink`). A game is
listed once YouTube has processed it in HD; a re-upload replaces its entry with a new `video_id` and a newer `timestamp_utc`; a
video deleted only in YouTube Studio stays listed, and shows up here as a failed download (tell Igor on the issue).

`run_game.py ready` reads it and compares it with what is published (`game.json`'s `sportninja_id` and `video`) and
with the work folders' `url.txt`, so it keeps nothing between runs: NEW, in a work folder, published (hidden without
`--all`), or RE-UPLOAD when a published game's video differs. Home is the white jersey, hence its `--jersey white`;
the rink's camera class is still yours to pick. The URL and token live in `~/.claude/lada-analytics/games-ready.env`
(`GAMES_READY_URL`, `GAMES_READY_TOKEN`), never in this repo, which is public. Titles from this pipeline read
"<home> vs. <away> - 7-20PM PST - DEC 6, 2026 (Renton)"; `title` gets the team and date from them but not the
opponent, so take those from `ready`.

Once a game from the list is live on the site, `run_game.py analytics <slug> <game-id>` sends its page link back
(`POST <url>/games/<SportNinja id>/analytics` with `{"url": ...}`, the same token; his issue #106, live since Dec 7,
2026), and his pipeline writes a "Game Stats" line into the video's YouTube description. It refuses a game that isn't
in the list, one whose listed video differs from the page's (`--force`), and a page that doesn't answer yet;
`--dry-run` sends nothing. His side takes one link per game, so for a game between two LADA teams the second page's
link would replace the first: hold it until the user says which page goes in (asked Dec 7, not answered).

The first game taken from it (Blue Wings' Nov 22, processed Dec 6) taught three things. Its `resolution` said "2048p"
for a video YouTube served at 3840x1920 minutes later (the pipeline hadn't waited for 4K; Igor took it as a bug), so
check what YouTube offers whatever the list says. The trim is tight: the video opened at the opening faceoff and
ended 45 s of clock before the final horn, right after a goal, so look at `video_end.jpg` and expect
`--video-ends-early`. And its own start-of-game detection failed that day because the game began in LiveBarn's second
file (Igor's words), so a game can take longer to appear than his usual 15 minutes.

The second (Turbo Kings' Dec 6) was listed as "hd (yt-dlp probe unavailable after soak)" and was 3840x1536 on
YouTube: his cloud probe gets YouTube's bot check, so since Dec 7 it waits 30 minutes after HD and lists the game
without knowing. The check is ours since Dec 7, 2026 (the user's word; his issue #128), and he may list a game as
soon as HD is processed: before downloading, fetch and `download` look at what YouTube offers (`wait_for_4k`; 4K is
width 3840 or more, or height 2160 or more, since these panoramic uploads come out 3840x1536 and 3840x1920). For a
video of the list whose upload was 4K (`video.source_width`, `source_height`) they look again every 5 minutes and
stop 2 hours after the game was listed, saying what there is; `--no-4k-wait` takes it. When the streams can't be
listed at all (the bot check on this PC too), they go on once the game has been listed for 30 minutes. A video that
isn't in the list is taken as it is, with a line saying its size. `ready` prints the upload's size and what YouTube
has now. Before this the download took the best stream there was and fetch scaled a smaller one up without a word.

## `roster.json`

```
team, team_short, team_name      display name, short code, the official name in the LADA app
lada_team_id, site_url           LADA's team id; the site's URL
jersey                           the usual jersey ("light blue")
goalies, skaters, subs           number -> surname as on the back; subs are tagged "sub" on the site and listed
                                 apart in the feed
lada_player_ids                  number -> LADA player id
lada_numbers                     jersey number -> LADA's number, where they differ
aliases                          a player's second number -> his primary one, where he wears two (totals go
                                 under the primary number)
```

A surname two players share (a father and son) counts as a name read for neither; only their numbers tell them
apart; `absent --suggest` leaves out name reads that are pieces of a shared surname (on Doofers' Nov 15 the pieces of
TISLENOK had made Belousenko look present) and, where the reads and the sheet disagree, lists what else was read on
the same crops and tracks. New players go in before prepare (then prepare again); which part they go in changes
only the site. Players who didn't play a game are marked with `run_game.py absent`, never by editing this file.

A sub can wear a roster player's number: on Doofers' Oct 18 game Vasyliev (Turbo Kings) wore #31, Sourov's, with
VASYLIEV on the nameplate and the game sheet naming him. Solve him as that number (mark nobody absent for it; tell
the reviewers with `review --note`), and after publish add `"guests": {"31": "Vasyliev"}` to the game's
`game.json` (publish keeps it) and rebuild with `pipeline/build_site.py`. The game page and game file show #31
Vasyliev, tagged sub; the season table, trends and feed give him his own row, off Sourov's totals. A guest carries a
name only: Beerteam's Nov 14 `"guests": {"54": "Pfeifer"}` left his row's `lada_player_id` null, though LADA has him
as 20433 (README's TODO). The sheet can
also list a goalie under LADA's number with a digit added (#290 for Wheeler, roster #0 with LADA number 29), which
`absent --suggest` then proposes as absent: keep him.

`opponents.json` maps the opponent code to the full name. `lada_games.json` is the API cache above; commit it
with the game.

## A game between two LADA teams

"2026/09/28 LADA R vs LADA Y" was both teams' game, and the user wanted it on both sites. Neither team's schedule
view had it; probing found R's 32965 and Y's 32967, two ids apart, with one SportNinja sheet between them (`sheet
--lada` for each, which also adds the game to that team's `lada_games.json`). Each team goes into the other's
`opponents.json` (`R` = "LADA R", `Y` = "LADA Y", LADA's names). Detection doesn't depend on the jersey, so one fetch
serves both:

1. Fetch for the light-blue team (the default jersey) and carry it through as usual.
2. Make the other folder by hand: hard links (`ln`) to `video.webm`, `audio.m4a`, `frame600.png`, `video_info.json`,
   `url.txt`, `scoreboard.npy` and `sb.jpg`; copies of `full/dets.csv`, `full/boards_poly.npy`, `full/ov/` and
   `full/log.txt`; and `full/rink.json` with its team, rink, jersey and bench. Without `log.txt` the OCR workers
   crash at once and `jersey` still reports "done" with no reads (check that `full/ocr_*.csv` exist and aren't empty:
   a worker writes its csv with its first read, so one that crashed at once leaves none). Then
   `run_game.py jersey $W2 "white vs light blue"` cuts its crops and OCRs them: 22 minutes of decoding for a
   66-minute video, so start it the moment fetch is done.
3. Shared: the periods (each team's own `net`, so swapped), the scoreboard, the shots (pairs reversed, `us`
   flipped), the goals and their clips (cut once, copied into the other site's `games/<id>/clips/`; `for`/`against`
   swapped, `scorer` and `assists` only on the team's own goals). Each team's `pk` is its own; a penalty is
   on both pages, as ours on one (`penalty-<n>`, following the labeled player) and as theirs on the other
   (`penalty-opp-<n>`, following the detections at the checker's `spot`).

The jerseys are one LADA design in two colours, and each passes part of the other's test. R's white with blue numbers
passed Y's light-blue crop test (Y's `unknown` listed #84, #66, #36, #10, #64 with R's nameplates; tracking was fine).
Y's light blue with white numbers and trim passed the plain white test on 9% of torsos and made 174 review sheets for
R; `white vs light blue` brought that to 114. Both `--opp` texts said any jersey of the other colour is an opponent
whatever its number: both teams have a #70 and a #12, and #11 Belousenko is on both rosters. R's sheet also had
Shikhanov #70 and Shachak #92 not playing, while their nameplates were read all game.

## A new team

1. `teams/<slug>/roster.json` copied from another team's with empty `skaters`, `subs`, `goalies` and
   `lada_player_ids`, the names, `lada_team_id` and `site_url` changed; `opponents.json` as `{}`.
2. The user runs `lada_ids.py --write <slug>` to fill the players in.
3. `build_site.py` gives it a site and an empty feed; publish rebuilds every team so the root page and the team
   menus list it.
4. Before its first game, check its jersey colour on a frame against `rink.JERSEYS`.
5. The LADA app shows the team's games once its feed URL (`<site_url>api`) is in the app's `shiftSheetFeeds`.

## A team that isn't LADA's, and a game without a sheet

Sno-King Black Sheep (a youth team; a LADA player's son plays there), Dec 4, 2026, slug `mlhzpvuv`: the one so far.

- `roster.json` with `"unlisted": true`, no `lada_team_id`, a random slug: the root page and every team menu leave
  it out, its pages carry `noindex` and the eyebrow "Game analytics", and its link goes to no feed and never to
  `analytics`. The repo is public, so its files are still visible there: say so to the user.
- Numbers only: every roster name is `""` (the players are children); the page then shows no "(name?)". The
  nameplates the reviewers read stay out of the repo, the notes and anything sent outside.
- No sheet: write `$W/sheet.json` by hand from the arena board (`sb.jpg`, zooms at each change of score or penalty
  panel): `score`, `shots` per period, `played`, `period_lengths`, each goal with its period and clock and
  `"scorer": null`, each penalty with its clock, number and `"minutes"`. `goals --brief` then asks the goal checker
  for `scorer_seen` and a numbers-only `desc`; copy its scorers and assists into `sheet.json` before
  `highlights --write`. The board's penalty number can be wrong (it showed #13 for #72's): the penalty checker's
  `sat` says who served, and `sheet.json` takes that number.
- Youth periods: `"period_len"` in `$W/full/rink.json` (780 for 13:00), then `python pipeline/clock.py $W`; minors
  of 1:30 are `"minutes": 1.5`.
- `--jersey dark` passes the bench crowd, coaches and some referees: 404k crops, half the review rows "?", a first
  solve with 41 windows, 17 after one round of checkers and 5 after two (166 spans). Budget three hours, not two.
- A penalty checker's `desc` about a play after the horn is worth one zoom: it had ours "shoving their goalie" in
  what was our own crease.
- The user's review moved three things the checkers had passed: the 4-0 scorer (#4, picked because the huddle formed
  around him, had come in last from the point; a second checker told to follow #4 and the scorer by eye settled on
  #40 in 7 minutes), and two penalties whose infraction came 3 to 4 s before the whistle (a referee's arm already up
  on the frames means the spot is earlier: tile the 5 s before it wide, then zoom).
