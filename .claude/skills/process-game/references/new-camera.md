# A moved camera, a new rink, a calibration

An ordinary game doesn't need this file. Read it when fetch's `framing` line names another class, a re-aim or "new
framing", when no class in `rink.py` fits the video, or when a rink has no ice-map calibration. The classes in use are
in `rinks.md`, the calibrated ones in `ice.md`.

## A camera that moved (Renton)

Where the far boards sit more than 20 px (median) off the usual curve of the Renton class fetch was given, its
`framing` line names another class whose curve fits within 25 px, or prints the turn and shift onto the given class's
ice-map camera (`rinkcam.align`). A smaller offset prints nothing, whatever the curve's shape.

A class that fits: fetch starts the board scan seconds after that line under the class it was given, so stop fetch,
move `$W/scoreboard.npy` and `$W/clock_reads.json` aside if they exist (the clock's reads are cached by `clock_box`,
which most Renton classes share), and run the same fetch with that `--rink`. Detection and OCR carry on (the classes
share `crop_top`); the board is scanned and read again and the periods and nets proposed again (into `periods.json`
unless you have edited it, else into `periods.proposed.json`).

A turn of up to 1.5 degrees is a roll: run as the given class if the nets, the bench and the board crop hold on
`frame600.png`, and the ice maps correct it. Beerteam's Nov 14 game (-0.90 degrees) and Turbo Kings', Blue Wings' and Doofers' Nov 15 games were such a roll
against `renton2nov` (-0.96 degrees, a 19 px drop, residuals 3 px across the middle; the center line leans about 30 px over the frame's height) and ran as `renton2nov`.

A larger turn, with the center line upright, is a re-aim: TK's Nov 8 game against `renton2` (-2.62 degrees; the curve
55 px higher at the left end and 108 px lower at the right, everything about 65 px left). Measure a new class off
`frame600.png` before the scoreboard scan runs: the board, nets, box posts, near boards and center line, each with a
ruler crop (`renton2nov`'s values in `rink.py` are an example), then calibrate the ice maps (below). Under the wrong
class the board crop catches only the board's edge, and the clock, the periods and `sb.jpg` with it.

The third case, a large turn with the center line leaning (LADA Y's Nov 30 game against `renton2nov`: -4.23 degrees,
the curve [847, 372, 288, 504, 1156], 32 px off across the middle and 132 at the ends after the turn), also needs a
class of its own: `renton2nov30`, measured in about 25 minutes while the download sat finished. Fetch goes on into
detection after the `framing` line, so stop it there. What that class needed beyond new numbers: `crop_top` (the far
boards 85 px higher put the heads of players there above 220), `board_band` (the curve's top above the old band), a
net height per net (`NETS_Y`, `net_y`: the roll put the nets 185 px apart in y, and the crease box and the clips' net
point use it), `clock_tilt` 35, and the ICE polygon traced off the near boards' blue cap and yellow stripe on the
median frame (`rinkcal.py frame`, which serves the ice-map calibration too; its landmark reader ran beside detection
and the fit came out at 0.24 ft). Draw the class back on `frame600.png` (curve, ICE, benches, crease boxes, board
crop) before fetching again, and move the aborted `full/` aside.

## A rink that isn't in `rink.py`

Stop before detection. You don't have to wait for the download to look at it:

```sh
U=$($PY -m yt_dlp -g -f 313 "<url>"); $FF -loglevel error -ss 600 -i "$U" -frames:v 1 $W/frame600.png   # FF: imageio_ffmpeg's ffmpeg
```

Add a class: `crop_top` above the heads of players at the far boards (a wrong crop silently loses them), the board
band, the ice polygon, the benches (with `bench_where`, `box_where` and `bench_view` for the briefs, and
`bench_by_jersey` once a few games show a rule), `brief`, the nets, `scoreboard` (x, y, w, h, all even: ffmpeg rounds
an odd crop of yuv420 video down, every raw frame read then drifts a row, and the scan shows two half boards and runs
short of the video), `clock_box` (the period clock's four digit cells inside that crop, x0, y0, x1, y1, as a level
rectangle) with `clock_tilt` (degrees it is turned to lie on the digits, positive when they slope down to the right;
31 at Renton's new camera), `shots_boxes`, `views`, `ref_boards`, and `board_lowest` if there's yellow lettering above
the boards. Run `boards.py` on the frame and draw its curve over it to the frame edges. Then YOLO on a few frames and
the jersey test under that lighting, and only then detection. Register the class in `RINKS`. Once the board is
scanned, `clock.py $W` prints the box's offset (a few px is normal; tens of px means it was measured on another
framing) and writes `clock_check.jpg`: each row should show 18:00, 18:00, 17:59 and the period's last seconds to 00.0.
Then calibrate the ice maps (below).

## Calibrating the ice maps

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
`fisheye` a whole fisheye frame (the far boards bow up at center, the roof fills the top half). Look at `$D/check.jpg`
(every marking drawn back onto the frame: it should sit on the paint across the ice) and the printed checks: markings
within about half a foot (median), their goalie at X +-82..88 in each period, under 0.2% of our on-ice track points
off the ice. Then add the rink to `ice.md`'s table, run `ice.py` on the rink's games and rebuild.
