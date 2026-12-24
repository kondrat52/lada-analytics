"""The real Table's requests, seen by a stand-in for boto3's table (no AWS), and what both tables answer to odd ranges."""
import os
import sys

import pytest
from boto3.dynamodb.conditions import ConditionExpressionBuilder

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import app      # noqa: E402
import store    # noqa: E402


class Boto:
    """boto3's table: keeps each query's arguments, answers with the pages given."""

    def __init__(self, *pages):
        self.pages, self.asked = list(pages), []

    def query(self, **kw):
        self.asked.append(dict(kw))
        return self.pages.pop(0) if self.pages else {"Items": []}


def table(*pages):
    t = store.Table.__new__(store.Table)
    t._t = Boto(*pages)
    return t


def bounds(kw):
    """The values of a request's key condition, in order."""
    built = ConditionExpressionBuilder().build_expression(kw["KeyConditionExpression"], is_key_condition=True)
    return list(built.attribute_value_placeholders.values())


def test_a_range_the_wrong_way_round_is_empty_and_asks_nothing():
    t = table()
    assert t.query("PG#2026-27", index="g2", sk_from="2026-12-20", sk_to="2026-12-01" + app.TOP) == []
    assert t.query("X", sk_prefix="G#2026", sk_before="A") == []
    assert t._t.asked == []


def test_a_consistent_read_is_asked_of_the_table_and_never_of_an_index():
    t = table()
    t.query("PERSON", consistent=True)
    t.query("GAMES", index="g2", consistent=True)
    t.query("PERSON")
    assert [kw.get("ConsistentRead") for kw in t._t.asked] == [True, None, None]


def test_a_cursor_reads_strictly_below_it():
    t = table()
    t.query("CLIPS", index="g2", sk_before="2026-12-07#y#2026-12-07-vs-br#03")
    assert bounds(t._t.asked[0])[1] == "2026-12-07#y#2026-12-07-vs-br#02￿"


def test_pages_are_followed_to_the_limit():
    t = table({"Items": [{"sk": "a"}, {"sk": "b"}], "LastEvaluatedKey": {"sk": "b"}}, {"Items": [{"sk": "c"}]})
    assert [i["sk"] for i in t.query("X", limit=3)] == ["a", "b", "c"]
    assert [kw["Limit"] for kw in t._t.asked] == [3, 1] and t._t.asked[1]["ExclusiveStartKey"] == {"sk": "b"}


@pytest.mark.parametrize("before, status", [("2026-12-07", 200), ("2026-12-07#y#2026-12-07-vs-br#03", 200),
                                            ("2026-12-07\x00", 400), ("2026-12-07#", 200), ("2026-12-07x", 400),
                                            ("2026-12-07#Y", 400)])
def test_before_is_a_whole_cursor(before, status):
    assert app.route(store.FakeTable(), "/clips", {"before": before})[0] == status


def test_a_leaderboard_from_later_than_to_is_empty():
    t = store.FakeTable()
    t.put_many([{**store.game_key("ax", "2026-12-07-vs-br"), "g2pk": store.GAMES_BY_DATE, "g2sk": "2026-12-07#ax#g",
                 "date": "2026-12-07", "season": "2026-27"}])
    status, body = app.route(t, "/leaderboards", {"stat": "points", "from": "2026-12-20", "to": "2026-12-01"})
    assert status == 200 and body["rows"] == []
