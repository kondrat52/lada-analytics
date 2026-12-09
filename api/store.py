"""The one DynamoDB table behind the API: its keys, a thin wrapper, and an in-memory stand-in for tests.

Shared by the loader (pipeline/load_db.py, on the PC) and the API (api/app.py, in Lambda). api/CONTRACT.md says what
each item holds; this file is where the key formats live, so nothing else spells one out.

Keys: `pk` + `sk`; index "g1" on `g1pk` + `g1sk` (a person's games; "by-person" in the table); index "g2" on `g2pk`
+ `g2sk` (lists by date across teams; "by-date"). Both indexes project every attribute.
"""
import datetime
import decimal
import secrets

INDEXES = {"g1": ("g1pk", "g1sk"), "g2": ("g2pk", "g2sk")}
INDEX_NAMES = {"g1": "by-person", "g2": "by-date"}     # as the table has them: DynamoDB wants 3 characters or more
_PID_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"   # no i, l, o, 0, 1


def new_person_id(taken=()):
    """A person id: "p" and five characters, not in `taken`."""
    while True:
        pid = "p" + "".join(secrets.choice(_PID_ALPHABET) for _ in range(5))
        if pid not in taken:
            return pid


def season_of(date):
    """The hockey season a YYYY-MM-DD date falls in, "2026-27": August to July."""
    y, m = int(date[:4]), int(date[5:7])
    y = y if m >= 8 else y - 1
    return f"{y}-{(y + 1) % 100:02d}"


# ---- keys -------------------------------------------------------------------------------------------------------
def team_key(slug):                 return {"pk": "TEAM", "sk": slug}
def person_key(pid):                return {"pk": "PERSON", "sk": pid}
def game_key(slug, game):           return {"pk": f"TEAM#{slug}", "sk": f"GAME#{game}"}
def game_pk(slug, game):            return f"GAME#{slug}#{game}"
def player_game_key(slug, game, pid): return {"pk": game_pk(slug, game), "sk": f"P#{pid}"}
def shifts_key(slug, game, pid):    return {"pk": game_pk(slug, game), "sk": f"S#{pid}"}
def highlight_key(slug, game, n):   return {"pk": game_pk(slug, game), "sk": f"H#{n:02d}"}
def person_pk(pid):                 return f"PERSON#{pid}"
def person_clip_key(pid, date, slug, game, n):
    return {"pk": person_pk(pid), "sk": f"C#{date}#{slug}#{game}#{n:02d}"}

GAMES_BY_DATE = "GAMES"             # g2pk of every listed team's game;      g2sk "<date>#<slug>#<game>"
CLIPS_BY_DATE = "CLIPS"             # g2pk of every listed team's highlight; g2sk "<date>#<slug>#<game>#<nn>"
def season_pk(season):              return f"PG#{season}"   # g2pk of a listed team's player-game; g2sk "<date>#<slug>#<game>#<pid>"
def person_games_sk(date, slug, game): return f"G#{date}#{slug}#{game}"   # g1sk of a player-game; g1pk person_pk(pid)
def by_date(*parts):
    """A g2 sort key: by_date(date, slug, game) for a game, with the highlight's "nn" or the person id after it for a
    highlight or a player-game."""
    return "#".join(str(p) for p in parts)


# ---- numbers ----------------------------------------------------------------------------------------------------
def to_db(v):
    """A JSON value as DynamoDB takes it: floats become Decimal (via str, so 12.3 stays 12.3), None stays None."""
    if isinstance(v, bool) or v is None or isinstance(v, (str, int, decimal.Decimal)):
        return v
    if isinstance(v, float):
        return decimal.Decimal(str(v))
    if isinstance(v, dict):
        return {str(k): to_db(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [to_db(x) for x in v]
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.isoformat()
    raise TypeError(f"can't store {type(v).__name__}")


def from_db(v):
    """A DynamoDB value as JSON takes it: Decimal becomes int when whole, else float; sets become sorted lists."""
    if isinstance(v, decimal.Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, dict):
        return {k: from_db(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [from_db(x) for x in v]
    if isinstance(v, (set, frozenset)):
        return sorted(from_db(x) for x in v)
    return v


# ---- the table --------------------------------------------------------------------------------------------------
class Table:
    """The real table through boto3. Values go in and come out as plain JSON values (to_db / from_db)."""

    def __init__(self, name, session=None):
        import boto3
        self._t = (session or boto3).resource("dynamodb").Table(name)

    def get(self, pk, sk):
        item = self._t.get_item(Key={"pk": pk, "sk": sk}).get("Item")
        return from_db(item) if item else None

    def query(self, pk, sk_prefix=None, index=None, reverse=False, limit=None, sk_before=None, sk_from=None,
              sk_to=None, fields=None):
        """Every item with this partition key, in sort-key order (reverse: descending), following pages.
        sk_prefix: the sort key begins with it. sk_from / sk_to: an inclusive range instead of a prefix.
        sk_before: only keys strictly below it (a cursor for descending lists). limit: stop after that many.
        fields: only these attributes of each item (a list over many big items is several times faster for it)."""
        from boto3.dynamodb.conditions import Key
        pk_name, sk_name = INDEXES[index] if index else ("pk", "sk")
        cond = Key(pk_name).eq(pk)
        lo, hi = None, None                       # inclusive bounds on the sort key; None = open
        if sk_from is not None or sk_to is not None:
            lo, hi = sk_from, sk_to
        elif sk_prefix:
            lo, hi = sk_prefix, sk_prefix + "￿"
        if sk_before is not None and (hi is None or sk_before <= hi):
            hi = _just_below(sk_before)
        if lo and hi is not None:
            cond &= Key(sk_name).between(lo, hi)
        elif lo:
            cond &= Key(sk_name).gte(lo)
        elif hi is not None:
            cond &= Key(sk_name).lte(hi)
        kw = dict(KeyConditionExpression=cond, ScanIndexForward=not reverse)
        if index:
            kw["IndexName"] = INDEX_NAMES[index]
        if fields:
            names = {f"#f{n}": f for n, f in enumerate(fields)}
            kw.update(ProjectionExpression=", ".join(names), ExpressionAttributeNames=names)
        out = []
        while True:
            page = self._t.query(**kw, **({"Limit": limit - len(out)} if limit else {}))
            out += [from_db(i) for i in page.get("Items", [])]
            if (limit and len(out) >= limit) or "LastEvaluatedKey" not in page:
                return out[:limit] if limit else out
            kw["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def put_many(self, items):
        with self._t.batch_writer() as w:
            for i in items:
                w.put_item(Item=to_db(i))

    def delete_many(self, keys):
        with self._t.batch_writer() as w:
            for k in keys:
                w.delete_item(Key={"pk": k["pk"], "sk": k["sk"]})


def _just_below(s):
    """The largest string below s that `between` can take as its upper bound: s without its last character's step."""
    return s[:-1] + chr(ord(s[-1]) - 1) + "￿" if s else ""


class FakeTable:
    """Table's interface over a dict, for tests: same arguments, same ordering, same results."""

    def __init__(self):
        self.items = {}

    def get(self, pk, sk):
        item = self.items.get((pk, sk))
        return from_db(to_db(item)) if item else None

    def query(self, pk, sk_prefix=None, index=None, reverse=False, limit=None, sk_before=None, sk_from=None,
              sk_to=None, fields=None):
        pk_name, sk_name = INDEXES[index] if index else ("pk", "sk")
        rows = [i for i in self.items.values() if i.get(pk_name) == pk and sk_name in i]
        if sk_from is not None or sk_to is not None:
            rows = [i for i in rows if (sk_from is None or i[sk_name] >= sk_from) and (sk_to is None or i[sk_name] <= sk_to)]
        elif sk_prefix:
            rows = [i for i in rows if i[sk_name].startswith(sk_prefix)]
        if sk_before is not None:
            rows = [i for i in rows if i[sk_name] < sk_before]
        rows.sort(key=lambda i: i[sk_name], reverse=reverse)
        rows = rows[:limit] if limit else rows
        if fields:
            rows = [{k: i[k] for k in fields if k in i} for i in rows]
        return [from_db(to_db(i)) for i in rows]

    def put_many(self, items):
        for i in items:
            self.items[(i["pk"], i["sk"])] = from_db(to_db(i))

    def delete_many(self, keys):
        for k in keys:
            self.items.pop((k["pk"], k["sk"]), None)
