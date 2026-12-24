"""Who a request is from: the LADA sign-in token the LADA app already holds, checked with LADA.

LADA signs its tokens (JWT, HS256) with a secret only its backend has, so the one way to know a token is genuine is to
have LADA accept it: GET Team/{team}/Player/{player} answers 200 to a genuine token, 401 to none and (seen Dec 8, 2026)
500 to a well-formed one with a bad signature. The pair comes from the token's own `tpd` claim (LADA team id -> the
player's id on that team), which is also what places the caller in our data: rosters hold the same per-team ids. Until
LADA has said 200, nothing in the token is believed. The LADA app's photo server checks tokens the same way.

A password never comes here, a token is never logged or stored, and a checked one is remembered only in this
container's memory, by its hash, for a few minutes.
"""
import base64
import hashlib
import json
import re
import time
import urllib.error
import urllib.request

LADA_API = "https://api.ladaseattle.com/api/v1"
TEAMS_TRIED = 3          # a player dropped from one team may still be in an older token: try the next
TIMEOUT = 3              # seconds per call to LADA; three of them fit in the function's own time
KEEP = 600               # seconds a checked token is remembered
MAX_TOKEN = 8192
_TOKEN = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")   # a JWT: three base64url parts, nothing else
_checked = {}            # sha256(token) -> (until, identity)


class Refused(Exception):
    """Not signed in: no token, not a LADA token, an expired one, or one LADA refused. Answered 401."""


class Unavailable(Exception):
    """LADA couldn't be asked, or answered neither yes nor no. Answered 503: the caller should try again, not sign out."""


def token_of(header):
    """The token in an Authorization header: raw, as the LADA app sends it, or after "Bearer "."""
    value = (header or "").strip()
    if value[:7].lower() == "bearer ":
        value = value[7:].strip()
    return value


def read_claims(token):
    """The token's claims, UNVERIFIED: {sid, gid, teams: [(team id, player id)], captain_of: [team id], exp}.
    Raises Refused for anything that isn't a well-formed LADA player token; the message never quotes the token."""
    if len(token) > MAX_TOKEN or not _TOKEN.fullmatch(token):
        raise Refused("not a LADA token")
    try:
        body = token.split(".")[1]
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if isinstance(payload, dict):
            return _claims(payload)
    except (ValueError, OverflowError, RecursionError):   # a made-up token: broken base64 or JSON, Infinity for an
        pass                                              # id, brackets nested a thousand deep
    raise Refused("not a LADA token")


def _claims(payload):
    """read_claims' answer from the token's payload."""
    sid = payload.get("sid")
    if isinstance(sid, bool) or not isinstance(sid, (str, int, float)) or sid == "":
        sid = None
    elif isinstance(sid, float):
        sid = str(int(sid)) if sid == int(sid) else None      # 45437.0 is still the id 45437
    else:
        sid = str(sid)
    gid = payload.get("gid") if isinstance(payload.get("gid"), str) and payload.get("gid") else None
    if sid is None and gid is None:
        raise Refused("not a LADA player's token")

    teams = []
    try:
        tpd = json.loads(payload["tpd"]) if isinstance(payload.get("tpd"), str) and payload["tpd"] else {}
    except ValueError:
        tpd = {}                                               # a malformed tpd means no teams
    for team, player in (tpd.items() if isinstance(tpd, dict) else ()):
        try:
            teams.append((int(team), int(player)))
        except (TypeError, ValueError, OverflowError):
            pass
    captain_of = []
    for part in (payload["cts"].split(",") if isinstance(payload.get("cts"), str) else ()):
        if re.fullmatch(r"[0-9]+", part.strip()):              # not isdigit(), which "²" passes and int() refuses
            captain_of.append(int(part))
    exp = payload.get("exp")
    if isinstance(exp, bool) or not isinstance(exp, (int, float)) or not 0 < exp < 1e11:
        exp = None
    return {"sid": sid, "gid": gid, "teams": teams, "captain_of": captain_of, "exp": exp}


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect is an answer, not an address to go on to: following one would hand the token to whatever host it
    names, and take that host's 200 for LADA's word."""

    def redirect_request(self, *args, **kwargs):
        return None


_open = urllib.request.build_opener(_NoRedirects).open


def lada_status(token, team_id, player_id):
    """The HTTP status LADA gives this token for one team player; raises OSError when LADA can't be reached. A 200
    that isn't JSON (a maintenance page, a hotspot's sign-in page) is not LADA's yes: 0, which confirms nothing."""
    req = urllib.request.Request(f"{LADA_API}/Team/{int(team_id)}/Player/{int(player_id)}",
                                 headers={"Authorization": token, "Accept": "application/json",   # raw, no "Bearer"
                                          "User-Agent": "lada-analytics-api"})
    try:
        with _open(req, timeout=TIMEOUT) as r:
            return r.status if r.status != 200 or "json" in (r.headers.get("Content-Type") or "").lower() else 0
    except urllib.error.HTTPError as e:
        return e.code


def identify(header, ask=None, now=None):
    """The caller of a request with this Authorization header: the token's claims, once LADA has accepted the token.
    Raises Refused (401) or Unavailable (503). ask(token, team id, player id) -> status and now() are for the tests."""
    ask, now = ask or lada_status, (now or time.time)()
    token = token_of(header)
    if not token:
        raise Refused("no token: send the LADA sign-in token in the Authorization header")
    claims = read_claims(token)
    if claims["exp"] is not None and claims["exp"] <= now:
        raise Refused("the token has expired: sign in again")
    key = hashlib.sha256(token.encode()).hexdigest()
    kept = _checked.get(key)
    if kept and kept[0] > now:
        return kept[1]
    if not claims["teams"]:
        raise Refused("the token names no LADA team, so it can't be checked")
    for team_id, player_id in claims["teams"][:TEAMS_TRIED]:
        try:
            status = ask(token, team_id, player_id)
        except OSError:
            raise Unavailable("LADA can't be reached to check the sign-in") from None
        if status == 200:
            if len(_checked) > 1000:
                _checked.clear()
            _checked[key] = (min(now + KEEP, claims["exp"] or now + KEEP), claims)
            return claims
        if status in (401, 403):
            raise Refused("LADA refused the token: sign in again")
        if status != 404:                                      # 404: no longer on this team, try the next
            raise Unavailable("LADA did not confirm the sign-in")
    raise Refused("LADA has the token's player on none of its teams")
