# ConstructIQ (Claude.ai Project: "TimeCheckAI")

Construction timesheet anomaly detection for HCSS HeavyJob timecards.
Pipeline: Timecard -> L0 Parse -> L1 Rules (Max) -> L2 Stats baselines (Nalin) -> L3 LLM agent (Kylan) -> flag report.

## Who I am working with
Kylan owns `agent/` (LangGraph, vLLM serving) and `eval/` (LangSmith evals, demo). See `docs/kylan_constructplan.md`
for the week-by-week plan and `docs/project_brief.md` for the original objective and assumptions.

## Data reality
- Only 4 real timecards exist (project 31062-00, Westmorland Elementary). They are transcribed in `fixtures/cards/*.json`.
  No more HCSS data is available, so real baselines cannot be built from them. Treat them as test fixtures; L2 baselines
  need synthetic or seeded data (see `stats/` and the seeder).
- Where history is sparse, report `insufficient_data`, never an anomaly.

## Architecture rules
- The LLM orchestrates, deduplicates, ranks and explains. It never does arithmetic. Every number in a flag comes from
  `run_rules()` or Nalin's `score()`, fetched through a tool call, so it is traceable in LangSmith.
- LLM output must validate against the `Flag` schema (`schema/json/flag.schema.json`) with reject-and-retry.
- Keep model choice swappable; nothing in the graph may depend on one model's quirks.
- Stack: LangGraph, LangSmith, vLLM (Ollama for local dev), Pydantic v2, Streamlit or Gradio.

## Commands
    pip install -e ".[dev]"      # add ,agent / ,stats extras as needed
    pytest
    python -m rules              # run R1-R4 on every fixture
    python -m schema             # regenerate schema/json

## Style
Ruff, line length 100, Python >= 3.11. Pre-commit is configured.
