# Goals, penalties and clips

What the goal and penalty checkers do and where their rules live, what `highlights` prints and what to do about it,
the penalty-kill cases step 3 meets, `highlights.json`, and the clips.

## The goal and penalty checkers

`run_game.py goals $W --brief` writes one brief per period with goals on the sheet (`W/scratch/goals/prompt_pN.md`,
answer `pN/goals.json`) and one for all the sheet's penalties, ours and theirs (`prompt_pens.md`, answer
`pens/pens.json`), from `pipeline/goal_prompt.md` and `pen_prompt.md`. They need only fetch's output and
`periods.json` with its nets, so they run beside prepare and the review. The templates carry the rules the session
used to paste by hand: our net in that period, which side of the board we are, where to search from the second the
clock showed the sheet's time (and the other period, and a lost digit: LADA R's Sep 21 had a goal in the wrong
period, Beerteam's Sep 27 17:17 for 7:17), the board's late postings, the center faceoff that follows every goal,
the operator running the clock in a stoppage, our goalie pulled, the box trip that decides whose penalty it was, and
the fixed JSON answer. A period without a board clock read gets the earliest second the clock allows and a search on
to the period's end. The briefs name the players the sheet marks playing who aren't in `roster.json` yet, and until
`review --opp` the opponents' look comes from the jersey test's name ("white vs royal blue": royal blue jerseys). A
new rule for the checkers goes into the template.

The goal brief has the checker find the sheet's scorer first, ours or theirs, by number or nameplate, wherever he is
on the ice, and take him as the one who scored unless he is positively seen where he could not have scored from
(then `scorer_seen` is who did, and `credited_at` where the sheet's scorer was). On Beerteam's Nov 14 goal-2 and Blue
Wings' Nov 7 goal-11 the first checkers watched the crease and took the wrong player or nobody for the shooter;
the sheet's scorer had shot from the far point and the far boards. With the rule in the brief it still happened on
TK's Dec 6 goal 6: the goal checker and two clip checkers took Bronnikov #74 in the slot for the shooter, and Petrov
#18, the sheet's scorer, had skated onto a puck coming back along the far boards and swept it at the net 0.4 s
earlier, as the user's "more focus on Petrov" on the review page said. So a `scorer_seen` in the slot or at the
crease with the sheet's scorer on the far boards or at the point within a second of `t` is a question, not a
finding: look at quarter-second crops of the sheet's scorer's stick yourself before the summary asks "who scored?".
A highlight the team asks for that the video doesn't show (Olyanich's "post at the end of the 3rd" that day: no puck
seen coming off the iron in any of his shifts) takes a hand-written brief like a disallowed goal's, about 17 minutes
and 340 k tokens for a period's worth of one player's shifts; ask for the clock or the net first when the user is
at hand, and send the nearest plays as clips to pick from when they aren't. The times: **`t` is when the puck crosses the
line (in a scramble, the last jam); `shot` is the scorer's last touch at his skates; `start` (optional) is the rush,
drive, pass or rebound that began the play.** The replay starts at the earliest of 4 s before `t`, 1.5 s before
`shot` or `start`, and 2 s before `pass`. Files from before Nov 20 have the drive as `shot` and no `start`, and still
cut as before. Taking the first jam as the goal left two replays ending before the puck went in (LADA R's Nov 9 goals
4 and 5); a replay that opened after the drive (LADA R's Oct 26 opener, 5 s after Shachak's drive) is what `start` is
for; and the last touch is the scorer's, not whoever poked last in the pile (Beerteam's Oct 18 3rd: the last poke
instead of Kleiman's jam).

`goals $W --brief --only N` writes one goal's brief (`prompt_gN.md`, N the sheet's goal number, answer
`gN/goals.json`): a goal added to a finished game, or one whose scorer must be found again. After a corrected
sheet, run `sheet $W` first. Each brief records its goals' periods and clocks (`prompt_<folder>.json`), and `highlights`
finds each answer's goal by them (an older answer by its own clock, within 30 s), so the goals after an inserted one
keep their answers; it says when the numbers moved, and the new goal shows "no entry" until its `gN` answer is in.
`goals $W` alone prints the sheet's goals at the seconds the clock implies and, once prepare has made tracks, the
center-ice faceoffs and long stoppages that aren't period starts.

## What `highlights` prints, and what to do

`highlights $W` builds the entries from the answers and the sheet and prints a `!` line for whatever doesn't add up;
`--write` writes `highlights.json`, replaces `pk`'s kills with the penalty checker's, and logs an `off` span for a
player boxed without a kill (not where an `off` of his is already); a new kill or such an `off` cuts its seconds out
of the player's `on` spans, printed and logged as `span` does. Each answer goes in once (`scratch/goals/applied.json`,
as for `pk --write`'s proposals): run again, it leaves alone a kill or `off` that a later span or a hand edit has cut,
and applies only an answer that changed. A `gN/goals.json` wins over the period's answer for its goal; any other
two answer files for one goal (a hand-named `p2b/` beside `p2/`) get a `!` line saying which it takes, the last in
sort order. It keeps hand edits to an existing file: `scratch/goals/generated.json` records what it wrote, matched
by the sheet's goal (its period and clock) or penalty number, so a goal whose time moves stays one entry, and an entry deleted
by hand stays deleted (take its record out of `generated.json` to have it back).

- **Our scorer and assists are always the sheet's.** A checker who saw someone else put it in (`scorer_seen`) goes to
  the user: ask them to check with the team, and change the credit only on their word. The sheet has been wrong
  (Doofers' Sep 27 credited Babkin, who wasn't on the ice; Y's Oct 19 Yafunyaev, who sat on the bench while Lisitsyn
  scored), and so has a frame check (Beerteam's Sep 27 read Kleiman for Shikhanov, both on the ice). The lineup check
  then keeps listing the credited player as off the ice, which is expected; the clip follows the track at `shot`,
  whatever its label. When the clip checker sees a shooter who isn't the credited scorer and the credited one isn't
  in the frame, it is `camera` (re-cut on the credited scorer), not a credit question.
- **An assist the team names that the sheet lacks** (TK's Oct 25: Prozhogin #61 on Belousenko's goal) goes into that
  goal's `assists` in `highlights.json` by hand, which `--write` keeps, with a note that the sheet lacks it; then
  `clips --only` that goal, since a clip frames only the credited players.
- **Theirs** carry no `scorer` or `assists` (those keys hold our numbers); the note names the sheet's scorer.
- **A goal the board counts and the sheet doesn't** isn't entered: the sheet's score stands, the notes describe it,
  and the user is asked (Blue Wings' Nov 7: the board 6-5, the sheet 5-5, corrected days later and brought in by
  `scores`). Adding it then means one hand-written `highlights.json` entry, one clip and a republish.
- **A goal not on video** (the video starts after it, as LADA R's Nov 9 did with the board at 17:23 and 1-0; or the
  recording skips, as LADA R's Sep 14 lost two minutes of the 3rd) stays out; the notes say so, and the page's score
  is the sheet's.
- **An empty-net goal** and the checker's note on our goalie leaving: an `extra` span (`span $W extra ...`).
- The goal checker's `on_ice` goes into the lineup check: a skater it read on the ice whom the solver has off becomes
  a gap window (TK's Oct 25 showed #33 in #89's place on the page before this check existed).

## Penalties

`pk` proposes our kills from the sheet and the clock (SKILL step 3); in a period without a board clock read the
proposal is ROUGH (its start only the earliest it can be) and `pk --write` leaves it out unless `--rough`. The penalty
checker's `kill` decides at `highlights --write`: [start, end] replaces the proposal; null with a reason in `why`
means no kill and takes the proposal out; "unsure", or no `kill`, keeps the proposal, and `highlights` says so.
`pk --write` skips a penalty the checker has answered. For ours the checker also gives `spot`, the penalized
player's skates at the infraction, which the penalty clip follows (on Beerteam's Nov 14 the boxes labeled #24 and
#69 were another player's at both infractions); `highlights` says where it is missing. The cases where the two part,
and what the answer then holds:

- **A bench minor** (too many players) is served by a skater: `sat` names him, and he is the kill's player.
- **Two penalties of ours at once** are two overlapping kills: the solver expects 3 skaters then.
- **A "Dbl Minor" on the sheet with 2 minutes** (Beerteam's Nov 14: the board ran 2:00 and he sat 2): `pk` takes
  the minutes and names the mismatch.
- **The sheet names the wrong player**: the box decides (Doofers' Sep 19: the sheet #31, the panel and the box #37).
- **A minor late in a period can wait for the next one** (Doofers' Sep 19: Sourov sat the first 2:00 of the 3rd, our
  box empty to the end of the 2nd), so the kill is in the 3rd only.
- **Never served**: no panel, an empty box, the player kept playing (LADA R's Sep 21, two of them). A minor at the clock
  of a power-play goal against may never be served (BW's Oct 11: #54's high-sticking never lit the panel); `pk`
  gives such a minor no kill and the brief asks.
- **Coincident minors** (one of ours, one of theirs at once): `pk` gives none. At 4 on 4 it is a kill. At 5 on 5 with
  substitutes (LADA Y's Nov 9: `skaters` missed a player and a kill cost the solver a skater for 4 minutes) the
  checker answers no kill, and `highlights --write` puts our boxed player `off` from box_in to box_out. Count both
  teams on a faceoff frame, never `skaters` alone; a gap checker who finds a listed kill played 5 on 5 reports it,
  and `gaps --apply` prints it with `!!` and the two steps: the kill out of `periods.json` by hand, and the `span ...
  off` line it gives for our boxed player.
- **A major or misconduct with a minor** can have a teammate serve the minor (LADA R's Sep 21: #10 sat #81's, and #81
  never came back, an `off` to the end; Doofers' Oct 18: Panova sat #61's while the panel said 61). A misconduct alone
  sits the player without a kill.
- **A penalty shot against us** replaces the minor, and SportNinja still lists the minor (BW's Oct 18). The panel posts
  while the clock is stopped and goes dark before the faceoff, the clock stays frozen about a minute, and all our
  skaters stand at the bench while their shooter skates in. No kill: a `ps` span (`span $W ps ...`), the infraction
  clipped as the penalty and the shot as a `"moment"` titled "Penalty shot" with the net's x as its focus. A penalty
  shot for us leaves our shooter on the ice, which `ps` doesn't model yet.
- **A long skate to the box in a stoppage** (TK's Nov 22: Ivanov from the far end, 23 s after the whistle): a gap
  checker's `on` for him until he reaches the box stays beside the kill (`gaps --apply` notes it), and the page's
  kill list then names him on his own kill (0:21), with whoever changed during the stoppage. The user had the kill
  start moved to his arrival in the box (`pk` start in `periods.json`, then solve): it costs nothing live, since the
  whole stretch is stoppage. Where nobody adds such an `on`, the whistle start stands (Sokolov's, the same game).

**The opponents' penalties are on the page too** (the team asked for them after TK's Nov 22 game). `highlights`
enters each as a penalty with `"team": "theirs"` and no `player` (that key holds our numbers, as a goal's `scorer`
does): the note opens with the sheet's player ("Hosers D's #12 Schmidt, hooking ..."; "Hosers D's bench" for a bench
minor), the page titles it "<opponent> penalty", and its clip is `penalty-opp-<their number>` (`penalty-opp-bench`;
with the second as a suffix when one player has two). It takes no kill and no span. Its `t` is the checker's
infraction, else the whistle, else the second the clock showed the sheet's time. The penalty brief asks for `spot`
on theirs as well; an answer from before Nov 23 has none, and `highlights` says so per penalty.

**A penalty the team says is the wrong play** (TK's Nov 22, Sokolov's: the clip showed a slot collision at 329, the
infraction was off a faceoff at 353): a second checker on a hand-written brief from `prompt_pens.md`'s context lines,
given the team's claim, the first answer and what the detections say (when everyone stands still, where his track
goes), told to trust neither and to find every faceoff, the first arm straight up and the whistle. Put its `t`,
`spot`, `whistle`, `kill` and `desc` into that penalty's entry in `pens/pens.json`, take any hand `spot` for the clip
out of `clip_args.json`, then `highlights --write`, `clips --only penalty-<n>` and the clip checker. The solve is
untouched unless the kill moved. The team's "before the clip" was after it: look both ways.

## `highlights.json`

```json
[{"type": "goal", "team": "for", "t": 3828, "scorer": 54, "assists": [36], "clip": "clips/goal-3.mp4",
  "poster": "clips/goal-3.jpg", "note": "3rd period, clock 9:06: in alone on the goalie, 4-2",
  "shot": [3827.5, 3010, 655], "start": [3824.0, 2400, 610], "pass": null, "on_ice": [54, 36, 12]},
 {"type": "penalty", "player": 4, "t": 3580, "clip": "clips/penalty-4.mp4", "poster": "clips/penalty-4.jpg",
  "note": "1st period, clock 3:40: 3 minutes, ended by their power-play goal at 0:38", "spot": [3580, 1720, 690]},
 {"type": "penalty", "team": "theirs", "t": 42, "clip": "clips/penalty-opp-12.mp4", "poster": "clips/penalty-opp-12.jpg",
  "note": "1st period, clock 16:40: Hosers D's #12 Schmidt, hooking near their net, our power play", "spot": [42, 640, 730]},
 {"type": "moment", "title": "3 on 0, no goal", "t": 1234, "clip": "clips/moment-1.mp4", "poster": "clips/moment-1.jpg",
  "note": "..."}]
```

`t` is seconds of video at the goal or the infraction. `shot`, `start`, `pass`, a penalty's `spot` ([t, x, y], skates
in source pixels) and `on_ice` are working keys for the clips and the lineup check; publish leaves them out of
`game.json`. A `"moment"` (a
play worth a clip that is neither goal nor penalty, as the user asked for TK's 3-on-0 on Oct 17) is written by hand:
the page lists who was on the ice for it, and it doesn't count toward goals. A user's "around 3:00 in the 1st" is
usually the clock (3:11 left, video 898), not 3:00 into the video: try both.

## Clips

`clips $W <game-id>` cuts every entry of `highlights.json` with the arguments the sessions used to type: each clip
from 12 s before `t` (for a goal, 8 s before its start, pass or shot if that is earlier) to 10 s after, the poster at
`t`. A goal closes in on the net it went into and ends with a zoomed half-speed replay, framing our credited scorer
and assists and following the checker's `shot`, `start` and `pass`; a penalty follows the track at the checker's
`spot`, else the player's labeled tracks; an opponents' penalty follows the detections' track at its `spot`
(`tracks_v1.csv` holds only ours, so `clip --opp` tracks every on-ice detection of the clip's window and writes the
one at the spot to `scratch/clips/<name>.track.csv`), else the main group; a moment follows the main group. The replay starts at the earliest of 4 s
before `t`, 1.5 s before `shot` or `start`, and 2 s before `pass`; a scorer with no track there is followed as the
puck carrier from the earlier of `start` and `pass` to the shot. Every cut and `--dry-run` first checks the camera's
path and saves the warnings in `$W/clips_check.json` (`clip`'s own among them): a shot, start or pass at an odd
time, the replay window, the scorer's track missing or someone else's at the shot, the shooter, net, passer or the
start's spot out of the frame (`start-out`), the camera on an all-but-empty net while the play is elsewhere (the
three complaints about rushes), and since Nov 19 `shooter-edge` (his skates under 0.55 of his height inside the
replay's side at the shot), `scorer-jump` (the scorer's path changing track and jumping farther than a skater can
move, twice or more inside the replay), `player-jump` (a penalty's camera changing bodies), `spot-track` (no track
within 200 px of a spot) and `tracks-file` (a trace under `scratch/` too big for archive to keep). Look at every
warning before cutting and fix it or note why it stands. Doubts about
the solver's labels are printed as `clip note:` lines, not counted, and go to the clip checker. On the last approved
cut of 221 clips in 30 games 16 warned before these checks and 20 after (five gained one, among them Beerteam's Nov
14 goal-1's final cut, whose spot had been moved 52 px off his skates by hand); both bad first cuts of November
(Beerteam's Nov 14 goal-1, Blue Wings' Nov 7 goal-11, Charnysh's) had none before and warn now. A checker's shot on
the wrong player (Blue Wings' goal-11's second cut) shows in no check: only the briefs address it. The cut writes a
contact sheet per clip (`W/scratch/clips/<name>.jpg`) and the checker's brief; `clipsheet <mp4> <out.jpg> --from <s>
--to <s> --step 0.25` tiles any stretch closer. Clips land in the team site's `games/<id>/clips/`, about 5 MB each,
with the recording's sound where it has any.

The clip checker's brief is round N's `scratch/clips/prompt.rN.md`, its answer `answers.rN.json`, and
`prompt.rN.json` keeps the round's clip times. Each problem carries a kind: `camera` (the replay or the live part not
on the play or not on the scorer at his last touch, with his `spot` when the checker found him) and `time` (a goal,
shot, start or pass at another second), both re-cut and the only kinds that make `ok` false; `credit` (the credited
scorer clearly not the one who shot, `credited_at` where he was, [t, x, y] in seconds of video as in the goal
answers) and `cant_tell`, both for the user's summary. Where the goal checker saw someone else score, the clip's
block in the brief says whom and where the credited one was, so the clip checker files it as `credit`, not `camera`.
`clips $W <game-id> --answers` takes the newest round that covered each clip and prints what to change per clip (the
`clip_args.json` line, or the `goals --brief --only N` to find a scorer), the `--only` line for the re-cut, and the
list for the user. Folders from before Nov 20 have `answers.json` (the last checker's) and hand copies
(`answers.r1.json` ...), which `--answers` reads as their rounds; with no `prompt.rN.json` it can't turn a clip-second
estimate into seconds of video, and says so. `--only` takes commas or spaces.

A checker that hands back its answers in its report because its own writes were refused (TK's Dec 6, round 1: the
permission check was down and it asked the session to save `answers.r1.json` for it) gets no file written on its
behalf: look at what it left in `scratch/clips`, then launch a fresh checker on the same brief. The fresh one found
three clips to re-cut that the first had passed.

After the user's review a re-cut clip keeps its name in the game's folder, so on a review page that was already
opened give its copy a new file name (the Dec 6 page: `goal-6-v2.mp4`), or the browser shows the old cut.

A clip's own arguments go in `$W/clip_args.json`, keyed by clip name, and win over the generated ones: `t0`, `t1`,
`focus` (an x, `#N`, or `"-"` for none), `shot`, `start`, `pass` and a penalty's `spot` (null leaves one out),
`replay_from` (seconds before `t`), `tracks`. For example `{"goal-3": {"shot": null}, "moment-1": {"focus": "3260"}}`.

| Situation | What to give |
|---|---|
| A scramble | `t` the last jam, `shot` the jam, `start` the drive that began it; `replay_from` if the replay must start earlier still (TK's Oct 25: a scramble 7 s after the shot) |
| A "scramble" that is the pile-up after a shot from distance (LADA Y's Nov 30 goal-4: the goal checker put `t` and `shot` on a jam at the post, the puck never seen, and two clip checkers passed it; the user, on the ice, said the scorer showed only in the replay's last second; again on LADA Y's Dec 7 goal-1 and goal-7, a slapshot from the point 3 s before the "jam" and a shot from the far circle, both passed by the clip checker and caught by the user; TK's Dec 13 goal-3, their #91's shot from the far point 1.5 s before the jam, where the first re-cut had also pinned the camera on the net with a `start` there; Beerteam's Dec 13 goal-1, where the sheet's scorer carried the puck down the far boards and the goal checker's `start` at the crease kept him at the frame's edge: the owner's "camera lost track of the guy who scored") | before accepting a scramble with a low `scorer_sure`, tile the 3 s before it wider than the net view (`frames $W out.jpg X0 X1 Y0 Y1 990 2 ...`, the slot and the far boards in): a wind-up, a goalie square and then falling back, a stick going up at once. Then `shot` at the shooter's skates, `t` when the goalie is beaten, `start` where he picked the puck up, and his trace (`clip.walk_back` from the shot) as `"tracks"` |
| A goal against off a pass, both players theirs and untracked (the same goal-4: with `pass` and the scorer's trace the passer sat at the frame's edge at the pass, since the scorer joins the frame a second before it) | one tracks-format CSV (t, tid, fx, fy, h) as the camera's unit, `"tracks": "<csv>:0"`: the passer's skates by eye up to the pass, the puck's spots across (a point every 0.125 s where it shows), then the scorer's trace from where he takes it, h 150 to 190 for room; keep `pass` and `start` at the passer's spot for the marks. The user's "PERFECT!" after four re-cuts: the replay must open on the passer and travel with the puck to the shooter |
| The scorer's track carries another number | nothing; the dry run prints a label note (the track at `shot` is followed whatever its label: TK's Nov 1, Belousenko's track labeled 89) |
| No track near the shot (an untracked scorer at the post; the dry run warns `scorer-track`) | `"shot": null`: the replay then zooms on the net (Beerteam's Oct 18: the nearest track 400 px away sent the camera to the other end) |
| An assist, or a goal against off a rush | the checker's `pass`: without it the tight crop keeps a passer only within ~1150 px and the replay frames only the scorer (LADA Y's Nov 2) |
| A long rush to an empty net | the checker's `shot`: before it the net joins the scorer only within 1300 px (`LEAD_W`), which TK's Oct 25 and LADA R's Nov 2 empty-netters needed |
| The camera follows the wrong body (a track that is another player's in the window; a big player near the camera) | `"tracks": "TID;TID"` (scorer's first, then each assist's, from `frames --tracks` or `follow`); a track carrying another number for longer in the window is already left out |
| A solo rush the length of the ice | a subagent traces his skates every 0.5 s by eye into a t, x, y CSV (archive keeps it, in `traces/` or under `scratch/`), then `"tracks": "<csv>"` (Beerteam's Nov 7: Lee from his own zone) |
| A goal against off a carry the camera misses (the scorer is theirs, so he has no track: the dry run warns `start-out`, and the checker confirms the replay sits on our net until he arrives) | a trace walked along the detections from the checker's `start` spot forward, each frame to the nearest detection within 90 px of where he was heading, written as a t, x, y CSV under `scratch/clips/traces/` and given as `"tracks"`; it is right when it reaches the checker's `shot` spot (LADA Y's Nov 23: their #24 from 1800,577 to 582,509 in 4 s, the walk ending 1 px from the shot; the walk back from the shot had lost him in the pile at the crease). `clips --answers` may print `"shot"` at the checker's spot for the start of the carry: don't use it, that spot is not his last touch. The trace must also cover the replay's opening, 1.5 s before `start` (`START_LEAD`): LADA Y's Nov 16 goal-5 and goal-7 opened on empty center ice twice until `clip.walk_back(full, start_t - 3, start, 110, False)` was put in front of the forward walk (the clip checker's skate positions for that stretch matched it); move `start` back to where the clip checker saw the carry begin first. On a rush from the other half the walk back can leave him for a defender of ours standing near the old start (LADA Y's Dec 7 goal-6: the replay opened on that defender): walk forward from the clip checker's earlier spot instead, which there ended on the old start to the pixel. Walk across both teams when the carrier's first detection passes our colour test (goal-1's black #31 read as ours at 652; the walk on theirs alone ended 352 px off, on both 149) |
| A goal after the period's tracks end (a period cut short) | track the stretch into a folder of its own, `run_period.py $W/full $W/p3tail <t0> <t1> <our net x>`, then `"tracks": "<W>/p3tail/tracks_v1.csv:<tid>"` with the folder's full path, since `clip_args.json` expands no `$W` (LADA R's Nov 2) |
| A penalty | the penalty checker's `spot`, else `#player`; a focus x can lock onto someone right by the camera (at Kirkland a referee in the near corner) |
| An opponents' penalty | the penalty checker's `spot` (their player's skates at the infraction); without one, a `"focus"` x near the infraction, or the main group. A `"focus"` or `"tracks"` in `clip_args.json` wins over the spot's track |
| A penalty whose player's track ends at the infraction (the camera then goes to the main group: Blue Wings' Nov 22, the Gnomies' #30 wrestling at the near boards while their #78 stood beside the camera) | a tracks-format CSV (t, tid, fx, fy, h) as `"tracks": "<csv>:0"`: his track's rows up to where it ends, then his skates by eye every 0.5 s from a `frames` sheet, interpolated to every 0.125 s. A t, x, y trace snaps each point to the nearest detection within 120 px, which in a held spot was whoever skated past |
| A shot from the far boards or the high slot (the replay keeps the shooter and the net in one frame with one body height of ice beside him, and far from the camera that is 60 to 80 px: the clip checker called him "at the left edge, 8 to 10% in" on three of TK's Dec 6 goals, with no dry-run warning on two) | his track's rows as a tracks-format CSV with `h` set to 160 or so, `"tracks": "<csv>:<tid>"` (an opponent: `clip.walk_back` from the shot, tid 0); he then sits about 20% in. Check the dry run's table: (shot x − (centre − width/2)) / width |
| A long shot into an empty net whose replay must travel with the puck (the straight line from `shot` to the net at an even speed left the real puck, which rises, curves and slows, out of the frame: Blue Wings' Dec 12 goal-3, the user's "slomo replay doesn't follow the puck") | a subagent traces the puck every 0.125 s into a t, x, y CSV; one tracks-format CSV as the camera's unit (the shooter's track rows to the release, a quarter second easing off him, then the puck's points, `h` 250 to 300 for room), `"tracks": "<csv>:0"`, `"shot"` at the puck's last point before the net so the unit leads all the way, and `"pass": null` (with the pass the frame leaned to the passer and left the shooter at its edge at the release). The true shot stays in `highlights.json`; the clip checker then files the SHOT tile as `time`, which is expected |
| A penalty clip that shakes (the followed track has holes or ends, and in each hole the camera falls back to the main group, once from the other end of the rink: Blue Wings' Dec 12 penalty-54 and penalty-35, which the clip checker had passed) | one tracks-format CSV covering the whole window, 3 s before `t0` to `t1`: the track's rows with the holes interpolated, the earlier track of the same body in front (`frames --tracks` shows its id), his skates by eye each second after it ends, a steady spot on the play to finish; `"tracks": "<csv>:0"`. Print `plan()`'s `P` every half second before cutting: a jump of several hundred px in `cx` is the shake |
| A penalised player who skates right under the camera after the whistle (his track swings 1,300 px across and 700 px down and back in 3 s, and before the foul it has holes: LADA R's Dec 14 penalty-8, the user's "a little bit of camera shaking", which the clip checker had passed) | one tracks-format CSV, as for a clip that shakes: a steady spot where his track starts for the seconds before it, the track's rows to the whistle, then three or four points by hand that pan once to where he is 3 s later, `h` 400 to 450 there so the frame stays wide |
| An opponents' penalty the camera reaches as it happens (the track through the spot was half a second long: LADA R's Dec 14 penalty-opp-15, "switches to the penalty itself too late") | since Dec 15 `clips` walks a track that starts after the clip does back along the detections (`clip.walk_back`), so the camera is on him from the start; look at the sheet's first ten tiles for the right player, and where the walk took someone else, a trace by hand as `"tracks"` |
| Coincident minors, one of ours and one of theirs in the same seconds | one highlight, ours, with both in its note: the two clips are the same video (the user's "3rd and 4th penalty videos are the same????", Blue Wings' Dec 12). Take their entry out of `highlights.json` by hand and move its clip out of `docs/` |
| A moment at the far boards that must be seen close (a followed track or spot is never cropped under 1300 px, where a player there is 40 px tall in the clip: the Doofers' Dec 12 moment-1, a Gnomies player down and ours kneeling by him) | a script beside the traces that replaces `clip.camera_path` with a held centre, skates' y and width (800 px there) and calls `clip.main()` with the clip's own arguments (`traces/cut_moment-1.py` in that folder), then `clipsheet` onto `scratch/clips/<name>.jpg` and the last brief copied to the next round; `clips --only` would cut the wide one again |
| A bench minor for too many players (following the track of the player who served it shows nothing: Beerteam's Dec 13 penalty-87, the owner's "I couldn't see anything") | count our skaters on a `frames --tracks` sheet of the whole far side in the 6 s before the whistle; where six show, a script beside the traces that holds the camera wide on them (1900 px there, `traces/cut_penalty-87.py`, the poster on a second with all six in the frame), as for a moment at the far boards |
| A penalty at the far boards with a team-mate big in the foreground (at 1300 px the foul is tiny at the top of the frame and the clip checker turns it down: Beerteam's Dec 13 penalty-10) | the same kind of script, the camera on the penalised player's own track rows with the holes filled, 800 px wide (`traces/cut_penalty-10.py`) |
| A moment or a penalty shot | `"focus"`: the net's x (`rink.py` nets) or a corner (about 500 left, 3300 right); a focus x only weights where the players are, so it can't bring an empty net into the frame |
| A disallowed goal (a moment whose shooter must be seen) | `"net": "for"` (or `"against"`) with `shot`, `pass`, `start`, `focus` ("#N,#M") and `tracks`: the moment is cut as a goal, closing in on the net with the zoomed replay, and its brief asks for the shooter. TK's Nov 22: the moment cut on the main group showed the crease, and the user wanted #49's shot from the slot |
