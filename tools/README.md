# Millennium Dawn Tools

Development tools and scripts used by the Millennium Dawn team for quality assurance, asset management, and mod publishing.

## Requirements

Use the latest stable patch of Python 3.14 or 3.15. CI selects the latest 3.14
patch on Linux, macOS, and Windows. Ruff, mypy, pylint, and pyright target 3.14 in
`pyproject.toml`.

Activate your Python environment before running the commands below. If
you upgraded Python, follow the [setup guide](../docs/src/content/resources/developer-setup.md#one-command-setup)
to recreate `.venv`, reinstall the hooks, and clear the pre-commit cache.

Some scripts rely on non-native packages for Python. The dependency lists live
in `pyproject.toml` under `[dependency-groups]`. Install them from the repo root
(pip 25.1+):

```bash
pip install --group runtime   # requests, pillow (for the scripts that need them)
pip install --group dev       # pytest (xdist, cov), coverage, pyyaml, Ruff, Black, Pylint, mypy
```

`python tools/dev_setup.py` installs these for you as part of the dev setup.
`dev` includes a smaller `test` group, which is all the CI test jobs install.

ImageMagick is also required for art conversion and its integration tests. Install
it with your system package manager: `sudo apt-get install imagemagick` on
Debian/Ubuntu, or `brew install imagemagick` on macOS. On Windows, use the
[ImageMagick installer](https://imagemagick.org/script/download.php#windows) and
enable its PATH option. Setup checks for a working `magick` or ImageMagick
`convert`, rejects unrelated programs with those names, and fails if neither is
available. It does not install system packages. After installing, reopen your
terminal and run `python tools/dev_setup.py --check`.

CI runs these Python quality checks on `tools/`. The commit hooks run Ruff, Black,
and pylint on staged files only, plus mypy. The push hook rejects branch tips that
contain pre-cut history and runs the full tools test suite (about a minute) when a
push changes `tools/` or config files. Run `python tools/dev_setup.py` again in
existing clones to install the history guard. `pre-commit install` alone does not
add it.

```bash
python -m pytest -n auto --cov --cov-branch --cov-report= --cov-fail-under=0
python -m coverage report
python tools/run_quality.py ruff check tools
python tools/run_quality.py black --check tools
python tools/run_quality.py pylint tools --reports=no --score=no
mypy
npx jscpd@5 tools --config .jscpd.json   # CI: bun run jscpd
```

Validators, lint scripts, docs checks, `pytest -n auto` and the quality runner
use up to four available CPUs locally. CI uses all available CPUs. Set
`MD_MAX_WORKERS` to a positive integer to override either default, for example
`MD_MAX_WORKERS=8 python -m pytest -n auto`. Git hooks inherit the setting.
On Python 3.15 the quality runner uses one Pylint worker because released `dill`
cannot serialize its worker state on 3.15.
Plain pytest stays serial. An explicit `-n N` selects that many pytest workers.
These are worker counts, not OS limits on CPU usage.

`coverage report` owns the coverage threshold, so the pytest run only collects.
CI measures coverage only on Linux with the `analysis` group installed.
Tests that `importorskip` numpy or scipy (the mesh and model tools in
`tools/assets/`) skip without it, so a local run
hides their coverage. Install `--group analysis` before running the commands
above on a change to those modules.

Black is the canonical formatter. Mypy checks the typed report and validator-core
surfaces declared in `pyproject.toml`; the remaining scripts are migrated in
small, behavior-tested slices rather than hidden behind broad ignores.

## Maintaining Tools

Keep code local and readable. Reuse shared helpers when they fit; do not add a
wrapper or framework for one call site. Runtime dependencies stay within the
`runtime` group in `pyproject.toml`; analysis and development dependencies are separate.
Black formats Python; Ruff checks lint and import order.

### Text Writes

Every text-mode write passes `newline=""` to prevent Windows from turning LF into
CRLF. Use explicit `open`, not `Path.write_text`, per the repository's write policy.
Specify encoding: script `.txt` files use
`encoding="utf-8"`, never `utf-8-sig`; localisation `.yml` needs its BOM.
`tools/tests/text_write_newline_test.py` enforces this and lists the rare intentional
platform-native writes. `.gitattributes` and `.editorconfig` keep the repository on LF.

### Review Checklist

- Preserve public re-exports in `shared_utils.py`, `validator_common.py`, and the other
  hub modules listed in `pyproject.toml`. Check downstream imports before removing an
  apparently unused name. For new explicit re-exports, use `from module import X as X`
  rather than adding a lint suppression.
- Reuse staged-file selection (`MD_STAGED_FILES`) instead of walking the full repository
  or calling `git diff --cached` repeatedly. Check each tool's intended directory set.
- Bound caches, subprocess runtimes, and worker counts. Use the shared CPU-budget
  helpers rather than hard-coded pool sizes; avoid multiprocessing for tiny inputs.
- Report I/O and subprocess failures. Do not silently return an empty result or use
  `errors="ignore"` to discard bad bytes. If replacement decoding is intentional,
  warn about it. Avoid broad exception handlers that hide the cause.
- Check parser edge cases and reported line numbers. Compile reused regexes once.
  Use existing collection, parser, timing, and root-resolution helpers where appropriate.
- Read [Validation Pipeline](../.claude/docs/validation-pipeline.md) before changing
  hook/CI selection or strictness. A new strict check needs an authorized baseline
  audit and triage before rollout.

### Regression Tests

Tests belong under `tools/tests/` and end in `_test.py`; `test_*.py` is not collected.
The suite runs in parallel workers, so a test writes only under `tmp_path`, never
into the real repository tree. Another worker may be scanning that tree.
`tools/tests/conftest.py` sandboxes every run. It drops the `GIT_*` variables a
hook exports, ignores the user's global git config, and points `HOME`, the XDG
folders, and `RUNNER_TEMP` at the session temp folder. Git run in a temp folder
stops there instead of finding an enclosing repository. A tool that installs,
configures, or writes to default paths also gets a module fixture that points
those defaults at `tmp_path`. `dev_setup_test.py` also refuses any command a test
did not stub.
A test that reads live game files goes in `tools/tests/content/`. It checks a rule over
all matching content and never pins a country, ID or count. CI runs that
directory once, in the `Content tests` job, on tools or game content changes. The
tools test jobs skip it and check out only the game paths listed in the
`tools-tests` checkout in `test-suite.yml`, which two live readers need:
`estimate_gdp` loads `common/buildings/00_buildings.txt` and
`common/scripted_effects/00_money_system.txt` at import, and the common-mistakes
lint cases resolve names from `common/decisions`, `common/modifiers`,
`common/opinion_modifiers`, `common/script_enums.txt` and `common/units/equipment`.
Every other test builds its input under
`tmp_path` or skips when the live tree is absent, so a new live reader belongs in
`tools/tests/content/` or needs its path added to that checkout.
Add regression coverage with changed validator, fixer, or report behavior. Run
`python -m pytest` before merging any `tools/` change, and fix failures in the same
change. Never delete, skip, or weaken a test to reach green. A correct behavior change
updates its regression expectations; a broken implementation gets fixed instead.

### Test Structure

One test file per tool module, or one per group of related checks when a module's
tests outgrow a file. `tests/validation/validate_decisions_test.py` is the model.

A test lives in the file of the module it tests. Do not add a `*_coverage_test.py`
that gathers tests for several modules. Import the module under test normally,
never as a second copy through `spec_from_file_location`: a patch on one copy does
not reach the other.

The exception is a contract several modules share. It is one table over those
modules, not a copy in each file. `tests/docs_checks/checker_cli_test.py` is the
model: every docs checker's `main()` hands its arguments to `run()`, prints the
report and exits 0 or 1.

A module that carries its own table of cases, such as `SELF_TEST_CASES` in the
docs checkers, is tested by running that table once. The test file adds only the
cases it leaves out.

A test checks one behavior. A test that asserts many unrelated things in a row is
split into tests or table rows, so a failure names what broke.

A check's cases are rows of one parametrized table: a dict of case name to case, used
for both the values and the ids. A comment above the table names the columns. A new
case is a new row, not a new function.

```python
# check: {case: (decisions, what each finding must match)}
_CHECK_CASES = {
    "validate_missing_log": {
        "logged": ([_flat(_effect(_LOG))], []),
        "unquoted log": ([_flat(_effect(_UNQUOTED))], [_NO_LOG % "complete_effect"]),
    },
}
```

A table holds these rows and no others:

- One row the check flags and one row it passes.
- One row for each code path through the check that no other row runs.
- One row for each rule the check applies that coverage cannot see. To find them,
  name the one-line change to the validator that the row would catch. If no other row
  fails under that change, the row stays. This covers each alternative or literal in a
  regex or tuple, comment, quoted-string and CRLF handling, nesting depth, and
  report-once, per-block and scope-order rules.

The row that pins a rule must be one whose expected result changes when the rule
breaks. A row that expects no finding does not pin a pattern that could just stop
matching.

A row that only repeats another row's rule with different incidental input does not
belong. A named regression is a row like any other.

Beside its tables, a validator's test file has:

- A test proving an opt-in flag turns its check on, through `checks_called_by_run`.
  `all_validators_test.py` already proves a default run calls every other check;
  add a check that a default run skips to its `_NOT_RUN_BY_DEFAULT`.
- One run against a real tree, with no mocked source, for each check that reads its
  data from the mod.
- A severity assertion wherever the severity is a decision: an ERROR that gates CI, or
  a WARNING held back until a backlog clears.

Setup that two files need goes in `tools/shared/suite.py`. `build_validator` and
`run_validator` construct a validator on `tmp_path`. `write_tree` writes a dict of
files. `assert_findings` matches findings one to one: a string is a whole finding, a
tuple is fragments of one. `event_block` and `decision_factory` build one event or one
decision file from its fields. `decisions_results_for`, `call_site_scan`, `yml_scan`
and `variable_scan` run one check or one section of a shared scan. `issue_messages`
and `issue_rows` read a validator's findings. `pooled_and_in_process` runs a
validator with a worker pool and without one. `run_tool_script` runs a tool as its
own process.

A tool with a `main()` is tested in process through `call_main`. At most one
test per tool runs the script itself, through `run_tool_script`. Keep one where it
exists: only a script run catches an import that works only under pytest's path. Do
not add more, and do not repeat an in-process case as a subprocess.

A rule that depends on an external binary, such as ImageMagick, is tested on a stub
of that binary, so it runs on every machine. At most a couple of tests drive the real
binary, and they skip where it is missing. `tests/assets/md_art_convert_test.py` is
the model.

A scanner with a slow reference loop beside it, such as a brace walk, is checked
against that loop with a Hypothesis property, not a `random.Random` loop.
`script_text(pieces)` in `tools/shared/suite.py` draws text from characters or
snippets; hand-picked inputs go on as `@example`. CI runs a fixed example set
(`CI=true` replays it locally), so a red run reproduces.

Removing a test as cleanup is its own change. The test must be dead or fail the row
rules above, and the missed-line and partial-branch totals from `coverage json` must
not rise. Run the suite with `--cov-context=test` to see which rows share a path.
Shared paths only pick candidates: equal coverage does not show that two rows check
the same rule.

To check a row against the rule it pins, use a throwaway checkout and the
same Python 3.14 environment and `pyproject.toml` dependency groups as the
tools suite. First verify the relevant test file passes without changes:

```bash
python tools/run_suite.py tools/tests/validation/validate_mios_test.py -o addopts= -q
```

Make one deliberate change to the rule and rerun the file. The row should
now **fail** (kill the mutant). Keep the mutation in place, remove only
the row under review, and rerun the same file. If it now passes (the
mutant survives), that row uniquely catches this particular mutation in
the file. If it still fails, inspect the other failure before deciding
the row is redundant. Discard the mutation and row removal afterward.

Automated mutmut results can supplement this check. Do not run its
pytest runner from a bare `uvx` environment: that environment does not
inherit the tools suite's dependencies. mutmut 3's package-import setup
also does not match the suite's flat imports.

## Quick Start

Use `run.py` to run any tool by short name — no need to remember subdirectory paths:

```bash
python tools/run.py --list                              # see all available tools
python tools/run.py estimate_gdp USA --all              # run a tool by name
python tools/run.py find_idea common/ideas/99_GRE_ideas.txt    # partial names work too
python tools/run.py publish_workshop release --version 1.12.3  # pass args through
python tools/run.py gfx_entry_generator                   # works on any platform
python tools/balance/mio_report.py REPORT_ALL             # export an Excel MIO balance report
python tools/balance/mio_report.py <equipment_archetype>  # rank MIOs for a specific archetype
```

### Clean up the changelog

```bash
python tools/merge_changelog.py --fix                 # clean and sort the current version
python tools/merge_changelog.py --preview             # report duplicates and merge candidates
python tools/merge_changelog.py --beta                # fix, then update the beta changelog page
python tools/merge_changelog.py --release "The Name"  # fix, then write the release page
```

`--fix` touches only the current version. Older versions stay as they are.
Resolve conflict markers first.

- Each entry starts with one space, a dash, and a space. Repeated spaces become
  one, and `[A][B]` or `[A/B]` tags become `[A]/[B]`. An entry that ends in a
  word gets a period. Endings like `)`, `:`, or a backtick are left alone.
  Category headings start at column 0.
- An entry that repeats one in the same category word for word is removed, with
  a warning. An exact repeat in another category is kept and reported, so you
  can pick the right category.
- Entries are sorted within each category. Untagged entries come first, followed
  by the first country tag. Equal tags keep their order. Blank lines between
  entries are dropped and repeated blank lines become one.

The Git merge driver applies only the ordering after a successful merge. The
changelog lint warns, without failing, about exact repeats and about entries
`--fix` would tidy.

`--preview` writes nothing. It reports exact repeats, entries that differ only
by tag, near-identical entries, and wording shared by three or more entries in
one category. Each candidate lists the tags and issue numbers a merged entry
must keep. Edit the changelog by hand for the ones worth merging.

`--beta` replaces the version sections of
`docs/src/content/misc/beta-changelogs.md` with the current version and keeps
its frontmatter and intro. `--release NAME` writes the current version to
`docs/src/content/changelogSections/vX-Y-name.md` with the next `order`. Running
it again rewrites the version sections and keeps the page's frontmatter.

#### Fix a changelog conflict

GitHub shows a conflict when main and your branch both changed `Changelog.txt`.
Nothing fixes it for you. Merge main on your machine, where Git keeps the entries
from both sides, then clean up and push:

```bash
git fetch origin
git merge origin/main
python tools/merge_changelog.py --fix
git commit -m "Sort the changelog" Changelog.txt
```

`pre-commit run fix-changelog --hook-stage manual` runs the same `--fix`. It says
"Failed" when it changed the file, so commit the result.

If both sides edited the same entry, you get both versions. Delete the old one.
`--preview` lists near-identical entries.

To merge such edits into one entry, opt in to the merge driver once per clone:

```bash
git config merge.changelog.driver "python3 tools/_python_version.py tools/merge_changelog.py %O %A %B"
echo "Changelog.txt merge=changelog" >> .git/info/attributes
```

The driver keeps your new entry in the category you put it under. If main started a
new version, the entry moves to the same category there. When it cannot merge an
entry, Git reports a conflict and the file holds only your side. Add main's entries
by hand.

### Validation timing baselines

Save the Actions data without timing instrumentation:

```bash
gh run view RUN_ID --attempt ATTEMPT --json databaseId,attempt,headSha,displayTitle,status,conclusion,createdAt,startedAt,updatedAt,jobs > timing-RUN_ID-ATTEMPT.json
```

Add a `metadata` object to each export. Its required fields are `workload`,
`runner`, `tool`, `python`, `dependencies`, `cache` (`cold` or `warm`),
`worker_budget`, and `baseSha`. For example, this is user-supplied metadata,
not independently verified by the report:

```json
{
  "metadata": {
    "workload": "tools-tests",
    "runner": "ubuntu-24.04",
    "tool": "6bf489e",
    "python": "3.12.0",
    "dependencies": { "pytest": "9.1.0", "ruff": "0.15.17" },
    "cache": "cold",
    "worker_budget": 4,
    "baseSha": "4bce0fe"
  }
}
```

Run the same workload at least three times for cold-cache and three times for
warm-cache samples, keeping those fields identical within each set. Missing
memory or cache-hit counters are unknown, not zero. Fewer than three matching
samples is not an accepted baseline and does not support a speed claim. Then
run:

```bash
python tools/run.py validation_timing_report timing-*.json
```

The report lists each real Actions job and step, overall run span, and summed
job time. It ignores synthetic Checks API jobs that have no `steps`, excludes
incomplete or unsuccessful runs from summaries, and keeps revisions, cache
modes, and job/step outcomes separate. Existing section timers and CI artifact
logs are the timing mechanism. Do not instrument subprocess elapsed time with
parent wait timestamps. `databaseId` plus positive integer `attempt` identifies
an export, so duplicate files are ignored while distinct reruns are retained.
Run history alone is not a controlled baseline and does not establish a
performance gain. No workflow scheduling, worker count, checkout scope, or cache
portability changes are part of this report.

Observed run `34426341721` is illustrative only: head
`3a6f37f9c5677f0276fc1ff8f57802b294b5362a`, base
`4bce0fe79f9dd293a40a7200c99c63e5a58bb111`, Linux job 422s, worktree 131s,
coverage 95s, integration 64s, prepare 119s, core batch 283s, targeted-a 143s,
and targeted-b 115s. It is not a comparable baseline for this worktree.

## Directory Structure

```text
tools/
├── analysis/          Analysis, reference finders, metrics
├── assets/            DDS conversion, GFX generation, texture tools
├── balance/           Balance reporting and spreadsheet analysis
├── generators/        Content generators (tribute ideas, focus names)
├── linting/           Style checkers, formatters, encoding validators
├── publishing/        Steam Workshop publishing
├── report_lib/        PR validation report renderer + GitHub Checks API client
├── shared/            Test harness helpers and repo-anchored paths
├── standardization/   Script and localisation formatters
├── tests/             All Python tests for tools/ (root scripts plus domain subdirs)
├── types/             Type definitions
├── validation/        Content validators (events, decisions, variables, etc.)
├── shared_utils.py    Shared utilities (Colors, FileOpener, path helpers, arg parsers)
├── loc.py             Localisation utilities
├── logging_tool.py    Logging utility
├── precommit_validate.py Pre-commit hook: runs the commit-stage validators in parallel
├── run_quality.py     Runs Ruff, Black or pylint with the shared worker budget
├── standardize_staged.py Pre-commit hook: routes staged files to standardizers
├── generate_validation_report.py CI: generates PR validation reports
├── validate_tools.py  CI: validates Python scripts in tools/
├── COMMENT_STYLE.md   Comment style for Python tooling (why, not what)
└── README.md
```

### Architecture quick-reference

- **Writing a new validator?** Subclass `BaseValidator` from `tools/validation/validator_common.py`. Prefer `add_error(category, msg, file, line)` for structured issues; `_report(list_of_strings, ...)` still works and now auto-parses common `path:line - msg` formats into file+line for the PR comment's inline annotations.
- **Writing a new linter or fixer?** Import helpers from `tools/shared_utils.py`. Skip `validator_common` — linters don't emit the structured issue stream validators produce.
- **Reading validator output?** Import from `tools/report_lib`. It parses the JSON sidecars each validator writes and renders the PR comment + GitHub Check Runs.
- **Writing comments?** See [COMMENT_STYLE.md](COMMENT_STYLE.md). Default to none; add one when the _why_ is non-obvious.

### Writing a new validator

1. Create `tools/validation/validate_<topic>.py`.
2. Subclass `BaseValidator` from `validator_common`. Implement `run_validations(self, files: List[str]) -> None`.
3. Use `self.add_error(category, message, file, line)` for structured issues. The PR report renderer picks these up for inline annotations.
4. Use `DEFAULT_EXTRA_SKIP_PATTERNS` from `validator_common` for `EXTRA_SKIP_PATTERNS` (extend with domain-specific patterns if needed).
5. Wire into CI: add a `ValidatorSpec` for it in `tools/validation/validator_batches.py` (batch, changed-file groups, `--strict`). This is the gate for most validators — they run CI-only.
6. Decide if it should also run on `git commit`. Heavy cross-reference validators stay CI-only. A fast validator can join the commit-stage set: add it to the `_REGISTRY` in `tools/precommit_validate.py` (with its path rules and `--strict` flag) and pin its selection in `tools/tests/precommit_validate_test.py`. The `config_drift_test` enforces that every validator runs on pre-commit or CI.
7. Add tests in `tools/tests/validation/`.

```python
#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import disk_cache
from validator_common import (
    BaseValidator,
    Colors,
    DEFAULT_EXTRA_SKIP_PATTERNS,
    Severity,
    run_validator_main,
    should_skip_file,
)

EXTRA_SKIP_PATTERNS = DEFAULT_EXTRA_SKIP_PATTERNS


class MyValidator(BaseValidator):
    def run_validations(self, files):
        for path in files:
            if should_skip_file(path, EXTRA_SKIP_PATTERNS):
                continue
            content = disk_cache.per_file_cached_by_content(
                self.mod_path, "my_ns", path, Path(path).read_text(encoding="utf-8"),
                lambda: self._validate_file(path),
            )
            # results already stored via add_error inside _validate_file

    def _validate_file(self, path):
        # ... validation logic ...
        self.add_error("my_category", "Something is wrong", path, line=42)


if __name__ == "__main__":
    run_validator_main(MyValidator, "My custom validation")
```

### Common imports from `shared_utils`

| Symbol                                                | Use                                                                                           |
| ----------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| `Colors`                                              | ANSI color constants (`GREEN`, `RED`, `YELLOW`, etc.)                                         |
| `DEFAULT_EXTRA_SKIP_PATTERNS`                         | `["FR_loc"]` — base skip patterns for validators                                              |
| `clean_filepath(path)`                                | Trim absolute path to start from `common/`, `events/`, etc.                                   |
| `should_skip_file(path, extra)`                       | Check if a file matches skip patterns                                                         |
| `strip_comments(text)`                                | Remove `#`-comments from HOI4 script text                                                     |
| `FileOpener`                                          | LRU-cached file reader (8192 entries)                                                         |
| `add_standard_file_arguments(parser, input_help=...)` | Add shared `input_file`, `--output`, `--backup`, and `--verbose` arguments                    |
| `create_validation_parser(desc)`                      | Argparse factory for validators (`--path`, `--strict`, `--staged`, `--no-cache`, `--workers`) |
| `create_linting_parser(desc)`                         | Argparse factory for linting scripts (`--mode`, `--files`, `--workers`)                       |
| `run_validator_main(cls, desc)`                       | Entry point for validators, parses args, creates instance, runs, exits                        |
| `get_root_dir()`                                      | Checkout root that holds `tools/`, anchored on `shared_utils.py` rather than the command      |
| `find_mod_root(start, markers)`                       | Nearest of `start` and its parents holding every marker directory, or `None`                  |
| `list_files(directory, patterns, recursive)`          | Sorted files whose names match a pattern; a missing directory gives `[]`                      |

## Scripts by Category

### Linting (`linting/`)

Style checkers, formatters, and encoding validators. These are used in pre-commit hooks and CI.

| Script                                | Description                                                                                                                                                                                                                                                                                   |
| ------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **check_common_mistakes.py**          | Detects common scripting mistakes: bad value ranges, `allowed`/`cancel` no-ops, `ai_will_do factor` vs `base`, division instead of multiplication, stat comparisons with the wrong trigger name (`stability >` vs `has_stability >`), malformed leader rotations in `*_political_leaders.txt` |
| **fix_styling.py**                    | Comprehensive auto-fixer for style issues (tabs, spacing, braces, whitespace)                                                                                                                                                                                                                 |
| **fix_line_endings.py**               | Converts CRLF to LF line endings                                                                                                                                                                                                                                                              |
| **fix_loc_yaml.py**                   | Fixes localisation YAML issues (quotes, tabs, colons, version keys)                                                                                                                                                                                                                           |
| **validate_localization_encoding.py** | Validates and fixes UTF-8 BOM encoding for localisation files                                                                                                                                                                                                                                 |
| **validate_mod_encoding.py**          | Checks UTF-8 encoding for `.mod` files                                                                                                                                                                                                                                                        |

### Validation (`validation/`)

Content validators run in CI via matrix strategy. See `validation/README.md` for the full list and check details.

`validate_common_mistakes.py` owns the fast scripting checks formerly run as a
separate lint hook. The linting module remains its implementation library and
direct compatibility entry point.

### Standardization (`standardization/`)

Format focus trees, events, decisions and categories, ideas, MIOs, technologies,
history, and English localisation. The `indent` command fixes tabs and spacing on
script paths without block layout rules. See the [standardization guide](standardization/README.md) for commands and review steps.

### Assets (`assets/`)

DDS conversion, GFX entry generation, texture and flag tools.

| Script                         | Description                                                                       |
| ------------------------------ | --------------------------------------------------------------------------------- |
| **audit_models.py**            | Read-only report of broken mesh data, triangle budgets and model texture formats  |
| **batchdds-2.py**              | Self-contained Python DDS converter (DXT1/DXT5, no external dependencies)         |
| **convert_to_legacy_dds.py**   | Converts DX10/sRGB DDS files to legacy ARGB8888 for HOI4 compatibility            |
| **dds_mipmaps.py**             | Reports, adds or drops DDS mipmaps by folder rule; tints levels for game checks   |
| **dds_standardize.py**         | Rewrites DDS files in their folder's art-standard format, with a quality gate     |
| **duplicate_icon.py**          | Detects duplicate icon files in a focus tree file                                 |
| **find_duplicate_textures.py** | Finds duplicate texture files in the mod                                          |
| **flag-reference-checker.py**  | Validates flag references across the mod                                          |
| **gfx_entry_generator_gui.py** | GFX sprite entry generator with GUI, calls into the root `gfx_entry_generator.py` |
| **mesh_cap.py**                | Hard triangle cap behind `optimize_mesh.py --max-triangles`, part by part         |
| **mesh_interiors.py**          | Removes faces no camera reaches, treating back faces as not drawn                 |
| **mesh_pose.py**               | Advisory animated seam and coverage checks for `optimise_models.py pose`          |
| **mesh_review.py**             | Review gate: topology, UVs, render metrics, per-instance weight and integrity     |
| **model_standards.py**         | Triangle targets, error limits and texture rules shared by the model tools        |
| **optimise_models.py**         | Batch cut with Blender renders and a review gate; `check` compares any two meshes |
| **optimize_mesh.py**           | Repairs and simplifies the mesh files you name, guarding thin parts               |
| **pdx_mesh.py**                | Reader and writer for Paradox binary `.mesh` files                                |
| **resize_decision_icons.py**   | Resizes wrong-slot decision icon art in place or as a sibling sprite              |
| **state_gfx.py**               | Extracts province colors from state files and renders them on the map             |

See the [model review CLI guide](assets/model-review.md) for binding manifests, pose coverage,
protected detail, exported mesh and DDS comparisons, and the apply preflight.

The model tools read their limits from `model_standards.py`, which mirrors the
[3D Model Performance Guidelines](../docs/src/content/resources/3d-model-performance-guidelines.md).
`audit_models.py` only reports. `optimize_mesh.py` takes mesh files, never folders, and
prints what would change unless you pass `--write`. Do not run it over the whole model
tree: check each changed model in game before committing it. Both need the `analysis`
group; simplification also needs the `mesh` group. `mesh_interiors.py` follows the same
rules and needs the `mesh` group for its ray casts.

`optimize_mesh.py --max-triangles N` goes further for models the guarded pass leaves over
N. It cuts every connected part in proportion and may merge across hard edges and texture
seams, so boxy models lose detail and textures can stretch. Use it one model at a time.

`dds_mipmaps.py` follows the folder rule in `model_standards.py`: textures drawn on the
3D map need mipmaps, GUI art should have none, and terrain, fonts and map arrows are
left alone. `--fix` adds or drops the chain and never re-encodes the full-size image.
`--tint` writes a debug copy with coloured levels, to see in game which level is drawn.

`dds_standardize.py` applies the per-folder formats in `model_standards.py`, taken from the
Art Standards. It replaces what the game's loader was not written for (DX10 headers, 16-
and 24-bit texels, PNG or JPEG data under a `.dds` name), compresses the folders the
standards list as compressed, and compresses other GUI art only when it passes the quality
gate. Tech, focus and idea icons are never compressed. The texture of a sprite with
`transparencecheck = yes` is never compressed either, and a DXT1 or DXT5 one is rewritten
as A8R8G8B8, because the game logs "forbidden compression" for those. Mipmaps then follow the
`dds_mipmaps.py` rule. It only prints unless you pass `--fix --write`. `--max-size N` also
halves model textures until their longer side fits.

```bash
python tools/assets/audit_models.py gfx/models/units/tanks/SOV
python tools/assets/optimize_mesh.py gfx/models/units/tanks/SOV/T72A.mesh
python tools/assets/optimize_mesh.py --write gfx/models/units/tanks/SOV/T72A.mesh
python tools/assets/dds_mipmaps.py gfx/models/units/tanks
python tools/assets/dds_mipmaps.py --fix --write gfx/models/units/tanks
python tools/assets/dds_mipmaps.py --tint in.dds out.dds
python tools/assets/dds_standardize.py gfx/interface/technologies
python tools/assets/dds_standardize.py --fix --write gfx/interface/technologies
```

### Analysis (`analysis/`)

Metrics, reference analysis, and review tools.

| Script                              | Description                                                                                                                                                                                                     |
| ----------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **ai_path_report.py**               | Reports one country's AI path rule, flag wiring, focus ownership, killswitch orphans, and the burdens/mechanics the AI must be able to resolve (issue #3162)                                                    |
| **benchmark_report.py**             | Reports headless runs from game.log and error.log: run comparisons, odd-run votes, country series, spreads, wars, decision and option counts, law churn, error shapes                                           |
| **calculate_days.py**               | Calculates days from January 1st for the HOI4 date system                                                                                                                                                       |
| **content_coverage.py**             | Reports how much of one tag's focuses, decisions, and events fired in a headless run's game.log, and what never did                                                                                             |
| **estimate_gdp.py**                 | Estimates starting GDP for country tags, reading every GDP factor from the `@gdp_*` constants in `00_money_system.txt`                                                                                          |
| **event_load.py**                   | Reports how many events the yearly pulse schedules for one country and when, flagging years where several land in the same window                                                                               |
| **focus_pacing.py**                 | Reports focus completion gaps from a headless run's game.log and focus state from its text saves, flagging gaps longer than `--gap-days` except after an exhausted tree                                         |
| **focus_reward_audit.py**           | Reports what one tag's focus rewards grant per focus and per branch: buildings, money, spirits, modifier variables, fork ranges, and spirit stacking                                                            |
| **headless_batch_report.py**        | Runs the script test, focus pacing, mechanic usage, and new-error reports over a batch of saved headless runs and gives one verdict                                                                             |
| **headless_run.py**                 | Turns benchmark logging on without -debug, adds test wars, logs a country with `probe`, and saves a run's logs, newest save, test report, crashes and commit, using untracked on_actions files                  |
| **hoi4_probes/**                    | Script probes that log a country's stats or per-state infrastructure room in a headless run; `headless_run.py probe add TAG` installs them                                                                      |
| **inspect_save.py**                 | Reports countries in a text save: economy, spending laws, resources, divisions and fielded against needed equipment, production, construction, market, buildings                                                |
| **validation_timing_report.py**     | Summarizes saved GitHub Actions validation job and step timings, grouped by compatible revision and environment                                                                                                 |
| **find_idea_references.py**         | Finds which ideas from a file are referenced elsewhere in the codebase                                                                                                                                          |
| **find_scripted_loc_references.py** | Checks whether scripted localisation names are actually referenced                                                                                                                                              |
| **pre_place_power_plants.py**       | Bakes fossil_powerplant + composite_plant counts into `history/states/` to skip startup loops. Re-run after edits to the energy formula or country/state setup.                                                 |
| **report_mechanic_usage.py**        | Counts state-owning countries that carry each configured variable, flag, idea, or text signal across a series of text saves, with value checks and global flags; `mechanic_usage_spec.json` is the shipped spec |
| **review_branch.py**                | Generates a diff summary of the current branch vs main                                                                                                                                                          |
| **save_integrity.py**               | Checks chronological text saves for balanced braces, unterminated strings, country block counts, and size change between saves                                                                                  |
| **script_test_report.py**           | Summarizes HOI4 script test reports from logs/tests: per-test fail rate against its acceptable rate, failure dates and logger values, and didn't-run counts                                                     |
| **search_add_ideas.py**             | Searches for `add_ideas` / `add_timed_idea` usage across the codebase                                                                                                                                           |

`content_coverage.py --tag TAG --log game.log` answers how much of a country's
scripted content a headless run reached. Per kind (focuses, decisions, events) it
prints fired over defined with a percent, the fired ids by first date and count
(event options are grouped under their event), the never-fired ids, and ids that
fired but were not in the mod scan, which marks a gap in the scan. `--json` gives
the same data for machines. Focuses and decisions are matched by their `TAG_`
prefix. Events are matched by namespace: a namespace belongs to the tag that its
events' top-level `original_tag` triggers name most often, and `--namespace NS`
(repeatable) replaces that rule when it misses one, such as a news namespace with
no tag trigger. Only focus logs carry the tag; the rest name countries, so lines are matched by id,
not by who fired them. Events and options with no `log` line never reach the log
and read as never fired.

To check focus pacing, use a benchmark log and text saves from the same run. Pass
`--save` once per snapshot, oldest first. Use `--mod-root` if the run used a different
checkout so the report reads the right tree and joint focus definitions.

```bash
python tools/analysis/focus_pacing.py --log game.log --save midgame.hoi4 --save final.hoi4 --gap-days 90 --max-gaps 0
```

- `gaps` measures days between a tag's own logged completions, bounded by its first and
  last monthly benchmark. Only gaps **longer** than `--gap-days` count. The last gap is
  exempt if an in-window save at or after the last completion shows no focus left after
  prerequisites and mutual exclusions. The report does not evaluate `available` or `allow_branch`.
- Joint rewards log for every recipient. In a text save, `completed={ TAG focus_id }`
  names the originator. When a newly recorded pair matches one log date for that recipient,
  only the originator gets a `completions` entry. Other recipients appear under
  `joint_participation`; the focus is complete in their trees but does not reset their clocks.
  Without a matching save, or with two possible log dates, the row stays `unattributed`.
- `idle_at_end` reads the last supplied save (`final_save_date`), not the last log line.
  A later save can show a state-owning country is idle without extending or excusing its
  benchmark gap. `false` means an active or paused focus; `null` means no usable end
  observation. Two idle snapshots do not prove the country was idle between them.

The report writes JSON to stdout. Exit `0` means pass, `1` means the number of gaps
exceeds `--max-gaps` even after allowing for unattributed rows, and `2` means incomplete
evidence or invalid input. Older display-name logs are not mapped to tags.

`focus_reward_audit.py --tag TAG` reports what a tag's focus rewards grant. Per
focus it totals buildings by type (direct adds plus the standard effects of
`00_scripted_effects.txt`, read at run time with their prices), constant treasury
changes, political power, stability, war support, spirits (permanent, timed,
swapped), dynamic modifier variable adds, and days (`cost` times 7). Focuses group
into branches by root ancestor. `mutually_exclusive` forks are never summed: a branch
total is a min..max range over the valid paths, and `--forks` lists what each
alternative leads to. Stacking flags a factor-style modifier key (`_factor`,
`_multiplier`, `_modifier`) whose permanent spirits and variable adds pass
`--stack-limit` (default 0.20) on the best path. Two `available` gates also split a
branch the same way: a path flag (a flag that a focus on an exclusive arm sets and
another focus tests) and each `has_country_leader` name a branch needs. A stacking
row names its choice, and `--paths` lists the choices. A flag that no focus sets but
the options of one event do (an election result, for example) is a choice too: each
option is totaled on its own, even when two options share a name. Preview effects do
not set flags. A flag with a conditional setter, one set by a second event, or one
set in `immediate` is not read as a choice, so those paths can still be summed. The
same is true for flags also set by a decision, `on_action`, or scripted effect.
The audit stops if a branch exceeds 4096 combinations of event options and leaders.
Outliers rank buildings, money gained, and PP per day of focus time (`--top` rows),
and list spirits with more than five modifiers. `--focuses` lists every focus, `--file PATH` reads a named focus
file, and `--json` gives the same data for machines. Formulas, `if`, `random` and
`random_list` rewards, and effects the tool does not expand are not totaled as
constants. A loop (`every_*`, `for_each_loop`, `for_each_scope_loop`,
`while_loop_effect`) counts its effects once and is flagged as unquantified. The
module docstring lists what it misses.

`script_test_report.py` summarizes the script test reports that HOI4 writes to
`logs/tests/tests_<timestamp>.log` in the user folder, one per game launch. A path is a
report file or a directory of `tests_*.log` files. With no path it reads the user folder.
A directory reads only the newest report, `--last N` reads the newest N, and files named
one by one are all read.

```bash
python tools/analysis/script_test_report.py
python tools/analysis/script_test_report.py --last 3 --json
python tools/analysis/script_test_report.py tests_2026_11_28_21_55_34.log
```

Per test it prints the OK and FAIL counts, the fail rate, the `acceptable_fail_rate` from
the last CONFIG line (default 0), the bundle, the failure dates, and any logger values.
Tests over their acceptable rate come first, then other failures, then passes. Tests that
never resolved are only counted per bundle in the footer. `--json` gives the same data.
Exit code 1 means a test's fail rate is above its acceptable rate. Exit code 0 means none
is. Exit code 2 means a usage error, an unreadable file, or no reports found.

Reports land in `logs/tests/` of the user folder the game ran with. A headless launcher
that gives the game a temporary profile must copy that folder out, or the report is lost.
hlab is one such launcher, a personal HOI4 headless client suite; ask Bird for it. Its
`--game-rule`, `--startup-effect`, `--log-effect`, and `matrix` runs use a temporary
profile and keep no test report.

`headless_batch_report.py` checks a batch of finished runs, such as a weekly set of
three. It does not start the game. Save each run with `headless_run.py save`, then run it
from the checkout that was played:

```bash
python tools/analysis/headless_batch_report.py run1 run2 run3 --baseline accepted/error.log --max-gaps 5 --out batch-report
```

Each report is saved under `--out`. Exit `1` means a check failed, `2` means none failed
but one was inconclusive, and `0` means all passed.

- Play every run past the latest `last_date` in `tests/`. A test with its own
  `acceptable_fail_rate` that has not resolved in every run is inconclusive.
- Do not add dated-save test bundles to these runs. Their tests fail on purpose, so the
  script test check fails too.
- `--baseline` is the `error.log` of a run you accept. Some engine assertions appear in
  one run and not the next, so join the logs of several accepted runs into one file.
- Take `--max-gaps` from the accepted run's `gap_count` in `focus_pacing.py --gap-days 180`.
- Mechanic usage has no threshold. It is there to read and only fails on a save it cannot
  parse.

### Generators (`generators/`)

Content generation tools.

| Script                          | Description                                                                                                                                                                                                                                         |
| ------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **add_international_system.py** | Adds a tab to the International Systems screen: strip layout, open/close wiring, title and stub files. `--icon` takes a premade icon (`--list-icons`) or a transparent image and converts it to the tab style; `--preview` draws the strip to a PNG |
| **generate_tribute_ideas.py**   | Generates tribute idea definitions and localisation for all countries                                                                                                                                                                               |

Premade tab icons reuse existing mod art, including icons already used elsewhere in the UI. Custom images must have a transparent background; opaque logos and unreadable image files are rejected before any files are written.

### Publishing (`publishing/`)

| Script                  | Description                                                      |
| ----------------------- | ---------------------------------------------------------------- |
| **publish_workshop.py** | Publishes the mod to the Steam Workshop (release, beta, or test) |

See the [Workshop Publishing Guide](#workshop-publishing-guide) below for full usage details.

### Report Library (`report_lib/`)

Internal package used by `generate_validation_report.py` to render PR report artifacts. Its inputs are the JSON sidecars produced by each validator plus the `suite-run.json` artifacts the tools-tests jobs upload.

`publish_validation_report.py` runs in a separate trusted workflow to synchronize the PR comment. Validation runs, including forks, have read-only repository permissions. The publisher verifies the artifact's run and PR before writing; it never executes artifact content. Checks API support remains available through the CLI but is not used by CI.

| Module            | Responsibility                                                                                 |
| ----------------- | ---------------------------------------------------------------------------------------------- |
| **models.py**     | `Issue`, `ValidatorRun`, `ReportContext` dataclasses                                           |
| **loader.py**     | Reads `.json` sidecars and `suite-run.json`; falls back to parsing `.log` text when missing    |
| **dedupe.py**     | Collapses cross-validator duplicates, preserving first-seen order                              |
| **markdown.py**   | Renders the report Markdown: verdict banner, Tools/Mod test sections, issues-by-file, raw logs |
| **truncation.py** | Drops heavy sections when the body exceeds 60 KB, keeping the summary                          |
| **comment.py**    | Find-by-marker + PATCH/POST logic for the bot-authored PR comment                              |
| **checks_api.py** | One Check Run per CI job with up to 50 annotations per request                                 |

Tests live in `tests/report_lib/` and run on every PR via the `test-suite.yml` workflow.

### Tests (`tests/`)

| Script                             | Description                                                       |
| ---------------------------------- | ----------------------------------------------------------------- |
| **staged_validators_test.py**      | Tests staged validators using synthetic temporary files           |
| **staged_validators_real_test.py** | Tests staged validators against real mod files with known issues  |
| **shared/staged_harness_test.py**  | Checks that both harnesses fail on a crash, timeout, or no result |

Tests for individual validators live in `tests/validation/`:

| Script                               | Description                                                                                                              |
| ------------------------------------ | ------------------------------------------------------------------------------------------------------------------------ |
| **all_validators_test.py**           | Suite-wide smoke test: every `validate_*.py` must expose a `BaseValidator` subclass and run cleanly on an empty mod tree |
| **validate_simplifications_test.py** | Unit tests for the scope-merge and two-bucket `random_list` detectors, including suppression edge cases                  |

### Root-Level Scripts

Hook entry points, CI tools, shared libraries, and other scripts that stay at the `tools/` root.

| Script                            | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **precommit_validate.py**         | Pre-commit hook (`md-validate-content`): runs the commit-stage validators in parallel, sharing one staged-file list                                                                                                                                                                                                                                                                                                                                          |
| **standardize_staged.py**         | Pre-commit hook: routes staged files to the correct standardizer                                                                                                                                                                                                                                                                                                                                                                                             |
| **generate_validation_report.py** | CI: renders the PR report and comment payload for the trusted publisher                                                                                                                                                                                                                                                                                                                                                                                      |
| **publish_validation_report.py**  | CI: trusted publisher that synchronizes the PR report comment                                                                                                                                                                                                                                                                                                                                                                                                |
| **merge_changelog.py**            | Manual: `--fix`, `--preview`, `--beta`, and `--release` clean the changelog and write its docs pages. Opt-in: git merge driver that merges `Changelog.txt` entries without duplicating edited lines                                                                                                                                                                                                                                                          |
| **validate_tools.py**             | CI: validates Python scripts in the tools directory                                                                                                                                                                                                                                                                                                                                                                                                          |
| **gfx_entry_generator.py**        | GFX sprite entry generator (cross-platform, merges into existing `.gfx` files)                                                                                                                                                                                                                                                                                                                                                                               |
| **shared_utils.py**               | Shared utilities: `Colors` class, `FileOpener` (LRU cache), `clean_filepath()`, `should_skip_file()`, `DEFAULT_EXTRA_SKIP_PATTERNS`, argparse helpers (`add_standard_file_arguments`, `create_validation_parser`, `create_linting_parser`), the `run_validator_main` entry point, `find_hoi4_install()` (`$HOI4_PATH`, then Steam's `libraryfolders.vdf`, the VS Code HOI4 extension `installPath` settings, then fixed paths), `extract_block_from_text()`. |
| **loc.py**                        | Localisation utilities                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| **logging_tool.py**               | Logging utility                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| **cleanup_or.py**                 | Library for `linting/check_common_mistakes.py`: finds redundant `AND`/single-condition `OR` blocks                                                                                                                                                                                                                                                                                                                                                           |
| **assign_mio_icons.py**           | Manual tool: assigns MIO trait icons deterministically from the trait's winning modifier                                                                                                                                                                                                                                                                                                                                                                     |
| **summarize_game_log.py**         | Manual tool: parses scripted `log =` lines out of game.log into a "what happened" report after a test run                                                                                                                                                                                                                                                                                                                                                    |
| **sync_dynamic_tokens.py**        | Manual tool: regenerates `common/synchronized_dynamic_tokens` from error.log                                                                                                                                                                                                                                                                                                                                                                                 |

---

## Workshop Publishing Guide

`publishing/publish_workshop.py` handles uploading the mod to the Steam Workshop. It supports three targets (**release**, **beta**, and **test**). Full upload is the default; `--base-ref` selects a diff-only upload. Every upload requires `--version`.

### Prerequisites

- **SteamCMD** must be installed and either on your `PATH` or in one of the standard locations (`/usr/bin/steamcmd`, `C:\steamcmd\steamcmd.exe`, etc.).
- A Steam account with publish permissions on the Workshop items.

### Authentication

Provide your Steam username in one of two ways:

```bash
# Via environment variable
export STEAM_USERNAME=YourSteamUser

# Or via CLI flag
python tools/publishing/publish_workshop.py release --version 1.12.3 --username YourSteamUser
```

SteamCMD will prompt for your password and Steam Guard code interactively.

### Usage

#### Full Upload (release)

Uploads the entire mod (minus dev/CI files) to the release Workshop item:

```bash
python tools/publishing/publish_workshop.py release --version 1.12.3
```

#### Full Upload (beta)

Same as above but targets the beta Workshop item:

```bash
python tools/publishing/publish_workshop.py beta --version 1.12.3b
```

#### Full Upload (test)

Uploads to the test Workshop item with `TEST` banners:

```bash
python tools/publishing/publish_workshop.py test --version 2.0.1
```

All modes stage tracked `HEAD`; commit the intended content before publishing.
The optional `--full` flag explicitly selects the default full upload.

#### Diff-Only Upload (beta)

Uploads only files changed since a given git ref. Useful for pushing incremental beta updates without re-uploading the entire mod:

```bash
python tools/publishing/publish_workshop.py beta --base-ref v1.12.3b --version 1.12.4b
```

The script uses `git diff` against the base ref to identify changed files, copies
tracked `HEAD`, then prunes unchanged files. Deletions require a full upload.
`descriptor.mod` and `thumbnail.png` are always included.

#### Version String

Required `--version X.Y.Z` rewrites `version=` in the uploaded `descriptor.mod` and
both version banner keys in all ten production frontend locale files inside the
staging copy. Accepted values are `X.Y.Z`, legacy suffixes such as `X.Y.Zb` or
`X.Y.Zrc1`, and SemVer prereleases such as `X.Y.Z-beta.5`. One leading `v` or
`V` is optional.

The committed banners end with a `DEV` marker (`开发版` in Simplified Chinese).
Beta uploads show `BETA`, test uploads show `TEST`, and release uploads have no
build marker. Existing `DEV`, `BETA`, `TEST`, or `开发版` markers are replaced
across all ten locales.

Every diff publish carries all ten banner files, even when they are not part
of the diff. Missing, excluded, duplicate, or malformed banners abort before
upload rather than uploading a mismatch. The repo's own files are never touched.

Default output shows upload progress, warnings, errors, and the saved log path.
`--verbose` also prints detailed timing, VDF contents, the command, and SteamCMD
output. Full diagnostics and timing remain in the log in either mode.

#### Cleanup and Interrupted Runs

Each run stages into its own `md_publish_*` directory under the system temp
directory and removes it when the run ends: on success, on failure, on Ctrl+C,
and on `kill` or a closed terminal. The `git archive` and SteamCMD children are
stopped first. On Linux and macOS the upload runs in its own process group, so
SteamCMD's child processes stop with it. The interactive login stays attached to
your terminal, so Ctrl+C reaches it directly. On Windows only the SteamCMD
process itself is stopped, and that path is not verified.

Cleanup cannot run when the publisher is force-killed (`kill -9`, Task Manager)
or the machine crashes.

If staging cannot be removed, the tool prints a warning with the leftover path
and still reports the original error. To recover by hand, check that no
`steamcmd` process is still running, then delete that one directory. Do not
delete other `md_publish_*` directories by name or age. Another run may own
them.

Upload logs are saved as `md_publish_*.log` in the same temp directory, outside
staging. Retries append to the same log. Logs are never removed automatically,
so delete them yourself once you no longer need them.

Separate runs never share staging. That does not make two uploads to the same
Workshop item safe to run at once.

#### English Workshop Description

Public Workshop descriptions stay unchanged unless `--sync-description` is supplied:

```bash
python tools/publishing/publish_workshop.py release --version 2.0.1 --sync-description
```

This reads `descriptions/descriptions_EN.txt` from tracked `HEAD` in the staging
copy and sends it as the selected Workshop item's English description. Only the
`[b]Current Version:[/b]` field is updated to the normalized `--version` value.
Review and commit the source first: checksums, HOI4 compatibility, tutorial
versions, links, and all other text are copied as written. The repository source
is never modified, and neither the Workshop title nor visibility is changed.

This opt-in works with full and diff uploads; the description is read before
diff pruning. Missing or excluded files, invalid UTF-8, empty text, NUL bytes,
missing/duplicate/malformed Current Version fields, or descriptions exceeding
Steam's 8000-byte UTF-8 limit abort before Steam login. No translated descriptions
are synchronized. `--changenote` remains the separate update note.

### What Gets Excluded

The following are automatically excluded from all uploads:

`.git`, `.github`, `.claude`, `.vscode`, `docs`, `tools`, `resources`, `CLAUDE.md`, `CONTRIBUTING.md`, `CODEOWNERS`, `README.md`, `Changelog.txt`, `Millennium_Dawn.mod`, and other dev/CI artifacts. The top-level `tests/` script test bundles ship with the mod.

Use `--exclude PATTERN` to add extra exclusions, or `--no-default-excludes` to skip the built-in list entirely.

### Options Reference

| Flag                        | Description                                                            |
| --------------------------- | ---------------------------------------------------------------------- |
| `release` / `beta` / `test` | Which Workshop item to target                                          |
| `--full`                    | Upload the entire mod (default)                                        |
| `--base-ref REF`            | Upload only files changed since REF (mutually exclusive with `--full`) |
| `--username USER`           | Steam username (default: `$STEAM_USERNAME`)                            |
| `--mod-id ID`               | Override the default Workshop mod ID                                   |
| `--exclude PATTERN`         | Extra exclude pattern (repeatable)                                     |
| `--no-default-excludes`     | Skip the built-in exclude list                                         |
| `--sync-description`        | Update the English Workshop description from its tracked source        |
| `--version VERSION`         | Required uploaded version. Invalid or incomplete banners abort.        |
| `--changenote TEXT`         | Workshop update note, separate from the public description             |
| `--verbose`                 | Print detailed timing, VDF, command, and SteamCMD output               |

### Workshop Mod IDs

| Target  | Mod ID       |
| ------- | ------------ |
| release | `2777392649` |
| beta    | `3374271790` |
| test    | `2777133449` |
