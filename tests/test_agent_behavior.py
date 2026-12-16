"""Agent graph behavior taken from README.md, docs/ and docstrings, beyond test_agent_graph.py."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("langgraph")

from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402

from agent import nodes  # noqa: E402
from agent.graph import build_graph, new_run_config, run_card  # noqa: E402
from rules import run_rules  # noqa: E402
from schema import Direction, EntityRef, Flag, Severity  # noqa: E402
from schema.io import FIXTURE_DIR  # noqa: E402
from tests.conftest import with_row  # noqa: E402

CLEAN_CARD = sorted(FIXTURE_DIR.glob("*.json"))[0]


def _flag(rule_id: str, severity: str = "medium", confidence: float = 0.5) -> Flag:
    return Flag(
        rule_id=rule_id,
        layer="L2",
        field="unit_rate",
        entity=EntityRef(card_id="c"),
        severity=Severity(severity),
        confidence=confidence,
        direction=Direction.NONE,
        rationale=f"{rule_id} fired",
    )


def _as_set(flags) -> list[str]:
    """Order-free, duplicate-preserving view of a flag list."""
    return sorted(f.model_dump_json() for f in flags)


@pytest.fixture
def broken(card1, tmp_path):
    """A card with two workers' totals broken, and its path."""
    ids = [r.resource_id for r in card1.labor_rows if r.day_total.st == 8][:2]
    assert len(ids) == 2
    card = card1
    for resource_id in ids:
        card = with_row(card, resource_id, day_total="8/3")
    path = tmp_path / "broken.json"
    path.write_text(card.model_dump_json())
    return card, path


@pytest.fixture
def bad_path(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{}")
    return path


def _cli(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "agent", *map(str, args)],
        cwd=Path(__file__).resolve().parent.parent,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_report_keeps_every_rule_flag_unchanged(broken):
    card, path = broken
    expected = run_rules(card)
    assert len(expected) > 1
    assert _as_set(run_card(path).flags) == _as_set(expected)


def test_stats_flag_on_a_rule_clean_card_is_reconciled(monkeypatch):
    """Routing must look at all flags, not just L1's, once score() lands."""
    reconciled = []
    original = nodes.reconcile
    monkeypatch.setattr(nodes, "stats", lambda state: {"flags": [_flag("L2.unit_rate")]})
    monkeypatch.setattr(nodes, "reconcile", lambda s: reconciled.append(1) or original(s))
    report = run_card(CLEAN_CARD)
    assert [f.rule_id for f in report.flags] == ["L2.unit_rate"]
    assert reconciled == [1]


def test_stats_flags_add_to_rule_flags(broken, monkeypatch):
    card, path = broken
    extra = _flag("L2.unit_rate")
    monkeypatch.setattr(nodes, "stats", lambda state: {"flags": [extra]})
    assert _as_set(run_card(path).flags) == _as_set([*run_rules(card), extra])


def test_reconcile_ranks_severity_before_confidence():
    flags = [
        _flag("low_sure", "low", 1.0),
        _flag("high_unsure", "high", 0.2),
        _flag("critical", "critical", 0.1),
        _flag("high_sure", "high", 0.9),
        _flag("info", "info", 1.0),
        _flag("medium", "medium", 1.0),
    ]
    items = nodes.reconcile({"flags": flags})["items"]
    assert [m.flags[0].rule_id for m in items] == [
        "critical",
        "high_sure",
        "high_unsure",
        "medium",
        "low_sure",
        "info",
    ]


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"not json", id="not-json"),
        pytest.param(b'{"card_id": "trunc', id="truncated"),
        pytest.param(
            b"\x89PNG\r\n\x1a\n\xff\xfe",
            id="binary",
            marks=pytest.mark.xfail(
                raises=UnicodeDecodeError,
                strict=True,
                reason="schema.io.load_card_or_flag does not catch UnicodeDecodeError (Max)",
            ),
        ),
    ],
)
def test_unparseable_file_is_reported_not_raised(tmp_path, content):
    path = tmp_path / "upload.json"
    path.write_bytes(content)
    report = run_card(path)
    assert report.card_id == "upload"
    assert [f.status for f in report.flags] == ["parse_error"]


def test_unparseable_card_reports_that_checks_did_not_run(bad_path):
    """Report docstring: not_run keeps a missing check from reading as a clean one."""
    not_run = " ".join(run_card(bad_path).not_run)
    assert "L1" in not_run
    assert "L2" in not_run


def test_one_graph_keeps_different_cards_apart(broken, bad_path):
    graph = build_graph()
    assert run_card(broken[1], graph).flags
    assert [f.rule_id for f in run_card(bad_path, graph).flags] == ["L0.parse"]
    clean = run_card(CLEAN_CARD, graph)
    assert clean.flags == []
    assert clean.not_run == run_card(CLEAN_CARD).not_run


def test_supplied_checkpointer_holds_the_finished_run(broken):
    """The plan requires checkpointing on: a rebuilt graph can read the finished run back."""
    card, path = broken
    saver, config = InMemorySaver(), new_run_config()
    result = build_graph(saver).invoke({"card_path": str(path)}, config)
    saved = build_graph(saver).get_state(config)
    assert saved.next == ()
    assert saved.values["card"] == card
    assert saved.values["report"] == result["report"]


def test_cli_prints_each_flag_and_the_missing_layer(broken):
    card, path = broken
    out = _cli(path)
    assert out.returncode == 0, out.stderr
    assert card.card_id in out.stdout
    for flag in run_rules(card):
        assert flag.rationale in out.stdout
    assert "L2 statistical baselines" in out.stdout


def test_cli_shows_a_parse_error_without_a_traceback(bad_path):
    out = _cli(bad_path)
    assert out.returncode == 0, out.stderr
    assert "L0.parse" in out.stdout


def test_cli_without_a_path_shows_usage():
    out = _cli()
    assert out.returncode != 0
    assert "python -m agent" in out.stderr
    assert "Traceback" not in out.stderr
