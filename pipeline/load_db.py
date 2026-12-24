"""Put published games and the list of persons into the analytics API's DynamoDB table.

api/CONTRACT.md says what each item holds; api/store.py holds the key formats.

  load_db.py people [--overrides FILE]   make the person items agree with every teams/*/roster.json
  load_db.py game TEAM GAME              load one game, after build_site.py has written its feed file
  load_db.py all [--overrides FILE]      persons, then every game that has both files, oldest first

The site's files stay the source: a game's items are copied from its feed file (docs/<team>/api/games/<game>.json)
and its game.json, so the API's numbers are the site's and any game can be loaded again. Persons are the one thing
made here, and their ids are kept for good (the app stores them): the loader never deletes a person, and finds an
existing one for every roster row and every player (by jersey, then number and surname) before it makes a new one.

  --overrides  a JSON file: "same_person": [[[team, number], ...], ...], rows that are one person although the
               numbers differ; "first_names": {"<team>/<number>": "Name"}
  --dry-run    do everything against an in-memory table that starts with the real table's persons; print the report
               and the item counts by kind; write nothing
  --table      the table (default: the TableName output of the stack lada-analytics-api)
  --profile    the AWS CLI profile (default: $LADA_AWS_PROFILE, else lada-deploy)
"""
import argparse
import collections
import json
import os
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "api") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "api"))
import store  # noqa: E402

REGION, STACK = "us-east-2", "lada-analytics-api"
SECTIONS = (("skaters", "skater"), ("subs", "sub"), ("goalies", "goalie"))   # roster.json part -> a jersey's role
PERSONS_PK = store.person_key("")["pk"]                                      # the partition every person is in
STATS = ("shifts", "toi", "play", "avg_shift", "median_shift", "longest_shift", "shortest_shift", "plus_minus",
         "role", "role_share", "periods")                                     # a player_game's fields from the feed


class LoadError(Exception):
    """A game that can't be loaded as its files stand. The message names numbers and counts, never a person, since
    load_all prints it."""


def _read(*path):
    with open(os.path.join(*path), encoding="utf-8") as f:
        return json.load(f)


def read_rosters(repo):
    """{team: roster.json} for every teams/<team>/roster.json."""
    teams = os.path.join(repo, "teams")
    return {t: _read(teams, t, "roster.json") for t in sorted(os.listdir(teams))
            if os.path.isfile(os.path.join(teams, t, "roster.json"))}


def roster_rows(team, roster):
    """A roster's rows: {team, number, surname, role, lada_player_id, alias_of}, alias_of being the primary number
    of a second number (roster "aliases"), else None. A number in two parts keeps the first part's role."""
    aliases = {int(k): int(v) for k, v in (roster.get("aliases") or {}).items()}
    ids = {int(k): v for k, v in (roster.get("lada_player_ids") or {}).items()}
    rows, seen = [], set()
    for part, role in SECTIONS:
        for k, surname in (roster.get(part) or {}).items():
            n = int(k)
            if n not in seen:
                seen.add(n)
                rows.append({"team": team, "number": n, "surname": surname, "role": role,
                             "lada_player_id": ids.get(n), "alias_of": aliases.get(n)})
    return rows


def _person_item(p):
    """A person item from the working form (jerseys as {(team, number): jersey}), jerseys in (team, number) order."""
    return {**store.person_key(p["id"]), "kind": "person", "id": p["id"], "name": p["name"],
            "first_name": p.get("first_name"), "listed": p.get("listed", True),
            "jerseys": [p["jerseys"][k] for k in sorted(p["jerseys"])]}


def _jersey_text(j):
    return f"{j['team']}/{j['number']} {j['role']}"


def _changes(old, new):
    """What differs between two versions of a person, in words."""
    oj = {(j["team"], j["number"]): j for j in old.get("jerseys") or []}
    nj = {(j["team"], j["number"]): j for j in new["jerseys"]}
    out = [f"+{_jersey_text(nj[k])}" for k in sorted(nj.keys() - oj.keys())]
    out += [f"-{t}/{n}" for t, n in sorted(oj.keys() - nj.keys())]
    for k in sorted(nj.keys() & oj.keys()):
        out += [f"{k[0]}/{k[1]} {f} {oj[k].get(f)} -> {nj[k].get(f)}" for f in ("role", "lada_player_id")
                if oj[k].get(f) != nj[k].get(f)]
    out += [f"{f} {old.get(f)!r} -> {new.get(f)!r}" for f in ("name", "first_name", "listed")
            if old.get(f) != new.get(f)]
    return out


def sync_people(table, rosters, overrides=None):
    """Make the person items agree with `rosters` ({team: roster.json}); write the persons made or changed and return
    the report (a line for each, and for each merge). A jersey stays with the person who holds it; a row no one holds
    gets the person with the same number and surname on another listed team, else a new person; a second number
    (roster "aliases") goes to its primary number's person. On an unlisted team every number is its own nameless
    person, never joined to anyone. Jerseys of the teams given that no row backs any more go; persons stay.
    overrides: {"same_person": [[[team, number], ...], ...], "first_names": {"<team>/<number>": "Name"}}."""
    overrides = overrides or {}
    stored = {p["id"]: p for p in table.query(PERSONS_PK, consistent=True)}
    people = {pid: {**p, "jerseys": {(j["team"], j["number"]): dict(j) for j in p.get("jerseys") or []}}
              for pid, p in stored.items()}
    rows = {(r["team"], r["number"]): r for t in sorted(rosters) for r in roster_rows(t, rosters[t])}
    listed_team = {t: not r.get("unlisted") for t, r in rosters.items()}
    report = []
    # a team unlisted after it was loaded: its persons and games carry names here, and which of them stay (someone may
    # play for another team too) isn't in the roster
    named = sorted({k[0] for p in people.values() if p.get("listed", True) for k in p["jerseys"] if not listed_team.get(k[0], True)})
    if named:
        raise LoadError(f"{', '.join(named)} is unlisted in its roster.json, and persons with names hold its jerseys in the table: "
                        "nothing written; settle those persons and its games' items by hand first")
    for p in people.values():
        p["jerseys"] = {k: j for k, j in p["jerseys"].items() if k[0] not in rosters or k in rows}
    holder = {k: pid for pid, p in people.items() for k in p["jerseys"]}

    def make(name, listed):
        pid = store.new_person_id(people)
        people[pid] = {"id": pid, "name": name, "first_name": None, "listed": listed, "jerseys": {}}
        return pid

    def give(pid, r):
        key = (r["team"], r["number"])
        if holder.get(key, pid) != pid:
            people[holder[key]]["jerseys"].pop(key)
        people[pid]["jerseys"][key] = {"team": r["team"], "number": r["number"], "role": r["role"],
                                       "lada_player_id": r["lada_player_id"]}
        holder[key] = pid

    def match(r):
        """The person with this row's number and surname on another listed team (a jersey's surname is its row's
        when that roster is given, else the person's), or None."""
        found = sorted({pid for (t, n), pid in holder.items()
                        if n == r["number"] and t != r["team"] and listed_team.get(t, True)
                        and people[pid].get("listed", True)
                        and (rows[(t, n)]["surname"] if (t, n) in rows else people[pid]["name"]) == r["surname"]})
        if len(found) > 1:
            report.append(f"note: {r['team']}/{r['number']} matches {', '.join(found)} on other teams; took {found[0]}")
        return found[0] if found else None

    for group in overrides.get("same_person") or []:
        keys = []
        for t, n in group:
            key = (t, int(n))
            if key not in rows:
                report.append(f"override: {t}/{n} is on no roster given; left out of its group")
            elif not listed_team[t]:
                report.append(f"override: {t}/{n} is on an unlisted team, whose persons are never joined; left out")
            else:
                keys.append(key)
        if len(keys) < 2:
            continue
        held = [holder[k] for k in keys[1:] if k in holder]
        pid = holder.get(keys[0]) or match(rows[keys[0]]) or (held[0] if held else None) \
            or make(rows[keys[0]]["surname"], True)
        moved = [k for k in keys if holder.get(k) != pid]
        before = {holder[k] for k in moved if k in holder}
        for k in keys:
            give(pid, rows[k])
        if moved:
            left = sorted(b for b in before if not people[b]["jerseys"])
            report.append(f"merged {', '.join(f'{t}/{n}' for t, n in keys)} into {pid}"
                          + (f"; {', '.join(left)} keep no jersey" if left else ""))

    # primary rows of listed teams first, so a second number finds its primary's person; unlisted teams last
    for r in sorted(rows.values(), key=lambda r: (not listed_team[r["team"]], r["alias_of"] is not None,
                                                    r["team"], r["number"])):
        key = (r["team"], r["number"])
        if not listed_team[r["team"]]:
            give(holder.get(key) or make("", False), r)
        elif r["alias_of"] is not None and (r["team"], r["alias_of"]) in rows:
            give(holder[(r["team"], r["alias_of"])], r)
        else:
            give(holder.get(key) or match(r) or make(r["surname"], True), r)

    # a listed person takes the surname of his rows when they all agree and every jersey of his is on a team given
    for p in people.values():
        if p.get("listed", True) and p["jerseys"] and all(k in rows for k in p["jerseys"]):
            names = {rows[k]["surname"] for k in p["jerseys"]}
            if len(names) == 1:
                p["name"] = names.pop()

    named = {}
    for spec, first in sorted((overrides.get("first_names") or {}).items()):
        t, _, n = spec.partition("/")
        pid = holder.get((t, int(n))) if n.strip().isdigit() else None
        if pid is None:
            report.append(f"override: first name for {spec}: no person holds that jersey")
        elif not people[pid].get("listed", True):
            report.append(f"override: first name for {spec}: an unlisted team's persons have no names")
        elif named.get(pid, first) != first:
            report.append(f"override: first name for {spec} differs from {pid}'s other row's; kept the first")
        else:
            named[pid] = people[pid]["first_name"] = first

    out = []
    for pid in sorted(people):
        item = _person_item(people[pid])
        who = item["name"] or "(no name)"
        if pid not in stored:
            report.append(f"made {pid} {who}: {', '.join(map(_jersey_text, item['jerseys'])) or 'no jersey'}")
        elif store.from_db(store.to_db(item)) != stored[pid]:
            report.append(f"changed {pid} {who}: {'; '.join(_changes(stored[pid], item))}")
        else:
            continue
        out.append(item)
    table.put_many(out)
    return report


def _feed_url(page_url, gid):
    """The game's file in the old feed, beside its page: <site>/games/<game>/ -> <site>/api/games/<game>.json, as
    the feed's index.json has it."""
    tail = f"games/{gid}/"
    return page_url[:-len(tail)] + f"api/games/{gid}.json" if page_url and page_url.endswith(tail) else None


def game_items(feed_game, game_json, team, roster, people, previous=None):
    """Every item of one game (game, player_game, shifts, highlight, person_clip) and the persons it had to make.

    feed_game: the feed's game file; game_json: teams/<team>/games/<game>/game.json; people: the person items.
    A player is the holder of his number's jersey if the surname is his (on an unlisted team, always); else a guest:
    the one listed person of that surname with a jersey on this team, else the one anywhere, else a new person with
    no jersey. previous ({(number, surname): person id}, from the game's last load) keeps a player no rule finds on
    the person he got then, instead of a new one at every load."""
    f, g = feed_game, game_json
    gid, date = f["id"], f["date"]
    season, listed, opp = store.season_of(date), not roster.get("unlisted"), f.get("opponent")
    fh, gh = f.get("highlights") or [], g.get("highlights") or []
    if len(fh) != len(gh):
        raise LoadError(f"game.json has {len(gh)} highlights, the feed {len(fh)}; build the site again")
    for n, (a, b) in enumerate(zip(fh, gh), 1):
        if (a["type"], a.get("team"), a["t"]) != (b["type"], b.get("team"), b["t"]):
            raise LoadError(f"highlight {n} differs between game.json and the feed; build the site again")

    people = list(people)
    by_id = {p["id"]: p for p in people}
    holder = {(j["team"], j["number"]): p for p in people for j in p.get("jerseys") or []}
    surnames = {r["number"]: r["surname"] for r in roster_rows(team, roster)}
    guests = {int(k): v for k, v in (g.get("guests") or {}).items()}
    new, refs = [], {}

    def one(found):
        return found[0] if len(found) == 1 else None

    def person_for(number, name):
        p = holder.get((team, number))
        if p and (not listed or name in (p["name"], surnames.get(number))):
            return p
        if listed and name:
            named = [q for q in people if q.get("listed", True) and q["name"] == name]
            p = one([q for q in named if any(j["team"] == team for j in q.get("jerseys") or [])]) or one(named)
            if p:
                return p
        p = by_id.get((previous or {}).get((number, name)))
        if p:
            return p
        p = _person_item({"id": store.new_person_id(by_id), "name": name if listed else "", "listed": listed,
                          "jerseys": {}})
        people.append(p)
        new.append(p)
        by_id[p["id"]] = p
        return p

    def ref(number, name=None):
        """The person ref of the number worn in this game; name: the surname the feed gives it (else the game's guest
        in that number, else the roster's)."""
        number = int(number)
        if number not in refs:
            if name is None:
                name = guests.get(number) or surnames.get(number, "")
            p = person_for(number, name)
            refs[number] = {"id": p["id"], "number": number, "name": (name or p["name"]) if listed else ""}
        return refs[number]

    players = f.get("players") or []
    wore = {}
    for p in players:
        r = ref(p["number"], p.get("name") or "")
        if r["id"] in wore:
            raise LoadError(f"#{wore[r['id']]} and #{p['number']} resolve to the same person {r['id']}")
        wore[r["id"]] = p["number"]

    goals, assists, penalties = collections.Counter(), collections.Counter(), collections.Counter()
    highlights, clips = [], []
    for n, (h, src) in enumerate(zip(fh, gh), 1):
        ours = h["type"] == "goal" and h.get("team") == "for"      # an against goal's numbers are the opponents'
        scorer = ref(src["scorer"]) if ours and src.get("scorer") is not None else None
        helpers = [ref(x) for x in src.get("assists") or []] if ours else []
        player = ref(h["player"]["number"], h["player"].get("name") or "") if h.get("player") else None
        on_ice = [ref(x["number"], x.get("name") or "") for x in h.get("on_ice") or []]
        if scorer:
            goals[scorer["id"]] += 1
        for a in helpers:
            assists[a["id"]] += 1
        if player and h["type"] == "penalty":
            penalties[player["id"]] += 1
        shared = {"id": f"{team}/{gid}/{n:02d}", "team": team, "game": gid, "date": date, "opponent": opp,
                  "type": h["type"], "side": h.get("team"), "title": h.get("title"), "period": h.get("period"),
                  "t_in_period": h.get("t_in_period"), "clip_url": h.get("clip_url"), "poster_url": h.get("poster_url"),
                  "note": h.get("note")}
        item = {**store.highlight_key(team, gid, n), "kind": "highlight", **shared, "season": season, "n": n,
                "t": h["t"], "scorer": scorer, "assists": helpers, "player": player, "on_ice": on_ice}
        if listed:
            item.update(g2pk=store.CLIPS_BY_DATE, g2sk=store.by_date(date, team, gid, f"{n:02d}"))
        highlights.append(item)
        parts = {}
        for part, rs in (("scored", [scorer] if scorer else []), ("assisted", helpers),
                         ("penalised", [player] if player else []), ("on_ice", on_ice)):
            for r in rs:
                if part not in parts.setdefault(r["id"], []):
                    parts[r["id"]].append(part)
        clips += [{**store.person_clip_key(pid, date, team, gid, n), "kind": "person_clip", "parts": ps, **shared}
                  for pid, ps in parts.items()]

    shifts = collections.defaultdict(list)
    for s in f.get("shifts") or []:
        shifts[int(s["number"])].append({k: v for k, v in s.items() if k != "number"})
    positions = (g.get("positions") or {}).get("players") or {}
    per_player = []
    for p in players:
        r = refs[int(p["number"])]
        pid, num = r["id"], r["number"]
        pg = {**store.player_game_key(team, gid, pid), "kind": "player_game",
              "g1pk": store.person_pk(pid), "g1sk": store.person_games_sk(date, team, gid),
              "person": pid, "team": team, "game": gid, "date": date, "season": season, "opponent": opp,
              "rink": f.get("rink"), "result": (f.get("score") or {}).get("result"), "number": num, "name": r["name"],
              "sub": bool(p.get("sub")), "lada_player_id": p.get("lada_player_id"), **{k: p.get(k) for k in STATS},
              "goals": goals[pid], "assists": assists[pid], "penalties": penalties[pid],
              "positioning": positions.get(str(num))}
        if listed:
            pg.update(g2pk=store.season_pk(season), g2sk=store.by_date(date, team, gid, pid))
        per_player += [pg, {**store.shifts_key(team, gid, pid), "kind": "shifts", "person": pid, "number": num,
                            "shifts": shifts.get(num, [])}]

    kills = [{"period": k.get("period"), "start": k.get("start"), "end": k.get("end"),
              "player": ref(k["player"]["number"], k["player"].get("name") or "") if k.get("player") else None}
             for k in f.get("penalty_kills") or []]
    game = {**store.game_key(team, gid), "kind": "game", "team": team, "id": gid, "date": date, "season": season,
            **{k: f.get(k) for k in ("title", "subtitle", "time", "rink")}, "opponent": opp,
            "lada_game_id": f.get("lada_game_id"), "sportninja_id": g.get("sportninja_id"),
            **{k: f.get(k) for k in ("goals_on_video", "score", "shots", "periods")}, "penalty_kills": kills,
            "stoppages": f.get("stoppages") or [], "video_url": f.get("video_url"),
            "video_ends_early": bool(f.get("video_ends_early")), "page_url": f.get("page_url"),
            "feed_url": _feed_url(f.get("page_url"), gid), "highlights": len(fh)}
    if listed:
        game.update(g2pk=store.GAMES_BY_DATE, g2sk=store.by_date(date, team, gid))
    return [game, *per_player, *highlights, *clips], new


def update_team(table, team, roster):
    """Write the team item: names and `listed` from the roster, games / record / updated from its game items."""
    k = store.game_key(team, "")
    games = table.query(k["pk"], sk_prefix=k["sk"], consistent=True)   # the game just written among them
    results = collections.Counter((g.get("score") or {}).get("result") for g in games)
    item = {**store.team_key(team), "kind": "team", "team": team,
            "name": roster.get("team_name") or roster["team"], "short_name": roster.get("team_short") or roster["team"],
            "lada_team_id": roster.get("lada_team_id"), "listed": not roster.get("unlisted"), "games": len(games),
            "record": {"w": results["W"], "l": results["L"], "t": results["T"]},
            "updated": max((g["date"] for g in games), default=None)}
    table.put_many([item])
    return item


def load_game(table, repo, team, game, sync=True):
    """Load one game: (sync: every roster into the persons first, so neither a new row of this team nor a guest from
    another is made a person of his own before his roster row is), its items from its two files, the persons they
    needed; then the old items of the game that the new ones don't replace go, the new ones are written, the game
    item last, and the team item is brought up to date. A sync without overrides undoes no merge or first name."""
    roster = _read(repo, "teams", team, "roster.json")
    feed = _read(repo, "docs", team, "api", "games", f"{game}.json")
    gj = _read(repo, "teams", team, "games", game, "game.json")
    report = sync_people(table, read_rosters(repo)) if sync else []
    # consistent reads: a person sync_people made a moment ago and an ordinary read missed would be made again, with
    # a second id that is then permanent
    old = table.query(store.game_pk(team, game), consistent=True)
    previous = {(i["number"], i["name"]): i["person"] for i in old if i.get("kind") == "player_game"}
    items, new = game_items(feed, gj, team, roster, table.query(PERSONS_PK, consistent=True), previous)
    stale = {(i["pk"], i["sk"]) for i in old}
    for h in old:
        if h.get("kind") == "highlight":
            for r in [h.get("scorer"), h.get("player"), *(h.get("assists") or []), *(h.get("on_ice") or [])]:
                if r:
                    k = store.person_clip_key(r["id"], h["date"], team, game, h["n"])
                    stale.add((k["pk"], k["sk"]))
    stale -= {(i["pk"], i["sk"]) for i in items}
    table.put_many(new)
    # the person clips first: they are found through the game's old highlights, so with those gone a load cut off here
    # would leave them behind for good
    here = store.game_pk(team, game)
    table.delete_many([{"pk": pk, "sk": sk} for pk, sk in sorted(stale, key=lambda k: (k[0] == here, k))])
    table.put_many([i for i in items if i["kind"] != "game"])
    table.put_many([i for i in items if i["kind"] == "game"])
    update_team(table, team, roster)
    report += [f"made {p['id']} {p['name'] or '(no name)'}: no jersey, a player of {team}/{game}" for p in new]
    kinds = collections.Counter(i["kind"] for i in items)
    report.append(f"{team}/{game}: {kinds['player_game']} players, {kinds['highlight']} highlights, "
                  f"{kinds['person_clip']} person clips" + (f", {len(stale)} old items removed" if stale else ""))
    return report


def _why(e):
    """A failure in words that name no person: a LoadError's message, else the exception's type and where it rose."""
    if isinstance(e, LoadError):
        return str(e)
    tb = traceback.extract_tb(e.__traceback__)
    return type(e).__name__ + (f" at {os.path.basename(tb[-1].filename)}:{tb[-1].lineno}" if tb else "")


def load_all(table, repo, overrides=None):
    """Every roster into the persons, then every game that has its game.json and its feed file, oldest first; a game
    that fails is reported (team/game and why, no names) and the rest go on. Returns the report."""
    rosters = read_rosters(repo)
    report = sync_people(table, rosters, overrides)
    games = []
    for team in rosters:
        gdir = os.path.join(repo, "teams", team, "games")
        for gid in sorted(os.listdir(gdir)) if os.path.isdir(gdir) else []:
            if not os.path.isfile(os.path.join(gdir, gid, "game.json")):
                continue
            if os.path.isfile(os.path.join(repo, "docs", team, "api", "games", f"{gid}.json")):
                games.append((gid, team))
            else:
                report.append(f"skipped {team}/{gid}: no feed file yet (build the site)")
    loaded = 0
    for gid, team in sorted(games):
        try:
            report += load_game(table, repo, team, gid, sync=False)
            loaded += 1
        except Exception as e:      # one bad game must not stop the rest
            report.append(f"FAILED {team}/{gid}: {_why(e)}")
    have = set(games)
    for team, roster in rosters.items():
        k = store.game_key(team, "")
        report += [f"note: {team}/{g['id']} is in the table but not in the repo; left as it is"
                   for g in table.query(k["pk"], sk_prefix=k["sk"]) if (g["id"], team) not in have]
        update_team(table, team, roster)
    report.append(f"{loaded} of {len(games)} games loaded")
    return report


def open_table(name, profile):
    """The real table through `profile`; with no name, the one the API's stack made (its TableName output)."""
    import boto3
    session = boto3.Session(profile_name=profile, region_name=REGION)
    if not name:
        stack = session.client("cloudformation").describe_stacks(StackName=STACK)["Stacks"][0]
        name = {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}["TableName"]
    return store.Table(name, session=session)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd, what in (("people", "make the persons agree with the rosters"), ("game", "load one game"),
                      ("all", "persons, then every game")):
        p = sub.add_parser(cmd, help=what)
        if cmd == "game":
            p.add_argument("team", help="a folder in teams/, e.g. y")
            p.add_argument("game", help="the game's id, e.g. 2026-12-07-vs-br")
        else:
            p.add_argument("--overrides", metavar="FILE",
                           help='JSON: "same_person", "first_names" (see the top of the file)')
        p.add_argument("--dry-run", action="store_true",
                       help="run against an in-memory copy of the table's persons; print the report; write nothing")
        p.add_argument("--table", metavar="NAME", help=f"default: the TableName output of the stack {STACK}")
        p.add_argument("--profile", default=os.environ.get("LADA_AWS_PROFILE") or "lada-deploy",
                       help="the AWS CLI profile (default: $LADA_AWS_PROFILE, else lada-deploy)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    overrides = _read(a.overrides) if getattr(a, "overrides", None) else None
    table = real = open_table(a.table, a.profile)
    if a.dry_run:
        table = store.FakeTable()
        table.put_many(real.query(PERSONS_PK))
        stored = len(table.items)
    try:
        report = sync_people(table, read_rosters(ROOT), overrides) if a.cmd == "people" else \
            load_game(table, ROOT, a.team, a.game) if a.cmd == "game" else load_all(table, ROOT, overrides)
    except LoadError as e:
        sys.exit(f"{a.team}/{a.game}: {e}" if a.cmd == "game" else str(e))
    for line in report:
        print(line)
    if a.dry_run:
        kinds = collections.Counter(i["kind"] for i in table.items.values())
        print(f"dry run, nothing written; items by kind (persons include the {stored} stored):")
        for kind, count in sorted(kinds.items()):
            print(f"  {kind}: {count}")


if __name__ == "__main__":
    main()
