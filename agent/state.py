"""The shared state every graph node reads from and writes to."""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from pydantic import BaseModel

from agent.merge import MergedItem
from schema import Flag, Timecard


class Report(BaseModel):
    """What the PE gets. ``not_run`` keeps a missing check from reading as a clean one."""

    card_id: str
    items: list[MergedItem]  # ranked problems; each holds one or more original flags
    flags: list[Flag]  # every original flag, in item order
    not_run: list[str]
    notes: list[str] = []


class GraphState(TypedDict, total=False):
    card_path: str  # input
    week_cards: list[Timecard]  # optional input: other cards from the same week, for R4
    # everything below is filled in by nodes
    card: Timecard
    # operator.add is the reducer: a node's flags are appended to the list, not swapped in.
    flags: Annotated[list[Flag], operator.add]
    not_run: Annotated[list[str], operator.add]
    items: list[MergedItem]  # no reducer: the last write wins
    notes: Annotated[list[str], operator.add]
    report: Report
