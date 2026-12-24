"""Tests of pipeline/load_db.py against store.FakeTable, with the repo's real rosters, game files and feed files as
fixtures (read only). No network, no AWS."""
import collections
import copy
import json
import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _p in (os.path.join(ROOT, "api"), os.path.join(ROOT, "pipeline")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import load_db  # noqa: E402
import store  # noqa: E402

Y_GAME = ("y", "2026-12-07-vs-br")
GUEST_GAMES = [("bt", "2026-11-14-vs-cp"), ("df", "2026-10-18-vs-rn")]


def read(*path):
    with open(os.path.join(ROOT, *path), encoding="utf-8") as f:
        return json.load(f)


def feed(team, game):
    return read("docs", team, "api", "games", f"{game}.json")


def game_json(team, game):
    return read("teams", team, "games", game, "game.json")


@pytest.fixture(scope="module")
def rosters():
    return load_db.read_rosters(ROOT)


def persons(table):
    return table.query(load_db.PERSONS_PK)


def holders(table):
    return {(j["team"], j["number"]): p["id"] for p in persons(table) for j in p["jerseys"]}


def changes(report):
    return [line for line in report if line.startswith(("made", "changed", "merged"))]


def synced(rosters, overrides=None):
    t = store.FakeTable()
    load_db.sync_people(t, rosters, overrides)
    return t


def surnames_in(rosters):
    return {s for r in rosters.values() for part in ("skaters", "subs", "goalies")
            for s in (r.get(part) or {}).values() if s}


# ---- persons ----------------------------------------------------------------------------------------------------
def test_people_sync_is_idempotent(rosters):
    t = store.FakeTable()
    first = load_db.sync_people(t, rosters)
    assert first and all(line.startswith("made") for line in changes(first))
    before = copy.deepcopy(t.items)
    again = load_db.sync_people(t, rosters)
    assert changes(again) == []
    assert t.items == before


def test_person_count_follows_the_rule(rosters):
    """One person per (number, surname) on the listed teams, a second number joining its primary, and one per number
    on an unlisted team."""
    listed, unlisted = set(), 0
    for team, r in rosters.items():
        aliases = {int(k) for k in (r.get("aliases") or {})}
        for part in ("skaters", "subs", "goalies"):
            for k, s in (r.get(part) or {}).items():
                if r.get("unlisted"):
                    unlisted += 1
                elif int(k) not in aliases:
                    listed.add((int(k), s))
    assert len(persons(synced(rosters))) == len(listed) + unlisted


def test_a_person_on_two_teams_is_one_person(rosters):
    t = synced(rosters)
    h = holders(t)
    by_row = collections.defaultdict(set)                                       # (number, surname) -> persons
    teams_of = collections.defaultdict(set)
    for team, r in rosters.items():
        if r.get("unlisted"):
            continue
        for row in load_db.roster_rows(team, r):
            if row["alias_of"] is None:
                by_row[(row["number"], row["surname"])].add(h[(team, row["number"])])
                teams_of[(row["number"], row["surname"])].add(team)
    assert all(len(ids) == 1 for ids in by_row.values())
    assert len({next(iter(ids)) for ids in by_row.values()}) == len(by_row)      # and different rows, different persons
    assert any(len(teams) > 1 for teams in teams_of.values()), "the rosters should have someone on two teams"
    assert len({h[(t2, 12)] for t2 in ("tk", "bt", "df", "y")}) == 1
    for team, r in rosters.items():                                              # a second number is the same person
        for second, primary in (r.get("aliases") or {}).items():
            assert h[(team, int(second))] == h[(team, int(primary))]
    for p in persons(t):
        assert set(p) >= {"id", "name", "first_name", "listed", "jerseys"}
        assert {k: p[k] for k in ("pk", "sk")} == store.person_key(p["id"])


def test_a_team_unlisted_after_its_load_stops_the_sync(rosters):
    """Its persons carry names in the table: nothing is written until they are settled by hand."""
    t = store.FakeTable()
    load_db.sync_people(t, rosters)
    team = next(team for team, r in rosters.items() if not r.get("unlisted"))
    before = persons(t)
    with pytest.raises(load_db.LoadError, match="unlisted"):
        load_db.sync_people(t, {**rosters, team: {**rosters[team], "unlisted": True}})
    assert persons(t) == before


def test_unlisted_team_persons_are_nameless_unlisted_and_unjoined(rosters):
    t = synced(rosters)
    by_id = {p["id"]: p for p in persons(t)}
    team = next(team for team, r in rosters.items() if r.get("unlisted"))
    rows = load_db.roster_rows(team, rosters[team])
    ids = {holders(t)[(team, row["number"])] for row in rows}
    assert len(ids) == len(rows)
    for pid in ids:
        p = by_id[pid]
        assert p["name"] == "" and p["listed"] is False and p["first_name"] is None
        assert [j["team"] for j in p["jerseys"]] == [team]


def test_overrides_merge_and_first_names(rosters):
    t = synced(rosters)
    h = holders(t)
    keep, gone = h[("bt", 24)], h[("bt", 25)]
    assert keep != gone
    overrides = {"same_person": [[["bt", 24], ["bt", 25]]], "first_names": {"y/12": "First"}}
    report = load_db.sync_people(t, rosters, overrides)
    assert any(line.startswith("merged") for line in report)
    h2 = holders(t)
    assert h2[("bt", 24)] == h2[("bt", 25)] == keep
    by_id = {p["id"]: p for p in persons(t)}
    assert gone in by_id and by_id[gone]["jerseys"] == []                        # never deleted
    assert by_id[h2[("tk", 12)]]["first_name"] == "First"                        # one person, so on every team
    others = [p for p in by_id.values() if p["id"] != h2[("y", 12)]]
    assert all(p["first_name"] is None for p in others)
    before = copy.deepcopy(t.items)
    assert changes(load_db.sync_people(t, rosters, overrides)) == []
    assert changes(load_db.sync_people(t, rosters)) == []                       # without overrides, nothing undone
    assert t.items == before


def test_override_merge_from_scratch_keeps_one_name(rosters):
    """Rows of different surnames merged on the first sync: one person, the first row's surname, which later syncs
    without the override leave alone."""
    t = synced(rosters, {"same_person": [[["tk", 31], ["df", 31]]]})
    h = holders(t)
    assert h[("tk", 31)] == h[("df", 31)]
    p = next(p for p in persons(t) if p["id"] == h[("tk", 31)])
    assert p["name"] == rosters["tk"]["skaters"]["31"]
    before = copy.deepcopy(t.items)
    assert changes(load_db.sync_people(t, rosters)) == []
    assert t.items == before


def test_override_rows_that_cannot_merge_are_reported(rosters):
    unlisted = next(team for team, r in rosters.items() if r.get("unlisted"))
    number = int(next(iter(rosters[unlisted]["skaters"])))
    t = store.FakeTable()
    report = load_db.sync_people(t, rosters, {"same_person": [[["y", 4], [unlisted, number]], [["y", 4], ["y", 999]]],
                                              "first_names": {f"{unlisted}/{number}": "X", "y/999": "X"}})
    assert sum(line.startswith("override:") for line in report) == 4
    assert not any(line.startswith("merged") for line in report)


# ---- one game ---------------------------------------------------------------------------------------------------
def loaded(*games):
    t = store.FakeTable()
    for team, game in games:
        load_db.load_game(t, ROOT, team, game)
    return t


def get(t, key):
    return t.get(key["pk"], key["sk"])


def game_items_of(t, team, game):
    """The game item and the items under the game's partition."""
    return get(t, store.game_key(team, game)), t.query(store.game_pk(team, game))


def test_load_game_kinds_counts_and_keys():
    team, game = Y_GAME
    f, gj = feed(team, game), game_json(team, game)
    t = loaded(Y_GAME)
    g, items = game_items_of(t, team, game)
    kinds = collections.Counter(i["kind"] for i in items)
    assert kinds == {"player_game": len(f["players"]), "shifts": len(f["players"]), "highlight": len(f["highlights"])}
    assert g["id"] == game and g["team"] == team and g["highlights"] == len(f["highlights"])
    assert g["season"] == store.season_of(f["date"]) and g["sportninja_id"] == gj["sportninja_id"]
    assert g["g2pk"] == store.GAMES_BY_DATE and g["g2sk"] == f"{f['date']}#{team}#{game}"
    assert g["page_url"] == f["page_url"] and g["feed_url"].endswith(f"/api/games/{game}.json")
    assert get(t, store.team_key(team))["games"] == 1

    pgs = [i for i in items if i["kind"] == "player_game"]
    assert sorted(i["number"] for i in pgs) == sorted(p["number"] for p in f["players"])
    for i in pgs:
        assert {k: i[k] for k in ("pk", "sk")} == store.player_game_key(team, game, i["person"])
        assert i["g1pk"] == store.person_pk(i["person"]) and i["g1sk"] == store.person_games_sk(i["date"], team, game)
        assert i["g2pk"] == store.season_pk(i["season"]) and i["g2sk"] == f"{i['date']}#{team}#{game}#{i['person']}"
        assert i["result"] == f["score"]["result"]
        fp = next(p for p in f["players"] if p["number"] == i["number"])
        assert i["toi"] == fp["toi"] and i["shifts"] == fp["shifts"] and i["name"] == fp["name"]
        assert i["positioning"] == gj["positions"]["players"][str(i["number"])]
    for i in items:
        if i["kind"] == "shifts":
            assert {k: i[k] for k in ("pk", "sk")} == store.shifts_key(team, game, i["person"])
            assert len(i["shifts"]) == sum(s["number"] == i["number"] for s in f["shifts"])
        if i["kind"] == "highlight":
            assert {k: i[k] for k in ("pk", "sk")} == store.highlight_key(team, game, i["n"])
            assert i["id"] == f"{team}/{game}/{i['n']:02d}" and i["side"] == f["highlights"][i["n"] - 1]["team"]
            assert i["g2pk"] == store.CLIPS_BY_DATE

    for_goals = [h for h in gj["highlights"] if h["type"] == "goal" and h.get("team") == "for"]
    assert sum(i["goals"] for i in pgs) == sum(h.get("scorer") is not None for h in for_goals)
    assert sum(i["assists"] for i in pgs) == sum(len(h.get("assists") or []) for h in for_goals)
    assert sum(i["penalties"] for i in pgs) == sum(h["type"] == "penalty" and h.get("player") is not None
                                                   for h in gj["highlights"])
    by_number = {i["number"]: i for i in pgs}
    for h in for_goals:
        assert by_number[h["scorer"]]["goals"] >= 1


def test_person_clips_one_per_person_and_highlight():
    team, game = Y_GAME
    t = loaded(Y_GAME)
    _, items = game_items_of(t, team, game)
    clips = [i for i in t.items.values() if i["kind"] == "person_clip"]
    want = 0
    for h in (i for i in items if i["kind"] == "highlight"):
        refs = {r["id"]: r for r in [h["scorer"], h["player"], *h["assists"], *h["on_ice"]] if r}
        want += len(refs)
        for pid in refs:
            key = store.person_clip_key(pid, h["date"], team, game, h["n"])
            c = get(t, key)
            assert c and c["id"] == h["id"] and c["type"] == h["type"] and c["side"] == h["side"]
            assert ("scored" in c["parts"]) == (h["scorer"] is not None and h["scorer"]["id"] == pid)
            assert ("on_ice" in c["parts"]) == any(r["id"] == pid for r in h["on_ice"])
    assert len(clips) == want


def test_against_goals_have_no_scorer():
    team, game = Y_GAME
    _, items = game_items_of(loaded(Y_GAME), team, game)
    for h in items:
        if h["kind"] == "highlight" and h["side"] != "for":
            assert h["scorer"] is None and h["assists"] == []


def test_reloading_a_game_leaves_the_same_items():
    t = loaded(Y_GAME)
    before = copy.deepcopy(t.items)
    report = load_db.load_game(t, ROOT, *Y_GAME)
    assert changes(report) == []
    assert t.items == before


def test_reloading_removes_what_the_game_no_longer_has():
    team, game = Y_GAME
    t = loaded(Y_GAME)
    before = copy.deepcopy(t.items)
    pid = next(p["id"] for p in persons(t))
    stale_clip = store.person_clip_key(pid, "2026-12-07", team, game, 9)
    t.put_many([{**store.highlight_key(team, game, 9), "kind": "highlight", "date": "2026-12-07", "n": 9,
                 "scorer": None, "player": None, "assists": [], "on_ice": [{"id": pid, "number": 1, "name": ""}]},
                {**stale_clip, "kind": "person_clip", "parts": ["on_ice"]},
                {**store.player_game_key(team, game, "pzzzzz"), "kind": "player_game", "number": 99, "name": "",
                 "person": "pzzzzz"}])
    load_db.load_game(t, ROOT, team, game)
    assert t.items == before


def test_highlights_that_do_not_pair_stop_the_load():
    team, game = Y_GAME
    f = feed(team, game)
    f["highlights"] = f["highlights"][:-1]
    with pytest.raises(load_db.LoadError):
        load_db.game_items(f, game_json(team, game), team, read("teams", team, "roster.json"), [])


@pytest.mark.parametrize("team,game", GUEST_GAMES)
def test_a_guest_is_not_the_jersey_holder(team, game):
    t = loaded((team, game))
    guests = game_json(team, game)["guests"]
    h = holders(t)
    by_id = {p["id"]: p for p in persons(t)}
    pgs = {i["number"]: i for i in t.query(store.game_pk(team, game)) if i["kind"] == "player_game"}
    for number, surname in guests.items():
        pg = pgs[int(number)]
        assert pg["person"] != h[(team, int(number))]
        assert by_id[pg["person"]]["name"] == surname and pg["name"] == surname and pg["sub"] is True
        assert [p["id"] for p in by_id.values() if p["name"] == surname] == [pg["person"]]   # the one of that surname
    assert not [p for p in by_id.values() if not p["jerseys"]]                   # the guests had jerseys elsewhere


def test_an_unfound_guest_keeps_the_person_of_the_last_load(rosters):
    """A guest whose surname two persons share is found by no rule: the first load makes him a person, a reload
    (previous) keeps that one instead of making another."""
    team, game = GUEST_GAMES[0]
    number, surname = next(iter(game_json(team, game)["guests"].items()))
    people = persons(synced(rosters))
    twins = [p for p in people if p["name"] == surname]
    people += [{**twins[0], "id": "ptwin2", "sk": "ptwin2", "jerseys": []}]
    args = (feed(team, game), game_json(team, game), team, rosters[team])
    items, new = load_db.game_items(*args, people)
    assert len(new) == 1 and new[0]["jerseys"] == [] and new[0]["name"] == surname and new[0]["listed"] is True
    _, again = load_db.game_items(*args, people)
    assert again[0]["id"] != new[0]["id"]                                        # without previous: another one
    pg = next(i for i in items if i["kind"] == "player_game" and i["number"] == int(number))
    items2, none = load_db.game_items(*args, people + new, {(int(number), surname): new[0]["id"]})
    assert none == [] and pg in items2


def test_unlisted_team_game_has_no_g2_keys(rosters):
    team = next(team for team, r in rosters.items() if r.get("unlisted"))
    game = sorted(os.listdir(os.path.join(ROOT, "teams", team, "games")))[0]
    t = loaded((team, game))
    items = [i for i in t.items.values() if i["kind"] != "person"]
    assert items and not [i for i in items if "g2pk" in i or "g2sk" in i]
    assert all(i["name"] == "" for i in items if i["kind"] == "player_game")
    assert get(t, store.team_key(team))["listed"] is False


# ---- everything -------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def everything():
    t = store.FakeTable()
    return t, load_db.load_all(t, ROOT)


def published_games():
    out = []
    for team in load_db.read_rosters(ROOT):
        gdir = os.path.join(ROOT, "teams", team, "games")
        for game in sorted(os.listdir(gdir)) if os.path.isdir(gdir) else []:
            if os.path.isfile(os.path.join(gdir, game, "game.json")) and \
                    os.path.isfile(os.path.join(ROOT, "docs", team, "api", "games", f"{game}.json")):
                out.append((team, game))
    return out


def test_load_all_loads_every_game(everything, rosters):
    t, report = everything
    games = published_games()
    assert not [line for line in report if line.startswith("FAILED")]
    assert report[-1] == f"{len(games)} of {len(games)} games loaded"
    stored = {(i["team"], i["id"]) for i in t.items.values() if i["kind"] == "game"}
    assert stored == set(games)
    teams = {i["team"]: i for i in t.items.values() if i["kind"] == "team"}
    assert set(teams) == set(rosters)
    for team, item in teams.items():
        assert item["games"] == sum(g[0] == team for g in games)
        assert item["listed"] == (not rosters[team].get("unlisted"))
        assert sum(item["record"].values()) == item["games"]
    for i in t.items.values():                                                   # every person a ref names exists
        if i["kind"] in ("player_game", "shifts"):
            assert get(t, store.person_key(i["person"]))


def test_load_all_again_changes_nothing(everything):
    t, _ = everything
    before = copy.deepcopy(t.items)
    report = load_db.load_all(t, ROOT)
    assert changes(report) == [] and t.items == before


def test_failures_are_reported_by_team_and_game_only(tmp_path, rosters):
    """A game that can't be loaded is a line with its team/game and no one's name; the next game still loads."""
    team = "y"
    games = sorted(g for t2, g in published_games() if t2 == team)[-3:]
    (tmp_path / "teams" / team / "games").mkdir(parents=True)
    (tmp_path / "docs" / team / "api" / "games").mkdir(parents=True)
    shutil.copy(os.path.join(ROOT, "teams", team, "roster.json"), tmp_path / "teams" / team / "roster.json")
    for game in games:
        (tmp_path / "teams" / team / "games" / game).mkdir()
        shutil.copy(os.path.join(ROOT, "teams", team, "games", game, "game.json"),
                    tmp_path / "teams" / team / "games" / game / "game.json")
        shutil.copy(os.path.join(ROOT, "docs", team, "api", "games", f"{game}.json"),
                    tmp_path / "docs" / team / "api" / "games" / f"{game}.json")
    broken_pair, broken_key = games[0], games[1]
    f = feed(team, broken_pair)
    f["highlights"] = f["highlights"][1:]
    (tmp_path / "docs" / team / "api" / "games" / f"{broken_pair}.json").write_text(json.dumps(f), encoding="utf-8")
    f = feed(team, broken_key)
    del f["date"]
    (tmp_path / "docs" / team / "api" / "games" / f"{broken_key}.json").write_text(json.dumps(f), encoding="utf-8")

    t = store.FakeTable()
    report = load_db.load_all(t, str(tmp_path))
    failed = [line for line in report if line.startswith("FAILED")]
    assert len(failed) == 2
    assert failed[0].startswith(f"FAILED {team}/{broken_pair}: ")
    assert failed[1].startswith(f"FAILED {team}/{broken_key}: ")
    names = surnames_in(rosters) | {s for g in games for s in (game_json(team, g).get("guests") or {}).values()}
    for line in failed:
        assert not [n for n in names if n in line]
    assert report[-1] == f"1 of {len(games)} games loaded"
    assert {i["id"] for i in t.items.values() if i["kind"] == "game"} == {games[2]}


# ---- the command line -------------------------------------------------------------------------------------------
def test_dry_run_writes_nothing(monkeypatch, capsys, rosters):
    real = synced(rosters)
    before = copy.deepcopy(real.items)
    monkeypatch.setattr(load_db, "open_table", lambda name, profile: real)
    load_db.main(["game", *Y_GAME, "--dry-run"])
    out = capsys.readouterr().out
    assert real.items == before
    assert "dry run, nothing written" in out and f"player_game: {len(feed(*Y_GAME)['players'])}" in out
    assert f"person: {len(persons(real))}" in out


class Lagging(store.FakeTable):
    """DynamoDB as it may behave: a read that isn't strongly consistent misses everything written since `lag()`."""

    def lag(self):
        self.seen = set(self.items)

    def query(self, *a, consistent=False, **kw):
        rows = super().query(*a, consistent=consistent, **kw)
        return rows if consistent or not hasattr(self, "seen") else [r for r in rows if (r.get("pk"), r.get("sk")) in self.seen]


def test_a_load_that_reads_back_its_own_writes_makes_nobody_twice():
    t = Lagging()
    t.lag()                                       # every write of this load is invisible to an ordinary read
    load_db.load_game(t, ROOT, *Y_GAME)
    jerseys = [(j["team"], j["number"]) for p in t.items.values() if p.get("kind") == "person" for j in p["jerseys"]]
    assert len(jerseys) == len(set(jerseys))
    held = set(jerseys)
    alone = [p for p in t.items.values() if p.get("kind") == "person" and not p["jerseys"]]
    assert len(alone) == len(game_json(*Y_GAME).get("guests") or {}) and held
    assert t.get(**store.team_key(Y_GAME[0]))["games"] == 1


def test_a_load_cut_off_while_removing_leaves_no_clip_behind():
    team, game = Y_GAME
    t = loaded(Y_GAME)
    before = copy.deepcopy(t.items)
    pid = next(p["id"] for p in persons(t))
    t.put_many([{**store.highlight_key(team, game, 9), "kind": "highlight", "date": "2026-12-07", "n": 9, "scorer": None,
                 "player": None, "assists": [], "on_ice": [{"id": pid, "number": 1, "name": ""}]},
                {**store.person_clip_key(pid, "2026-12-07", team, game, 9), "kind": "person_clip", "parts": ["on_ice"]}])
    whole = t.delete_many

    def cut_off(keys):
        whole(keys[:1])
        raise OSError("the line dropped")
    t.delete_many = cut_off
    with pytest.raises(OSError):
        load_db.load_game(t, ROOT, team, game)
    t.delete_many = whole
    load_db.load_game(t, ROOT, team, game)
    assert t.items == before
