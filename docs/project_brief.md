# Construction Timesheet Anomaly Detection Agent

Nov 10, 2026 · @nalin joshi

## Objective

Build an agent that takes a construction timesheet card as input and flags anomalous values, per task, in three fields:

1. Hours worked
2. Overtime hours
3. Equipment standby hours

## End Goal

The agent learns, from historical data on similar tasks, how many hours each task type typically requires. For every new timesheet, it evaluates two things:

1. **Consistency with the historical baseline.** Do the logged values fall within the historical trend for that specific task?
2. **Consistency with the site's logged hours.** Do the hours the workers at this construction site recorded on the timesheet agree with what the historical data says that task should take?

A value is flagged as anomalous when it deviates meaningfully from the task-specific baseline, not from a single global threshold.

## Working Guidelines

- State assumptions explicitly.
- Separate modeling and conceptual reasoning from implementation steps.
- Flag uncertainty, especially where historical data for a task is sparse.

### Proposed assumptions (to confirm)

- **Similar tasks:** grouped by task type. Where history allows, narrow the group by trade or crew. When a specific group has too little history, fall back to the broader task type.
- **Distribution:** logged hours are positive and right-skewed, so the model works on the log scale. Assumed log-normal until the data says otherwise.
- **Minimum history:** a baseline is trusted only after a set number of prior timesheets for that task (N to be set once the sample is reviewed). Below N, the value is reported as insufficient history, not as anomalous.
- **Anomaly rule:** a value is flagged when its robust z-score (median and MAD on the log scale) exceeds a cutoff, e.g. |z| > 3.5. The cutoff is a starting point, not a tuned value.
- **Per-field baselines:** hours worked, overtime and standby each get their own baseline. Overtime and standby are often zero, so they need a zero-inflated treatment rather than the log-normal above.

### Open uncertainty

- How many tasks in the sample have enough history to form a baseline is unknown until the timecards are profiled.

## Context

The sample data is the set of HCSS timecards for this project.

- [ ] Attach the HCSS timecard file. No file is present in the workspace yet, so the baseline cannot be built until it is.
