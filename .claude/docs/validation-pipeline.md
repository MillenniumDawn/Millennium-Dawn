# Validation Pipeline

Pre-commit and CI run different hook sets. A change can pass locally and fail CI, or
the reverse. Read this before wiring, judging, or debugging a validator.

What one validator checks, its exemptions, and its known gaps are in
[Validator Check Notes](validator-check-notes.md). Search that file for the script or
category name. Do not read it whole. Track a backlog in a GitHub issue, not in a doc.

## Hard gate

- `python -m pytest` must stay green. CI runs it on every PR touching `tools/` on
  Linux and Windows. macOS runs after merge to main (`tools-tests-macos.yml`), so a
  macOS-only break shows up there, not on the PR.
  Run it locally before merging any `tools/` change.
- A validator change and its regression tests are one change. Update a `*_test.py` to
  the new correct behavior in the same commit. If the test holds the correct invariant,
  fix the validator. Never delete or weaken a test to pass. Removing a test is a
  separate cleanup change that keeps the missed-line and partial-branch totals.
- Tests follow [Test Structure](../../tools/README.md#test-structure): one file per
  module or group of checks, one parametrized table per check, a new case is a new
  row. A row stays only if it is the flagged or passing baseline, runs a path no other
  row runs, or is the only row that fails when one rule of the check is broken.
- The suite runs under `pytest -n auto`, so a test writes only under `tmp_path`.
- Worker pools in tests start with `spawn` on every OS. A pool worker sees what it
  imports and what it is passed, not state a test patched in the parent.
- Tests that read live game files live in `tools/tests/content/`. Each one checks a rule
  over all matching content. It never names a country, ID, color count or price, so adding
  or removing content needs no test change. The `Content tests`
  job runs them once on tools or game content changes, except for the offline-report
  lane. The tools test jobs skip that directory and check out only the few game files
  named in the workflow.
- The offline-report lane applies only when every changed path is in the explicit
  allowlist in `tools/validation/change_groups.py`. It keeps Linux coverage,
  Windows tools tests, and tools quality, but omits Content tests. A
  mixed change or manual/nightly dispatch retains the existing checks.
- `.jscpd.json` fails the quality job on one pasted block, in tools code as well as
  tests. Factor the shared block into a helper, and run
  `npx jscpd@5 tools --config .jscpd.json` before pushing a `tools/` change.
- Coverage (`fail_under` in `pyproject.toml`) is checked only on Linux, with the
  `analysis` group installed. Without that group, numpy and scipy tests skip locally,
  so the push hook passes while CI fails. A new module ships with tests that cover
  it; code that only runs inside another program (`blender_pdx.py`) is in the
  coverage `omit` list instead.
- The `Test suite gate` check waits for validation jobs, not the baseline scan
  or comparison report. Reporting failures stay visible in Actions but do not
  fail the gate.

## Where a check runs

- Most content validators are CI-only. The `mod-tests` batch jobs in
  `.github/workflows/test-suite-jobs.yml` are the gate. `tools/validation/validator_batches.py`
  is the single list of what runs, which change groups select each validator, and which
  run without `--strict`. Its `args` are also the flags of the main baseline run, so a
  PR and main enable the same checks.
- Trailing-whitespace cleanup uses `fix_styling.py --trailing-whitespace-only` on
  staged-diff lines only, preserving untouched lines and refusing worktree/index
  mismatches. The normal commit flow stashes unstaged work first. The fixer never
  stages its output; stage the changed lines and retry when it makes a correction.
- `git commit` runs only the fast subset: the `md-validate-content` dispatcher
  (`tools/precommit_validate.py`), `validate_defines.py`, `validate_mesh_textures.py`
  on any staged `gfx/` path, `validate_entity_references.py` on staged `.asset`, `.gfx`
  and `.mesh` files under `gfx/entities/` or `gfx/models/`, and `validate_asset_data.py` on
  staged `.dds` files under `gfx/` or `map/` and `.mesh` files under `gfx/models/`. In CI,
  the file-path job checks out only DDS additions, edits and rename destinations from
  the pinned PR head. The shared workspace stays sparse, and mesh audits remain local.
  On a merge commit the dispatcher checks only the conflicted files pre-commit passes,
  plus staged deletions and rename origins.
- Run a CI-only validator locally with
  `python3 tools/validation/validate_<topic>.py --staged --no-color`. Drop `--staged`
  for a full-repo scan.
- `--strict` gates on ERROR only. A check with a standing backlog ships as WARNING until
  the backlog is cleared. The DDS art-standard check gates only changed textures;
  a manual scan reports existing art-standard violations as warnings. A new strict
  check needs a baseline audit first, see the review checklist in `tools/README.md`.
- The events batch enables `--check-ai-chance-costs` as WARNING while the existing
  backlog is reviewed. It checks relevant AI modifiers, not just their presence, and
  ignores display-only `effect_tooltip` costs. Commit hooks leave this cross-reference
  scan disabled.
- Strictness can differ by stage. `validate_ai_equipment.py` runs without `--strict`
  locally and with it in CI.
- `git push` runs the full tools suite (`tools-pytest`, about a minute) only when the
  push changes `tools/` or config files. `tools/run_suite.py` runs it with the repo
  `.venv` interpreter when one exists; a linked worktree uses the main checkout's.
  Run `tools/dev_setup.py` to also install
  the standalone history guard as `pre-push.legacy`. It sees all branch tips in
  the push before pre-commit selects a diff.
- `validate_unused_textures.py` is a `stages: [manual]` hook. `validate_standardization.py`
  is unwired and run by hand. The `md-standardize` auto-fixer hook stays disabled.
- The Test Suite runs on every PR to `main`, drafts included. Changes under
  `tools/validation/`, `tools/linting/`, `tools/shared_utils.py`, the workflow files,
  `resources/documentation/`, or `validation_config.json` force the full suite.
- The style check is diff-scoped in CI. The nightly `main` baseline is full-repo, so
  the PR report flags only new findings, and references orphaned by a deleted
  definition surface on the nightly run. Common mistakes run full-repo in the core batch
  over `common`, `events`, `history`, and `music`. A `music/*.txt` change selects only
  that validator, through the `music` group. A `tests/*.txt` change selects only
  `validate_script_bundles.py`, through the `tests` group.
- `validate_countries.py` runs in the core batch for any `common`, `history` or
  `localisation` change. It reads each tag once and checks the minimum configuration:
  duplicate, script-keyword or all-digit tags; the country definition its
  `common/country_tags/` entry names, including a `graphical_culture` present and
  listed in `common/graphicalculturetype.txt`; a history file; flag art at all three
  sizes; an English name key; a `common/names/` block; a `set_leader_<TAG>` effect;
  and Power Status region membership for every tag, landless release tags included,
  since a released tag joins only the region its `original_tag` is listed in. Country
  files, history files, names, names blocks, leader effects and regions are ERROR. A missing culture, unregistered culture or missing flag art is
  WARNING: a tag MD never restyles keeps its vanilla flag, and no local HOI4 install was
  available to verify base-game-only culture fallback, so no guessed vanilla allowlist
  is used. Resolve that source/policy question before promoting either to ERROR.
- `validate_entity_references.py` warns on missing `clone` and `attach` targets when
  entity definition files change. It looks in `gfx/entities/`, `gfx/models/`, and
  the lowercased base-game and DLC manifest. It does not check clone load order,
  cultural sprite tier coverage, cosmetic-tag fallback, or whether a mod override
  hides a definition listed in the vanilla manifest. It also warns when a state event
  names a `node` that one of the entity's own meshes lacks, or when such a mesh cannot be
  read. CI ships no meshes, so this part runs only locally: in a full scan, or on commit
  for entities that use a staged file. It skips `root`, nodes the entity declares itself,
  meshes that are ambiguous or not in the mod, and entities with such a clone parent. An
  attached entity is checked against its own mesh, not its parent's.
- `validate_file_naming.py` warns on filename prefixes, suffixes, and country tags in
  `common/scripted_localisation/`, `common/opinion_modifiers/`,
  `common/dynamic_modifiers/`, and `common/ideas/`. In events and the opted-in country
  script directories, it also warns on a bare `TAG.txt` when the same folder has a
  `TAG_<topic>.txt` sibling.
  A standalone `TAG.txt`, the numbered naming rules, and files in other folders
  are unaffected.
- The hosted MIO reference check reads changed callers in `common/`, `events/`, and
  `history/`. Changes to scripted triggers or country tags recheck unchanged callers.
  The full MIO validator already checks all callers when organization definitions or
  equipment change, so the batch does not also run the reference check.
- Interface changes select the focus-tree validator so removing or renaming a sprite
  can report a missing focus icon even when the focus is unchanged.
- `cpu_budget()` in `tools/shared_utils.py` defaults to four workers or fewer on
  smaller machines. CI uses all available CPUs. A positive `MD_MAX_WORKERS` overrides
  either default. Pre-commit processes file batches serially so concurrent copies
  cannot each start a full worker pool. `tools/run_quality.py` passes the budget to
  Ruff, Black and pylint. The push hook uses `pytest -n auto`; its workers run nested
  tools serially unless a test explicitly exercises a pool.

## CI artifacts and reports

- `test-suite.yml` runs the same jobs for fork and local PRs. Its `Docs quality` job
  runs only when `docs/`, `tools/docs_checks/`, or `test-suite-jobs.yml` changes.
  Fork PRs can restore MD caches, but get a read-only cache token: a miss runs cold.
  Same-repository PRs can save under their merge ref. Only workflows running in a
  fork can save in that fork. Artifacts and PR validation do not depend on a cache hit.
- The test suite has read-only repository permissions, including its `report` job.
  A `pull_request` run, re-runs included, validates its event's head and base. A
  dispatch looks the PR up, which is the explicit refresh to its live head. The report
  publisher leaves the PR comment alone when the head has since moved. A head
  predating the tooling contract stops with one error asking to merge main. The
  report and base scan run the head's scripts with the workflow's flags, so a new
  flag joins the contract.
- `detect-changes` uses `collect_changed_files.py` and `change_groups.py`.
  `validate-paths` reads the git index. `prepare-workspace` shares one sparse artifact
  across the core, targeted-a, and targeted-b batches. It has no `.git`, includes
  only `map/definition.csv` and `map/adjacency_rules.txt` from `map/`, and ships
  entity definitions from `gfx/entities/` and `gfx/models/` without the model binaries.
  Decision-icon sizes are checked only where the texture is available.
- `tools-quality` runs Ruff, Black, pylint, mypy, jscpd, the staged-validator
  integration, and `validate_tools.py`. Coverage runs on Linux only.
- `workflow_dispatch` takes `pr_number`, `head_sha`, and `base_sha`, and skips
  diff-scoped style sections. A PR dispatch requires `head_sha` so its run title
  pins the validated commit. It runs with main's token and cache scope, so it refuses
  fork PRs; their `pull_request` runs validate them. `nightly-pr-validation.yml`
  re-dispatches same-repository PRs with no successful run on their current head and
  base. `validator-cache.yml` rebuilds main's baseline.
- `validator-cache.yml` runs on every push to main. It saves each complete run as that
  commit's baseline (`md-baseline-v1-<os>-<hash>-<sha>-*`), even when the alarm fails.
  The alarm compares the run with the last accepted one (`md-accepted-v1-*`) and goes
  red on new errors until they are fixed. Main's run also widens diff-scoped checks to
  their whole domain through `baseline_args` (party-loc audits every tag).
- The report restores only the baseline of the PR's merge base, the main commit its
  content started from, and checks the commit in the meta. Against main's tip, fixes
  main made after the branch point would read as the PR's findings. When main has not
  saved one, the advisory `baseline-scan` job scans the merge base in the same run:
  the PR's tooling over the base content, no shared cache, a 20-minute budget. The
  report reads its artifact and marks the source. The scan saves no cache entry,
  because a dispatched run on main would let PR tooling write a main-scoped baseline.
  With neither, the comparison is unavailable.
- Main's findings in a file the PR renamed count as the new path's, in the file
  field and in messages. A finding that names only a basename does not move.
- Each main finding matches one PR finding with the same category, file, and message.
  `detect-changes` ships the merge-base diff's hunk headers, so a match also needs the
  same place: main's line shifted past the PR's edits, or the same changed hunk.
  Fixing one copy and adding another elsewhere reads NEW, and so does a block moved
  within a file. Findings with no line or only a basename match by count.
- Main's findings come only from the validators the PR ran, so a severity difference
  is a real transition: RAISED (warning to error) or LOWERED (error to warning).
  This needs batch spec names to equal the script-derived sidecar names.
- When a PR changes validator code or reference data, both scans use its validators,
  so findings that code adds to unchanged content read EXISTING. `detect-changes`
  flags this and the report says so. The base scan also restores main's own baseline
  of the merge base, keyed by the base's own validator hash, and the report lists per
  category what the PR's validators add to and drop from it.
- The validator hash covers `tools/validation` sources and data, `shared_utils.py`,
  `validation_config.json`, `resources/documentation/`, and the typo watchlist. All
  four `hashFiles` sites must match, and each checkout must hold those files.
- `pr-housekeeping.yml` runs the pre-push history guard on the PR head. Only that
  step determines the required `history-guard` check. PRs to main that touch the
  changelog or its tooling also get an ordering and added-entry length check.
  The trusted checker reads the test merge as data, verifies its second parent
  is the PR head and compares against its first parent. It waits for GitHub to build
  that merge and skips a PR that conflicts with main. Never run PR code here.
  Exact repeats and untidy entries warn. `python3 tools/merge_changelog.py --fix`
  repairs both. The checker imports no other tools in this sparse checkout.
- The repository's Actions policies (Settings > Actions > Policies) allow
  `pr-housekeeping.yml` and `pr-cache-cleanup.yml` only `pull_request_target`. Any other
  trigger there fails at startup. The changelog is linted on PRs only, not on main.
- No workflow resolves changelog conflicts. Authors merge main locally and run
  `merge_changelog.py --fix`. See "Fix a changelog conflict" in `tools/README.md`.
- The report uploads `report.md` and `comment.json` in `validation-report`.
  `validation-report.yml` publishes the comment after the Test Suite completes,
  including failed runs. It checks out only the default branch's trusted code and
  reads the artifact as data outside the checkout. Only this publisher has
  `pull-requests: write`; its other permissions are `actions: read` and
  `contents: read`. It has no checks, contents, or issues write access.
- The publisher verifies the source workflow, repository, run attempt, PR, and
  validated head against GitHub before writing. Fork runs often have an empty
  `pull_requests` list, so the pinned run title identifies the target. The PR's
  head repository and branch must also match the source run. Dispatches can publish
  only to same-repository PRs. Closed PRs and moved heads are left alone; unreadable
  PRs and malformed or missing payloads fail publishing. Artifact mentions are
  disabled. The new workflow must land on the default branch before it can run.
- The comment lists new findings against main's baseline first, then findings in
  touched files. A clean run removes the older comment. If change detection
  succeeds and every validation job is skipped, `--no-tests-selected` also removes
  the older comment instead of posting an empty report. Empty results without that
  flag still report missing output. The workflow no longer writes Checks API
  annotations; the validation jobs and suite gate remain the merge checks. Section
  titles derive from artifact directory names, so keep those slugs stable.
- Every validator writes a sidecar, even when clean, and the baseline meta lists them.
  A missing, extra, or malformed sidecar makes the baseline unavailable, so the report
  drops the NEW tags instead of reading lost findings as new. `baseline_check.py`
  refuses a run with no sidecars or a malformed one, and saves neither baseline.

## Validation config

`validation_config.json` at the repo root holds every suppression list the validators and `tools/analysis/ai_path_report.py` read: false positives, exemptions, and known-good names. To add or drop an entry, edit the JSON, not the validator.

- Shape: `version`, then one object per validator script (`validate_ideas`, `check_common_mistakes`, ...), each holding named lists. A list maps each entry to the reason it is exempt. Leave the reason empty only when nobody knows it.
- Matching depends on the list. Most match whole names, `*_prefixes` and `equipment_bonus_instant_exempt` match name starts, and the `validate_scripted_localisation` list matches substrings, so a short entry can swallow real names.
- To check whether an entry is still needed, remove it and compare a full run's sidecars. A finding does not always name the entry that hides it.
- `missing_auto_icon_exempt_categories` matches exact scripted-panel idea categories. It suppresses only absent implicit icons; explicit pictures, case mismatches, and WIP icons pending art are still checked.
- `shared_utils.validation_config(validator, key)` returns one list. A missing file, section, or key raises, and so does a `version` other than 1.
- Rule sets that describe the engine (block keywords, vanilla loc keys, placeholder textures, naming-convention prefixes) stay in code. Only lists that silence findings on specific content belong in the config.
- A config edit behaves like a validator edit. The file is in every disk-cache fingerprint and the CI validator hash, `change_groups.py` runs the full suite for it, and every CI checkout plus `staged_sparse_profile.txt` includes it. CI also scans existing focus files when the config changes; style checks on other files remain diff-scoped. `config_drift_test.py` pins that wiring. The workshop publisher excludes it.

## Refreshing vanilla-derived data

CI has no HOI4 install, so eight checked-in files stand in for the game. `tools/validation/refresh_vanilla_data.py` rebuilds all of them from a local install (`$HOI4_PATH`, else auto-detected from Steam's `libraryfolders.vdf` or the VS Code HOI4 extension `installPath` settings):

Files live under `tools/validation/` except the `docs` target.

| Target     | File                           | Read by                      |
| ---------- | ------------------------------ | ---------------------------- |
| `defines`  | `vanilla_defines.txt`          | `validate_defines.py`        |
| `docs`     | `resources/documentation/*.md` | `validate_modifiers.py`      |
| `entities` | `vanilla_entities.txt`         | OOB and entity checks        |
| `fonts`    | `vanilla_fonts.txt`            | `validate_gfx_references.py` |
| `gui`      | `vanilla_gui_files.txt`        | `validate_gfx_references.py` |
| `paths`    | `vanilla_paths.txt`            | `validate_file_paths.py`     |
| `sprites`  | `vanilla_sprites.txt`          | `validate_gfx_references.py` |
| `ui-paths` | `vanilla_ui_paths.txt`         | `validate_gfx_references.py` |

- `docs` files are verbatim copies of the game's own `documentation/`.
- `fonts` feeds the undefined-font check; `gui` the MD-authored vs vanilla override split (ERROR/WARNING).
- `ui-paths` groups vanilla interface files by the path the game loads them from, for the check on what an MD file at the same path drops. It also reads the game binary (`hoi4` or `hoi4.exe`) to mark the names the engine looks up. The validator reads only the manifest, even with an install present.
- `sprites` is also read by `validate_ideas.py` (names) and `validate_decisions.py` (sizes). Lines are `GFX_name WxH`; the size is the texture's header dimensions and is absent when the sprite has no `texturefile` or the file is unreadable. Names come first so every reader that only wants names keeps working. The refresh reads ~30k texture headers and takes about a minute. Sprites from DLCs the refreshing machine does not own would drop out of the manifest; the ten music-pack sprites (`GFX_sabaton_album_art`, `GFX_*_comintern`, …) were kept by hand for that reason, so check the name diff before committing a refresh.

```bash
python3 tools/validation/refresh_vanilla_data.py
python3 tools/validation/refresh_vanilla_data.py --only docs sprites
```

Run it after every HOI4 version bump and commit the diff. Stale data does not fail CI. It produces false positives instead, which is worse: a modifier Paradox added after the last refresh reads as a typo, and a sprite added in the same patch reads as an undefined reference.

The `docs` target is a straight file copy with no reformatting, so `diff -r resources/documentation "$HOI4_PATH/documentation"` is the staleness check.

## Tooling deprecation watch

- `pre-commit/mirrors-prettier` is archived upstream. Maintained fork: `rbubley/mirrors-prettier`. Migrate next time the prettier pin needs touching.
