# Measured

What the pipeline's parts cost, what was tried and dropped, and what is still open. A session processing a game
doesn't need this file: read it before changing the pipeline, a checker's brief or the trends page. The numbered items
were README's TODO until Dec 23, 2026 and keep their numbers.

The owner's rule: nothing unreliable gets published (item 22). The lesson of items 1 to 4: measure a fetch change with
detection, OCR and the scan running together, and confirm it on a full fetch before writing a prediction down.

## Review of Dec 23, 2026

The games since Dec 6 took 60 to 75 minutes to "ready to publish" (109 in November), so this pass went after what was
left: the waiting inside the session, the shot checkers, and errors nobody had seen yet.

**What a game's subagents cost** (the December games, share of the tokens): shot checkers 34%, reviewers 23%, lineup
checkers 18%, goal and penalty checkers 15%, clip checkers 7%, saves 2%. The shot maps, new on Dec 13, are now the
largest part.

**The solver and the sheets, the same output faster.** Checked by comparing every file old against new: `solve` on the
two Blue Wings games that differ from their published sheets, `prepare` on one full game (178 files), `highlights` and
`pk` on 18 folders; and by `regress.py` on all 65 archived games (63 identical; Blue Wings' Sep 20 and Sep 27 differ,
with the old code too).

| Step | Before | After |
|---|---|---|
| `prepare`, TK's Dec 13 | 1 min 55 s | 22 s |
| `solve`, the same game | 63 s | 18 s |
| one period of tracking (six measured) | 14 to 34 s | 4 to 7 s |
| `regress.py`, a game | 66 to 70 s | 17 to 19 s |
| a sheet of 12 close frames | 8 s | 2 s (one decoding pass instead of a seek each; no gain at 2 s spacing) |

**The shot checkers: about half of the first maps' shooters don't hold up.** TK's Dec 13, LADA's 24 shots, done again
in four briefs, against the published answers (Opus 5.5, Dec 15):

| | Published | Again (Opus 5.6, the new brief) |
|---|---|---|
| A checker's time | 10.6 to 13.4 min | 5.7 to 9.8 min |
| Tokens, all four | 42.7 M | 15.5 M |
| The same, cache reads counted at a tenth | 6.2 M | 4.4 M |

- On 13 of the 24 the shooter was another player (a goal keeps the sheet's scorer). Looked up on the video before they went
  on the page: 12 stand, and on eight of those the puck is seen on the new shooter's stick or coming from it (the published
  marks mostly had someone at the net); one went back to the published #90, with a "?". The tracker's own label at the new
  spot is another number on 2 of the 24.
- Two of the briefs were done once more by fresh checkers (14 shots, 6.9 and 11.0 min, 4.5 M and 5.6 M tokens): the
  same shooters as the first time on 11, the published ones on 5 or 6. The three that differ are a stretch with two
  real tries and one count, a pile at the net, and a goal the sheet decides. So most marks can be
  trusted now, not all, and the "?" doesn't tell which: the first time all three were `yes`, at high or
  medium.
- The published answers put the shot on whoever stood at the net when the goalie dropped, and called 17 of 24 `loose`
  (7 now). 4% of the first runs' 291 shooters stood outside the crop the checkers were shown; 17% of the new ones did.
- It is the model more than the brief: one brief done with the old text by Opus 5.6 gave the same five shots, moment
  for moment, as the new text (and four of the five published ones were other plays). Its tokens were the same too
  (4.3 M and 4.1 M); it took 12.3 minutes against 5.7.
- What changed in the brief: every shot's scan is made beforehand, the close tiles of all shots come from one command
  (`shotmap.py look`), the crop reaches 1,020 px down the picture instead of 680, a long dark stretch is scanned to its
  end, the checker goes back from the goalie's move to the stick that sent the puck, and a second play that could be
  the counted one goes in `alt`, which `apply` lists.
- Asked for and not made: the puck marked on the tiles (nothing here detects it), and ready-made scans at a quarter of a
  second for scrambles.
- Every map published before Dec 23 was made by Opus 5.5, so expect the same of its shooters. Doing one again
  needs the video back (`RUNBOOK.md` §12).

**Errors found and fixed.** A republish put back notes that had been edited on the page (now it stops and lists them:
`--take page` or `--take folder`). A corrected game sheet moved a penalty kill to another player. `brief` run again
after the board's count was corrected read the old answers against the new numbers. The API took a malformed cursor or token as an error of its own. The site's
redirect sent `//example.org/x` to another site. `deploy.py` put a page up before the clips it plays. Of 64 published
games with a work folder, 58 differ from it, nearly all in notes edited on the page: their next republish stops and asks.

**Not done**, with the reason: a second vCPU's worth of memory for the API (not measured), a solver change for seated
players (item 5 still holds), smaller posters on the game page and the fonts from the site itself (the owner's call).

## Still open

- Item 13: the reviewers' effort level and model (a trial, the user's call).
- Item 15: an old game's read counts drift on a republish.
- Item 18: where a guest's LADA id goes in the feed (the user's call).
- Item 19: only `trace --apply` on a new game. `start`, `spot` and the clip answers' kinds have all been used on the
  December games.

### 13. The reviewers' effort level and model: measured Nov 18 and 19, open

The 8 games reviewed at high effort against the 5 at xhigh, on the session's model: 1.0 against 3.2 minutes and 0.32 M
against 1.41 M tokens per reviewer (19.6k against 64.7k a row), a game at 117 M against 145 M tokens and 99 against
125 minutes, and 15.8% against 7.2% of rows answered "?". The games differ and nobody checked which answers were
right, so it is an open question, not a recommendation. Since Nov 18 the skill launches reviewers on Opus 5.5 at
medium effort and the checkers on Opus 5.5 at high, as a trial (subagents were about 70% of a game's tokens on the
session's own model). The first game run that way, Beerteam's Nov 14 (Nov 19): 27 Opus reviewers at medium, 0.5 to 1.9
minutes and 0.66 M tokens each (0.24 to 0.92 M), 27.8k a row, left 60 of 619 rows "?" (9.7%; 13.3%, 11.8% and 5.0% by
period). The first chunk of each period (72 rows) was reviewed again on the session's model (Fable 5.2 at high): Opus
left 7 "?", the session's model 6; of the rows where both were confident (60 by the session's count, 62 by another)
none differ; Opus reported a switch on 12 rows, the session's model on 21 (three of them a "?" start that Opus had
named outright); a chunk took 0.62 to 0.74 M tokens on Opus against 1.04 to 1.62 M. So on the same chunks Opus at
medium was cheaper, while its 27.8k a row on this game is more than the 19.6k of the high-effort games of Nov 18,
which were other games. Token figures here are cumulative, by the Nov 18 method (Opus and Fable tokens counted alike),
never an agent's final context. One game, and nobody checked the switches: still the user's call.

### 15. Read counts on a republish: found Nov 19, open

`publish` recounts `fun.name_reads` and `pipeline.reads` from the folder's OCR against today's `roster.json`
(`reads.py` matches names against it), so an old game's read counts drift with every roster change since its first
publish: on the redo of Y's Sep 21, #12 106 to 105, #72 86 to 82 and the reads 5142 to 5149, with `reads.py` unchanged
since Oct 16. The page's fun stats show them.

### 18. A guest's LADA id: found Nov 19, open (the user's call)

`"guests": {"54": "Pfeifer"}` in `game.json` holds a name only, so David Pfeifer's LADA id 20433 (no number on LADA's
Beerteam roster) is nowhere in the feed: his row has `lada_player_id: null`. Where a guest's id goes is a question of
the feed's format, not of the pipeline.

### 19. What the next game must prove: open

Of the Nov 19 round only `trace` is still untested on a new game: its briefs (`pipeline/trace_prompt.md`) have gone to
no tracer, and `trace --apply` was fed the Nov 14 tracers' answers and gave the published solve. From Dec 23: the
saves brief's `replay_to`, the goal and clip briefs' rounds, and `publish`'s question about a page edited since. The
next game's notes should say how each did.

## Don't retry

One line each; the item has the numbers.

- Item 3: GPU decode for detection's own frames. Detection gets slower, the GPU being busy with the model (the board
  scan's decode on the GPU is in use).
- Item 4: the `vp9_cuvid` decoder's own `-crop` (it drifts), the GPU scan at below-normal priority (starved), the scan
  alone after detection (no faster).
- Item 5: counting seconds at the bench as "off" in the solver. A player standing at the door reads as a seated one.
- Item 12: gates that decide which ice-time collapses to brief. They separate the real ones only by a hair.
- Item 16: an empty-net check on the replay, `EMPTY_N` 3, the label checks as counted warnings. All of them fire on
  approved clips.
- Item 17: breaking a tie between a playing and an absent surname on the full name. It changes every game's scoring.
- Item 21: pace and distance are tabled until skates are timed by hand on each camera; no top speed; usage splits
  aren't wanted.
- Item 22: a D's share in front of our net, the cushion on rushes, D pairs, changes on the fly, pinches per minute, a
  forward's depth in their end, his lane in our end, a dot at a defenseman's average spot.
- Asking the lineup checkers to skip spans under 5 s: a checker's cost is per item (item 9).

### 5. The solver and seated players: measured Nov 1, not made

173 of the 328 hand-made `off` spans on the 33 archived games cover seconds where the player's own track stood at the
bench (`rink.at_bench`, or off the ice), which the solver scores as "on" because a labeled piece counts from its first
second to its last. Counting those seconds as "off" evidence, in runs of 8 s and more, moved every archived game by
1–6 minutes of ice time and left more lineup windows on 15 of 28 games (8 of the 14 that had been checked to OK): of
all such runs at Snoqualmie only 12–27% lie inside a hand-confirmed off span (0–11% at Renton and Kirkland), so a
player standing at the bench door or along the boards reads the same as a seated one. Position and duration don't tell
them apart (nor does the box height); the checkers' eyes do, and `gaps` now lists the long bench pieces, the flagged
goals and shifts of 5+ minutes for them. `regress.py --strip-spans` measures the next attempt the same way.

### 12. Gates for the collapse window: measured Nov 18, not made

Of the seven stretches briefed by hand from Nov 1 to 15, three had missing shifts; gates on the player's number reads
in the gap, his linemates playing on, or unlabeled pieces of ours separated those from the rest only by a hair (one
read; 0.97 against 0.92 of the game's rate; 0.50 against 0.49), so every collapse gets a window.

### 16. Three more clip checks: measured Nov 19, not made

An empty-net check on the replay fired on 22 approved clips; `EMPTY_N` 3 instead of 2 (the early-net check's "all but
empty") gave 5 false alarms; the three label checks as counted warnings would have flagged 28 approved clips, since
the solver's labels are often wrong at a goal while the spot is right, so they stay `clip note:` lines. Not caught by
any dry-run check: a checker's shot on the wrong player (Blue Wings' Nov 7 goal-11's second cut); only the briefs
address that.

### 21. Skating pace and distance per skater: measured Nov 24, tabled (the user's call)

From the ice maps' positions (`ice.positions`, feet on the ice), smoothed over about a second, live play only, on the
six archived TK games: a skater's rank within the team repeats from game to game for the median pace (correlation
0.84) and the distance per minute (0.73), and #12's median came out 9.8 to 10.3 ft/s on four cameras (`renton2`,
`snoqualmie2`, `snoqualmie`, `renton2nov`). Top speed does not: the 99th percentile ran 23 to 90 ft/s (0.06), track
switches and box jumps reading as bursts, so no top speed, bursts or acceleration before those are cleaned out. Speed
was usable on 55 to 69% of #12's ice time (labeled track in runs of 2+ s). No drop in pace late in a shift showed, for
him or pooled. Before any figure in feet or mph is published: hand-time skates between the blue lines (50 ft) on each
camera and compare, and compare within a role (defensemen with defensemen). Not wanted (the user, Nov 24): usage
splits (5 on 5, kill and power-play minutes, how a shift starts). Measured the same day and too noisy per game: where
the play is with a skater on the ice against off it (game-to-game correlation about 0; #12 pooled -0.04, 95% -0.14 to
+0.06 over 68 shifts).

## Made

### 1. OCR alongside detection: made Nov 2, delivered in part

`run_game.ocr_alongside` starts the workers (four until Nov 19, six since) with detection; they read each crop as it
lands (`ocr_worker.py` leaves the newest 2 s of crops alone). On full games OCR finished 0.1 to 2.6 minutes after
detection under 160k crops, and 6.1 to 8.8 after on the five with 204k to 262k (white jerseys at `renton2nov`,
`snoqualmie2` and `renton2thin`), against 6.7 to 14.2 minutes after it before Nov 2. On the Mac OCR stays after
detection (the workers starved its decoder); `OCR_AFTER=1` does the same on the PC. **Six single-threaded workers on
the PC: made Nov 19.** Each worker had 2 onnxruntime threads; with 1 they read the same rows (the union of the csv
rows identical on 27 slice runs and 8 full fetches) with less waiting. Full fetches of TK's Nov 15 video with the
board scan on the GPU, quiet machine: 4 x 2 detection 14.8 minutes, OCR done 4.9 after it, fetch 20.9; 6 x 1 15.6,
1.7, 18.5; 8 x 1 17.2, 0.2, 18.6 (and with Steam and Firefox busy: 4 x 2 15.7, 5.7, 22.7; 6 x 1 18.1, 2.7, 22.2; 8 x 1
18.1, 0.2, 19.6). With the scan on the GPU, 6 x 1 and 8 x 1 tie on fetch (18.5 and 18.6 quiet) and both beat 4 x 2
(20.9), because OCR no longer ends 5 minutes after detection; 6 x 1 was taken over 8 x 1 because it slows detection
less (15.6 against 17.2). 4 x 2 detects fastest (14.8), and 8 x 2 starved detection on the slice (24 to 27 frames a
second). Not measured: more than one run per setting under each condition (the outside load differed between the
runs); a game with few crops, where detection sets the pace and may come out a little slower with 6 x 1 than with 4 x
2; and `jersey`'s OCR, `OCR_AFTER=1` and the `ocr()` tail after detection, which now run 6 x 1 too. A worker now
writes its `ocr_N.csv` with its first row, so one that reads nothing leaves no empty file; every reader globs
`ocr_*.csv`, so a folder resumed at another worker count works. The Mac keeps 4 x 2.

### 2. Detection in three processes: made Nov 2, not delivered on a full game

`process.py` runs the pipe reader and the post-processing in their own processes over a ring of 48 frames in shared
memory: 34.3 s against 52.6 s on a 4-minute slice of TK's Nov 1 game, with the same detections and crops (a thread had
gained nothing: the reader, the model's Python wrapper and the colour statistics all hold the GIL). On full games
detection took 12.2 to 16.9 minutes, median 14.9 (31 to 44 frames a second, by the height of the rink's detection
band): per hour of video what it was before Nov 2, not the 9 minutes predicted. Each change was measured on the slice
alone, and all of them needed the same CPU headroom. On Nov 19 TK's Nov 15 video detected in 14.2 minutes with the old
fetch (36.6 frames a second, quiet machine; 14.8 in its own fetch log), 14.8 with the board scan on the GPU and 4 x 2
OCR, 15.6 with 6 x 1 (OCR takes more of the CPU and ends sooner), and 0.8 to 2.5 minutes slower again with Steam and
Firefox busy beside it.

### 3. GPU decode: measured Nov 2, not used; nvenc's p1 preset made and delivered

`-hwaccel cuda` decoded the VP9 faster but made detection slower (the GPU busy with the model) and the scaling
re-encode no faster: that encode is NVENC-bound. Its p1 preset instead of p5 (PSNR 50.4 dB against 50.5 on the slice,
a 15% larger file) took 5.2 to 7.2 minutes on full fetches against 11.2 to 16.9 before: 3.0, 2.3 and 1.9 times faster
at the three sizes seen (6.3 minutes at 3840x1536 against the 4 to 5 predicted). The board scan's decode on NVDEC
(item 4) costs detection little (14.8 against 14.2 minutes with the same OCR): the slowdown found here was for
detection's own decode moved to the GPU.

### 4. The scoreboard scan on the GPU: made Nov 19

It had finished last on 13 of 13 fetches: 18.2 to 27.5 minutes beside detection (6.7 to 8.2 before Nov 2 beside the
old detection; 2.6 to 4.7 run alone), ending 4.9 to 12.1 minutes after detection, median 7.9: the video was decoded
twice in software while three detection processes and four OCR workers filled the CPU's 16 threads, and the scan at
below-normal priority got the leftovers. Now `scoreboard.py` decodes on NVDEC (`-hwaccel cuda`: ffmpeg's own VP9
parser driving it) and cuts the board out on the GPU (`overlay_cuda` at minus the box's corner onto a box-sized frame:
this ffmpeg has no crop for CUDA frames), at normal priority: 2.5 CPU-seconds per minute of 4K VP9 against 23.5 for
the CPU decode at 4 threads. On full fetches of TK's Nov 15 video it took 5.5 to 6.8 minutes and ended 9 to 12 minutes
before detection; its 3,880 boards are byte-identical to the CPU scan's (their JPEGs to the archive's), and so are the
clock, the periods and `sb.jpg`. Where the first and middle seconds don't come out byte-identical to the CPU path (no
NVDEC or CUDA filters, a container with no duration), or the GPU pass fails, stalls (no frame for 2 minutes) or comes
up short, the scan runs on the CPU as before; so it does on the Mac, which skips the check, and with
`SCOREBOARD_CPU=1`. Every rink's `scoreboard` box must have even sides and corner: an odd one fails the check and is
wrong on the CPU path too (`crop` evens it, and the raw frames read then drift a row). Tried and not used: the
`vp9_cuvid` decoder's own `-crop` (1.1 CPU-seconds a minute, but it drifted from the software decode by up to 28
levels within a GOP); the GPU scan at below-normal priority (starved: on an 8-minute slice it ended 50 to 60 s after
detection, against 60 to 80 s before it at normal); the scan alone after detection and OCR (on the slice no faster
than beside them: 215 to 221 s against 206 to 221). Not built: a second output from detection's own decode (all it
could save now is the GPU scan's 2.5 CPU-seconds a minute). Not measured: half precision and larger batches for the
model (the GPU was 28 to 36% busy during detection, so the model waits on the CPU), and TensorRT (not installed; its
install needs the network). The lesson of items 1 to 4 stands: measure a fetch change with detection, OCR and the scan
running together, and confirm it on a full fetch before writing a prediction into the docs.

### 6. The setup checks: made Nov 18

Fetch sets our bench from the jersey where it follows it (Renton, every camera: light blue left 15 of 15, white right
6 of 6; Snoqualmie A and B: white left 14 of 14, light blue right 7 of 7; Snoqualmie's usual right side had been wrong
for 14 of its 21 games) and keeps Kirkland's, which follows nothing. It proposes each period's net by three reads, our
bench's end in the 1st and switching (47 of 47 games), the half our skaters line up in at the opening faceoff (139 of
140 periods) and the crease count (138 of 141), and prepare stops on a net that goes against the first two (TK's Nov
8, set backwards by hand, would have stopped). It logs per period whether the clock ran out and warns where a clock
edge and the empty ice part by over 100 s (on 33 archived clocks: the two wrong edges, no false alarm), says when
publish needs `--video-ends-early` and when the periods came from the empty ice, writes the frame views the jersey and
bench are checked on, and prints the turn where no Renton framing fits (a roll up to 1.5 degrees). A fetch run again
keeps an edited `periods.json` (its proposal goes to `periods.proposed.json`). Solves are byte-identical.

### 7. The goal and penalty checkers' briefs, kills from the sheet, highlights from the answers: made Nov 18

`goals --brief` writes them from fetch's output and `periods.json`, so they run beside prepare and the review: the
goal check took a median 27.6 minutes, and run after the review it had left the session idle 12 to 26 minutes in 11 of
14 games. `pk` proposes our kills from the sheet and the clock: on the 16 archived games with a clock read, 32 of 36
starts and 32 of 36 ends within 15 s of the published kills; a period without a clock read gives only a rough kill,
left to the penalty checker, whose answers `pk --write` never overwrites. The briefs name the sheet's players not yet
in `roster.json`, and an overtime runs its sheet's length. `highlights` builds `highlights.json` from the answers and
the sheet (our scorers always the sheet's), matches its entries by the sheet's numbers so hand edits and deletions
stay, and the goal checker's on-ice reads join the lineup check.

### 8. Reviewers in batches with one wait: made Nov 18

Each reviewer's hand-back woke the main session, 22 to 132 times a game, which made the review 39% of the main
session's tokens (4.6% on Beerteam's Nov 14, in two batches); `review` lists a batch and `check --wait` blocks until
it is answered. `check` lists numbers reviewers gave that are off the roster; reviewers get `zoom.py` (106 of 198 in
five sessions had written their own crop scripts); "G" is any goalie. **Batches of 16 and a wait that gives up: made
Nov 19.** On Beerteam's Nov 14 3 of 20 reviewers were refused (the harness runs 20 subagents at once, and three
checkers were running) and `check --wait` sat out its 540 s on them, 7.2 of the 9.5 minutes spent waiting on
reviewers. `review` now lists 16 (`--batch`), and `check --wait` returns once the batch is answered, after 180 s with
no new answer or zoom crop (`--quiet`), or at 540 s, naming the prompts that never answered so that the next `review`
lists them again. Reviewer durations from 1,355 transcripts: the 1,301 on Opus 5.5 a median 129 s, at most 438; the 51
on Fable 5.1 at high effort, all on one game (TK's Nov 1), a median 267 s, at most 599; with scratch writes counted as
signs of life no launch was quiet for more than 102 s, hence 180.

### 9. Gap briefs with an answer per item: made Nov 18

Every window and bench piece needs an answer, `gaps --apply` names the unanswered, leads become the next round's
windows, a kill reported as 5 on 5 is printed and not applied, each brief says whether the period's clock stops at
whistles (the 3rds) or runs through stoppages (the 1sts and 2nds, on all 20 games with a clock read), later rounds
show the spans already merged and skip what was settled, and an ice-time collapse gets a window of its own (10 windows
over the 14 games, the 3 real cases among them). The checkers get `frames --tracks` (our tracked boxes with track id
and label) and `follow` (one piece over time), which ten checkers in four games had scripted for themselves. The Nov 1
additions found real errors (14 of 15 goal items, 10 of 10 long shifts and 39 of 81 bench pieces led to spans) without
cutting spans or rounds. A checker's cost is per item (a median 12.6 minutes and 35 images), and spans under 5 s are
22% of the spans but 2.5% of the seconds moved, so nothing is gained by skipping short ones.

### 10. Clips from `highlights.json`, checked: made Nov 18

`clips` cuts every highlight with the sessions' arguments, checks each camera path first (`--dry-run` alone), tiles
each clip into a contact sheet and briefs one checker; a clip that fails doesn't stop the rest. The user had
complained about a clip in 7 of the 14 games, each one the session's own look had passed. On the archives the check
flags the first cuts of TK Nov 1 #3, R Nov 2 #10, Y Nov 2 #4, BT Nov 7 #1 and DF Nov 15 #5, and 6 of the 87 accepted
goal clips (all early-net, as their sheets show). **The scorer in the replay: made Nov 19.** Both November complaints
(Beerteam's Nov 14 goal-2, Blue Wings' Nov 7 goal-11) were a replay on someone else while the sheet's scorer shot from
the far point or the far boards. The goal brief now has the checker find the sheet's scorer first; `shot` is his last
touch and `start` where the play began; the penalty brief asks for `spot`; new dry-run checks (`shooter-edge`,
`scorer-jump`, `player-jump`, `spot-track`); the clip checker's problems carry a kind, its rounds are numbered, and
`clips --answers` sorts them. On the last approved cut of 221 clips in 30 games 16 warned before and 20 after, and
both bad first cuts (0 warnings before) warn now.

### 11. The command line: made Nov 18

Git Bash's `/c/...` paths work everywhere; `sheet` works before fetch for every team and keeps its ids; `absent
--suggest` drops shared-surname pieces and shows what was read alongside a number; `span` writes a hand-made span with
its reason into `hand_spans.txt`; `publish` builds the header line (the same as the typed one on 40 of 53 games), adds
a new opponent, writes the notes from `--notes-file`, prints the table and opens the page on a first publish.
`archive` now also keeps `hand_spans.txt`, `clip_args.json`, `clips_check.json` and, since Nov 19, the text files
anywhere under `scratch/` (`.md`, `.json`, `.csv` and `.txt` up to 10 MB; it had kept only `scratch/goals`, `gaps` and
`clips`, and lost Beerteam's Nov 7 goal-1 trace), and it goes into no linked folder or junction there. **`title
<link>`: made Nov 19.** It reads the video's title from oEmbed, which the bot check doesn't block, and says the date,
team, opponent's code and work folder.

### 14. A later checker contradicting an earlier round's span: found Nov 19, fixed Nov 19

`gaps --apply` added the later span and kept the earlier one, so both stayed in `periods.json` and in later briefs'
"merged" lines, and the solver added the same large cost to both states for those seconds, which left them to the
tracks. On the redo of Y's Sep 21 round 1 had #29 off 2458-2478 and #12 on 2458-2467; round 2 saw the change at the
bench door 4-5 s later (#29 on 2458-2463, #12 off 2458-2462). Fixed Nov 19: the newest span wins (`trim_opposite`):
`gaps --apply`, `span`, `trace --apply`, and for a kill or a boxed player's `off` `pk --write` and `highlights
--write`, cut its seconds out of the player's opposite spans and print it, and `answers.json` and `hand_spans.txt`
keep what is left; two checkers of one round who disagree get a `!!` line and both stay. The Y Sep 21 replay keeps
only round 2's pair, and the solve then has #29 off at 2463 per that checker, 1 s later than the published 2462.

### 17. An absent player's surname in the name reads: made Nov 19; the tie on the full name: measured, not made

`absent --suggest` now compares the sheet's surnames with `roster.json`'s (after transliteration) as well as the
numbers, and prints the nameplates read on each played or check number's crops; the review card's line for a number
with no card row says whose nameplates its reads carry. `reads.RIVALS`: a plate that scores strictly higher against an
absent player's surname than against every playing player's is nobody's. Of 137,586 name reads in the 48 folders it
drops 242 in 28 games and changes no owner; letting absent names join the margin instead would have dropped 3,111,
nearly all of them players' own reads. On Beerteam's Nov 14 PIZANO's 70 reads had gone to #27: no piece, review row or
shift was affected (the crops are not on our tracks), but the published page's name-read count for #27 says 546 where
476 are his (item 15 has why a republish moves it). Not made: breaking a tie between a playing and an absent surname
on the full-name ratio (DUTSENKO is DOTSENKO, not BELOUSENKO), which would let "about as well" count; it changes the
scoring for every game.

### 20. A skater of ours the tracker can't see: made Nov 19

Beerteam's Nov 14 #54 in dark green had no track; 15 `on` spans for him were dropped without a word, then he came out
96 s too long until 17 hand-made `off` spans held him. Now a player known only from `on` spans (under 20 s of labeled
track) is held off wherever neither an `on` span nor a labeled piece of his is (`run2.py`): Beerteam's game with the
17 `off 54` spans deleted solves identical to the published sheet. A player still left out of a solve is named with
why and his spans. The lineup check's first line names a roster skater the sheet has playing who has no shift (the
sheet's name where it differs, "#54 PFEIFER (roster.json: SEMENOV)"); on the published states it fires once, on Blue
Wings' Oct 11 #55 Lisenko, whom the sheet marks playing and the session decided hadn't played without marking her
absent. Without a sheet, a game with one of ours short in 15+ s windows over 15% of it while filled under 98% is
flagged (`SHORT_SHARE`, `SHORT_FILL`): of the 48 archived games solved without their spans only Beerteam's Nov 14
passes both (816 s, 23.0%, at 96.8%); next come Doofers' Nov 8 (12.2%, 97.5%) and Beerteam's Nov 7 (10.7%, 98.4%),
each a player lost for one period, and every other game is at 7.7% or less and filled 98.9% or more. `trace` writes
the by-eye briefs for such a player (`pipeline/trace_prompt.md`, parts of at most 600 s) and `trace --apply` adds his
shifts as `on` spans: the seven Nov 14 tracer answers give the same 15 shifts (2,026 s) and the published solve.

### 22. What repeats from game to game: measured Nov 24, the reliable part made Nov 24

The owner's rule is that nothing unreliable gets published, so a pass over the 49 archived games measured which
candidate numbers repeat (a skater's game against his other games, split halves, a season mean's reliability) and
which the camera or the tracking bends. Made, in publish and for every published game with `backfill.py`:
- *Stoppages after goals.* 209 of the 304 goals fell inside an estimated stoppage, a median 7 s after its start: the
  players slow down before the whistle. A goal inside one now moves its start to just after the goal
  (`stoppages.after_goals`). On the 55 published games 224 stoppages moved; live play grew in 52 games, a median 41 s
  (0 to 153), and 1,146 shifts' `play` changed; nothing else in any `shifts.csv` did. It is exact without a work
  folder (`play` comes out identical from `game.json` and `shifts.csv`), so the six early games got it too.
  `regress.py` before the change and after the backfill: 47 of 49 archived games identical both times (the same two
  Blue Wings games differ), and the re-solved sheets differ only in `play`, on 46 games. `game.json` keeps the motion
  estimate as `stoppages_raw` (the six early games' from their files before the change) and the correction always
  starts from it, so a goal's time changed later can move a start back. Its costs: a stoppage moves to after its
  latest goal, so with two goals inside one the whistle and faceoff between them count as live (once: Blue Wings' Oct
  25, goals at 1537 and 1580 inside [1535, 1613)); and 26 of the 224 moves are 30 s or longer, which may be a missed
  faceoff rather than a slow whistle, so live play stays an upper bound.
- *Time in offence and defence in feet.* The picture's thirds put the blue lines at 0.25-0.29 and 0.71-0.75 of the
  span between the nets, not at thirds, so they counted time in both ends 4 to 8 points too high. Now the play's
  median position in feet: on the 49 games, offence 36.6% to 30.8% and defence 37.8% to 32.1% on average (the moved
  stoppages included). By team, offence/defence before and after: Turbo Kings 40.1/36.1 to 33.7/30.1 (6 games),
  Beerteam 36.0/37.4 to 30.6/31.5, Blue Wings 34.9/38.4 to 28.5/31.5 (8), Doofers 37.2/35.1 to 31.1/29.9, R 34.8/42.1
  to 29.7/35.8, Y 37.5/37.0 to 31.9/32.9. Five games without a work folder stay on the picture (Turbo Kings' Sep 20 to
  Oct 10, Blue Wings' Sep 13; TK's Sep 13 has no zones), drawn as rings and left out of the trends page's tiles.
- *Role per game* (share among our two deepest, D at 0.6+, F at 0.4 and under): a game against the skater's other
  games correlates 0.90; 44 of 561 player-games are in between or against his usual role.
- *Positioning, season numbers only.* A single game's values correlate 0.43-0.57 with the same skater's other games,
  too little to show; a 4-6 game mean's reliability is 0.66-0.81: a D's share on the left side with the play in our
  end (0.81), worked out for each end of the picture and averaged, since with our net at the picture's left the camera
  puts a skater left 0.15 more often than at its right (+-0.075 on the raw share); a D's share inside their blue line
  with the play in their end (0.66); a forward's depth with the play in our end (0.78), share as our highest forward
  in their end (0.73) and goal side on rushes against (0.74). The trends page shows the plain mean of a skater's game
  values in a role, for 4+ games, each game counting once (a game needs 10 s of the moment, 5 s for rushes and for
  each end's left share; a D game with 5 s at only one end of the picture uses that end alone, 6 of 194): on the 27
  defensemen with 4+ games, random split halves over games correlate 0.79 (left) and 0.53 (inside) so, against 0.76
  and 0.47 with the seconds pooled across games, and the reliabilities above were measured on it. #12 comes out at
  left 0.726 and inside 0.484 on Turbo Kings (5 games), 0.710 and 0.454 on Y (6 games as a D).
- *Power plays are in.* The role and positioning use live play outside our penalty kills (and the pulled-goalie and
  penalty-shot spans), not 5 on 5: the opponents' penalties are timed only in games published from Nov 23, so our
  power plays could be left out of a few games only. On Turbo Kings' Nov 22 (5 opponents' penalties, about 19% of the
  positioning frames) leaving them out moved single-game values by up to 0.07 (a D's inside share) and 0.14 (a
  forward's goal side).
- *A defenseman deep on attack, and his side* (a second pass the same day, on the 49 archived games). `deep`: with the
  play in their end (the frames of `inside`, the same 10 s minimum a game), the share of his labeled frames 15 ft or
  more past their blue line (V > 40). A season mean's reliability is 0.83, the most repeatable of the positioning
  numbers, and the ranks hold for cuts of 40 to 50 ft and for the 90th percentile of his depth instead of a share. It
  reads about 7% low from tracks lost deep in their end, and about 0.03 higher in games where the team wears white, so
  it compares teammates, not teams. Turbo Kings: #78 0.275 (4 games), #61 0.201 (6), #12 0.197 (5), #13 0.187 (5). The
  left share gives his side: "Left" at 0.55 and up, "Right" at 0.45 and under (each with how often he is there), "Both
  sides" in between.
- *A rink per defenseman* (Nov 27, after a teammate read the tables' range bars, a dot between the team's lowest and
  highest, as his place in the zone). The trends page draws each defenseman's season as a small rink attacking up,
  each band shaded by the share of his time there and carrying its number: with the play in their end deep (`deep`),
  at their blue line (`inside - deep`) and not in their zone (`1 - inside`), with the play in our end the left and
  right halves of our zone (`left`, his stronger side larger). No number changed. Within each team the
  at-their-blue-line share spreads less than `deep` (Y: 31-39% against 4-20%), so `deep` is what tells teammates
  apart. A dot at each one's average spot was considered and not built: estimated from the published shares (taking
  his depth as normal), Y's six defensemen average within about 6 ft of each other, all near the blue line. The
  forwards' table lost its range bars the same day and is plain sortable numbers.
- *A rink per forward* (Nov 27, a pass over the 51 games with positions: 363 forward-games, 46 forwards with 4+
  games). What repeats, as a season mean's reliability among teammates (each value less its team's mean; the same sums
  give the published depth 0.78, high forward 0.74 and goal side 0.73): his lane with the play in their end, the share
  in the left third of the ice (`lane_left`, 0.89) and in the right third (`lane_right`, 0.86), the thirds starting 14
  ft from the middle; with the play in our end the share outside our blue line (`out`, 0.81) and low in our zone, from
  the tops of the circles down (`low`, V <= -54, 0.78). The rink draws the rest too: the centre lane (0.54: forwards
  differ little in it, sd 0.047 against 0.127 for the left third) and the top of our zone (0.70). The camera puts a
  forward in the left third 0.324 of the time with our net at one end of the picture and 0.258 at the other, so the
  lanes are worked out for each end and averaged, as a D's left. White games read within 0.012 of the others on all of
  them. By rink the pooled `low` runs 0.255-0.336 and `out` 0.216-0.275, so they compare teammates, not teams. A
  forward is labeled 70% of his seconds on the ice with the play in our end (a defenseman 44%), but his track drops
  out more low in our zone (0.74 gap seconds per labeled second, 0.25-0.27 above it): `low` reads about 6 points low
  (0.285 against 0.349 with the gaps split between the bands before and after) and the top of our zone 4.5 high, the
  season means with and without the gaps correlating 0.98 (`low`), 0.97 (`out`) and 0.99 (the lanes). Measured and not
  built: his depth with the play in their end (the share below the dots 0.63, not in their zone 0.52, up to 20 ft past
  their blue line 0.47, his median depth 0.58); his lane with the play in our end (0.91 and 0.92, but the season means
  correlate 0.88 with the lanes in their end, so the rink shows a lane once); lane by depth cells in our zone
  (0.67-0.92, ten numbers a rink). Backfilled for the 51 games; nothing else in a `game.json` or `shifts.csv` moved.

Measured and not built: a D's share in front of our net (his track drops out there: 0.93 gap seconds per labeled
second at the net-front spot, 0.41 elsewhere, and 45% of the last frames before a gap are there against 31% of all),
the cushion on rushes (reliability 0.58, and it moves with the rink), D pairs (only 3 pairs had 3+ games of 20 s
together, and their spacing didn't repeat), and anything about changes on the fly, a shift's age, staying on through a
whistle or rest. One team-level finding, not built: when two or more of ours change together with the play in our end,
the next 20 s have 15 points more time in our end than matched moments without a change (132 events; game bootstrap +8
to +22 points; goals against in the next 30 s no different). It is an association only: a change may follow the
pressure rather than cause it.

Measured again in the second pass and not published: a D's time near our net. His labeled frames cover 44% of his time
when we defend and miss about half of his time at the net. Filling his track's gaps within the shift brings the miss
down to 3-10%, but then 45% of the number is interpolated, it reads 0.06 lower in white games and up to 0.1 off by
rink, and on Turbo Kings and Y the spread between teammates is no larger than the noise. Publishing it needs the
tracker to keep defensemen labeled at the net. Nor pinches per minute (reliability 0.57: it depends on how long a
track holds unbroken).

## What a game and a fetch take

On the 14 games since Nov 1 a game took a median 109 minutes from start to "ready to publish" on the Windows PC (65
to 149, leaving out two broken by outside events): 28 minutes of active session time and 77 of waiting on background
work (fetch 26, the lineup checkers 26, the goal checker 12, the reviewers 6, the clips 4). By stage: fetch 29 (24
to 38), prepare to the first solve 16 (6 to 35), the lineup loop 47 (20 to 79, a median two rounds), the last solve
to ready 8. A median game was 142 M tokens: the lineup checkers 28%, the reviewers 27%, the main session 26%, the
goal and penalty checks 16%. On an M-series Mac it takes a few hours more, where detection alone is about two hours.
YouTube's bot block has added anything from nothing to hours: three of the four games fetched on Oct 31 needed the
user's browser cookies (`run_game.py download --cookies firefox`, which the user runs), and one waited nearly three
hours for the block to lift; Beerteam's Nov 14 video met it on Nov 19, and the user's cookies line took 1.6 minutes.

The first game under the Nov 18 rework, Beerteam's Nov 14 (processed Nov 19), is one game, with one unusual skater:
our #54 skated in a dark green jersey the tracker can't see and was traced by eye, about 22.5 minutes and 39.4 M
tokens of it (seven tracers 33.7 M, the main session 5.7 M). Against the medians above, in parentheses: 129.7 minutes
to "ready to publish", about 107 without that skater (109); 36.9 active and 91.0 waiting (28 and 77); fetch 19.6 with
its 1.6-minute download (29); 9.5 minutes waiting on reviewers, 7.2 of them on 3 reviewers the harness refused (6);
1.05 on the goal and penalty checkers, run beside prepare and the review (12); the lineup loop one round, 3 checkers,
11 spans and 7.4 M tokens (two rounds and 37 M); the clips 51 minutes and about 31 M tokens from the first clip
command to the second checker's return, with 2 checker rounds and 3 hand-briefed helpers (4 minutes of waiting on
clips); 134.2 M tokens in all, 94.8 M without the untracked skater and 89.8 M also without the reviewers' A/B (142 M);
the main session 30.4 M, the review 4.6% of it (40.9 M and 39%); 49 subagents; and one clip the user complained about,
their goal 2, "doesn't have actual scorer in the slow-mo replay" (a clip complaint in 7 of the 14 games).

What's left from the reviews of the processed games (Oct 22, 2026: the first 29; Nov 1: 39; Nov 18: 53 published, 47
archived, 14 of them since Nov 1, with every stage log and session timed and every hand-made lineup fix counted). The
by-eye lineup checks are still the biggest cost: 13 to 70 on/off spans a game (median 28.5; Renton's re-aimed camera a
median 27.5, with about 10 bench pieces a game), and no measured change has beaten the checkers at it yet. What they
contribute, measured by solving every archived game without its hand-made spans (`regress.py --strip-spans`): the
solver alone leaves a median of 7 lineup windows and 7.3 minutes of ice time per game moved against the published
sheet, and inside the checkers' `off` spans it has the player on for 90% of the seconds (the 56% of Nov 1 was dragged
down by three long spans for players who had left). The regress baseline on Nov 19: 46 of 48 archived games identical,
the same two Blue Wings games as since Oct 22.

Fetch, on the 13 full fetches made with the Nov 2 code: 24.3 to 38.0 minutes, median 28.6; downloads 1.4 to 3.9 (one
of 14.5 with no error logged), and no bot block or cookies on any of them; the clock read in 1.1 to 1.4. Since Nov 19
the board scan decodes on the GPU and OCR runs in six single-threaded workers (items 1 and 4): TK's Nov 15 video (204k
crops), fetched again from its download on a quiet machine, took 18.5 minutes from the stages' start to done, against
25.3 with the code before (27.2 in its own fetch log). On other games the scan's part should be what it led OCR by on
the 13 fetches (0.6 to 6.7 minutes, median 5.0), and the OCR part smaller with fewer crops. The first fetch since,
Beerteam's Nov 14 (about 116k crops): 18.0 minutes after a 1.6-minute download, the board scan 5.7 on the GPU and
ending 10.4 minutes before detection, the last of the six OCR workers 14 s after detection (fetch now logs that line).

From the skill, until Dec 23, 2026:

- Fetch on the Windows PC (RTX 5090) took 24 to 38 minutes (median 29) on the 13 fetches from Nov 2 to 17: download
  1.5 to 4, detection 12 to 17 with OCR beside it, and the scoreboard scan, which finished last, 5 to 12 minutes after
  detection. Since Nov 19 the scan ends well before detection, and OCR ended 1.7 to 2.7 minutes after it on TK's Nov
  15 video (204k crops, among the most), which took 18.5 to 22 minutes after its download against 25.3 before. A
  smaller video's scaling re-encode adds 5 to 7. A sleeping Mac stalls detection and kills reviewers.
- Every subagent's hand-back wakes the main session: reviewers did it 22 to 132 times a game, 39% of its tokens; 4.6%
  on Beerteam's Nov 14, in two batches.
- Several games in one session: in the two sessions that did it, the fourth and fifth games ran at 432 k and 521 k
  tokens of context per call, against 195 k for a median game. Compaction (7 of 14 games) came each time while idle,
  waiting on the user after "ready to publish".
- Subagents were about 70% of a game's tokens on the session's own model. Reviewers have "?" to fall back on and the
  lineup check catches what they miss; a checker's answer goes into the sheet or a clip without a second look, hence
  the higher effort (item 13).
- The goal and penalty checkers take a median 28 minutes: run after the review, they left the session idle 12 to 26
  minutes in 11 of 14 games; beside it on Beerteam's Nov 14, idle 1 minute.
- YouTube's bot check came last on Nov 19, on Beerteam's Nov 14 video; the cookies line took 1.6 minutes. On Nov 24
  the Oct 26 build of yt-dlp was older than YouTube's player (`n challenge solving failed`).
- `pk --write` on 16 archived games: 32 of 36 kills started and 32 ended within 15 s of the published ones.
- `regress.py` on Nov 19: 46 of 48 identical; Blue Wings' Sep 20 and Sep 27 predate the Oct 15 solver fixes.

## Clips and their checks

The user complained about a clip in 8 of 15 games, each one the session's own look had passed; on Nov 14 the checker
had caught it, filed as credit.

On the last approved cut of 221 clips in 30 games 16 warned before these checks and 20 after (five gained one, among
them Beerteam's Nov 14 goal-1's final cut, whose spot had been moved 52 px off his skates by hand); both bad first
cuts of November (Beerteam's Nov 14 goal-1, Blue Wings' Nov 7 goal-11, Charnysh's) had none before and warn now.

Who scored: On Beerteam's Nov 14 goal-2 and Blue Wings' Nov 7 goal-11 the first checkers watched the crease and took
the wrong player or nobody for the shooter; the sheet's scorer had shot from the far point and the far boards. With
the rule in the brief it still happened on TK's Dec 6 goal 6: the goal checker and two clip checkers took Bronnikov
#74 in the slot for the shooter, and Petrov #18, the sheet's scorer, had skated onto a puck coming back along the far
boards and swept it at the net 0.4 s earlier, as the user's "more focus on Petrov" on the review page said. So a
`scorer_seen` in the slot or at the crease with the sheet's scorer on the far boards or at the point within a second
of `t` is a question, not a finding: look at quarter-second crops of the sheet's scorer's stick yourself before the
summary asks "who scored?". A highlight the team asks for that the video doesn't show (Olyanich's "post at the end of
the 3rd" that day: no puck seen coming off the iron in any of his shifts) takes a hand-written brief like a disallowed
goal's, about 17 minutes and 340 k tokens for a period's worth of one player's shifts; ask for the clock or the net
first when the user is at hand, and send the nearest plays as clips to pick from when they aren't.

## A skater of ours in another colour

Beerteam's Nov 14: Pfeifer #54 skated in a dark green jersey that fails the light-blue test (torso blue 0.01, dark
0.28, the same as a referee), so he had no tracks, crops or review rows. Count our skaters on `frame600_small.jpg`:
four in our colour and a fifth in another is the sign. The first solve still filled 95-97% by stretching the other ten
over his minutes: 18 of its 20 short-handed windows touched his shifts, but they covered 12 of his 15 shifts and 731
of his 2,026 s, so the lineup checkers alone would have found a third of him. Colour can't trace him from the video
(dark green reads as black at the far boards; a count of dark figures on the ice was too noisy). What worked: seven
by-eye tracers (halves of the 1st and 2nd, thirds of the 3rd; Opus at high, 11.7 to 17.1 minutes each, 33.7 M tokens
in all, cumulative) on a brief asking for every step through the bench door, a `--note` for the reviewers and
checkers, and a line to the goal and penalty checkers already running. The lineup loop then ended in one round. Now
`run_game.py trace $W <n> --look "..."` writes those briefs (`pipeline/trace_prompt.md`, parts of at most 600 s,
`--part`) and `trace --apply` adds the `on` spans; the solve holds such a player off outside them (`run2.py`), so no
`off` spans (that game needed 17 by hand: without them the solver had him on 96 s too long). The seven answers fed to
`trace --apply` give the same 15 shifts and the published solve. The lineup check names him at the first solve when
the sheet marks him playing; without a sheet it flags a game with one of ours short in 15+ s windows over 15% of it,
filled under 98% (only this game, 23% at 96.8%, among the 48 solved without spans). A player left out of a solve is
named with why and his spans. The brief and answers are in that game's `green54/`. Before tracing a skater the sheet
doesn't mark playing, see which bench he changes at (two or three `frames` of both benches at a line change): on Blue
Wings' Nov 22 game a black #31 with light-blue stripes was taken for our sub Sourov #31 on the reviewers' reads, seven
tracers were launched and reviewers and checkers were given a note that he was ours, and the first tracer back found
him climbing into the Gnomies' bench (25 minutes and a misleading note to take back). The first solve's sign was
there: with him as ours it had 6 on the ice in two of his windows.

## Shot maps and save clips

The goalie's saves. Measured, Dec 15, 2026 (the first two): LADA Y at Weekday Benders, 20 of 36 stops briefed (picked
by hand from the notes), one checker 7.3 minutes and 0.19 M tokens, one 5, one 4 and eight 3s, four clips; LADA R at
Flounders, 20 of 26, 8.3 minutes and 0.19 M tokens, one 5, one 4 and seven 3s, four clips. The first cut of a rush
waited 6 s on empty ice and the others showed the net alone for 3 s before the play: hence the clip's times in
`references/shotmap.md`.

The goalie's shot map. TK vs Roadrunners, Dec 13, 2026 (Renton, the first one, done in two passes by hand before
`shotmap.py`): all 30 of the sheet's shots found; about 1.65 M tokens, 1 M of it four Opus checkers at high effort for
9 minutes each; 10 of 30 marks unsure. `apply` on those answers gives the published marks again.

LADA Y at Weekday Benders, Dec 14, 2026 (Snoqualmie A, the first with `shotmap.py`): 38 of the sheet's 39 shots; six
Opus checkers at high effort, 7 to 17 minutes each, 1.32 M tokens between them (0.15 to 0.28 M each); 8 of 38 marks
unsure. What the checkers asked for: the puck marked on the tiles, a jersey number beside each letter, a warning for a
box that ends at the waist, and a search window that reaches back to the last whistle.

LADA R at Flounders, Dec 14, 2026 (Renton, the board read by a checker): 30 of the board's 32 shots, the sheet's total
(two counts in the 3rd had no shot near them); the board checker 2.6 minutes and 0.14 M tokens, five shot checkers 7
to 11 minutes and 0.21 to 0.29 M each, 1.36 M in all; 13 of 30 marks unsure, most of them pokes in scrambles where the
puck is never seen. The checkers asked again for the puck marked on the tiles, numbers beside the letters and a fixed
crop for the scan sheets (they took the changing crops for a moving camera; it is steady to 0.2 px).

The team's own shots, TK vs Roadrunners, Dec 13, 2026: the board checker 2 minutes and 0.12 M tokens, four shot
checkers 10.5 to 13.5 minutes and 0.25 to 0.36 M each, 1.29 M in all; 24 of the board's 24 shots, the sheet's count
each period; 8 unsure; 17 of 24 `loose` (we crash the net and keep poking), which says little, so the outcome words
may need rethinking for our side.

The team's own shots, both Dec 14 games, done on Dec 17: LADA Y 28 of the board's 32 (three double counts on the
board, a count with nothing near it), six checkers at 10 to 15 minutes and 0.16 to 0.25 M tokens each; LADA R 19 of
20, a board checker (2 minutes, 0.12 M) and three shot checkers at 0.25 to 0.28 M each.

The skill's estimate on Dec 17 for the team's own map on a new game: about 15 minutes and 1.3 M tokens.

## The trends page's positioning

The trends page's Positioning section shows the average of his games in a role (each game's value from its parts,
counting once), for a skater with 4+ games in it. Each defenseman is a small rink attacking up, most games first, each
band shaded by the share of his time there and carrying its number: with the play in their end Deep (`deep`), At their
blue line (`inside - deep`) and Not in their zone (`1 - inside`); with the play in our end the left and right halves
of our zone (season.json's `side_share` for his `side`, larger type; the plain `left` for "both"). Each forward is a
rink too: with the play in their end the left, centre and right lanes (`lane_left`, the rest, `lane_right`; his wing
larger where one side leads by 10 points), with the play in our end Not in our zone (`out`), Top of our zone (the
rest) and Low in our zone (`low`). Every rink carries the ice's markings over its shading (the end circles and dots,
the center circle, the dots outside the blue lines, the creases), the end circles' tops on the edge of the forwards'
Low band; a number that a circle runs behind is haloed in its band's colour. Under them a plain sortable table of the
forwards' depth, high forward and back on rushes (it had range bars, a dot between the lowest and the highest, which
were read as a place on the ice).

## The ready list

The first game taken from it (Blue Wings' Nov 22, processed Dec 6) taught three things. Its `resolution` said "2048p"
for a video YouTube served at 3840x1920 minutes later (the pipeline hadn't waited for 4K; Igor took it as a bug), so
check what YouTube offers whatever the list says. The trim is tight: the video opened at the opening faceoff and ended
45 s of clock before the final horn, right after a goal, so look at `video_end.jpg` and expect `--video-ends-early`.
And its own start-of-game detection failed that day because the game began in LiveBarn's second file (Igor's words),
so a game can take longer to appear than his usual 15 minutes.

The second (Turbo Kings' Dec 6) was listed as "hd (yt-dlp probe unavailable after soak)" and was 3840x1536 on YouTube:
his cloud probe gets YouTube's bot check, so since Dec 7 it waits 30 minutes after HD and lists the game without
knowing. The check is ours since Dec 7, 2026 (the user's word; his issue #128), and he may list a game as soon as HD
is processed: before downloading, fetch and `download` look at what YouTube offers (`wait_for_4k`; 4K is width 3840 or
more, or height 2160 or more, since these panoramic uploads come out 3840x1536 and 3840x1920). For a video of the list
whose upload was 4K (`video.source_width`, `source_height`) they look again every 5 minutes and stop 2 hours after the
game was listed, saying what there is; `--no-4k-wait` takes it. When the streams can't be listed at all (the bot check
on this PC too), they go on once the game has been listed for 30 minutes. A video that isn't in the list is taken as
it is, with a line saying its size. `ready` prints the upload's size and what YouTube has now. Before this the
download took the best stream there was and fetch scaled a smaller one up without a word.
