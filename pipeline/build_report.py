"""build_report.py GAMEDIR OUT.html : GAMEDIR/game.json + GAMEDIR/shifts.csv -> one game's report page."""
import sys, os, json, re, glob
from html import escape
from itertools import combinations
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from roster import TEAM, UNLISTED, NOINDEX, SITE_URL, GAMES_DIR, opponent_name, guest_key, name_of, is_sub, final_score

RESULT = {"W": "Win", "L": "Loss", "T": "Tie"}


def scoreline(sc):
    """The score at the end of the game page's heading, coloured by the result (named for screen readers)."""
    return f' <span class="final {sc["result"]}"><span class="vh">{RESULT[sc["result"]]}, </span>{sc["gf"]}–{sc["ga"]}</span>'



def player_rows(A, labels, cut=None, game={}):
    """cut: video time where the recording stops mid-play; shifts ending there don't count as shortest. game: its
    "guests" name a sub who wore a roster player's number, its "highlights" the goals for plus_minus (goals for minus
    goals against while on the ice, from the goals on video, as on the trends page), its "positions" each skater's
    role ("D", "F" or None) and the share it came from, and a forward's `wing`: "L" or "R" where he spent 15 points
    more of his time on attack in that third of the ice than in the other, "C" where neither, None under 30 s of it
    (a draft for the shift timeline's order, Dec 15, 2026)."""
    goals = [h for h in game.get("highlights", []) if h["type"] == "goal"]
    pos = (game.get("positions") or {}).get("players") or {}   # each skater's role this game (positioning.py)
    players = []
    for num, g in A.groupby("player"):
        e = pos.get(str(int(num))) or {}
        full = g[g.t1 < cut - 1] if cut else g
        per = []
        for lab in labels:
            h = g[g.period == lab]
            per.append([int(len(h)), float(h.dur.sum()), float(h.dur.mean())] if len(h) else None)
        key = guest_key(num, game)
        players.append(dict(num=int(num), name=name_of(key), sub=is_sub(key),
                            shifts=int(len(g)), toi=float(g.dur.sum()),
                            avg=float(g.dur.mean()), median=float(g.dur.median()), longest=float(g.dur.max()),
                            shortest=float(full.dur.min()) if len(full) else None,
                            play=float(g.play.sum()) if "play" in g else None, per=per,
                            plus_minus=sum((1 if h["team"] == "for" else -1) for h in goals
                                           if ((g.t0 <= h["t"]) & (h["t"] < g.t1)).any()),
                            role=e.get("role"), role_share=e.get("role_share"), wing=wing(e)))
    return players


def wing(e):
    """A forward's side this game from positioning.py's lanes ([left s, right s, all s] per orientation)."""
    ln = e.get("lane") or []
    l, r, t = (sum(s[i] for s in ln) for i in range(3))
    if e.get("role") != "F" or t < 30:
        return None
    return "L" if (l - r) / t >= .15 else "R" if (r - l) / t >= .15 else "C"


def fun_stats(A, game):
    """Duos, most-used five, shift length by period, quickest changer, PK crew (+ optional OCR/pipeline extras)."""
    T = int(A.t1.max()) + 2
    on = {int(p): np.zeros(T, bool) for p in A.player.unique()}
    for r in A.itertuples():
        on[int(r.player)][int(r.t0):int(r.t1)] = True
    pairs = sorted(((int((on[a] & on[b]).sum()), a, b) for a, b in combinations(sorted(on), 2)), reverse=True)[:3]
    units = {}
    M = np.array([on[p] for p in sorted(on)]); nums = sorted(on)
    for t in range(T):
        k = tuple(n for n, x in zip(nums, M[:, t]) if x)
        if len(k) == 5:
            units[k] = units.get(k, 0) + 1
    unit = max(units.items(), key=lambda x: x[1]) if units else None
    per = [dict(label=p["label"], avg=float(A[A.period == p["label"]].dur.mean()), n=int((A.period == p["label"]).sum()))
           for p in game["periods"] if (A.period == p["label"]).any()]
    g = A.groupby("player").dur.agg(["mean", "size"])
    elig = g[g["size"] >= 5]
    quick = elig["mean"].idxmin() if len(elig) else None
    most_n = int(g["size"].max())
    pks = []
    for k in game.get("penalty_kills", []):
        pstart = next(p["start"] for p in game["periods"] if p["label"] == k["period"])
        crew = sorted(((int(on[n][int(k["start"]):int(k["end"])].sum()), n) for n in on), reverse=True)
        pks.append(dict(period=k["period"], from_=k["start"] - pstart, to=k["end"] - pstart, player=k.get("player"),
                        crew=[dict(num=n, sec=s) for s, n in crew if s >= 15]))
    extra = game.get("fun", {})
    reads = sorted(({"num": int(n), "n": int(c)} for n, c in extra.get("name_reads", {}).items()), key=lambda x: -x["n"])
    return dict(pairs=[dict(a=a, b=b, sec=s) for s, a, b in pairs],
                unit=dict(players=list(unit[0]), sec=unit[1]) if unit else None,
                periods=per,
                quickest=dict(num=int(quick), avg=float(elig.loc[quick, "mean"])) if quick is not None else None,
                most=dict(nums=[int(n) for n in g.index[g["size"] == most_n]], n=most_n),
                pk=[{**{k: v for k, v in p.items() if k != "from_"}, "from": p["from_"]} for p in pks],
                reads=reads, pipeline=game.get("pipeline"))


def highlights(A, game):
    """Clips listed in game.json, with the period, and who was on the ice for goals and moments."""
    out = []
    for h in game.get("highlights", []):
        per = next((p for p in game["periods"] if p["start"] <= h["t"] <= p["end"]), None)
        on = sorted(int(r.player) for r in A.itertuples() if r.t0 <= h["t"] < r.t1) if h["type"] in ("goal", "moment") else []
        out.append(dict(h, period=per["label"] if per else "", on_ice=on))
    return out


def saves(A, game):
    """The goalie's save clips, game.json's "saves" ([{t, clip, poster, note, best}], the note written as a
    highlight's: "3rd period, clock 0:22: ..."). They are on the game page only, in its Highlights and as "Best
    saves" in "In goal" (those with best), not in the feed or the API. Each gets its period, who of ours was on the
    ice, and a title that names the goalie when one played the whole game."""
    G = game.get("goalies") or []
    who = " ".join(str(x) for x in (f"#{G[0]['num']}" if G and G[0].get("num") is not None else "", G[0].get("name") if G else "") if x)
    title = "Save" + (f" · {who}" if len(G) == 1 and who else "")
    out = []
    for s in game.get("saves", []):
        per = next((p for p in game["periods"] if p["start"] <= s["t"] <= p["end"]), None)
        on = sorted(int(r.player) for r in A.itertuples() if r.t0 <= s["t"] < r.t1)
        out.append(dict(s, title=s.get("title") or title, period=per["label"] if per else "", on_ice=on))
    return out


def shot_map(game):
    """The shot map in "In goal": game.json's "shot_map", one entry per shot on our net, [{t, clock, h, v, outcome,
    note, unsure}]. h and v are where the shooter stood, in feet as the ice maps have them (h across, -42.5 to 42.5;
    v along, our goal line at -89); outcome is what became of the shot: "covered" (the goalie froze it), "controlled"
    (a rebound he steered away or one of ours took), "loose" (a rebound the other team could get to), "goal" or
    "unclear"; note is one sentence for the mark's tooltip, clock the board's time as "14:02"; unsure marks a play the
    checkers weren't sure was the counted shot. On the game page only, not in the feed or the API. Each gets its
    period."""
    return [dict(s, period=next((p["label"] for p in game["periods"] if p["start"] <= s["t"] <= p["end"]), ""))
            for s in game.get("shot_map", [])]


def shot_map_for(game):
    """Our shots on their net, the "Our shots" section: game.json's "shot_map_for", as shot_map has it and the other way
    round (their goal line at v +89), each with `player`, the shooter's number or None. On the game page only. A draft
    since Dec 15, 2026."""
    return [dict(s, period=next((p["label"] for p in game["periods"] if p["start"] <= s["t"] <= p["end"]), ""))
            for s in game.get("shot_map_for", [])]


ORDINAL = lambda n: f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def in_goal(game, hl):
    """The page's "In goal" section, or None without shots per period. Shots faced are the opponents' shots
    (game.json's shots, the game sheet's), goals against the final score's; who was in goal is game.json's "goalies"
    ([{num, name}], from the game sheet: publish and `run_game.py scores` write it). The numbers are the team's in goal
    that game, whoever shared it. Each period's goals against are the goals on video, None for every period when one
    of the score's goals isn't on the video. A kill an intermission split counts once; a goal against is "on our
    penalty kill" inside a kill (2 s of grace). `hl` is highlights()'s list: each goal against names its place there,
    its clock ("5:29", as the note starts "2nd period, clock 5:29: ...") and the rest of the note. A goal into our
    empty net (the note says "empty net") is listed and marked, and is neither a goal against nor a shot faced in the
    numbers: no goalie was there to stop it. A shutout carries which of the team's season it is ("3rd")."""
    shots = game.get("shots") or {}
    Ps = [p for p in game["periods"] if p["label"] in shots]
    if not Ps:
        return None
    against = [(i, h) for i, h in enumerate(hl) if h["type"] == "goal" and h.get("team") == "against"]
    empty = lambda h: bool(re.search(r"empty[- ]net", h.get("note") or "", re.I))
    known = len(against) == final_score(game)["ga"]
    en = {p["label"]: sum(h["period"] == p["label"] and empty(h) for _, h in against) for p in Ps}
    ga = final_score(game)["ga"] - sum(en.values())
    per = [dict(label=p["label"], faced=int(shots[p["label"]][1]) - en[p["label"]],
                ga=sum(h["period"] == p["label"] and not empty(h) for _, h in against) if known else None) for p in Ps]
    kills = []   # [period label, start, end], one per penalty
    for k in game.get("penalty_kills", []):
        P = {p["label"]: p for p in game["periods"]}
        last = kills[-1] if kills else None
        if (last and last[0] != k["period"] and last[3] == k.get("player") and abs(last[2] - P[last[0]]["end"]) < 5
                and abs(k["start"] - P[k["period"]]["start"]) < 5):
            last[0], last[2] = k["period"], k["end"]   # the same penalty, carried over the intermission
            last[4].append((k["start"], k["end"]))
        else:
            kills.append([k["period"], k["start"], k["end"], k.get("player"), [(k["start"], k["end"])]])
    on_pk = lambda t: next((i for i, k in enumerate(kills) if any(a <= t <= b + 2 for a, b in k[4])), None)
    goals = []
    for i, h in against:
        m = re.match(r"\d\w\w period, clock (?:about )?(\d+:\d\d)(?:\.\d)?(?: \([^)]*\))?: (.*)", h.get("note") or "", re.S)
        text = m.group(2) if m else h.get("note") or ""
        goals.append(dict(hl=i, period=h["period"], clock=m.group(1) if m else None,
                          note=text[:1].upper() + text[1:], pk=on_pk(h["t"]) is not None, en=empty(h)))
    out = dict(goalies=game.get("goalies") or [], faced=sum(p["faced"] for p in per), ga=ga, per=per, goals=goals,
               kills=len(kills), kills_clean=len(kills) - len({on_pk(h["t"]) for _, h in against if not empty(h)} - {None}),
               shutout=None)
    out["def"] = (game.get("zones") or {}).get("defence")
    if final_score(game)["ga"] == 0 and out["faced"]:
        n = 0
        for f in glob.glob(f"{GAMES_DIR}/*/game.json"):
            g = json.load(open(f, encoding="utf-8"))
            n += g["date"] <= game["date"] and bool(g.get("shots")) and final_score(g)["ga"] == 0
        out["shutout"] = ORDINAL(n)
    return out


def page_data(gamedir):
    """GAMEDIR/game.json + shifts.csv -> (game, shifts, the data the page draws); publish prints its table from it."""
    game = json.load(open(f"{gamedir}/game.json"))
    A = pd.read_csv(f"{gamedir}/shifts.csv")
    periods = game["periods"]
    cut = periods[-1]["end"] if game.get("video_ends_early") else None
    hl = highlights(A, game)
    data = dict(periods=periods, players=player_rows(A, [p["label"] for p in periods], cut, game),
                highlights=hl, saves=saves(A, game), shot_map=shot_map(game), shot_map_for=shot_map_for(game), goal=in_goal(game, hl), opponent=opponent_name(game), team=TEAM,
                stoppages=game.get("stoppages", []),
                shifts=[dict(player=int(r.player), period=r.period, t0=float(r.t0), t1=float(r.t1)) for r in A.itertuples()],
                video=game["video"], fun=fun_stats(A, game), shots=game.get("shots"), ice=game.get("ice"))
    return game, A, data


def preview(game, title, data):
    """The head's description and link preview (og:) for a chat or a search engine: the page's title, one sentence and
    the poster of the team's first goal, else of the first clip. Nothing for an unlisted team, whose link isn't passed on."""
    if UNLISTED:
        return ""
    sh, hl = (data["shots"] or {}).values(), data["highlights"]
    clips = len(hl) + len(data["saves"])
    text = (f"Shots {sum(s[0] for s in sh)}–{sum(s[1] for s in sh)}, ice" if sh else "Ice") + " time and shifts for every skater" + (
        f", and {clips} clip{'s' if clips > 1 else ''}" if clips else "") + "."
    tags = [("name", "description", text), ("property", "og:title", title), ("property", "og:description", text)]
    pic = next((h for h in hl if h["type"] == "goal" and h["team"] == "for"), hl[0] if hl else None)
    if pic and SITE_URL:   # the picture's address has to be a full one
        tags.append(("property", "og:image", f"{SITE_URL.rstrip('/')}/games/{game['id']}/{pic['poster']}"))
    return "".join(f'\n<meta {k}="{n}" content="{escape(v)}">' for k, n, v in tags)


def build(gamedir, out):
    game, A, data = page_data(gamedir)
    html = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "report_template.html")).read()
    if not game["video"]:   # no public video yet: the header names it without a link
        html = html.replace('<a href="__VIDEO__" target="_blank" rel="noopener">wide-cut game video</a>', "wide-cut game video")
    sc = final_score(game)
    title = f"{game['title']} ({sc['gf']}–{sc['ga']})"
    for k, v in {"__TITLE__": title, "__FINAL__": scoreline(sc),
                 "__SCORENOTE__": "" if sc["official"] else " The score is the goals on video: the game sheet has no final score yet.",
                 "__EYEBROW__": game["eyebrow"], "__TEAM__": TEAM,
                 "__OPP__": opponent_name(game), "__VIDEO__": game["video"]}.items():
        html = html.replace(k, v)
    html = html.replace("__DATA__", json.dumps(data)).replace("</title>", "</title>" + NOINDEX + preview(game, title, data), 1)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "w").write(html)
    return game, A, data


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2])
    print("wrote", sys.argv[2])
