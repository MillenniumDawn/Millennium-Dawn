---
title: Developer Content Review Guide
description: Quality guidelines and checklist for reviewing Millennium Dawn content before submission
---

Use the sections that apply to your change before requesting review. Check the whole
affected file for repeated problems, not just a sample of new content.

> **Supporting Resources:**
>
> - [Focus Tree Lifecycle Checklist](/dev-resources/focus-tree-lifecycle-checklist/)
> - [Code Stylization Guide](/dev-resources/code-stylization-guide/)
> - [Code Resource](/dev-resources/code-resource/)
> - [New General Guidelines](/dev-resources/new-general-guidelines/)
> - [Dynamic Modifiers](/dev-resources/dynamic-modifiers/)
> - [Claude Code Skills](/dev-resources/claude-code-skills/)

---

## Developer Expectations

These are baseline expectations for all developers on the team:

- **Communicate in English.** All Discord and internal communication must be in English, even between native speakers of the same language. Your work may outlast you, and others need to understand it.
- **Always commit and push your work.** There is no acceptable reason for leaving code only on your local machine. Push regularly so the team has access to your progress.
- **Complete your assigned project first.** New developers are assigned an initial project. Complete it before proposing new content. Tag a lead if you need a project assignment.
- **Get your draft approved before coding.** Focus trees require a presentable draft (use [Diagram.net / draw.io](https://app.diagrams.net/) or similar) approved by a mentor or lead developer before you begin coding. See the [Focus Tree Lifecycle Checklist](/dev-resources/focus-tree-lifecycle-checklist/) for the full process.
- **Localize everything before starting new work.** All projects must be fully localized before you move on. Half-localized content looks unfinished and will not be accepted.
- **Ask when in doubt.** If you are unsure about a content decision, ask a lead developer or Council Member before proceeding.
- **Review your own content first.** Complete this checklist and the standards in the [Code Resource](/dev-resources/code-resource/) before requesting a lead review.
- **Read the [Focus Tree Design Principles](/dev-resources/focus-tree-design-principles/).** Familiarize yourself with the design philosophy for branch structure, pacing, and player choice.
- **Set up your environment.** Run `python3 tools/dev_setup.py` after cloning to install pre-commit hooks and tool dependencies. See the [Git Setup & Usage Guide](https://github.com/MillenniumDawn/Millennium-Dawn/blob/main/CONTRIBUTING.md#one-command-setup) for full instructions.

---

## Content Guidelines

### Economic Guidelines

- **Does the reward charge once for everything it grants?**
  Use [Building Effects](/dev-resources/scripted-effects-reference/#building-effects)
  for slots, prices and combined charges. Charge for equipment and manpower too.
  Check [recurring payments](/dev-resources/scripted-effects-reference/#country-income-and-expenses)
  against the weekly total and its tooltip.

- **Do all trade opinion effects have a supplementary effect?**
  Trade opinion on its own is a shallow effect. Always pair it with something meaningful.

- **Are there any "changes" in budget laws (social spending, healthcare, etc.)?**
  Budget law changes alone are shallow filler effects. Add more effects to support the law change. Strive for something unique in each effect.

- **Is gaining more building slots/economic benefits possible than the generic tree?**
  The generic tree is the baseline for all economic effects. If your tree provides fewer benefits than the generic tree, it is likely too shallow. Revisit it and ensure it meets or exceeds the generic tree.

- **Have I adjusted the starting economic situation for the country?**
  You have free reign to change debt, treasury, national spirits, budget, etc. The only exception is starting factories, these are set to match IRL GDP PPP and must not be changed.

### Political Guidelines

- **Were all the parties founded before January 1st, 2000?**
  Any party founded after that date must be hidden until created through a unique circumstance (e.g., an economic crash creating AKP in Turkey) or a trigger for its founding year.

- **Have I added custom traits to all leaders?**
  Add at least two traits per leader, with at least one providing an effect or modifier. Ensure the trait is relevant to the leader.

- **Is my content politically neutral and unbiased?**
  All content should be as objective and factual as possible. Keep things politically neutral.

- **Do party names, descriptions and icons appear in the politics view?**
  Check [the hooks and generic icon fallback](/dev-resources/scripted-effects-reference/#adding-subideology-parties)
  at startup and after any identity change.

- **Are the tree paths well-balanced against one another?**
  Give each path and idea a distinct advantage and drawback. Check that changing
  currency or alliances does not leave the player worse off in every respect.

- **Does every event option carry a trade-off?**
  If a player would pick the same option every time, the event is not a choice. The usual offender is a permanent bonus paid for with a one-time cost, set against an option that only gives a little political power or stability. A do-nothing option is filler.

- **Do the party names follow one format?**
  Every party slot the country uses should follow the same name and description format. Do not mix native names, English translations, abbreviations, and generic labels.

- **Are the paths plausible or relevant to the nation?**
  Ensure fictional or implausible content is locked behind a game rule (e.g., Scythia with Ossetia).

- **Is the focus tree path linear?**
  Avoid railroaded content. Millennium Dawn is a sandbox, ensure players have choices and dynamics within their game.

- **Do effects from my country's content to another nation come from an event/choice?**
  Most permanent effects targeting another nation should come from an event. Give the target player agency to respond.

- **Have I added new cores?**
  Do not add cores for free at game start. Cores represent whether a population reasonably wishes to join a nation. Create a mechanic for gaining cores. Without an integration system, require at least 80% compliance for states being cored. You can implement this via a decision or focus.

- **Have I added flavor events?**
  Aim for 10 to 15 per country. For narrative trees, about one event tie-in per
  eight focuses is a useful check on pacing.

### Variety Guidelines

A tree can be perfectly balanced and still feel formulaic. These questions catch reward-shape repetition that the balance questions miss. When reviewing a tree, cross-check it against a reference tree known for variety (Iran, `05_iran.txt`, or Spain, `05_spain.txt`) rather than judging it in isolation.

- **Does one reward shape make up the whole reward too often?**
  A variable increase can accompany a building, resource, event or idea swap. If
  more than about 20% of focuses give only a log, tooltip and variable increase,
  look for rewards that change what the player can do.

- **Is the same reward block copy-pasted verbatim?**
  No `completion_reward` or `ai_will_do` block should repeat byte-for-byte across a branch. The same `variable = number` line appearing ten or more times with only the variable name changing is copy-paste, not design.

- **Do mutually exclusive forks differ in reward _kind_, not just magnitude?**
  A fork where sibling A adds 0.02 and sibling B adds 0.01 of the same variable is a fake choice. Real forks trade a building for a resource, an idea swap for an event, a stability gain for a drift. If the only difference between two paths is a number, it is not yet a choice.

- **Does the tree have a signature mechanic of its own?**
  Each tree should carry at least one bespoke modifier family, idea ladder, or scripted mechanic that no other tree shares (Iran's nuclear and missile tiers, Spain's per-culture opinion engine, Serbia's Yugoslav-confederation reunification). A tree whose only mechanic is incrementing the shared economy modifier is interchangeable with every other such tree.

- **Are there enough distinct reward categories?**
  Across the whole tree, aim for at least four distinct reward categories drawn from: dynamic modifier or variable, timed idea plus `swap_ideas`, treasury or expenditure cost, building or resource spawn, interest-group opinion, event with a player choice, country flag or bespoke mechanic, decision-category unlock, army or tech unlock. A tree hitting only two or three categories is formulaic regardless of size.

- **Do capstone and terminal focuses deliver something new?**
  A branch endpoint should unlock a decision category, release a subject, fire a defining event, or grant a bespoke idea, not just a bigger number of a variable the branch already used.

- **Do political forks differ mechanically?**
  Each political path should route to its own ideas, mechanics, or events, not just tick a different popularity up. Political focuses that only do `add_popularity` plus an economy bump are placeholder-grade. A `generic`-named political focus ID is a red flag that the branch leans on the shared minor-nation scaffold for its identity.

### Visual Appearance

- **Is there a focus icon in every spot?**
  Ensure no focus is missing its icon.

- **Are there focus filters for every focus?**
  All focuses should have `search_filters` defined.

- **Do I display the potential effects of an event in a focus?**
  Where a focus triggers events, use tooltips to indicate what may happen.

- **Are there too many meme GFX?**
  Use no more than one meme GFX in the content (e.g., wojaks, trollface).

- **Are there any tooltips or code language strips that need to be added?**
  Everything player-facing must be localised.

- **Does each custom tooltip state a mechanic?**
  A custom tooltip should say what happens: a chance, a cost per partner, a hidden value. Background, motives, and "this may cause problems" warnings belong in the description.

- **Are there blank gaps in the reward tooltip?**
  `swap_ideas` already ends its tooltip with a blank line, so a `newline = yes` right after it leaves a large gap. `add_ideas` and `add_timed_idea` do not end with one and need the `newline = yes`.

- **Do any prerequisite lines cross another focus or a mutually exclusive marker?**
  Place a child of a fork's parent beside the fork, not under the gap between its sides.

- **Does a decision unlock open something usable?**
  A focus that unlocks decisions should name them in its tooltip, and at least one should be available soon after. Explain what the decisions do in the category description.

- **Has the localisation been spell-checked and grammar-checked?**
  All English grammar rules apply. Titles should be capitalised properly with consistent spelling and punctuation. Trees with significant grammar or spelling issues will not be accepted for merge until corrected.

- **Is there any localisation showing up as non-localised?**
  Ensure there are no unlocalised strings. Focus descriptions must not be blank or re-use the focus name. All starting national spirits must have descriptions.

  **Do national spirits with cancel clauses have explanations?**
  Ensure all national spirits that can be cancelled by specific in-game conditions have an explanation. Reference any starting Iranian or Libyan spirit, or paste this at the end of your description for a national spirit: \n§W--------------§!\nThis national spirit will be §RRemoved§! if (Insert your condition here). Furthermore, use reference localization keys to keep it future proof. For instance if you want Civilian Factories mentioned in your condition, use $industrial_complex$ in your description.

- **Is the use of custom focus icons moderated?**
  Do not use custom focus icons for every other focus. Reserve them for major focuses (parties, key decisions, etc.).

### Military Guidelines

- **Have I redone/expanded the officer corps for my nation?**
  This is optional. Check new advisors against the available branches of service.

- **Have I updated my nation's Order of Battle (OOBs)?**
  If so, use well-documented resources. Do not give your nation equipment they would not have historically.

- **Have I created name lists for my country?**
  Name lists add immersion. Reference the Libyan or Japanese name lists for examples.

- **Have I added new generals?**
  Follow the [New General Guidelines](/dev-resources/new-general-guidelines/). This is a standard process. If you have questions about the number of generals for your country, consult the team.

### AI Guidelines

- **Have I created AI game rules?**
  Give players a choice of AI paths and check what happens if they select none.

- **Have I added AI rules to my focus tree?**
  Add basic AI logic to prevent the AI from making self-destructive choices.

- **Have I added AI strategies to guide the nation?**
  Create AI strategies to help the AI respond to conditions from your content. This makes the game feel more alive.

- **Have I used `add_ai_strategy` in any effect?**
  Do not use `add_ai_strategy` in effects. It is harmful to AI performance. Consult the AI team if you need assistance.

- **Do all events targeting another nation have AI weighting?**
  Weigh the response by the target's opinion, influence where applicable, and the
  value the choice changes. A flat weight ignores the situation.

- **Have I added AI to any GUIs/mechanics I have made?**
  Ensure the AI can interact with any GUIs you create. Add game rules for AI interaction where applicable.

### Miscellaneous Guidelines

- **Have I added my nation to the bookmarks screen?**
  Leave bookmark additions to the leads after merge into `main`.

- **Is your tree at least the same size as the generic one?**
  Count the current generic tree before comparing it with the new tree.

- **Have I added cosmetic tags to my content?**
  If so, ensure the cosmetic tag is dropped when no longer applicable (e.g., Germany becomes the German Empire, then loses it upon becoming a democracy again).

- **Have I added additional countries/tags to my nation's content?**
  New tags require: an Order of Battle, name lists, political structuring, starting laws, and a historically accurate starting leader.

- **Have I added ribbons/custom achievements?**
  These are optional but encouraged. Achievements are challenge runs; ribbons are minor or strategic goals. These can be added at any point and are not required during initial review.

- **Have I ensured no errors related to my content in the error.log?**
  Check the error log for any errors related to your nation. Keep the error log clean.

- **Is my content well-researched?**
  Ensure your content is thoroughly researched. Do not cut corners.

- **Is my content easy to understand?**
  If you need to explain how your content works outside of the in-game tooltips, the design needs improvement. Content should be understandable from its descriptions alone.

- **Have I playtested this?**
  Playtest your content at least twice before requesting a review.

- **Have I reviewed my content?**
  Review your content at least twice before requesting a review.

- **Have I listed the player-facing changes in `Changelog.txt`?**
  Follow the [Changelog Guide](/dev-resources/changelog-guide/). Skip this check for internal work.

- **Have I reviewed my pipeline?**
  Review the CI pipeline to ensure it has either succeeded or any errors are acknowledged and explained.

---

## Code Guidelines

- **Is my code neatly tabbed?**
  Ensure consistent tab indentation throughout. See the [Code Stylization Guide](/dev-resources/code-stylization-guide/) for the formatting standard.

- **Do all effects have a log?**
  Log focus rewards, decisions and event options that run effects. Dismiss-only
  options need no log. Follow the [event examples](/dev-resources/code-stylization-guide/#events).

- **Does each flag record something the game cannot already answer?**
  Check before adding one. A result variable already says which option was picked and
  that the choice is settled. An array already says who joined. A yearly event block
  already runs once. Remove any flag that repeats them.

- **Is the system in one file per folder?**
  Keep one events file, one decisions file, one scripted effects file and one English
  localisation file for each system. Use section comments instead of a file for each feature.

- **Is recurring work done once?**
  Use one monthly pulse for the system, with one loop over its array. Avoid hidden events
  that only wait or pass a choice along, and avoid per-country `on_monthly` blocks.

- **Did I leave working files in the PR?**
  Remove playtest checklists, debug notes, status notes and design write-ups of your system
  from `docs/` and `.claude/`. Notes go in the PR or issue, and the code explains the system.
  Update or delete any page your change makes stale.

- **Do all my focuses have `ai_will_do`?**
  If not, add them.

- **Do I have empty `allowed`/`available`/`cancel`/`bypass` or any other trigger set?**
  Delete empty trigger blocks. They are bloat and do not benefit the mod.

- **Am I using `relative_position_id`?**
  All focus trees must use `relative_position_id`. This makes it easier to rework and expand content.

- **Are any references to the tag capitalised?**
  All tags should be capitalised, including at the start of script IDs (e.g., `SPR_focus_name_here`).

- **Do focuses that spend treasury have a bankruptcy guard in `ai_will_do`?**
  A focus whose reward spends real treasury needs a `factor = 0` modifier in `ai_will_do` conditioned on `has_active_mission = bankruptcy_incoming_collapse`, plus `FOCUS_FILTER_EXPENDITURE`. The gate is the reward's money cost, not the focus `cost` field, which is completion time. Focuses that spend nothing or raise revenue do not get the guard. This is an AI-only measure, placing the guard in `available` would incorrectly block the player as well. See [Search Filters](/dev-resources/search-filters/) for the spending thresholds.

- **Are `custom_effect_tooltip` + `effect_tooltip` + `for_each_scope_loop` duplicated?**
  When a tooltip describes effects applied to every member of an array, use `tooltip = TT_ALL_*` inside the `for_each_scope_loop` instead. Duplicating the same logic in `effect_tooltip` and the loop causes double-evaluation and is a known performance anti-pattern. See the [Code Stylization Guide](/dev-resources/code-stylization-guide/) for the performance tip.
