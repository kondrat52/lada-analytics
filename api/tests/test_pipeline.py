"""The pipeline's bookkeeping, on made-up data: which penalty an answer is for, what a republish keeps, the saves' clip
numbers, the clip checks' shared file. No video and no network."""
import json
import os
import subprocess
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import clip        # noqa: E402
import run_game    # noqa: E402
import saves       # noqa: E402
import shotmap     # noqa: E402


# ---- penalties after a corrected sheet ----------------------------------------------------------------------------------
def pen(n, period, clock, player, team="ours"):
    return dict(n=n, period=period, clock=clock, player=player, team=team)


BRIEFED = [pen(1, "P1", "9:21", 4), pen(2, "P1", "9:21", 12, "theirs"), pen(3, "P2", "3:05", 90)]
CORRECTED = [pen(1, "P1", "14:40", 8, "theirs"), pen(2, "P1", "9:21", 4), pen(3, "P1", "9:21", 12, "theirs"),
             pen(4, "P2", "3:05", 90)]


@pytest.mark.parametrize("with_brief", [True, False])
def test_an_answer_goes_to_its_penalty_whatever_number_it_has_now(with_brief):
    for x in BRIEFED:
        b = x if with_brief else None
        assert run_game._pen_match(x["n"], x, b, BRIEFED) == x["n"]
        assert run_game._pen_match(x["n"], x, b, CORRECTED) == x["n"] + 1


def test_a_penalty_the_sheet_dropped_matches_nothing():
    assert run_game._pen_match(3, BRIEFED[2], BRIEFED[2], CORRECTED[:3]) is None


def test_a_penalty_given_to_another_player_since_is_found_by_its_clock():
    changed = [BRIEFED[0], BRIEFED[1], pen(3, "P2", "3:05", 91)]
    assert run_game._pen_match(3, BRIEFED[2], BRIEFED[2], changed) == 3


def test_an_entry_keeps_its_clip_and_edits_when_the_sheet_gains_a_penalty():
    def entry(n, x, note):
        return dict(type="penalty", player=x["player"], t=100.0 * n, sheet_n=x["n"], clip=f"clips/penalty-{x['player']}.mp4",
                    poster="", note=note, **({"sheet_key": f"ours {run_game._pen_key(x)}"} if keyed else {}))
    for keyed in (True, False):   # generated.json from now on, and one from before it kept the keys
        gen = [entry(1, BRIEFED[0], "first"), entry(3, BRIEFED[2], "second")]
        old = [{k: v for k, v in e.items() if k not in run_game.HL_RECORD} for e in gen]
        old[1]["note"] = "second, by hand"
        keyed = True
        new = [entry(1, CORRECTED[1], "first"), entry(3, CORRECTED[3], "second")]
        say = []
        out = run_game._merge_highlights(old, new, gen, say, dict(penalty={1: 2, 2: 3, 3: 4}))
        assert [(e["player"], e["note"]) for e in out] == [(4, "first"), (90, "second, by hand")]


def test_a_penalty_given_to_another_player_keeps_its_entry():
    """One entry, its player corrected and its note as edited: not the old one beside a new one."""
    def entry(x, note):
        return dict(type="penalty", player=x["player"], t=100.0, clip=f"clips/penalty-{x['player']}.mp4", poster="", note=note,
                    sheet_n=x["n"], sheet_key=f"ours {run_game._pen_key(x)}")
    gen = [entry(BRIEFED[2], "tripping")]
    old = [{**{k: v for k, v in gen[0].items() if k not in run_game.HL_RECORD}, "note": "by hand"}]
    for n in (3, 4):   # and with another penalty before it since
        out = run_game._merge_highlights(old, [entry(pen(n, "P2", "3:05", 91), "tripping")], gen, [])
        assert [(e["player"], e["clip"], e["note"]) for e in out] == [(91, "clips/penalty-90.mp4", "by hand")]


def test_a_penalty_deleted_by_hand_stays_out():
    """Also with a generated.json from before the keys, where its number is all there is (Blue Wings' Dec 12)."""
    x = dict(type="penalty", team="theirs", t=100.0, clip="clips/penalty-opp-12.mp4", poster="", note="", sheet_n=2)
    key = dict(sheet_key=f"theirs {run_game._pen_key(BRIEFED[1])}")
    for gen in ([x], [{**x, **key}]):
        say = []
        assert run_game._merge_highlights([], [{**x, **key}], gen, say) == [] and "deleted" in say[0]


@pytest.mark.parametrize("recorded", [True, False])
def test_a_brief_written_again_leaves_the_answers_on_their_penalties(tmp_path, recorded):
    gd = tmp_path / run_game.GOAL_DIR
    (gd / "pens").mkdir(parents=True)
    bf, f = str(gd / "prompt_pens.json"), str(gd / "pens" / "pens.json")
    write = lambda items: run_game._brief_record(bf, "pens", items, f, lambda n, e, b: run_game._pen_match(n, e, b, items))
    if recorded:
        write(BRIEFED)
    json.dump([{**x, "desc": f"was {x['n']}"} for x in BRIEFED], open(f, "w"))
    write(CORRECTED)
    out, moved = run_game._pen_answers(str(tmp_path), CORRECTED, [])
    assert {n: e["desc"] for n, e in out.items()} == {2: "was 1", 3: "was 2", 4: "was 3"} and not moved
    assert [e["n"] for e in json.load(open(gd / "pens" / "pens.before_1.json"))] == [1, 2, 3]
    write(CORRECTED)                                             # nothing has changed: nothing is touched
    assert not (gd / "pens" / "pens.before_2.json").exists()


def test_two_answers_for_one_penalty_leave_the_nearer_one(tmp_path):
    (tmp_path / run_game.GOAL_DIR / "pens").mkdir(parents=True)
    two = [pen(1, "P1", "9:21", 4), pen(2, "P1", "9:01", 4)]
    json.dump(two, open(tmp_path / run_game.GOAL_DIR / "pens" / "pens.json", "w"))
    for left in (0, 1):
        say = []
        out, _ = run_game._pen_answers(str(tmp_path), [{**two[left], "n": 1}], say)
        assert list(out) == [1] and out[1]["clock"] == two[left]["clock"] and any("twice" in x for x in say)


# ---- a republish ------------------------------------------------------------------------------------------------------
def goal(k, note):
    return dict(type="goal", clip=f"clips/goal-{k}.mp4", t=10.0 * k, note=note)


def lists(*notes):
    return {"highlights": [goal(k, n) for k, n in enumerate(notes, 1)]}


def published(folder, page):
    return {"highlights": dict(folder=folder["highlights"], page=page["highlights"])}


def test_an_edit_on_the_page_survives_a_republish():
    folder, page = lists("our goal", "b"), lists("LADA goal", "b")
    out, undecided = run_game._page_lists(folder, page, published(folder, folder))
    assert out == page and not undecided
    again, undecided = run_game._page_lists(folder, page, published(folder, out))      # and the one after it
    assert again == page and not undecided


def test_an_edit_in_the_folder_is_published_beside_one_on_the_page():
    was = lists("a", "b", "c")
    out, undecided = run_game._page_lists(lists("a", "b2", "c"), lists("a1", "b", "c"), published(was, was))
    assert out == lists("a1", "b2", "c") and not undecided


def test_what_nobody_can_decide_stops_the_publish():
    was = lists("a")
    assert len(run_game._page_lists(lists("a1"), lists("a2"), published(was, was))[1]) == 1   # both changed it
    out, undecided = run_game._page_lists(lists("a1"), lists("a2"), {})                       # nothing is known
    assert len(undecided) == 1 and "page 'a2', folder 'a1'" in run_game._undecided_text("W", undecided)
    assert run_game._page_lists(lists("a1"), lists("a2"), {}, "page") == (lists("a2"), [])
    assert run_game._page_lists(lists("a1"), lists("a2"), {}, "folder") == (lists("a1"), [])


def test_take_settles_only_what_is_undecided():
    was = lists("a", "b")
    folder, page = lists("a-folder", "b2", "c"), lists("a-page", "b")
    out, undecided = run_game._page_lists(folder, page, published(was, was))
    assert [i for _, i, _, _ in undecided] == ["clips/goal-1.mp4"]
    for take, first in (("page", "a-page"), ("folder", "a-folder")):
        assert run_game._page_lists(folder, page, published(was, was), take) == (lists(first, "b2", "c"), [])


def test_take_loses_no_entry_only_one_side_has():
    assert run_game._page_lists(lists("a", "new"), lists("a"), {}, "page") == (lists("a", "new"), [])
    assert run_game._page_lists(lists("a"), lists("a", "new"), {}, "folder") == (lists("a", "new"), [])
    was = lists("a", "b")      # but one deleted on one side and edited on the other is as `take` says
    assert run_game._page_lists(lists("a"), lists("a", "b2"), published(was, was), "folder") == (lists("a"), [])
    assert run_game._page_lists(lists("a"), lists("a", "b2"), published(was, was), "page") == (lists("a", "b2"), [])


def test_a_list_emptied_on_the_page_stays_empty():
    was = lists("a")
    assert run_game._page_lists(was, {"id": "g", "highlights": []}, published(was, was)) == ({"highlights": []}, [])
    assert run_game._page_lists(was, {"id": "g"}, published(was, was)) == ({"highlights": []}, [])
    assert run_game._page_lists(was, {"id": "g", "highlights": []}, {}) == (was, [])      # never published
    assert run_game._page_lists(was, {}, published(was, was)) == (was, [])                # no page any more


def test_an_entry_made_on_the_page_takes_its_place_in_time():
    was = dict(highlights=[goal(1, "a"), goal(3, "c")])
    page = dict(highlights=[goal(1, "a"), goal(2, "by hand"), goal(3, "c")])
    out, _ = run_game._page_lists(was, page, published(was, was))
    assert [e["t"] for e in out["highlights"]] == [10.0, 20.0, 30.0]


def test_an_entry_added_or_deleted_in_the_folder_follows_the_folder():
    was = lists("a", "b")
    assert run_game._page_lists(lists("a"), was, published(was, was)) == (lists("a"), [])
    assert run_game._page_lists(lists("a", "b", "c"), was, published(was, was)) == (lists("a", "b", "c"), [])


# ---- the board's clock, the saves' clips ----------------------------------------------------------------------------------
def test_a_game_without_clock_json_has_no_clock(tmp_path):
    assert shotmap.clock_of(str(tmp_path))("P1", 100.0) is None
    (tmp_path / "clock.json").write_text(json.dumps({"periods": [{"label": "P1", "knots": [[0, 900], [900, 0]]}]}))
    assert shotmap.clock_of(str(tmp_path))("P1", 325.0) == "9:35" and shotmap.clock_of(str(tmp_path))("P2", 1.0) is None


@pytest.fixture
def cutter(tmp_path, monkeypatch):
    """A work folder with three rated stops, and saves.py with the cutter made up: `fail` holds the clips that fail."""
    W = tmp_path / "2026-12-14-vs-xx"
    (W / "scratch" / "saves").mkdir(parents=True)
    (W / "full").mkdir()
    (W / "full" / "rink.json").write_text('{"team": "y"}')
    (W / "video.webm").write_bytes(b"")
    A = [dict(n=n, what="save", save_t=t, rating=r, top=None, situation=f"stop {n}") for n, t, r in
         ((3, 100.0, 4), (5, 200.0, 5), (9, 300.0, 4), (11, 400.0, 3))]
    (W / "scratch" / "saves" / "answers.json").write_text(json.dumps(A))
    fail, cut = set(), []

    def run(cmd, **kw):
        name = os.path.basename(cmd[7])[:-4]
        cut.append((name, float(cmd[10])))
        return subprocess.CompletedProcess(cmd, 1 if name in fail else 0, "done", "")
    monkeypatch.setenv("TEAM", "y")
    monkeypatch.setattr(saves.subprocess, "run", run)
    monkeypatch.setattr(saves, "period_of", lambda W, t: dict(label="P1", start=0, end=1000, net=0))
    monkeypatch.setattr(shotmap, "net_of", lambda W, P: ("left", (0, 0), (0, 10, 0, 10)))
    monkeypatch.setattr(clip, "contact_sheet", lambda *a, **k: None)
    import roster
    monkeypatch.setattr(roster, "SITE_DIR", str(tmp_path / "site"))

    def apply(*argv):
        import argparse
        a = argparse.Namespace(W=str(W), game_id="g", keep=6, dry_run=False, only=None, recut=None, force=False)
        for k, v in zip(argv[::2], argv[1::2]):
            setattr(a, k, v)
        cut.clear()
        saves.apply(a)
        return cut
    return apply, W, fail, A, cut


def entries(W):
    return {e["clip"][6:-4]: (e["n"], e["t"], e["note"].split(": ")[1]) for e in json.loads((W / "saves.json").read_text(encoding="utf-8"))}


def test_a_failed_cut_joins_saves_json_when_it_is_cut_again(cutter):
    apply, W, fail, _, cut = cutter
    fail.add("save-2")
    with pytest.raises(SystemExit):
        apply()
    assert set(entries(W)) == {"save-1", "save-3"}
    fail.clear()
    apply("recut", "2")
    assert cut == [("save-2", 200.0)] and entries(W)["save-2"] == (5, 200.0, "stop 5") and len(entries(W)) == 3


def test_recut_means_the_clip_that_has_the_number(cutter):
    apply, W, _, A, cut = cutter
    apply("only", "5,9")
    assert entries(W) == {"save-1": (5, 200.0, "stop 5"), "save-2": (9, 300.0, "stop 9")}
    A[2].update(save_t=302.5, situation="another text")
    (W / "scratch" / "saves" / "answers.json").write_text(json.dumps(A))
    apply("recut", "2")
    assert cut == [("save-2", 302.5)]
    assert entries(W)["save-2"] == (9, 302.5, "stop 9")     # its new time, its note as it was


def test_a_clip_cut_again_is_no_fourth_best(cutter):
    apply, W, fail, A, _ = cutter
    for x, r in zip(A, (4, 5, 5, 5)):
        x["rating"] = r
    (W / "scratch" / "saves" / "answers.json").write_text(json.dumps(A))
    fail.add("save-1")
    with pytest.raises(SystemExit):
        apply()
    fail.clear()
    apply("recut", "1")
    best = {e["clip"][6:-4] for e in json.loads((W / "saves.json").read_text(encoding="utf-8")) if e.get("best")}
    assert best == {"save-2", "save-3", "save-4"} and len(entries(W)) == 4


def test_notes_edited_by_hand_are_not_overwritten(cutter):
    apply, W, *_ = cutter
    apply()
    with pytest.raises(SystemExit):
        apply()
    apply("force", True)


def test_clip_checks_written_side_by_side_lose_nothing(tmp_path):
    p = str(tmp_path / "clips_check.json")

    def write(k):
        with clip.checks_file(p) as c:
            c[f"clip-{k}"] = k
    T = [threading.Thread(target=write, args=(k,)) for k in range(12)]
    [t.start() for t in T]; [t.join() for t in T]
    assert len(json.load(open(p))) == 12 and os.listdir(tmp_path) == ["clips_check.json"]
