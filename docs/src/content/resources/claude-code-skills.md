---
title: Claude Code Skills
description: AI-assisted development tools built into the Millennium Dawn repository
---

Open the repository in [Claude Code](https://claude.ai/code) to use its slash
commands. See the [full skill list and setup for other clients](https://github.com/MillenniumDawn/Millennium-Dawn/blob/main/.claude/skills/README.md).
The guides below also work without an assistant.

---

## Quick Reference

| Skill                         | What it does                                              |
| ----------------------------- | --------------------------------------------------------- |
| `/validate`                   | Run content validators, optionally on staged files        |
| `/standardize <file>`         | Format a file to project conventions                      |
| `/new-focus <TAG>`            | Scaffold a focus tree and English localisation            |
| `/add-leader <TAG>`           | Scaffold generals, field marshals, and admirals           |
| `/lifecycle-check <TAG>`      | Check a branch against the focus tree lifecycle checklist |
| `/search-filter-check <file>` | Check the search filters on every focus                   |
| `/content-review [file]`      | Check content against the review guide                    |
| `/adversarial-review`         | Look for edge cases and silent failures                   |
| `/audit [file]`               | Review a file or the whole branch                         |
| `/fix-issue <number>`         | Fix a GitHub issue and open or update a PR                |
| `/changelog`                  | List player-facing changes and merge duplicate entries    |
| `/open-pr`                    | Open a draft PR or update the existing PR                 |

---

## Country Tasks

- `/add-leader <TAG>`: [size the roster, assign skills and recruit advisors](/dev-resources/new-general-guidelines/).
- `/additional-income <TAG> <name> income|expense`: [connect a weekly payment to the budget and tooltip](/dev-resources/scripted-effects-reference/#country-income-and-expenses).
- `/party-names <TAG>`: [connect party names, icons and variants to the politics view](/dev-resources/scripted-effects-reference/#adding-subideology-parties).

## How the Review Skills Relate

There are three review skills with different scopes:

**`/adversarial-review`**: looks for cases where a change breaks in practice, such as an event firing in the wrong scope.

**`/content-review`**: focused on design quality. Checks the full developer content review guide: economic balance, political guidelines, visual standards, military counts, AI rules, and miscellaneous checklist items. Best when a developer thinks their content is submission-ready.

**`/audit`**: combines the relevant checks for correctness, edge cases, performance, simplicity, and content. Reviewers report findings. The assistant applies fixes only when asked.

---

## Lifecycle Skills

For developers building new country content, the recommended flow is:

1. `/new-focus <TAG>`: scaffold the focus tree file
2. `/add-leader <TAG>`: scaffold generals and admirals once OOB is drafted
3. `/search-filter-check <file>`: validate search filters before submitting
4. `/lifecycle-check <TAG>`: audit which lifecycle items are done
5. `/content-review`: full design quality pass
6. `/audit`: review the branch
7. `/validate`: run local validation if needed, otherwise leave it to CI
8. `/changelog`: record [player-facing changes](/dev-resources/changelog-guide/) only

---

## Validation and Standardization

**`/validate [staged] [strict]`** runs the Python validation tools in `tools/`. The `staged` flag limits checks to staged files; `strict` fails on any error (useful in CI).

**`/standardize <file>`** selects a command from the [Code Stylization Guide](/dev-resources/code-stylization-guide/) and previews the output before applying it. Review history diffs for changes to startup order. For decisions and categories, check that a formatting-only diff preserves script tokens, comments, and their order. The [standardization workflow](https://github.com/MillenniumDawn/Millennium-Dawn/blob/main/tools/standardization/README.md#integration-with-development-workflow) explains how to catch automatic log, effect block, and AI weight edits.

---

## Under the Hood

Edit `.claude/skills/<name>/SKILL.md`, not a client copy. Keep descriptions short:
clients may load them before you choose a task. Put examples the whole team can
use in contributor guides. Link to the relevant section from the skill and keep
assistant-specific checks in `.claude/docs/`. Run `python3 .claude/check_skills.py`
from the repository root to check names, descriptions, local file references and unlisted docs.

---

## Related Resources

- [Focus Tree Lifecycle Checklist](/dev-resources/focus-tree-lifecycle-checklist/)
- [Content Review Guide](/dev-resources/content-review-guide/)
- [New General Guidelines](/dev-resources/new-general-guidelines/)
- [Code Stylization Guide](/dev-resources/code-stylization-guide/)
