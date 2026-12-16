"""The LLM merge step: group flags that share one root cause, without ever losing one.

The model never rewrites a flag. It only groups flag IDs (F1, F2, ...). Code checks the
grouping and builds the merged items from the original flags, so every number still comes
from the rules or stats, and a flag can never be dropped or invented.
"""

from __future__ import annotations

import copy
import re
from collections import Counter
from collections.abc import Callable

from pydantic import BaseModel, Field, ValidationError, computed_field

from schema import Flag, Severity

MAX_RETRIES = 2  # Kylan, Dec 2026; revisit once a real model is measured
SEVERITY_RANK = {s: i for i, s in enumerate(Severity)}  # declared low to high

# A model takes chat messages ([{"role": ..., "content": ...}]) and returns its text reply.
Model = Callable[[list[dict]], str]


class Group(BaseModel):
    ids: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1)


class MergeAnswer(BaseModel):
    groups: list[Group]


class MergedItem(BaseModel):
    """One problem as the PE sees it: one or more original flags with a shared cause."""

    ids: list[str]
    flags: list[Flag]
    reason: str | None = None  # the model's stated shared cause; None when not merged

    @computed_field  # saved with the report, not just computed in memory
    @property
    def severity(self) -> Severity:
        return max((f.severity for f in self.flags), key=SEVERITY_RANK.__getitem__)

    @computed_field
    @property
    def confidence(self) -> float:
        return max(f.confidence for f in self.flags)


class MergeResult(BaseModel):
    items: list[MergedItem]
    attempts: int  # model calls made
    fell_back: bool  # True when no checked grouping was accepted and flags stay unmerged
    note: str | None = None


def worker_key(flag: Flag) -> tuple[str, str] | None:
    """Flags may merge only when they are about the same worker on the same card."""
    e = flag.entity
    return (e.card_id, e.resource_id) if e.resource_id else None


def assign_ids(flags: list[Flag]) -> dict[str, Flag]:
    return {f"F{i}": f for i, f in enumerate(flags, start=1)}


def needs_model(flags: list[Flag]) -> bool:
    """Only worth a model call when some worker has two or more flags."""
    counts = Counter(k for k in map(worker_key, flags) if k)
    return any(n > 1 for n in counts.values())


MAX_LISTED_ERRORS = 10
_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)


def strip_fence(raw: str) -> str:
    """Many models wrap JSON in a markdown code fence; that alone shouldn't fail the reply."""
    m = _FENCE.match(raw)
    return m.group(1) if m else raw


def _cap(errors: list[str]) -> list[str]:
    extra = len(errors) - MAX_LISTED_ERRORS
    return errors[:MAX_LISTED_ERRORS] + [f"...and {extra} more"] if extra > 0 else errors


def check(raw: str, by_id: dict[str, Flag]) -> tuple[MergeAnswer | None, list[str]]:
    """Parse and verify a model reply. Returns the answer, or None and every problem found."""
    if not isinstance(raw, str):
        return None, [f"reply must be text, got {type(raw).__name__}"]
    try:
        answer = MergeAnswer.model_validate_json(strip_fence(raw))
    except ValidationError as exc:
        return None, [f"reply is not valid JSON for the schema: {exc.errors()[0]['msg']}"]
    seen = Counter(i for g in answer.groups for i in g.ids)
    errors = [f"unknown ID {i}" for i in seen if i not in by_id]
    errors += [f"{i} appears {n} times; use it exactly once" for i, n in seen.items() if n > 1]
    errors += [f"{i} is missing; every ID must appear once" for i in by_id if i not in seen]
    for g in answer.groups:
        keys = {worker_key(by_id[i]) for i in g.ids if i in by_id}
        if len(g.ids) > 1 and (len(keys) > 1 or None in keys):
            errors.append(f"group {g.ids} mixes different workers or has no worker; split it")
    return (None, _cap(errors)) if errors else (answer, [])


def prompt(by_id: dict[str, Flag]) -> list[dict]:
    lines = [
        f"{i} | worker {f.entity.resource_id or '-'} | {f.rule_id} | {f.field} | {f.rationale}"
        for i, f in by_id.items()
    ]
    system = (
        "You group anomaly flags from one construction timecard. Flags that describe the same "
        "underlying mistake go in one group; everything else is its own group. Only flags about "
        "the same worker may share a group. Use every ID exactly once and invent none. Do not "
        "restate numbers. Reply with JSON only: "
        '{"groups": [{"ids": ["F1", "F2"], "reason": "one short sentence"}]}'
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n".join(lines)},
    ]


def unmerged(by_id: dict[str, Flag]) -> list[MergedItem]:
    return [MergedItem(ids=[i], flags=[f]) for i, f in by_id.items()]


def merge(flags: list[Flag], model: Model | None) -> MergeResult:
    by_id = assign_ids(flags)
    if not needs_model(flags):
        return MergeResult(items=unmerged(by_id), attempts=0, fell_back=False)
    if model is None:
        return MergeResult(
            items=unmerged(by_id), attempts=0, fell_back=True, note="no model configured"
        )
    messages = prompt(by_id)
    errors: list[str] = []
    for attempt in range(1, MAX_RETRIES + 2):
        try:
            raw = model(copy.deepcopy(messages))  # the model can't alter our conversation
        except Exception as exc:  # a failed call counts as a failed attempt
            raw, errors = None, [f"model call failed: {type(exc).__name__}"]
        else:
            answer, errors = check(raw, by_id)
            if answer:
                items = [
                    MergedItem(ids=g.ids, flags=[by_id[i] for i in g.ids], reason=g.reason)
                    for g in answer.groups
                ]
                return MergeResult(items=items, attempts=attempt, fell_back=False)
        if raw is not None:
            messages = [
                *messages,
                {"role": "assistant", "content": raw},
                {"role": "user", "content": "Fix these problems:\n- " + "\n- ".join(errors)},
            ]
    return MergeResult(
        items=unmerged(by_id),
        attempts=MAX_RETRIES + 1,
        fell_back=True,
        note="merge failed checks after retries: " + "; ".join(errors),
    )


def rank(items: list[MergedItem]) -> list[MergedItem]:
    return sorted(items, key=lambda m: (SEVERITY_RANK[m.severity], m.confidence), reverse=True)


__all__ = ["MAX_RETRIES", "MergeResult", "MergedItem", "Model", "merge", "rank", "check"]
