"""Tests for api/app.py: every endpoint of api/CONTRACT.md over a small made-up dataset in a store.FakeTable.

The items are built here with store's key builders, as the contract says the loader writes them (the loader's own code
is not used). The names are invented. No network, no AWS.
"""
import json
import os
import re
import subprocess
import sys

import pytest

API = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, API)
import app    # noqa: E402
import store  # noqa: E402

AX, BQ, OWL = "ax", "bq", "qhxkrtvz"
TEAMS = {   # slug: (name, short name, LADA team id, listed)
    AX: ("LADA Yaks", "Yaks", 101, True),
    BQ: ("LADA Badgers", "Badgers", 102, True),
    OWL: ("Marsh Herons", "MH", None, False),
}
A, B, C, D, E, F, G, H, J = "paaaaa", "pbbbbb", "pccccc", "pddddd", "peeeee", "pfffff", "pggggg", "phhhhh", "pjjjjj"
PEOPLE = {  # id: (surname, first name, listed, jerseys [(team, number, role, LADA player id)])
    A: ("Arrowood", "Max", True, [(AX, 12, "skater", 5012), (BQ, 12, "skater", 6012)]),   # on both listed teams
    B: ("Birchall", "Nils", True, [(AX, 7, "skater", 5007)]),
    C: ("Crane", None, True, [(AX, 30, "goalie", 5030)]),
    D: ("Dunmore", "Ole", True, [(BQ, 19, "skater", 6019), (BQ, 91, "skater", 6019)]),     # a second number
    E: ("Ellery", None, True, []),                                                        # a guest: wore #7 once
    F: ("Foxworth", "Ada", True, [(AX, 4, "sub", None)]),
    G: ("Gable", "Ivo", True, [(BQ, 22, "skater", 6022)]),
    H: ("", None, False, [(OWL, 9, "skater", None)]),                                     # the unlisted team's
    J: ("", None, False, [(OWL, 51, "goalie", None)]),
}


def goal(side, scorer=None, assists=(), on_ice=None):
    return {"type": "goal", "side": side, "scorer": scorer, "assists": list(assists), "player": None, "title": None,
            "on_ice": list(on_ice) if on_ice is not None else [p for p in [scorer, *assists] if p]}


def penalty(player=None):
    """Ours with our player in the box; the opponents' (side "theirs") without one."""
    return {"type": "penalty", "side": None if player else "theirs", "scorer": None, "assists": [], "player": player,
            "title": None, "on_ice": []}


def moment(title, on_ice=()):
    return {"type": "moment", "side": None, "scorer": None, "assists": [], "player": None, "title": title,
            "on_ice": list(on_ice)}


# (team, date, opponent code, opponent name, rink, goals for, against, sportninja id, has play data,
#  players [(id, number, toi, shifts, goals, assists, penalties, plus_minus, role)], highlights)
GAMES = [
    (AX, "2026-03-14", "RR", "Red Rockets", "Kent", 4, 2, 1001, True,
     [(A, 12, 1000, 10, 2, 1, 0, 2, "F"), (B, 7, 1100, 11, 1, 1, 0, 1, "F")],
     [goal("for", A, [B]), goal("for", B, [A]), goal("against", on_ice=[A, B]), goal("for", A),
      moment("Big save", [B])]),
    (AX, "2026-10-03", "RR", "Red Rockets", "Lynnwood", 1, 3, 1002, False,
     [(A, 12, 1200, 12, 1, 0, 0, -1, "D"), (E, 7, 900, 10, 0, 1, 1, -2, "F"), (F, 4, 1000, 11, 0, 0, 0, 0, "F")],
     [goal("against", on_ice=[A, F]), goal("for", A, [E]), penalty(E), goal("against", on_ice=[E, F]),
      goal("against", on_ice=[A, E, F])]),
    (AX, "2026-11-07", "BQ", "LADA Badgers", "Kent", 2, 2, 555, True,      # the same game as the next, from AX
     [(A, 12, 1300, 13, 1, 1, 0, 1, "D"), (B, 7, 1100, 12, 1, 0, 2, 1, "F"), (F, 4, 800, 9, 0, 1, 0, 0, "D")],
     [goal("for", B, [A]), penalty(), goal("against", on_ice=[A, F]), moment("Off the post", [B]), goal("for", A, [F]),
      goal("against", on_ice=[B, F]), penalty(B)]),
    (BQ, "2026-11-07", "AX", "LADA Yaks", "Kent", 2, 2, 555, True,
     [(D, 19, 1250, 12, 2, 0, 0, 0, "F"), (G, 22, 1000, 10, 0, 1, 0, 0, "D")],
     [goal("against", on_ice=[D, G]), goal("for", D, [G]), goal("for", D), goal("against", on_ice=[G])]),
    (BQ, "2026-11-21", "GG", "Green Geese", "Lynnwood", 5, 1, 1005, True,
     [(A, 12, 1400, 14, 2, 1, 0, 3, "F"), (D, 91, 1100, 11, 1, 2, 0, 2, "F"), (G, 22, 1000, 10, 1, 1, 1, 1, "D")],
     [goal("for", A, [D, G]), goal("for", D, [A]), moment("Breakaway", [A]), goal("against", on_ice=[G]),
      goal("for", A, [D]), goal("for", G), penalty(G)]),
    (OWL, "2026-11-28", "RR", "Red Rockets", "Kent", 3, 0, 1006, True,
     [(H, 9, 1500, 15, 9, 0, 0, 3, "F")],
     [goal("for", H), goal("for", H), penalty(H)]),
]
G1, G2, G3, G4, G5, G6 = (f"{g[1]}-vs-{g[2].lower()}" for g in GAMES)
LISTED_CLIPS = sum(len(g[10]) for g in GAMES if TEAMS[g[0]][3])


def g2(pk, *parts):
    """g2 keys. store has no builder for the g2 sort keys, only comments ("<date>#<slug>#<game>..."), so they are
    spelled here as the loader would."""
    return {"g2pk": pk, "g2sk": "#".join(parts)}


def lada_id(pid, team, number):
    return next((j[3] for j in PEOPLE[pid][3] if j[0] == team and j[1] == number), None)


def team_items():
    out = []
    for slug, (name, short, lada_team, listed) in TEAMS.items():
        games = [g for g in GAMES if g[0] == slug]
        results = ["W" if g[5] > g[6] else "L" if g[5] < g[6] else "T" for g in games]
        out.append({**store.team_key(slug), "kind": "team", "team": slug, "name": name, "short_name": short,
                    "lada_team_id": lada_team, "listed": listed, "games": len(games),
                    "record": {"w": results.count("W"), "l": results.count("L"), "t": results.count("T")},
                    "updated": max((g[1] for g in games), default=None)})
    return out


def person_items():
    return [{**store.person_key(pid), "kind": "person", "id": pid, "name": name, "first_name": first, "listed": listed,
             "jerseys": [{"team": t, "number": n, "role": r, "lada_player_id": lid} for t, n, r, lid in jerseys]}
            for pid, (name, first, listed, jerseys) in PEOPLE.items()]


def game_items(team, date, code, opp_name, rink, gf, ga, sportninja_id, has_play, players, highlights):
    """Every item of one game: the game, its player-games and shifts, its highlights and their person clips."""
    listed = TEAMS[team][3]
    gid, season = f"{date}-vs-{code.lower()}", store.season_of(date)
    result = "W" if gf > ga else "L" if gf < ga else "T"
    opponent = {"code": code, "name": opp_name}
    url = f"https://example.test/{team}/games/{gid}/"
    numbers = {p[0]: p[1] for p in players}

    def ref(pid):
        return {"id": pid, "number": numbers.get(pid), "name": PEOPLE[pid][0]} if pid else None

    game = {**store.game_key(team, gid), "kind": "game", "team": team, "id": gid, "date": date, "season": season,
            "title": f"{TEAMS[team][0]} vs {opp_name}", "subtitle": f"{date} · 7:50 PM · {rink}", "time": "7:50 PM",
            "rink": rink, "opponent": opponent, "lada_game_id": None, "sportninja_id": sportninja_id,
            "goals_on_video": {"for": gf, "against": ga},
            "score": {"for": gf, "against": ga, "result": result, "official": True, "source": "sheet"},
            "shots": {"for": 30, "against": 25, "periods": [{"label": "P1", "for": 10, "against": 8}]},
            "periods": [{"label": "P1", "start": 5, "end": 1100, "length": 1095}],
            "penalty_kills": [{"period": "P1", "start": 400, "end": 520, "player": ref(players[0][0])}],
            "stoppages": [[10, 30], [100, 140.5]], "video_url": "https://example.test/v", "video_ends_early": False,
            "page_url": url, "feed_url": f"https://example.test/{team}/api/games/{gid}.json",
            "highlights": len(highlights)}
    if listed:
        game.update(g2(store.GAMES_BY_DATE, date, team, gid))
    items = [game]
    for pid, number, toi, shifts, goals, assists, pens, pm, role in players:
        pg = {**store.player_game_key(team, gid, pid), "kind": "player_game",
              "g1pk": store.person_pk(pid), "g1sk": store.person_games_sk(date, team, gid),
              "person": pid, "team": team, "game": gid, "date": date, "season": season, "opponent": opponent,
              "rink": rink, "result": result, "number": number, "name": PEOPLE[pid][0], "sub": not PEOPLE[pid][3],
              "lada_player_id": lada_id(pid, team, number), "shifts": shifts, "toi": toi,
              "play": round(toi * 0.7) if has_play else None, "avg_shift": round(toi / shifts, 1),
              "median_shift": toi // shifts, "longest_shift": 200, "shortest_shift": 30.5, "plus_minus": pm,
              "role": role, "role_share": 0.8 if role == "D" else 0.2,
              "periods": [{"label": "P1", "shifts": shifts, "toi": toi, "avg_shift": round(toi / shifts, 1)}],
              "goals": goals, "assists": assists, "penalties": pens, "positioning": None}
        if listed:
            pg.update(g2(store.season_pk(season), date, team, gid, pid))
        items += [pg, {**store.shifts_key(team, gid, pid), "kind": "shifts", "person": pid, "number": number,
                       "shifts": [{"period": "P1", "start": 90 * k, "end": 90 * k + 60, "duration": 60, "play": 41.5,
                                   "start_in_period": 90 * k} for k in range(shifts)]}]
    for n, h in enumerate(highlights, 1):
        hl = {**store.highlight_key(team, gid, n), "kind": "highlight", "id": f"{team}/{gid}/{n:02d}", "team": team,
              "game": gid, "date": date, "season": season, "opponent": opponent, "n": n, "type": h["type"],
              "side": h["side"], "title": h["title"], "t": 100.25 * n, "period": "P1", "t_in_period": 95.25 * n,
              "clip_url": f"{url}clips/{n}.mp4", "poster_url": f"{url}clips/{n}.jpg", "note": f"clip {n} of {gid}",
              "scorer": ref(h["scorer"]), "assists": [ref(p) for p in h["assists"]], "player": ref(h["player"]),
              "on_ice": [ref(p) for p in h["on_ice"]]}
        if listed:
            hl.update(g2(store.CLIPS_BY_DATE, date, team, gid, f"{n:02d}"))
        items.append(hl)
        parts = {}
        for pid, part in ([(h["scorer"], "scored")] + [(p, "assisted") for p in h["assists"]]
                          + [(h["player"], "penalised")] + [(p, "on_ice") for p in h["on_ice"]]):
            if pid:
                parts.setdefault(pid, []).append(part)
        for pid, ps in parts.items():
            items.append({**store.person_clip_key(pid, date, team, gid, n), "kind": "person_clip", "parts": ps,
                          **{k: hl[k] for k in ("id", "team", "game", "date", "opponent", "type", "side", "title",
                                                "period", "t_in_period", "clip_url", "poster_url", "note")}})
    return items


def make_table(games=GAMES):
    t = store.FakeTable()
    t.put_many(team_items() + person_items() + [i for g in games for i in game_items(*g)])
    return t


@pytest.fixture(scope="module")
def table():
    return make_table()


def no_keys(value, where="body"):
    """No item attribute that is a key (or kind) anywhere in an answer."""
    if isinstance(value, dict):
        bad = set(value) & set(app.KEY_ATTRS)
        assert not bad, f"{where} has {bad}"
        for k, v in value.items():
            no_keys(v, f"{where}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            no_keys(v, f"{where}[{i}]")


def get(table, path, query=None):
    status, body = app.route(table, path, query or {})
    assert status == 200, body
    no_keys(body)
    return body


def ids(rows, field="id"):
    return [r[field] for r in rows]


# ---- teams ------------------------------------------------------------------------------------------------------
def test_teams_lists_the_listed_teams_by_name(table):
    teams = get(table, "/teams")["teams"]
    assert ids(teams, "team") == [BQ, AX]                     # Badgers before Yaks; the herons are unlisted
    assert teams[1] == {"team": AX, "name": "LADA Yaks", "short_name": "Yaks", "lada_team_id": 101, "listed": True,
                        "games": 3, "record": {"w": 1, "l": 1, "t": 1}, "updated": "2026-11-07"}


def test_team_roster_skaters_goalies_subs_each_by_number(table):
    body = get(table, "/teams/ax")
    assert body["team"]["name"] == "LADA Yaks"
    assert [(r["id"], r["number"], r["role"]) for r in body["roster"]] == [
        (B, 7, "skater"), (A, 12, "skater"), (C, 30, "goalie"), (F, 4, "sub")]   # Ellery has no jersey
    assert body["roster"][1] == {"id": A, "name": "Arrowood", "first_name": "Max", "number": 12, "role": "skater",
                                 "lada_player_id": 5012}
    bq = get(table, "/teams/bq")["roster"]
    assert [(r["id"], r["number"], r["lada_player_id"]) for r in bq] == [(A, 12, 6012), (D, 19, 6019), (G, 22, 6022)]


def test_team_games_newest_first_as_summaries(table):
    games = get(table, "/teams/ax/games")["games"]
    assert ids(games) == [G3, G2, G1]
    for g in games:
        assert not {"periods", "penalty_kills", "stoppages"} & set(g)
        assert {"score", "opponent", "shots", "highlights", "feed_url", "sportninja_id", "season"} <= set(g)
    assert games[0]["highlights"] == 7 and games[0]["season"] == "2026-27" and games[2]["season"] == "2025-26"


@pytest.mark.parametrize("query, expected", [
    ({"opponent": "rr"}, [G2, G1]),
    ({"opponent": "BQ"}, [G3]),
    ({"rink": "KENT"}, [G3, G1]),
    ({"from": "2026-10-03"}, [G3, G2]),
    ({"to": "2026-10-03"}, [G2, G1]),
    ({"from": "2026-10-03", "to": "2026-10-03"}, [G2]),
    ({"result": "L"}, [G2]),
    ({"result": "T"}, [G3]),
    ({"result": "W", "rink": "Kent"}, [G1]),
    ({"opponent": "ZZ"}, []),
    ({"color": "red"}, [G3, G2, G1]),                         # unknown parameters are ignored
])
def test_team_games_filters(table, query, expected):
    assert ids(get(table, "/teams/ax/games", query)["games"]) == expected


# ---- one game ---------------------------------------------------------------------------------------------------
def test_game_players_by_toi_highlights_in_game_order(table):
    body = get(table, f"/games/ax/{G3}")
    assert body["game"]["id"] == G3 and body["game"]["sportninja_id"] == 555
    assert {"periods", "penalty_kills", "stoppages"} <= set(body["game"])
    assert [(p["person"], p["toi"]) for p in body["players"]] == [(A, 1300), (B, 1100), (F, 800)]
    assert [h["n"] for h in body["highlights"]] == [1, 2, 3, 4, 5, 6, 7]
    assert [(h["type"], h["side"]) for h in body["highlights"]][:4] == [
        ("goal", "for"), ("penalty", "theirs"), ("goal", "against"), ("moment", None)]
    assert body["highlights"][0]["scorer"] == {"id": B, "number": 7, "name": "Birchall"}
    assert body["highlights"][0]["assists"] == [{"id": A, "number": 12, "name": "Arrowood"}]
    assert body["highlights"][6]["player"] == {"id": B, "number": 7, "name": "Birchall"}
    assert "shifts" not in body


def test_game_include_shifts(table):
    body = get(table, f"/games/bq/{G5}", {"include": "shifts"})
    assert list(body["shifts"]) == [A, D, G]                  # in the players' order
    assert [len(body["shifts"][p]) for p in (A, D, G)] == [14, 11, 10]
    assert body["shifts"][A][0] == {"period": "P1", "start": 0, "end": 60, "duration": 60, "play": 41.5,
                                    "start_in_period": 0}


def test_game_between_two_lada_teams_is_two_games(table):
    ax, bq = get(table, f"/games/ax/{G3}")["game"], get(table, f"/games/bq/{G4}")["game"]
    assert ax["sportninja_id"] == bq["sportninja_id"] == 555
    assert (ax["opponent"]["code"], bq["opponent"]["code"]) == ("BQ", "AX")


# ---- players ----------------------------------------------------------------------------------------------------
def test_players_lists_listed_persons_by_name(table):
    players = get(table, "/players")["players"]
    assert ids(players) == [A, B, C, D, E, F, G]              # no nameless persons of the unlisted team
    assert all(set(p) == {"id", "name", "first_name", "jerseys"} for p in players)
    assert [j["team"] for j in players[0]["jerseys"]] == [AX, BQ]
    assert players[4] == {"id": E, "name": "Ellery", "first_name": None, "jerseys": []}


@pytest.mark.parametrize("q, expected", [
    ("ar", [A]), ("ARRO", [A]),             # start of the surname, without case
    ("ma", [A]), ("o", [D]),                # start of the first name
    ("12", [A]), ("91", [D]), ("4", [F]),   # a jersey number exactly, a second number too
    ("9", []), ("1", []),                   # not part of a number; #9 is the unlisted team's
    ("rrow", []), ("zz", []),
])
def test_players_q(table, q, expected):
    assert ids(get(table, "/players", {"q": q})["players"]) == expected


def test_player_totals_teams_recent_for_the_latest_season(table):
    body = get(table, f"/players/{A}")
    assert body["player"] == {"id": A, "name": "Arrowood", "first_name": "Max", "listed": True, "jerseys": [
        {"team": AX, "number": 12, "role": "skater", "lada_player_id": 5012},
        {"team": BQ, "number": 12, "role": "skater", "lada_player_id": 6012}]}
    assert body["season"] == "2026-27"
    assert body["totals"] == {"games": 3, "shifts": 39, "toi": 3900, "play": 910 + 980,   # G2 has no play data
                              "toi_per_game": 1300.0, "avg_shift": 100.0, "plus_minus": 3, "goals": 4, "assists": 2,
                              "points": 6, "penalties": 0, "role": "D", "role_games": {"D": 2, "F": 1}}
    assert [t["team"] for t in body["teams"]] == [BQ, AX]     # the latest played first
    bq, ax = body["teams"]
    assert (bq["games"], bq["goals"], bq["toi"], bq["role"]) == (1, 2, 1400, "F")
    assert (ax["games"], ax["goals"], ax["toi"], ax["role"], ax["role_games"]) == (2, 2, 2500, "D", {"D": 2, "F": 0})
    for field in ("games", "shifts", "toi", "play", "plus_minus", "goals", "assists", "points", "penalties"):
        assert bq[field] + ax[field] == body["totals"][field]
    assert [(g["team"], g["game"]) for g in body["recent"]] == [(BQ, G5), (AX, G3), (AX, G2)]


def test_player_other_seasons_and_none(table):
    old = get(table, f"/players/{A}", {"season": "2025-26"})
    assert old["season"] == "2025-26"
    assert (old["totals"]["games"], old["totals"]["goals"], old["totals"]["points"], old["totals"]["role"]) == (
        1, 2, 3, "F")
    assert [t["team"] for t in old["teams"]] == [AX] and ids(old["recent"], "game") == [G1]
    none = get(table, f"/players/{A}", {"season": "2024-25"})
    assert none["totals"] == {"games": 0, "shifts": 0, "toi": 0, "play": None, "toi_per_game": None,
                              "avg_shift": None, "plus_minus": 0, "goals": 0, "assists": 0, "points": 0,
                              "penalties": 0, "role": None, "role_games": {"D": 0, "F": 0}}
    assert none["teams"] == [] and none["recent"] == []


def test_player_role_tie_and_play_without_data(table):
    fox = get(table, f"/players/{F}")["totals"]               # one game as F, one as D
    assert (fox["role"], fox["role_games"]) == (None, {"D": 1, "F": 1})
    ellery = get(table, f"/players/{E}")["totals"]            # his one game has no play data
    assert (ellery["games"], ellery["play"], ellery["avg_shift"]) == (1, None, 90.0)


def test_player_recent_is_the_last_five():
    games = [(AX, f"2026-10-{d:02d}", "RR", "Red Rockets", "Kent", 1, 0, None, True,
              [(B, 7, 600 + d, 6, 0, 0, 0, 0, "F")], []) for d in range(1, 9)]
    body = get(make_table(games), f"/players/{B}")
    assert body["totals"]["games"] == 8
    assert [g["date"] for g in body["recent"]] == [f"2026-10-{d:02d}" for d in (8, 7, 6, 5, 4)]


def test_player_games(table):
    rows = get(table, f"/players/{A}/games")["games"]
    assert [(g["team"], g["game"]) for g in rows] == [(BQ, G5), (AX, G3), (AX, G2), (AX, G1)]
    assert rows[0]["number"] == 12 and rows[0]["lada_player_id"] == 6012 and rows[0]["result"] == "W"


@pytest.mark.parametrize("query, expected", [
    ({"team": AX}, [G3, G2, G1]),
    ({"team": BQ}, [G5]),
    ({"season": "2025-26"}, [G1]),
    ({"season": "2026-27", "team": AX}, [G3, G2]),
    ({"from": "2026-11-01"}, [G5, G3]),
    ({"to": "2026-10-03"}, [G2, G1]),
    ({"from": "2026-10-03", "to": "2026-11-07"}, [G3, G2]),
])
def test_player_games_filters(table, query, expected):
    assert ids(get(table, f"/players/{A}/games", query)["games"], "game") == expected


def test_player_games_guest_and_second_number(table):
    assert [(g["game"], g["number"], g["sub"]) for g in get(table, f"/players/{E}/games")["games"]] == [(G2, 7, True)]
    assert [(g["game"], g["number"]) for g in get(table, f"/players/{D}/games")["games"]] == [(G5, 91), (G4, 19)]


def test_player_clips_newest_first(table):
    clips = get(table, f"/players/{A}/clips")["clips"]
    assert len(clips) == 14
    assert ids(clips)[:3] == [f"bq/{G5}/05", f"bq/{G5}/03", f"bq/{G5}/02"]
    assert ids(clips)[-1] == f"ax/{G1}/01"
    assert clips[0]["parts"] == ["scored", "on_ice"] and clips[0]["type"] == "goal" and clips[0]["side"] == "for"
    assert "scorer" not in clips[0] and "on_ice" not in clips[0]


@pytest.mark.parametrize("pid, query, expected", [
    (A, {"part": "scored"}, [f"bq/{G5}/05", f"bq/{G5}/01", f"ax/{G3}/05", f"ax/{G2}/02", f"ax/{G1}/04",
                             f"ax/{G1}/01"]),
    (A, {"part": "assisted"}, [f"bq/{G5}/02", f"ax/{G3}/01", f"ax/{G1}/02"]),
    (A, {"type": "moment"}, [f"bq/{G5}/03"]),
    (A, {"team": BQ}, [f"bq/{G5}/05", f"bq/{G5}/03", f"bq/{G5}/02", f"bq/{G5}/01"]),
    (A, {"limit": "2"}, [f"bq/{G5}/05", f"bq/{G5}/03"]),
    (A, {"part": "scored", "team": AX, "limit": "1"}, [f"ax/{G3}/05"]),
    (E, {"part": "penalised"}, [f"ax/{G2}/03"]),
    (E, {"type": "penalty"}, [f"ax/{G2}/03"]),
    (B, {"part": "on_ice", "type": "moment"}, [f"ax/{G3}/04", f"ax/{G1}/05"]),
])
def test_player_clips_filters(table, pid, query, expected):
    assert ids(get(table, f"/players/{pid}/clips", query)["clips"]) == expected


def test_player_clips_default_limit_is_100():
    games = [(AX, "2026-10-10", "RR", "Red Rockets", "Kent", 120, 0, None, True, [(B, 7, 600, 6, 0, 0, 0, 0, "F")],
              [goal("for", B)] * 99),
             (AX, "2026-10-17", "RR", "Red Rockets", "Kent", 3, 0, None, True, [(B, 7, 600, 6, 0, 0, 0, 0, "F")],
              [goal("for", B)] * 3)]
    clips = get(make_table(games), f"/players/{B}/clips")["clips"]
    assert len(clips) == 100
    assert (clips[0]["id"], clips[-1]["id"]) == ("ax/2026-10-17-vs-rr/03", "ax/2026-10-10-vs-rr/03")


# ---- clips ------------------------------------------------------------------------------------------------------
def clip_order(h):
    return h["date"], h["team"], h["game"], h["n"]


def test_clips_newest_first_listed_only(table):
    body = get(table, "/clips")
    assert body["next"] is None and len(body["clips"]) == LISTED_CLIPS == 28
    assert body["clips"] == sorted(body["clips"], key=clip_order, reverse=True)
    assert body["clips"][0]["id"] == f"bq/{G5}/07"
    assert OWL not in {h["team"] for h in body["clips"]}
    assert get(table, "/clips", {"team": OWL}) == {"clips": [], "next": None}


def test_clips_next_is_the_last_ones_sort_key(table):
    body = get(table, "/clips", {"limit": "1"})
    assert ids(body["clips"]) == [f"bq/{G5}/07"] and body["next"] == f"2026-11-21#{BQ}#{G5}#07"
    after = get(table, "/clips", {"limit": "2", "before": body["next"]})
    assert ids(after["clips"]) == [f"bq/{G5}/06", f"bq/{G5}/05"]


@pytest.mark.parametrize("query, size", [({}, 5), ({}, 28), ({}, 27), ({"type": "goal"}, 4), ({"team": AX}, 3),
                                         ({"side": "against"}, 2)])
def test_clips_cursor_walk(table, query, size):
    everything = get(table, "/clips", {**query, "limit": "200"})["clips"]
    seen, before, pages = [], None, 0
    while True:
        body = get(table, "/clips", {**query, "limit": str(size), **({"before": before} if before else {})})
        assert len(body["clips"]) <= size
        seen += body["clips"]
        pages += 1
        before = body["next"]
        if before is None:
            break
        assert len(body["clips"]) == size
    assert ids(seen) == ids(everything) and len(set(ids(seen))) == len(seen)
    assert pages == max(1, -(-len(everything) // size))


@pytest.mark.parametrize("query, expected", [
    ({"team": BQ}, 11),
    ({"type": "goal"}, 21),
    ({"type": "penalty"}, 4),
    ({"type": "moment"}, 3),
    ({"side": "for"}, 12),
    ({"side": "against"}, 9),
    ({"side": "theirs"}, 1),
    ({"type": "penalty", "team": AX}, 3),
    ({"limit": "500"}, 28),                                   # more than 200 counts as 200
])
def test_clips_filters(table, query, expected):
    body = get(table, "/clips", query)
    assert len(body["clips"]) == expected and body["next"] is None
    for h in body["clips"]:
        assert all(h[k] == v for k, v in query.items() if k != "limit")


def test_clips_limit_at_most_200():
    games = [(AX, "2026-10-10", "RR", "Red Rockets", "Kent", 250, 0, None, True, [(B, 7, 600, 6, 0, 0, 0, 0, "F")],
              [goal("for", B)] * 99),
             (AX, "2026-10-17", "RR", "Red Rockets", "Kent", 250, 0, None, True, [(B, 7, 600, 6, 0, 0, 0, 0, "F")],
              [goal("for", B)] * 99),
             (AX, "2026-10-24", "RR", "Red Rockets", "Kent", 250, 0, None, True, [(B, 7, 600, 6, 0, 0, 0, 0, "F")],
              [goal("for", B)] * 50)]
    t = make_table(games)
    assert len(get(t, "/clips")["clips"]) == 50
    big = get(t, "/clips", {"limit": "1000"})
    assert len(big["clips"]) == 200 and big["next"] == "2026-10-10#ax#2026-10-10-vs-rr#49"   # 50 + 99 + 51
    assert len(get(t, "/clips", {"limit": "1000", "before": big["next"]})["clips"]) == 48


# ---- leaderboards -----------------------------------------------------------------------------------------------
def board(table, **query):
    return get(table, "/leaderboards", {k: str(v) for k, v in query.items()})


def ranked(body):
    return [(r["rank"], r["player"]["id"], r["value"]) for r in body["rows"]]


def test_leaderboard_sums_ranks_ties_by_name(table):
    body = board(table, stat="goals")
    assert (body["stat"], body["season"]) == ("goals", "2026-27")   # the latest season by default
    assert ranked(body) == [(1, A, 4), (2, D, 3), (3, B, 1), (3, G, 1), (5, E, 0), (5, F, 0)]
    assert body["rows"][0] == {"rank": 1, "player": {"id": A, "name": "Arrowood", "first_name": "Max", "numbers": [12],
                                                     "teams": [AX, BQ]}, "value": 4, "games": 3}   # one row, two teams
    assert body["rows"][1]["player"]["numbers"] == [19, 91]
    assert body["rows"][4]["player"] == {"id": E, "name": "Ellery", "first_name": None, "numbers": [7], "teams": [AX]}


@pytest.mark.parametrize("stat, expected", [
    ("assists", [(1, A, 2), (1, D, 2), (1, G, 2), (4, E, 1), (4, F, 1), (6, B, 0)]),   # a three-way tie, by name
    ("points", [(1, A, 6), (2, D, 5), (3, G, 3), (4, B, 1), (4, E, 1), (4, F, 1)]),
    ("penalties", [(1, B, 2), (2, E, 1), (2, G, 1), (4, A, 0), (4, D, 0), (4, F, 0)]),
    ("plus_minus", [(1, A, 3), (2, D, 2), (3, B, 1), (3, G, 1), (5, F, 0), (6, E, -2)]),
    ("games", [(1, A, 3), (2, D, 2), (2, F, 2), (2, G, 2), (5, B, 1), (5, E, 1)]),
    ("shifts", [(1, A, 39), (2, D, 23), (3, F, 20), (3, G, 20), (5, B, 12), (6, E, 10)]),
    ("toi", [(1, A, 3900), (2, D, 2350), (3, G, 2000), (4, F, 1800), (5, B, 1100), (6, E, 900)]),
    ("avg_shift", [(1, A, 100.0)]),                           # only 3+ games by default
    ("toi_per_game", [(1, A, 1300.0)]),
])
def test_leaderboard_each_stat(table, stat, expected):
    assert ranked(board(table, stat=stat)) == expected


def test_leaderboard_min_games_on_the_averaged_stats(table):
    assert ranked(board(table, stat="avg_shift", min_games=2)) == [(1, D, 102.2), (2, A, 100.0), (2, G, 100.0),
                                                                   (4, F, 90.0)]
    assert ranked(board(table, stat="avg_shift", min_games=1)) == [(1, D, 102.2), (2, A, 100.0), (2, G, 100.0),
                                                                   (4, B, 91.7), (5, E, 90.0), (5, F, 90.0)]
    assert ranked(board(table, stat="toi_per_game", min_games=2)) == [(1, A, 1300.0), (2, D, 1175.0), (3, G, 1000.0),
                                                                      (4, F, 900.0)]
    assert ranked(board(table, stat="goals", min_games=3)) == [(1, A, 4)]
    assert ranked(board(table, stat="goals", min_games=4)) == []


@pytest.mark.parametrize("query, expected", [
    ({"team": AX}, [(1, A, 2), (2, B, 1), (3, E, 0), (3, F, 0)]),
    ({"team": BQ}, [(1, D, 3), (2, A, 2), (3, G, 1)]),
    ({"role": "D"}, [(1, A, 2), (2, G, 1), (3, F, 0)]),
    ({"role": "F"}, [(1, D, 3), (2, A, 2), (3, B, 1), (4, E, 0), (4, F, 0)]),
    ({"from": "2026-11-01"}, [(1, A, 3), (1, D, 3), (3, B, 1), (3, G, 1), (5, F, 0)]),
    ({"to": "2026-11-07"}, [(1, A, 2), (1, D, 2), (3, B, 1), (4, E, 0), (4, F, 0), (4, G, 0)]),
    ({"from": "2026-11-07", "to": "2026-11-07"}, [(1, D, 2), (2, A, 1), (2, B, 1), (4, F, 0), (4, G, 0)]),
    ({"opponent": "rr"}, [(1, A, 1), (2, E, 0), (2, F, 0)]),
    ({"rink": "LYNNWOOD"}, [(1, A, 3), (2, D, 1), (2, G, 1), (4, E, 0), (4, F, 0)]),
    ({"season": "2025-26"}, [(1, A, 2), (2, B, 1)]),
    ({"season": "2024-25"}, []),
    ({"limit": 2}, [(1, A, 4), (2, D, 3)]),
    ({"limit": 3}, [(1, A, 4), (2, D, 3), (3, B, 1)]),
    ({"team": OWL}, []),                                      # the unlisted team is in no leaderboard
])
def test_leaderboard_filters(table, query, expected):
    body = board(table, stat="goals", **query)
    assert ranked(body) == expected
    if "season" in query:
        assert body["season"] == query["season"]


def test_leaderboard_team_given_counts_that_teams_games_only(table):
    ax = board(table, stat="games", team=AX)["rows"]
    assert ax[0]["player"] == {"id": A, "name": "Arrowood", "first_name": "Max", "numbers": [12], "teams": [AX]}
    assert ax[0]["games"] == 2
    rink = board(table, stat="goals", rink="lynnwood")["rows"][0]
    assert (rink["player"]["teams"], rink["games"]) == ([AX, BQ], 2)


def test_leaderboard_without_any_game():
    t = store.FakeTable()
    t.put_many(team_items() + person_items())
    assert board(t, stat="goals") == {"stat": "goals", "season": None, "rows": []}


# ---- opponents --------------------------------------------------------------------------------------------------
def test_opponent(table):
    body = get(table, "/opponents/RR", {"team": AX})
    assert body["team"]["team"] == AX and body["opponent"] == {"code": "RR", "name": "Red Rockets"}
    assert body["record"] == {"w": 1, "l": 1, "t": 0} and body["goals"] == {"for": 5, "against": 5}
    assert ids(body["games"]) == [G2, G1] and not {"periods", "penalty_kills", "stoppages"} & set(body["games"][0])
    assert ids(body["clips"]) == [f"ax/{G2}/05", f"ax/{G2}/04", f"ax/{G2}/02", f"ax/{G2}/01",
                                  f"ax/{G1}/04", f"ax/{G1}/03", f"ax/{G1}/02", f"ax/{G1}/01"]
    assert {h["type"] for h in body["clips"]} == {"goal"}
    assert get(table, "/opponents/rr", {"team": AX}) == body                     # the code without case


def test_opponent_another_lada_team(table):
    body = get(table, "/opponents/BQ", {"team": AX})
    assert body["record"] == {"w": 0, "l": 0, "t": 1} and body["goals"] == {"for": 2, "against": 2}
    assert ids(body["clips"]) == [f"ax/{G3}/06", f"ax/{G3}/05", f"ax/{G3}/03", f"ax/{G3}/01"]


# ---- search -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("q, players, teams, games", [
    ("ar", [A], [], []),
    ("12", [A], [], []),
    ("rr", [], [], [G2, G1]),                                 # opponent code; not the unlisted team's game
    ("RR", [], [], [G2, G1]),
    ("2026-11", [], [], [G5, G4, G3]),                        # date start, newest first
    ("2026-03-14", [], [], [G1]),
    ("badg", [], [BQ], [G3]),                                 # team name; opponent name
    ("ax", [], [AX], [G4]),                                   # team slug; opponent code
    ("yaks", [], [AX], [G4]),
    ("lada", [], [BQ, AX], [G4, G3]),
    ("geese", [], [], [G5]),
    ("herons", [], [], []), ("MH", [], [], []), (OWL, [], [], []),   # the unlisted team is in no search
    ("zzz", [], [], []),
])
def test_search(table, q, players, teams, games):
    body = get(table, "/search", {"q": q})
    assert (ids(body["players"]), ids(body["teams"], "team"), ids(body["games"])) == (players, teams, games)
    assert all(set(p) == {"id", "name", "first_name", "jerseys"} for p in body["players"])
    assert all("stoppages" not in g for g in body["games"])


def test_search_at_most_20_of_each():
    many = [(AX, f"2026-10-{d:02d}", "ZE", "Zebras", "Kent", 1, 0, None, True, [(B, 7, 600, 6, 0, 0, 0, 0, "F")], [])
            for d in range(1, 26)]
    t = make_table(many)
    t.put_many([{**store.person_key(f"pz{k:04d}"), "kind": "person", "id": f"pz{k:04d}", "name": f"Zeller{k:02d}",
                 "first_name": None, "listed": True, "jerseys": []} for k in range(25)])
    body = get(t, "/search", {"q": "ze"})
    assert len(body["players"]) == 20 and ids(body["players"])[0] == "pz0000"
    assert len(body["games"]) == 20 and body["games"][0]["date"] == "2026-10-25"


# ---- the unlisted team ------------------------------------------------------------------------------------------
def test_unlisted_team_answers_by_its_slug(table):
    body = get(table, f"/teams/{OWL}")
    assert body["team"]["listed"] is False
    assert [(r["id"], r["name"], r["number"], r["role"]) for r in body["roster"]] == [(H, "", 9, "skater"),
                                                                                      (J, "", 51, "goalie")]
    assert ids(get(table, f"/teams/{OWL}/games")["games"]) == [G6]
    game = get(table, f"/games/{OWL}/{G6}")
    assert ids(game["players"], "person") == [H] and len(game["highlights"]) == 3
    opp = get(table, "/opponents/RR", {"team": OWL})
    assert opp["record"] == {"w": 1, "l": 0, "t": 0} and ids(opp["games"]) == [G6]


def test_unlisted_persons_answer_by_id(table):
    body = get(table, f"/players/{H}")
    assert body["player"]["name"] == "" and body["season"] == "2026-27" and body["totals"]["goals"] == 9
    assert ids(get(table, f"/players/{H}/games")["games"], "game") == [G6]
    assert [c["parts"] for c in get(table, f"/players/{H}/clips")["clips"]] == [
        ["penalised"], ["scored", "on_ice"], ["scored", "on_ice"]]


def test_unlisted_team_is_in_no_list(table):
    everything = json.dumps([get(table, "/teams"), get(table, "/players"), get(table, "/clips", {"limit": "200"}),
                             *(board(table, stat=s, min_games=1) for s in app.STATS),
                             get(table, "/search", {"q": "rr"}), get(table, "/search", {"q": "2026"})])
    assert OWL not in everything and H not in everything and J not in everything and "Marsh" not in everything


# ---- errors -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("path, query, param", [
    ("/teams/ax/games", {"result": "X"}, "result"),
    ("/teams/ax/games", {"result": "w"}, "result"),
    ("/teams/ax/games", {"from": "2026-1-01"}, "from"),
    ("/teams/ax/games", {"from": "2026-02-30"}, "from"),
    ("/teams/ax/games", {"to": "yesterday"}, "to"),
    (f"/games/ax/{G3}", {"include": "ice"}, "include"),
    (f"/games/ax/{G3}", {"include": "shifts,ice"}, "include"),
    (f"/players/{A}", {"season": "2026"}, "season"),
    (f"/players/{A}", {"season": "2026-28"}, "season"),
    (f"/players/{A}/games", {"from": "20261101"}, "from"),
    (f"/players/{A}/games", {"to": "2026-11-31"}, "to"),
    (f"/players/{A}/games", {"season": "26-27"}, "season"),
    (f"/players/{A}/clips", {"part": "saved"}, "part"),
    (f"/players/{A}/clips", {"type": "fight"}, "type"),
    (f"/players/{A}/clips", {"limit": "0"}, "limit"),
    (f"/players/{A}/clips", {"limit": "ten"}, "limit"),
    ("/clips", {"type": "goals"}, "type"),
    ("/clips", {"side": "ours"}, "side"),
    ("/clips", {"limit": "-5"}, "limit"),
    ("/clips", {"before": "zzz"}, "before"),
    ("/leaderboards", {}, "stat"),
    ("/leaderboards", {"stat": "saves"}, "stat"),
    ("/leaderboards", {"stat": "goals", "role": "G"}, "role"),
    ("/leaderboards", {"stat": "goals", "min_games": "0"}, "min_games"),
    ("/leaderboards", {"stat": "goals", "min_games": "two"}, "min_games"),
    ("/leaderboards", {"stat": "goals", "limit": "1.5"}, "limit"),
    ("/leaderboards", {"stat": "goals", "from": "2026-11"}, "from"),
    ("/leaderboards", {"stat": "goals", "to": "2026/11/07"}, "to"),
    ("/leaderboards", {"stat": "goals", "season": "latest"}, "season"),
    ("/opponents/RR", {}, "team"),
    ("/search", {}, "q"),
    ("/search", {"q": "a"}, "q"),
    ("/search", {"q": "  a "}, "q"),
])
def test_bad_request_names_the_parameter(table, path, query, param):
    status, body = app.route(table, path, query)
    assert status == 400 and body["error"]["code"] == "bad_request", body
    assert body["error"]["message"].startswith(f"{param}:")


@pytest.mark.parametrize("path, query", [
    ("/teams/zz", {}), ("/teams/zz/games", {}), ("/games/ax/2026-01-01-vs-zz", {}), (f"/games/bq/{G3}", {}),
    ("/games/zz/x", {}), ("/players/pzzzzz", {}), ("/players/pzzzzz/games", {}), ("/players/pzzzzz/clips", {}),
    ("/opponents/ZZ", {"team": AX}), ("/opponents/RR", {"team": "zz"}), ("/opponents/GG", {"team": AX}),
    ("/", {}), ("/nope", {}), ("/teams/ax/roster", {}), ("/games/ax", {}), ("/games//x", {}),
    ("/api/v2/teams", {}), ("/api/v1x/teams", {}),
])
def test_not_found(table, path, query):
    status, body = app.route(table, path, query)
    assert status == 404 and body["error"]["code"] == "not_found" and body["error"]["message"], body


# ---- Lambda -----------------------------------------------------------------------------------------------------
def event(path, method="GET", query=None):
    return {"version": "2.0", "routeKey": "$default", "rawPath": path, "queryStringParameters": query,
            "requestContext": {"http": {"method": method, "path": path}}}


@pytest.fixture
def lam(table, monkeypatch):
    monkeypatch.setattr(app, "_table", lambda: table)
    return lambda *a, **kw: app.handler(event(*a, **kw), None)


def test_handler_with_and_without_the_prefix(table, lam):
    r = lam("/api/v1/teams")
    assert r["statusCode"] == 200 and r["isBase64Encoded"] is False
    assert r["headers"] == {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "public, max-age=300"}
    assert json.loads(r["body"]) == get(table, "/teams")
    assert lam("/teams")["body"] == lam("/api/v1/teams/")["body"] == r["body"]
    assert lam("/api/v1")["statusCode"] == 404


def test_handler_body_is_compact_utf8(lam):
    r = lam("/api/v1/teams/ax/games", query={"rink": "kent"})
    assert "·" in r["body"] and "\\u00b7" not in r["body"]
    assert r["body"] == json.dumps(json.loads(r["body"]), ensure_ascii=False, separators=(",", ":"))
    assert [g["id"] for g in json.loads(r["body"])["games"]] == [G3, G1]


def test_handler_head_is_get_without_body(lam):
    get_, head = lam("/api/v1/players"), lam("/api/v1/players", "HEAD")
    assert head["statusCode"] == 200 and head["body"] == "" and head["headers"] == get_["headers"]
    missing = lam("/api/v1/players/pzzzzz", "HEAD")
    assert missing["statusCode"] == 404 and missing["body"] == ""


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH"])
def test_handler_other_methods_405(lam, method):
    r = lam("/api/v1/teams", method)
    assert r["statusCode"] == 405 and r["headers"]["Allow"] == "GET, HEAD, OPTIONS"
    assert json.loads(r["body"])["error"]["code"] == "method_not_allowed"


def test_handler_options_is_an_empty_204(lam):
    r = lam("/api/v1/teams", "OPTIONS")
    assert r["statusCode"] == 204 and r["body"] == "" and r["headers"]["Allow"] == "GET, HEAD, OPTIONS"


def test_handler_errors(lam):
    r = lam("/api/v1/clips", query={"side": "ours"})
    assert r["statusCode"] == 400 and r["headers"]["Content-Type"] == "application/json; charset=utf-8"
    assert r["headers"]["Cache-Control"] == "no-store"
    assert json.loads(r["body"])["error"]["code"] == "bad_request"
    assert lam("/api/v1/opponents/R%52", query={"team": AX})["statusCode"] == 200    # percent-decoded


def test_handler_failure_is_500_in_the_error_shape(monkeypatch, capsys):
    def broken():
        raise RuntimeError("no table")
    monkeypatch.setattr(app, "_table", broken)
    r = app.handler(event("/api/v1/teams"), None)
    assert r["statusCode"] == 500 and json.loads(r["body"])["error"]["code"] == "internal_error"
    assert "RuntimeError" in capsys.readouterr().err


def test_import_needs_no_aws():
    env = {k: v for k, v in os.environ.items() if k != "TABLE_NAME"}
    code = "import sys, app; assert 'boto3' not in sys.modules; print('ok')"
    out = subprocess.run([sys.executable, "-c", code], cwd=API, env=env, capture_output=True, text=True)
    assert out.stdout.strip() == "ok", out.stderr


# ---- openapi.json -----------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def spec():
    with open(os.path.join(API, "openapi.json"), encoding="utf-8") as f:
        return json.load(f)


def refs(value):
    if isinstance(value, dict):
        if "$ref" in value:
            yield value["$ref"]
        for v in value.values():
            yield from refs(v)
    elif isinstance(value, list):
        for v in value:
            yield from refs(v)


def test_openapi_refs_resolve(spec):
    assert spec["openapi"].startswith("3.1")
    assert spec["servers"] == [{"url": "https://analytics.ladaseattle.com/api/v1"}]
    found = list(refs(spec))
    assert len(found) > 30
    for ref in found:
        assert ref.startswith("#/"), ref
        node = spec
        for part in ref[2:].split("/"):
            assert part in node, f"{ref} does not resolve"
            node = node[part]


def test_openapi_has_every_contract_path_and_schema(spec):
    with open(os.path.join(API, "CONTRACT.md"), encoding="utf-8") as f:
        text = f.read()
    contract = {p: {"get"} for p in re.findall(r"^\| `(/[^`]*)` \|", text, re.M)}     # the GET table: path only
    for method, p in re.findall(r"^\| `(GET|PUT|DELETE) (/[^`]*)` \|", text, re.M):   # the Votes table: method, path
        contract.setdefault(p, set()).add(method.lower())
    assert len(contract) == 17 and {p: set(ops) for p, ops in spec["paths"].items()} == contract
    assert {"Team", "Person", "PersonRef", "Game", "GameSummary", "PlayerGame", "Highlight", "PersonClip", "Totals",
            "LeaderboardRow", "Error", "Votes", "Vote"} <= set(spec["components"]["schemas"])
    for path, ops in spec["paths"].items():
        names = re.findall(r"{(\w+)}", path)
        for op in ops.values():
            params = [p if "$ref" not in p else spec["components"]["parameters"][p["$ref"].rsplit("/", 1)[1]]
                      for p in op.get("parameters", [])]
            assert sorted(p["name"] for p in params if p["in"] == "path") == sorted(names), path


def test_openapi_enums_match_the_app(spec):
    def enum(path, name):
        return next(p["schema"]["enum"] for p in spec["paths"][path]["get"]["parameters"] if p.get("name") == name)
    assert enum("/leaderboards", "stat") == list(app.STATS)
    assert enum("/leaderboards", "role") == list(app.ROLES)
    assert enum("/teams/{team}/games", "result") == list(app.RESULTS)
    assert enum("/players/{id}/clips", "part") == list(app.PARTS)
    assert enum("/players/{id}/clips", "type") == enum("/clips", "type") == list(app.TYPES)
    assert enum("/clips", "side") == list(app.SIDES)
    assert enum("/games/{team}/{game}", "include") == list(app.INCLUDES)


def test_openapi_is_served(table, spec):
    status, body = app.route(table, "/api/v1/openapi.json", {})
    assert status == 200 and body == spec
