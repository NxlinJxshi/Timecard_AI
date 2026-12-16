"""Real names and employee IDs must never reach the model, and must come back in the report."""

from __future__ import annotations

import json

from agent.graph import run_card
from agent.privacy import Pseudonyms
from rules import run_rules
from schema.io import load_cards
from tests.conftest import with_row
from tests.test_agent_merge import FakeModel, _reply


def _secrets(*cards) -> set[str]:
    out = set()
    for c in cards:
        out |= {c.card_id, c.foreman_id, c.foreman_name, *c.foreman_name.split()}
        out |= {v for r in c.rows if r.is_labor for v in (r.resource_id, *r.name.split())}
    return out


def _broken(card, tmp_path, n=2):
    ids = [r.resource_id for r in card.labor_rows if r.day_total.st == 8][:n]
    for rid in ids:
        card = with_row(card, rid, day_total="8/3")
    path = tmp_path / "card.json"
    path.write_text(card.model_dump_json())
    return card, path


def test_model_never_sees_a_real_name_or_id(card1, tmp_path):
    card, path = _broken(card1, tmp_path)
    model = FakeModel(_reply(["F1", "F2"], ["F3", "F4"]))
    report = run_card(path, model=model)
    sent = json.dumps(model.calls)
    assert model.calls, "the model should have been asked to merge"
    leaked = {s for s in _secrets(card) if s in sent}
    assert not leaked, f"sent to the model: {leaked}"
    assert "Worker W0" in sent
    assert any(card.foreman_name in f.rationale for f in report.flags)


def test_report_after_restoring_matches_the_rules_exactly(card1, tmp_path):
    card, path = _broken(card1, tmp_path)
    assert run_card(path).flags == run_rules(card)


def test_aliases_are_shared_across_a_week():
    cards = load_cards()
    p = Pseudonyms(cards)
    a, b = (p.apply(c) for c in cards[:2])
    shared = {r.resource_id for r in cards[0].labor_rows} & {
        r.resource_id for r in cards[1].labor_rows
    }
    assert shared
    assert {r.resource_id for r in a.labor_rows} & {r.resource_id for r in b.labor_rows}
    assert not _secrets(*cards) & set(
        json.dumps([a.model_dump(mode="json"), b.model_dump(mode="json")]).split('"')
    )


def test_restore_leaves_unknown_aliases_alone(card1):
    p = Pseudonyms([card1])
    assert p.restore_text("W999 and Worker W999") == "W999 and Worker W999"
