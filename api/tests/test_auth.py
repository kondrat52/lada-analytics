"""Sign-in: reading a LADA token, checking it with LADA (faked here), and /me. No network."""
import base64
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import app      # noqa: E402
import auth     # noqa: E402
import store    # noqa: E402

NOW = 1_800_000_000


def token(payload, sig="sig"):
    part = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return f"{part({'alg': 'HS256'})}.{part(payload)}.{sig}"


def claims(**over):
    return {"sid": "45437", "gid": "g1", "tpd": json.dumps({"24": 14209, "20": 20415}), "cts": "24, 99",
            "exp": NOW + 3600, **over}


class Lada:
    """LADA's answers, by (team id, player id); counts the calls."""

    def __init__(self, answers=None, default=200):
        self.answers, self.default, self.calls = answers or {}, default, []

    def __call__(self, tok, team_id, player_id):
        self.calls.append((team_id, player_id))
        answer = self.answers.get((team_id, player_id), self.default)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture(autouse=True)
def forget():
    auth._checked.clear()


def identify(tok, lada, now=NOW):
    return auth.identify(tok, ask=lada, now=lambda: now)


# ---- reading the token ------------------------------------------------------------------------------------------
def test_token_of_takes_raw_and_bearer():
    assert auth.token_of("abc") == "abc" and auth.token_of("Bearer abc") == "abc" and auth.token_of("bearer  abc ") == "abc"
    assert auth.token_of(None) == "" and auth.token_of("  ") == ""


def test_read_claims():
    c = auth.read_claims(token(claims()))
    assert c == {"sid": "45437", "gid": "g1", "teams": [(24, 14209), (20, 20415)], "captain_of": [24, 99],
                 "exp": NOW + 3600}


@pytest.mark.parametrize("sid, want", [(45437, "45437"), (45437.0, "45437"), ("", None), (4.5, None), ([1], None),
                                        (True, None)])
def test_read_claims_sid_forms(sid, want):
    assert auth.read_claims(token(claims(sid=sid)))["sid"] == want


def test_read_claims_tolerates_bad_parts():
    c = auth.read_claims(token(claims(tpd="{not json", cts=None, exp="soon")))
    assert c["teams"] == [] and c["captain_of"] == [] and c["exp"] is None
    c = auth.read_claims(token(claims(tpd=json.dumps({"24": "14209", "x": 1, "5": None}))))
    assert c["teams"] == [(24, 14209)]


@pytest.mark.parametrize("bad", ["", "abc", "a.b", "a.b.c.d", "a.!!!.c", token([1, 2]), token({"tpd": "{}"}),
                                 token(claims()) + "x" * 9000])
def test_read_claims_refuses_what_is_not_a_lada_token(bad):
    with pytest.raises(auth.Refused):
        auth.read_claims(bad)


# ---- checking it with LADA --------------------------------------------------------------------------------------
def test_identify_asks_lada_once_and_remembers():
    lada, tok = Lada(), token(claims())
    assert identify(tok, lada)["teams"] == [(24, 14209), (20, 20415)]
    assert identify("Bearer " + tok, lada)["sid"] == "45437"
    assert lada.calls == [(24, 14209)]
    identify(tok, lada, now=NOW + auth.KEEP + 1)                 # forgotten after KEEP: asked again
    assert len(lada.calls) == 2


def test_identify_does_not_remember_past_the_tokens_expiry():
    lada, tok = Lada(), token(claims(exp=NOW + 5))
    identify(tok, lada)
    with pytest.raises(auth.Refused, match="expired"):
        identify(tok, lada, now=NOW + 6)


def test_identify_tries_the_next_team_on_404():
    lada = Lada({(24, 14209): 404})
    assert identify(token(claims()), lada)["sid"] == "45437"
    assert lada.calls == [(24, 14209), (20, 20415)]


def test_identify_tries_three_teams_at_most():
    lada = Lada(default=404)
    tok = token(claims(tpd=json.dumps({str(n): n for n in range(1, 6)})))
    with pytest.raises(auth.Refused, match="none of its teams"):
        identify(tok, lada)
    assert len(lada.calls) == auth.TEAMS_TRIED


@pytest.mark.parametrize("status", [401, 403])
def test_identify_refused_by_lada(status):
    with pytest.raises(auth.Refused, match="refused"):
        identify(token(claims()), Lada(default=status))


@pytest.mark.parametrize("answer", [500, 502, 302, OSError("down"), TimeoutError()])
def test_identify_unconfirmed_is_unavailable_not_signed_in(answer):
    lada = Lada(default=answer)
    with pytest.raises(auth.Unavailable):
        identify(token(claims()), lada)
    assert not auth._checked                                      # nothing remembered: a forged token gets LADA's 500


def test_identify_refuses_without_asking_lada():
    lada = Lada()
    for tok in ("", "nonsense", token(claims(exp=NOW - 1)), token(claims(tpd="{}"))):
        with pytest.raises(auth.Refused):
            identify(tok, lada)
    assert lada.calls == []


def test_a_refused_token_is_not_remembered():
    tok = token(claims())
    with pytest.raises(auth.Refused):
        identify(tok, Lada(default=401))
    lada = Lada()
    identify(tok, lada)
    assert lada.calls == [(24, 14209)]


def test_messages_never_quote_the_token():
    tok = token(claims(), sig="SECRETSIG")
    for lada in (Lada(default=401), Lada(default=500), Lada(default=404)):
        with pytest.raises((auth.Refused, auth.Unavailable)) as e:
            identify(tok, lada)
        assert "SECRETSIG" not in str(e.value) and tok.split(".")[1] not in str(e.value)


# ---- /me --------------------------------------------------------------------------------------------------------
@pytest.fixture
def table():
    t = store.FakeTable()
    t.put_many([
        {**store.team_key("tk"), "kind": "team", "team": "tk", "name": "Kings", "lada_team_id": 24, "listed": True},
        {**store.team_key("y"), "kind": "team", "team": "y", "name": "Why", "lada_team_id": 20, "listed": True},
        {**store.team_key("zz"), "kind": "team", "team": "zz", "name": "Hidden", "lada_team_id": None, "listed": False},
        {**store.person_key("paaaaa"), "kind": "person", "id": "paaaaa", "name": "Ivanov", "first_name": None,
         "listed": True, "jerseys": [{"team": "tk", "number": 12, "role": "skater", "lada_player_id": 14209},
                                     {"team": "y", "number": 12, "role": "skater", "lada_player_id": 20415}]},
        {**store.person_key("pbbbbb"), "kind": "person", "id": "pbbbbb", "name": "Petrov", "first_name": None,
         "listed": True, "jerseys": [{"team": "y", "number": 7, "role": "sub", "lada_player_id": 777}]},
        {**store.person_key("pccccc"), "kind": "person", "id": "pccccc", "name": "", "first_name": None,
         "listed": False, "jerseys": [{"team": "zz", "number": 4, "role": "skater", "lada_player_id": None}]},
    ])
    return t


@pytest.fixture
def lada(monkeypatch):
    fake = Lada()
    monkeypatch.setattr(auth, "lada_status", fake)
    monkeypatch.setattr(auth.time, "time", lambda: NOW)
    return fake


def test_me(table, lada):
    status, body = app.route(table, "/api/v1/me", {}, token(claims()))
    assert status == 200
    assert body["player"]["id"] == "paaaaa" and "pk" not in body["player"] and len(body["player"]["jerseys"]) == 2
    assert body["teams"] == [
        {"lada_team_id": 24, "lada_player_id": 14209, "team": "tk", "person": "paaaaa", "captain": True},
        {"lada_team_id": 20, "lada_player_id": 20415, "team": "y", "person": "paaaaa", "captain": False}]
    assert body["expires"] == "2027-01-15T09:00:00Z"


def test_me_for_someone_on_no_roster_here(table, lada):
    status, body = app.route(table, "/me", {}, token(claims(tpd=json.dumps({"5": 1, "24": 999}), cts="")))
    assert status == 200 and body["player"] is None
    assert body["teams"] == [
        {"lada_team_id": 5, "lada_player_id": 1, "team": None, "person": None, "captain": False},
        {"lada_team_id": 24, "lada_player_id": 999, "team": "tk", "person": None, "captain": False}]


def test_me_takes_the_person_most_teams_agree_on(table, lada):
    table.put_many([{**store.team_key("bw"), "kind": "team", "team": "bw", "name": "Wings", "lada_team_id": 10,
                     "listed": True},
                    {**store.person_key("pbbbbb"), "kind": "person", "id": "pbbbbb", "name": "Petrov",
                     "first_name": None, "listed": True,
                     "jerseys": [{"team": "bw", "number": 7, "role": "sub", "lada_player_id": 555}]}])
    tok = token(claims(tpd=json.dumps({"10": 555, "24": 14209, "20": 20415})))
    assert app.route(table, "/me", {}, tok)[1]["player"]["id"] == "paaaaa"


def test_me_never_matches_a_jersey_without_a_lada_id(table, lada):
    table.put_many([{**store.team_key("zz"), "kind": "team", "team": "zz", "name": "Hidden", "lada_team_id": 77,
                     "listed": False}])
    status, body = app.route(table, "/me", {}, token(claims(tpd=json.dumps({"77": 4}))))
    assert status == 200 and body["player"] is None


@pytest.mark.parametrize("header", [None, "", "nonsense", "Bearer "])
def test_me_without_a_token_is_401(table, lada, header):
    status, body = app.route(table, "/me", {}, header)
    assert status == 401 and body["error"]["code"] == "unauthorized" and lada.calls == []


def test_me_refused_and_unavailable(table, lada):
    lada.default = 401
    assert app.route(table, "/me", {}, token(claims()))[0] == 401
    lada.default = 500
    status, body = app.route(table, "/me", {}, token(claims()))
    assert status == 503 and body["error"]["code"] == "lada_unavailable"


def test_public_paths_ignore_the_header(table, lada):
    assert app.route(table, "/teams", {}, "nonsense")[0] == 200 and lada.calls == []


def event(path, headers=None, method="GET"):
    return {"rawPath": path, "queryStringParameters": None, "headers": headers or {},
            "requestContext": {"http": {"method": method, "path": path}}}


def test_handler_me_is_never_cacheable(table, lada, monkeypatch):
    monkeypatch.setattr(app, "_table", lambda: table)
    ok = app.handler(event("/api/v1/me", {"authorization": token(claims())}), None)
    assert ok["statusCode"] == 200 and ok["headers"]["Cache-Control"] == "no-store"
    assert json.loads(ok["body"])["player"]["id"] == "paaaaa"
    no = app.handler(event("/api/v1/me"), None)
    assert no["statusCode"] == 401 and no["headers"]["Cache-Control"] == "no-store"
    public = app.handler(event("/api/v1/teams", {"authorization": "x"}), None)
    assert public["statusCode"] == 200 and "max-age=300" in public["headers"]["Cache-Control"]


def test_no_endpoint_answers_403(table, lada):
    for header in (None, "x", token(claims())):
        for answer in (200, 401, 403, 404, 500):
            lada.default = answer
            auth._checked.clear()
            assert app.route(table, "/me", {}, header)[0] != 403
