# Millennium Dawn Standardization Tools

This directory contains Python scripts for automatically standardizing HOI4 mod files according to Millennium Dawn coding standards.

## Overview

The standardization tools help maintain consistent code formatting and best practices across the mod. They automatically:

- Format code blocks with proper indentation and spacing
- Add required logging where missing
- Remove performance-hurting code patterns
- Enforce Millennium Dawn specific formatting rules

## Available Standardizers

### Focus Trees (`standardize_focus_tree.py`)

Standardizes national focus files according to Millennium Dawn standards.

**Key features:**

- Enforces proper property ordering
- Adds missing logging to completion rewards and effects that run something; an empty or log-only block is removed
- Formats search_filters into single lines
- Ensures ai_will_do is properly formatted

**Usage:**

```bash
python3 standardize_focus_tree.py input.txt -o output.txt --backup --verbose
```

### Focus ID Prefixes (`rename_focus_ids.py`)

Renames country focus IDs and their references without rewriting unrelated focus formatting.
It scans the repository containing the tool by default; use `--root` for another checkout.

**Usage:**

```bash
python3 rename_focus_ids.py \
  --focus-file ../../common/national_focus/05_Australia.txt \
  --localisation-file ../../localisation/english/MD_focus_AST_l_english.yml \
  --tag AST
```

### Events (`standardize_events.py`)

Standardizes event files according to Millennium Dawn standards.

**Key features:**

- Ensures `is_triggered_only = yes` for triggered events
- Adds logging to options only when they have effects
- Maintains proper property ordering
- Removes excessive blank lines

**Usage:**

```bash
python3 standardize_events.py input.txt -o output.txt --backup --verbose
```

### Decisions (`standardize_decisions.py`)

Standardizes decision scripts and category definitions with the same command.
See the [decision layout guide](../../docs/src/content/resources/code-stylization-guide.md#decisions).

**Key features:**

- Keeps category, decision, and property order. Groups consecutive one-line properties, with a blank line between groups and multiline blocks. Category-level block properties and decisions form separate groups.
- Adds a missing log to `complete_effect`, `remove_effect`, `timeout_effect`, and `cancel_effect` when they run an effect. Removes empty and log-only effect blocks.
- Converts root `factor` to `base` in a multiline `ai_will_do` when there is no root `base`. Keeps nested modifier factors.

**Usage:**

```bash
python3 standardize_decisions.py input.txt -o output.txt --backup --verbose
```

The standalone script also accepts `--logs-only`, `--strip-sole-allowed`, and
`--ensure-ai-will-do` for targeted content edits without the layout pass.
`--logs-only` adds missing logs and removes empty or log-only effect blocks.
`--strip-sole-allowed` removes a one-line decision gate only when the category
has the exact same `tag = TAG` or `original_tag = TAG` gate.
`--ensure-ai-will-do` adds `ai_will_do = { base = 10 }` to decisions missing
that block and skips timed missions.

### Ideas (`standardize_ideas.py`)

Standardizes idea files according to Millennium Dawn standards.

**Key features:**

- Removes redundant default properties (`cancel = { always = no }`). Keeps `allowed = { always = no }` (hides a slotted idea from the picker; `add_idea` still applies it)
- Adds logging to on_add/on_remove when they have effects beyond tooltips
- Rewrites a stock on_add/on_remove log to `Idea <id> added` or `Idea <id> removed`, so a copied log names its own idea. A hand-written message is left alone
- Preserves allowed_civil_war for civil war tags
- Maintains proper formatting

**Usage:**

```bash
python3 standardize_ideas.py input.txt -o output.txt --backup --verbose
```

### Idea and Dynamic Modifier Gates

No script sweeps these. `validate_ideas.py` flags `allowed` and `available` blocks on ideas in a slotless category, and equipment bonuses without `instant = yes`. `validate_modifiers.py` flags redundant `enable` gates on dynamic modifiers. Fix new cases by hand.

### AI Path Weights (`apply_ai_path_weights.py`)

Writes the `ai_will_do` path modifiers for a country's AI path game rule (issue #3162) from a
mapping of focus id to ownership group, so the two-line boost/killswitch pair does not have to be
hand-written across ~180 focuses. It rewrites only the blocks it owns.

A modifier is replaced only when it exists to route paths: it names a `<TAG>_*_FOCUS_PATH` flag, a
`<TAG>_ai_*_path` trigger, or is a bare `factor = 0` `is_historical_focus_on` killswitch. Anything
carrying `can_staff_an_*`, `bankruptcy_incoming_collapse` or `ai_is_threatened` is a guard and is
preserved verbatim — `validate_focus_tree.py` scans for those tokens literally and would report a
guard that had been folded into a path trigger as missing.

The emitted pair goes last in the block, because modifiers apply in order and a later `add` would
resurrect a focus the killswitch just zeroed. The run aborts without writing on an unknown or
duplicated focus id, a shared focus file, unbalanced braces, or a rewrite that is not idempotent.

**Usage:**

```bash
python3 apply_ai_path_weights.py --tag DEN --map plan.txt --dry-run
python3 apply_ai_path_weights.py --tag DEN --map -
```

Mapping format (`#` comments allowed):

```
group historical owner=DEN_ai_historical_path not=DEN_ai_not_historical_path
group socialist owner_flag=DEN_SOCIALIST_FOCUS_PATH not=DEN_ai_not_socialist_path
boost 25

DEN_join_the_euro historical
DEN_red_bloc socialist 150
DEN_army_reform -
```

Pair it with `tools/analysis/ai_path_report.py`, which decides which focuses belong to which group
and re-checks the result for killswitch orphans.

### Military Industrial Organizations (`standardize_mio.py`)

Standardizes MIO organization files according to Millennium Dawn standards.

**Key features:**

- Enforces the standard property ordering for MIOs
- Orders core fields as `name`, `allowed`, `icon`, `task_capacity`, `equipment_type`, `research_categories`, `tree_header_text`, `initial_trait`, then `trait`
- Compacts blocks by removing excessive blank lines
- Keeps unrecognized lines in a trailing `other` section

**Usage:**

```bash
python3 standardize_mio.py input.txt -o output.txt --backup --verbose
```

### Technologies (`standardize_technologies.py`)

Reorders every `technology` block in `common/technologies/` into one fixed layout with one blank line between technologies. Text outside the blocks (the `technologies = {` wrapper, `@row` constants, section comments) passes through unchanged.

**Block layout** (one blank line between groups, `ai_will_do` last):

1. Gates: `is_special_project_tech`, `doctrine`, `allow`, `allow_branch`, `dependencies`, `XOR`
2. Effects: every key that is not in the structural set (plain modifiers, `category_*` and sub-unit blocks) in source order, then `modifier`, `custom_modifier_tooltip`, `show_effect_as_desc`
3. Unlocks: `enable_equipments`, `enable_equipment_modules`, `enable_subunits`, `enable_building`, `enable_tactic`, `sub_technologies`, `show_equipment_icon`
4. `on_research_complete_limit`, `on_research_complete`
5. Research: `research_cost`, `start_year`, `xp_research_type`, `xp_boost_cost`, `xp_unlock_cost`, `xp_research_bonus`, `force_use_small_tech_layout`
6. Tree: `path` (repeatable), `folder`, `categories`, `special_project_specialization`
7. AI: `ai_research_weights`, `ai_will_do`

**Rendering:**

- Single-leaf blocks collapse to one line (`ai_will_do = { factor = 1 }`, `allow = { has_doctrine = x }`); other blocks are reindented with their single-leaf children collapsed (`position = { x = @row1 y = @1965 }`)
- Bare token lists are one line for a single token (`enable_equipments = { X }`) and one token per line for two or more
- Comments above a property travel with it; a block holding a `#` comment stays multi-line
- No `ai_will_do` `factor` to `base` rewrite and no log injection into `on_research_complete` (`tools/logging_tool.py tech_add` does that, only into a block that runs something)

**Usage:**

```bash
python3 standardize_technologies.py common/technologies/infantry.txt -o output.txt
```

### History (`standardize_history.py`)

Reorders dated blocks in country history files into fixed groups, then reindents the whole file by brace depth. Content outside dated blocks keeps its order. A file with no dated block is left alone.

**Usage:**

```bash
python3 standardize_history.py "history/countries/CHI - China.txt" -o output.txt
```

### Tabs and Spacing (`standardize.py indent`)

Fixes tabs and spacing in `common/ai_equipment/`, `common/characters/`, `common/scripted_effects/`, and `common/scripted_triggers/`. These paths have no block layout rules, so nothing is reordered, added, or removed.

**Usage:**

```bash
python3 standardize.py indent common/characters/CHI.txt
```

### Localisation (`standardize_localisation.py`)

Reorganizes English localisation files by content category and detects the mod root when possible.

**Usage:**

```bash
python3 standardize_localisation.py input.yml --mod-root /path/to/mod
```

## Unified Interface

For convenience, use the unified `standardize.py` script:

```bash
# Standardize focus trees
python3 standardize.py focus input.txt -o output.txt --backup

# Standardize events
python3 standardize.py event input.txt --verbose

# Standardize decisions
python3 standardize.py decision input.txt

# Standardize ideas
python3 standardize.py idea input.txt -v

# Standardize MIOs
python3 standardize.py mio input.txt

# Standardize technologies
python3 standardize.py technology common/technologies/infantry.txt

# Standardize history files
python3 standardize.py history "history/countries/CHI - China.txt"

# Fix tabs and spacing only
python3 standardize.py indent common/characters/CHI.txt

# Standardize localisation
python3 standardize.py localisation input.yml --mod-root /path/to/mod
```

## Common Options

All standardizers support these command-line options:

- `input_file` - The file to standardize (required)
- `-o, --output` - Output file (default: overwrites input)
- `-b, --backup` - Create backup before modifying (recommended)
- `-v, --verbose` - Verbose output for debugging

Additional options are limited to their relevant subcommands:

- `--check-naming` - Check modifier naming conventions (focus trees only)
- `--mod-root` - Mod root path (localisation files only)

## Code Standards Enforced

### All File Types

Every line written by a standardizer passes through `normalize_spacing`
(`tools/shared_utils.py`), which puts single spaces around `{`, `}` and `=`, so
`NOT = {country_exists = ENG}` comes out as `NOT = { country_exists = ENG }`.
Indentation, `"..."` string interiors and `#` comments are left byte-exact.
`tools/linting/fix_styling.py` uses the same helper.

Focus, event, decision, idea and technology blocks are reindented by brace
depth, one tab per level, so a nested line written at the wrong depth is moved.
Focus, history and `indent` files are reindented between blocks too, so section
comments and top-level properties follow the same rule. `validate_style.py` reports lines off their
brace depth as `indent-depth` errors; `tools/linting/fix_styling.py --fix-indent`
fixes them in any file the check reads.

### Focus Trees

- Use `relative_position_id` for positioning
- Include logging in completion_reward/select_effect/bypass_effect only when the block runs an effect; a log-only block is removed
- Proper property ordering (id, icon, position, cost, prerequisites, etc.)
- ai_will_do always last

### Events

- Use `is_triggered_only = yes` for triggered events
- Log only options that have actual effects
- Proper property ordering
- Remove excessive blank lines

### Decisions

- Log only effect blocks that run something
- Use `fire_only_once` sparingly
- Keep existing property order
- Include `ai_will_do` with `base` at the root

### Ideas

- Keep `allowed = { always = no }` on slotted ideas (hides them from the picker; `add_idea` still applies them)
- Remove `cancel = { always = no }` (redundant default; checked hourly, never true)
- Remove `on_add` / `on_remove` blocks whose only statement is a log
- Include `allowed_civil_war = { always = yes }` for civil war tags
- Log only when on_add/on_remove have actual effects

### Military Industrial Organizations

- Proper property ordering for organization headers
- Place all `tree_header_text` blocks before `initial_trait`
- Place all `trait` blocks after `initial_trait`
- Remove excessive blank lines inside blocks

### Technologies

- Fixed group order: gates, effects, unlocks, on_research_complete, research meta, tree placement, AI
- Any key outside the structural set is an effect and keeps its source order
- `ai_will_do` always last

## Performance Optimizations

The standardizers automatically remove or optimize code patterns that hurt performance:

- **Division operations**: Suggest multiplication instead of division
- **Empty logging**: Remove `log = ""` statements
- **MTTH events**: Warn about open-fire MTTH events
- **Arrays**: Suggest replacing `every_country`/`random_country` with specific arrays

## Architecture

The standardization tools use a modular architecture:

- `common_utils.py` - Shared utilities and base classes
- `BaseStandardizer` - Abstract base class for all standardizers
- Individual standardizer classes inherit from `BaseStandardizer`
- Each standardizer implements specific formatting rules for its file type

## Contributing

When adding new standardizers:

1. Inherit from `BaseStandardizer`
2. Implement `get_block_pattern()`, `extract_properties()`, and `format_block()`
3. Follow the existing code patterns
4. Add appropriate logging and error handling
5. Update this README with usage instructions

## Troubleshooting

### Common Issues

**Import errors**: Make sure you're running from the `tools/standardization/` directory

```bash
cd tools/standardization
python3 standardize.py focus input.txt
```

**File not found**: Verify the input file path is correct

```bash
ls -la input.txt  # Check if file exists
```

**Permission errors**: Ensure you have write permissions for the output directory

```bash
chmod 644 input.txt  # Make sure file is writable
```

### Debug Mode

Use `--verbose` to see detailed processing information:

```bash
python3 standardize.py focus input.txt --verbose
```

This will show:

- Files being processed
- Blocks being reformatted
- Properties being extracted
- Formatting decisions being made

## Integration with Development Workflow

Standardization is manual, static tooling: no standardizer or standardization
check runs in pre-commit or CI. The `md-standardize` auto-fixer hook is
disabled on purpose — it rewrites whole files, so on a repo where most files
predate the current rules it would drag a full reformat into every unrelated
commit — and `tools/validation/validate_standardization.py` is likewise
unwired from both pipelines. Run the standardizers by hand on the files you
are working on, or run the report on your own schedule for a cleanup pass:

```bash
python3 tools/validation/validate_standardization.py --all --no-color
```

Each formatting warning names the command that fixes it:

```
events/Gulf.txt - not standardized - run: python3 tools/standardization/standardize.py event "events/Gulf.txt"
```

Use `--staged` in place of `--all` to check staged paths, and `--kind` to limit
the scan to one standardizer:

```bash
python3 tools/validation/validate_standardization.py --all --kind focus --no-color --strict
```

The report counts unchanged, drifted, and failed files and points to the first
changed line. It detects LF/CRLF and final-newline drift without writing files.
Every proposed rewrite must settle after one pass. Focus rewrites must also
preserve IDs, block kinds, focus order, repeated-property order, and property
contents, including effect order and scopes. Normal property reordering,
logging cleanup, default/no-op removal, duplicate-block merging, and root AI
`factor` to `base` conversion are allowed for focuses. The focus check covers
properties inside focus blocks.

For decisions and category definitions, the check compares the entire file's
script tokens, quoted values, and comments in order, ignoring formatting
whitespace. Before a formatting-only pass, run the read-only check against the
original files. Use `--staged` if those paths already have staged edits, or
`--all --kind decision` for a wider audit:

```bash
python3 tools/validation/validate_standardization.py --staged --kind decision --no-color --strict
```

The validator checks the proposed formatter output. If you already ran the
formatter, review the actual diff against the original too. Preview with
`standardize.py decision <file> --output <scratch-file>` and keep log additions,
effect block removals, and AI weight edits out of formatting-only commits.

Drift is a warning. Failed or unstable rewrites and unexpected focus or decision
changes are errors. `--strict` fails on errors. Localisation is a CLI-only
command and is outside this report's script routes.

### standardize_api.py

`standardize_api.py` is the in-memory entry point both the validator and the
(disabled) `tools/standardize_staged.py` hook drive, so path routing and
standardizer selection live in one place:

- `kind_for_path(path)` — `"focus"`, `"event"`, `"decision"`, `"idea"`, `"mio"`,
  `"technology"`, `"history"`, `"indent"`, or `None` when no standardizer owns the path.
- `standardize_text(kind, text)` — the text the standardizer would write, or
  `None` when the file holds no block of that kind.
- `focus_content_changes(before, after)`: unexpected changes to focus IDs,
  kinds, order, or property contents, excluding the allowed normalizations above.
- `decision_content_change(before, after)`: first source line where the script
  tokens or comments differ, or `None` for a formatting-only diff.

These helpers work on text in memory.

## Related Documentation

- [Code Stylization Guide](../../docs/src/content/resources/code-stylization-guide.md) - Complete coding standards
- [Performance Guidelines](../../docs/src/content/resources/code-stylization-guide.md#performance-tips) - Performance optimization tips
- [Focus Tree Standards](../../docs/src/content/resources/code-stylization-guide.md#focus-trees) - Focus-specific guidelines
