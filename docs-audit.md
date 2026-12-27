# Docs content audit

The [original June 2026 audit](https://github.com/MillenniumDawn/Millennium-Dawn/blob/6ad4276d91359699177966def824c06bf83a1f08/docs-audit.md)
records the findings and earlier fixes. Its counts and line numbers describe that
checkout, not the current game.

## F2. US guide needs a campaign check

The US content team should check [the guide](docs/src/content/countries/united-states.md)
against a fresh 2000 campaign before rewriting it. The original claim that ten
spirit names were invented is incorrect.

- Ten of the eleven listed names match English localisation. The starting history
  uses `regulated_immigration` (Regulated Migration), not Heavily Regulated
  Migration. Separate national spirits from laws, including the nuclear policies.
- [US history](history/countries/USA%20-%20USA.txt) sets Western support to 63%,
  split across slots 1, 2 and 3 at 27%, 32% and 4%. The guide's two leading
  shares alone total 79.5%. Check the politics view after initialization.
  `add_up_party_totals` in `common/scripted_effects/00_MD_politicsview_scripted_effects.txt`
  scales parties to their outlook. Do not equate party and coalition support.
- History initializes treasury at 200, debt at 5857.642 and investments at 400
  (billions). The guide shows 187, 8033 and 405. Check startup effects and the
  first displayed values before changing either the infobox or prose.

## Resolved questions

- F1: The [changelog guide](docs/src/content/resources/changelog-guide.md) links to
  the event conventions in the code style guide.
- F3: The [diary template](docs/templates/dev-diary-template.mdx) lives outside
  the published collection.
- F4: [Spending guards](.claude/docs/search-filters.md#bankruptcy-guard) belong in
  `ai_will_do`, not `available`. `tools/validation/validate_focus_tree.py` checks
  the reward's spending, not focus duration. There is no pending player lockout decision.
- F5: `docs/src/pages/countries/index.astro` marks WIP entries on the country grid.
- F6: `docs/scripts/markdownlint-em-dash.cjs` exempts country pages and dev diaries.
  Extending lint to those collections would be a policy change, not a failed check.
