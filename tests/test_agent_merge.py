"""The merge step must never lose or invent a flag, whatever the model replies."""

from __future__ import annotations

import json

import pytest

from agent.graph import run_card
from agent.merge import MAX_RETRIES, check, merge
from schema import Direction, EntityRef, Flag, Severity


def _flag(worker: str | None, rule: str = "R1", severity: str = "high") -> Flag:
    return Flag(
        rule_id=rule,
        layer="L1",
        field="logged_total",
        entity=EntityRef(card_id="c1", resource_id=worker),
        severity=Severity(severity),
        confidence=1.0,
        direction=Direction.NONE,
        rationale=f"{rule} on {worker}",
    )


def _reply(*groups: list[str]) -> str:
    return json.dumps({"groups": [{"ids": g, "reason": "same mistake"} for g in groups]})


class FakeModel:
    """Returns scripted replies in order and records every conversation it was sent."""

    def __init__(self, *replies: str):
        self.replies, self.calls = list(replies), []

    def __call__(self, messages: list[dict]) -> str:
        self.calls.append(messages)
        return self.replies.pop(0)


FLAGS = [_flag("A"), _flag("A", "R3", "medium"), _flag("B")]


def _all_flags(result) -> list[Flag]:
    return [f for item in result.items for f in item.flags]


def test_good_grouping_is_accepted_first_time():
    model = FakeModel(_reply(["F1", "F2"], ["F3"]))
    result = merge(FLAGS, model)
    assert [m.ids for m in result.items] == [["F1", "F2"], ["F3"]]
    assert result.items[0].severity == "high"  # computed in code, from the flags
    assert (result.attempts, result.fell_back) == (1, False)


@pytest.mark.parametrize(
    "bad",
    [
        _reply(["F1", "F2"]),  # drops F3
        _reply(["F1", "F2"], ["F3"], ["F9"]),  # invents F9
        _reply(["F1", "F2"], ["F2", "F3"]),  # uses F2 twice
        _reply(["F1"], ["F2", "F3"]),  # merges workers A and B
        "Sure! Here are the groups: F1 and F2",  # not JSON
        json.dumps({"groups": [{"ids": [], "reason": "x"}]}),  # empty group
    ],
    ids=["dropped", "invented", "duplicated", "cross-worker", "not-json", "empty-group"],
)
def test_bad_reply_is_retried_with_the_problems_listed(bad):
    model = FakeModel(bad, _reply(["F1", "F2"], ["F3"]))
    result = merge(FLAGS, model)
    assert (result.attempts, result.fell_back) == (2, False)
    feedback = model.calls[1][-1]["content"]
    assert feedback.startswith("Fix these problems")
    assert _all_flags(result) == FLAGS


def test_gives_up_after_two_retries_and_keeps_every_flag():
    model = FakeModel(*[_reply(["F1", "F2"])] * (MAX_RETRIES + 1))
    result = merge(FLAGS, model)
    assert len(model.calls) == MAX_RETRIES + 1 == 3
    assert result.fell_back and "F3 is missing" in result.note
    assert sorted(m.ids[0] for m in result.items) == ["F1", "F2", "F3"]
    assert _all_flags(result) == FLAGS


def test_a_crashing_model_falls_back_unmerged():
    def broken(messages):
        raise TimeoutError

    result = merge(FLAGS, broken)
    assert result.fell_back and "TimeoutError" in result.note
    assert _all_flags(result) == FLAGS


def test_no_model_call_when_no_worker_has_two_flags():
    model = FakeModel()
    result = merge([_flag("A"), _flag("B"), _flag(None)], model)
    assert model.calls == [] and not result.fell_back


def test_flags_without_a_worker_never_merge():
    flags = [_flag("A"), _flag("A"), _flag(None), _flag(None)]
    _, errors = check(
        _reply(["F1", "F2"], ["F3", "F4"]), {f"F{i}": f for i, f in enumerate(flags, 1)}
    )
    assert any("no worker" in e for e in errors)


def test_no_model_configured_is_reported(broken_card_path):
    report = run_card(broken_card_path)
    assert len(report.items) == len(report.flags) == 2
    assert report.notes == ["Flags not merged: no model configured"]


def test_merged_report_from_the_graph(broken_card_path):
    report = run_card(broken_card_path, model=FakeModel(_reply(["F1", "F2"])))
    assert [m.ids for m in report.items] == [["F1", "F2"]]
    assert len(report.flags) == 2 and report.notes == []


@pytest.fixture
def broken_card_path(card1, tmp_path):
    from tests.conftest import with_row

    row = next(r for r in card1.rows if r.day_total.st == 8 and r.week_total)
    path = tmp_path / "broken.json"
    path.write_text(with_row(card1, row.resource_id, day_total="8/3").model_dump_json())
    return path
