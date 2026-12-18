"""Camera geometry per rink. The pipeline was built on Renton's wide cut; other rinks film from other spots.

`run_game.py fetch --rink NAME` writes {"rink": NAME} to W/full/rink.json, next to dets.csv, and every later step
finds it there (a folder without one is Renton). Pixels are in the full 4K frame (3840 wide).

Positions are a detection's foot x and `rel` = foot y minus the far-boards curve y at that x (boards_poly.npy from
boards.py; > 0 is below the boards line in the image). Bench rules work in "bench depth": how far a foot is past
the boards between the ice and our bench, in Renton pixels (a Renton player at the bench is ~65 px tall), so the
thresholds in shifts.py and run2.py hold at every rink. Negative = on the ice side.
"""
import json, os
import numpy as np
from matplotlib.path import Path

REF_XS = (200, 1000, 1920, 2800, 3640)   # where `ref_boards` gives each rink's usual far-boards curve (boards.py)


class Renton:
    """Camera high on the near side; both benches behind the far boards, one left of center and its mirror image
    right of center, with the penalty boxes between them. So far the away team (we wear light blue) has had the
    left one and the home team (white) the right one."""
    # one sentence for the gap checkers' "Rink:" line (run_game.py gaps): what the camera sees, where the benches and
    # boxes are. The docstrings keep the calibration history, which a checker doesn't need
    brief = ("Camera high on the near side at center; both benches are behind the far boards, one either side of "
             "center, with the penalty boxes between them.")
    crop_top = 560 / 1702         # detection band starts here (fraction of frame height); ceiling above
    board_band = (0.41, 0.76)     # rows where boards.py looks for the far boards' yellow kick plate (fractions)
    board_lowest = False          # boards.py: per column, only the lowest yellow run (yellow signs above the boards)
    size = (3840, 1702)           # fetch scales a smaller video of this view up to it (BW's Oct 3 came as 3600x1596)
    center_x = 1880
    nets = {"left": 540, "right": 3245}
    ocr_skip_depth = None         # OCR skips crops this deep in our bench (None: read everything)
    min_break = 25                # seconds of empty open ice that make an intermission
    bench_side = "left"           # our bench where rink.json has no "bench" (old folders keep resolving to it)
    # the bench our jersey has put us on (fetch sets rink.json's "bench" from it when --bench isn't given; a jersey
    # name's part before " vs "). Renton, every camera, Sep 13 - Nov 15, 2026: light blue on the left 15 of 15
    # games, white on the right 6 of 6
    bench_by_jersey = {"light blue": "left", "white": "right"}
    scoreboard = (3290, 690, 130, 80)  # x, y, w, h of the arena scoreboard (scoreboard.py)
    # the far-boards curve's y at REF_XS in the rink's usual framing, from the games so far; fetch measures a new
    # video against it. A late upload can sit tens of px low under a black band (LiveBarn's files): where the
    # geometry can't take that (`reframe`), fetch shifts the picture into place while it scales the video
    ref_boards, reframe = (903, 801, 788, 810, 928), False   # Sep 13-14 sat 10 px higher (the camera turned)
    shots_boxes = {"home": (47, 39, 59, 50), "guest": (65, 40, 78, 51)}   # shots-on-goal digits, in that crop (shots.py)
    clock_box, clock_tilt = (50, 3, 84, 19), 0   # period clock digits in that crop, levelled by the tilt (clock.py)
    white_v, dark_v = 160, 60     # process.py's torso colours: "white" = unsaturated and at least this bright, "dark" below
    blue_s = 70                   # ... and "blue" = a blue hue at least this saturated
    jerseys = {}                  # this rink's own colour tests for a jersey, in place of JERSEYS'
    # crops of the 4K frame for checking goals and penalties by eye (run_game.py frames --view): x0, x1, y0, y1
    views = {"rink": (0, 3840, 700, 1500), "left-net": (150, 1450, 720, 1070), "right-net": (2500, 3800, 720, 1070)}

    def __init__(self, board_poly, bench=None):
        self.P = board_poly
        self.mirror = bool(bench) and bench != self.bench_side

    def _bench_x(self, x):
        """x as if we sat on the left bench: the right one is its mirror image about center ice."""
        return 2 * self.center_x - x if self.mirror else x

    def onice(self, x, rel):
        return rel > 5

    def open_ice(self, x, rel):
        """Out on the ice, away from the boards: nobody here for min_break seconds means an intermission."""
        return self.onice(x, rel) & (rel > 60)

    def bench_depth(self, x, rel):
        return -rel

    def at_bench(self, x, rel):
        """At our bench: standing at its boards or behind them."""
        x = self._bench_x(x)
        return (x > 1340) & (x < 1760) & (rel < 15)

    def bench_zone(self, x, rel):
        """Off the ice but tracked anyway, to see players come and go."""
        x = self._bench_x(x)
        return (x > 1300) & (x < 1800) & (rel > -80)

    def in_crease(self, x, rel, net_x):
        """Our goalie's spot in front of net_x (the goalie's detections are dropped from skater tracking)."""
        return (np.abs(x - net_x) < 110) & (rel > 0) & (rel < 75)

    # where each bench and penalty box is in the picture, by side; the briefs (run_game.py) name the one on our side
    # ours and the other theirs, so a box is worded by where it is, never by "our bench"
    bench_where = {"left": "behind the far boards, left of center (only heads show above the boards; line changes "
                           "are tracks ending or starting at those boards)",
                   "right": "behind the far boards, right of center (only heads show above the boards; line changes "
                            "are tracks ending or starting at those boards)"}
    box_where = {"left": "the glassed compartment between the benches, just right of the left bench (x about 1740-1770)",
                 "right": "the compartment between the benches, just left of the right bench (x about 1945-2055)"}

    @property
    def side(self):
        return ("right" if self.bench_side == "left" else "left") if self.mirror else self.bench_side

    def bench_view(self):
        """A crop of our bench and its door for `run_game.py frames --view bench`: x0, x1, y0, y1 in the frame."""
        x0, x1 = sorted((self._bench_x(1300), self._bench_x(1800)))
        y = float(np.polyval(self.P, (x0 + x1) / 2)) if self.P is not None else 1000.0
        return int(x0) - 100, int(x1) + 100, int(y) - 170, int(y) + 60


class Snoqualmie(Renton):
    """Rink A: camera high on the near side at center, very wide (3840x1536). Both benches are on the near side at
    the frame edges: away right (Turbo Kings in light blue), home left (Blue Wings in white). The far boards sit at
    y 450-610."""
    brief = ("Snoqualmie rink A: camera high at center on the near side, a very wide strip; both benches are on the "
             "near side at the left and right edges of the frame, right by the camera, each with its penalty box just "
             "inside it.")
    crop_top = 340 / 1536
    board_band = (0.27, 0.45)
    size = (3840, 1536)
    center_x = 1890
    nets = {"left": 630, "right": 3260}          # where the goalies stand (same crease size as Renton's)
    # the ice, with the near boards and both benches' boards as its left, right and bottom sides (the far boards
    # curve is the top)
    ICE = Path([(130, 0), (3720, 0), (3720, 598), (3395, 1195), (3360, 1200), (3140, 1390), (2970, 1536),
                (910, 1536), (700, 1290), (410, 990), (130, 545)])
    # top of the boards between the ice and each bench, ordered so that bench_depth's normal points into the bench,
    # and the bench's extent down the frame
    BENCHES = {"right": ((3720, 598), (3395, 1195)), "left": ((410, 990), (130, 545))}
    BENCH_YS = {"right": (560, 1260), "left": (510, 1260)}   # down past the bench doors
    SCALE = 1.6                           # a skater at our bench's boards is ~123 px tall; at Renton's, ~75
    # the bench is close to the camera, so its sitters make over half of all crops; their reads are never used
    ocr_skip_depth = 60
    # intermissions are short (~1.5 min): players stand at their bench doors, then skate out to warm up
    min_break = 10
    bench_side = "right"
    # Snoqualmie A and B, Sep 19 - Nov 15: white on the left 14 of 14 games, light blue on the right 7 of 7 (the
    # usual right was wrong for 14 of the 21; 13 were set by hand and Y's Sep 21 was solved on the right)
    bench_by_jersey = {"white": "left", "light blue": "right"}
    scoreboard = (1790, 262, 280, 116)
    ref_boards, reframe = (517, 452, 486, 508, 596), False   # 52 px lower on Oct 12, 18 and 25: tolerated (ice maps align)
    shots_boxes = {"home": (136, 76, 157, 95), "guest": (171, 76, 197, 95)}
    clock_box = (115, 18, 166, 43)        # the usual framing; ~50 px lower on Oct 12 and 18 (clock.py finds it)
    views = {"rink": (0, 3840, 380, 1536), "left-net": (200, 1400, 380, 760), "right-net": (2600, 3800, 380, 760)}

    bench_where = {"left": "on the near side at the LEFT edge of the frame, right by the camera (players sitting "
                           "there are big, often get tracked as if on the ice, and climb over the boards to go on)",
                   "right": "on the near side at the RIGHT edge of the frame, right by the camera (players sitting "
                            "there are big, often get tracked as if on the ice, and climb over the boards to go on)"}
    box_where = {"left": "on the near side just right of the left bench, in the bottom-left corner of the frame",
                 "right": "on the near side just left of the right bench (x about 3450-3700)"}
    BENCH_VIEWS = {"left": (0, 900, 700, 1536), "right": (2940, 3840, 700, 1536)}

    def __init__(self, board_poly, bench=None):
        super().__init__(board_poly)
        side = bench or self.bench_side
        self._side = side
        self.BENCH, self.BENCH_Y = self.BENCHES[side], self.BENCH_YS[side]

    @property
    def side(self):
        return self._side

    def bench_view(self):
        return self.BENCH_VIEWS[self._side]

    def _xy(self, x, rel):
        x = np.asarray(x, float); rel = np.asarray(rel, float)
        return x, rel + np.polyval(self.P, x)

    def onice(self, x, rel):
        x, y = self._xy(x, rel)
        inside = self.ICE.contains_points(np.c_[x.ravel(), y.ravel()]).reshape(x.shape)
        return (np.asarray(rel) > 5) & inside

    def open_ice(self, x, rel):
        x = np.asarray(x, float)
        return super().open_ice(x, rel) & (x > 700) & (x < 3150)   # clear of both bench doors

    def bench_depth(self, x, rel):
        x, y = self._xy(x, rel)
        (ax, ay), (bx, by) = self.BENCH
        nx, ny = by - ay, ax - bx          # normal pointing into the bench
        d = ((x - ax) * nx + (y - ay) * ny) / np.hypot(nx, ny) / self.SCALE
        return np.where((y > self.BENCH_Y[0]) & (y < self.BENCH_Y[1]), d, -999.0)

    def at_bench(self, x, rel):
        return self.bench_depth(x, rel) > -15

    def bench_zone(self, x, rel):
        return self.at_bench(x, rel)


class Snoqualmie2(Snoqualmie):
    """Snoqualmie from Oct 2026: the same camera spot, but the video is its whole fisheye frame (3824x2160), not a
    3840x1536 strip. The far boards bow up to y ~870 at center and dip to ~1170 at the frame edges; the near boards
    run along the bottom (y ~2100 at center). Benches at the frame edges as before: home left (we wore white), away
    right."""
    brief = ("Snoqualmie, the camera's whole fisheye frame: high at center on the near side, the far boards bowing up "
             "at center and the near boards along the bottom; both benches are on the near side at the left and right "
             "edges of the frame, right by the camera, each with its penalty box just inside it; the picture is dim "
             "and grey.")
    crop_top = 720 / 2160
    board_band = (0.38, 0.57)
    size = (3824, 2160)
    center_x = 1935
    nets = {"left": 680, "right": 3270}
    ICE = Path([(100, 0), (3750, 0), (3750, 1200), (3664, 1220), (3254, 1600), (3000, 1840), (2500, 2040),
                (1935, 2095), (1500, 2040), (1000, 1840), (560, 1500), (195, 1160), (100, 1150)])
    # top of the boards between the ice and each bench, ordered so that bench_depth's normal points into the bench
    BENCHES = {"left": ((560, 1500), (195, 1160)), "right": ((3664, 1220), (3254, 1600))}
    BENCH_Y = (1100, 1750)
    SCALE = 3.3                           # a skater at the bench boards is ~250 px tall
    # the video is dim and grey: the ice is V ~150, white jerseys no brighter, and blue numbers barely show. So
    # "white" counts the ice behind a player too, and what tells our white jerseys from TTT's navy is how little
    # dark there is (referees' stripes pass as ours; reviewers drop them)
    white_v, dark_v = 115, 45
    # our light blue washes out to grey on a far-side player (Doofers' Oct 25 video, 1440p scaled up): at the usual
    # saturation floor 1 in 6 of ours passed. From 25 the torsos split cleanly: Sentinels' white, the referees and
    # their goalie at 0-2% blue, ours mostly 5% and up (5.5 a frame on the ice, the dullest at 3-5%)
    blue_s = 25
    jerseys = {"white": dict(ours=lambda c: (c["white"] >= 0.15) & (c["dark"] < 0.4) & (c["red"] < 0.1),
                             crop=lambda c: (c["white"] >= 0.1) & (c["dark"] < 0.5) & (c["red"] < 0.1)),
               "light blue": dict(ours=lambda c: c["blue"] >= 0.05, crop=lambda c: c["blue"] >= 0.03)}
    scoreboard = (1810, 640, 270, 110)
    ref_boards, reframe = (1177, 936, 868, 923, 1157), True   # Doofers' Oct 25 upload sat 70 px low: shifted
    shots_boxes = {"home": (124, 68, 156, 91), "guest": (168, 68, 200, 91)}
    clock_box = (110, 7, 169, 32)
    # the whole fisheye frame: ice from the far boards (y ~870 at center) to the near boards (~2100). The nets sit at
    # about (645, 1015) and (3250, 1020) in the frame (checked on the Oct 10 video), centered in the net views
    views = {"rink": (0, 3824, 800, 2160), "left-net": (80, 1280, 820, 1370), "right-net": (2620, 3820, 820, 1370)}

    BENCH_VIEWS = {"left": (100, 1100, 1250, 2160), "right": (2724, 3724, 1250, 2160)}
    # rink A's box x doesn't carry over to this frame, and none was measured on it
    box_where = {"left": "on the near side just inside the left bench, toward center",
                 "right": "on the near side just inside the right bench, toward center"}

    def __init__(self, board_poly, bench=None):
        self.P = board_poly
        self._side = bench or self.bench_side
        self.BENCH = self.BENCHES[self._side]

    def open_ice(self, x, rel):
        x = np.asarray(x, float)
        return Renton.open_ice(self, x, rel) & (x > 750) & (x < 3100)   # clear of both bench doors


class Kirkland(Renton):
    """Camera low at center ice on the near side with a fisheye lens (3840x1536): the far boards bow up to y ~430
    at center and dip to ~700 at the frame edges, where the end boards run down the sides. Both benches are behind
    the far boards like Renton's, but not mirror images: the home one (we wore white) right of center, the away
    one left; the doors are at the blue posts (x 1612 and 2265). The near-side corners at the bottom of the frame are
    off the ice (timekeeper and penalty boxes)."""
    brief = ("Kirkland: fisheye camera low at center on the near side, the far boards bowing up at center; both "
             "benches are behind the far boards, doors at the blue posts, and the penalty boxes are in the near "
             "corners at the bottom of the frame.")
    crop_top = 320 / 1536
    board_band = (0.25, 0.49)
    board_lowest = True           # the HOCKEY sign at the right has yellow letters
    size = (3840, 1536)           # fetch scales a smaller video of this view up to it (run_game.fit_size)
    center_x = 1930
    nets = {"left": 605, "right": 3255}
    min_break = 25
    bench_side = "right"
    # no rule here: in white we sat left once and right twice, in light blue left once and right once (Sep 14 - Oct 26)
    bench_by_jersey = {}
    BENCHES = {"left": (1340, 1720), "right": (2160, 2560)}   # x at the boards, with Renton's ~30 px margins
    scoreboard = (358, 396, 136, 82)
    ref_boards, reframe = (626, 455, 433, 489, 668), True   # Beerteam's Oct 18 upload sat 53 px low: shifted
    shots_boxes = {"home": (55, 54, 71, 68), "guest": (73, 52, 90, 65)}
    clock_box = (50, 18, 87, 35)
    views = {"rink": (0, 3840, 320, 1536), "left-net": (150, 1350, 400, 800), "right-net": (2600, 3800, 400, 800)}
    # the ice inside the end and near boards (the far boards curve is the top)
    ICE = Path([(0, 0), (3840, 0), (3840, 690), (3800, 717), (3707, 917), (3653, 1037), (3560, 1277),
                (3440, 1450), (3400, 1536), (560, 1536), (400, 1317), (333, 1183), (260, 1090), (150, 870),
                (40, 650), (0, 640)])

    bench_where = {"left": "behind the far boards, left of center, its door at the blue post (x 1612); only heads "
                           "show above the boards",
                   "right": "behind the far boards, right of center, its door at the blue post (x 2265); only heads "
                            "show above the boards"}
    box_where = {"right": "the near corner at the bottom-RIGHT of the frame (a player drops out of the frame as he sits)",
                 "left": "the near corner at the bottom-LEFT of the frame (a player drops out of the frame as he sits)"}

    def __init__(self, board_poly, bench=None):
        self.P = board_poly
        self._side = bench or self.bench_side
        self.bench_x = self.BENCHES[self._side]

    @property
    def side(self):
        return self._side

    def bench_view(self):
        x0, x1 = self.bench_x
        y = float(np.polyval(self.P, (x0 + x1) / 2)) if self.P is not None else 600.0
        return x0 - 200, x1 + 200, int(y) - 170, int(y) + 60

    def onice(self, x, rel):
        x = np.asarray(x, float); rel = np.asarray(rel, float)
        y = rel + np.polyval(self.P, x)
        inside = self.ICE.contains_points(np.c_[x.ravel(), y.ravel()]).reshape(x.shape)
        return (rel > 5) & inside

    def at_bench(self, x, rel):
        x0, x1 = self.bench_x
        return (x > x0) & (x < x1) & (rel < 15)

    def bench_zone(self, x, rel):
        x0, x1 = self.bench_x
        return (x > x0 - 40) & (x < x1 + 40) & (rel > -80)


class Renton2(Kirkland):
    """Renton from Oct 17, 2026: a new camera low at center ice on the near side with a fisheye lens, the whole
    frame (3840x1920). The far boards bow up to y ~340 at center and drop to ~1030 at the frame edges, where the end
    boards run down to the near boards along the bottom. Same rink as before, so the benches are still behind the far
    boards, away left (we wore light blue) and home right, with the penalty boxes between them; a player at the far
    boards is about as tall as with the old camera (~75 px), so the bench rules need no scaling."""
    brief = ("Renton's fisheye camera low at center on the near side, the far boards bowing up at center; both benches "
             "are behind the far boards, either side of the scorekeeper's window at center, with the penalty boxes "
             "between them.")
    crop_top = 220 / 1920
    board_band = (0.15, 0.56)
    board_lowest = True           # yellow signs above the end boards, and the scoreboard's digits
    size = (3840, 1920)
    center_x = 1940
    nets = {"left": 560, "right": 3345}
    NET_Y = 755                   # both nets sit at about this y, right in front of the end boards' kick plate
    min_break = 25
    bench_side = "left"
    bench_by_jersey = Renton.bench_by_jersey   # the same rink as Renton's old camera (Kirkland's geometry, not its benches)
    # x at the boards: the away bench runs from the glass post at 1380 to its box (1735-1865, a boxed player is
    # "at the bench" as with the old camera), the home bench from its box (2020-2150) to 2500
    BENCHES = {"left": (1380, 1800), "right": (2080, 2500)}
    bench_where = {"left": "behind the far boards, from the glass post at x 1380 to about 1735 (only heads show "
                           "above the boards; the scorekeeper's window is at center)",
                   "right": "behind the far boards, from about 2150 to 2500 (only heads show above the boards; the "
                            "scorekeeper's window is at center)"}
    box_where = {"left": "between the benches, just right of the left bench, x 1735-1865",
                 "right": "between the benches, just left of the right bench, x 2020-2150"}
    scoreboard = (3456, 576, 150, 126)    # even sides: ffmpeg rounds an odd crop of yuv420 video down, misaligning frames
    ref_boards, reframe = (1018, 505, 335, 458, 943), False   # +266 is renton2band's framing, +62 renton2thin's
    shots_boxes = {"home": (36, 57, 48, 69), "guest": (50, 66, 64, 79)}
    clock_box, clock_tilt = (51, 31, 87, 45), 31   # the board hangs at an angle
    views = {"rink": (0, 3840, 220, 1920), "left-net": (100, 1300, 480, 1080), "right-net": (2600, 3800, 470, 1070)}
    # the ice inside the near boards, which bow down to the frame's bottom edge at center (the far boards curve is the
    # top)
    ICE = Path([(0, 0), (3840, 0), (3840, 1000), (3790, 1030), (3600, 1240), (3400, 1440), (3200, 1600),
                (2880, 1770), (2600, 1850), (2200, 1910), (1920, 1920), (1600, 1910), (1400, 1880), (1200, 1830),
                (1000, 1760), (800, 1660), (600, 1540), (400, 1360), (200, 1120), (100, 1030), (0, 1000)])

    def net_y(self, net_x):
        """The y of the net at net_x: one height for both, except where the camera is rolled (Renton2Nov30)."""
        return self.NET_Y

    def in_crease(self, x, rel, net_x):
        """Near the end boards the boards curve is steep, so the crease is a box in the frame around the net."""
        x = np.asarray(x, float)
        y = np.asarray(rel, float) + np.polyval(self.P, x)
        ny = self.net_y(net_x)
        return (np.abs(x - net_x) < 160) & (y > ny - 50) & (y < ny + 90)


class Renton2Band(Renton2):
    """Renton's new camera as LADA Y's Oct 12 video came (LiveBarn, 3600x1800, scaled up to 3840x1920): a black band
    with the LiveBarn logo over the top 264 rows, and the picture 266 px lower than Oct 17's at the same scale (the
    far boards curve fits Oct 17's plus 266 at every x), cut off at the bottom by as much. Everything with a y moves
    down by DY; crop_top stays, since crops.py finds the crops by it and the band is above the ice anyway."""
    brief = Renton2.brief[:-1] + "; a black LiveBarn band covers the top of the frame."
    DY = 266
    board_band = (0.29, 0.70)
    NET_Y = Renton2.NET_Y + DY
    scoreboard = (3434, 838, 150, 126)    # measured on the Oct 12 frame (the board at x 3445-3573, y 845-957)
    ref_boards = (1284, 771, 601, 724, 1209)   # Renton2's plus DY (a class body can't see DY in a comprehension)
    clock_box = (70, 30, 110, 44)
    views = {"rink": (0, 3840, 486, 1920), "left-net": (100, 1300, 746, 1346), "right-net": (2600, 3800, 736, 1336)}
    ICE = Path(Renton2.ICE.vertices + (0, DY))


class Renton2Thin(Renton2):
    """Renton's new camera as LADA R's Oct 19 video came (LiveBarn, 2560x1280 at best on YouTube, scaled up to
    3840x1920): a thin black band over the top ~60 rows and the picture 62 px lower than Oct 17's at the same scale
    (the far boards curve fits Oct 17's plus 62 at every x). Renton2Band's shift, smaller."""
    brief = Renton2.brief[:-1] + "; a thin black band runs along the top of the frame."
    DY = 62
    board_band = (0.18, 0.59)
    NET_Y = Renton2.NET_Y + DY
    scoreboard = (3456, 638, 150, 126)
    ref_boards = (1080, 567, 397, 520, 1005)   # Renton2's plus DY
    views = {"rink": (0, 3840, 282, 1920), "left-net": (100, 1300, 542, 1142), "right-net": (2600, 3800, 532, 1132)}
    ICE = Path(Renton2.ICE.vertices + (0, DY))


class Renton2Nov(Renton2):
    """Renton's new camera re-aimed, from Turbo Kings' Nov 8 game (YouTube 3840x1920, no band): everything sits
    about 65 px left of Oct 17's (center line at x ~1875, the posts of both boxes and the nets 60-70 px left), the
    far boards curve 55 px higher at the left end and 108 px lower at the right ([963, 503, 374, 522, 1051] at
    REF_XS), and more of the near ice in the frame: the near boards leave the bottom edge at x ~950 and ~2800. Not a
    roll (the center line stays upright), so not one shift or turn of Oct 17's geometry: measured on the Nov 8
    frame. The scoreboard is Oct 17's at the same scale and tilt, moved by (-80, +32)."""
    center_x = 1875
    nets = {"left": 500, "right": 3285}
    NET_Y = 760
    # away bench from the glass post (~1310) to its box's red post (1665); the away box 1665-1795, the home box
    # 1950-2080, the home bench to ~2430 (Oct 17's ~30 px margins kept)
    BENCHES = {"left": (1310, 1730), "right": (2010, 2430)}
    bench_where = {"left": "behind the far boards, from the glass post at x 1310 to the box's red post at 1665 (only "
                           "heads show above the boards; the scorekeeper's window is at center)",
                   "right": "behind the far boards, from about 2080 to 2430 (only heads show above the boards; the "
                            "scorekeeper's window is at center)"}
    box_where = {"left": "between the benches, just right of the left bench, x 1665-1795 (red posts)",
                 "right": "between the benches, just left of the right bench, x 1950-2080"}
    scoreboard = (3376, 608, 150, 126)
    ref_boards = (963, 503, 374, 522, 1051)
    views = {"rink": (0, 3840, 220, 1920), "left-net": (40, 1240, 480, 1080), "right-net": (2540, 3740, 470, 1070)}
    ICE = Path([(0, 0), (3840, 0), (3840, 990), (3770, 1030), (3690, 1110), (3590, 1325), (3415, 1530),
                (3210, 1710), (2985, 1860), (2830, 1920), (930, 1920), (740, 1810), (540, 1660), (340, 1485),
                (165, 1285), (50, 1090), (0, 1030)])


class Renton2Nov30(Renton2):
    """Renton's new camera as it stood from LADA R and Y's Nov 30 game (YouTube 3840x1920, no band): rolled about 4
    degrees clockwise and tipped up against Nov 8's, so the far boards sit at y ~280 at center (372 on Nov 8-22) and
    the two ends at different heights: the left net at (480, 625), the right one at (3285, 810), the far-boards curve
    [847, 372, 288, 504, 1156] at REF_XS. The center line leans from x ~1937 at the far boards to ~1820 at the
    bottom edge. Turned -4.2 degrees the curve still lies 32 px off Nov 8's across the middle and 132 at the ends,
    so not a roll alone: measured on the Nov 30 frame (the median of 41, ~/hockey-work/cal-renton2nov30). The
    scoreboard is Nov 8's turned 4 degrees more, at (+24, +60)."""
    brief = (Renton2.brief[:-1] + "; the picture is rolled about 4 degrees clockwise, so the left end of the rink "
             "sits higher in the frame than the right.")
    crop_top = 140 / 1920         # the far boards are 85 px higher than on Nov 8: 220 would cut heads off there
    board_band = (0.13, 0.58)
    center_x = 1900               # the center line at mid-ice (1937 at the far boards)
    nets = {"left": 480, "right": 3285}
    NETS_Y = {"left": 625, "right": 810}
    NET_Y = 720
    # the kickplate's blue marks at x 1477 and 2365, its red one at 1937; the boxes' red posts at 1722, 1860, 2028
    # and 2152; the away bench from the glass post (~1350) to its box, the home bench from its box to ~2500
    BENCHES = {"left": (1350, 1790), "right": (2090, 2500)}
    bench_where = {"left": "behind the far boards, from the glass post at x 1350 to the box's red post at 1722 (only "
                           "heads show above the boards; the scorekeeper's window is at center)",
                   "right": "behind the far boards, from about 2152 to 2500 (only heads show above the boards; the "
                            "scorekeeper's window is at center)"}
    box_where = {"left": "between the benches, just right of the left bench, x 1722-1860 (red posts)",
                 "right": "between the benches, just left of the right bench, x 2028-2152 (red posts)"}
    scoreboard = (3400, 668, 150, 126)
    ref_boards = (847, 372, 288, 504, 1156)
    shots_boxes = {"home": (37, 68, 49, 80), "guest": (51, 78, 65, 91)}
    clock_box, clock_tilt = (51, 43, 87, 57), 35
    views = {"rink": (0, 3840, 140, 1920), "left-net": (20, 1220, 345, 945), "right-net": (2540, 3740, 520, 1120)}
    # the near boards' yellow stripe, traced on the median frame; the corners at (85, 1000) and (3667, 1200)
    ICE = Path([(0, 0), (3840, 0), (3840, 1100), (3690, 1170), (3667, 1200), (3628, 1260), (3514, 1380),
                (3384, 1500), (3218, 1620), (3034, 1740), (2800, 1860), (2680, 1920), (1280, 1920), (1119, 1860),
                (989, 1800), (801, 1680), (629, 1560), (495, 1440), (371, 1320), (259, 1200), (147, 1080),
                (96, 1020), (60, 985), (0, 960)])

    def net_y(self, net_x):
        return self.NETS_Y["left" if net_x < self.center_x else "right"]


RINKS = {"renton": Renton, "snoqualmie": Snoqualmie, "snoqualmie2": Snoqualmie2, "kirkland": Kirkland,
         "renton2": Renton2, "renton2band": Renton2Band, "renton2thin": Renton2Thin, "renton2nov": Renton2Nov,
         "renton2nov30": Renton2Nov30}

# Our jersey that game, as tests on process.py's torso colour fractions (the dets.csv columns, or a dict of them):
# `ours` picks our players for tracking, the looser `crop` which detections get a 4K crop for OCR and review.
# White (home) jerseys have blue numbers and trim, so the blue fraction is low; what tells them apart is a white
# torso with little dark in it. Referees' stripes are 25-55% dark, dark jerseys more. Red jerseys with white
# stripes (a Sea Otter's) are 25-60% white but 30-50% red; ours are under 10% red.
JERSEYS = {
    "light blue": dict(ours=lambda c: c["blue"] >= 0.3, crop=lambda c: c["blue"] >= 0.12),
    # a dark jersey (Sno-King Black Sheep's navy, Dec 4, against Spokane's white and red): mostly dark torso pixels.
    # The referees' stripes are half dark and their sleeves and pants black, so some of them pass
    "dark": dict(ours=lambda c: (c["dark"] >= 0.45) & (c["red"] < 0.08),
                 crop=lambda c: (c["dark"] >= 0.3) & (c["red"] < 0.12)),
    "white": dict(ours=lambda c: (c["red"] < 0.1) & (((c["white"] >= 0.35) & (c["dark"] < 0.3)) |
                                                    ((c["white"] >= 0.25) & (c["dark"] < 0.2) & (c["red"] < 0.05))),
                  crop=lambda c: (c["white"] >= 0.25) & (c["dark"] < 0.35) & (c["red"] < 0.1)),
    # our light blue against an opponent whose white jerseys have big sky-blue panels (Teamy McTeamface): half of
    # theirs pass the plain light-blue test. Hue tells them apart (bhue at Kirkland: ours ~113, theirs ~107)
    "light blue vs sky blue": dict(ours=lambda c: (c["blue"] >= 0.3) & (c["bhue"] >= 111),
                                   crop=lambda c: (c["blue"] >= 0.12) & (c["bhue"] >= 110)),
    # our white against LADA's own light blue (LADA R vs LADA Y): 9% of the light-blue torsos pass the white test on
    # their white numbers and trim; our blue numbers are rarely 30% of the torso
    "white vs light blue": dict(ours=lambda c: JERSEYS["white"]["ours"](c) & (c["blue"] < 0.3),
                                crop=lambda c: JERSEYS["white"]["crop"](c)),
    # our white against Teamy McTeamface's navy with sky-blue panels and white numbers (LADA R, Oct 19): 89% of
    # theirs pass the plain white test. Their blue is a greener hue (bhue ~107, ours ~118) and more of it; this kept
    # 90% of the crops read as our numbers and 11% of theirs
    "white vs navy and sky blue": dict(
        ours=lambda c: JERSEYS["white"]["ours"](c) & ~(((c["bhue"] >= 100) & (c["bhue"] <= 111)) &
                                                       (c["blue"] + c["lblue"] > 0.15)),
        crop=lambda c: JERSEYS["white"]["crop"](c)),
    # our white against Weekday Benders' royal blue with red numbers and white trim (LADA R, Oct 26): 75% of theirs
    # pass the plain white test (white ~0.35 of the torso, the ice behind it). Theirs are about as much blue as white,
    # with red and purple from the numbers; this kept 89-100% of the crops read as our numbers and 1-6% of theirs
    "white vs royal blue": dict(
        ours=lambda c: JERSEYS["white"]["ours"](c) & (c["blue"] < 0.5 * (c["white"] + 1e-3)) &
                       (c["red"] + c["purple"] < 0.08),
        crop=lambda c: JERSEYS["white"]["crop"](c)),
}


def _full_dir(folder):
    """W/full for a folder holding dets.csv itself or a link to it (period dirs)."""
    if os.path.exists(os.path.join(folder, "rink.json")) or not os.path.exists(os.path.join(folder, "dets.csv")):
        return folder
    return os.path.dirname(os.path.realpath(os.path.join(folder, "dets.csv")))


def _config(folder):
    p = os.path.join(_full_dir(folder), "rink.json")
    return json.load(open(p)) if os.path.exists(p) else {}


def rink_name(folder):
    return _config(folder).get("rink", "renton")


def jersey(folder):
    """Our jersey's colour tests (JERSEYS) for this video: rink.json's "jersey", light blue unless set."""
    name = _config(folder).get("jersey", "light blue")
    return RINKS[rink_name(folder)].jerseys.get(name) or JERSEYS[name]


def jersey_bench(name, jersey_name):
    """The bench a jersey has put us on at rink `name` (bench_by_jersey: "white vs royal blue" is white), or None
    where the jersey doesn't decide it (Kirkland)."""
    return RINKS[name].bench_by_jersey.get(jersey_name.split(" vs ")[0])


def rink(folder):
    """Geometry for the video whose detections live in `folder` (W/full, or a period dir linking into it)."""
    full = _full_dir(folder)
    bp = os.path.join(full, "boards_poly.npy")
    return RINKS[rink_name(folder)](np.load(bp) if os.path.exists(bp) else None, bench=_config(folder).get("bench"))
