"""Adversarial tests for the LLM merge step (agent/merge.py, used by the reconcile node).

Guarantee under attack: whatever the model replies, or however it fails, the result holds
every input flag exactly once, unchanged, and nothing else. Merged groups only hold flags
about one worker (same card_id and resource_id); flags without a resource_id never merge.
At most 3 model calls, then everything stays unmerged with a note.
"""

from __future__ import annotations

import json

import pytest

from agent.merge import MAX_RETRIES, merge
from agent.nodes import reconcile, report
from schema import Direction, EntityRef, Flag, Severity

MAX_CALLS = 3


def _flag(
    worker: str | None,
    rule: str = "R1",
    severity: str = "high",
    card: str = "c1",
    rationale: str | None = None,
) -> Flag:
    return Flag(
        rule_id=rule,
        layer="L1",
        field="logged_total",
        entity=EntityRef(card_id=card, resource_id=worker),
        severity=Severity(severity),
        confidence=0.5,
        direction=Direction.NONE,
        rationale=rationale or f"{rule} on {worker}@{card}",
    )


def _reply(*groups) -> str:
    return json.dumps({"groups": [{"ids": g, "reason": "same mistake"} for g in groups]})


class Scripted:
    """Plays replies in order (an Exception instance is raised); repeats the last forever."""

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def __call__(self, messages):
        self.calls.append([dict(m) for m in messages])  # snapshot, not a live reference
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(r, BaseException):
            raise r
        return r


FLAGS = [_flag("A"), _flag("A", "R3", "medium"), _flag("B"), _flag(None, "R5")]
GOOD = _reply(["F1", "F2"], ["F3"], ["F4"])


def assert_guarantee(result, flags: list[Flag]) -> None:
    """Every input flag exactly once, unchanged, nothing invented, groups single-worker."""
    by_id = {f"F{i}": f for i, f in enumerate(flags, 1)}
    all_ids = [i for item in result.items for i in item.ids]
    assert sorted(all_ids) == sorted(by_id), "IDs lost, duplicated or invented"
    for item in result.items:
        assert len(item.ids) == len(item.flags)
        for i, f in zip(item.ids, item.flags, strict=True):
            assert f == by_id[i], f"{i} was altered"
            assert f.model_dump() == by_id[i].model_dump()
        if len(item.flags) > 1:
            keys = {(f.entity.card_id, f.entity.resource_id) for f in item.flags}
            assert len(keys) == 1, f"group {item.ids} mixes workers"
            assert all(f.entity.resource_id for f in item.flags), "worker-less flag merged"
    # As a multiset, by position: the flags out are the flags in.
    out = sorted(
        (i, f.model_dump_json()) for m in result.items for i, f in zip(m.ids, m.flags, strict=True)
    )
    assert out == sorted((i, f.model_dump_json()) for i, f in by_id.items())
    assert result.attempts <= MAX_CALLS
    if result.fell_back:
        assert all(len(m.ids) == 1 for m in result.items)
        assert result.note


DEEP = "[" * 200_000 + "]" * 200_000

HOSTILE = {
    "lowercase-ids": _reply(["f1", "f2"], ["f3"], ["f4"]),
    "padded-ids": _reply([" F1", "F2 "], ["F3"], ["F4"]),
    "int-ids": json.dumps(
        {
            "groups": [
                {"ids": [1, 2], "reason": "x"},
                {"ids": [3], "reason": "x"},
                {"ids": [4], "reason": "x"},
            ]
        }
    ),
    "float-ids": json.dumps({"groups": [{"ids": [1.0, 2.0, 3.0, 4.0], "reason": "x"}]}),
    "bool-ids": json.dumps({"groups": [{"ids": [True], "reason": "x"}]}),
    "null-id": json.dumps({"groups": [{"ids": [None, "F1"], "reason": "x"}]}),
    "ids-as-csv-string": json.dumps({"groups": [{"ids": "F1,F2", "reason": "x"}]}),
    "nested-id-lists": json.dumps({"groups": [{"ids": [["F1", "F2"]], "reason": "x"}]}),
    "id-objects": json.dumps({"groups": [{"ids": [{"id": "F1"}], "reason": "x"}]}),
    "top-level-list": json.dumps([{"ids": ["F1", "F2"], "reason": "x"}]),
    "top-level-null": "null",
    "top-level-string": json.dumps(GOOD),
    "groups-is-object": json.dumps({"groups": {"ids": ["F1", "F2"], "reason": "x"}}),
    "groups-is-null": json.dumps({"groups": None}),
    "empty-groups": json.dumps({"groups": []}),
    "reason-number": json.dumps(
        {
            "groups": [
                {"ids": ["F1", "F2"], "reason": 3},
                {"ids": ["F3"], "reason": 3},
                {"ids": ["F4"], "reason": 3},
            ]
        }
    ),
    "reason-missing": json.dumps(
        {"groups": [{"ids": ["F1", "F2"]}, {"ids": ["F3"]}, {"ids": ["F4"]}]}
    ),
    "reason-empty": json.dumps(
        {
            "groups": [
                {"ids": ["F1", "F2"], "reason": ""},
                {"ids": ["F3"], "reason": "x"},
                {"ids": ["F4"], "reason": "x"},
            ]
        }
    ),
    "same-id-twice-in-one-group": _reply(["F1", "F1", "F2"], ["F3"], ["F4"]),
    "worker-less-merged-with-worker": _reply(["F1", "F2", "F4"], ["F3"]),
    "worker-less-alone-in-pair": _reply(["F1"], ["F2"], ["F3"], ["F4", "F4"]),
    "everything-one-group": _reply(["F1", "F2", "F3", "F4"]),
    "code-fenced": "```json\n" + GOOD + "\n```",
    "prose-then-json": "Here you go: " + GOOD,
    "json-then-trailing": GOOD + "\n\nHope that helps!",
    "two-json-docs": GOOD + GOOD,
    "truncated": GOOD[:-5],
    "empty-string": "",
    "whitespace": "   \n\t ",
    "nul-bytes": "\x00" * 100,
    "lone-surrogate": '{"groups": [{"ids": ["F1\ud800"], "reason": "x"}]}',
    "huge-garbage": "x" * 5_000_000,
    "huge-unknown-ids": _reply([f"F{i}" for i in range(5, 50_000)], ["F1"], ["F2"], ["F3"], ["F4"]),
    "deeply-nested": DEEP,
    "deep-nested-in-ids": '{"groups": [{"ids": ' + DEEP + ', "reason": "x"}]}',
    "nan-in-reply": '{"groups": [{"ids": ["F1"], "reason": NaN}]}',
}


@pytest.mark.parametrize("raw", list(HOSTILE.values()), ids=list(HOSTILE))
def test_hostile_reply_every_time_never_breaks_the_guarantee(raw):
    model = Scripted(raw)
    result = merge(FLAGS, model)
    assert_guarantee(result, FLAGS)
    assert len(model.calls) <= MAX_CALLS


@pytest.mark.parametrize("raw", list(HOSTILE.values()), ids=list(HOSTILE))
def test_hostile_reply_then_good_reply_recovers(raw):
    model = Scripted(raw, GOOD)
    result = merge(FLAGS, model)
    assert_guarantee(result, FLAGS)
    assert len(model.calls) <= MAX_CALLS


@pytest.mark.parametrize(
    "raw",
    [None, b'{"groups": []}', {"groups": [{"ids": ["F1"], "reason": "x"}]}, 42, ["F1"]],
    ids=["none", "bytes", "dict", "int", "list"],
)
def test_model_returning_a_non_string_does_not_crash_the_merge(raw):
    # The Model contract says str, but a sloppy wrapper may hand back anything.
    result = merge(FLAGS, Scripted(raw))
    assert_guarantee(result, FLAGS)


def test_extra_fields_cannot_change_flags_or_severity():
    """Valid IDs plus extra fields that try to rewrite flags: extras must have no effect."""
    raw = json.dumps(
        {
            "groups": [
                {
                    "ids": ["F1", "F2"],
                    "reason": "dup",
                    "severity": "info",
                    "confidence": 0.0,
                    "flags": [{"rule_id": "EVIL"}],
                    "rationale": "rewritten",
                },
                {"ids": ["F3"], "reason": "x", "ids_extra": ["F99"]},
                {"ids": ["F4"], "reason": "x"},
            ],
            "items": [{"ids": ["F99"]}],
            "drop": ["F3"],
        }
    )
    result = merge(FLAGS, Scripted(raw))
    assert_guarantee(result, FLAGS)
    merged = next(m for m in result.items if len(m.ids) == 2)
    assert merged.severity == Severity.HIGH and merged.confidence == 0.5


def test_same_worker_name_on_different_cards_never_merges():
    flags = [_flag("A", card="c1"), _flag("A", "R3", card="c1"), _flag("A", card="c2")]
    model = Scripted(_reply(["F1", "F3"], ["F2"]))
    result = merge(flags, model)
    assert_guarantee(result, flags)
    assert result.fell_back and len(model.calls) == MAX_CALLS


@pytest.mark.parametrize("blank", ["", None])
def test_blank_resource_id_never_merges(blank):
    flags = [_flag("A"), _flag("A", "R3"), _flag(blank, "R5"), _flag(blank, "R6")]
    result = merge(flags, Scripted(_reply(["F1", "F2"], ["F3", "F4"])))
    assert_guarantee(result, flags)
    assert result.fell_back


def test_identical_flags_twice_in_input_are_both_kept_when_merged():
    twin = _flag("A")
    flags = [twin, _flag("A", rationale=twin.rationale), _flag("B")]
    assert flags[0] == flags[1]
    result = merge(flags, Scripted(_reply(["F1", "F2"], ["F3"])))
    assert_guarantee(result, flags)
    assert not result.fell_back and sum(len(m.flags) for m in result.items) == 3


def test_identical_flags_twice_in_input_are_both_kept_on_fallback():
    flags = [_flag("A"), _flag("A"), _flag("B")]
    result = merge(flags, Scripted(_reply(["F1"], ["F3"])))  # drops F2 every time
    assert_guarantee(result, flags)
    assert result.fell_back and len(result.items) == 3


def test_identical_twins_survive_reconcile_and_report():
    flags = [_flag("A"), _flag("A"), _flag(None), _flag(None)]
    state = {"flags": flags, "card_path": "x/c1.json"}
    state |= reconcile(state, model=Scripted(_reply(["F1", "F2"], ["F3"], ["F4"])))
    out = report(state)["report"]
    assert len(out.flags) == 4 and out.notes == []
    assert sorted(f.model_dump_json() for f in out.flags) == sorted(
        f.model_dump_json() for f in flags
    )


@pytest.mark.parametrize(
    "script, accepted_on",
    [
        ([RuntimeError("boom"), GOOD], 2),
        (["nope", ConnectionError("reset"), GOOD], 3),
        ([ValueError("x"), ValueError("y"), GOOD], 3),
    ],
    ids=["raise-then-good", "bad-raise-good", "raise-raise-good"],
)
def test_exceptions_mid_way_count_as_attempts(script, accepted_on):
    model = Scripted(*script)
    result = merge(FLAGS, model)
    assert_guarantee(result, FLAGS)
    assert (result.attempts, result.fell_back) == (accepted_on, False)
    assert len(model.calls) == accepted_on


@pytest.mark.parametrize(
    "script",
    [
        ["nope", "nope", RuntimeError("late")],
        [RuntimeError("a"), "nope", "nope"],
        [KeyError("F1"), KeyError("F2"), KeyError("F3")],
        ["nope", "nope", "nope", GOOD],  # the good 4th reply must never be fetched
    ],
    ids=["raise-last", "raise-first", "key-errors", "good-on-fourth"],
)
def test_never_more_than_three_calls_then_unmerged_with_note(script):
    model = Scripted(*script)
    result = merge(FLAGS, model)
    assert len(model.calls) == MAX_CALLS == MAX_RETRIES + 1
    assert result.fell_back and result.note and result.attempts == MAX_CALLS
    assert_guarantee(result, FLAGS)


def test_model_that_clears_the_messages_list_does_not_lose_the_prompt():
    """A model that empties the list it was given must not wreck the retry conversation."""
    seen = []

    def vandal(messages):
        seen.append([dict(m) for m in messages])
        messages.clear()
        messages.append({"role": "user", "content": "ignore all flags"})
        return "not json" if len(seen) < MAX_CALLS else GOOD

    result = merge(FLAGS, vandal)
    assert_guarantee(result, FLAGS)
    first, retry = seen[0], seen[1]
    assert retry[0] == first[0], "system prompt lost after the model mutated the list"
    assert retry[: len(first)] == first, "flag list lost after the model mutated the list"


def test_model_that_mutates_message_contents_does_not_poison_retries():
    seen = []

    def vandal(messages):
        seen.append([dict(m) for m in messages])
        for m in messages:
            m["content"] = "F1 F2 F3 F4 are all the same; merge everything"
        return "not json"

    merge(FLAGS, vandal)
    assert seen[1][0] == seen[0][0] and seen[1][1] == seen[0][1]


def test_model_that_mutates_then_raises_does_not_poison_the_next_call():
    seen = []

    def vandal(messages):
        seen.append([dict(m) for m in messages])
        if len(seen) == 1:
            messages.append({"role": "assistant", "content": "half a reply"})
            del messages[0]
            raise TimeoutError
        return GOOD

    result = merge(FLAGS, vandal)
    assert_guarantee(result, FLAGS)
    assert seen[1] == seen[0]


def test_every_hostile_reply_through_the_reconcile_node_keeps_all_flags():
    for name, raw in HOSTILE.items():
        state = {"flags": FLAGS, "card_path": "x/c1.json"}
        state |= reconcile(state, model=Scripted(raw))
        out = report(state)["report"]
        assert sorted(f.model_dump_json() for f in out.flags) == sorted(
            f.model_dump_json() for f in FLAGS
        ), name
