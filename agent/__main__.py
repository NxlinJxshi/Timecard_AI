"""Run one card and show each step: ``python -m agent fixtures/cards/<card>.json``"""

from __future__ import annotations

import sys

from agent.graph import build_graph, new_run_config, prepare


def main(path: str) -> None:
    inputs, context = prepare(path)
    steps = build_graph().stream(inputs, new_run_config(), context=context, stream_mode="updates")
    for step in steps:
        for node, update in step.items():
            print(f"[{node}] wrote: {', '.join(update or {}) or 'nothing'}")
    final = context.pseudonyms.restore(update["report"])
    print(f"\n{final.card_id}: {len(final.items)} problem(s) from {len(final.flags)} flag(s)")
    for item in final.items:
        print(f"  {item.severity.upper():8} {', '.join(item.ids)}  {item.reason or ''}")
        for f in item.flags:
            print(f"           {f.rule_id}  {f.rationale}")
    for note in final.notes:
        print("note:", note)
    print("not run:", ", ".join(final.not_run) or "none")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
