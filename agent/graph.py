"""Wires the nodes together: parse -> rules -> stats -> reconcile -> report."""

from __future__ import annotations

from collections.abc import Sequence
from functools import partial
from pathlib import Path
from typing import Literal
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from agent import nodes
from agent.merge import Model
from agent.privacy import Pseudonyms, RunContext
from agent.state import GraphState, Report
from schema import Timecard
from schema.io import load_card_or_flag


def after_parse(state: GraphState) -> Literal["rules", "report"]:
    """An unreadable card has nothing to check, so go straight to the report."""
    return "rules" if state.get("card") else "report"


def after_stats(state: GraphState) -> Literal["reconcile", "report"]:
    """No flags means nothing to merge, so skip the (future) LLM call."""
    return "reconcile" if state.get("flags") else "report"


def build_graph(checkpointer=None, model: Model | None = None):
    g = StateGraph(GraphState, context_schema=RunContext)
    for name in ("parse", "rules", "stats", "reconcile", "report"):
        fn = getattr(nodes, name)
        # The model is handed to reconcile here, so tests can swap in a fake one.
        g.add_node(name, partial(fn, model=model) if name == "reconcile" and model else fn)
    g.add_edge(START, "parse")
    g.add_conditional_edges("parse", after_parse)
    g.add_edge("rules", "stats")
    g.add_conditional_edges("stats", after_stats)
    g.add_edge("reconcile", "report")
    g.add_edge("report", END)
    return g.compile(checkpointer=checkpointer or InMemorySaver())


def new_run_config() -> dict:
    """A fresh thread per run. Reusing one would append this card's flags to the last card's."""
    return {"configurable": {"thread_id": str(uuid4())}}


def run_card(
    path: str | Path,
    graph=None,
    week_cards: Sequence[Timecard] = (),
    model: Model | None = None,
) -> Report:
    graph = graph or build_graph(model=model)
    inputs, context = prepare(path, week_cards)
    report = graph.invoke(inputs, new_run_config(), context=context)["report"]
    return context.pseudonyms.restore(report)


def prepare(path: str | Path, week_cards: Sequence[Timecard] = ()) -> tuple[dict, RunContext]:
    """Graph inputs and run context, with every person replaced by an alias.

    The alias table covers this card and its week, so R4 still matches workers across cards.
    """
    card = load_card_or_flag(path)
    cards = [*week_cards, *([card] if isinstance(card, Timecard) else [])]
    pseudonyms = Pseudonyms(cards)
    inputs = {"card_path": str(path), "week_cards": [pseudonyms.apply(c) for c in week_cards]}
    return inputs, RunContext(pseudonyms)
