"""The goalie's save clips on a game page: Highlights' "Saves" and "Best saves" in "In goal".

The shot map (shotmap.py) already has every shot on our net with a note. One checker watches the stops that read
best and rates them (brief); the best few are cut as clips with a zoomed replay, like a goal's, and listed in
W/saves.json, which publish copies into game.json's "saves" (apply; build_report.saves has the format). On the game
page only, not in the feed or the API.

  saves.py brief W [--n 20] [--pick T ...]   W/scratch/saves/prompt.md from W/shot_map.json: one checker, who writes answers.json
  saves.py apply W GAME_ID [--keep 6] [--dry-run] [--only N,N] [--recut K,K]
                                             the answers -> clips/save-<k>.mp4 in the game's folder, a contact sheet each
                                             (W/scratch/saves/save-<k>.jpg) and W/saves.json; --only takes the answers' entries
                                             with those numbers in place of its own choice; --recut cuts only those clips
                                             again (after a change to answers.json) and leaves saves.json alone

Which stops go to the checker: every shot that wasn't a goal, best first by the shot checkers' own `save` rating
(shotmap.py's brief asks for one since Dec 15, 2026; a game without them takes the sure ones first), --n at most;
--pick names them by the shot map's seconds instead. First run: LADA Y vs Weekday Benders, Dec 14, 2026.
"""
import argparse, glob, json, os, subprocess, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
sys.path.insert(0, HERE)
import shotmap
PY = sys.executable.replace("\\", "/")
ORD = {"P1": "1st", "P2": "2nd", "P3": "3rd", "P4": "Overtime"}
KINDS = ("save", "freeze")          # the checker's `what` that is a stop worth a clip
BEFORE, AFTER = 6.0, 6.0            # a clip's seconds before and after the save: clip.py holds the net from 6 s before
REPLAY_FROM = 3.0                   # the replay of a stop that isn't a rush starts this long before it
RUSH = 3.0                          # a rush's clip starts this long before the checker's `start`
APART = 14.0                        # two picks closer than this are one sequence: the better one is cut


def folder(W):
    W = os.path.abspath(W).replace("\\", "/")
    out = f"{W}/scratch/saves"
    os.makedirs(out, exist_ok=True)
    return W, out


def period_of(W, t):
    return next((p for p in shotmap.periods(W) if p["start"] - 5 <= t <= p["end"] + 5), None)


def clock_of(W):
    """The board's clock at a video second, "9:35", from clock.json's knots; None in a period without them."""
    K = {p["label"]: np.array(p["knots"], float) for p in json.load(open(f"{W}/clock.json"))["periods"] if p.get("knots")}

    def clock(label, t):
        if label not in K:
            return None
        c = float(np.interp(t, K[label][:, 0], K[label][:, 1]))
        return f"{int(c) // 60}:{int(c) % 60:02d}"
    return clock


def ratings(W):
    """{the shot's second: the shot checker's `save` rating} from scratch/shots/answers_g*.json, where given."""
    out = {}
    for f in glob.glob(f"{W}/scratch/shots/answers_g*.json"):
        for x in json.load(open(f, encoding="utf-8")):
            if x.get("t") is not None and isinstance(x.get("save"), (int, float)):
                out[round(float(x["t"]), 2)] = float(x["save"])
    return out


def goalie(W):
    g = (json.load(open(f"{W}/sheet.json", encoding="utf-8")).get("goalies") or []) if os.path.exists(f"{W}/sheet.json") else []
    return f"our goalie is #{g[0]['num']}" if len(g) == 1 and g[0].get("num") is not None else "our goalie stands in the net named for each stop"


def brief(a_):
    W, out = folder(a_.W)
    if not os.path.exists(f"{W}/shot_map.json"):
        sys.exit(f"no {W}/shot_map.json: the saves come from the shot map (shotmap.py apply); no map, no save clips")
    S = [s for s in json.load(open(f"{W}/shot_map.json", encoding="utf-8")) if s["outcome"] != "goal"]
    if a_.pick:
        C = [min(S, key=lambda s: abs(s["t"] - t)) for t in a_.pick]
    else:
        R = ratings(W)
        C = sorted(S, key=lambda s: (-(R.get(round(s["t"], 2), 3.0) - (1.0 if s.get("unsure") else 0.0)), s["t"]))[:a_.n]
    C = sorted({s["t"]: s for s in C}.values(), key=lambda s: s["t"])
    if not C:
        sys.exit("the shot map has no stops: nothing to brief")
    team, ours, opp = shotmap.looks(W)
    nets, rows = {}, []
    for n, s in enumerate(C, 1):
        P = period_of(W, s["t"])
        end, net, crop = shotmap.net_of(W, P)
        nets[P["label"]] = (end, net, crop)
        rows.append(f"| {n} | {P['label']} | {s['t']:g} | {s.get('clock') or ''} | {end} | {s['note']} |")
    json.dump([dict(n=n, t=s["t"], note=s["note"]) for n, s in enumerate(C, 1)], open(f"{out}/candidates.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    where = "; ".join(f"the {end.upper()} net (about frame pixel {net[0]}, {net[1]}) in {'the ' + ORD[l].lower() + ' period' if l != 'P4' else 'overtime'}"
                      for l, (end, net, _) in nets.items())
    end0, _, crop0 = nets[period_of(W, C[0]["t"])["label"]]
    text = f"""# Find the goalie's best saves

A rec hockey game filmed by one fixed wide camera. Our team ({team}) wears **{ours}**; the opponents wear **{opp}**;
{goalie(W)}. He defends {where}. The puck is small and often not visible: judge by the shooter's motion, the goalie's
move, where the players look and skate next, and whether a whistle follows.

Earlier checkers found every shot on our net and wrote a note for each. These {len(C)} are stops from that list. For
each one, look at the video around it and say what happened. We want the three to five saves a team-mate would call
"did you see that?" for a highlight clip of the goalie. The notes are another checker's reading, a lead and not a
fact: rate what you see.

| # | period | t (s of video) | board clock | our net | the earlier note |
|---|---|---|---|---|---|
{chr(10).join(rows)}

## How to look

Work folder `W = {W}`. Write images only into `{out}/` (your own file names), then Read them. Change nothing in the
repo. Use only the tool below; no other programs, no installs.

- Tiles of the net at chosen seconds (up to about 12 times a sheet; fractions like 2602.5 are fine):
  `"{PY}" -X utf8 "{HERE}/run_game.py" frames "{W}" "{out}/c1_net.jpg" --view {end0}-net T [T ...]`
  (`--view left-net` or `right-net` as the table says; `--view rink` for the whole rink, to see a rush develop).
- Your own crop, when the shooter is outside the net view: `frames "{W}" OUT.jpg X0 X1 Y0 Y1 TILE_W COLS T ...`, for
  example `{' '.join(map(str, crop0))} 1000 3` for that end.
- Start each candidate with one sheet from t-3 to t+2.5 every half second at the net view; go closer in time (every
  0.25 s) or wider in space only where something happens. Keep it to three or four sheets a candidate, fewer for an
  obvious nothing.

## What to write

Write `{out}/answers.json`: a JSON list with one entry per candidate, in the table's order, exactly these keys:

```json
{{"n": 5, "t": 969.0, "what": "save", "save_t": 968.5, "shot_from": [3010, 840], "start": null, "kind": "pad",
  "situation": "The opponent's #36 walks in alone and the goalie kicks out the low shot, then covers the rebound.",
  "rating": 4, "top": 2, "sure": "medium"}}
```

- `what`: `"save"`, `"freeze"` (he covers a loose puck), `"wide"`, `"blocked"` (one of ours stopped it), `"no_shot"`
  or `"cant_tell"`.
- `save_t`: the second the puck reaches him, as near as you can tell; `shot_from`: the shooter's skates at the shot,
  in frame pixels (null when there was no shot).
- A save needs a shot: before you call it one, find the release (a wind-up, the stick through the puck, the puck
  leaving the blade) on crops every 0.25 s. An opponent who skates into the goalie, loses the puck or carries it past
  the net has not shot: `"no_shot"`, however good the rush looked. Then follow the play until the puck is covered,
  cleared or gone the other way: where the stop that counts comes seconds after the first one (pokes at a loose
  puck, a second man crashing in), `save_t` is that last stop and `replay_from` the video second the replay should
  start at so that every stop is in it (8 s before `save_t` at most); else leave `replay_from` out.
- `start`: for a rush or a breakaway, `[t, x, y]`: the second and the frame pixels where the puck carrier is when the
  play begins (up to 8 s before the save), so the clip's camera can follow him in; null for a shot from a set play.
- `kind`: `"pad"`, `"glove"`, `"blocker"`, `"body"`, `"stick"`, `"scramble"`, `"breakaway"`, `"cover"` or null.
- `rating`, 1 to 5: 5 = a highlight (a breakaway stopped, a cross-crease slide, a second save while down, a glove on
  a clean shot); 3 = a solid routine save; 1 = nothing to show. Rate what you see, not what the note says.
- `top`: 1 to 5 on your five best, 1 the best; null on the others.
- `situation`: one sentence, 25 words at most, as a caption under the clip: opponents by number where you can read it
  ("the opponent's #36", else "an opponent"), the goalie in the net as "the goalie", a skater of the team by number
  ("#12") or as "a defender"; never "our", "ours", "their", "theirs", "we" or "us"; no jersey colours, no pixels, no
  video seconds.
- Several saves in one sequence (a rebound stopped too): one entry, say so in `situation`, `save_t` on the best one.
- If, while looking, you see a clearly better save a few seconds away from a candidate, describe that one and give
  its time.

Reply with one line per candidate (n, what, rating, a few words), then one line naming your top five.
"""
    open(f"{out}/prompt.md", "w", encoding="utf-8").write(text)
    print(f"{out}/prompt.md  {len(C)} of {len(S)} stops ({'picked by hand' if a_.pick else 'best first by the shot checkers, sure ones before unsure'})")
    print('one general-purpose subagent (model "opus", effort "high"): "Read <that file> and do exactly what it says. Reply with one '
          'line per candidate, then one line naming your top five."')


def choose(A, keep):
    """The answers worth a clip, best first: stops rated 4 or 5 (up to `keep`), filled to four with the 3s the
    checker put in its top five; of two in one sequence (APART) the better."""
    ok = sorted((x for x in A if x.get("what") in KINDS and x.get("save_t") is not None and (x.get("rating") or 0) >= 3),
                key=lambda x: (-x["rating"], x.get("top") or 9, {"high": 0, "medium": 1}.get(x.get("sure"), 2), x["save_t"]))
    got = []
    for x in ok:
        if any(abs(x["save_t"] - y["save_t"]) < APART for y in got):
            continue
        if x["rating"] >= 4 and len(got) < keep or x.get("top") and len(got) < 4:
            got.append(x)
    return got


def apply(a_):
    W, out = folder(a_.W)
    if not os.path.exists(f"{out}/answers.json"):
        sys.exit(f"no {out}/answers.json: run `saves.py brief` and its checker first")
    A = json.load(open(f"{out}/answers.json", encoding="utf-8"))
    cfg = json.load(open(f"{W}/full/rink.json"))
    os.environ.setdefault("TEAM", cfg.get("team") or "tk")
    from roster import SITE_DIR
    from clip import contact_sheet, sheet_marks
    only = {int(v) for v in a_.only.replace(",", " ").split()} if a_.only else None
    got = [x for x in A if x["n"] in only] if only else choose(A, a_.keep)
    if not got:
        print("no stop rated 3 or more: no save clips for this game (say so in the summary)"); return
    best = {id(x) for x in sorted(got, key=lambda x: -(x.get("rating") or 0))[:3] if (x.get("rating") or 0) >= 4}
    got.sort(key=lambda x: x["save_t"])
    clock = clock_of(W)
    dest = f"{SITE_DIR}/games/{a_.game_id}/clips"
    if not a_.dry_run:
        if not os.path.exists(f"{W}/video.webm"):
            sys.exit(f"no {W}/video.webm: a cut needs the video (an archived folder has none)")
        os.makedirs(dest, exist_ok=True)
    S, failed = [], []
    recut = {int(v) for v in a_.recut.replace(",", " ").split()} if a_.recut else None
    for k, x in enumerate(got, 1):
        if recut and k not in recut:
            continue
        t = float(x["save_t"])
        P = period_of(W, t)
        _, net, _ = shotmap.net_of(W, P)
        st = x.get("start") if x.get("start") and t - 12 <= float(x["start"][0]) < t else None
        t0 = float(st[0]) - RUSH if st else t - BEFORE
        sf = x.get("shot_from")
        shot = f"{t:g},{sf[0]:g},{sf[1]:g}" if sf else "-"
        focus = "-"
        if st and sf:   # a rush: the camera follows a straight line from where the carrier started to where he shot,
            T = np.arange(t0, t + AFTER + 1e-6, 0.125)   # and the same line back from the start, at the same speed
            # `path` ([[t, x, y], ...], by hand in answers.json): where he was between the two, when the stop came
            via = [[float(v) for v in p] for p in x.get("path") or [] if float(st[0]) < float(p[0]) < t]   # seconds after he reached the net
            nx = via[0] if via else [t, sf[0], sf[1]]
            q = (t0 - float(st[0])) / max(nx[0] - float(st[0]), 0.5)      # negative: before the start
            back = [st[1] + q * (nx[1] - st[1]), st[2] + q * (nx[2] - st[2])]
            back[0] = min(max(back[0], 0.0), float(shotmap.net_of(W, P)[2][1]) + 300)
            kt = [t0, float(st[0])] + [p[0] for p in via] + [t, t + AFTER]
            fx = np.interp(T, kt, [back[0], st[1]] + [p[1] for p in via] + [sf[0], sf[0]])
            fy = np.interp(T, kt, [back[1], st[2]] + [p[2] for p in via] + [sf[1], sf[1]])
            open(f"{out}/save-{k}_carrier.csv", "w").write("t,tid,fx,fy,h\n" + "".join(f"{a:.3f},0,{b:.1f},{c:.1f},150.0\n" for a, b, c in zip(T, fx, fy)))
            focus = f"group:{out}/save-{k}_carrier.csv:0"
        # the replay: 3 s before the stop, or from the start of a rush; `replay_from` (a video second, the checker's
        # or by hand) where the stop is the last of several, so that all of them are in it
        rf = f"{t - float(x['replay_from']):g}" if x.get("replay_from") and 1 <= t - float(x["replay_from"]) <= 8 else "-" if st else f"{REPLAY_FROM:g}"
        cmd = [PY, "-X", "utf8", f"{HERE}/clip.py", f"{W}/full", f"{W}/video.webm", f"{W}/audio.m4a", f"{dest}/save-{k}.mp4",
               f"{t0:g}", f"{t + AFTER:g}", f"{t:g}", focus, f"{net[0]},{net[1]}", rf, shot] + (["-", ",".join(f"{float(v):g}" for v in st)] if st else [])
        r = subprocess.run(cmd + (["--dry-run"] if a_.dry_run else []), capture_output=True, text=True, errors="replace")
        tail = (r.stdout + r.stderr).strip().splitlines()[-1:] or [""]
        print(f"save-{k}: candidate {x['n']}, {P['label']} {clock(P['label'], t) or ''}, rating {x.get('rating')}"
              f"{', best' if id(x) in best else ''}: {tail[0][:150]}")
        if r.returncode:
            failed.append(k); print((r.stdout + r.stderr)[-800:]); continue
        rec = (json.load(open(f"{W}/clips_check.json")) if os.path.exists(f"{W}/clips_check.json") else {}).get(f"save-{k}") or {}
        for w in rec.get("warnings") or []:
            print(f"   clip check: {w if isinstance(w, str) else json.dumps(w)}"[:300])
        if not a_.dry_run:
            contact_sheet(f"{dest}/save-{k}.mp4", f"{out}/save-{k}.jpg", sheet_marks(rec) if rec else (), title=f"save-{k}",
                          live_s=rec.get("live_s") if rec.get("replay") else None)
        c = clock(P["label"], t)
        e = dict(t=round(t, 2), clip=f"clips/save-{k}.mp4", poster=f"clips/save-{k}.jpg",
                 note=f"{ORD[P['label']]} period, {'clock ' + c if c else 'no clock'}: {(x.get('situation') or '').strip()}")
        if id(x) in best:
            e["best"] = 1
        S.append(e)
    if a_.dry_run:
        print("dry run: nothing cut, nothing written"); return
    if recut:
        print(f"re-cut {sorted(recut)}; {W}/saves.json is left as it was (its notes may have been edited by hand)")
        if failed:
            sys.exit(f"failed: {failed}")
        return
    json.dump(S, open(f"{W}/saves.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{W}/saves.json: {len(S)} save(s), {sum(bool(e.get('best')) for e in S)} best; sheets in {out}/save-<k>.jpg")
    for e in S:
        print(f"  {e['clip']}{' *' if e.get('best') else '  '} {e['note']}")
    print("look at each sheet once (the save in the frame, live and in the replay), read the notes (edit saves.json by hand: one "
          "sentence each), then publish copies it into game.json")
    if failed:
        sys.exit(f"failed: {failed}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("brief"); p.add_argument("W"); p.add_argument("--n", type=int, default=20)
    p.add_argument("--pick", nargs="+", type=float, metavar="T")
    p = sub.add_parser("apply"); p.add_argument("W"); p.add_argument("game_id"); p.add_argument("--keep", type=int, default=6)
    p.add_argument("--dry-run", action="store_true"); p.add_argument("--only"); p.add_argument("--recut")
    a = ap.parse_args()
    {"brief": brief, "apply": apply}[a.cmd](a)
