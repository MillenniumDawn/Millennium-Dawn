# Contributing to Millennium Dawn

Thank you for your interest in contributing to Millennium Dawn! This file is a pointer to the team docs. The full guides live on the [documentation site](https://millenniumdawn.github.io/Millennium-Dawn/).

## Quick Links

| Guide                                                                                                                        | What it covers                                                                                    |
| ---------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| [Developer Setup Guide](https://millenniumdawn.github.io/Millennium-Dawn/dev-resources/developer-setup/)                     | Prerequisites, cloning, pre-commit hooks, dev tools, VSCode, day-to-day workflow. **Start here.** |
| [Contributing Guide (Docs Site)](https://millenniumdawn.github.io/Millennium-Dawn/dev-resources/contributing/)               | Docs site setup, `bun run dev`, content conventions, link rules, the docs CI pipeline.            |
| [Code Stylization Guide](https://millenniumdawn.github.io/Millennium-Dawn/dev-resources/code-stylization-guide/)             | Formatting and code structure for HOI4 script files.                                              |
| [Content Review Guide](https://millenniumdawn.github.io/Millennium-Dawn/dev-resources/content-review-guide/)                 | Quality checklist and developer expectations.                                                     |
| [Focus Tree Design Principles](https://millenniumdawn.github.io/Millennium-Dawn/dev-resources/focus-tree-design-principles/) | Branch structure, pacing, choices.                                                                |
| [Git Workflow](https://millenniumdawn.github.io/Millennium-Dawn/dev-resources/git-workflow/)                                 | Fork workflow, branch naming, commits, PRs.                                                       |
| [AI Modding Guide](https://millenniumdawn.github.io/Millennium-Dawn/dev-resources/ai-modding-guide/)                         | Setting up local AI models for development.                                                       |

## One-Command Setup

Install the latest stable patch of Python 3.14 or 3.15 and activate your Python environment.

```bash
python tools/dev_setup.py          # install hooks and Python tool dependencies
python tools/dev_setup.py --check  # verify environment
python tools/dev_setup.py --docs   # also install Node.js + Bun for docs site work
```

See the [Developer Setup Guide](https://millenniumdawn.github.io/Millennium-Dawn/dev-resources/developer-setup/) for the full walkthrough.

## Types of Contributions

| Area                     | Examples                                            |
| ------------------------ | --------------------------------------------------- |
| Focus Trees              | New trees, branch reworks, prerequisite fixes       |
| Events & Decisions       | Event chains, decision categories, triggered events |
| Ideas & National Spirits | New ideas, modifier tuning, icon assignments        |
| AI & Balance             | Strategy plans, equipment variants, stat tweaks     |
| Localisation             | English string fixes, tooltip accuracy              |
| Graphics                 | Portraits, focus icons, event pictures, 3D models   |
| Map & History            | State boundaries, country history, OOBs             |
| Documentation            | Docs site content, guides, tutorials, dev diaries   |
| Tooling                  | Python scripts, CI improvements, pre-commit hooks   |
| Bug Fixes                | Crash fixes, trigger errors, typos                  |

Non-English localisation is managed through [Paratranz](https://paratranz.cn/projects/millennium-dawn). Do not submit translations directly.

## AI Policy Summary

The use of AI tools is permitted provided you follow the AI stylization guide. The full policy is on the [Developer Setup Guide](https://millenniumdawn.github.io/Millennium-Dawn/dev-resources/developer-setup/). The short version:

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
- **Accountability**:
- Any code that the AI generates, you own, so you are responsible for any issues that may arise from the utilization of this technology.
- **Attributions**:
  - Any "Claude" or "Codex" attributions must be removed and the commit must be signed by you.
    - This includes the following:
      - "Generated with" footers.
      - Co Authored by trailers
      - Links to Claude sessions

The entire point of this is that you are the owner, author, and creator. If you are unwilling to do that then your contributions are not welcome here at Millennium Dawn.

## PR Expectations

- Keep PRs focused on a single feature or fix when possible.
- Pull Request descriptions need to be straightforward and to the point. Do not waffle about the why or how. We need to know what was broken and what the fix is.
- List only player-facing changes under the current version in [Changelog.txt](./Changelog.txt). Skip internal-only PRs. See the [Changelog Guide](https://millenniumdawn.github.io/Millennium-Dawn/dev-resources/changelog-guide/).
- Add yourself to [AUTHORS.md](./docs/src/content/misc/authors.md) if this is your first contribution.
- CI validation must pass and a team leader must approve before merge.
  - CI validation includes all validation and linters that exist within the framework under the Coding Standards and Validations.

## What We Will Not Accept

- PRs that only reformat or restructure existing code without a functional reason.
- Machine-translated localisation (we utilize Paratranz for our translation projects.)
- Content that violates Paradox Interactive's Terms of Service.
- Large, unfocused PRs that touch many unrelated files. Break them up.
- Code that is from other mods without documented consent from the other mod teams.
- Graphics that are copyrighted without proper documented consent form their owners.

## Resources

- [Documentation Site](https://millenniumdawn.github.io/Millennium-Dawn/) — all guides, tutorials, and reference docs
- [Discord](http://discord.gg/millenniumdawn) — team communication
- [Git & GitHub Desktop](https://millenniumdawn.github.io/Millennium-Dawn/dev-resources/md-git-resources/) — install GitHub Desktop and clone the mod
- [tools/README.md](./tools/README.md) — dev tools directory layout

---

For questions, join the [Discord](http://discord.gg/millenniumdawn) or open an issue on our GitHub issue tracker.
