---
title: Developer Setup & Workflow
description: The main developer guide for Millennium Dawn. Get your environment ready, learn the workflow, and ship your first PR.
---

Clone the mod, connect it to the launcher, install the tools, then work on a feature
branch. If you only want to play, use [Getting Started](/getting-started/) instead.

> **For docs site work specifically**, see the [Contributing Guide](/dev-resources/contributing/) which covers `bun run dev`, content conventions, and the docs CI pipeline.
>
> **For repo-root context**, see [`CONTRIBUTING.md`](https://github.com/MillenniumDawn/Millennium-Dawn/blob/main/CONTRIBUTING.md), a slim pointer to the right docs.

---

# Prerequisites

| Tool            | Version              | Purpose                              |
| --------------- | -------------------- | ------------------------------------ |
| **Git**         | Any recent version   | Version control                      |
| **Python**      | 3.14 or 3.15         | Dev tools, validators, standardizers |
| **Text editor** | VS Code recommended  | Editing script files                 |
| **HOI4**        | Match mod descriptor | Testing changes in-game              |

Optional but useful:

| Tool                         | Purpose                                                                                 |
| ---------------------------- | --------------------------------------------------------------------------------------- |
| **Node.js 24 LTS** + **Bun** | Docs site development only (see the [Contributing Guide](/dev-resources/contributing/)) |
| **GitHub Desktop**           | Git GUI (recommended)                                                                   |
| **Claude Code**              | AI-assisted development (see [AI Modding Guide](/dev-resources/ai-modding-guide/))      |

---

# Cloning the Repository

Open a terminal in your HOI4 mod directory. Use a partial clone to download the current mod without downloading old versions of its art and other files.

- **Team members (write access)**: clone `https://github.com/MillenniumDawn/Millennium-Dawn.git` directly:

  ```bash
  git clone --filter=blob:none https://github.com/MillenniumDawn/Millennium-Dawn.git
  ```

- **Outside contributors**: fork the repository first (see [GitHub: Fork a repo](https://docs.github.com/en/pull-requests/how-tos/work-with-forks/fork-a-repo)), then clone your fork and add the upstream remote. The [Git Workflow](/dev-resources/git-workflow/) guide has the full fork-based walkthrough.

## Use a Partial Clone

`--filter=blob:none` keeps the commit history. Checkout downloads the files needed to run the current mod. Git fetches older file contents when an operation such as `git blame` or checking out an old tag needs them, so those operations may need a connection. Existing clones do not shrink.

To use GitHub Desktop with a partial clone, choose **File > Add local repository** and select the cloned folder. For a full clone through the GUI instead, see [Git & GitHub Desktop](/dev-resources/md-git-resources/).

## Staying Up to Date

Before starting new work, sync your fork or branch with upstream:

```bash
git fetch upstream
git checkout main
git merge upstream/main
```

Or rebase if you prefer a cleaner history:

```bash
git checkout feat/serbian-elections
git rebase main
```

For the detailed sync strategy, see [Git Workflow: Staying Up to Date with Main](/dev-resources/git-workflow/#staying-up-to-date-with-main).

## Setting Up the Mod for Testing

The checked-in `Millennium_Dawn.mod` uses `path="mod/Millennium-Dawn"`. For that
path to work, clone the repository into a folder named `Millennium-Dawn` directly
inside your HOI4 mod directory:

| OS      | Default mod directory                                                  |
| ------- | ---------------------------------------------------------------------- |
| Windows | `C:\Users\<name>\Documents\Paradox Interactive\Hearts of Iron IV\mod\` |
| macOS   | `~/Documents/Paradox Interactive/Hearts of Iron IV/mod/`               |
| Linux   | `~/.local/share/Paradox Interactive/Hearts of Iron IV/mod/`            |

1. Copy `Millennium_Dawn.mod` from the checkout into the parent `mod/` directory.
   If your checkout is elsewhere, change `path` in this local copy to the checkout's
   absolute path using forward slashes. Do not commit your machine-specific path.
2. Match HOI4 to `supported_version` in the checkout's descriptor, not automatically
   the latest game patch.
3. In the launcher, use **Playsets** → **Add More Mods** and enable
   **Millennium Dawn: Developer Version**. Disable Workshop copies and submods in this playset.
4. Start a new game to verify the checkout loads.

Development updates may invalidate saves. Keep separate test saves and do not rely
on a development checkout for a long-running campaign.

---

# One-Command Setup

Install the latest stable patch of Python 3.14 or 3.15 from [Python.org](https://www.python.org/downloads/) or a version manager. CI uses 3.14. Create and activate a virtual environment in the checkout before running the tooling commands below. If you installed 3.15, substitute `3.15` for `3.14` in the environment setup commands.

```bash
python3.14 -m venv .venv
source .venv/bin/activate
```

On Windows (PowerShell):

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install pre-commit hooks and Python tool dependencies:

```bash
python tools/dev_setup.py
```

The push hook rejects branches that contain pre-cut repository history. It also
runs the full tools test suite (about a minute) when a push changes `tools/` or
config files.

After upgrading Python, recreate `.venv` with the updated interpreter,
activate it, and rerun `python tools/dev_setup.py`. Run `python -m pre_commit clean`
so the next commit builds hook environments with the updated interpreter.

To verify your environment at any time:

```bash
python tools/dev_setup.py --check
```

For docs site work, also install the Node and Bun dependencies (see the [Contributing Guide](/dev-resources/contributing/):

```bash
python tools/dev_setup.py --docs
```

---

# Pre-commit Hooks

Hooks run automatically on every `git commit`. They catch:

- **Style issues**: trailing whitespace, mixed line endings, encoding problems.
- **Script errors**: mismatched braces, invalid localisation encoding, common HOI4 scripting mistakes.
- **Standardization**: reports changed files that need formatting. The bulk auto-standardizer
  is disabled; use the command in the finding on the affected file.

## Running Manually

```bash
# Run all hooks on specific files
pre-commit run --files common/national_focus/05_serbia.txt

# Run a specific hook
pre-commit run md-validate-content

# Update hook versions
pre-commit autoupdate
```

> **Important**: Never run `pre-commit run --all-files`. It rewrites every matching file in the repo and creates hundreds of unrelated changes. Always scope to your modified files.

## What Runs Where

| Hook                          | Pre-commit | CI (PR) | Notes                                |
| ----------------------------- | ---------- | ------- | ------------------------------------ |
| `md-validate-content`         | Yes        | Yes     | Fast subset; CI runs all batches     |
| `md-validate-defines`         | Yes        | Yes     | CI uses `vanilla_defines.txt`        |
| `md-validate-descriptors`     | Yes        | Yes     | Also runs in the core batch job      |
| `fix-localization-encoding`   | Yes        | No      | Fixer; CI checks BOM without fixing  |
| `fix-loc-yaml`                | Yes        | No      | Pre-commit only                      |
| `check-yaml`                  | Yes        | No      | Localisation and `.github` YAML      |
| `check-toml`                  | Yes        | No      | Pre-commit only                      |
| `check-illegal-windows-names` | Yes        | No      | Pre-commit only                      |
| `md-fix-styling`              | Yes        | No      | CI checks style in batches           |
| `md-validate-unused-textures` | Manual     | No      | CI cannot run it                     |
| `tools-pytest`                | On push    | Yes     | CI Tools tests job when tools change |

The CI (PR) column is the Test Suite (`test-suite.yml`). The full pre-commit vs
CI map, including per-validator strictness, lives in
`.claude/docs/validation-pipeline.md`.

---

# Dev Tools

All development scripts live in `tools/` and can be run by short name:

```bash
python tools/run.py --list                           # see all tools
python tools/run.py estimate_gdp USA                 # run by name
python tools/run.py find_idea common/ideas/99_GRE_ideas.txt # partial match works
python tools/run.py publish_workshop release --full  # pass args through
```

## Tool Directory Layout

```
tools/
├── analysis/          Analysis, reference finders, metrics
├── assets/            DDS conversion, GFX generation, texture tools
├── docs_checks/       Docs-site checks (link syntax, a11y, perf, etc.) + check_docs.py runner
├── generators/        Content generators (tribute ideas, focus names)
├── linting/           Style checkers, formatters, encoding validators
├── publishing/        Steam Workshop publishing
├── report_lib/        PR validation report renderer + GitHub Checks API
├── standardization/   Auto-standardizers for focuses, events, decisions, ideas
├── tests/             Test suites for validators
├── validation/        Content validators (events, decisions, variables, etc.)
├── shared_utils.py    Shared utilities (Colors, FileOpener, path helpers)
├── loc.py             Localisation utilities
├── logging_tool.py    Logging utility
├── precommit_validate.py Pre-commit hook: runs commit-stage validators in parallel
└── standardize_staged.py Pre-commit hook: routes staged files to standardizers
```

Python dependencies live in `pyproject.toml` under `[dependency-groups]` (a `runtime` group and a `dev` group); there are no `requirements.txt` files. `tools/dev_setup.py` installs them, and `pyproject.toml` configures Ruff for lint/import order, Black for formatting, and pytest for tests.

See [tools/README.md](https://github.com/MillenniumDawn/Millennium-Dawn/blob/main/tools/README.md) for the full documentation.

## Changing Tools

Follow [Maintaining Tools](https://github.com/MillenniumDawn/Millennium-Dawn/blob/main/tools/README.md#maintaining-tools)
for text writes, shared helpers, and regression tests. The same README owns the
[validator recipe](https://github.com/MillenniumDawn/Millennium-Dawn/blob/main/tools/README.md#writing-a-new-validator).
Run `python -m pytest` for `tools/` changes and fix regressions before merge.

---

# VS Code Workspace

The repo includes a pre-configured workspace with Paradox syntax highlighting, trailing whitespace cleanup, and other useful extensions:

1. Open VS Code.
2. Go to **File** → **Open Workspace**.
3. Select `.vscode/hoi4_millennium_dawn.code-workspace`.
4. Accept the popup to install recommended extensions.

**What's configured:**

- Two extensions for Paradox syntax (highlighting, snippets, problem scanning).
- Trailing whitespace cleanup on save.
- Markdown support, line sorting, CODEOWNERS, editorconfig.
- Workspace folders for better hierarchy in search results.

If you would like to edit your workspace then copy the original workspace and place it in `.vscode/hoi4_millennium_dawn-personal.code-workspace`. It is gitignored there and will not impact any other developers.

---

## AI Policy Summary

The use of AI tools is permitted provided you follow the AI stylization guide.

- **Code**:
  - AI may draft, refactor, or debug. Review all output line-by-line. Run pre-commit. Verify game objects exist. Do not submit raw AI output.
- **Content**:
  - AI should not be used to design your content. AI is a tool and not the driver. If you are using it as the driver, find a different team.
- **Localization**:
  - Localization must be drafted and written by humans. This is one of the most human parts of the game and as such you need to have them written with your own creativity.
  - We highly discourage pure AI generated localization and writing as it does not add anything meaningful to the description and takes away from part of the fun of modding.
  - Any localization that is found to be purely generated will be removed from the mod and could result on your contributions in the mod being removed from the mod.
- **Graphics**:
  - Pure AI-generated art is not allowed. AI-generated military vehicle side profiles are acceptable only when no existing profile is available, and must be manually finalized and reviewed.
  - Creating scripts to support actions like use via API with Blender is acceptable
- **Issues**:
  - AI-generated issues must include this exact line in the body: "This is an AI-generated issue. Please review accordingly."
  - All reported issues (including those generated by AI) must follow all standards and conventions as provided by the Millennium Dawn Mod team.
- **Docs/PRs**:
  - AI may draft. Review for accuracy as these are used by Players when looking for more information.
  - AI-generated PRs must include this exact line in the body: "This is an AI-generated PR. Please review accordingly."
- **Accountability**: You own the changes. Review and sign your own commits. Do
  not have an assistant sign for you. Remove AI attribution trailers, generated
  footers and links to assistant sessions. Keep the required body disclosures.

---

# Code Standards

Keep changes small and easy for another human to maintain. Reuse existing code and
queryable state before adding helpers, flags, or configuration. Prefer clear local
logic over clever abstractions. The [Code Stylization Guide](/dev-resources/code-stylization-guide/)
owns the detailed conventions.

### Localisation (.yml)

- Edit English only. Other languages are not currently mirrored and may differ.
- 1-space indentation.
- UTF-8 with BOM encoding.
- Remove trailing version numbers after colons (`key: "value"`, not `key:0 "value"`).

### Script Files (.txt)

- Tab indentation (not spaces).
- Follow the focus, decision, and event logging rules. Dismiss-only event options need no log.
- Follow naming conventions: `TAG_focus_name_here`.
- Use `is_triggered_only = yes` for events.
- Include `ai_will_do` in all focuses and decisions.
- Remove redundant code (empty trigger blocks). Keep `allowed = { always = no }` on slotted ideas that must not appear in the picker.

### Docs Content (`docs/`)

If you are editing the docs site, see the [Contributing Guide](/dev-resources/contributing/) for the docs-specific rules. The high-level point: frontmatter is required, internal links must be root-relative, and do not hardcode `"/Millennium-Dawn/..."` (the base path is applied during build).

---

# Day-to-Day Workflow

1. **Pull latest** from `main` (or your feature branch).
2. **Create a branch** for your work: `git checkout -b feat/serbian-elections`.
3. **Make changes**: edit files, test in-game.
4. **Commit**: pre-commit hooks run automatically and flag issues.
5. **Push** your branch: `git push origin feat/serbian-elections`.
6. **Open a PR** against `main` on GitHub.
7. **CI validates** your PR automatically. Fix any issues flagged.
8. **Team leader reviews** and merges.

## PR Descriptions and Handoffs

Use BLUF (Bottom Line Up Front): state the result first, then the supporting facts.
PR descriptions start with `## Bottom line`. Explain why when it is not obvious;
include changed behavior and any limits, not a file-by-file narration. Keep reviews
to findings with paths, impact, and a suggested fix. Say what was not verified.

Playtest steps, test results, debug notes and port status go in the PR or issue. Do not
commit them as files.

Do not add AI attribution trailers or tool-generated footers. Follow the
[Changelog Guide](/dev-resources/changelog-guide/) for player-facing changes.
Skip `Changelog.txt` for internal-only work.

## Branch Naming

Follow [Branching Strategy](/dev-resources/git-workflow/#branching-strategy) for
issue branches, task prefixes and examples.

---

# Related Resources

- [Contributing Guide](/dev-resources/contributing/): docs site workflow, `bun run dev`, content conventions.
- [Git Workflow](/dev-resources/git-workflow/): detailed branch/commit/PR process.
- [Code Stylization Guide](/dev-resources/code-stylization-guide/): formatting and code structure.
- [AI Modding Guide](/dev-resources/ai-modding-guide/): AI tools for development.
- [Content Review Guide](/dev-resources/content-review-guide/): quality checklist.
- [Git & GitHub Desktop](/dev-resources/md-git-resources/): install GitHub Desktop and clone the mod.
- [tools/README.md](https://github.com/MillenniumDawn/Millennium-Dawn/blob/main/tools/README.md): dev tools directory layout.
