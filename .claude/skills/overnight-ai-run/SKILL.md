---
name: overnight-ai-run
description: Run an unattended multi-year AI campaign, compare logs and saves, and report reproducible issues.
disable-model-invocation: true
---

# Overnight AI run

Arguments: $ARGUMENTS (`[years] [deadline]`). Default: 25 years from 2000.1.1
through 2025.1.3, follow-ups until 08:00 ET the next morning. Run headless with
every country under AI control. Preserve evidence outside the repository.

## Prepare

1. Read the last report and check existing findings with
   `gh issue list --repo MillenniumDawn/Millennium-Dawn --search "AI run" --state all`.
   Compare revisions with `git log --oneline <old>..<new>` before attributing differences.
2. Use a dedicated run tree:
   `git worktree add --detach <worktree-root>/Millennium-Dawn-overnight-<topic> origin/main`.
   Record its commit. Never switch or edit it during a run. Hot reload invalidates results.
3. Create a scratch startup effect to enable benchmark logs without debug flags
   and verify the historical setting in `game.log`:

   ```hoiscript
   set_global_flag = GLOBAL_md_benchmark_logging
   if = { limit = { is_historical_focus_on = yes } log = "OVERNIGHT_RUN: historical focus on" }
   else = { log = "OVERNIGHT_RUN: historical focus off" }
   ```

4. Plan dated text saves every six months plus a final save. Check free space
   first. Use separate profiles so saves and logs cannot mix. Check for other
   games before each launch. Never interrupt another session.

## Launch

With Steam running and `hlab` installed, check `hlab hoi4 status`, then adapt:

```text
hlab hoi4 run --tag GRA --until 2025.01.03 --no-debug --startup-effect <file> --snapshots half --keep-saves --timeout 19000 --mod-path <run-tree>
```

Use measured time on this machine to adjust the timeout. Verify actual dates,
`OVERNIGHT_RUN:`, `Monthly Benchmark`, `Weekly Economic Update` and `Economy Breakdown`.
Keep the run directory, including native test reports. Stop only your own run
with `hlab hoi4 stop` (specify `--slot N` if needed), never by killing the task.

For another launcher use a private display and `-userdir`, a mod descriptor
pointing to the run tree, and `dlc_load.json` enabling MD then the startup
overlay. Use `-nosound -start_tag=GRA -start_speed=4 -historical=yes -mr_hands_off`.
Omit `-debug` and `-crash_data_log`. Without native snapshots, use a disposable
overlay with one dated test per snapshot:

```hoiscript
snapshot_2005_01 = { fail = { date > 2005.1.1 } success = { always = no } }
```

Its deliberate failure writes `TEST_FAIL_snapshot_*`. Never commit these tests,
include them in a pass-rate baseline or reload a save with past tests enabled.
They rearm on load and write a save every day.

## Follow-ups

Run one game at a time. Start the next approved run before analyzing the last.
Do not start another after the deadline. Preserve each run's outputs first.

1. Repeat the settings for variance. Three runs allow an outlier vote.
2. Try historical AI off. Verify the log marker after ten game days before a long run.
3. Exercise `<TAG>_ai_behavior` paths for stalled countries.

While the game runs, compare tool coverage with the last report. If delegating,
assign read-only review of mechanics, measurement gaps or stalled focuses.
Reviewers use one plain command per call, never launch games or commit. Verify handoffs.

## Evidence

Use `python3 tools/analysis/<script>` from the repo root. Read only relevant
fields of large reports. See [analysis tools](../../../tools/README.md#analysis-analysis)
for gap attribution, incomplete results and test report interpretation.

- **Economy:** `benchmark_report.py spread <game.log> <field> --every 12` for
  Inflation, Debt, GDP and Military. Use `--label "Economy Breakdown"` for Income
  and Expense. Use `series` for majors. Calculate yearly growth and debt/GDP from
  matching observations. Compare runs with `compare A=<log> B=<log>` or
  `vote A=<log> B=<log> C=<log>` (optionally `--who TAG`).
- **Pacing:** `focus_pacing.py --log <game.log> --save <snapshot> --save <final> --mod-root <run-tree> --gap-days 180`.
  Repeat `--save` oldest first. Check gaps over 180 days, end idleness and single
  focuses over 180 days separately. A completion gap alone cannot prove duration.
  Compare snapshots and `ai_path_report.py --tag TAG` for exhaustion, blocked
  prerequisites, mutual exclusions, bypasses and zero weights. Mark unknowns.
- **Mechanics:** `report_mechanic_usage.py tools/analysis/mechanic_usage_spec.json <snapshots>`
  and `content_coverage.py --tag TAG --log <game.log>`. Trace AI entry points for
  counter-terror, space, PMCs, UN, influence, coups, investment, Belt and Road,
  energy, Antarctica, debt, IMF, blocs, cyber, intelligence, MIOs and new systems.
  Distinguish unused, inaccessible and unmeasured. Propose verified signals for
  the shared spec. Check repeated actions with `benchmark_report.py volume <game.log>`.
- **Errors and tests:** compare `benchmark_report.py errors <error.log>` with the
  baseline. Run `script_test_report.py <exact native report>` on the retained
  `tests_*.log` for this run. Check test identities and counts against the plan.
  A zero exit code alone is not coverage. Report missing evidence.
- **Saves:** `save_integrity.py <snapshots and final save, oldest first>`. Check size
  and structure. Resume the final save without the snapshot overlay using
  `hlab hoi4 run --load <save> --seconds 420 --no-debug --mod-path <run-tree>` or
  a private profile's `save games/` and `-continuelastsave` with the bare filename
  in `continue_game.json`. Require dates beyond the save and no save parse errors.
  Compare zero-cost rescue operation errors against vanilla before attributing them.

## Report

Save the report in durable storage. Lead with severity, commit, settings, dates,
speed and evidence paths. Include world quartiles by year, majors, gaps and
causes, per-snapshot mechanic signals, non-baseline errors with `path:line`,
save results, measurement gaps, priorities and a `tests/` proposal.

For authorized issue updates, report reproduction counts on existing issues,
update the existing test proposal and file only new findings. Note on each that
this was automated AI play without a human reproduction and parsers can err.
Use the required issue disclosure. End the report with BLUF.
