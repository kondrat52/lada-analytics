"""Votes (api/CONTRACT.md "Votes"): a signed-in caller likes or dislikes a clip, the counts are public, the actor is
never served. Over test_app's made-up dataset, its clips named as the pipeline names them, in a store.FakeTable, with
sign-in faked as in test_auth. Last, store.Table on the wire: boto3 serializes each request and parses each answer
as it would against DynamoDB, but every answer is given here. No network, no AWS.
"""
import base64
import copy
import datetime
import itertools
import json
import os
import random
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (HERE, os.path.dirname(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import app                       # noqa: E402
import auth                      # noqa: E402
import store                     # noqa: E402
import test_app as data          # noqa: E402  the dataset, its helpers and get()
from test_auth import Lada, token   # noqa: E402

AX, BQ, OWL, A, H = data.AX, data.BQ, data.OWL, data.A, data.H
G1, G2, G3, G4, G5, G6 = data.G1, data.G2, data.G3, data.G4, data.G5, data.G6
NOW = 1_800_000_000
SID, SID2, SID3, GID = "8675309", "5550123", "4040404", "gid-zx81"      # LADA player ids, an account's gid
ZERO = {"likes": 0, "dislikes": 0}
VOTE_PATH = f"/api/v1/me/votes/{AX}/{G3}/goal-1"


def named(items):
    """The dataset's clips named as the pipeline names them, "<type>-<k>" in game order ("goal-3"), not by place:
    a clip's name is what its votes hang on."""
    names, seen = {}, {}
    for h in sorted((i for i in items if i["kind"] == "highlight"), key=lambda h: (h["team"], h["game"], h["n"])):
        k = seen[(h["team"], h["game"], h["type"])] = seen.get((h["team"], h["game"], h["type"]), 0) + 1
        names[h["id"]] = f"{h['type']}-{k}"
    for i in items:
        if i["kind"] in ("highlight", "person_clip"):
            i["clip_url"] = f"{i['clip_url'].rsplit('/', 1)[0]}/{names[i['id']]}.mp4"
    return items


def make_table(games=data.GAMES):
    t = store.FakeTable()
    t.put_many(data.team_items() + data.person_items() + named([i for g in games for i in data.game_items(*g)]))
    return t


@pytest.fixture(autouse=True)
def forget():
    auth._checked.clear()


@pytest.fixture
def lada(monkeypatch):
    fake = Lada()
    monkeypatch.setattr(auth, "lada_status", fake)
    monkeypatch.setattr(auth.time, "time", lambda: NOW)
    return fake


def at(k):
    """The time of the k-th write (from 0) under the clock fixture."""
    t = datetime.datetime(2026, 12, 8, 10, 0, tzinfo=datetime.timezone.utc) + datetime.timedelta(minutes=k)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def clock(monkeypatch):
    ticks = itertools.count()
    monkeypatch.setattr(app, "_now", lambda: at(next(ticks)))


@pytest.fixture
def table(lada, clock):
    return make_table()


def tok(sid=SID, gid="gid-1"):
    """A LADA token of one account; sid None: a token without one."""
    return token({**({"sid": sid} if sid else {}), "gid": gid, "tpd": json.dumps({"77": 4242}), "exp": NOW + 3600})


def put_raw(table, who, team, game, clip, body):
    return app.route(table, f"/api/v1/me/votes/{team}/{game}/{clip}", {}, who, "PUT", body)


def put(table, who, team, game, clip, value):
    return put_raw(table, who, team, game, clip, json.dumps({"value": value}))


def delete(table, who, team, game, clip):
    return app.route(table, f"/api/v1/me/votes/{team}/{game}/{clip}", {}, who, "DELETE")


def ok(answer):
    status, body = answer
    assert status == 200, body
    data.no_keys(body)
    return body


def stored(table, key):
    return table.items.get((key["pk"], key["sk"]))


def vote_items(table):
    return [i for i in table.items.values() if i.get("kind") == "vote"]


def sums(table):
    """Each clip's (likes, dislikes) summed from the vote items; clips without a vote left out."""
    out = {}
    for v in vote_items(table):
        k = (v["team"], v["game"], v["clip"])
        likes, dislikes = out.get(k, (0, 0))
        out[k] = (likes + (v["value"] == 1), dislikes + (v["value"] == -1))
    return out


def counts(table):
    """Each clip's stored (likes, dislikes); clips at zero left out."""
    return {(c["team"], c["game"], c["clip"]): (c["likes"], c["dislikes"]) for c in table.items.values()
            if c.get("kind") == "votes" and (c["likes"], c["dislikes"]) != (0, 0)}


def consistent(table):
    assert counts(table) == sums(table)


# ---- voting -----------------------------------------------------------------------------------------------------
def test_like_same_again_change_and_delete(table):
    me, clip = tok(), (AX, G3, "goal-3")
    liked = ok(put(table, me, *clip, 1))
    assert liked == {"vote": {"team": AX, "game": G3, "clip": "goal-3", "value": 1, "at": at(0)},
                     "votes": {"likes": 1, "dislikes": 0}}
    assert stored(table, store.vote_key(SID, *clip)) == {
        **store.vote_key(SID, *clip), "kind": "vote", "actor": SID, "team": AX, "game": G3, "clip": "goal-3",
        "value": 1, "at": at(0)}
    assert stored(table, store.votes_key(*clip)) == {
        **store.votes_key(*clip), **store.votes_index(*clip), "kind": "votes", "team": AX, "game": G3,
        "clip": "goal-3", "likes": 1, "dislikes": 0}
    assert ok(put(table, me, *clip, 1)) == liked                # the same value again changes nothing, not even `at`
    assert counts(table) == {clip: (1, 0)}
    assert ok(put(table, me, *clip, -1)) == {"vote": {"team": AX, "game": G3, "clip": "goal-3", "value": -1,
                                                      "at": at(1)}, "votes": {"likes": 0, "dislikes": 1}}
    assert ok(delete(table, me, *clip)) == {"vote": None, "votes": ZERO}
    assert ok(delete(table, me, *clip)) == {"vote": None, "votes": ZERO}   # also without a vote
    assert vote_items(table) == [] and counts(table) == {}


def test_dislike_and_delete_without_any_vote(table):
    assert ok(delete(table, tok(), BQ, G5, "goal-1")) == {"vote": None, "votes": ZERO}
    assert not [i for i in table.items.values() if i.get("kind") in ("vote", "votes")]    # nothing written
    assert ok(put(table, tok(), BQ, G5, "goal-1", -1))["votes"] == {"likes": 0, "dislikes": 1}


def test_two_actors(table):
    a, b, clip = tok(SID), tok(SID2), (AX, G3, "goal-1")
    assert ok(put(table, a, *clip, 1))["votes"] == {"likes": 1, "dislikes": 0}
    assert ok(put(table, b, *clip, 1))["votes"] == {"likes": 2, "dislikes": 0}
    assert ok(put(table, a, *clip, -1))["votes"] == {"likes": 1, "dislikes": 1}
    assert ok(put(table, b, *clip, 1))["votes"] == {"likes": 1, "dislikes": 1}
    assert ok(delete(table, b, *clip))["votes"] == {"likes": 0, "dislikes": 1}
    assert [v["actor"] for v in vote_items(table)] == [SID]
    consistent(table)


def test_a_token_without_sid_votes_as_g_and_its_gid(table):
    clip = (AX, G3, "goal-1")
    ok(put(table, tok(sid=None, gid=GID), *clip, 1))
    ok(put(table, tok(SID, gid=GID), *clip, -1))                # the same account's gid with a sid: the sid votes
    assert stored(table, store.vote_key(f"g:{GID}", *clip))["value"] == 1
    assert stored(table, store.vote_key(SID, *clip))["value"] == -1
    assert ok(put(table, tok(sid=None, gid=GID), *clip, -1))["votes"] == {"likes": 0, "dislikes": 2}
    consistent(table)


def test_a_random_sequence_of_votes_matches_a_model(table):
    rng = random.Random(20261208)
    voters = [tok(SID), tok(SID2), tok(SID3), tok(sid=None, gid=GID), tok(sid=None, gid="gid-c64")]
    clips = [(AX, G3, "goal-1"), (AX, G3, "moment-1"), (BQ, G5, "goal-2"), (AX, G1, "goal-4")]
    model = {}                                               # (voter, clip) -> value

    def tally(clip):
        values = [v for (_, c), v in model.items() if c == clip]
        return {"likes": values.count(1), "dislikes": values.count(-1)}

    for _ in range(400):
        who, clip, value = rng.randrange(len(voters)), rng.choice(clips), rng.choice((1, -1, None))
        body = ok(put(table, voters[who], *clip, value) if value else delete(table, voters[who], *clip))
        if value:
            model[(who, clip)] = value
        else:
            model.pop((who, clip), None)
        assert body["votes"] == tally(clip)
        assert (body["vote"] or {}).get("value") == model.get((who, clip))
        consistent(table)
    assert len(model) > 5 and {v for v in model.values()} == {1, -1}
    served = data.get(table, "/clips", {"limit": "200"})["clips"]
    assert all({(h["team"], h["game"], h["clip"]): h["votes"] for h in served}[c] == tally(c) for c in clips)


# ---- races ------------------------------------------------------------------------------------------------------
class Rival:
    """FakeTable.before_write: in the next `times` writes another request of the same caller (a second device) gets
    in first and flips his vote, taking it back if there is one, else disliking; so each of those writes loses."""

    def __init__(self, table, actor, who, clip, times):
        self.table, self.actor, self.who, self.clip, self.left, self.writes = table, actor, who, clip, times, 0

    def __call__(self):
        self.writes += 1
        if self.left:
            self.left -= 1
            self.table.before_write = None
            if stored(self.table, store.vote_key(self.actor, *self.clip)):
                ok(delete(self.table, self.who, *self.clip))
            else:
                ok(put(self.table, self.who, *self.clip, -1))
            self.table.before_write = self


def test_a_lost_race_is_tried_again_and_ends_right(table):
    clip = (AX, G3, "goal-3")
    ok(put(table, tok(SID2), *clip, 1))                      # someone else's like, which the race leaves alone
    table.before_write = rival = Rival(table, SID, tok(), clip, 1)
    body = ok(put(table, tok(), *clip, 1))
    assert rival.writes == 2 and body["vote"]["value"] == 1 and body["votes"] == {"likes": 2, "dislikes": 0}
    consistent(table)


def test_three_lost_races_are_409_and_two_are_not(table):
    clip = (BQ, G5, "goal-1")
    table.before_write = rival = Rival(table, SID, tok(), clip, 3)
    status, body = put(table, tok(), *clip, 1)
    assert status == 409 and body["error"]["code"] == "conflict"
    assert rival.writes == app.VOTE_TRIES == 3
    assert counts(table) == {clip: (0, 1)}                   # the rival's three: dislike, taken back, dislike
    consistent(table)
    table.before_write = rival = Rival(table, SID, tok(), clip, 2)
    body = ok(put(table, tok(), *clip, 1))
    assert rival.writes == 3 and body["vote"]["value"] == 1 and body["votes"] == {"likes": 1, "dislikes": 0}
    consistent(table)


def test_another_callers_vote_in_between_loses_no_race(table):
    clip = (AX, G3, "goal-2")

    def other():
        table.before_write = None
        ok(put(table, tok(SID2), *clip, -1))
    table.before_write = other
    assert ok(put(table, tok(), *clip, 1))["votes"] == {"likes": 1, "dislikes": 1}
    consistent(table)


# ---- refusals ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("team, game, clip", [
    (AX, G3, "goal-9"),                       # no such clip
    (AX, G3, "goal-3.mp4"),                   # the file name, not the clip's name
    (AX, G3, "05"),                           # the highlight's place, not its name
    (BQ, G4, "moment-1"),                     # a clip of another game
    (BQ, G3, "goal-1"),                       # that game is the other team's
    (AX, "2026-01-01-vs-zz", "goal-1"),       # no such game
    ("zz", G3, "goal-1"),                     # no such team
    (OWL, G6, "goal-1"),                      # the unlisted team's clip is there but takes no vote
])
def test_what_is_not_a_listed_clip_is_404(table, team, game, clip):
    before = copy.deepcopy(table.items)
    for status, body in (put(table, tok(), team, game, clip, 1), delete(table, tok(), team, game, clip)):
        assert status == 404 and body["error"]["code"] == "not_found", body
    assert table.items == before


@pytest.mark.parametrize("body", [
    None, "", " ", "null", "1", "-1", "[1]", '"1"', "true", "{}", '{"vote": 1}', '{"value": "1"}', '{"value": "-1"}',
    '{"value": true}', '{"value": false}', '{"value": 1.0}', '{"value": 1e0}', '{"value": -1.0}', '{"value": 0}',
    '{"value": 2}', '{"value": -2}', '{"value": null}', '{"value": [1]}', '{"value": {"n": 1}}', '{"value": NaN}',
    "{value: 1}", "not json", b"\xff\xfe\x00", b"\x80{"])
def test_a_body_that_is_no_vote_is_400(table, body):
    before = copy.deepcopy(table.items)
    status, answer = put_raw(table, tok(), AX, G3, "goal-1", body)
    assert status == 400 and answer["error"]["code"] == "bad_request" and answer["error"]["message"].startswith("body:")
    assert table.items == before


def test_other_keys_in_the_body_are_ignored_and_bytes_are_read(table):
    assert ok(put_raw(table, tok(), AX, G3, "goal-1", '{"value": -1, "why": "offside"}'))["vote"]["value"] == -1
    assert ok(put_raw(table, tok(), AX, G3, "goal-1", b'{"value": 1}'))["vote"]["value"] == 1


@pytest.mark.parametrize("method, path", [("PUT", VOTE_PATH), ("DELETE", VOTE_PATH), ("GET", "/me/votes")])
def test_no_sign_in_is_401_lada_down_is_503_and_nothing_is_written(table, lada, method, path):
    ok(put(table, tok(SID2), AX, G3, "goal-1", 1))           # a vote there, someone else's
    before, calls = copy.deepcopy(table.items), len(lada.calls)
    for header in (None, "", "Bearer ", "nonsense"):
        status, body = app.route(table, path, {}, header, method, '{"value": -1}')
        assert status == 401 and body["error"]["code"] == "unauthorized"
    assert len(lada.calls) == calls                          # refused without asking LADA
    lada.default = 401
    assert app.route(table, path, {}, tok(), method, '{"value": -1}')[0] == 401
    lada.default = 500
    status, body = app.route(table, path, {}, tok(), method, '{"value": -1}')
    assert status == 503 and body["error"]["code"] == "lada_unavailable"
    assert table.items == before


def test_the_actor_is_in_no_answer(table):
    a, g = tok(SID), tok(sid=None, gid=GID)
    answers = [put(table, a, AX, G3, "goal-3", 1), put(table, g, AX, G3, "goal-3", -1),
               put(table, a, AX, G3, "goal-3", 1), put(table, g, BQ, G5, "goal-1", 1),
               delete(table, g, AX, G3, "goal-3"), delete(table, a, BQ, G4, "goal-1"),
               app.route(table, "/me/votes", {}, a), app.route(table, "/me/votes", {}, g)]
    answers += [app.route(table, path, query) for path, query in [
        (f"/games/{AX}/{G3}", {}), ("/clips", {}), (f"/players/{A}/clips", {}), ("/opponents/BQ", {"team": AX}),
        ("/clips/top", {})]]
    assert [status for status, _ in answers] == [200] * len(answers)
    text = json.dumps([body for _, body in answers])
    for secret in (SID, GID, "g:", "actor", store.voter_pk("")):
        assert secret not in text


# ---- the caller's votes -----------------------------------------------------------------------------------------
def test_my_votes_are_mine_newest_first_and_filtered(table):
    me = tok()
    ok(put(table, me, AX, G3, "goal-1", 1))                  # at(0)
    ok(put(table, tok(SID2), AX, G3, "goal-2", 1))           # at(1), someone else's
    ok(put(table, me, BQ, G5, "goal-2", -1))                 # at(2)
    ok(put(table, me, AX, G1, "moment-1", 1))                # at(3)
    ok(put(table, me, AX, G3, "goal-4", -1))                 # at(4)
    ok(put(table, me, AX, G3, "goal-1", -1))                 # at(5): a change makes it the newest
    ok(put(table, me, AX, G3, "goal-4", -1))                 # the same again: still at(4)

    def mine(**query):
        return ok(app.route(table, "/me/votes", query, me))["votes"]
    assert mine() == [{"team": AX, "game": G3, "clip": "goal-1", "value": -1, "at": at(5)},
                      {"team": AX, "game": G3, "clip": "goal-4", "value": -1, "at": at(4)},
                      {"team": AX, "game": G1, "clip": "moment-1", "value": 1, "at": at(3)},
                      {"team": BQ, "game": G5, "clip": "goal-2", "value": -1, "at": at(2)}]
    assert [(v["game"], v["clip"]) for v in mine(team=AX)] == [(G3, "goal-1"), (G3, "goal-4"), (G1, "moment-1")]
    assert [v["clip"] for v in mine(team=BQ)] == ["goal-2"]
    assert [v["clip"] for v in mine(team=AX, game=G3)] == ["goal-1", "goal-4"]
    assert [v["clip"] for v in mine(game=G1)] == ["moment-1"]           # a game alone is matched too
    assert mine(team=BQ, game=G3) == [] and mine(team=OWL) == [] and mine(game="2020-01-01-vs-zz") == []
    assert mine(team="", game="") == mine() and mine(color="red") == mine()
    assert ok(app.route(table, "/me/votes", {}, tok(SID2)))["votes"] == [
        {"team": AX, "game": G3, "clip": "goal-2", "value": 1, "at": at(1)}]
    ok(delete(table, me, AX, G3, "goal-1"))
    assert [v["clip"] for v in mine()] == ["goal-4", "moment-1", "goal-2"]
    assert ok(app.route(table, "/me/votes", {}, tok(sid=None, gid=GID))) == {"votes": []}


# ---- counts on the public endpoints -----------------------------------------------------------------------------
def test_every_served_clip_has_its_name_and_counts(table):
    ok(put(table, tok(SID), AX, G3, "goal-3", 1))
    ok(put(table, tok(SID2), AX, G3, "goal-3", 1))
    ok(put(table, tok(SID), AX, G3, "penalty-2", -1))
    ok(put(table, tok(SID), BQ, G5, "goal-1", 1))
    want = {(AX, G3, "goal-3"): {"likes": 2, "dislikes": 0}, (AX, G3, "penalty-2"): {"likes": 0, "dislikes": 1},
            (BQ, G5, "goal-1"): {"likes": 1, "dislikes": 0}}

    def check(clips, voted):
        for c in clips:
            assert c["clip"] == c["clip_url"].rsplit("/", 1)[1].removesuffix(".mp4")
            assert c["votes"] == want.get((c["team"], c["game"], c["clip"]), ZERO)
        assert voted <= {(c["team"], c["game"], c["clip"]) for c in clips}

    game = data.get(table, f"/games/{AX}/{G3}")["highlights"]
    assert [h["clip"] for h in game] == ["goal-1", "penalty-1", "goal-2", "moment-1", "goal-3", "goal-4", "penalty-2"]
    check(game, {(AX, G3, "goal-3"), (AX, G3, "penalty-2")})
    check(data.get(table, "/clips", {"limit": "200"})["clips"], set(want))
    check(data.get(table, "/clips", {"team": BQ})["clips"], {(BQ, G5, "goal-1")})
    check(data.get(table, f"/players/{A}/clips")["clips"], {(AX, G3, "goal-3"), (BQ, G5, "goal-1")})
    check(data.get(table, "/opponents/BQ", {"team": AX})["clips"], {(AX, G3, "goal-3")})
    check(data.get(table, "/clips/top")["clips"], set(want))


def test_without_votes_every_count_is_zero(table):
    for path, query, field in [(f"/games/{AX}/{G3}", {}, "highlights"), ("/clips", {"limit": "200"}, "clips"),
                               (f"/players/{A}/clips", {}, "clips"), ("/opponents/RR", {"team": AX}, "clips"),
                               (f"/games/{OWL}/{G6}", {}, "highlights"), (f"/players/{H}/clips", {}, "clips")]:
        clips = data.get(table, path, query)[field]
        assert clips and all(c["votes"] == ZERO and c["clip"] for c in clips), path
    assert data.get(table, "/clips/top") == {"season": "2026-27", "clips": []}


def test_counts_cost_one_query(table, monkeypatch):
    ok(put(table, tok(), AX, G3, "goal-3", 1))
    seen, real = [], table.query

    def query(pk, **kw):
        seen.append((pk, kw.get("index")))
        return real(pk, **kw)
    monkeypatch.setattr(table, "query", query)
    votes_pks = {store.VOTES_BY_CLIP} | {store.votes_pk(g[0], f"{g[1]}-vs-{g[2].lower()}") for g in data.GAMES}
    for path, query_, expected in [
            (f"/games/{AX}/{G3}", {}, [(store.votes_pk(AX, G3), None)]),
            ("/clips", {}, [(store.VOTES_BY_CLIP, "g2")]),
            (f"/players/{A}/clips", {}, [(store.VOTES_BY_CLIP, "g2")]),
            ("/opponents/BQ", {"team": AX}, [(store.VOTES_BY_CLIP, "g2")])]:
        seen.clear()
        data.get(table, path, query_)
        assert [s for s in seen if s[0] in votes_pks] == expected, path
    seen.clear()
    data.get(table, "/clips/top")
    assert seen == [(store.GAMES_BY_DATE, "g2"), (store.VOTES_BY_CLIP, "g2"), (store.CLIPS_BY_DATE, "g2")]
    seen.clear()
    data.get(table, "/clips/top", {"season": "2026-27"})
    assert len(seen) == 2


def test_reloading_a_game_keeps_each_clips_counts(table):
    ok(put(table, tok(SID), AX, G3, "goal-3", 1))
    ok(put(table, tok(SID2), AX, G3, "goal-3", 1))
    ok(put(table, tok(SID), AX, G3, "penalty-2", -1))
    # G3 loaded again with one more highlight first: every highlight's n goes up one, each clip keeps its name
    old = sorted((i for i in table.items.values() if i.get("kind") == "highlight" and i["team"] == AX
                  and i["game"] == G3), key=lambda h: h["n"])
    table.delete_many(old)
    moved = [{**h, **store.highlight_key(AX, G3, h["n"] + 1), "id": f"{AX}/{G3}/{h['n'] + 1:02d}", "n": h["n"] + 1,
              "g2sk": store.by_date(h["date"], AX, G3, f"{h['n'] + 1:02d}")} for h in old]
    first = {**old[0], **store.highlight_key(AX, G3, 1), "id": f"{AX}/{G3}/01", "n": 1, "type": "moment",
             "side": None, "title": "Warm-up", "scorer": None, "assists": [], "on_ice": [],
             "clip_url": old[0]["clip_url"].rsplit("/", 1)[0] + "/moment-9.mp4", "g2sk": store.by_date(
                 old[0]["date"], AX, G3, "01")}
    table.put_many(moved + [first])
    game = data.get(table, f"/games/{AX}/{G3}")["highlights"]
    assert [(h["n"], h["clip"]) for h in game] == [(1, "moment-9"), (2, "goal-1"), (3, "penalty-1"), (4, "goal-2"),
                                                   (5, "moment-1"), (6, "goal-3"), (7, "goal-4"), (8, "penalty-2")]
    votes = {h["clip"]: h["votes"] for h in game}
    assert votes["goal-3"] == {"likes": 2, "dislikes": 0} and votes["penalty-2"] == {"likes": 0, "dislikes": 1}
    assert votes["moment-9"] == ZERO
    assert ok(put(table, tok(SID), AX, G3, "goal-3", -1))["votes"] == {"likes": 1, "dislikes": 1}
    top = data.get(table, "/clips/top")["clips"]
    assert [(c["n"], c["clip"], c["votes"]) for c in top if c["game"] == G3] == [
        (6, "goal-3", {"likes": 1, "dislikes": 1}), (8, "penalty-2", {"likes": 0, "dislikes": 1})]
    consistent(table)


# ---- /clips/top -------------------------------------------------------------------------------------------------
TOP_VOTES = {                         # clip: the votes of SID, SID2, SID3 in turn
    (AX, G3, "goal-1"): [1, 1, -1],       # +1, 2 likes; older than the next
    (BQ, G5, "moment-1"): [1, 1, -1],     # +1, 2 likes
    (AX, G3, "goal-3"): [1, 1, 1],        # +3
    (BQ, G5, "goal-1"): [1],              # +1, 1 like; the newest game of the three below
    (AX, G3, "goal-2"): [1],              # +1, 1 like; earlier in its game than the next
    (AX, G3, "goal-4"): [1],
    (AX, G3, "penalty-2"): [1, -1],       # 0, 1 like
    (AX, G2, "goal-2"): [-1, 1],          # 0, 1 like; an older game
    (AX, G2, "goal-1"): [-1, -1],         # -2
    (AX, G1, "goal-1"): [1, 1],           # last season's
}
TOP_ORDER = [(AX, G3, "goal-3"), (BQ, G5, "moment-1"), (AX, G3, "goal-1"), (BQ, G5, "goal-1"), (AX, G3, "goal-4"),
             (AX, G3, "goal-2"), (AX, G3, "penalty-2"), (AX, G2, "goal-2"), (AX, G2, "goal-1")]


@pytest.fixture
def voted(table):
    voters = [tok(SID), tok(SID2), tok(SID3)]
    for clip, values in TOP_VOTES.items():
        for who, value in zip(voters, values):
            ok(put(table, who, *clip, value))
    ok(put(table, tok(SID), AX, G3, "moment-1", 1))
    ok(delete(table, tok(SID), AX, G3, "moment-1"))          # all taken back: no vote, so not in the list
    return table


def top(table, **query):
    body = data.get(table, "/clips/top", {k: str(v) for k, v in query.items()})
    return body["season"], [(c["team"], c["game"], c["clip"]) for c in body["clips"]]


def test_top_clips_order(voted):
    assert top(voted) == ("2026-27", TOP_ORDER)               # the latest season by default
    first = data.get(voted, "/clips/top")["clips"][0]
    assert first["id"] == f"{AX}/{G3}/05" and first["votes"] == {"likes": 3, "dislikes": 0}
    assert first["scorer"]["id"] == A and first["season"] == "2026-27"


@pytest.mark.parametrize("query, expected", [
    ({"team": BQ}, ("2026-27", [c for c in TOP_ORDER if c[0] == BQ])),
    ({"team": AX, "limit": 2}, ("2026-27", [(AX, G3, "goal-3"), (AX, G3, "goal-1")])),
    ({"season": "2025-26"}, ("2025-26", [(AX, G1, "goal-1")])),
    ({"season": "2024-25"}, ("2024-25", [])),
    ({"limit": 3}, ("2026-27", TOP_ORDER[:3])),
    ({"limit": 500}, ("2026-27", TOP_ORDER)),
    ({"team": OWL}, ("2026-27", [])),
    ({"team": "zz"}, ("2026-27", [])),
    ({"color": "red", "team": ""}, ("2026-27", TOP_ORDER)),
])
def test_top_clips_filters(voted, query, expected):
    assert top(voted, **query) == expected


@pytest.mark.parametrize("query, param", [({"limit": "0"}, "limit"), ({"limit": "-1"}, "limit"),
                                          ({"limit": "ten"}, "limit"), ({"season": "2026"}, "season")])
def test_top_clips_bad_parameters(table, query, param):
    status, body = app.route(table, "/clips/top", query)
    assert status == 400 and body["error"]["message"].startswith(f"{param}:")


def test_top_clips_limit_default_20_at_most_100(lada, clock):
    days = ("2026-10-10", "2026-10-17")                      # 55 goals each: nn has two digits
    t = make_table([(AX, day, "RR", "Red Rockets", "Kent", 55, 0, None, True, [(data.B, 7, 600, 6, 0, 0, 0, 0, "F")],
                     [data.goal("for", data.B)] * 55) for day in days])
    for day in days:
        for k in range(1, 56):
            ok(put(t, tok(), AX, f"{day}-vs-rr", f"goal-{k}", 1))
    clips = data.get(t, "/clips/top")["clips"]                # all alike: newest first
    assert [(c["date"], c["clip"]) for c in clips] == [("2026-10-17", f"goal-{k}") for k in range(55, 35, -1)]
    assert len(data.get(t, "/clips/top", {"limit": "100"})["clips"]) == 100
    assert len(data.get(t, "/clips/top", {"limit": "1000"})["clips"]) == 100


def test_top_clips_leave_out_a_team_that_became_unlisted(voted):
    # as the loader leaves it: the team item not listed, its items without g2 keys; its counts stay as they were
    for i in voted.items.values():
        if i.get("team") == BQ and i.get("kind") in ("team", "game", "player_game", "highlight"):
            i.pop("g2pk", None), i.pop("g2sk", None)
    stored(voted, store.team_key(BQ))["listed"] = False
    assert top(voted) == ("2026-27", [c for c in TOP_ORDER if c[0] != BQ])
    assert top(voted, team=BQ) == ("2026-27", [])
    assert put(voted, tok(), BQ, G5, "goal-1", -1)[0] == 404


def test_top_clips_before_any_game(lada, clock):
    t = store.FakeTable()
    t.put_many(data.team_items() + data.person_items())
    assert data.get(t, "/clips/top") == {"season": None, "clips": []}


# ---- methods ----------------------------------------------------------------------------------------------------
def event(path, method="GET", body=None, b64=False, authorization=None):
    e = {"version": "2.0", "routeKey": "$default", "rawPath": path, "queryStringParameters": None,
         "headers": {"authorization": authorization} if authorization else {}, "isBase64Encoded": b64,
         "requestContext": {"http": {"method": method, "path": path}}}
    if body is not None:
        e["body"] = body
    return e


@pytest.fixture
def lam(table, monkeypatch):
    monkeypatch.setattr(app, "_table", lambda: table)
    return lambda *a, **kw: app.handler(event(*a, **kw), None)


def test_handler_put_and_delete(lam, table, capsys):
    r = lam(VOTE_PATH, "PUT", base64.b64encode(b'{"value": 1}').decode(), b64=True, authorization=tok())
    assert r["statusCode"] == 200 and r["headers"]["Cache-Control"] == "no-store" and "Allow" not in r["headers"]
    assert json.loads(r["body"]) == {"vote": {"team": AX, "game": G3, "clip": "goal-1", "value": 1, "at": at(0)},
                                     "votes": {"likes": 1, "dislikes": 0}}
    r = lam(VOTE_PATH, "PUT", '{"value": -1}', authorization="Bearer " + tok())
    assert r["statusCode"] == 200 and json.loads(r["body"])["votes"] == {"likes": 0, "dislikes": 1}
    for broken in ("abc", "!!!!"):                           # base64 that is no vote
        assert lam(VOTE_PATH, "PUT", broken, b64=True, authorization=tok())["statusCode"] == 400
    r = lam(VOTE_PATH, "DELETE", authorization=tok())
    assert r["statusCode"] == 200 and json.loads(r["body"]) == {"vote": None, "votes": ZERO}
    r = lam("/api/v1/me/votes", authorization=tok())
    assert r["statusCode"] == 200 and r["headers"]["Cache-Control"] == "no-store"
    assert lam(VOTE_PATH, "PUT", '{"value": 1}')["headers"]["Cache-Control"] == "no-store"      # a 401 too
    assert lam("/api/v1/clips/top")["headers"]["Cache-Control"] == "public, max-age=300"
    out = capsys.readouterr()
    assert SID not in out.out + out.err                      # nothing about the caller is logged


@pytest.mark.parametrize("path, allow", [
    (VOTE_PATH, "PUT, DELETE, OPTIONS"),
    ("/api/v1/me/votes", "GET, HEAD, OPTIONS"),
    ("/api/v1/clips/top", "GET, HEAD, OPTIONS"),
    ("/api/v1/me", "GET, HEAD, OPTIONS"),
    ("/api/v1/teams", "GET, HEAD, OPTIONS"),
    (f"/api/v1/games/{AX}/{G3}", "GET, HEAD, OPTIONS"),
    ("/api/v1/openapi.json", "GET, HEAD, OPTIONS"),
])
def test_handler_methods_and_allow(lam, table, path, allow):
    r = lam(path, "OPTIONS")
    assert r["statusCode"] == 204 and r["body"] == "" and r["headers"]["Allow"] == allow
    taken = allow.split(", ")
    for method in ("GET", "HEAD", "PUT", "DELETE", "POST", "PATCH"):
        r = lam(path, method, '{"value": 1}', authorization=tok())
        if method in taken:
            assert r["statusCode"] == 200, (method, r)
            continue
        assert r["statusCode"] == 405 and r["headers"]["Allow"] == allow and r["headers"]["Cache-Control"] == "no-store"
        assert r["body"] == "" if method == "HEAD" else json.loads(r["body"])["error"]["code"] == "method_not_allowed"


def test_unknown_paths_are_404_whatever_the_method(lam):
    for method in ("GET", "PUT", "DELETE", "POST"):
        assert lam("/api/v1/nope", method)["statusCode"] == 404
    for path in (f"/api/v1/me/votes/{AX}/{G3}", f"/api/v1/me/votes/{AX}/{G3}/goal-1/x", f"/api/v1/me/votes/{AX}//x"):
        assert lam(path, "PUT", '{"value": 1}', authorization=tok())["statusCode"] == 404
    assert lam("/api/v1/nope", "OPTIONS")["headers"]["Allow"] == "GET, HEAD, OPTIONS"


def test_route_keeps_its_old_arguments(table):
    assert app.route(table, "/clips/top", {})[0] == 200                   # GET by default, as before
    assert app.route(table, VOTE_PATH, {}, tok())[0] == 405               # GET where only PUT and DELETE go
    assert app.route(table, f"/me/votes/{AX}/{G3}/goal-1", {}, tok(), "HEAD")[0] == 405
    assert app.route(table, "/me/votes", {}, tok(), "head")[0] == 200


def test_no_endpoint_answers_403(table, lada):
    requests = [("PUT", VOTE_PATH, '{"value": 1}'), ("PUT", VOTE_PATH, "no"), ("DELETE", VOTE_PATH, None),
                ("GET", VOTE_PATH, None), ("POST", "/me/votes", None), ("GET", "/me/votes", None),
                ("PUT", f"/me/votes/{OWL}/{G6}/goal-1", '{"value": 1}'), ("GET", "/clips/top", None),
                ("PUT", "/clips/top", None), ("DELETE", "/teams", None)]
    for header in (None, "x", tok()):
        for answer in (200, 401, 403, 404, 500):
            lada.default = answer
            auth._checked.clear()
            for method, path, body in requests:
                assert app.route(table, path, {}, header, method, body)[0] != 403, (method, path)


# ---- store.Table on the wire ------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def boto_session(tmp_path_factory):
    """A boto3 session with made-up keys and none of this PC's AWS settings (profiles, config files, endpoints)."""
    boto3 = pytest.importorskip("boto3")
    none = str(tmp_path_factory.mktemp("aws") / "none")
    with pytest.MonkeyPatch.context() as mp:
        for name in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_ENDPOINT_URL", "AWS_ENDPOINT_URL_DYNAMODB"):
            mp.delenv(name, raising=False)
        mp.setenv("AWS_CONFIG_FILE", none)
        mp.setenv("AWS_SHARED_CREDENTIALS_FILE", none)
        session = boto3.Session(aws_access_key_id="testing", aws_secret_access_key="testing", region_name="us-east-2")
        session.resource("dynamodb")                          # reads the settings now, while they are these
    return session


@pytest.fixture
def wire(boto_session):
    """A real store.Table whose requests go nowhere: boto3 builds and signs each as for DynamoDB, then its
    'before-send' event answers it from `answers` (default: 200 {}), which boto3 parses as DynamoDB's own answer.
    `sent` holds (X-Amz-Target, JSON body) of each request."""
    from botocore.awsrequest import AWSResponse
    w = types.SimpleNamespace(table=store.Table("votes-test", session=boto_session), sent=[], answers=[])

    class Raw:
        def __init__(self, content):
            self.content = content

        def stream(self, **kw):
            yield self.content

    def send(request, **kw):
        target = request.headers["X-Amz-Target"]
        w.sent.append((target.decode() if isinstance(target, bytes) else target, json.loads(request.body)))
        status, body = w.answers.pop(0) if w.answers else (200, {})
        return AWSResponse(request.url, status, {"Content-Type": "application/x-amz-json-1.0"},
                           Raw(json.dumps(body).encode()))
    w.table._t.meta.client.meta.events.register("before-send.dynamodb", send)
    return w


def S(s):
    return {"S": s}


def cancelled(*codes):
    """DynamoDB's answer to a TransactWriteItems it cancelled, one reason per action."""
    return 400, {"__type": "com.amazonaws.dynamodb.v20120810#TransactionCanceledException",
                 "Message": f"Transaction cancelled, please refer cancellation reasons for specific reasons "
                            f"[{', '.join(codes)}]",
                 "CancellationReasons": [{"Code": c, **({"Message": "..."} if c != "None" else {})} for c in codes]}


CLIP = (AX, G3, "goal-3")
KEY, COUNTER = store.vote_key(SID, *CLIP), store.votes_key(*CLIP)
FIELDS = {"kind": "votes", "team": AX, "game": G3, "clip": "goal-3", **store.votes_index(*CLIP)}


def test_real_table_put_on_the_wire(wire):
    item = {**KEY, "kind": "vote", "actor": SID, "team": AX, "game": G3, "clip": "goal-3", "value": 1, "at": at(0)}
    wire.table.write_and_count(KEY, item, None, COUNTER, {"likes": 1, "dislikes": 0}, FIELDS)
    assert len(wire.sent) == 1
    target, body = wire.sent[0]
    assert target == "DynamoDB_20120810.TransactWriteItems"
    assert body["TransactItems"] == [
        {"Put": {"TableName": "votes-test",
                 "Item": {"pk": S(KEY["pk"]), "sk": S(KEY["sk"]), "kind": S("vote"), "actor": S(SID), "team": S(AX),
                          "game": S(G3), "clip": S("goal-3"), "value": {"N": "1"}, "at": S(at(0))},
                 "ConditionExpression": "attribute_not_exists(#k)", "ExpressionAttributeNames": {"#k": "pk"}}},
        {"Update": {"TableName": "votes-test", "Key": {"pk": S(COUNTER["pk"]), "sk": S(COUNTER["sk"])},
                    "UpdateExpression": "SET #s0 = :s0, #s1 = :s1, #s2 = :s2, #s3 = :s3, #s4 = :s4, #s5 = :s5 "
                                        "ADD #a0 :a0, #a1 :a1",
                    "ExpressionAttributeNames": {"#s0": "kind", "#s1": "team", "#s2": "game", "#s3": "clip",
                                                 "#s4": "g2pk", "#s5": "g2sk", "#a0": "likes", "#a1": "dislikes"},
                    "ExpressionAttributeValues": {":s0": S("votes"), ":s1": S(AX), ":s2": S(G3), ":s3": S("goal-3"),
                                                  ":s4": S(FIELDS["g2pk"]), ":s5": S(FIELDS["g2sk"]),
                                                  ":a0": {"N": "1"}, ":a1": {"N": "0"}}}}]


def test_real_table_delete_on_the_wire(wire):
    wire.table.write_and_count(KEY, None, {"value": -1}, COUNTER, {"likes": 0, "dislikes": -1}, FIELDS)
    first, update = wire.sent[0][1]["TransactItems"]
    assert first == {"Delete": {"TableName": "votes-test", "Key": {"pk": S(KEY["pk"]), "sk": S(KEY["sk"])},
                                "ConditionExpression": "#e0 = :e0", "ExpressionAttributeNames": {"#e0": "value"},
                                "ExpressionAttributeValues": {":e0": {"N": "-1"}}}}
    assert update["Update"]["ExpressionAttributeValues"][":a1"] == {"N": "-1"}


@pytest.mark.parametrize("codes", [("ConditionalCheckFailed", "None"), ("None", "TransactionConflict"),
                                   ("TransactionConflict", "TransactionConflict")])
def test_real_table_lost_race_is_conflict(wire, codes):
    wire.answers.append(cancelled(*codes))
    with pytest.raises(store.Conflict):
        wire.table.write_and_count(KEY, None, {"value": 1}, COUNTER, {"likes": -1, "dislikes": 0}, FIELDS)
    assert len(wire.sent) == 1                               # boto3 itself does not try it again


@pytest.mark.parametrize("answer", [
    cancelled("ValidationError", "None"), cancelled("ConditionalCheckFailed", "ValidationError"),
    cancelled("None", "ThrottlingError"),
    (400, {"__type": "com.amazonaws.dynamodb.v20120810#ResourceNotFoundException",
           "message": "Requested resource not found"})])
def test_real_table_other_failures_are_raised_as_they_come(wire, answer):
    from botocore.exceptions import ClientError
    wire.answers.append(answer)
    with pytest.raises(ClientError):
        wire.table.write_and_count(KEY, None, {"value": 1}, COUNTER, {"likes": -1, "dislikes": 0}, FIELDS)


def test_real_table_get_reads_consistently_when_asked(wire):
    wire.answers.append((200, {"Item": {"pk": S(KEY["pk"]), "sk": S(KEY["sk"]), "value": {"N": "-1"}}}))
    assert wire.table.get(**KEY, consistent=True) == {**KEY, "value": -1}
    assert wire.sent[-1] == ("DynamoDB_20120810.GetItem", {"TableName": "votes-test", "ConsistentRead": True,
                                                           "Key": {"pk": S(KEY["pk"]), "sk": S(KEY["sk"])}})
    assert wire.table.get(**KEY) is None and wire.sent[-1][1]["ConsistentRead"] is False


def test_a_vote_through_the_real_table(wire, lada, clock):
    team = {**store.team_key(AX), "team": AX, "listed": True}
    url = f"https://example.test/{AX}/games/{G3}/clips/goal-3.mp4"
    counter = {**COUNTER, "likes": 1, "dislikes": 0}
    wire.answers += [(200, {"Item": {k: S(v) if isinstance(v, str) else {"BOOL": v} for k, v in team.items()}}),
                     (200, {"Items": [{"kind": S("highlight"), "clip_url": S(url)}], "Count": 1}),
                     (200, {}),                                                  # no vote yet
                     (200, {}),                                                  # the transaction
                     (200, {"Item": {k: S(v) if isinstance(v, str) else {"N": str(v)} for k, v in counter.items()}})]
    status, body = put(wire.table, tok(), *CLIP, 1)
    assert status == 200 and body == {"vote": {"team": AX, "game": G3, "clip": "goal-3", "value": 1, "at": at(0)},
                                      "votes": {"likes": 1, "dislikes": 0}}
    assert [t.split(".")[1] for t, _ in wire.sent] == ["GetItem", "Query", "GetItem", "TransactWriteItems", "GetItem"]
    assert [b.get("ConsistentRead") for t, b in wire.sent if t.endswith("GetItem")] == [False, True, True]
    assert wire.sent[2][1]["Key"] == {"pk": S(KEY["pk"]), "sk": S(KEY["sk"])}
    assert not wire.answers
