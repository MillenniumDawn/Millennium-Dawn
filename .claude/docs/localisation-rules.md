# Localisation Rules

## Language and encoding

- Edit and review English only. Non-English files are expected to diverge while
  translation is deferred. Do not modify them or report missing, stale, or mismatched
  keys relative to English.
- `.yml` files are UTF-8 with BOM. The first line is `l_english:` with no leading
  whitespace. Keys take one space of indentation, never tabs, and every key in a file
  uses the same indentation.
- All localisation for one country goes in `MD_focus_TAG_l_english.yml`. Do not split by
  subsystem. Create a separate file only for a cross-country mechanic no country owns
  (`MD_NATO_events_l_english.yml`, `MD_tooltips_l_english.yml`).

## Keys

- No trailing version number: `key: "value"`, not `key:0 "value"`.
- The key mirrors the script id: `ID` and `ID_desc`. Events use `ID.t`, `ID.d`, and
  `ID.a`, `ID.b`, and so on for options.
- Every new focus, decision, event, idea, MIO, or subideology needs its keys. The
  exception is an AI-only decision, which takes none (`decision-reference.md`).
- One definition per key per file. A later duplicate silently wins.
- Escape inner double quotes: `"He called it \"important\""`.
- Every `[Foo.GetBar]` or `[my_var]` must be a real getter or a set variable. A missing
  one renders empty or as the literal token.
- Scope keywords are uppercase: `[ROOT.GetName]`, `[FROM.GetName]`, `[THIS.GetName]`.
- No placeholder values such as `TODO`. Write the real text.

### Idea name collisions

An idea's `name = X` makes the game read `X` for its name and `X_desc` for its
description. If a focus, decision, or other idea also uses `X`, one string overrides the
other. Pick a `name = X` nothing else uses, even when the display text matches.

## Writing style

- Grammar first: subject-verb agreement, punctuation, complete sentences.
- Be concise. Every sentence carries real information. No sentences that restate the
  title.
- No em dashes in player-facing strings, and no spaced en dash ( – ) standing in for
  one. Use a period when the clause stands alone, a comma for a participial phrase, or a
  colon to introduce a list or requirement. Unspaced en dashes in ranges and compounds
  (1998–1999, ASML–USA) are fine, and so is a spaced dash inside an official name.
- No `...` in descriptions or tooltips. No all-caps for emphasis.
- Hyphenate only compound modifiers before a noun ("pro-Western government").
- Capitalize proper nouns, party names, ideology groups, and in-game concepts such as
  Political Power and Stability.
- Use a real apostrophe, not a backtick. Use Latin letters, not Cyrillic lookalikes.
  English files hold English text only.
- Replace every copied country name, demonym, and culture reference.
- Keep lore in past or present tense and option buttons action-oriented.
- Verify durations, percentages, currency, and other mechanical claims against the
  actual effects and triggers. Do not repeat modifier values the modifier tooltip
  already shows.

### Description voice

- Write focus, event, decision, and idea descriptions from inside the setting. Give the
  reader a reason to care: a place affected, a problem people face, or a choice with a
  cost. Use a detail particular to the country or situation instead of generic praise.
- Do not address the player as `you` or tell them what to click. Use `we` and `our`
  when the country speaks, or name the people or institutions involved. Changing
  `you will build` to `we will build` does not make a tooltip into a story.
- Leave numerical effects and requirements to tooltips or required spirit footers.
  Tutorial tooltips can address the player directly when giving instructions. Event
  options should still read as actions.

Avoid: “You will upgrade the railway to Trondheim and improve supply.”

Prefer: “Freight and passenger trains share the climb over Dovrefjell. One late train
can throw off the timetable all the way to Trondheim.”

### Preserve dynamic text

When polishing values, keep formatting and substitution tokens byte for byte:
`§Y...§!`, `£icon`, `\n`, `[scope.Getter]`, `[?var|format]`, `[!trigger]`, and
`[scripted_loc]`. A prose edit must not change the mechanic or break a getter.

`[?my_flag:days_left]` and `[?my_flag:days]` show a timed country flag. They always show 0
for a global flag, with or without `global.`. State flags are untested, so check one in
game. Use the flag's own name, not the key's.

Write getters in their documented spelling from
`resources/documentation/loc_objects_documentation.md` (`GetNameWithFlag`, not
`GetNamewithFlag`). An unknown getter (`GetAdj`) renders as nothing and logs no error.
Tests cannot prove that dynamic text renders. After changing it, run the
[Localisation Smoke Checklist](loc-smoke-checklist.md).

## Color Codes

A color code is `§X`, closed by `§!`. Colors are defined under `textcolors` in
`interface/core.gfx`. Choose by meaning:

| Code | Use for                                                                                          |
| ---- | ------------------------------------------------------------------------------------------------ |
| `§Y` | a key term, proper noun, programme name, or a `[TAG.GetNameWithFlag]` getter                     |
| `§H` | a name or threshold in a spirit footer (see [Removable spirit footer](#removable-spirit-footer)) |
| `§G` | a positive outcome: a gain, a bonus, a granted capability                                        |
| `§R` | a negative outcome: a cost, a malus, or a mechanical warning                                     |
| `§W` | the `§W--------------§!` separator line in a spirit footer                                       |

- Focus titles take no color. Color belongs in the description and the tooltip.
- `§H` (Header) and `§Y` (Yellow) are the same color, `{ 255 189 0 }`. Both are correct.
  Do not churn existing text from one to the other.
- The `§0` to `§9` gradient codes are for graph series, never prose.
- A literal section sign is `§§`. A single `§` always starts a color code, even before a
  space, and floods `error.log` when the next character is not a color.
- A literal dollar sign is `$$` (`$$25 billion`, `$$[?gdp_total|1]B`). A single `$` opens a
  `$KEY$` reference, and the engine logs `Unmatched '$'` in `text.log` each time the text
  is drawn. The exception is a key a GUI element names as its `pdx_tooltip` or
  `pdx_tooltip_delayed`: GUI tooltips print `$$` as two dollar signs and do not log a lone
  `$`, so that text uses a single `$`. Text the tooltip pulls in through scripted
  localisation (`[name]`) is formatted as usual and uses `$$`. GUI `text` fields use `$$`.
- No stray character between the code and the text (`§RY` is wrong).
- Color only the term that carries the meaning, not the whole sentence. Do not build a
  per-country palette.
- Exception: text that names a color the player can see elsewhere uses the matching
  code, such as a map-mode legend.

## Subideologies

```plaintext
TAG.ideology: "£PARTY_ICON (ABBRV) - Party Name"
TAG.ideology_icon: "£PARTY_ICON"
TAG.ideology_desc: "(Dominant Ideology) - Party Name (Language: Native Name, ABBRV)\n\nDescription paragraph."
```

- The description opens with the ideology group in parentheses, then the English party
  name, then native names as `Language: Native Name` and the abbreviation.
- The body is 2 to 5 sentences on founding, orientation, history, and alignments, in
  third person. Each entry gets its own body.
- Hooks and slots: [Party Localisation](party-loc-reference.md).

## Events, ideas, and focuses

- `ID.t`: a short title, 6 to 8 words at most.
- `ID.d`: 1 to 3 sentences of context. No mechanical descriptions.
- Options read as a player action: "Provide funding", not "The government provides
  funding".
- Idea and focus names are title-cased, usually 3 to 6 words. The description says what
  it represents in 1 to 3 sentences.

### Removable spirit footer

The idea tooltip never shows a `cancel` block, so the `_desc` is the only place a player
can learn how a spirit ends. Two kinds of idea end their `_desc` with a footer:

- every starting national spirit the player can fix, and
- every visible idea with a `cancel` block (not `hidden_ideas`), wherever it is granted
  (focus, decision, event, or history).

`...last flavour sentence.\n§W--------------§!\nThis national spirit will be §RRemoved§! if we complete the §H$TAG_focus_id$§! focus."`

A spirit removed by a changing value (a `cancel` threshold, a weekly check, a variable)
gets two blocks: what drives it, then the removal condition. Model:
`PER_us_sanctions_desc` in `MD_focus_PER_l_english.yml`.

`...last flavour sentence.\n§W--------------§!\nThese bonuses depend on keeping our army lean. Every division we deploy counts toward the §H500K§! manpower limit.\n§W--------------§!\nThis national spirit will be §RRemoved§! if we have more than §H500K§! manpower in divisions in the field."`

- Vocabulary: `will be §RRemoved§!`, `will §GImprove§!`, `will §RWorsen§!`, `will never be §RRemoved§!`. Use `§RRemoved§! and replaced by <short label>` when a swap target is neither clearly better nor a tier of the same chain.
- Sources: `the §H$focus_id$§! focus`, `the §H$decision_id$§! decision`, `§H<threshold>§!` for variables and `cancel` thresholds. State a `cancel` condition in player terms that match the trigger exactly (`more than §H500K§!` for `size > 500000`). Events fired by a focus name the focus, not the event.
- Up to three sources: list them all. More: name the branch by its root focus (`in the §H$root_id$§! branch`) or the theme with up to three `such as` examples.
- Tiered chains get the footer on every tier. The last tier before removal says `will be §RRemoved§! by the next ...`. Chains that improve but never clear say `will never be §RRemoved§!` plus what still changes.
- No footer for anything nothing ever changes: permanent spirits, the economy and military-branch dynamic modifiers (`TAG_economy_modifier`, `TAG_artesh_modifier`), positive flavour spirits, hidden ideas. A dynamic modifier qualifies only when it has penalties and a focus, decision, or event removes or improves it.
- First person collective, no em dashes. Footers follow the Iranian spirits and use `§H` for names and thresholds.

## Typos and prose warnings

Check [typo-watchlist.md](typo-watchlist.md) when reviewing localisation.

`validate_localisation.py` warns on these. They are review prompts, not automatic
rewrites:

- `loc-repeated-word`: the same word twice in a row. Names and deliberate speech can be
  valid.
- `loc-tripled-letter`: three identical letters in a lowercase word.
- `loc-placeholder`: a value that is only `TODO`, `TBD`, `TDA`, `WIP`, or `PLACEHOLDER`.
- `loc-dangling-description`: a description that ends without punctuation on a word
  like `the`, `of`, or `with`. Event descriptions are identified by their `desc =`
  references, including `text =` in conditional `desc` blocks, not by a `.d` suffix.
  Other descriptions use `_desc`. Read the text before adding a period. A period on
  cut-off text is not a fix.

Reviewed exceptions live in `validation_config.json` under `validate_localisation`.
Every entry needs a reason. Do not exempt a whole file or a placeholder to clear a
report.
