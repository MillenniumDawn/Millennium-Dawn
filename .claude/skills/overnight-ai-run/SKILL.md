---
name: overnight-ai-run
description: 'Run an unattended all-AI headless HOI4 game for a given number of years, keep follow-up runs going until a deadline, and turn the logs and saves into an issue set: economy (inflation, income, debt, GDP growth, military factories), focus pacing with every 180-day stall flagged, MD custom mechanic usage, error.log beyond noise, save integrity and load-back, infrastructure and knowledge gaps, and a tests/ proposal. Use when asked for an overnight, long, or multi-year AI run, e.g. "/overnight-ai-run 25".'
disable-model-invocation: true
---

Run Millennium Dawn headless with every country AI for the requested span. Keep the
machine busy with follow-up runs until the deadline. Report what the AI does with the
economy, its focus trees, and MD's custom mechanics, then turn that into issues, an
action plan, and a tests/ proposal.

**Syntax:** `/overnight-ai-run [years] [deadline]`. `years` defaults to 25 and counts
from 2000.1.1, so 25 ends on 2025.1.3. `deadline` defaults to 08:00 ET the next morning.
Requested arguments: $ARGUMENTS

## Goals

1. **Economy:** inflation, income, debt, GDP growth, and military factory count, for
   the world and for the majors.
2. **Focus trees:** flag every country that goes more than 180 days without completing
   a focus, and every single focus that takes more than 180 days. Say why each stall
   happens: tree exhausted, blocked by `available`, mutually exclusive, or zero AI
   weight.
3. **MD mechanics:** counter-terror, space, PMCs, the United Nations, influence, coups,
   investment, Belt and Road, energy, Antarctica, debt and the IMF, blocs, cyber and
   intelligence, MIOs, and any MD system added since the last run. Flag each one the
   AI cannot take, and each one it can take but does not use.
4. **error.log:** everything beyond known noise, with the script location.
5. **Saves:** structure, size trend, and a load-back of the final save.
6. **Gaps:** what the tools and the runs still cannot tell us.
7. **Output:** an issue set, an action plan (now, next, longer term), and a tests/
   proposal.

## Ground rules

The run is unattended. These rules keep it moving.

- Runs come first. When a run ends, launch the next one before analyzing the last.
- No `-debug` and no `-crash_data_log`. Together they slow the game about 2x. Turn on
  MD's no-debug logs with the startup effect below.
- Run from a dedicated detached worktree at `origin/main`. Never edit, switch, or
  check out the tree a running game loads: the engine hot-reloads changed files and
  voids the run.
- Check `pgrep -a -f hoi4` before every launch. Another session's game shares logs and
  CPU.
- Use only commands that will not stop for approval. If one might (a push, a new
  launcher script), send it right after a launch, so the game keeps running while you
  wait.
- Give exploration to Sonnet subagents. Tell them: read-only, no game launches, no
  commits, one plain command per call.
- Put a disclaimer on every finding: automated unattended runs, no player, not
  reproduced in game, parsers may err.
- Compare with earlier runs before calling anything new. List the commits between the
  runs (`git log --oneline <old>..<new>`) so commit effects are not read as randomness.

## Setup

1. Read the last overnight report, if one exists, and the issues it filed
   (`gh issue list --repo MillenniumDawn/Millennium-Dawn --search "AI run" --state all`).
2. Cut a run tree: `git worktree add --detach <worktree root>/Millennium-Dawn-overnight-<topic> origin/main`.
3. Write the startup effect to a scratch file:

   ```
   set_global_flag = GLOBAL_md_benchmark_logging
   if = { limit = { is_historical_focus_on = yes } log = "OVERNIGHT_RUN: historical focus on" }
   else = { log = "OVERNIGHT_RUN: historical focus off" }
   ```

   The flag turns on the tag-keyed `Monthly Benchmark`, `Weekly Economic Update`, and
   `Economy Breakdown` lines. The `OVERNIGHT_RUN:` line records the real historical
   setting.

4. Plan a dated save every six months. If the launcher has no snapshot option, add an
   untracked `tests/zz_overnight_snapshots.txt` to the run tree, one test per date:
   `snapshot_2005_01 = { fail = { date > 2005.1.1 } success = { always = no } }`. Each
   failure writes a `TEST_FAIL_snapshot_*` save (about 170-225 MB). Never commit it.
   Never load a save while it is present: tests re-arm on load and write a save every
   day.

## Launch

From the game folder, with Steam running:

```
timeout <seconds> gamescope --backend headless -- ./run_hoi4 -nosound -userdir=<kept profile> -start_tag=GRA -start_speed=4 -historical=yes -mr_hands_off
```

- `-mr_hands_off` makes every country AI, the start tag included. `-start_speed` is
  zero-based, so 4 is fastest.
- A kept `-userdir` profile holds its own `mod/` descriptor (point `path=` at the run
  tree), `dlc_load.json`, logs, and saves. Saves in it can be loaded back later.
- Budget about 8 minutes per game year without debug flags: 25 years is about 3.5
  hours. Set the timeout to about 1.3x that.
- Two games at once slow each to 10-13 minutes per game year. Total throughput still
  rises about 1.5x, but give a shared-machine run a 6-hour timeout for 25 years.
- For a manual run, put the startup effect and the snapshot bundle in a small overlay
  mod listed after MD in the profile's `dlc_load.json`. The run tree then stays clean.

hlab is one such launcher, a personal HOI4 headless client suite; ask Bird for it.
Example: `hlab hoi4 run --tag GRA --until 2025.01.03 --no-debug --startup-effect <file> --snapshots half --keep-saves --timeout 19000 --mod-path <run tree>`.
Its scenario profile is deleted after the run, so keep saves with `--keep-saves` and
use a kept profile for the load-back. End it early with `hlab hoi4 stop`, never by
killing the task.

## While the run plays

Spawn up to four Sonnet agents in one message. Give each the last report and notes,
and ask only for the delta:

- **Mechanics coverage:** each MD mechanic's AI entry point (`path:line`), whether the
  AI can use it, and a signal spec for `report_mechanic_usage.py` with keys verified
  against the scripts.
- **Infrastructure gaps:** what the analysis tools and the tests/ bundles still cannot
  measure, and what merged since the last run.
- **Focus stall causes:** for the countries idle longest in the last run, read their
  completed focuses from a snapshot and classify each frontier focus (mutually
  exclusive, blocked, zero weight, bypassed, unexplained) with `ai_path_report.py`.

Review each handoff before you use it.

## Follow-up runs

Queue these one at a time until the deadline, and launch the last one before it:

1. A same-settings run for variance. With three runs, each finding gets an
   odd-one-out vote.
2. A historical-off run. First run about ten game days and read the `OVERNIGHT_RUN:`
   line, since a launcher can ignore the setting.
3. Game-rule paths (`<TAG>_ai_behavior`) for countries that stalled.

## Save checks

1. `python3 tools/analysis/save_integrity.py <snapshots and final save, oldest first>`.
2. Load-back. Put the final save in a kept profile's `save games/`, and write
   `continue_game.json` in the profile root with the bare file name in `filename`. Absolute and
   `../` paths sit at the menu. Launch with
   `-continuelastsave -userdir=<profile> -start_speed=4 -mr_hands_off` for about 7
   minutes. Cut the snapshot bundle to tests dated after the save first, so the
   loaded game writes only new snapshots. It passes when game.log dates
   move past the save date and error.log shows no parse errors against the save.
   `Amount of factories needs to be greater than zero` is known: vanilla rescue
   operations set `cost_multiplier = 0` and save a zero cost.

## Analysis

Run repo tools by relative path. Read large JSON with `jq`, not whole. Check the
spam list too: `python3 tools/analysis/benchmark_report.py volume <game.log>` shows
decisions the AI takes thousands of times.

- **Economy:** `python3 tools/analysis/benchmark_report.py spread <game.log> <field> --every 12`
  for `Inflation`, `Debt`, `GDP`, and `Military`; add `--label "Economy Breakdown"` for
  `Income` and `Expense`. Use `series` for one country. Compute debt/GDP and growth per
  year from the same lines.
- **Run comparison:** `python3 tools/analysis/benchmark_report.py compare A=<log> B=<log>`.
  With three or more runs, `vote A=<log> B=<log> C=<log>` (add `--who TAG` for one
  country) marks the odd run out per metric, for "reproduced in N of M runs".
- **Focus pacing:** `python3 tools/analysis/focus_pacing.py --log <game.log> --save <snapshot> --save <snapshot> --mod-root <run tree> --gap-days 180`.
  Exit 1 means gaps over `--max-gaps` even if every unattributed line closed one.
  Otherwise exit 2 means some log lines could not be tied to a tag. A last gap after
  an exhausted tree does not count.
- **Mechanics:** `python3 tools/analysis/report_mechanic_usage.py tools/analysis/mechanic_usage_spec.json <snapshots>`.
  Add new signals to that spec rather than a private copy, so runs stay comparable.
- **Content reached:** `python3 tools/analysis/content_coverage.py --tag <TAG> --log <game.log>`.
- **Errors:** `python3 tools/analysis/benchmark_report.py errors <error.log>`. Compare the
  shapes with the last run's.
- **Script tests:** Copy the exact native `logs/tests/tests_*.log` from the run profile into the
  report bundle, then run `python3 tools/analysis/script_test_report.py <copied log>`.
  Compare the reported tests and counts with the planned run. A zero exit status
  does not mean the expected tests ran; mark missing or incomplete coverage as unverified.

## Report

Write the report to durable storage, not the scratchpad. Sections:

1. Bottom line: the top problems, most severe first.
2. What ran: commit, flags, speed, and raw data paths.
3. Economy: world quartiles by year and a majors table, with flags.
4. Focus pacing: every gap over 180 days, countries idle at the end, long single
   focuses, and causes.
5. Mechanics: signal per snapshot and a verdict (used, rare, never, player-only).
6. error.log beyond noise, with `path:line`.
7. Saves: integrity and load-back.
8. Issue set. Comment "reproduced" or "not reproduced" on existing issues and file only
   new findings, each with the disclaimer.
9. Action plan: now, next, longer term.
10. Knowledge gaps, and the tests/ proposal. Update the open tests/ proposal issue
    instead of starting a new one.

End with BLUF.
