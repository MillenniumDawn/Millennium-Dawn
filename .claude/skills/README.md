# Skills

Maintain project skills here. Clients advertise `name` and `description` before
loading the steps. Keep the trigger short. Link to the relevant section in
`docs/src/content/resources/` for team procedures or `.claude/docs/` for agent
references. Keep model choices in `.claude/agents/`.

Run `python3 .claude/check_skills.py` from the repo root to check names,
descriptions, local file references and unlisted `.claude/docs/` files. For clients that discover `.agents/skills/`,
run it with `--link` once per checkout. This links the whole directory, including scripts and references,
without tracking a symlink in Git. It saves an existing directory as
`.agents/skills.backup` and refuses to overwrite a backup or redirect another link.
Review local differences before switching. Reload the client's skills afterward.

| Skill                  | What it does                                                      |
| ---------------------- | ----------------------------------------------------------------- |
| `/add-leader`          | Scaffold generals, field marshals, and admirals for a TAG         |
| `/additional-income`   | Wire a country income/expense stream into the money system        |
| `/adversarial-review`  | Edge-case hunt over a diff or file (what could go wrong)          |
| `/audit`               | Full pre-merge review via parallel reviewer agents                |
| `/changelog`           | List player-facing changes and merge duplicate entries            |
| `/close-issue`         | Close a GitHub issue with a fix summary (explicit-only)           |
| `/content-review`      | Check content against the MD content review checklist             |
| `/country-ai-path`     | Build or standardize a country AI rule (explicit-only)            |
| `/dev-diary-mdx`       | Convert a dev-diary .docx to publish-ready .mdx                   |
| `/fix-issue`           | Pick up a GitHub issue or task, fix it, open a PR                 |
| `/lifecycle-check`     | Audit a country branch against the lifecycle checklist            |
| `/md-tick-profiler`    | Flamegraph of the daily/weekly/monthly scripted tick load         |
| `/new-focus`           | Scaffold a country focus tree file with loc stubs                 |
| `/new-namelist`        | Scaffold division/ship/air namelists for a TAG                    |
| `/open-pr`             | Create a draft PR or update an existing PR                        |
| `/overnight-ai-run`    | Compare unattended AI runs and report issues (explicit-only)      |
| `/party-names`         | Fill a country's subideology party names, descs, and hooks        |
| `/rework-brief`        | Turn a rework task into a design brief (explicit-only)            |
| `/search-filter-check` | Validate focus `search_filters` against the approved list         |
| `/spirit-removal-desc` | Append the removal footer to a TAG's starting spirit descriptions |
| `/standardize`         | Auto-standardize a mod file with the standardization tools        |
| `/test-plan`           | Generate a playthrough test plan for the branch (opt-in)          |
| `/update-claude`       | Propose instruction changes from the session (explicit-only)      |
| `/validate`            | Run the validation tools and summarize errors (explicit-only)     |
| `/warnings`            | Full untruncated issue list from one validator (explicit-only)    |

`disable-model-invocation: true` marks skills that run only on explicit request.
