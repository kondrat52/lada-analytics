"""pipeline/deploy.py with a made-up AWS CLI: the order of the passes, and that a refresh is never skipped."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import deploy  # noqa: E402


@pytest.fixture
def cli(monkeypatch):
    calls = []

    def aws(profile, *args):
        calls.append(args)
        return json.dumps({"Invalidation": {"Id": "I1"}}) if "create-invalidation" in args else ""
    monkeypatch.setattr(deploy, "aws", aws)
    monkeypatch.setattr(deploy, "stack_outputs", lambda p: {"BucketName": "b", "DistributionId": "D",
                                                            "DistributionDomainName": "example.invalid"})
    monkeypatch.setattr(deploy, "check", lambda host, path: True)
    return calls


def run(monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["deploy.py", *argv])
    deploy.main()


def test_clips_go_up_before_the_pages_that_show_them(cli):
    deploy.sync("p", "b", dry=True, delete=False)
    kinds = [args[args.index("--include") + 1] if "--include" in args else "rest" for args in cli]
    assert kinds == ["rest", "*.json", "*.html"]


def test_nothing_is_deleted_before_every_page_is_up(cli):
    deploy.sync("p", "b", dry=False, delete=True)
    assert ["--delete" in args for args in cli] == [False] * 3 + [True] * 3


def test_a_run_with_nothing_to_upload_still_refreshes(cli, monkeypatch, capsys):
    run(monkeypatch)
    assert any("create-invalidation" in args for args in cli) and "deployed" in capsys.readouterr().out


def test_a_dry_run_refreshes_nothing(cli, monkeypatch):
    run(monkeypatch, "--dry-run")
    assert not any("create-invalidation" in args for args in cli)
