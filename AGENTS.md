# Millennium Dawn

HOI4 mod (2000-present). Use [.claude/skills/](.claude/skills/README.md) in every
client, not a separate copy under `.agents/`.

## Guardrails

- Stay in scope. Edit and review English localisation only. Never flag differences
  in other languages. Treat `resources/` as read-only unless explicitly asked.
- Verify exact IDs, case, scope and tooltip behavior at the definition, not a use.
  HOI4 only: scripted effects and triggers take no inline parameters.
- Use a fresh campaign for gameplay checks. Unless requested, no old-save tests,
  migrations, shims or review blockers for old saves.
- Keep the working directory fixed. Use absolute paths or per-command flags.
- Never commit playtest checklists, debug notes, port status or design write-ups of a
  system. Notes go in the PR or issue. The code is the reference.
- `Changelog.txt` is for players. Skip internal work even in game files. On mixed
  PRs list only [player-facing changes](docs/src/content/resources/changelog-guide.md).

## Branch naming

Branch before editing: `issue/<number>-<slug>` for issues, otherwise `fix/`,
`feat/`, `docs/` or `chore/` plus a 2-5 word kebab-case slug. No agent prefixes,
session IDs, commit signing, attribution trailers or generated footers.

## Implementation

- Prefer plain, local code and existing state. No speculative options or fallbacks.
  Extract only for meaningful reuse or a clearer boundary. Flags record only
  historical transitions or otherwise unqueryable state.
- Remove dead code in scope. Separate cleanup from gameplay. Comment only a
  non-obvious reason in one line. Only scripted effects/triggers needing caller
  inputs get the [required header](docs/src/content/resources/code-stylization-guide.md#doc-header).
- Match nearby style. Script: tabs, opening brace on the same line, closing brace
  at outer indent, one blank line between elements, simple checks on one line.
- UTF-8: `.txt` without BOM, English `.yml` with BOM. Lowercase new IDs after
  `TAG_`, even for mixed-case targets. Do not rename existing IDs.
- Building and resource GDP factors: only `@gdp_*` in `common/scripted_effects/00_money_system.txt`.

## Validation

- Leave content validation to PR CI unless requested. Use staged hooks or
  `pre-commit run --files <changed paths>`, never `--all-files`. Exclude unrelated formatting.
- Before changing or debugging validation read [Validation Pipeline](.claude/docs/validation-pipeline.md).
- For `tools/`, follow [tools/README.md](tools/README.md) for writes and review.
  Install `dev` and `runtime` from `pyproject.toml` (by name for pip <25.1), then
  run `python -m pytest` before merge. Fix regressions here. Never drop, skip or weaken tests.
- Test reusable behavior with synthetic fixtures, not country contracts, IDs, balance or layouts.
- Docs site: [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md). Formatting tools:
  [standardization](tools/standardization/README.md). Branch summary: `python3 tools/analysis/review_branch.py [base-branch]`.

## Output: BLUF

- Lead replies, reviews, handoffs and PRs with the conclusion. Give findings,
  impact, blockers and verification, including failures and skipped checks. Cite
  `path:line`. No preambles, praise, narration, empty sections or repeated summaries.
- Start PR bodies with `## Bottom line`. End replies, handoffs and PR bodies with
  `BLUF`. Keep the marker out of code, game text and guides. Use American English
  and no em dashes. Docs lead with the action; keep procedures in order.
- Include the applicable exact body line for generated PRs and issues:
  - `This is an AI-generated PR. Please review accordingly.`
  - `This is an AI-generated issue. Please review accordingly.`

## Read for the Task

Before editing, read only matching sections under `.claude/docs/` unless noted.

- All scripting: `hoi4-data-structures.md`, `scripting-edge-cases.md`.
- Focuses: `focus-tree-reference.md`, `search-filters.md`. Events: `event-reference.md`.
  Decisions: `decision-reference.md`. Ideas: `idea-reference.md`. MIOs: `mio-reference.md`.
- AI, templates, equipment: `ai-strategy-reference.md`, `ai-equipment-reference.md`.
  Land OOBs: `oob-design-reference.md`, `oob-variants-reference.md`.
- English: `localisation-rules.md`; parties also `party-loc-reference.md`.
- GUI: `scripted-gui-rules.md`, `scripted-gui-patterns.md`. Map modes: `map-mode-reference.md`.
- UN, elections, recognition: `un-system-reference.md`. Formables, EU end-states,
  UAR, union cosmetics: `formable-reference.md`. Factions and leader annexation
  or puppeting: `faction-rules.md`.
- Intelligence upgrades: `common/intelligence_agency_upgrades/README.md`.
  Menu/loading art: `loading-screen-system.md`. Models, entities, landmarks:
  `entity-system.md`. Mesh cuts and model weight: `model-optimization.md`.
  Power and energy tech: `energy-power-balance.md`.
- Hot paths/repeated logic: `performance-patterns.md`, `simplification-patterns.md`.
  Reviews: `known-false-positives.md`, `bug-patterns.md`. Renames: `refactor-checklist.md`.
- Subagents: `agent-conventions.md`. Other topics: `documentation-references.md`.
