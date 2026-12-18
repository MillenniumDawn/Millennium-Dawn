---
name: changelog
description: "Record player-facing changes in Changelog.txt. Skip internal-only work. Use when asked to add or deduplicate entries, start a new version, or refresh beta or release changelog pages."
---

Record only what changes for players in `Changelog.txt`. Follow the [Changelog Guide](../../../docs/src/content/resources/changelog-guide.md).

Optional argument: a version string (e.g. `v1.13.0`) to start a new version heading above the current top-most one. Without it, entries go under the existing top-most version.

Requested arguments: $ARGUMENTS

Steps:

1. Get the branch diff and commit history:

   ```
   git log origin/main..HEAD --oneline
   git diff origin/main...HEAD --stat
   git diff origin/main...HEAD
   ```

2. Decide by impact, not file path. On mixed PRs, write one line per distinct player-facing change.
   - Omit internal work: agent instructions, contributor docs, tools, CI, tests, logging, and refactors that do not affect players. If a refactor fixes a bug or improves game performance, describe that outcome, not the implementation.
   - The catch-all `AI:` entries cover tuning weights, strategies, AI-only gates, and path or historical choices. Still list new or reworked AI systems, player-facing rules, mechanics, content, and non-AI fixes.
   - If nothing qualifies, report why and stop before editing or formatting `Changelog.txt`. An explicit cleanup, version, or release-page request is a separate operation.

3. Read the current version of `Changelog.txt` (everything above the second `vX.Y` heading). Run `python3 tools/merge_changelog.py --preview`. Note the category headings, and any entry that already covers part of this branch's change.

   **Only use categories that already exist in the file.** Do not invent new names. If a change doesn't fit any existing category, use the closest match. Typical categories: Achievements, AI, Balance, Bugfix, Content, Database, Factions, Game Rules, Graphics, Localization, Map, Map Modes, Performance, Quality of Life, Sound, Technology, User Interface.

4. Write each entry:
   - BLUF, one line: ` - [TAG] <Past-tense verb> <what the player sees> (Issue #N).` Lead with the outcome. No cause clauses ("which left...", "because..."), no "It now..." follow-up sentence, no before/after numbers unless they are the change itself. Aim for under 120 characters before the issue suffix. Depth belongs in the commit and PR body.
   - Do not combine distinct player-facing changes into a run-on sentence.
   - Extend instead of duplicating. If an existing entry covers the same change, add your tag (`[ENG]/[FRA]`) or issue number (`(Issue #12, #34)`) to it. Do not write a parallel line.
   - The same change for several countries is one line with joined tags (`[ERI]/[ETH]`). For many countries, use an untagged line that lists them ("for ALG, CUB, and DEN").
   - `[TAG]` prefix for country-specific changes. No tag for global changes.
   - Past tense ("Added", "Fixed", "Reduced", "Reworked"). Name the focus, event, decision, or mechanic. Mention issue numbers from the commits.
   - No em dashes. End the sentence with a period instead.

   What NOT to write:
   - Padding filler. "Fixed an issue where the AI would not behave correctly" is too vague. Say what changed, e.g. "Fixed AI sending volunteers to countries it cannot reach".
   - Internal terminology players don't know ("immediate block", "trigger scope").
   - Future tense ("Will add"). Use "Added".
   - Per-country copies of the same sentence.

5. Insert the entries under the top-most version, in their existing categories. Don't hand-sort or fix spacing; `--fix` does both. Do not create a new version heading unless $ARGUMENTS contains a version string. If it does, add the heading above the current top-most one. Before you do, ask whether to write the finished version's release page first (see Docs pages).

6. Run `python3 tools/merge_changelog.py --fix`. It does all of this:
   - normalizes bullets, spacing, `[A]/[B]` tags, and final periods;
   - removes exact repeats within a category;
   - sorts each category;
   - warns about exact repeats across categories.

   For a repeat involving your changes, keep the entry in the category that fits best.

7. Run `python3 tools/merge_changelog.py --preview` again. Clear each finding that includes your entries:
   - **Same entry for other tags**: use the combined line it prints.
   - **Near-duplicate entries**: keep one line, with every tag and issue number listed after "keep".
   - **Shared phrase**: fold the lines into one entry that keeps the listed tags and issue numbers. Use joined tags, or a country list for many tags.

   Report findings that involve only other entries. Do not rewrite them unless asked. Finish with `python3 tools/linting/check_changelog.py`, which must print nothing.

8. If you merged main and both sides changed `Changelog.txt`, rerun steps 6 and 7 and commit any fixes. A union merge leaves new lines unsorted.

Docs pages (only when asked):

- `python3 tools/merge_changelog.py --beta` refreshes `docs/src/content/misc/beta-changelogs.md` from the current version. Run it when a beta build is cut.
- `python3 tools/merge_changelog.py --release "Name"` writes the release page for the current version under `docs/src/content/changelogSections/`. It renders only the top version, so run it before adding the next version heading.
- Both run `--fix` first. Afterward, run `bun run lint:md` in `docs/` (see `docs/CONTRIBUTING.md`).

Report the lines added or extended, any skip and its reason, and any warnings or preview findings left.
