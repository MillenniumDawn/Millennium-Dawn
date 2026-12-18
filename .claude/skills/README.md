# Skills

Maintain project skills here. Each `SKILL.md` supplies the name and description for
skill discovery. Keep shared references under `.claude/docs/` and model choices in
`.claude/agents/`.

Run `python3 .claude/check_skills.py` from the repo root to check skill names and
local references. For clients that discover `.agents/skills/`, run it with `--link`
once per checkout. This links the whole directory, including scripts and references,
without tracking a symlink in Git. It saves an existing directory as
`.agents/skills.backup` and refuses to overwrite a backup or redirect another link.
Review local differences before switching. Reload the client's skills afterward.

| Skill                  | What it does                                                         |
| ---------------------- | -------------------------------------------------------------------- |
| `/add-leader`          | Scaffold generals, field marshals, and admirals for a TAG            |
| `/additional-income`   | Wire a country income/expense stream into the money system           |
| `/adversarial-review`  | Edge-case hunt over a diff or file (what could go wrong)             |
| `/audit`               | Full pre-merge review via parallel reviewer agents                   |
| `/changelog`           | List player-facing changes and merge duplicate entries               |
| `/close-issue`         | Close a GitHub issue with a fix summary (explicit-only)              |
| `/content-review`      | Check content against the MD content review checklist                |
| `/country-ai-path`     | Build or standardise one country's AI path game rule                 |
| `/dev-diary-mdx`       | Convert a dev-diary .docx to publish-ready .mdx                      |
| `/fix-issue`           | Pick up a GitHub issue or task, fix it, open a PR                    |
| `/lifecycle-check`     | Audit a country branch against the lifecycle checklist               |
| `/md-tick-profiler`    | Flamegraph of the daily/weekly/monthly scripted tick load            |
| `/new-focus`           | Scaffold a country focus tree file with loc stubs                    |
| `/new-namelist`        | Scaffold division/ship/air namelists for a TAG                       |
| `/open-pr`             | Create a draft PR or update an existing PR                           |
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

`disable-model-invocation: true` marks skills that run only on explicit request.
