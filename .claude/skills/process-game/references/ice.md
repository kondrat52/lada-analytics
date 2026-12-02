# Ice maps

Where each of our skaters was on the ice during their shifts: the game page's "Ice map" section (the team's map
beside a picked player's, zone shares written on the ice) and `ice` in the feed's game file (`API.md`). Publish
makes them (`pipeline/ice.py`) for a game at a rink whose camera is calibrated in `pipeline/cams/<rink>.json`; any
other game has none, and its page leaves the section out. To add or refresh one game's maps without republishing:

```sh
$PY pipeline/ice.py $W teams/<slug>/games/<id>/game.json     # prints each player's zone shares, writes "ice"
TEAM=<slug> $PY pipeline/build_site.py
```

An archived work folder has everything this needs (tracks, segments, shifts, periods, `boards_poly.npy`).

How a position is made: a player's labeled tracks (`segs_final.csv`) inside his shifts (`shifts_all.csv`), each foot
point mapped onto the ice by the rink's calibration (`pipeline/rinkcam.py`), our net always at the bottom. A
labeled piece that spends most of its time in their crease is dropped: on TK's Oct 25 their goalie's white passed
our jersey test and 23 pieces of his track carried our numbers by chaining. About 70–85% of a player's ice time has
a labeled position; scrums and the far boards count less.

Read the zone shares once per game: defencemen at 45–60% in our zone and centers' hot spots on the faceoff dots
held on the first two calibrated games. A map with a hot spot in their crease, or everyone's share far off what the play
looked like, means a bad label or a calibration that no longer fits (a camera moved or re-aimed).

## Where the play is, roles and positioning

The calibration also gives where the play is each second (`zones.play_position`: the median position in feet of
everyone detected on the ice, 6 or more, our net at V = -89), and publish makes three things from it:

- `zones` in `game.json`, time in offence and defence for the trends page: live play with the play past their blue
  line (V > 25) or behind ours (V < -25), `"basis": "ft"`. A rink without a calibration falls back to the picture's
  thirds (`"px"`), which count 4 to 8 points more time in both ends; the trends page draws those games as rings and
  leaves them out of its tiles. Six early games (TK's five to Oct 10, Blue Wings' Sep 13) have no work folder left
  and stay `"px"` (TK's Sep 13 has no zones at all).
- each skater's role that game, `positions.players[n].role` (`pipeline/positioning.py`): over live play outside
  our penalty kills (our power plays included: the opponents' penalties are timed only in games published from Nov
  23) with 4+ of ours labeled, the share of frames in which he was one of our two deepest; D at 0.6+, F at 0.4 and
  under, null in between or under 10 s. The game page tags D or F after the name.
- the parts of the season positioning numbers, in seconds, which no game page shows (a single game's don't repeat):
  a D's `left` ([seconds on the left, seconds] with the play in our end, once with our net at the picture's left and
  once at its right), `inside` (inside their blue line with the play in their end) and `deep` (15 ft or more past
  their blue line, V > 40, in the same frames as `inside`); an F's `depth` ([median V, seconds] in our end), `high`
  (our highest forward in their end, 2+ forwards labeled), `goal_side` (on rushes against), `lane` ([seconds in the
  left third, in the right third, seconds] with the play in their end, once for each end of the picture), `low`
  (from the tops of our circles down, V <= -54, with the play in our end) and `out` (outside our blue line, the same
  frames). The trends page's
  Positioning section shows the average of his games in a role (each game's value from its parts, counting once), for
  a skater with 4+ games in it. Each defenseman is a small rink attacking up, most games first, each band shaded by
  the share of his time there and carrying its number: with the play in their end Deep (`deep`), At their blue line
  (`inside - deep`) and Not in their zone (`1 - inside`); with the play in our end the left and right halves of our
  zone (season.json's `side_share` for his `side`, larger type; the plain `left` for "both"). Each forward is a rink
  too: with the play in their end the left, centre and right lanes (`lane_left`, the rest, `lane_right`; his wing
  larger where one side leads by 10 points), with the play in our end Not in our zone (`out`), Top of our zone (the
  rest) and Low in our zone (`low`). Every rink carries the ice's markings over its shading (the end circles and
  dots, the center circle, the dots outside the blue lines, the creases), the end circles' tops on the edge of the
  forwards' Low band; a number that a circle runs behind is haloed in its band's colour. Under them a plain sortable table of the forwards' depth, high forward and
  back on rushes (it had range bars, a dot between the lowest and the highest, which were read as a place on the
  ice).

To redo them for one game, or for every published game that still has its work folder (and, for every game, the
stoppages moved after the goals, which needs no work folder), without republishing:

```sh
$PY pipeline/positioning.py $W teams/<slug>/games/<id>/game.json   # prints each skater's role and game values, writes "positions"
$PY pipeline/backfill.py [--team <slug>] [--only <id>] [--dry-run]  # every published game, then build_site.py
```

`positioning.py` alone doesn't move the stoppages or rewrite `zones`; `backfill.py` does all of it, one game at a
time (each loads its 80 MB `dets.csv`, about 7 s). Both start the goal correction from the motion estimate,
`game.json`'s `stoppages_raw` (backfill takes the work folder's `stoppages.json` where there is one). A game whose work folder is
missing a file is reported and left as it was; the rest go on and the sites are still rebuilt.

## Calibrated rinks

| Rink (`rink.py`) | Model | Fitted on | Fit |
|---|---|---|---|
| `snoqualmie` (A) | pano | BW Oct 25, the LiveBarn file | markings 0.3 ft median; their goalie at X +-83-84 |
| `snoqualmie2` (B) | fisheye + warp | TK Oct 25, YouTube 3824x2160 | markings 0.4 ft median, 1.4 ft 90%; their goalie at X +-83-88 |
| `renton2` (new camera; `renton2band`, `renton2thin` are it framed lower) | fisheye + warp | TK Oct 17, YouTube 3840x1920 | markings 0.2 ft median, 0.7 ft 90%, from the boards, center line, faint blue lines and nets; the end zones are seen edge-on, so near the end boards a few px is a few feet |
| `renton2nov` (the new camera re-aimed, from Nov 7) | fisheye + warp | TK Nov 8, YouTube 3840x1920 | markings 0.2 ft median, 0.67 ft 90%, from the same marks as `renton2`; their goalie at X +-90-91 and the nets 1.7-2.2 ft off (the end zones edge-on again). Fitting the near boards' new yellow stripe as their base (`boards_near`) instead of `boards_near_top` changed nothing |
| `renton2nov30` (the new camera rolled 4 degrees and tipped up, from Nov 30) | fisheye + warp | Y Nov 30, YouTube 3840x1920 | markings 0.24 ft median, 0.77 ft 90%, from the same marks as `renton2`; their goalie at X +-88-89, the nets 2.0 ft off, 0.22% of our track points off the ice |
| `renton` (old camera, to Oct 4) | fisheye + warp | BW Oct 3, YouTube 3600x1596 scaled | markings 0.16 ft median from the boards, center line, kickplate marks and nets (no other paint left); a faint ring held out lands 2.3 ft from its neutral dot |
| `kirkland` | fisheye + warp | Y Oct 5, YouTube 3840x1536 | markings 0.2 ft median, 0.85 ft 90%; their goalie at X +-82-83 |

A camera's videos aren't all framed alike: Snoqualmie A's YouTube cuts sit 52 px above its LiveBarn files, Renton's
new camera's LiveBarn cuts 266 and 62 px below its YouTube one (`cams/renton2band.json` and `renton2thin.json` just
say `same_as: renton2`), and Renton's old camera was turned 0.2 degrees on Sep 13-14. `rinkcam.align` turns and shifts
each game's pixels so its own far-boards curve (`boards_poly.npy`) falls on the calibration video's (kept in the
camera file); a straight shift alone left the Sep 13-14 games' far end 7 ft out. Every rink LADA plays at so far
is calibrated (Oct 29, 2026); a new camera or rink needs one before its games get maps, and so does a camera
re-aimed so that its far-boards curve changes shape, not just position. Renton's on Nov 7 was one
(`renton2nov`): a turn and a shift can't make that curve fit. A roll is not (Renton's Nov 14 and 15 games, about 1 degree:
`rinks.md`, "A camera that moved"), since `align` turns each game's pixels anyway.

## Calibrating a rink

Needs one game's work folder at that rink with its video still in it (an archived folder has none: fetch it again,
or wait for the next game there). About half an hour of session time, most of it the landmark reader.

```sh
D=~/hockey-work/cal-<rink>
$PY pipeline/rinkcal.py frame $W $D            # the empty rink (median of 41 frames), enhanced, with gridded halves
```

Then one general-purpose subagent reads the painted markings into `$D/landmarks.json`, with this brief (fill in the
frame's size and where things are from `$D/half.jpg`):

> You are reading pixel positions of an ice rink's painted markings off one camera image, to calibrate a camera
> model; aim for ±5 source px (±3 for dots). `$D/half.jpg` is the whole frame at half size with rulers in source
> coordinates; `$D/left.jpg` and `$D/right.jpg` are its halves at 1:1 with a 50 px grid;
> `$PY pipeline/rinkcal.py crop $D X0 X1 Y0 Y1 [ZOOM] [plain]` writes `$D/lm/crop_X0_Y0.jpg`, a zoomed crop with a
> 10 px grid labeled in source px (`plain` crops the unenhanced median; the enhanced one exaggerates scuff marks).
> Keep crops to about 900x500 source px at zoom 2. [Describe the view: where the camera is, where the far boards,
> the nets, the center line, the blue lines and the near side are, with rough coordinates.] Write
> `$D/landmarks.json`, each key a list of [x, y] points on the painted line's middle (boards: where the ice meets
> them), an empty list if not visible: "center", "blue_left", "blue_right" (8-12 points each, spread along their
> whole length), "goal_left", "goal_right" (as many as visible), "net_left", "net_right" (the goal mouth's middle on
> the goal line), "dot_center", "dot_neutral_far_left/right", "dot_neutral_near_left/right",
> "dot_end_far_left/right", "dot_end_near_left/right" (one point each), "boards_far" (10-14 points, straight stretch
> only), "boards_near" (if the base is visible), "boards_end_left", "boards_end_right" (3-6 points behind each net),
> "circle_center" (14-20 points all around, near half included), "circle_end_near_left/right",
> "circle_end_far_left/right" (8-16 points of whatever arc is visible), "ref_crease" (the referee's 10 ft semicircle
> at the near boards, if that's what the arc there is), "center_far_crossing", "center_near_crossing" (where the
> center circle crosses the center line), and "notes" (anything uncertain). Left/right are the image's; far is away
> from the camera. Reply with one line per key: the key and its number of points.

The near side decides the fit: on rink A the first fit had nothing nearer than the neutral dots and put them 75 px
off; the near end circles, the referee's crease and the center circle's near half fixed it. Where the paint is worn
(Renton's new rink: no circles or dots, faint blue lines), the boards carry it: ask also for "boards_corner_*"
(points around each rounded corner's base), "center_far_boards" / "blue_left_far_boards" / "blue_right_far_boards"
(where the lines' marks on the kickplate meet the ice), and, for a low camera that can't see the near boards' base,
"boards_near_top" (the near boards' top edge, matched 3.5 ft up). Check the referee's crease is a 10 ft semicircle
against the near boards before using it: Renton's arc is a smaller D well out on the ice (key it "ref_crease_unused").

```sh
$PY pipeline/rinkcal.py fit $D $W pano         # or fisheye; writes pipeline/cams/<rink>.json and $D/check.jpg
```

`pano` suits a strip that the camera has already unrolled (lines curve gently, the far boards bow down at center);
`fisheye` a whole fisheye frame (the far boards bow up at center, the roof fills the top half). Look at
`$D/check.jpg` (every marking drawn back onto the frame: it should sit on the paint across the ice) and the printed
checks: markings within about half a foot (median), their goalie at X +-82..88 in each period, under 0.2% of our
on-ice track points off the ice. Then add the rink to the table above, run `ice.py` on the rink's games and rebuild.
