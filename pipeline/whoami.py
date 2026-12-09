"""Sign in to LADA and ask the analytics API who it says you are: a check of /api/v1/me with a real account.

    whoami.py [--base URL]

Run it yourself, in your own terminal: it asks for your LADA email and password (the password isn't shown), sends them
to LADA's API only, as the LADA app does, and sends the token LADA returns to the analytics API only. Neither the
password nor the token is printed or saved.

  --base   the API to ask (default https://analytics.ladaseattle.com/api/v1)
"""
import argparse
import getpass
import json
import sys
import urllib.error
import urllib.request

LADA_API = "https://api.ladaseattle.com/api/v1"


def call(url, body=None, token=None):
    """(status, body text) of a POST with a JSON body, or a GET; the token goes raw, as the LADA app sends it."""
    headers = {"Accept": "application/json", "User-Agent": "lada-analytics-whoami"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = token
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    return status, raw.decode("utf-8", "replace")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", default="https://analytics.ladaseattle.com/api/v1")
    a = ap.parse_args()
    if not sys.stdin.isatty():
        sys.exit("run this in your own terminal: it asks for your LADA password")
    email = input("LADA email: ").strip()
    password = getpass.getpass("LADA password (hidden): ")
    status, token = call(f"{LADA_API}/user/login", body={"email": email, "password": password, "rememberMe": False})
    del password
    token = token.strip().strip('"')            # LADA answers with the bare token, quoted or not
    if status != 200 or token.count(".") != 2:
        sys.exit(f"LADA did not sign you in (HTTP {status})")
    status, text = call(f"{a.base.rstrip('/')}/me", token=token)
    del token
    try:
        me = json.loads(text)
    except ValueError:
        sys.exit(f"the API answered {status} and no JSON: is --base right?")
    if status != 200:
        sys.exit(f"the API answered {status}: {(me.get('error') or {}).get('message') or 'no message'}")
    p = me["player"]
    if p:
        name = " ".join(x for x in (p.get("first_name"), p.get("name")) if x)
        print(f"you are {name}, person {p['id']}")
        for j in p["jerseys"]:
            print(f"  {j['team']} #{j['number']} ({j['role']})")
    else:
        print("signed in, but you are on no roster the analytics site has")
    for t in me["teams"]:
        where = f"team {t['team']}" if t["team"] else "a team we don't film"
        print(f"  LADA team {t['lada_team_id']}, player {t['lada_player_id']}: {where}"
              + ("" if t["person"] or not t["team"] else ", where our roster doesn't have you")
              + (", captain" if t["captain"] else ""))
    print(f"the sign-in lasts until {me['expires']}" if me["expires"] else "the token has no expiry")


if __name__ == "__main__":
    main()
