# ConstructIQ Work Plan — Kylan (Agent, Eval, Demo)

Nov 10, 2026 · @nalin joshi

## Your role

You own the agent itself and the proof that it works: the LangGraph orchestration, open-source model serving, structured prompting, the LangSmith evaluation suite, and the demo we put in front of Teichert.

Where you sit in the pipeline: Timecard → L0 Parse + L1 Rules (Max) → L2 Statistical baselines (Nalin) → **L3 LLM agent → flag report**, plus the PE-feedback loop. You are L3, the harness everything runs in, and the entire evaluation layer.

Why this is the proof layer: the pitch stands or falls on two artifacts you produce — a live demo and an eval report with real precision/recall numbers. You also enforce the architecture's core discipline: the LLM orchestrates, deduplicates, ranks, and explains; it never does arithmetic. Every number in a flag comes from Max's rules or Nalin's engine, fetched through a tool call, so every rationale is traceable in a LangSmith trace. That discipline is what lets us say "auditable" with a straight face.

## Interfaces and sync points

You receive: Max's `schema.py` + card fixtures (day 2), Max's `run_rules()` (R1–R4 Fri W1, R5–R8 Tue W2), Max's seeder (Fri W2), Nalin's taxonomy (Fri W1), and Nalin's `score()` + tool functions (W2–W3).

You hand off:

| Deliverable | What it is | When |
| --- | --- | --- |
| Serving endpoints | vLLM text model + vision model (Max's parser calls it) | Tue, Week 1 |
| LangGraph skeleton | graph with stub nodes, checkpointing on | Thu, Week 1 |
| Wired graph | real rules + stats + LLM nodes, end-to-end | Wed, Week 2 |
| LangSmith suite | datasets, tracing, 3 evaluators, first numbers | Fri, Week 2 |
| Demo app + eval report | the two pitch artifacts | Wed, Week 3 |

Sync points: Fri Week 1 — schema + taxonomy freeze. Wed Week 2 — integration day (you drive it). Mon Week 3 — demo rehearsal (you run it).

Note: your serving endpoint is on the critical path for Max's Week-2 parser — it ships Tuesday of Week 1, before anything else.

## Week 1 (Nov 11–17): serving, skeleton, tracing

**1. Model serving (Mon–Tue).**

What: stand up vLLM (GPU box, or rent one) serving a current open-weights instruct model — Qwen or Llama class, 8–70B, chosen by latency on your hardware — plus a vision-language model endpoint for Max's image parser. Verify guided/structured JSON decoding works on both. Ollama is the acceptable laptop fallback for development.

Why first: every teammate's Week-2 work calls these endpoints — Max's parser and your own LLM nodes both block on it, which is why it ships Tuesday.

Contributes: the open-source, no-API-dependency stance is itself a pitch point — "deployable inside the contractor's walls" matters to a company whose timecards become invoices.

**2. LangGraph skeleton (Tue–Thu).**

What: define the graph state (`card`, `flags`, `report`) and the node sequence parse → rules → stats → reconcile → report, with stub implementations for every node; checkpointing on.

Why stubs: the integration surface exists before the real parts do, so when Max's rules and Nalin's `score()` land in Week 2 they drop into named slots instead of forcing a redesign.

Contributes: the skeleton *is* the agent — everything after this is filling slots.

**3. LangSmith setup (Fri).**

What: tracing wired into the graph from the first run, empty datasets registered for the three eval surfaces (parsing, flags, explanations), run-metadata conventions agreed.

Why from day one: traces mean every bug has a replay, and every demo claim has a receipt.

Contributes: the evaluation story we promised — "evaluable by tools like LangChain" — made concrete.

## Week 2 (Nov 18–24): wire it, prompt it, measure it

**1. Wire the real components (Mon–Tue).**

What: replace the stubs — Max's `run_rules()` and Nalin's `score()` become graph nodes; Nalin's `query_baseline` and `explain_score` register as tools callable by the LLM node.

Why tools rather than prompt-stuffing: the LLM asking the engine keeps numbers out of the model's mouth and inside deterministic code, and makes every lookup visible in the trace.

Contributes: Wednesday of this week is integration day — you drive it; by end of day the graph runs end-to-end on one real card.

**2. Reconcile + report prompts (Tue–Thu).**

What: two LLM nodes. Reconcile: deduplicate overlapping flags (one root cause often fires three rules), merge, and rank by severity × confidence × estimated dollar impact. Report: draft the PE-facing summary with a per-flag rationale that cites the rule or baseline behind it. Output is validated against the shared `Flag` schema with reject-and-retry.

Why structured output: the LLM's behavior is only evaluable if it is typed — free text cannot be scored for precision/recall.

Contributes: this is the part a PE actually reads; it is also what gets graded by your explanation evaluator.

**3. Eval harness + first numbers (Thu–Fri).**

What: build LangSmith datasets from Max's seeding harness (one dataset per anomaly class), then implement the three evaluators — (1) parsing cell-level F1 against the hand-transcribed truth, (2) flag precision/recall and severity calibration per class, (3) an LLM-as-judge rubric for explanations: does the rationale cite the right rule or baseline, state the expected range, and justify the severity? Produce the first end-to-end numbers by Friday.

Why per-class: "92% recall" is a weak claim; "catches 19 of 20 inflated-OT seeds and 20 of 20 arithmetic breaks, at 95% precision" is a pitch.

Contributes: evals #1–#3 — the numbers that go on the evaluation slide, and the harness that later scores the agent against human PEs in the pilot benchmark.

## Week 3 (Nov 25–Dec 1): the two pitch artifacts

Thanksgiving falls on Thursday — plan everything for Mon–Wed.

**1. Demo surface (Mon–Tue).**

What: a thin app (Streamlit or Gradio is fine — polish is not the point) — pick or upload a card → annotated card view with flags inline, plus a ranked flag list with rationales and confidence labels. One toggle switches between a clean card and the same card with seeded anomalies.

Why that toggle: it is the pitch beat. "Here is a normal day — nothing fires. Here is the same day with three injected anomalies — caught, explained, ranked." Nothing sells anomaly detection like watching the null case stay quiet.

Contributes: pitch artifact #1.

**2. Eval report (Tue).**

What: auto-generate the report from the LangSmith runs — the per-class precision/recall table, parsing F1, and two or three exemplar traces showing a flag's full lineage from cell to rationale. Export as a clean one-pager.

Why auto-generated: it reruns in minutes when thresholds move, and after the pilot it reruns on real Teichert data with zero changes — which is exactly the before/after story we will want to tell.

Contributes: pitch artifact #2, and the template for the post-pilot benchmark against human PEs (agreement rate, catch rate, minutes per card).

**3. Rehearsal + hardening (Wed).**

What: run the scripted demo path twice with Max and Nalin; cache a full set of completed runs as the offline fallback in case live inference hiccups; dry-run the failure modes (a card that fails parsing, a code with no history) so the Q&A answers are rehearsed, not improvised.

Why: live demos fail in exactly one way — unrehearsed — and the sparse-history question is guaranteed to come up.

Contributes: the difference between a demo and a pitch.

## Done means / stack

Done when: the graph runs end-to-end on all 4 real cards plus the seeded set · all three evaluators reporting in LangSmith · demo rehearsed twice with cached fallback · everything reproducible from one `make demo` target.

Stack: LangGraph, LangSmith, vLLM (Ollama for local dev), Pydantic v2, Streamlit or Gradio.

One standing decision you own: which exact model checkpoints to serve. Pick by latency and structured-output reliability on your hardware in Week 1, and keep the choice swappable — model-agnosticism is part of the pitch, so nothing in the graph may depend on a specific model's quirks.
