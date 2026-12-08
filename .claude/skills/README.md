# Skills

Project slash commands for Claude Code. Each directory holds a `SKILL.md` whose frontmatter (`name`, `description`) is the source of truth — the session skill list is generated from it, so this table is a human-facing overview only.

| Skill                  | What it does                                                         |
| ---------------------- | -------------------------------------------------------------------- |
| `/add-leader`          | Scaffold generals, field marshals, and admirals for a TAG            |
| `/additional-income`   | Wire a country income/expense stream into the money system           |
| `/adversarial-review`  | Edge-case hunt over a diff or file (what could go wrong)             |
| `/audit`               | Full pre-merge review via parallel reviewer agents                   |
| `/changelog`           | Add branch changes to Changelog.txt and merge duplicates             |
| `/close-issue`         | Close a GitHub issue with a fix summary (explicit-only)              |
| `/content-review`      | Check content against the MD content review checklist                |
| `/country-ai-path`     | Build or standardise one country's AI path game rule                 |
| `/dev-diary-mdx`       | Convert a dev-diary .docx to publish-ready .mdx                      |
| `/fix-issue`           | Pick up a GitHub issue or task, fix it, open a PR                    |
| `/lifecycle-check`     | Audit a country branch against the lifecycle checklist               |
| `/md-tick-profiler`    | Flamegraph of the daily/weekly/monthly scripted tick load            |
| `/new-focus`           | Scaffold a country focus tree file with loc stubs                    |
| `/new-namelist`        | Scaffold division/ship/air namelists for a TAG                       |
| `/open-pr`             | Create a draft PR with summary, linked issues, changelog             |
| `/optimise-model`      | Cut 3D models to budget with before/after review and Codex remodels  |
| `/overnight-ai-run`    | Unattended multi-year all-AI headless run turned into an issue set   |
| `/party-names`         | Fill a country's subideology party names, descs, and hooks           |
| `/rework-brief`        | Reframe a rework task issue into a mechanic-by-mechanic design brief |
| `/search-filter-check` | Validate focus `search_filters` against the approved list            |
| `/spirit-removal-desc` | Append the removal footer to a TAG's starting spirit descriptions    |
| `/standardize`         | Auto-standardize a mod file with the standardization tools           |
| `/test-plan`           | Generate a playthrough test plan for the branch (opt-in)             |
| `/update-claude`       | Propose CLAUDE.md/rules/docs/skills improvements from the session    |
| `/validate`            | Run the validation tools and summarize errors (explicit-only)        |
| `/warnings`            | Full untruncated issue list from one validator (explicit-only)       |

Conventions: every skill has frontmatter with a trigger-quality `description`; `disable-model-invocation: true` marks skills that only run when the user invokes them. Reference material belongs in `.claude/docs/`, not in skill bodies — skills cite docs.
