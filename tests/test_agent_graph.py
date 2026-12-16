from __future__ import annotations

import pytest

pytest.importorskip("langgraph")

from agent import nodes  # noqa: E402
from agent.graph import build_graph, new_run_config, run_card  # noqa: E402
from schema.io import FIXTURE_DIR, load_cards  # noqa: E402
from tests.conftest import with_row  # noqa: E402


def _path_taken(path) -> list[str]:
    steps = build_graph().stream({"card_path": str(path)}, new_run_config(), stream_mode="updates")
    return [node for step in steps for node in step]


@pytest.fixture
def broken_card(card1, tmp_path):
    """card1 with one worker's day total no longer matching the cells."""
    row = next(r for r in card1.rows if r.day_total.st == 8 and r.week_total)
    path = tmp_path / "broken.json"
    path.write_text(with_row(card1, row.resource_id, day_total="8/3").model_dump_json())
    return path


@pytest.mark.parametrize("path", sorted(FIXTURE_DIR.glob("*.json")), ids=lambda p: p.stem)
def test_real_cards_are_clean_and_skip_reconcile(path):
    assert run_card(path).flags == []
    assert _path_taken(path) == ["parse", "rules", "stats", "report"]


def test_broken_card_is_flagged_and_ranked(broken_card):
    report = run_card(broken_card)
    assert "R1" in {f.rule_id for f in report.flags}
    ranks = [["info", "low", "medium", "high", "critical"].index(f.severity) for f in report.flags]
    assert ranks == sorted(ranks, reverse=True)
    assert _path_taken(broken_card) == ["parse", "rules", "stats", "reconcile", "report"]


def test_unreadable_card_goes_straight_to_report(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{}")
    assert _path_taken(path) == ["parse", "report"]
    assert [f.status for f in run_card(path).flags] == ["parse_error"]


def test_report_names_each_check_that_did_not_run():
    path = next(FIXTURE_DIR.glob("*.json"))
    assert run_card(path).not_run == [nodes.L1_CROSS_CARD, nodes.L2]
    assert run_card(path, week_cards=load_cards()).not_run == [nodes.L2]


def test_cards_from_the_same_week_are_compared(cards, tmp_path):
    """A weekly total that only disagrees with another card is invisible on its own."""
    card = cards["card2-steven-powell-wkA"]
    other = cards["card1-steven-powell-wkA"]
    shared = {r.resource_id for r in other.labor_rows if r.week_total}
    row = next(r for r in card.labor_rows if r.week_total and r.resource_id in shared)
    wrong = row.week_total.model_copy(update={"ot": row.week_total.ot + 3})
    path = tmp_path / "card2.json"
    path.write_text(with_row(card, row.resource_id, week_total=str(wrong)).model_dump_json())
    assert run_card(path).flags == []
    assert "R4" in {f.rule_id for f in run_card(path, week_cards=[other]).flags}


def test_runs_do_not_share_flags(broken_card):
    graph = build_graph()
    first, second = run_card(broken_card, graph), run_card(broken_card, graph)
    assert len(first.flags) == len(second.flags)
