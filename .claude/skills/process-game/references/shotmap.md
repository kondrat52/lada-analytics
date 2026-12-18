# The shot map

The card "Shot map" in a game page's "In goal": one mark per shot on our net, placed where the shooter stood, shaped by
what became of the shot (covered, controlled rebound, loose rebound, goal, unclear), with a one-sentence tooltip and a
link into the video. The user wants it on every new game (Dec 15, 2026). It is on the game page only: not in the feed,
not in the API. `pipeline/shotmap.py` makes it; `build_report.shot_map` has the format.

Nothing tracks the puck. The arena scoreboard counts shots on goal (the scorekeeper presses a button a few seconds
after each one), so the board says roughly when each shot was, a checker finds it in the video and points at the
shooter, and the detector's box for that player gives the spot.

## The steps

```sh
$PY pipeline/shotmap.py board $W     # W/scratch/shots/board_<P>_<n>.jpg, board_key.jpg and prompt_board.md
$PY pipeline/shotmap.py ocr $W       # or, on a board that is always lit: board.json from shots.py's read of it
$PY pipeline/shotmap.py brief $W     # from the board checker's board.json: prompt_g<n>.md, up to 8 shots each
$PY pipeline/shotmap.py apply $W     # the answers -> W/shot_map.json, and a "to look at" list
```

1. **`board`**, as soon as the periods are set (step 2): it needs `scoreboard.npy`, `periods.json` and `sheet.json`
   (who is home; `--us home|guest` without one). One general-purpose subagent (`model: "opus"`, `effort: "high"`) on
   `prompt_board.md`: "Read <brief> and do exactly what it says." It writes `board.json`, every change of the
   opponents' number per period. It counts against the 20 subagents: launch it with the goal and penalty checkers and
   give `review` a `--batch` one smaller.
   **`ocr`** in its place where the board never goes dark (Snoqualmie: `board` made 26 sheets there, too many to
   read): `shots.py $W --us home|guest` first, then `ocr` writes `board.json` from its series and
   `board_ocr_<n>.jpg`, the number 2 s before and 1 s after each change. Read those sheets yourself: a pair that shows
   the same number on both sides is a change the OCR placed late (it places one at its first confident read of the new
   number; 6 of 39 on Y's Dec 14, up to 3 s late). Find the true second with `boardsheet $W OUT T0 T1 [STEP]` and
   correct `board.json` by hand (`"by_eye": true`). The per-period counts must come to the sheet's, or to the board's
   own last number.
2. **`brief`**, when `board.json` is there: one subagent per `prompt_g<n>.md` (`model: "opus"`, `effort: "high"`),
   all in one message, each writing `answers_g<n>.json`. They need `dets.csv` and the video, not the solve: launch
   them when the reviewers are back, beside the lineup loop (5 or 6 briefs for 30 shots).
3. **`apply`**, after `highlights --write` (it marks the goals against from `highlights.json` and gives each the
   sheet's clock). It writes `$W/shot_map.json` and prints every mark and what to look at. `--force` writes it again
   and loses hand edits.
4. Read every note and edit `shot_map.json` by hand: one short sentence each, the shooter by number ("#23", "an
   opponent"), what the goalie did, nothing about where on the ice (the user, Dec 14: "if we can't trust it let's just
   remove all distances", and no "jam"), no seconds. `apply` lists the notes that break this. Fix a wrong outcome or a
   mark in the wrong place the same way (`h` across, -42.5 to 42.5; `v` along, our goal line at -89).
5. `publish` copies `$W/shot_map.json` into `game.json` (the folder's file wins over an earlier publish's; without the
   file an earlier publish's map stays). Look at the card on the page before calling the game ready.

It must not hold up "ready to publish" for long: if the board can't be read (`board.json` is `{}`), the rink has no
camera calibration, or the checkers find fewer than about two thirds of the sheet's shots, publish without a map and
say so in the summary. Never invent a mark.

## What it can and cannot say

- Side to side a mark is good. Its distance from the net is good to 5 to 10 ft at best: 10 px of the picture is 4 to
  5 ft of depth at the nets, and a box's foot point is not always the skates. So the page gives no distances and the
  note under the map says "roughly". A spot behind the goal line is put on it.
- A mark is where the shooter stood at the release, not where the puck went.
- `unsure` (the "?" in the tooltip) is set when the checker's `sure` is low, the play may not have been the counted
  shot (`shot: "doubt"`), or the spot was read by eye without a box.
- The board's count can differ from the sheet's by a shot or two; the map follows the board. Say in the summary when
  they differ.
- A mark that looks too far out is usually right. The cameras look at the nets from far away and low, so depth is
  squeezed: at Snoqualmie's nets the whole crease is 10 to 20 px tall, and a skater whose stick seems to touch the
  goalie can be 20 ft out (Y's Dec 14 goal against: "jammed in at the crease" by eye, 24 ft out by his skates). Before
  moving a mark by eye, draw the goal line, crease and end circles through the calibration onto a frame
  (`rinkcam.camera(...)` over a grid of pixels) and look; move it only if those sit wrong.
- The tiles letter everyone on the ice, ours too: opponents' jerseys can pass our colour test (Weekday Benders' white
  with royal blue shoulders), and a shooter without a letter has to be placed by eye.
- A goal against is one of the board's shots: `apply` gives the outcome `goal` to the entry at its count, but the
  checker may have put that entry on an earlier play (on Dec 14 a drive 3 s before the goal). Set the goal's mark from
  the goal checker's `shot` (time and skates) by hand and write its note.
- A count with no shot near it (the scorekeeper's slip, or a press much later) stays off the map: 38 of 39 on Dec 14.
  A checker who looks back to the last whistle sometimes finds it (a breakaway 25 s before the count).
- The board's lamps flicker and the shots number is dark for stretches (half of the game at Renton on Dec 13): the
  sheets show only lit seconds, and a change across a dark stretch gives the shot a window as long as the stretch.
- A goal checker's `shot` for a shooter with no detection is his own estimate of a body, not of skates: at Renton's
  right net two of them fell 30 to 55 ft behind the goal line on LADA R's Dec 14, and `apply` then pins the mark to
  the goal line far from the net. Put such a goal at the post the checker names (the goal line's centre and both
  posts in pixels come from a grid of `rinkcam.camera(...)`).
- Two counts in one dark stretch with a goal in it: one is the goal, the other the shot before it, and a poke after
  the goal's whistle is no shot (LADA R's Dec 14: the board went 12 to 14 across a wrap-around goal).
- A sheet without a period's shots (LADA R's Dec 14 had both first periods under the 1st) makes the page's saves by
  period read "-2 of 0": read both shots numbers at each period's end off `boardsheet` tiles and, where they add up
  to the sheet's totals, put the split in `W/sheet.json` (the sheet's own under `shots_as_on_sheet`) and say so in
  the notes.

## The goalie's saves

```sh
$PY pipeline/saves.py brief $W                 # W/scratch/saves/prompt.md: the stops that read best, 20 at most
$PY pipeline/saves.py apply $W <game-id>       # clips/save-<k>.mp4, scratch/saves/save-<k>.jpg, W/saves.json
```

The user wants save clips on every new game (Dec 15, 2026, after asking where LADA Y's were). They come from the shot
map: `brief` lists the stops (not the goals), best first by the shot checkers' `save` rating (their brief asks for one
since Dec 15; a game without ratings takes the sure ones first, and `--pick T ...` names them by hand), and one
general-purpose subagent (`model: "opus"`, `effort: "high"`) rates each on video, gives the second of the save, the
shooter's spot, a rush's start and a one-sentence caption, and ranks its five best (`top`).

- `apply` cuts the stops rated 4 or 5 (six at most), filled to four with the 3s in the checker's top five, and marks
  the best three of the 4s and 5s as `best` ("Best saves" in "In goal"). A clip is a goal clip at our net: 6 s before
  the save to 6 s after, then the zoomed half-speed replay from 3 s before. A rush (the checker's `start`) starts 3 s
  before the start with the camera on a straight line from there to the shot, drawn back at the same speed
  (`scratch/saves/save-<k>_carrier.csv`).
- Look at each sheet once: the goalie and the shooter in the frame at the save, live and in the replay. A wrong
  second or spot: change `answers.json` and `apply --recut K` (it leaves `saves.json` alone). `--only N,N` takes
  those candidates in place of the choice.
- Write the notes in `saves.json` by hand: "3rd period, clock 8:05: ..." and one sentence that names our goalie, the
  opponent by number and what the goalie did, without "jam".
- `publish` copies `W/saves.json` into `game.json`'s `saves`; they are on the game page only (not the feed, not the
  API). Send the user the clips with the goals'.
- A checker that says the camera pans (Y's Dec 14) is looking at its own crops: the picture is fixed, and its pixel
  spots were good enough for the clips.
- A rating is not proof of a shot. On LADA R's Dec 14 the checker's 5 and one of its 3s were an opponent skating into
  the goalie with no shot, and the stops came 3 to 4 s later, after the replay had ended (the user's "slomo ends too
  early? no save there", on both). The brief now asks for the release and for the last stop of a sequence; when the
  user doubts a clip, a second checker gets a hand-written brief with the doubt as a lead (`prompt_recheck.md` in
  that folder), its answer replaces the first in `answers.json`, and `apply` picks again.
- In `answers.json`, `replay_from` (a video second) starts the replay there, for a stand of several stops, and `path`
  (`[[t, x, y], ...]`, by hand) bends a rush's camera line through where the carrier was, when he reached the net
  seconds before the stop that counts.

Measured, Dec 15, 2026 (the first two): LADA Y at Weekday Benders, 20 of 36 stops briefed (picked by hand from the
notes), one checker 7.3 minutes and 0.19 M tokens, one 5, one 4 and eight 3s, four clips; LADA R at Flounders, 20 of
26, 8.3 minutes and 0.19 M tokens, one 5, one 4 and seven 3s, four clips. The first cut of a rush waited 6 s on empty
ice and the others showed the net alone for 3 s before the play: hence the times above.

## Measured

TK vs Roadrunners, Dec 13, 2026 (Renton, the first one, done in two passes by hand before `shotmap.py`): all 30 of the
sheet's shots found; about 1.65 M tokens, 1 M of it four Opus checkers at high effort for 9 minutes each; 10 of 30
marks unsure. `apply` on those answers gives the published marks again.

LADA Y at Weekday Benders, Dec 14, 2026 (Snoqualmie A, the first with `shotmap.py`): 38 of the sheet's 39 shots; six
Opus checkers at high effort, 7 to 17 minutes each, 1.32 M tokens between them (0.15 to 0.28 M each); 8 of 38 marks
unsure. What the checkers asked for: the puck marked on the tiles, a jersey number beside each letter, a warning for a
box that ends at the waist, and a search window that reaches back to the last whistle.

LADA R at Flounders, Dec 14, 2026 (Renton, the board read by a checker): 30 of the board's 32 shots, the sheet's total
(two counts in the 3rd had no shot near them); the board checker 2.6 minutes and 0.14 M tokens, five shot checkers 7
to 11 minutes and 0.21 to 0.29 M each, 1.36 M in all; 13 of 30 marks unsure, most of them pokes in scrambles where
the puck is never seen. The checkers asked again for the puck marked on the tiles, numbers beside the letters and a
fixed crop for the scan sheets (they took the changing crops for a moving camera; it is steady to 0.2 px).

## Our shots on their net (a draft, not a step yet)

The user asked on Dec 15, 2026 for "a shot map for us in attack". Every `shotmap.py` command takes `--ours`: it reads
our shots number on the board, looks at the other end, asks the checkers for our shooter (`who`, the number they read,
in place of `save`), works in `$W/scratch/shots_for` and writes `$W/shot_map_for.json`, stored the ice map's way
round (their goal line at v +89) with `player` on each mark. `build_report.shot_map_for` and the template's "Our
shots" section (under Players) draw it from `game.json`'s `shot_map_for`, with a list of shooters; the page's selected
player lights his marks. `publish` does not copy the file yet: that, and a place for shots in the Players table and
the trends, wait for the user's word on the draft.

- `player` is the checker's read, else the labeled track within 40 px of the spot. On TK vs Roadrunners, Dec 13 the
  two both answered on 16 of 24 shots and differed on 3, and the read was right each time (a neighbour's track 51 px
  away, a track carrying a line-mate's number, a pile at the net). A shot named by the track alone is listed by
  `apply`: look, and put the number in the note.
- A goal's `player` is the sheet's scorer, whatever the mark says.
- Measured there: the board checker 2 minutes and 0.12 M tokens, four shot checkers 10.5 to 13.5 minutes and 0.25 to
  0.36 M each, 1.29 M in all; 24 of the board's 24 shots, the sheet's count each period; 8 unsure; 17 of 24 `loose`
  (we crash the net and keep poking), which says little, so the outcome words may need rethinking for our side.
- The same limit as the goalie's map: both goals scored at the crease sit 25 and 45 ft from the goal line on the map.
