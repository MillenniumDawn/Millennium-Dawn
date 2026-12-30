---
name: standardize
description: Standardize or reformat a mod script by path, including indentation and spacing fixes.
---

File: $ARGUMENTS

Steps:

1. Match `.txt` files by the path routes in [standardize_api.py](../../../tools/standardization/standardize_api.py).

   | Command      | Path                                                                                                  |
   | ------------ | ----------------------------------------------------------------------------------------------------- |
   | `focus`      | `common/national_focus/`                                                                              |
   | `event`      | `events/`                                                                                             |
   | `decision`   | `common/decisions/`, including `categories/`                                                          |
   | `idea`       | `common/ideas/`                                                                                       |
   | `mio`        | `common/military_industrial_organization/`                                                            |
   | `technology` | `common/technologies/`                                                                                |
   | `history`    | `history/`                                                                                            |
   | `indent`     | `common/ai_equipment/`, `common/characters/`, `common/scripted_effects/`, `common/scripted_triggers/` |

   Use `localisation` explicitly for English `.yml` files under `localisation/english/`. The in-memory router and validator only cover script files. Ask for the type when the path is ambiguous.

2. Preview from the repo root. The command overwrites the input when `-o` / `--output` is omitted. Use `-b` / `--backup` for an in-place backup or `-v` / `--verbose` for details.

   ```bash
   python3 tools/standardization/standardize.py decision "common/decisions/05_HKG_decisions.txt" --output /path/to/scratch/HKG.txt
   python3 tools/standardization/standardize.py localisation localisation/english/example_l_english.yml --mod-root /path/to/mod --output /path/to/scratch/example_l_english.yml
   ```

   `--mod-root` overrides localisation's root detection. Use focus's `--check-naming` only when enforcing `TAG_snake_case` for country-specific `MODIFIER` names across the whole file.

3. Review the preview before applying it. See the [decision layout and effect logging rules](../../../docs/src/content/resources/code-stylization-guide.md#decisions) and the [formatting-only review workflow](../../../tools/standardization/README.md#integration-with-development-workflow). History can reorder startup statements inside dated blocks. Decision standardization can add logs, remove empty or log-only blocks, and rewrite the root AI weight key. For a formatting-only change, keep script tokens, comments, and their order.

4. Report formatting, content changes, and unresolved warnings.
