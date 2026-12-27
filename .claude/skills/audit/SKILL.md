---
name: audit
description: Audit a file or branch before merge for correctness, edge cases, performance, simplicity and content.
---

**Syntax:** `/audit [file_path]`. With a path, review that file. Without one, review
every file the branch changes against `main`.

## 1. Gather context once

Collect once. Give each reviewer only relevant hunks, paths and shared findings.
Read additional context at the source as needed. Do not repeat the full diff.

- File mode: read the file, note its subsystem and hot-path exposure, and identify the
  files it calls or is called by.
- Branch mode: `git diff origin/main...HEAD`, `git log origin/main..HEAD --oneline`, and
  `git diff --name-only origin/main...HEAD`.

Skip generated and binary assets.

## 2. Pick the lanes

- Trivial change (one small file, under about 80 changed lines, no hot path or
  cross-country logic): review it inline. Dispatch at most one focused agent.
- Localisation only: `code-quality-reviewer` with the English localisation rules.
  Include `performance-analyzer` only for runtime work such as scripted lookups.
- Normal change: the lanes below, minus any with nothing in scope.

## 3. Launch the reviewers in parallel

Assign every lane read-only review, even when the user requested fixes. Reviewers
report findings only. The parent owns edits after merging the findings. If a role
is unavailable, apply its checklist inline.

- `code-quality-reviewer`: correctness, standards, readability, localisation.
- Adversarial edge cases: `code-quality-reviewer`, applying
  `.claude/docs/bug-patterns.md`.
- `performance-analyzer`: `.claude/docs/performance-patterns.md`.
- Simplification: `code-quality-reviewer` with `.claude/docs/simplification-patterns.md`.
- Content design: `code-quality-reviewer` using the [content review](../content-review/SKILL.md) checks.
- `tools-reviewer`: only when `tools/**` changed. Dispatch it here, never from inside
  another lane.

### System bloat check

When the change adds or reworks a system with its own prefix, the simplification lane
starts here, before reading for style. Count first, then report:

1. **Flags and variables.** List every flag and variable the system sets, clears and
   reads. For each one, name the variable, array, modifier or date that already answers
   it. Report every one that has an answer, every one with no reader, and every set of
   flags or variables that one stage variable or array can replace. Rules:
   [State the game can already answer](../../docs/simplification-patterns.md#state-the-game-can-already-answer).
2. **Relays.** List hidden events that only wait or forward, and yearly blocks that set
   "dispatched" flags. Report each one the system's monthly pulse can replace.
3. **Guards and checks.** Report any limit block repeated in three or more events or
   decisions, any check another line already proves, and any lookup with a branch per id
   that only prints a name the game can print.
4. **Recurring work.** Report per-country `on_monthly` or `on_daily` blocks, more than one
   loop over the same array in a pulse, `every_country` over a group that has an array, and
   `target_array` scans that mostly miss. Compare totals with
   `python3 tools/analysis/tick_audit.py`.
5. **Logs.** Report logs in `immediate` blocks, hidden events and scripted effects that
   repeat an option's or decision's own log.
6. **Files.** Report more than one file for the system in the same engine directory or in
   `localisation/english/`.
7. **AI weights.** Report a political power balance check in an event's `ai_chance` or
   option `trigger`, an extra treasury check beside the standard bankruptcy line, a check
   for a cost the option does not have, and an `add` after a lowering `factor`. Rules:
   "Cost-aware AI weights" in [events](../../docs/event-reference.md) and
   [decisions](../../docs/decision-reference.md#cost-aware-ai-weights).
   Also report a flat weight that ignores the variable the option changes, opposing
   decisions the AI can alternate between, and an open membership every AI country joins.
8. **Style.** Report more than about 15 decisions in one category, decisions with no
   section comments, and a hand-written tooltip that repeats numbers the effects can show.
   Compare with `common/decisions/Spain.txt` and `events/Spain.txt`.
9. **Dead paths.** Check date and counter conditions against each other. A branch whose
   conditions can never be true together is dead, with its events and localisation.

Give the before count and the smallest replacement for each finding. A new system that
fails items 1 to 4 is not ready to merge.

### Repo clutter check

Run this on every branch, and on the docs of any system the change touches. List new
files with `git diff --name-only --diff-filter=A origin/main...HEAD`. Report each of
these for deletion, as a merge blocker when the branch adds it:

1. **Test paperwork.** Playtest plans, acceptance or smoke checklists, and test run
   sheets. They go in the PR or issue.
2. **Debug notes.** Console recipes, log-code tables, and lists of errors found during
   development. A general engine trap becomes one rule in
   [Scripting Edge Cases](../../docs/scripting-edge-cases.md).
3. **Status text.** Port progress, "still required" lists, test evidence, tested commits
   and fix dates inside a doc.
4. **Unlisted docs.** Run `python3 .claude/check_skills.py`. It fails on a file in
   `.claude/docs/` that `documentation-references.md` does not list.
5. **Stale docs.** Text about files, flags, log lines or tests that no longer exist.
   Search the code for each name before trusting the doc.
6. **Design write-ups.** A new doc that explains how one system is built: its stages,
   files, costs, IDs or invariants. The code is the reference. Keep only a trap that
   applies to other systems, in the reference for that topic.

## 4. Merge the findings

Wait for every lane, then report per file:

1. File summary: purpose and hot-path exposure, in one sentence.
2. Correctness and standards.
3. Edge cases. Mark save-corruption, soft-lock, and crash risks `[critical]`.
4. Performance, with severity.
5. Simplification.
6. Content, with category labels and `[blocker]` tags.
7. Cross-cutting concerns.
8. Action items, blockers and critical findings first, with file and line.

Drop empty sections. When two lanes flag the same line, keep one entry with both
reasons, or the more detailed explanation when the reason is the same. Never drop a
finding because it appears twice. Flag an uncertain finding for human review.

When the branch has an open PR, check that its title and body describe what the diff
changes. A mismatch, or a missing body, is a blocker. Name what the body claims that the
diff lacks and what the diff contains that the body omits.

## 5. Apply fixes when asked

Edit in place, critical findings first. Stay within the reviewed files. Verify by re-reading
the changed lines. Do not re-dispatch the lanes or run validators unless asked.
