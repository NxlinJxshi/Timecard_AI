"""Keep real people out of everything a hosted service could see.

Names and employee IDs are swapped for aliases (``Worker W001`` / ``W001``) as each card is
read, and swapped back in the finished report. Every step in between, including the model
prompt, sees only aliases. The alias table lives in the run's context, never in graph state,
so it is not saved by the checkpointer.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TypeVar

from pydantic import BaseModel

from schema import Timecard

M = TypeVar("M", bound=BaseModel)
_ALIAS = re.compile(r"\b(?:Worker W\d{3}|W\d{3}|card-\d{3})\b")


class Pseudonyms:
    def __init__(self, cards: Iterable[Timecard]):
        cards = list(cards)
        people: dict[str, str] = {}  # employee id -> name
        for c in cards:
            people.setdefault(c.foreman_id, c.foreman_name)
            for r in c.rows:
                if r.is_labor:
                    people.setdefault(r.resource_id, r.name)
        self._id: dict[str, str] = {}  # real id -> alias
        self._real: dict[str, str] = {}  # alias -> real id or name
        for i, pid in enumerate(sorted(people), start=1):
            alias = f"W{i:03d}"
            self._id[pid] = alias
            self._real[alias] = pid
            self._real[f"Worker {alias}"] = people[pid]
        for i, cid in enumerate(sorted({c.card_id for c in cards}), start=1):
            self._id[cid] = f"card-{i:03d}"
            self._real[f"card-{i:03d}"] = cid

    def _name(self, pid: str) -> str:
        return f"Worker {self._id[pid]}"

    def apply(self, card: Timecard) -> Timecard:
        """The same card with every person and the card ID replaced by aliases."""
        rows = tuple(
            r.model_copy(
                update={"resource_id": self._id[r.resource_id], "name": self._name(r.resource_id)}
            )
            if r.is_labor
            else r.model_copy(update={"operator_id": r.operator_id and self._id[r.operator_id]})
            for r in card.rows
        )
        return card.model_copy(
            update={
                "card_id": self._id[card.card_id],
                "foreman_id": self._id[card.foreman_id],
                "foreman_name": self._name(card.foreman_id),
                "rows": rows,
                "source": None,  # image filenames can carry names
                "notes": (),  # free-text transcription notes
            }
        )

    def restore_text(self, text: str) -> str:
        return _ALIAS.sub(lambda m: self._real.get(m[0], m[0]), text)

    def restore(self, model: M) -> M:
        """A copy of any result (flag, report) with the real names and IDs back."""
        return type(model).model_validate(self._walk(model.model_dump(mode="json")))

    def _walk(self, value):
        if isinstance(value, str):
            return self.restore_text(value)
        if isinstance(value, list):
            return [self._walk(v) for v in value]
        if isinstance(value, dict):
            return {self._walk(k): self._walk(v) for k, v in value.items()}
        return value


@dataclass(frozen=True)
class RunContext:
    """Per-run settings handed to nodes but never stored in state or checkpoints."""

    pseudonyms: Pseudonyms | None = None
