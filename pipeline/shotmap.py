"""The shot map in a game page's "In goal": where each shot on our net was taken from and what became of it.

Nothing tracks the puck, but the arena scoreboard counts shots on goal: the scorekeeper presses a button a few seconds
after each one. So a checker reads the opponents' shots number through the game (board), other checkers find the shot
behind each +1 and point at the shooter by a letter on the detector's boxes (brief, tiles), and the answers become
game.json's "shot_map" (apply writes W/shot_map.json, publish copies it; build_report.shot_map has the format).

  shotmap.py board W [--us home|guest]   W/scratch/shots/board_<P>_<n>.jpg and prompt_board.md: one checker, who writes board.json
  shotmap.py ocr W [--us home|guest]     instead of board, on a board shots.py reads cleanly: board.json from W/shots.json's series, and sheets to check
  shotmap.py boardsheet W OUT.jpg T0 T1 [STEP]   the board's shots corner every STEP s (default 1) from T0 to T1
  shotmap.py brief W                     from board.json: prompt_g<n>.md, up to 8 shots each, with every shot's scan sheet made
                                         (scan_<id>.jpg); a checker each, who writes answers_g<n>.json
  shotmap.py look W ID:T,T,T,T[@X0,X1,Y0,Y1] ID:T0-T1/STEP ...   the checkers' tool: sheets for many shots in one call, lettered
                                         tiles at up to 4 times, or a scan without letters (up to 12; it takes a crop too), at that shot's end
  shotmap.py tiles W OUT.jpg --crop X0 X1 Y0 Y1 t ... | --range T0 T1 STEP   up to 4 tiles with everyone on the ice boxed and lettered
  shotmap.py apply W [--force]           the answers -> W/shot_map.json, and what to look at before publishing

Every command takes --ours: the same for our shots on their net (our shots number on the board, the other end, a brief
that asks for our shooter), in W/scratch/shots_for, to W/shot_map_for.json, each mark with `player`, the shooter's
number: the number the checker read, else the labeled track at the spot (first: TK vs Roadrunners, Dec 13, 2026).

What it can and cannot say (TK vs Roadrunners, Dec 13, 2026, the first one): side to side a mark is good; its distance
from the net is good to 5 to 10 ft at best (10 px of the picture is 4 to 5 ft of depth at the nets, and a box's foot
point is not always the skates), so the page gives no distances and the notes don't say where on the ice. A mark is
where the shooter stood, not where the puck went. The board's count can differ from the game sheet's by a shot or two.
"""
import argparse, glob, json, os, re, string, subprocess, sys
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
sys.path.insert(0, HERE)
PY = sys.executable.replace("\\", "/")
LETTERS = string.ascii_uppercase
OURS = False       # --ours: our shots on their net (scratch/shots_for, W/shot_map_for.json) in place of theirs on ours
GOAL_V = -89.0     # our goal line on the map (ice.py's V: our net at -100's end)
SCAN_S = 84        # the ready-made scans' longest stretch, a tile a second
OUTCOMES = ("goal", "covered", "controlled", "loose", "unclear")
ORD = {"P1": "1st", "P2": "2nd", "P3": "3rd", "P4": "overtime"}
WHERE = re.compile(r"\b(our|ours|their|theirs|we|us|slot|point|circle|crease|doorstep|jam\w*|hash marks?|blue line|goal line|top of|close in|in close|from (?:the |a )?(?:near|far|left|right|corner|boards|half)\w*|\d+ ?(?:ft|feet|px|s|seconds?)|white|blue)\b", re.I)


def folder(W):
    W = os.path.abspath(W).replace("\\", "/")
    out = f"{W}/scratch/shots" + ("_for" if OURS else "")
    os.makedirs(out, exist_ok=True)
    return W, out


def periods(W):
    P = json.load(open(f"{W}/periods.json"))
    return P["periods"] if isinstance(P, dict) else P


def their_side(W, us=None):
    """Which of the board's two shots numbers to read, "home" or "guest": the opponents', or with --ours our own. The
    game sheet says who is home."""
    if us is None and os.path.exists(f"{W}/sheet.json"):
        us = {"home": "home", "visiting": "guest"}.get(json.load(open(f"{W}/sheet.json", encoding="utf-8")).get("us"))
    if us is None and os.path.exists(f"{W}/shots.json"):
        us = json.load(open(f"{W}/shots.json")).get("us")
    if us not in ("home", "guest"):
        sys.exit("can't tell whether we are home or guest on the board (no sheet.json): give --us home|guest")
    return us if OURS else "guest" if us == "home" else "home"


def looks(W):
    """(our name, our jersey, theirs) in words for a brief."""
    cfg = json.load(open(f"{W}/full/rink.json"))
    os.environ.setdefault("TEAM", cfg.get("team") or "tk")
    from roster import TEAM
    ours = "white" if cfg.get("jersey") == "white" else "light blue"
    opp = (json.load(open(f"{W}/review.json", encoding="utf-8")).get("opp") if os.path.exists(f"{W}/review.json") else None)
    return TEAM, ours, opp or ("light blue or another dark colour" if ours == "white" else "white")


# ---- the board's shots number ---------------------------------------------------------------------------------------

def _corner(W, side):
    """(board frames per second, the crop of the board that holds both shots numbers, where the opponents' is in it)."""
    from rink import rink
    import scoreboard
    B = rink(f"{W}/full").shots_boxes
    a = scoreboard.load(W)
    H, Wd = a.shape[1:3]
    x0 = max(0, min(b[0] for b in B.values()) - 16); y0 = max(0, min(b[1] for b in B.values()) - 16)
    x1 = min(Wd, max(b[2] for b in B.values()) + 16); y1 = min(H, max(b[3] for b in B.values()) + 16)
    other = "guest" if side == "home" else "home"
    cx = lambda k: (B[k][0] + B[k][2]) / 2
    cy = lambda k: (B[k][1] + B[k][3]) / 2
    dx, dy = cx(side) - cx(other), cy(side) - cy(other)
    word = ("upper " if dy < -3 else "lower " if dy > 3 else "") + ("left" if dx < 0 else "right")
    return a, (x0, y0, x1, y1), B, word


def _lit(a, box, t0, t1):
    """The seconds of [t0, t1] when the shots number's lamps are on. The board's lamps flicker, and scoreboard.npy
    keeps each second's brightest frame for the whole board, so a number can be dark for stretches (half of TK's
    Dec 13 game at Renton). Green tells amber digits (235) from the red board behind them (165)."""
    x0, y0, x1, y1 = box
    ts = np.arange(max(0, int(t0)), min(len(a), int(t1) + 1))
    v = np.array([np.percentile(a[t][y0:y1, x0:x1, 1], 97) for t in ts], float)
    lo, hi = np.percentile(v, 8), np.percentile(v, 92)
    return ts[v >= lo + 0.3 * (hi - lo)] if hi - lo > 40 else ts


def _key(a, crop, B, side, t, out):
    """One tile, large, with the opponents' shots number boxed: which number to read."""
    x0, y0, x1, y1 = crop; k = 8
    im = cv2.resize(np.ascontiguousarray(a[int(t)][y0:y1, x0:x1]), None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    for s_, col, word in ((side, (0, 255, 0), "READ THIS"), ("guest" if side == "home" else "home", (160, 160, 160), "ignore")):
        b = B[s_]
        p1 = ((b[0] - x0) * k - 6, (b[1] - y0) * k - 6); p2 = ((b[2] - x0) * k + 6, (b[3] - y0) * k + 6)
        cv2.rectangle(im, p1, p2, col, 2)
        cv2.putText(im, word, (p1[0], max(14, p1[1] - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 3)
        cv2.putText(im, word, (p1[0], max(14, p1[1] - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 1)
    cv2.imwrite(out, im, [cv2.IMWRITE_JPEG_QUALITY, 92])


def _board_sheet(a, crop, ts, out, prev=None, cols=10):
    x0, y0, x1, y1 = crop
    tw = 160; th = int(round(tw * (y1 - y0) / (x1 - x0)))
    tiles = []
    for t in ts:
        im = cv2.resize(np.ascontiguousarray(a[int(t)][y0:y1, x0:x1]), (tw, th), interpolation=cv2.INTER_CUBIC)
        gap = int(t - prev) if prev is not None else 0
        head = np.zeros((16, tw, 3), np.uint8)
        cv2.putText(head, f"{int(t)}" + (f"  dark {gap}s" if gap > 4 else ""), (2, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4,
                    (0, 140, 255) if gap > 4 else (0, 255, 255), 1)
        tiles.append(np.vstack([head, im])); prev = t
    blank = np.zeros_like(tiles[0])
    rows = [np.hstack(tiles[i:i + cols] + [blank] * (cols - len(tiles[i:i + cols]))) for i in range(0, len(tiles), cols)]
    cv2.imwrite(out, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 92])


def board(a_):
    W, out = folder(a_.W)
    side = their_side(W, a_.us)
    a, crop, B, word = _corner(W, side)
    box = B[side]
    sheet = json.load(open(f"{W}/sheet.json", encoding="utf-8")) if os.path.exists(f"{W}/sheet.json") else {}
    L, per, mid = [], 80, None
    for P in periods(W):
        lit = _lit(a, box, P["start"] - 5, P["end"] + 40)
        mid = int(lit[len(lit) // 2]) if len(lit) and (mid is None or P["label"] == "P2") else mid
        ts = [int(t) for t in lit[::2]]
        names = []
        for i in range(0, len(ts), per):
            f = f"{out}/board_{P['label']}_{i // per + 1}.jpg"
            _board_sheet(a, crop, ts[i:i + per], f, ts[i - 1] if i else None)
            names.append(os.path.basename(f))
        n = (sheet.get("shots") or {}).get(P["label"])
        L.append(f"- **{P['label']}** (video seconds {P['start']} to {P['end']}): {', '.join(names)}."
                 + (f" The game sheet gives the {side.upper()} team {n[0 if OURS else 1]} shots in this period." if n else ""))
        print(P["label"], len(ts), "tiles on", len(names), "sheet(s);", f"the number was lit {len(lit)} of {P['end'] + 45 - P['start']} s")
    _key(a, crop, B, side, mid, f"{out}/board_key.jpg")
    brief = f"""# Read the scoreboard's {side.upper()} shots number through the game

A rec hockey game filmed by one fixed camera. The arena scoreboard counts shots on goal: the scorekeeper presses a
button a few seconds after each shot. We want every moment the **{side.upper()}** team's number went up (those are
{"our shots on their goalie" if OURS else "the shots on our goalie"}), so that someone else can find each shot in the video. You only read the board.

Work folder `W = {W}`. Write nothing outside `{out}`. Change nothing in the repo. Use only the tool below and the Read
tool; no other programs, no installs.

## The sheets

Each tile is the corner of the scoreboard with the two shots numbers, at the video second written over it, every 2 s,
and only at seconds when its lamps were lit ("dark 33s" over a tile: the lamps were off for 33 s before it). The
**{word}** number is the {side.upper()} team's, the one to read: `{out}/board_key.jpg` is one tile enlarged with that
number boxed in green (read it first). Ignore the other shots number and any other digit in the tile (the period, the
clock's edge). The number can be blank or 0 at the start of the game, and the board keeps counting from one period to the next (it does not go back to 0).
A blank number counts as dark here, so when the 1st period's first tile comes minutes after the period's start, the
number was blank until then: the first shot is at that first tile (find the last blank second with a 1 s sheet; a
sheet holds 160 tiles at most).

{chr(10).join(L)}

To look closer in time (every second, or another stretch), make your own sheet and Read it:

```sh
"{PY}" -X utf8 "{HERE}/shotmap.py" boardsheet "{W}" "{out}/b_<your name>.jpg" T0 T1 [STEP]
```

## What to write

`{out}/board.json`: every change of the {side.upper()} number, per period, in order.

```json
{{"P1": [{{"from": 0, "to": 1, "last_old_t": 248, "first_new_t": 249}}], "P2": [], "P3": []}}
```

- `last_old_t`: the last tile's second that still shows the old number; `first_new_t`: the first that shows the new
  one. Narrow each change to a second or two with a 1 s sheet, unless the lamps were dark across it (then give the
  seconds on each side of the dark stretch).
- A jump by 2 or more (across a dark stretch, or two quick presses) is one entry with that `from` and `to`.
- A number that goes down and comes back is a misread digit or a scorekeeper's correction: say so in your reply and
  leave it out, unless the count really ends lower.
- Changes between periods (the scorekeeper catching up after the horn) belong to the period that just ended.
- If you cannot read the number at all on this board, write `{{}}` and say why.

Reply with one line per period (the number at its start and end, how many changes) and anything that would make this
job easier next time.
"""
    open(f"{out}/prompt_board.md", "w", encoding="utf-8").write(brief)
    print(f"{out}/prompt_board.md  (the {side} number, at the {word} of each tile)")


def ocr(a_):
    """board.json from shots.py's per-second read of the board (W/shots.json's "series"), where that read is clean:
    a flat, well-lit board (Snoqualmie). Also board_ocr_<n>.jpg, each change 2 s before and 1 s after, to check by eye."""
    W, out = folder(a_.W)
    side = their_side(W, a_.us)
    if not os.path.exists(f"{W}/shots.json") or "series" not in json.load(open(f"{W}/shots.json")):
        sys.exit(f"no series in {W}/shots.json: run `shots.py {W} --us home|guest` first")
    ser = json.load(open(f"{W}/shots.json"))["series"][side]
    a, crop, B, word = _corner(W, side)
    Ps = periods(W)
    Bd = {P["label"]: [] for P in Ps}
    ts = []
    for (t0, v0), (t1, v1) in zip(ser, ser[1:]):
        if v1 <= v0:
            continue
        P = next((P for i, P in enumerate(Ps) if t1 < (Ps[i + 1]["start"] if i + 1 < len(Ps) else 1e9)), Ps[-1])
        Bd[P["label"]].append({"from": int(v0), "to": int(v1), "last_old_t": int(t1) - 1, "first_new_t": int(t1)})
        ts += [max(0, int(t1) - 2), min(len(a) - 1, int(t1) + 1)]
    json.dump(Bd, open(f"{out}/board.json", "w"), indent=1)
    for i in range(0, len(ts), 80):
        _board_sheet(a, crop, ts[i:i + 80], f"{out}/board_ocr_{i // 80 + 1}.jpg")
    _key(a, crop, B, side, ts[len(ts) // 2] if ts else len(a) // 2, f"{out}/board_key.jpg")
    sheet = (json.load(open(f"{W}/sheet.json", encoding="utf-8")).get("shots") or {}) if os.path.exists(f"{W}/sheet.json") else {}
    for P in Ps:
        n = sum(b["to"] - b["from"] for b in Bd[P["label"]])
        print(f"{P['label']}: {n} shot(s) in {len(Bd[P['label']])} change(s)" + (f"; the sheet's {sheet[P['label']][0 if OURS else 1]}" if P["label"] in sheet else ""),
              "".join(f"\n    {b['from']} -> {b['to']} at {b['first_new_t']}" for b in Bd[P["label"]] if b["to"] - b["from"] > 1))
    print(f"{out}/board.json; check the pairs (2 s before, 1 s after each change) on {out}/board_ocr_*.jpg: the {word} number")


def boardsheet(a_):
    W, out = folder(a_.W)
    a, crop, B, word = _corner(W, their_side(W, a_.us))
    ts = [t for t in np.arange(a_.t0, a_.t1 + 1e-6, a_.step) if 0 <= t < len(a)][:160]
    _board_sheet(a, crop, ts, a_.out)
    print(a_.out, f"({len(ts)} tiles, {a_.t0:g} to {ts[-1]:g} s every {a_.step:g} s)")


# ---- the opponents, boxed and lettered ------------------------------------------------------------------------------

def opponents(W):
    """Every detection on the ice, ours too: an opponent's jersey can pass our colour test (Weekday Benders' white with
    royal blue shoulders did on Y's Dec 14), and a shooter without a letter is placed by eye."""
    import track
    D = track.load(f"{W}/full/dets.csv")
    return D[D.onice]


def at(D, t):
    """Everyone on the ice at the detection frame nearest t, lettered from the left: (frame time, rows with .letter)."""
    ts = D.t.values
    i = np.searchsorted(ts, t)
    tt = min((ts[j] for j in (i - 1, i) if 0 <= j < len(ts)), key=lambda x: abs(x - t))
    d = D[D.t == tt].sort_values("fx").head(len(LETTERS)).copy()
    d["letter"] = list(LETTERS[:len(d)])
    return float(tt), d


def resolve(D, t, letter):
    tt, d = at(D, t)
    r = d[d.letter == letter]
    return (tt, float(r.fx.iloc[0]), float(r.fy.iloc[0])) if len(r) else None


def draw_tiles(W, out, crop, times, D=None, quiet=False):
    """Up to 4 tiles of `crop` at `times` (each moved to the nearest detection frame); the lines it prints, returned."""
    import imageio_ffmpeg
    from rink import rink
    fw, fh = rink(f"{W}/full").size
    x0, x1, y0, y1 = crop
    x0, y0 = max(0, x0 - x0 % 2), max(0, y0 - y0 % 2); x1, y1 = min(fw, x1), min(fh, y1)
    x1, y1 = x1 - (x1 - x0) % 2, y1 - (y1 - y0) % 2
    D = opponents(W) if D is None else D
    FF = imageio_ffmpeg.get_ffmpeg_exe()
    tile_w = 1000; sc = tile_w / (x1 - x0)
    tiles, lines = [], []
    from run_game import grab_frames
    found = [at(D, t) for t in times[:4]]
    for (tt, d), raw in zip(found, grab_frames(FF, f"{W}/video.webm", [q[0] for q in found], (x0, x1, y0, y1))):
        if len(raw) != (y1 - y0) * (x1 - x0) * 3:
            sys.exit(f"no frame at {tt} (crop x {x0}-{x1}, y {y0}-{y1})")
        im = np.frombuffer(raw, np.uint8).reshape(y1 - y0, x1 - x0, 3)
        im = cv2.resize(im, (tile_w, int(tile_w * (y1 - y0) / (x1 - x0))), interpolation=cv2.INTER_CUBIC).copy()
        H = im.shape[0]
        for gx in range((x0 // 100 + 1) * 100, x1, 100):            # frame-pixel ticks, for a shooter without a box
            px = int((gx - x0) * sc); cv2.line(im, (px, H - 10), (px, H), (0, 0, 255), 2)
            cv2.putText(im, str(gx), (px + 3, H - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 255), 1)
        for gy in range((y0 // 100 + 1) * 100, y1, 100):
            py = int((gy - y0) * sc); cv2.line(im, (tile_w - 10, py), (tile_w, py), (0, 0, 255), 2)
            cv2.putText(im, str(gy), (tile_w - 44, py - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 255), 1)
        seen = []
        for q in d.itertuples():
            if not (x0 <= q.fx <= x1 and y0 <= q.fy <= y1):
                continue
            c1 = (int((q.x1 - x0) * sc), int((q.y1 - y0) * sc)); c2 = (int((q.x2 - x0) * sc), int((q.y2 - y0) * sc))
            cv2.rectangle(im, c1, c2, (0, 255, 255), 1)
            cv2.circle(im, (int((q.fx - x0) * sc), int((q.fy - y0) * sc)), 3, (0, 255, 255), -1)
            pt = (c1[0], max(24, c1[1] - 5))
            cv2.putText(im, q.letter, pt, cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 5)
            cv2.putText(im, q.letter, pt, cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 255), 2)
            seen.append(f"{q.letter}({q.fx:.0f},{q.fy:.0f})")
        cv2.rectangle(im, (0, 0), (250, 36), (0, 0, 0), -1)
        cv2.putText(im, f"t = {tt:.3f}", (8, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        tiles.append(im); lines.append(f"t = {tt:.3f}: " + " ".join(seen))
    blank = np.full_like(tiles[0], 255)
    cols = 2 if len(tiles) > 1 else 1
    rows = [np.hstack(tiles[i:i + cols] + [blank] * (cols - len(tiles[i:i + cols]))) for i in range(0, len(tiles), cols)]
    cv2.imwrite(out, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not quiet:
        print("\n".join(lines)); print(out, f"(crop x {x0}-{x1}, y {y0}-{y1})")
    return lines


def tiles(a_):
    W, _ = folder(a_.W)
    times = list(a_.times) + (list(np.arange(a_.range[0], a_.range[1] + 1e-6, a_.range[2])) if a_.range else [])
    if not times:
        sys.exit("give times, or --range T0 T1 STEP")
    if len(times) > 4:
        print(f"only the first 4 of {len(times)} times are drawn: 4 tiles a sheet keeps the letters readable")
    draw_tiles(W, a_.out, a_.crop, times)


def draw_scan(W, out, crop, times):
    """Up to 12 moments of a crop (a shot's end of the rink) on a sheet, each with its second, no letters."""
    import imageio_ffmpeg
    from rink import rink
    from run_game import grab_frames
    fw, fh = rink(f"{W}/full").size
    x0, x1, y0, y1 = crop
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(fw, x1), min(fh, y1)
    x0, y0 = x0 - x0 % 2, y0 - y0 % 2; x1, y1 = x1 - (x1 - x0) % 2, y1 - (y1 - y0) % 2
    tw, tiles = min(660, int(480 * (x1 - x0) / (y1 - y0))), []         # four rows of it stay under 2,000 px
    times = [round(float(t), 3) for t in times][:12]
    for t, raw in zip(times, grab_frames(imageio_ffmpeg.get_ffmpeg_exe(), f"{W}/video.webm", times, (x0, x1, y0, y1))):
        if len(raw) != (y1 - y0) * (x1 - x0) * 3:
            continue                                   # past the end of the video
        im = np.frombuffer(raw, np.uint8).reshape(y1 - y0, x1 - x0, 3)
        im = cv2.resize(im, (tw, int(tw * (y1 - y0) / (x1 - x0))), interpolation=cv2.INTER_AREA).copy()
        cv2.rectangle(im, (0, 0), (118, 30), (0, 0, 0), -1)
        cv2.putText(im, f"{t:g}", (6, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (255, 255, 255), 2)
        tiles.append(im)
    if not tiles:
        return False
    tiles += [np.full_like(tiles[0], 255)] * (-len(tiles) % 3)
    cv2.imwrite(out, np.vstack([np.hstack(tiles[i:i + 3]) for i in range(0, len(tiles), 3)]), [cv2.IMWRITE_JPEG_QUALITY, 88])
    return True


def look(a_):
    """The checkers' tool: a sheet per spec, three at a time; what each spec asks for is in the brief."""
    from concurrent.futures import ThreadPoolExecutor
    W, out = folder(a_.W)
    items = {it["id"]: it for it in json.load(open(f"{out}/items.json", encoding="utf-8"))}
    jobs, taken = [], set(os.listdir(out))
    for s in a_.specs:
        m = re.fullmatch(r"(\d+):(?:([\d.]+)-([\d.]+)(?:/([\d.]+))?|([\d.,]+))(?:@(\d+),(\d+),(\d+),(\d+))?", s)
        if not m or int(m.group(1)) not in items:
            print(f"!! {s}: " + ("no shot with that id" if m else "not ID:T,T,T,T or ID:T0-T1/STEP, either with @X0,X1,Y0,Y1 after it")); continue
        k, n = m.group(1), 1
        while f"s{k}_{n}.jpg" in taken:
            n += 1
        taken.add(f"s{k}_{n}.jpg")
        if m.group(2):
            step = float(m.group(4) or 1)
            if step < 0.03:
                print(f"!! {s}: a step of 0.03 s at least (a frame)"); continue
            T = list(np.arange(float(m.group(2)), float(m.group(3)) + 1e-6, step))
        else:
            T = [float(t) for t in m.group(5).split(",") if t]
        jobs.append((s, items[int(k)], f"{out}/s{k}_{n}.jpg", T, m))
    D = opponents(W) if any(not m.group(2) for *_, m in jobs) else None

    def make(job):
        s, it, f, T, m = job
        crop = [int(v) for v in m.groups()[5:9]] if m.group(6) else None
        if crop and (crop[1] - crop[0] < 50 or crop[3] - crop[2] < 50):
            return [f"!! {s}: the crop is X0,X1,Y0,Y1, at least 50 px each way"]
        if m.group(2):
            ok = draw_scan(W, f, crop or it["crop"], T)
            return [f"{s} -> {f}" + ("" if ok else ": no frame there") + (f"  (the first 12 of {len(T)} times)" if len(T) > 12 else "")]
        try:
            lines = draw_tiles(W, f, crop or it["crop"], T, D, quiet=True)
        except SystemExit as e:                        # past the end of the video: the other sheets are made all the same
            return [f"!! {s}: {e}"]
        return [f"{s} -> {f}" + (f"  (the first 4 of {len(T)} times)" if len(T) > 4 else "")] + ["  " + x for x in lines]
    with ThreadPoolExecutor(3) as ex:
        for lines in ex.map(make, jobs):
            print("\n".join(lines), flush=True)


def scans(W, out, items):
    """Every shot's scan, made before its checker starts: a tile a second from 10 s before the board's old number to its
    new one, up to seven sheets of 12 (a stretch with the board dark is longer). {shot id: its sheets}; the shots of one
    jump share theirs."""
    from concurrent.futures import ThreadPoolExecutor
    first, jobs = {}, []
    for it in items:
        k = (it["period"], it["t0"], it["t1"])
        if k not in first:
            T = np.arange(int(it["t0"]) - 10, int(np.ceil(it["t1"])) + 0.5, 1.0)[:SCAN_S]
            first[k] = [(f"{out}/scan_{it['id']}{LETTERS[i // 12].lower() if len(T) > 12 else ''}.jpg", it["crop"], T[i:i + 12])
                        for i in range(0, len(T), 12)]
            jobs += first[k]
    with ThreadPoolExecutor(3) as ex:
        ok = dict(zip([j[0] for j in jobs], ex.map(lambda j: draw_scan(W, j[0], j[1], j[2]), jobs)))
    return {it["id"]: [f for f, _, _ in first[(it["period"], it["t0"], it["t1"])] if ok[f]] for it in items}


# ---- the briefs -----------------------------------------------------------------------------------------------------

_DETS = {}


def net_of(W, P):
    """(the end our goalie defends in period P, about where the net is in the frame, a crop of that end); with --ours
    the other end, the opponents' net."""
    from rink import rink
    R = rink(f"{W}/full")
    end = "left" if (P["net"] < R.center_x) != OURS else "right"
    x = int(R.nets[end])
    if hasattr(R, "net_y"):
        y = int(R.net_y(x))
    else:   # a rink class without the nets' height: where the goalie stands, the middle of the boxes at the net's x
        if W not in _DETS:
            import track
            _DETS[W] = track.load(f"{W}/full/dets.csv")
        D = _DETS[W]
        d = D[(D.t >= P["start"]) & (D.t <= P["end"]) & D.onice & ((D.fx - x).abs() < 60)]
        y = int(d.fy.median()) if len(d) else R.size[1] // 2
    fw, fh = R.size
    x0 = max(0, x - (300 if end == "left" else 900)); x1 = min(fw, x0 + 1200); x0 = x1 - 1200
    # up the far boards and well down toward the camera: from y - 330 to y + 350, as it was, every sixth shooter stood
    # outside it, and his shot went to whoever was at the net (TK's Dec 13, done twice)
    y0 = max(0, y - 450)
    return end, (x, y), (x0, x1, y0, min(fh, y0 + 1020))


def goals_against(W, scorers=False):
    """[(video second, the note)] of the goals against already in highlights.json, to tell the checkers; with --ours
    our goals, and with `scorers` {the second: the scorer's number}."""
    f = f"{W}/highlights.json"
    if not os.path.exists(f):
        return {} if scorers else []
    H = [h for h in json.load(open(f, encoding="utf-8")) if h.get("type") == "goal" and h.get("team") == ("for" if OURS else "against")]
    return {h["t"]: h.get("scorer") for h in H} if scorers else [(h["t"], h.get("note") or "") for h in H]


def our_numbers(W):
    """The numbers of ours who played (the solver's shifts), for the --ours brief."""
    import pandas as pd
    f = f"{W}/shifts_all.csv"
    return sorted({int(n) for n in pd.read_csv(f).player}) if os.path.exists(f) else []


_TR = {}


def shooter(W, label, t, uv):
    """Whose box the spot is: the number on the labeled track of ours at (t, x, y), or None (no track of ours within
    40 px in the quarter second around it, or a track nobody could name)."""
    import pandas as pd
    pdir = f"{W}/{label.lower()}"
    if pdir not in _TR:
        if not os.path.exists(f"{pdir}/segs_final.csv"):
            _TR[pdir] = None
        else:
            _TR[pdir] = (pd.read_csv(f"{pdir}/tracks_v1.csv", usecols=["t", "tid", "fx", "fy"]), pd.read_csv(f"{pdir}/segs_final.csv"))
    if _TR[pdir] is None:
        return None
    tr, segs = _TR[pdir]
    near = tr[(tr.t - t).abs() <= 0.26]
    if not len(near):
        return None
    dist = np.hypot(near.fx - uv[0], near.fy - uv[1]).values
    if dist.min() > 40:
        return None
    tid = int(near.tid.iat[int(dist.argmin())])
    sg = segs[segs.tid == tid]
    sg = sg[(sg.t0 - 0.5 <= t) & (t <= sg.t1 + 0.5)] if len(sg) > 1 else sg
    n = int(sg.plabel.iat[0]) if len(sg) else -1
    return n if n > 0 else None


def clock_of(W):
    """The board's clock at a video second of a period, "9:35", from clock.json's knots; None in a period without them
    or in a game without the file (27 archived games, from before clock.py)."""
    f = f"{W}/clock.json"
    C = json.load(open(f))["periods"] if os.path.exists(f) else []
    K = {p["label"]: np.array(p["knots"], float) for p in C if p.get("knots")}

    def clock(label, t):
        if label not in K:
            return None
        c = float(np.interp(t, K[label][:, 0], K[label][:, 1]))
        return f"{int(c) // 60}:{int(c) % 60:02d}"
    return clock


NOTE_THEIRS = """7. `note`: one short sentence for our goalie (it is the mark's tooltip), 20 words at most, like "#23 shot off a pass
   with the goalie already down; he covered it and play stopped." or "#78 shot through a screen; the goalie dropped
   and another opponent poked at him." Name the shooter by number only ("#23"; "an opponent" when you can't read it; no
   jersey colours), how if it is worth saying (off a pass, on a rush, through a screen, a rebound try, with a
   defender on him) and what the goalie did. A skater of the goalie's team is "a defender" or his number with the
   team's word ("{us} #4"). **Never write "our", "ours", "their", "theirs", "we" or "us" in a note.** **Do not say
   where on the ice the shot came from** (no slot, point, circle, crease, top of, in close, from the corner, from far
   out): the map shows that, and a word that disagrees with the mark confuses. No seconds, no pixels, no distances,
   and not the word "jam".
8. `save`: 1 to 5, how good a stop it was, for picking the goalie's highlight clips: 5 = a team-mate would say "did
   you see that?" (a breakaway stopped, a slide across, a second stop while down, a glove on a clean shot); 3 = a
   solid routine save; 1 = the puck just arrived at him. `null` for a goal or when `shot` is `"no"`."""
NOTE_OURS = """7. `note`: one short sentence for the shooter and his team-mates (it is the mark's tooltip), 20 words at most, like
   "#23 shot off a pass and the goalie covered it." or "#78 shot through a screen; the goalie dropped and #61 poked
   at the rebound." Name the shooter and his team-mates by number only ("#23"; "a {us} player" when you can't read
   it; no jersey colours), how if it is worth saying (off a pass, on a rush, through a screen, a rebound try, with an
   opponent on him) and what the goalie did. **Never write "our", "ours", "their", "theirs", "we" or "us" in a
   note.** **Do not say where on the ice the shot came from** (no slot, point, circle, crease, top of, in close, from
   the corner, from far out): the map shows that, and a word that disagrees with the mark confuses. No seconds, no
   pixels, no distances, and not the word "jam".
8. `who`: the shooter's jersey number as an integer, when you can read it on his back or sleeve at the shot or by
   following him a few seconds either way; `null` when you can't (never a guess from his build or his stick). Ours
   who played: {nums}. The tracker names him too; yours is the second opinion, so read it off the video, not off
   that list."""


def brief(a_):
    W, out = folder(a_.W)
    if not os.path.exists(f"{out}/board.json"):
        sys.exit(f"no {out}/board.json: run `shotmap.py board` and its checker first")
    B = json.load(open(f"{out}/board.json", encoding="utf-8"))
    if not any(B.values()):
        sys.exit("board.json has no changes: the board could not be read, so there is no shot map for this game")
    team, ours, opp = looks(W)
    GA = goals_against(W)
    # the words that differ between the two maps: theirs on our net, and with --ours ours on theirs
    O = OURS
    nums = ", ".join(f"#{n}" for n in our_numbers(W))
    items = []
    for P in periods(W):
        end, net, crop = net_of(W, P)
        for b in B.get(P["label"], []):
            for c in range(int(b["from"]) + 1, int(b["to"]) + 1):
                items.append(dict(id=len(items) + 1, period=P["label"], count=c, end=end, net=list(net), crop=list(crop),
                                  t0=b["last_old_t"], t1=b["first_new_t"], together=int(b["to"]) - int(b["from"])))
    # answers go by a shot's number here: with other shots numbered (a count of the board corrected), the earlier ones
    # belong to other shots, and `apply` would read them (Y's Dec 14 less one count: a shot lost, another twice)
    f = f"{out}/items.json"
    spots = lambda I: [(it["id"], it["period"], it["count"], it["t0"], it["t1"]) for it in I]
    before = sorted(glob.glob(f"{out}/answers_g*.json"))
    if before and (not os.path.exists(f) or spots(json.load(open(f, encoding="utf-8"))) != spots(items)):
        n = 1
        while os.path.exists(f"{out}/before_{n}"):
            n += 1
        os.makedirs(f"{out}/before_{n}")
        for g in before:
            os.replace(g, f"{out}/before_{n}/{os.path.basename(g)}")
        print(f"the shots are numbered differently now: {len(before)} earlier answer file(s) moved to {out}/before_{n}")
    json.dump(items, open(f, "w", encoding="utf-8"), indent=1)
    scan = scans(W, out, items)
    groups = []
    for P in periods(W):   # up to 8 a brief, a period's shots split evenly, and never a jump's shots apart
        its = [it for it in items if it["period"] == P["label"]]
        k = -(-len(its) // 8)
        for j in range(k):
            lo, hi = round(j * len(its) / k), round((j + 1) * len(its) / k)
            while 0 < lo < len(its) and (its[lo - 1]["t0"], its[lo - 1]["t1"]) == (its[lo]["t0"], its[lo]["t1"]):
                lo += 1
            while hi < len(its) and (its[hi - 1]["t0"], its[hi - 1]["t1"]) == (its[hi]["t0"], its[hi]["t1"]):
                hi += 1
            if its[lo:hi]:
                groups.append(its[lo:hi])
    for g, G in enumerate(groups, 1):
        L = []
        for it in G:
            dark = it["t1"] - it["t0"] > 6
            more = f" The board went up by {it['together']} here: this is one of {it['together']} shots in the same stretch, each its own entry." if it["together"] > 1 else ""
            ga = [f"a goal {'of ours' if O else 'against'} is in the video at about {t:g} s ({n.split(': ')[0] if ': ' in n else 'see the note'}): if this is that shot, it is `goal`"
                  for t, n in GA if it["t0"] - 25 <= t <= it["t1"] + 2]
            L.append(f"""### Shot id {it['id']}  ({it['period']}, the board's shot {it['count']}; {'their' if O else 'our'} net is at the {it['end']} end, about frame pixel ({it['net'][0]}, {it['net'][1]}))
- The board still showed the old number at {it['t0']} s and the new one by {it['t1']} s{': its lamps were dark in between, so the shot can be anywhere from about ' + str(int(it['t0']) - 10) + ' s on' if dark else ''}.{more}{(' Note: ' + '; '.join(ga) + '.') if ga else ''}
- Look for it from about {int(it['t0']) - 10} s to {int(it['t1'])} s. Its scan, a tile a second: {', '.join(f'`{f}`' for f in scan[it['id']])}{f" (to {int(it['t0']) - 11 + SCAN_S} s: make the rest with a scan of your own)" if it['t1'] - it['t0'] + 10 > SCAN_S else ''}
""")
        from roster import US
        it0, crop0 = int(G[0]["t0"]), G[0]["crop"]
        NOTE = (NOTE_OURS.replace("{nums}", nums) if O else NOTE_THEIRS).replace("{us}", US)
        text = f"""# Shot map: shots {G[0]['id']} to {G[-1]['id']}

A rec hockey game filmed by one fixed wide camera. For each {'of our shots on their goalie' if O else 'shot on our goalie'} listed below, say **who shot, at what
moment, and what became of the puck**. Our team ({team}) wears **{ours}**; the opponents wear **{opp}**; {'their' if O else 'our'} goalie
stands in the net named for each shot. The arena scoreboard counted each of these shots: the scorekeeper presses a
button 2 to 6 s after a shot (sometimes later), and that is how we know roughly when each happened. You do not measure
positions: you point at the shooter by a letter and the tracker supplies his spot.

Work folder `W = {W}`. Write nothing outside `{out}`. Change nothing in the repo. Use only the tools below (and the
Read tool to look at the sheets); no other programs, no installs.

## The tools

The scan of each shot is made already: a sheet of that end, a tile a second, each with its second (named under the
shot). For a closer look, one command makes the sheets of as many shots as you like and prints their paths:

```sh
"{PY}" -X utf8 "{HERE}/shotmap.py" look "{W}"{' --ours' if O else ''} SPEC [SPEC ...]
```

- `{G[0]['id']}:{it0 - 4}.5,{it0 - 4}.75,{it0 - 3},{it0 - 3}.25` is shot {G[0]['id']}'s end at those moments (up to **4**), close, with letters.
- `{G[0]['id']}:{it0 - 4}.5,{it0 - 4}.75,{it0 - 3},{it0 - 3}.25@{crop0[0] + 200},{crop0[0] + 800},{crop0[2] + 150},{crop0[2] + 500}` is the same on a crop of your own, X0,X1,Y0,Y1 in frame pixels.
- `{G[0]['id']}:{it0 - 6}-{it0 - 1}/0.5` is a scan of that stretch without letters, every 0.5 s (up to 12 tiles); it takes a crop
  the same way.

The lettered tiles are at every 1/8 s: a time between two is moved to the nearest, and a finer step repeats a tile.

For where a rush or a long shot came from, the whole rink: `"{PY}" -X utf8 "{HERE}/run_game.py" frames "{W}"
"{out}/g{g}_<name>.jpg" --view rink T [T ...]`.

On the close tiles everyone the detector saw on the ice (their skaters, ours, the goalies, the referees) has a yellow box, a
dot at his feet and a **letter** (lettered from the left of the whole frame at that moment, so a letter means one player
in one tile only: letters change from tile to tile). Each tile's exact second is at its top left, and the tool prints
each tile's letters with their foot points. {'Pick our player who shot: never an opponent, a goalie or a referee.' if O else 'Pick the opponent who shot: never one of ours, a goalie or a referee.'} Red ticks on the bottom and right edges are
frame pixels, every 100. A crop about 800 to 1200 px wide reads best; narrower (500 to 700) for a scramble at the net.

## Work in rounds, all the shots together

Look at as many pictures as you need, but ask for them together: every message reads everything before it again, so
one shot at a time takes four times as long.

1. Read all the scans in one message (one Read each, side by side).
2. One `look` with the close, lettered tiles of every shot, around the moment its scan points to; then Read all those
   sheets in one message.
3. Again for the shots still open (the release between two tiles, the wrong stretch, a number to read), again one
   command and one message. Two to five rounds are normal; go on until each shot is as sure as the video lets it be.

## For each shot

1. Find the play on its scan (then every half second around what looks like the shot, where a second is too coarse).
   Go by the shooter's motion, the goalie's move, where everyone looks and skates next. The puck is a dark dot that
   shows only in close tiles 1/8 s apart (a crop 200 to 400 px wide); a mark on the ice stays where it is from one
   tile to the next, the puck doesn't.
2. Find the **release**: the moment the shooter lets the puck go at the net (the stick swings through, the goalie
   reacts a moment later). **Go back from the goalie's move to the stick that sent the puck**: start 3 to 5 s
   before it, on the whole end, and follow whoever carries it. Long shots are easy to miss here, and whoever stands at the net when the goalie drops is as
   often the screen or the rebound as the shooter. For a poke at the goalie from close in, with nobody further out
   having sent the puck, the release is the first poke.
3. With the lettered tool, in the tile at (or just before) the release, give the shooter's **letter** and that tile's
   exact `t`. Check that the box with that letter really is the shooter and that its dot is at his skates. If the
   shooter has no box of his own (two players in one box counts as no box), give instead `"from": [x, y]`, his skates
   in frame pixels read off the red ticks, and `"letter": null`.
4. `outcome`, by what the players do in the 4 s after:
   - `goal`
   - `covered`: the goalie covers or catches it and play stops (players straighten up and drift away), with no second try.
   - `loose`: within about 3 s {'one of ours' if O else 'an opponent'} plays the puck again at the net: a second shot, a poke at the goalie, a
     scramble in front.
   - `controlled`: the puck leaves the front of the net (to a corner, the boards, up the ice, or {'an opponent' if O else 'one of ours'} takes it)
     and {'none of ours' if O else 'no opponent'} gets a second try.
   - `unclear`: you cannot tell.
5. `shot`: `"yes"` when you can see this was an attempt at the net; `"doubt"` when it may have been a pass, a dump-in
   or a bounce off the boards, or when two plays in the stretch could each be the counted one; `"no"` when you found
   nothing like a shot in the stretch (then `t` and `letter` are null). When another play in the stretch could be the
   counted one, say which in `alt`: `[its second, the shooter's number or null]`; else `"alt": null`.
6. `sure`: how sure you are of the **shooter and the moment**: `"high"`, `"medium"` or `"low"`.
{NOTE}

Two shots a few seconds apart in one scramble are two different shots: give each its own release and shooter, and never
give two shots the same play. If you see a clear shot {'of ours on their net' if O else 'on our net'} in these stretches that no entry accounts for, say so
in your reply; don't add an entry.

## Answer

Write `{out}/answers_g{g}.json`, a list with one entry per shot id below, exactly these keys:

```json
[{{"id": {G[0]['id']}, "t": 244.625, "letter": "C", "from": null, "outcome": "loose", "shot": "yes", "alt": null, "sure": "medium", {'"who": 13' if O else '"save": 3'}, "note": "#13 shot and kept poking; the goalie stayed down until the puck was cleared."}}]
```

Then reply with one line per shot (id, t, letter, outcome, shot, sure) and, at the end, anything that would make this
job easier or more reliable next time.

## The shots

""" + "\n".join(L)
        open(f"{out}/prompt_g{g}.md", "w", encoding="utf-8").write(text)
        print(f"{out}/prompt_g{g}.md  {len(G)} shot(s), {G[0]['period']}" + (f" to {G[-1]['period']}" if G[-1]["period"] != G[0]["period"] else ""))
    print(f"{len(items)} shots in {len(groups)} brief(s); the game sheet's count of {'our' if O else 'their'} shots: "
          + str({k: v[0 if O else 1] for k, v in (json.load(open(f'{W}/sheet.json', encoding='utf-8')).get('shots') or {}).items()} if os.path.exists(f"{W}/sheet.json") else "?"))


# ---- the answers -> shot_map.json -----------------------------------------------------------------------------------

def apply(a_):
    W, out = folder(a_.W)
    dest = f"{W}/shot_map_for.json" if OURS else f"{W}/shot_map.json"
    if os.path.exists(dest) and not a_.force:
        sys.exit(f"{dest} is there already (its notes may have been edited by hand): --force writes it again")
    import rinkcam
    from rink import rink, rink_name
    full = f"{W}/full"
    R = rink(full)
    unproject = rinkcam.camera(rink_name(full), np.load(f"{full}/boards_poly.npy"))
    if unproject is None:
        sys.exit(f"the rink {rink_name(full)} has no camera calibration (references/new-camera.md): no shot map")
    Ps = {p["label"]: p for p in periods(W)}
    clock = clock_of(W)
    items = json.load(open(f"{out}/items.json", encoding="utf-8"))
    ans = {}
    for f in sorted(glob.glob(f"{out}/answers_g*.json")):
        for x in json.load(open(f, encoding="utf-8")):
            ans[x["id"]] = x
    D = opponents(W)
    played = set(our_numbers(W))
    S, look = [], []
    for it in items:
        x = ans.get(it["id"])
        if x is None:
            look.append(f"shot {it['id']} ({it['period']}, count {it['count']}): no answer"); continue
        if x.get("shot") == "no" or x.get("t") is None:
            look.append(f"shot {it['id']} ({it['period']}, count {it['count']}): no shot found, left off the map: {x.get('note')}"); continue
        uv, by_eye = None, False
        if x.get("letter"):
            r = resolve(D, x["t"], x["letter"])
            if r:
                uv = r[1:]
            else:
                look.append(f"shot {it['id']}: letter {x['letter']} isn't in the frame at {x['t']}")
        if uv is None and x.get("from"):
            uv, by_eye = tuple(float(v) for v in x["from"]), True
        if uv is None:
            look.append(f"shot {it['id']} ({it['period']}, count {it['count']}): no shooter given, left off the map"); continue
        s = 1 if Ps[it["period"]]["net"] < R.center_x else -1     # as ice.py: our net at the bottom of the map
        X, Y = unproject(np.array([uv[0]]), np.array([uv[1]]))
        V, H = float(s * X[0]), float(-s * Y[0])
        if OURS:                                   # the same map turned round: their goal line at +89
            V, H = -V, -H
        if V < GOAL_V - 12 or V > 30 or abs(H) > 46:
            look.append(f"shot {it['id']}: maps to v {V:.0f}, h {H:.0f} (far from {'their' if OURS else 'our'} end): check the letter and the time")
        e = dict(t=round(float(x["t"]), 2), clock=clock(it["period"], x["t"]),
                 h=round(min(max(H, -41.5), 41.5), 1), v=round(min(max(V, GOAL_V + 0.5), 99.0), 1),   # behind the goal line: on it
                 outcome=x.get("outcome") if x.get("outcome") in OUTCOMES else "unclear", note=(x.get("note") or "").strip())
        if OURS:      # stored the ice map's way round (their goal line at v +89); who shot: the labeled track at the spot and the checker's own read of the number
            e["h"], e["v"] = round(0 - e["h"], 1), round(0 - e["v"], 1)
            tr, eye = shooter(W, it["period"], float(x["t"]), uv), x.get("who") if isinstance(x.get("who"), int) and x.get("who") in played else None
            e["player"] = eye or tr    # the read first: on TK's Dec 13 the two differed on 3 of 16 and the read was right each time
            if x.get("who") is not None and eye is None:
                look.append(f"shot {it['id']} at {e['t']}: the checker read #{x.get('who')}, who is not one of ours who played; the track says {'#' + str(tr) if tr else 'nothing'}")
            elif tr and eye and tr != eye:   # (a neighbour's track 51 px away, a track with the wrong label, a pile at the net)
                look.append(f"shot {it['id']} at {e['t']}: the checker read #{eye} (taken), the track at the spot is #{tr}")
            elif tr and not eye:
                look.append(f"shot {it['id']} at {e['t']}: #{tr} by the track alone (the checker read no number): look, and name him in the note")
            elif not (tr or eye):
                look.append(f"shot {it['id']} at {e['t']}: nobody named (no labeled track at the spot, no number read)")
        if x.get("sure") == "low" or x.get("shot") == "doubt" or by_eye and x.get("sure") != "high":
            e["unsure"] = True
        alt = x.get("alt")
        if isinstance(alt, list) and len(alt) == 2 and isinstance(alt[0], (int, float)):
            look.append(f"shot {it['id']} at {e['t']}: the counted shot may be the one at {alt[0]:g}" + (f" by #{alt[1]}" if alt[1] else "") + " instead: look at both")
        if WHERE.search(e["note"]):
            look.append(f"shot {it['id']}: the note says where, when or a colour ({', '.join(sorted({m.group(0).lower() for m in WHERE.finditer(e['note'])}))}): rewrite it: {e['note']}")
        S.append((it, e))
    for a, b in zip(S, S[1:]):
        if abs(a[1]["t"] - b[1]["t"]) < 0.4:
            look.append(f"shots {a[0]['id']} and {b[0]['id']} are the same moment ({a[1]['t']}): one play counted twice?")
    for t, note in goals_against(W):   # a goal against is the sheet's: its mark is a goal and carries the sheet's clock
        if re.search(r"empty[- ]net", note, re.I):
            continue
        near = [(abs(e["t"] - t), e) for _, e in S if -12 <= e["t"] - t <= 3]
        got = next((e for _, e in sorted(near, key=lambda q: q[0]) if e["outcome"] == "goal"), None) or (min(near, key=lambda q: q[0])[1] if near else None)
        if got is None:
            look.append(f"the goal {'of ours' if OURS else 'against'} at {t:g} s has no shot within 12 s before it: the board may not have counted it"); continue
        m = re.match(r"\d\w\w period, clock (?:about )?(\d+:\d\d)", note)
        got.update(outcome="goal", **({"clock": m.group(1).lstrip("0") if m and not m.group(1).startswith("0:") else m.group(1)} if m else {}))
        sc = goals_against(W, scorers=True).get(t) if OURS else None
        if sc:        # the sheet's scorer is the record
            if got.get("player") not in (None, sc):
                look.append(f"the goal at {t:g} s: the shot's player was #{got.get('player')}, the sheet's scorer is #{sc}: taken from the sheet")
            got["player"] = sc
    for _, e in S:
        if e["outcome"] == "goal" and not any(-12 <= e["t"] - t <= 3 for t, _ in goals_against(W)):
            look.append(f"a shot at {e['t']} is marked a goal, and highlights.json has no goal {'of ours' if OURS else 'against'} there")
    S = [e for _, e in sorted(S, key=lambda q: q[1]["t"])]
    json.dump(S, open(dest, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    n = lambda k: sum(e["outcome"] == k for e in S)
    print(f"{dest}: {len(S)} of {len(items)} shots; " + ", ".join(f"{k} {n(k)}" for k in OUTCOMES if n(k)) + f"; unsure {sum(bool(e.get('unsure')) for e in S)}")
    by = {}
    for e in S:
        p = next((l for l, q in Ps.items() if q["start"] <= e["t"] <= q["end"] + 60), "?"); by[p] = by.get(p, 0) + 1
    sheet = json.load(open(f"{W}/sheet.json", encoding="utf-8")).get("shots") if os.path.exists(f"{W}/sheet.json") else None
    print("per period:", by, "| the game sheet's:", {k: v[0 if OURS else 1] for k, v in sheet.items()} if sheet else "?")
    for e in S:
        print(f"  {e['t']:8.2f} {e['clock'] or '':>5}  h {e['h']:6.1f} v {e['v']:6.1f}  {e['outcome']:10} {'?' if e.get('unsure') else ' '} "
              + (f"#{e.get('player') or '?':<3} " if OURS else "") + e['note'])
    print("\n".join(["", "to look at:"] + [f"  - {x}" for x in look]) if look else "nothing flagged")
    print("read the notes (edit shot_map.json by hand: one sentence each, nothing about where), then publish copies it into game.json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("board"); p.add_argument("W"); p.add_argument("--us", choices=["home", "guest"])
    p = sub.add_parser("ocr"); p.add_argument("W"); p.add_argument("--us", choices=["home", "guest"])
    p = sub.add_parser("boardsheet"); p.add_argument("W"); p.add_argument("out"); p.add_argument("t0", type=float); p.add_argument("t1", type=float)
    p.add_argument("step", type=float, nargs="?", default=1.0); p.add_argument("--us", choices=["home", "guest"])
    p = sub.add_parser("brief"); p.add_argument("W")
    p = sub.add_parser("look"); p.add_argument("W"); p.add_argument("specs", nargs="+", metavar="SPEC")
    p = sub.add_parser("tiles"); p.add_argument("W"); p.add_argument("out")
    p.add_argument("--crop", nargs=4, type=int, metavar=("X0", "X1", "Y0", "Y1"), required=True)
    p.add_argument("--range", nargs=3, type=float, metavar=("T0", "T1", "STEP")); p.add_argument("times", nargs="*", type=float)
    p = sub.add_parser("apply"); p.add_argument("W"); p.add_argument("--force", action="store_true")
    for q in sub.choices.values():
        q.add_argument("--ours", action="store_true", help="our shots on their net, in place of theirs on ours")
    a = ap.parse_args()
    OURS = a.ours
    {"board": board, "ocr": ocr, "boardsheet": boardsheet, "brief": brief, "look": look, "tiles": tiles, "apply": apply}[a.cmd](a)
