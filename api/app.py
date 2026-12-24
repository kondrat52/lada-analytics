"""The analytics API: every endpoint under /api/v1, answered from the one DynamoDB table by one Lambda function.

API Gateway (HTTP API, payload format 2.0) calls handler(); CloudFront forwards the viewer's path unchanged, so it
arrives with /api/v1 in front. route() is the pure core (table, path, query -> status, body), so the tests run it on a
store.FakeTable. api/CONTRACT.md says what each path answers and api/store.py builds every key. Filters the keys don't
cover are done here in Python: the whole dataset is a few thousand small items. Standard library and boto3 only (through
store), so it runs on Lambda's Python as it is. Everything is GET except a signed-in caller's vote on a clip (PUT and
DELETE under /me/votes), the one thing a request writes.
"""
import base64
import datetime
import functools
import json
import os
import posixpath
import re
import traceback
import urllib.parse

import auth
import store

PREFIX = "/api/v1"
JSON_TYPE = "application/json; charset=utf-8"
OK_HEADERS = {"Content-Type": JSON_TYPE, "Cache-Control": "public, max-age=300"}
ERROR_HEADERS = {"Content-Type": JSON_TYPE, "Cache-Control": "no-store"}   # a 404 can turn into a game at the next load
PRIVATE_HEADERS = ERROR_HEADERS                                           # an answer about the caller is nobody else's
KEY_ATTRS = ("pk", "sk", "g1pk", "g1sk", "g2pk", "g2sk", "kind")         # never served
SUMMARY_DROPS = ("periods", "penalty_kills", "stoppages")                # a game summary is the game without these

RESULTS = ("W", "L", "T")
PARTS = ("scored", "assisted", "penalised", "on_ice")
TYPES = ("goal", "penalty", "moment")
SIDES = ("for", "against", "theirs")
ROLES = ("D", "F")
INCLUDES = ("shifts",)
SUMS = ("goals", "assists", "points", "penalties", "plus_minus", "games", "shifts", "toi")
AVERAGES = ("toi_per_game", "avg_shift")                                 # from the sums; min_games 3 by default
STATS = SUMS + AVERAGES
BOARD_FIELDS = ("person", "team", "date", "opponent", "rink", "role", "number", "name", "shifts", "toi", "play",
                "plus_minus", "goals", "assists", "penalties")           # all a leaderboard reads of a player-game
ROSTER_ORDER = {"skater": 0, "goalie": 1, "sub": 2}
CLIPS_MAX = 200
SEARCH_MAX = 20
VALUES = (1, -1)              # a vote: like, dislike
VOTE_FIELDS = ("team", "game", "clip", "value", "at")                   # a vote as served: never its actor
VOTE_TRIES = 3                # writes of one vote, in all, before a race lost each time is answered 409
TOP_LIMIT, TOP_MAX = 20, 100  # /clips/top: the default limit and the most it takes
METHODS = ("GET", "HEAD", "PUT", "DELETE", "OPTIONS")                   # in the order an Allow header lists them
TOP = "\uffff"                # above any character of a key: the inclusive end of a range of dates

_CUT = "\x00"


def _head(sk):
    """What a key builder puts before the first value it was given (_CUT): the prefix every such key starts with."""
    return sk.partition(_CUT)[0]


TEAMS_PK = store.team_key("")["pk"]
PERSONS_PK = store.person_key("")["pk"]
PERSON_GAMES = _head(store.person_games_sk(_CUT, "", ""))                # g1sk of a person's player-games
PERSON_CLIPS = _head(store.person_clip_key("", _CUT, "", "", 0)["sk"])   # sk of a person's clips
HIGHLIGHTS = store.highlight_key("", "", 0)["sk"].rstrip("0")            # sk of a game's highlights: "H#"


class Problem(Exception):
    """An answer other than 200, in the contract's error shape: raised anywhere under route() and answered there."""

    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _bad(param, message):
    return Problem(400, "bad_request", f"{param}: {message}")


def _not_found(message):
    return Problem(404, "not_found", message)


def _error(code, message):
    return {"error": {"code": code, "message": message}}


# ---- query parameters -------------------------------------------------------------------------------------------
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_CURSOR = re.compile(_DATE.pattern + r"(#[a-z0-9-]*)*")                  # <date>#<slug>#<game>#<nn>


def _arg(query, name):
    """A query parameter's value, stripped; None when absent or empty."""
    return (query.get(name) or "").strip() or None


def _choice(query, name, allowed, required=False):
    v = _arg(query, name)
    if v is None and required:
        raise _bad(name, f"required, one of {', '.join(allowed)}")
    if v is not None and v not in allowed:
        raise _bad(name, f"{v!r} is not one of {', '.join(allowed)}")
    return v


def _date(query, name):
    v = _arg(query, name)
    if v is None:
        return None
    try:
        if _DATE.fullmatch(v) and datetime.date.fromisoformat(v):
            return v
    except ValueError:
        pass
    raise _bad(name, f"{v!r} is not a date (YYYY-MM-DD)")


def _positive(query, name, default):
    v = _arg(query, name)
    if v is None:
        return default
    if not re.fullmatch(r"[0-9]+", v) or int(v) < 1:
        raise _bad(name, f"{v!r} is not a positive integer")
    return int(v)


def _season(query):
    v = _arg(query, "season")
    m = re.fullmatch(r"([0-9]{4})-([0-9]{2})", v or "")
    if v is not None and not (m and int(m[2]) == (int(m[1]) + 1) % 100):
        raise _bad("season", f"{v!r} is not a season like 2026-27")
    return v


def _cursor(query):
    """`before`: a `next` from an earlier /clips answer, a CLIPS sort key (store.by_date), or a date alone."""
    v = _arg(query, "before")
    if v is not None and not _CURSOR.fullmatch(v):
        raise _bad("before", f"{v!r} is not a next from an earlier answer")
    return v


# ---- items ------------------------------------------------------------------------------------------------------
def _serve(item):
    return {k: v for k, v in item.items() if k not in KEY_ATTRS}


def _summary(game):
    return {k: v for k, v in game.items() if k not in KEY_ATTRS and k not in SUMMARY_DROPS}


def _same(a, b):
    """Two codes or rink names, equal without case; a missing one matches nothing."""
    return a is not None and b is not None and str(a).casefold() == str(b).casefold()


def _match(item, team=None, opponent=None, rink=None, lo=None, hi=None):
    """Whether a game or player-game passes the filters given (None: not filtered); dates inclusive."""
    return ((team is None or item.get("team") == team)
            and (opponent is None or _same((item.get("opponent") or {}).get("code"), opponent))
            and (rink is None or _same(item.get("rink"), rink))
            and (lo is None or item["date"] >= lo) and (hi is None or item["date"] <= hi))


def _result(game):
    return (game.get("score") or {}).get("result")


def _season_of(item):
    return item.get("season") or store.season_of(item["date"])


def _name_order(p):
    """Persons by surname, then first name, without case; the id keeps the order fixed."""
    return (p.get("name") or "").casefold(), (p.get("first_name") or "").casefold(), p.get("id") or ""


def _team(table, slug):
    item = table.get(**store.team_key(slug))
    if not item:
        raise _not_found(f"no team {slug!r}")
    return item


def _person(table, pid):
    item = table.get(**store.person_key(pid))
    if not item:
        raise _not_found(f"no player {pid!r}")
    return item


def _listed_teams(table):
    """The listed teams' items, by name."""
    return sorted((t for t in table.query(TEAMS_PK) if t.get("listed")), key=lambda t: (t.get("name") or "").casefold())


def _listed_persons(table):
    """The listed persons' items, by name."""
    return sorted((p for p in table.query(PERSONS_PK) if p.get("listed")), key=_name_order)


def _person_summary(person, listed):
    """{id, name, first_name, jerseys}, the jerseys on listed teams only: an unlisted team is in no list."""
    jerseys = [j for j in person.get("jerseys") or [] if j.get("team") in listed]
    return {"id": person["id"], "name": person.get("name"), "first_name": person.get("first_name"), "jerseys": jerseys}


def _person_matches(person, q, listed):
    """q starts the surname or the first name (without case), or is one of the jersey numbers."""
    fold = q.casefold()
    return (any((person.get(f) or "").casefold().startswith(fold) for f in ("name", "first_name"))
            or any(str(j.get("number")) == q for j in person.get("jerseys") or [] if j.get("team") in listed))


def _team_games(table, slug):
    """A team's game items, newest first (a game id starts with its date)."""
    k = store.game_key(slug, "")
    return table.query(k["pk"], sk_prefix=k["sk"], reverse=True)


def _person_games(table, pid):
    """A person's player-games on every team, newest first."""
    return table.query(store.person_pk(pid), index="g1", sk_prefix=PERSON_GAMES, reverse=True)


def _latest_season(table):
    """The season of the newest listed game, or None before the first."""
    newest = table.query(store.GAMES_BY_DATE, index="g2", reverse=True, limit=1)
    return _season_of(newest[0]) if newest else None


def _season_dates(season):
    """The first and last date of a season, "2026-27": August 1 to July 31, as store.season_of counts."""
    y = int(season[:4])
    return f"{y}-08-01", f"{y + 1}-07-31"


# ---- votes ------------------------------------------------------------------------------------------------------
def clip_of(url):
    """A clip's name within its game, which its votes hang on: the file name of its clip_url without the extension
    ("goal-3"), percent-decoded as path values are; None without one."""
    name = posixpath.splitext(posixpath.basename(urllib.parse.urlsplit(url or "").path))[0]
    return urllib.parse.unquote(name) or None


def _clip_key(item):
    """(team, game, clip) of a highlight or person clip: what its counts are found by."""
    return item.get("team"), item.get("game"), clip_of(item.get("clip_url"))


def _counts(item):
    """{likes, dislikes} of a clip's counts item, zeros without one."""
    return {"likes": (item or {}).get("likes") or 0, "dislikes": (item or {}).get("dislikes") or 0}


def _voted(item, counts):
    """A highlight or person clip as served: without its keys, with its `clip` and its `votes` from `counts`, which
    maps (team, game, clip) to a counts item."""
    team_slug, game_id, clip = _clip_key(item)
    return {**_serve(item), "clip": clip, "votes": _counts(counts.get((team_slug, game_id, clip)))}


def _votes_by_clip(table, slug=None):
    """Every voted clip's counts by (team, game, clip), from the one g2 partition that holds them all (a team's part
    of it with slug): one query for a list that spans games."""
    prefix = _head(store.votes_index(slug, _CUT, "")["g2sk"]) if slug else None
    return {(v.get("team"), v.get("game"), v.get("clip")): v
            for v in table.query(store.VOTES_BY_CLIP, index="g2", sk_prefix=prefix)}


def _game_votes(table, slug, game_id):
    """One game's counts by (team, game, clip): one query of the game's own counts partition."""
    return {(v.get("team"), v.get("game"), v.get("clip")): v for v in table.query(store.votes_pk(slug, game_id))}


def totals(pgs):
    """A player's totals over the player-games given (CONTRACT.md "totals"). `play` sums the games that have it (null
    when none does); the averages are rounded to 0.1 s as in the feed; `role` is null on a tie."""
    n = len(pgs)

    def total(field):
        return sum(pg.get(field) or 0 for pg in pgs)

    shifts, toi, goals, assists = total("shifts"), total("toi"), total("goals"), total("assists")
    plays = [pg["play"] for pg in pgs if pg.get("play") is not None]
    role_games = {r: sum(pg.get("role") == r for pg in pgs) for r in ROLES}
    d, f = role_games["D"], role_games["F"]
    return {"games": n, "shifts": shifts, "toi": toi, "play": sum(plays) if plays else None,
            "toi_per_game": round(toi / n, 1) if n else None, "avg_shift": round(toi / shifts, 1) if shifts else None,
            "plus_minus": total("plus_minus"), "goals": goals, "assists": assists, "points": goals + assists,
            "penalties": total("penalties"), "role": "D" if d > f else "F" if f > d else None, "role_games": role_games}


# ---- endpoints: each takes (table, query, *path values) and returns the body of a 200 ------------------------------
def teams(table, query):
    return {"teams": [_serve(t) for t in _listed_teams(table)]}


def team(table, query, slug):
    """The team and the persons with a jersey on it: one row each, under the first of their jerseys on this team."""
    item = _team(table, slug)
    roster = []
    for p in table.query(PERSONS_PK):
        j = next((j for j in p.get("jerseys") or [] if j.get("team") == slug), None)
        if j:
            roster.append({"id": p["id"], "name": p.get("name"), "first_name": p.get("first_name"),
                           "number": j.get("number"), "role": j.get("role"), "lada_player_id": j.get("lada_player_id")})
    roster.sort(key=lambda r: (ROSTER_ORDER.get(r["role"], len(ROSTER_ORDER)), r["number"] is None, r["number"] or 0))
    return {"team": _serve(item), "roster": roster}


def team_games(table, query, slug):
    code, rink, result = _arg(query, "opponent"), _arg(query, "rink"), _choice(query, "result", RESULTS)
    lo, hi = _date(query, "from"), _date(query, "to")
    _team(table, slug)
    games = [g for g in _team_games(table, slug)
             if _match(g, opponent=code, rink=rink, lo=lo, hi=hi) and (result is None or _result(g) == result)]
    return {"games": [_summary(g) for g in games]}


def game(table, query, slug, game_id):
    """The game, its players (most ice time first), its highlights in game order and, asked for, every shift. `include`
    takes a comma-separated list, so more parts can join `shifts` later."""
    include = {s.strip() for s in (_arg(query, "include") or "").split(",") if s.strip()}
    unknown = sorted(include - set(INCLUDES))
    if unknown:
        raise _bad("include", f"{unknown[0]!r} is not one of {', '.join(INCLUDES)}")
    item = table.get(**store.game_key(slug, game_id))
    if not item:
        raise _not_found(f"no game {slug}/{game_id}")
    kinds = {"player_game": [], "shifts": [], "highlight": []}
    for i in table.query(store.game_pk(slug, game_id)):
        kinds.get(i.get("kind"), []).append(i)
    players = sorted(kinds["player_game"], key=lambda p: (-(p.get("toi") or 0), p.get("number") or 0))
    counts = _game_votes(table, slug, game_id) if kinds["highlight"] else {}
    body = {"game": _serve(item), "players": [_serve(p) for p in players],
            "highlights": [_voted(h, counts) for h in sorted(kinds["highlight"], key=lambda h: h["sk"])]}
    if "shifts" in include:
        order = {p["person"]: n for n, p in enumerate(players)}
        rows = sorted(kinds["shifts"], key=lambda s: order.get(s.get("person"), len(order)))
        body["shifts"] = {s["person"]: s.get("shifts") or [] for s in rows}
    return body


def players(table, query):
    q = _arg(query, "q")
    listed = {t["team"] for t in _listed_teams(table)}
    return {"players": [_person_summary(p, listed) for p in _listed_persons(table)
                        if q is None or _person_matches(p, q, listed)]}


def player(table, query, pid):
    """The person and a season of his games: totals, totals per team (the latest played first), the last 5 games."""
    season = _season(query)
    person = _person(table, pid)
    pgs = _person_games(table, pid)
    season = season or max((_season_of(pg) for pg in pgs), default=None)
    chosen = [pg for pg in pgs if _season_of(pg) == season]
    by_team = {}
    for pg in chosen:                                        # newest first, so the teams come latest played first
        by_team.setdefault(pg["team"], []).append(pg)
    return {"player": _serve(person), "season": season, "totals": totals(chosen),
            "teams": [{"team": t, **totals(g)} for t, g in by_team.items()],
            "recent": [_serve(pg) for pg in chosen[:5]]}


def player_games(table, query, pid):
    team_slug, season = _arg(query, "team"), _season(query)
    lo, hi = _date(query, "from"), _date(query, "to")
    _person(table, pid)
    games = [pg for pg in _person_games(table, pid)
             if _match(pg, team=team_slug, lo=lo, hi=hi) and (season is None or _season_of(pg) == season)]
    return {"games": [_serve(pg) for pg in games]}


def player_clips(table, query, pid):
    part, kind, team_slug = _choice(query, "part", PARTS), _choice(query, "type", TYPES), _arg(query, "team")
    limit = _positive(query, "limit", 100)
    _person(table, pid)
    found = [c for c in table.query(store.person_pk(pid), sk_prefix=PERSON_CLIPS, reverse=True)
             if (part is None or part in (c.get("parts") or [])) and (kind is None or c.get("type") == kind)
             and (team_slug is None or c.get("team") == team_slug)]
    page = found[:limit]
    counts = _votes_by_clip(table, team_slug) if page else {}
    return {"clips": [_voted(c, counts) for c in page]}


def clips(table, query):
    """Every listed team's highlights, newest first, a page at a time: `next` is the last one's CLIPS sort key, which
    `before` takes back. With no filter DynamoDB stops after one more than the page; with one, all are read."""
    team_slug, kind, side = _arg(query, "team"), _choice(query, "type", TYPES), _choice(query, "side", SIDES)
    limit = min(_positive(query, "limit", 50), CLIPS_MAX)
    before = _cursor(query)
    filtered = team_slug is not None or kind is not None or side is not None
    rows = table.query(store.CLIPS_BY_DATE, index="g2", reverse=True, sk_before=before,
                       limit=None if filtered else limit + 1)
    rows = [h for h in rows if (team_slug is None or h.get("team") == team_slug)
            and (kind is None or h.get("type") == kind) and (side is None or h.get("side") == side)]
    page = rows[:limit]
    counts = _votes_by_clip(table, team_slug) if page else {}
    return {"clips": [_voted(h, counts) for h in page], "next": page[-1]["g2sk"] if len(rows) > limit else None}


def top_clips(table, query):
    """The season's listed clips with a vote, best first: likes minus dislikes, then likes, then newest. The counts
    come from the one g2 partition of every voted clip, the highlights from the season's dates in CLIPS (which holds
    listed teams' only), joined by clip; a clip whose votes were all taken back has zero counts and is left out."""
    team_slug, season = _arg(query, "team"), _season(query)
    limit = min(_positive(query, "limit", TOP_LIMIT), TOP_MAX)
    season = season or _latest_season(table)
    counts = {k: v for k, v in _votes_by_clip(table, team_slug).items()
              if v.get("likes") or v.get("dislikes")} if season else {}
    found = []
    if counts:
        lo, hi = _season_dates(season)
        for h in table.query(store.CLIPS_BY_DATE, index="g2", reverse=True, sk_from=lo, sk_to=hi + TOP):
            c = counts.get(_clip_key(h))
            if c and (team_slug is None or h.get("team") == team_slug):
                found.append((h, (c.get("likes") or 0) - (c.get("dislikes") or 0), c.get("likes") or 0))
    found.sort(key=lambda f: (-f[1], -f[2]))                 # a stable sort: newest first among equals, as read
    return {"season": season, "clips": [_voted(h, counts) for h, _, _ in found[:limit]]}


def leaderboards(table, query):
    """Sums over the season's listed player-games that pass the filters, one row per person; ties share a rank (1, 2,
    2, 4) and go by name."""
    stat = _choice(query, "stat", STATS, required=True)
    season, lo, hi = _season(query), _date(query, "from"), _date(query, "to")
    team_slug, code, rink = _arg(query, "team"), _arg(query, "opponent"), _arg(query, "rink")
    role = _choice(query, "role", ROLES)
    min_games = _positive(query, "min_games", 3 if stat in AVERAGES else 1)
    limit = _positive(query, "limit", 25)
    season = season or _latest_season(table)
    pgs = table.query(store.season_pk(season), index="g2", sk_from=lo, sk_to=hi + TOP if hi else None,
                      fields=BOARD_FIELDS) if season else []
    counted = {}
    for pg in pgs:
        if _match(pg, team=team_slug, opponent=code, rink=rink) and (role is None or pg.get("role") == role):
            counted.setdefault(pg["person"], []).append(pg)
    persons = {p["id"]: p for p in table.query(PERSONS_PK)} if counted else {}
    rows = []
    for pid, games in counted.items():
        t = totals(games)
        if t["games"] < min_games or t[stat] is None:
            continue
        p = persons.get(pid) or {"name": games[0].get("name")}
        rows.append({"player": {"id": pid, "name": p.get("name"), "first_name": p.get("first_name"),
                                "numbers": sorted({g["number"] for g in games if g.get("number") is not None}),
                                "teams": sorted({g["team"] for g in games})},
                     "value": t[stat], "games": t["games"]})
    rows.sort(key=lambda r: (-r["value"], _name_order(r["player"])))
    ranked = []
    for i, r in enumerate(rows):
        rank = ranked[-1]["rank"] if ranked and r["value"] == ranked[-1]["value"] else i + 1
        ranked.append({"rank": rank, **r})
    return {"stat": stat, "season": season, "rows": ranked[:limit]}


def opponent(table, query, code):
    """One team's games against one opponent: record, goals (the final scores), the games and their goal clips."""
    slug = _arg(query, "team")
    if slug is None:
        raise _bad("team", "required")
    item = _team(table, slug)
    games = [g for g in _team_games(table, slug) if _match(g, opponent=code)]
    if not games:
        raise _not_found(f"{slug!r} has no game against {code!r}")
    results = [_result(g) for g in games]
    goals = []
    for g in games:                                          # newest first, and so is each game's list
        hs = table.query(store.game_pk(slug, g["id"]), sk_prefix=HIGHLIGHTS)
        goals += sorted((h for h in hs if h.get("type") == "goal"), key=lambda h: h["sk"], reverse=True)
    counts = _votes_by_clip(table, slug) if goals else {}
    return {"team": _serve(item), "opponent": games[0].get("opponent"),
            "record": {"w": results.count("W"), "l": results.count("L"), "t": results.count("T")},
            "goals": {side: sum((g.get("score") or {}).get(side) or 0 for g in games) for side in ("for", "against")},
            "games": [_summary(g) for g in games], "clips": [_voted(h, counts) for h in goals]}


def search(table, query):
    """Listed persons as in /players; listed teams whose slug is q or whose name or short name holds it; listed games
    by date start, opponent code or opponent name. At most 20 of each."""
    q = _arg(query, "q")
    if q is None or len(q) < 2:
        raise _bad("q", "required, 2 or more characters")
    fold = q.casefold()
    listed_teams = _listed_teams(table)
    listed = {t["team"] for t in listed_teams}
    found_players = [_person_summary(p, listed) for p in _listed_persons(table) if _person_matches(p, q, listed)]
    found_teams = [_serve(t) for t in listed_teams if fold == t["team"].casefold()
                   or any(fold in (t.get(f) or "").casefold() for f in ("name", "short_name"))]
    found_games = []
    for g in table.query(store.GAMES_BY_DATE, index="g2", reverse=True):
        o = g.get("opponent") or {}
        if g["date"].startswith(q) or _same(o.get("code"), q) or fold in (o.get("name") or "").casefold():
            found_games.append(_summary(g))
            if len(found_games) == SEARCH_MAX:
                break
    return {"players": found_players[:SEARCH_MAX], "teams": found_teams[:SEARCH_MAX], "games": found_games}


def me(table, query, who):
    """The signed-in caller in our data. `who` is the token's claims, already accepted by LADA (auth.identify). Each
    of the token's teams is looked up by LADA's ids: the team by `lada_team_id`, the person by the jersey with that
    team and `lada_player_id`. `player` is the person most of them agree on, or null for someone on no roster here."""
    slug_of = {t.get("lada_team_id"): t["team"] for t in table.query(TEAMS_PK) if t.get("lada_team_id") is not None}
    holder = {(j.get("team"), j.get("lada_player_id")): p for p in table.query(PERSONS_PK)
              for j in p.get("jerseys") or [] if j.get("lada_player_id") is not None}
    teams, found = [], {}
    for team_id, player_id in who["teams"]:
        slug = slug_of.get(team_id)
        person = holder.get((slug, player_id)) if slug else None
        if person:
            found.setdefault(person["id"], [person, 0])[1] += 1
        teams.append({"lada_team_id": team_id, "lada_player_id": player_id, "team": slug,
                      "person": person["id"] if person else None, "captain": team_id in who["captain_of"]})
    best = max(found.values(), key=lambda pn: (pn[1], pn[0]["id"]), default=None)
    expires = (datetime.datetime.fromtimestamp(who["exp"], datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
               if who["exp"] else None)
    return {"player": _serve(best[0]) if best else None, "teams": teams, "expires": expires}


def _actor(who):
    """Who a vote is by: the checked token's `sid` (LADA's player id), else "g:" and its `gid`. Never served, never
    logged."""
    return who["sid"] if who.get("sid") else f"g:{who['gid']}"


def _now():
    """The time of a write as a vote's `at` gives it: UTC, to the second. The tests replace it."""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _vote_value(body):
    """The value in a vote's body, {"value": 1} or {"value": -1}: a JSON integer, so not true, 1.0 or "1". Other keys
    are ignored, as unknown query parameters are."""
    try:
        data = json.loads(body) if body else None
    except ValueError:                                       # not JSON, or not UTF-8
        data = None
    value = data.get("value") if isinstance(data, dict) else None
    if type(value) is not int or value not in VALUES:
        raise _bad("body", 'send {"value": 1} to like or {"value": -1} to dislike')
    return value


def _votable(table, slug, game_id, clip):
    """404 unless `clip` names a highlight of that game (the file name of its clip_url without the extension) and
    the team is listed: a clip of an unlisted team takes no vote."""
    item = table.get(**store.team_key(slug))
    if item and item.get("listed"):
        rows = table.query(store.game_pk(slug, game_id), sk_prefix=HIGHLIGHTS, fields=("clip_url",))
        if any(clip_of(r.get("clip_url")) == clip for r in rows):
            return
    raise _not_found(f"no clip {clip!r} in {slug}/{game_id}")


def _set_vote(table, who, slug, game_id, clip, value):
    """Make the caller's vote on a clip `value` (1, -1, or None for none) and change the clip's counts by as much, in
    one transaction conditional on the vote as read just before, so the counts stay the sum of the votes. A race lost
    to another request (the vote changed between the read and the write, or another write held one of the two items)
    is tried again from the read, VOTE_TRIES writes in all, then 409. Answers the vote and the clip's counts as they
    are: both reads are strongly consistent, so they see the write just made."""
    _votable(table, slug, game_id, clip)
    actor = _actor(who)
    key, counter = store.vote_key(actor, slug, game_id, clip), store.votes_key(slug, game_id, clip)
    fields = {"kind": "votes", "team": slug, "game": game_id, "clip": clip, **store.votes_index(slug, game_id, clip)}
    for _ in range(VOTE_TRIES):
        old = table.get(**key, consistent=True)
        before = old.get("value") if old else None
        vote = old
        changes = old is not None if value is None else before != value      # else the answer is what is there
        if changes:
            vote = None if value is None else {**key, "kind": "vote", "actor": actor, "team": slug, "game": game_id,
                                                "clip": clip, "value": value, "at": _now()}
            add = {"likes": (value == 1) - (before == 1), "dislikes": (value == -1) - (before == -1)}
            try:
                table.write_and_count(key, vote, None if old is None else {"value": before}, counter, add, fields)
            except store.Conflict:
                continue
        return {"vote": {k: vote.get(k) for k in VOTE_FIELDS} if vote else None,
                "votes": _counts(table.get(**counter, consistent=True))}
    raise Problem(409, "conflict", "the vote was changed by another request while this one was written: try again")


def put_vote(table, query, slug, game_id, clip, who, body):
    """The caller likes (1) or dislikes (-1) a clip, or changes his mind; the same value again changes nothing."""
    return _set_vote(table, who, slug, game_id, clip, _vote_value(body))


def delete_vote(table, query, slug, game_id, clip, who):
    """The caller takes his vote on a clip back; with none, nothing changes."""
    return _set_vote(table, who, slug, game_id, clip, None)


def my_votes(table, query, who):
    """The caller's votes, newest first; `team` and `game` narrow them (a game id is unique only within its team, so
    `game` alone is matched here)."""
    team_slug, game_id = _arg(query, "team"), _arg(query, "game")
    rows = [v for v in table.query(store.voter_pk(_actor(who)), sk_prefix=store.vote_prefix(team_slug, game_id))
            if (team_slug is None or v.get("team") == team_slug) and (game_id is None or v.get("game") == game_id)]
    rows.sort(key=lambda v: (v.get("at") or "", v["sk"]), reverse=True)
    return {"votes": [{k: v.get(k) for k in VOTE_FIELDS} for v in rows]}


@functools.cache
def openapi():
    """The OpenAPI description beside this file, read once per container."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "openapi.json"), encoding="utf-8") as f:
        return json.load(f)


def openapi_doc(table, query):
    """/openapi.json: the description, as an endpoint."""
    return openapi()


SIGNED_IN = (me, my_votes, put_vote, delete_vote)   # for the caller only: they get the token's checked claims, `who`
WITH_BODY = (put_vote,)                              # they read the request's body, `body`

ROUTES = (                         # (method, path, endpoint); None in a path: a value, passed to the endpoint in order
    ("GET", ("me",), me),
    ("GET", ("me", "votes"), my_votes),
    ("PUT", ("me", "votes", None, None, None), put_vote),
    ("DELETE", ("me", "votes", None, None, None), delete_vote),
    ("GET", ("teams",), teams),
    ("GET", ("teams", None), team),
    ("GET", ("teams", None, "games"), team_games),
    ("GET", ("games", None, None), game),
    ("GET", ("players",), players),
    ("GET", ("players", None), player),
    ("GET", ("players", None, "games"), player_games),
    ("GET", ("players", None, "clips"), player_clips),
    ("GET", ("clips",), clips),
    ("GET", ("clips", "top"), top_clips),
    ("GET", ("leaderboards",), leaderboards),
    ("GET", ("opponents", None), opponent),
    ("GET", ("search",), search),
    ("GET", ("openapi.json",), openapi_doc),
)


def _segments(path):
    """The path's parts after /api/v1 (which may be absent), percent-decoded; [] for the root."""
    path = path or "/"
    if path == PREFIX or path.startswith(PREFIX + "/"):
        path = path[len(PREFIX):]
    path = path.strip("/")
    return [urllib.parse.unquote(s) for s in path.split("/")] if path else []


def is_private(path):
    """Whether the path is under /me: about the caller, so never cached by anyone."""
    return _segments(path)[:1] == ["me"]


def _matches(parts):
    """The routes whose path fits these parts: [(method, endpoint, path values)]."""
    return [(method, endpoint, [s for p, s in zip(pattern, parts) if p is None]) for method, pattern, endpoint in ROUTES
            if len(pattern) == len(parts) and all(p == s if p else s for p, s in zip(pattern, parts))]


def allowed(path):
    """The Allow header for a path: the methods of its routes, HEAD with GET, and OPTIONS; a path no route takes
    lists GET, HEAD, OPTIONS."""
    methods = {m for m, _, _ in _matches(_segments(path))} or {"GET"}
    methods |= {"OPTIONS", "HEAD"} if "GET" in methods else {"OPTIONS"}
    return ", ".join(m for m in METHODS if m in methods)


def route(table, path, query, authorization=None, method="GET", body=None):
    """(status, body) for `method` (HEAD counts as GET) on `path` (with or without /api/v1) with these query
    parameters. `authorization` is the request's Authorization header, read only by the endpoints under /me; `body` is
    the request's body (text or bytes), read only by the endpoints in WITH_BODY. A path no route takes is 404, one
    whose routes take other methods 405 (handler adds the Allow header)."""
    method = (method or "GET").upper()
    method = "GET" if method == "HEAD" else method
    found = _matches(_segments(path))
    if not found:
        return 404, _error("not_found", f"no such path: {path}")
    hit = next(((endpoint, values) for m, endpoint, values in found if m == method), None)
    if hit is None:
        return 405, _error("method_not_allowed", f"{method} is not allowed here, only {allowed(path)}")
    endpoint, values = hit
    try:
        extra = {"who": auth.identify(authorization)} if endpoint in SIGNED_IN else {}
        if endpoint in WITH_BODY:
            extra["body"] = body
        return 200, endpoint(table, query or {}, *values, **extra)
    except Problem as e:
        return e.status, _error(e.code, e.message)
    except auth.Refused as e:          # 401, never 403: the distribution turns a 403 into the not-found page
        return 401, _error("unauthorized", str(e))
    except auth.Unavailable as e:
        return 503, _error("lada_unavailable", str(e))


# ---- Lambda -----------------------------------------------------------------------------------------------------
@functools.cache
def _table():
    """The table, made once per container and kept."""
    return store.Table(os.environ["TABLE_NAME"])


if os.environ.get("TABLE_NAME"):   # in Lambda: boto3 loads while the container starts, not inside its first request
    _table()                       # (0.8 s of the 1.3 s the first call took on Dec 23, 2026); the tests set no name


def _response(status, body, head=False, headers=None, private=False):
    base = PRIVATE_HEADERS if private else OK_HEADERS if status == 200 else ERROR_HEADERS
    return {"statusCode": status, "headers": {**base, **(headers or {})},
            "body": "" if head else json.dumps(body, ensure_ascii=False, separators=(",", ":")),
            "isBase64Encoded": False}


def _body(event):
    """The request's body: text, or bytes when API Gateway sent it base64-encoded; None without one, or when its
    base64 is broken (which is then no vote: 400)."""
    body = event.get("body")
    if body is None or not event.get("isBase64Encoded"):
        return body
    try:
        return base64.b64decode(body)
    except ValueError:
        return None


def handler(event, context):
    """The Lambda entry point: an API Gateway HTTP API event (payload format 2.0) in, its response out. HEAD is
    answered as GET without the body, OPTIONS with an empty 204; a method the path doesn't take gets 405. Both list
    the path's methods in Allow. A failure is logged and answered 500 in the error shape."""
    http = (event.get("requestContext") or {}).get("http") or {}
    method = (http.get("method") or "GET").upper()
    path = event.get("rawPath") or http.get("path") or "/"
    if method == "OPTIONS":         # a browser's preflight; CloudFront adds the CORS headers to whatever comes back
        return {"statusCode": 204, "headers": {"Allow": allowed(path), "Cache-Control": "no-store"}, "body": "",
                "isBase64Encoded": False}
    try:
        status, body = route(_table(), path, event.get("queryStringParameters") or {},
                             (event.get("headers") or {}).get("authorization"),     # header names arrive in lower case
                             method, _body(event))
    except Exception:
        traceback.print_exc()
        status, body = 500, _error("internal_error", "the API could not answer; try again later")
    return _response(status, body, head=method == "HEAD", headers={"Allow": allowed(path)} if status == 405 else None,
                     private=is_private(path))
