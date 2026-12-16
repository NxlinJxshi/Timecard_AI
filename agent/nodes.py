"""Graph nodes. Each takes the state and returns only the keys it changes."""

from __future__ import annotations

from pathlib import Path

from langgraph.runtime import Runtime

from agent.merge import MergedItem, Model, merge, rank
from agent.privacy import RunContext
from agent.state import GraphState, Report
from rules import run_rules
from schema import Flag
from schema.io import load_card_or_flag

L1 = "L1 rules"
L1_CROSS_CARD = "L1 same-week comparison (R4): no other cards supplied"
L2 = "L2 statistical baselines"


def parse(state: GraphState, runtime: Runtime[RunContext] | None = None) -> dict:
    """L0. A card that fails validation becomes a parse_error flag.

    With pseudonyms in the run context, real names are swapped out here, so no later step
    (or model prompt) ever sees them.
    """
    result = load_card_or_flag(state["card_path"])
    if isinstance(result, Flag):
        return {"flags": [result], "not_run": [L1, L2]}
    pseudonyms = runtime and runtime.context and runtime.context.pseudonyms
    return {"card": pseudonyms.apply(result) if pseudonyms else result}


def rules(state: GraphState) -> dict:
    """L1. Max's deterministic rules."""
    card = state["card"]
    others = [c for c in state.get("week_cards", []) if c.card_id != card.card_id]
    return {
        "flags": run_rules(card, week_cards=others),
        "not_run": [] if others else [L1_CROSS_CARD],
    }


def stats(state: GraphState) -> dict:
    """L2. STUB until Nalin's score() lands; says so in the report.

    Decision (Kylan, Dec 2026): score every card in full, even when L1 found errors, and let
    reconcile merge duplicates. Skipping the codes an L1 flag touches was rejected: L1 flags
    name a worker, not a code, so it would skip most of the card and hide real problems.
    """
    return {"not_run": [L2]}


def reconcile(state: GraphState, model: Model | None = None) -> dict:
    """L3. The model groups flags with one root cause; code checks it (agent/merge.py)."""
    result = merge(state["flags"], model)
    notes = [f"Flags not merged: {result.note}"] if result.fell_back else []
    return {"items": rank(result.items), "notes": notes}


def report(state: GraphState) -> dict:
    """L3. STUB: packages the flags. The LLM-written summary goes here."""
    card = state.get("card")
    items = state.get("items") or [
        MergedItem(ids=[f"F{i}"], flags=[f]) for i, f in enumerate(state.get("flags", []), 1)
    ]
    return {
        "report": Report(
            card_id=card.card_id if card else Path(state["card_path"]).stem,
            items=items,
            flags=[f for m in items for f in m.flags],
            not_run=state.get("not_run", []),
            notes=state.get("notes", []),
        )
    }
