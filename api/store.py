"""The one DynamoDB table behind the API: its keys, a thin wrapper, and an in-memory stand-in for tests.

Shared by the loader (pipeline/load_db.py, on the PC) and the API (api/app.py, in Lambda). api/CONTRACT.md says what
each item holds; this file is where the key formats live, so nothing else spells one out. The loader writes games and
persons; the API writes only votes, through write_and_count, a transaction that keeps a clip's counts the sum of its
votes.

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


# Votes, the items the API itself writes: an actor's vote on a clip, and a clip's counts. `clip` is the clip's name in
# its game (its file name without the extension), so a vote stays with its clip when the game is loaded again.
def voter_pk(actor):                return f"VOTER#{actor}"
def vote_prefix(slug=None, game=None):
    """The sort-key prefix of an actor's votes: all of them; a team's (slug); a game's (slug and game)."""
    return "V#" + (f"{slug}#" if slug else "") + (f"{game}#" if slug and game else "")
def vote_key(actor, slug, game, clip): return {"pk": voter_pk(actor), "sk": vote_prefix(slug, game) + clip}
def votes_pk(slug, game):           return f"VOTES#{slug}#{game}"
def votes_key(slug, game, clip):    return {"pk": votes_pk(slug, game), "sk": clip}
VOTES_BY_CLIP = "VOTES"             # g2pk of every clip's counts (only a listed team's clip takes votes); g2sk below
def votes_index(slug, game, clip):  return {"g2pk": VOTES_BY_CLIP, "g2sk": f"{slug}#{game}#{clip}"}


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
class Conflict(Exception):
    """A write_and_count that wrote nothing: the first item was no longer as expected, or another transaction held
    one of its two items. Read again and retry."""


CONFLICT_CODES = {"ConditionalCheckFailed", "TransactionConflict"}   # TransactWriteItems cancellation reasons


def _expect_check(expect):
    """A ConditionExpression and its placeholders for write_and_count's `expect`."""
    if expect is None:
        return {"ConditionExpression": "attribute_not_exists(#k)", "ExpressionAttributeNames": {"#k": "pk"}}
    return {"ConditionExpression": " AND ".join(f"#e{n} = :e{n}" for n in range(len(expect))),
            "ExpressionAttributeNames": {f"#e{n}": a for n, a in enumerate(expect)},
            "ExpressionAttributeValues": {f":e{n}": to_db(v) for n, v in enumerate(expect.values())}}


def _count_update(fields, add):
    """An UpdateExpression and its placeholders for write_and_count's `fields` (SET) and `add` (ADD)."""
    sets, adds = [f"#s{n} = :s{n}" for n in range(len(fields))], [f"#a{n} :a{n}" for n in range(len(add))]
    return {"UpdateExpression": ("SET " + ", ".join(sets) + " " if sets else "") + "ADD " + ", ".join(adds),
            "ExpressionAttributeNames": {**{f"#s{n}": a for n, a in enumerate(fields)},
                                         **{f"#a{n}": a for n, a in enumerate(add)}},
            "ExpressionAttributeValues": {**{f":s{n}": to_db(v) for n, v in enumerate(fields.values())},
                                          **{f":a{n}": to_db(v) for n, v in enumerate(add.values())}}}


class Table:
    """The real table through boto3. Values go in and come out as plain JSON values (to_db / from_db)."""

    def __init__(self, name, session=None):
        import boto3
        self._t = (session or boto3).resource("dynamodb").Table(name)

    def get(self, pk, sk, consistent=False):
        """The item, or None. consistent: a strongly consistent read, which sees every write that has succeeded."""
        item = self._t.get_item(Key={"pk": pk, "sk": sk}, ConsistentRead=consistent).get("Item")
        return from_db(item) if item else None

    def write_and_count(self, key, item, expect, counter, add, fields=None):
        """In one transaction (TransactWriteItems): put `item` at `key` (its pk and sk are key's), or delete the item
        at `key` when item is None; and add the numbers of `add` ({attribute: delta}, not empty; an absent number
        counts as 0) to the item at `counter`, setting `fields` ({attribute: value}, none of add's) on it, which makes
        it if absent. Only if the item at `key` is absent now (expect None), or has every attribute of `expect` (a
        non-empty dict) equal to its value; else, or when another transaction holds one of the two items, nothing is
        written and Conflict is raised. Any other failure is raised as boto3 raises it.

        Values go in as Python values, not TypeSerializer's {"S": ...}: the table resource's client (meta.client)
        serializes them itself, as boto3 registers its DynamoDB serializer on it, so pre-serialized values would be
        wrapped twice (seen on boto3 1.44: {"S": "a"} went out as {"M": {"S": {"S": "a"}}})."""
        client, name = self._t.meta.client, self._t.name
        check = _expect_check(expect)
        first = ({"Delete": {"TableName": name, "Key": {"pk": key["pk"], "sk": key["sk"]}, **check}} if item is None
                 else {"Put": {"TableName": name, "Item": to_db({**item, "pk": key["pk"], "sk": key["sk"]}), **check}})
        update = {"Update": {"TableName": name, "Key": {"pk": counter["pk"], "sk": counter["sk"]},
                             **_count_update(fields or {}, add)}}
        try:
            client.transact_write_items(TransactItems=[first, update])
        except client.exceptions.TransactionCanceledException as e:
            codes = {r.get("Code") for r in e.response.get("CancellationReasons") or []} - {"None", None}
            if codes and codes <= CONFLICT_CODES:
                raise Conflict(", ".join(sorted(codes))) from None
            raise

    def query(self, pk, sk_prefix=None, index=None, reverse=False, limit=None, sk_before=None, sk_from=None,
              sk_to=None, fields=None, consistent=False):
        """Every item with this partition key, in sort-key order (reverse: descending), following pages.
        sk_prefix: the sort key begins with it. sk_from / sk_to: an inclusive range instead of a prefix.
        sk_before: only keys strictly below it (a cursor for descending lists). limit: stop after that many.
        fields: only these attributes of each item (a list over many big items is several times faster for it).
        consistent: a strongly consistent read, which sees every write that has succeeded; the table only, DynamoDB has
        none on an index. The loader reads back what it has just written, so it asks for one every time."""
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
        if lo and hi is not None and lo > hi:     # DynamoDB refuses a BETWEEN whose bounds are the wrong way round
            return []
        if lo and hi is not None:
            cond &= Key(sk_name).between(lo, hi)
        elif lo:
            cond &= Key(sk_name).gte(lo)
        elif hi is not None:
            cond &= Key(sk_name).lte(hi)
        kw = dict(KeyConditionExpression=cond, ScanIndexForward=not reverse)
        if index:
            kw["IndexName"] = INDEX_NAMES[index]
        elif consistent:
            kw["ConsistentRead"] = True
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
    """Table's interface over a dict, for tests: same arguments, same ordering, same results. `before_write`, when
    set, is called with no arguments at the start of each write_and_count, before its condition is checked: a test
    changes the table there to play a request that wins the race."""

    def __init__(self):
        self.items = {}
        self.before_write = None

    def get(self, pk, sk, consistent=False):
        item = self.items.get((pk, sk))
        return from_db(to_db(item)) if item else None

    def write_and_count(self, key, item, expect, counter, add, fields=None):
        if self.before_write:
            self.before_write()
        k, c = (key["pk"], key["sk"]), (counter["pk"], counter["sk"])
        now = self.items.get(k)
        if expect is None:
            ok = now is None
        else:
            ok = now is not None and all(a in now and now[a] == v for a, v in from_db(to_db(expect)).items())
        if not ok:
            raise Conflict("ConditionalCheckFailed")
        if item is None:
            self.items.pop(k, None)
        else:
            self.items[k] = from_db(to_db({**item, "pk": k[0], "sk": k[1]}))
        row = {**self.items.get(c, {}), **from_db(to_db(fields or {})), "pk": c[0], "sk": c[1]}
        for a, delta in add.items():
            row[a] = row.get(a, 0) + delta
        self.items[c] = from_db(to_db(row))

    def query(self, pk, sk_prefix=None, index=None, reverse=False, limit=None, sk_before=None, sk_from=None,
              sk_to=None, fields=None, consistent=False):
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
