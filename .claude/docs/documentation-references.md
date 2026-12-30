# Documentation References

## Local Documentation (`resources/documentation/`)

Offline references for HOI4 scripting, copied verbatim from the game's own `documentation/` folder. Read these to look up valid effects, triggers, modifiers, or other engine features. Refresh them after a HOI4 version bump with `python3 tools/validation/refresh_vanilla_data.py --only docs`.

| File                                 | Contents                                                |
| ------------------------------------ | ------------------------------------------------------- |
| `effects_documentation.md`           | All effects by scope (COUNTRY, STATE, CHARACTER, …)     |
| `triggers_documentation.md`          | All triggers by scope                                   |
| `modifiers_documentation.md`         | All modifiers by category (army, navy, country, …)      |
| `dynamic_variables_documentation.md` | Read-only dynamic variables by scope                    |
| `loc_formatter_documentation.md`     | Localization formatters (`idea_desc`, `tech_effect`, …) |
| `loc_objects_documentation.md`       | Localization scope objects and their properties         |
| `script_collection_input.md`         | Collection inputs (`game:all_countries`, …)             |
| `script_collection_operator.md`      | Collection operators (`faction_members`, `limit`, …)    |
| `script_concept_documentation.md`    | Bindable/formatted loc, collections, script constants   |
| `script_math_functions.md`           | Math functions for `value = { ... }` expressions        |
| `console_commands_documentation.md`  | Console commands and tweakable variables                |

## External Wiki References

Use for broader modding context not covered in local docs:

- [Focus Tree Modding](https://hoi4.paradoxwikis.com/National_focus_modding)
- [Decision Modding](https://hoi4.paradoxwikis.com/Decision_modding)
- [Event Modding](https://hoi4.paradoxwikis.com/Event_modding)
- [Idea Modding](https://hoi4.paradoxwikis.com/Idea_modding)
- [Scopes](https://hoi4.paradoxwikis.com/Scopes)
- [On Actions](https://hoi4.paradoxwikis.com/On_actions)
- [AI Modding](https://hoi4.paradoxwikis.com/AI_modding)
- [Scripted GUI](https://hoi4.paradoxwikis.com/Scripted_GUI_modding)
- [Technology Modding](https://hoi4.paradoxwikis.com/Technology_modding)
- [Equipment Modding](https://hoi4.paradoxwikis.com/Equipment_modding)
- [MIO Modding](https://hoi4.paradoxwikis.com/Military_industrial_organization_modding)
- [Unit Modding](https://hoi4.paradoxwikis.com/Unit_modding)
- [Faction Modding](https://hoi4.paradoxwikis.com/Faction_modding)

## Millennium Dawn Conventions

Keep `AGENTS.md` and agent prompts to guardrails and task-based reading pointers.
Implementation details belong in the existing reference for that domain. Player-facing
instructions belong in `docs/src/content/pages/` or `tutorials/`; contributor guidance
belongs in `docs/src/content/resources/`. Do not move internal review procedures into
player guides.

Docs hold rules, shapes, and traps. Open backlogs, finding counts, and change history
go in GitHub issues and commit messages, not in a doc. Do not copy inventories the
script files already hold, and do not cite line numbers.

Never commit playtest plans, acceptance or smoke checklists, test run sheets, console
debug recipes, log-code tables, or port status. They go in the PR or issue. Do not write
a design or architecture doc for one system. Its code is the reference. List every
file in `.claude/docs/` in the table below. `python3 .claude/check_skills.py` fails on
one that is missing. If a doc is not worth a row, delete it.

Write the answer or action first where useful. Keep prose terse and tables readable
in plaintext: pad columns using the repo's Prettier settings and keep each whole
padded row within 100 characters. Shorten cells or use a list instead of a wide table.
For website frontmatter, headings, and links, read `docs/CONTRIBUTING.md`.

### Naming Scheme

Most filenames end in one of four suffixes: `-reference` (structure or valid-key lookup), `-rules` (must-follow conventions), `-patterns` (recipe/refactor catalogs), or `-system` (rules and traps for a shared engine system). A few docs use a plain descriptive name when none of those fit.

All files below live in `.claude/docs/`.

| File                             | Contents                                                     |
| -------------------------------- | ------------------------------------------------------------ |
| `agent-conventions.md`           | Agent roles: task reading, boundaries, BLUF handoffs         |
| `ai-equipment-reference.md`      | AI equipment variants: role templates, coverage errors       |
| `ai-strategy-reference.md`       | Unit production: 5 layers, on_action entries, plan files     |
| `bug-patterns.md`                | Known bug patterns: scan signatures, diff-review questions   |
| `content-guidelines.md`          | Review sweeps and links to the team checklist                |
| `counter-terrorism-reference.md` | CT slots, lifecycle, country coverage, cadence, recipients   |
| `decision-reference.md`          | Decision structure, targeted-decision perf, examples         |
| `diplomatic-action-reference.md` | Scripted diplomatic actions: files, ROOT/THIS/PREV scopes    |
| `dynamic-modifier-tooltips.md`   | `adds_` vs `modifies_dynamic_modifier_tt` tooltips           |
| `energy-power-balance.md`        | Power-per-cost + tech S-curves; read before energy edits     |
| `entity-system.md`               | Mesh→entity→animation chain, pdxmesh naming, landmarks       |
| `event-reference.md`             | Event types, TT*IF*\* tooltips, `random_events` dispatch     |
| `faction-rules.md`               | Faction rule types and scopes; handling a lost leader        |
| `focus-tree-reference.md`        | Focus structure, property order, bankruptcy-guard examples   |
| `formable-reference.md`          | Formable paths, AI ratchet, sentinel, cross-guards, traps    |
| `hoi4-data-structures.md`        | Variables, arrays, loops, collections, formatted loc         |
| `idea-reference.md`              | Idea structure: pictures, tiered naming, `name =` gotchas    |
| `known-false-positives.md`       | Intentional bug-lookalikes; review agents must skip them     |
| `loading-screen-system.md`       | Loading rotation vs menu picker, `GFX_<x>_small`, generator  |
| `localisation-rules.md`          | English `.yml` rules: BOM, file naming, key formatting       |
| `map-mode-reference.md`          | Map mode colors and palettes, including colorblind rules     |
| `md-custom-modifiers.md`         | Where custom modifier keys live; faction opinion keys        |
| `meta-effect-patterns.md`        | `meta_effect`/`meta_trigger` dispatch; `[!]` tooltips        |
| `mio-reference.md`               | MIO structure, per-block modifier keys, trait-grid rules     |
| `model-optimization.md`          | Mesh cut tools, weight gates, hidden faces, #7289 lessons    |
| `music-system.md`                | Stations, playlists, chance weights, radio GUI wiring        |
| `namelist-reference.md`          | Division/ship name-list files and mandatory groups           |
| `oob-design-reference.md`        | Land OOB design and stockpiling equipment from removed units |
| `oob-variants-reference.md`      | OOB files, variants, type systems, slot and tech rules       |
| `party-loc-reference.md`         | Party verification and link to the slot and hook guide       |
| `performance-patterns.md`        | Hoisting, dirty counters, clamp-before-divide, early-outs    |
| `refactor-checklist.md`          | Rename/migration sweeps: namespaces, GUI/GFX refs, tags      |
| `scripted-gui-patterns.md`       | `dynamic_lists`, loc dispatchers, dirty-var standard         |
| `scripted-gui-rules.md`          | scripted_gui mechanics: structure, dirty-var perf, AI        |
| `scripting-edge-cases.md`        | Niche pitfalls: temp-var defaults, `^index`, vacant office   |
| `search-filters.md`              | Every `FOCUS_FILTER_*`, Israel subcats, common mistakes      |
| `simplification-patterns.md`     | Lookups→arrays, parameterized loc, shared helpers            |
| `sound-system.md`                | Sound defs, combat sounds, voicelines, compressors           |
| `typo-watchlist.md`              | Recurring localisation typos to check in review              |
| `un-system-reference.md`         | UN votes/elections: invariants, new-resolution recipe        |
| `validation-pipeline.md`         | Pre-commit vs CI rules, config, vanilla data refresh         |
| `validator-check-notes.md`       | Per-validator checks, exemptions, gaps; search by name       |
