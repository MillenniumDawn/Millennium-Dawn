# Focus Tree Reference

## Authoring rules

- Ids use `TAG_focus_name`. Use `relative_position_id` beyond the root.
- Include logging, `ai_will_do = { base = N }`, and the two-layer search filters
  from [Search Filters](./search-filters.md). The log belongs in a `completion_reward`
  or `select_effect` that runs something. A block holding only a log is dead. Omit it.
- Always write `cost = N`, also when it equals the default of 10.
- Omit defaults: `cancel_if_invalid = yes`, `continue_if_invalid = no`, and
  `available_if_capitulated = no`.
- No empty `mutually_exclusive` or `available` blocks, or commented-out slot markers.
- Limit permanent effects to five. Use timed ideas for additional bonuses.
- Match `available` to a reachable bypass condition. Never pair a bypass with
  `available = { always = no }`.
- A focus whose reward spends treasury needs the bankruptcy guard in `ai_will_do`. See
  [Search Filters](./search-filters.md#bankruptcy-guard). The focus `cost` is its
  duration, not a price. Never add a bankruptcy or deficit check for it.
- Check `country_exists` before targeting another country with a wargoal.
- When a focus fires an event to another country, add the `TT_IF_THEY_ACCEPT` tooltip
  pattern from `event-reference.md`.
- Focus titles carry no `§` color codes, and descriptions use only `§Y`, `§G`, and `§R`.
  See [Color Codes](localisation-rules.md#color-codes).

## Files and container

| Prefix   | Usage                                |
| -------- | ------------------------------------ |
| `00_`    | System requirements such as titlebar |
| `01-04_` | Shared and joint trees               |
| `05_`    | Country trees                        |

The prefix forces load order, so shared trees load first. Find an existing tree by
checking `tag` and `original_tag` in the `focus_tree` container's `country` block
across `common/national_focus/`. A tag in a reward does not identify the owner.
Filenames often use the country name, not its tag. Check all matches before creating
a new tree.

```
focus_tree = {
 id = greece_focus

 country = {
  factor = 0
  modifier = {
   tag = GRE
   add = 100
  }
 }

 shared_focus = USoE001

 continuous_focus_position = { x = 2350 y = 1200 }
}
```

## Property order

```
1.  id
2.  icon
3.  x, y
4.  relative_position_id
5.  cost
6.  allow_branch
7.  prerequisite / mutually_exclusive
8.  search_filters
9.  available / bypass / cancel
10. completion_reward / select_effect / bypass_effect
11. ai_will_do                  (always last)
```

```
focus = {
 id = SER_free_market_capitalism
 icon = blr_market_economy

 x = 5
 y = 3
 relative_position_id = SER_free_elections

 cost = 5

 prerequisite = { focus = SER_western_approach }
 search_filters = { FOCUS_FILTER_POLITICAL }

 available = {
  western_liberals_are_in_power = yes
 }

 completion_reward = {
  log = "[GetDateText]: [Root.GetTag]: Focus SER_free_market_capitalism"
  add_ideas = SER_free_market_idea
 }

 ai_will_do = {
  base = 1
 }
}
```

## Shared and joint focuses

A shared focus lives in one file and appears in several trees through
`shared_focus = X`. A joint focus (`joint_focus = { ... }`) also shares completion: when
one joint country completes it, it is complete for every country in its joint set.

`joint_trigger` defines the joint set. It is not a selection gate. Who can pick the
focus is still governed by `available`, `visible`, `prerequisite`, and `allow_branch`.

| Reward block                         | Fires on                              |
| ------------------------------------ | ------------------------------------- |
| `completion_reward`                  | Every joint country                   |
| `completion_reward_joint_originator` | Only the country that completed it    |
| `completion_reward_joint_member`     | Every joint country but the completer |

- All-members focus: set `joint_trigger` to the membership trigger and gate `available`
  with it too. Without `joint_trigger`, the joint set is every country whose tree
  includes the focus. For a focus in the generic tree, that is most of the world.
  `allow_branch` hides the branch but does not narrow the joint set.
- Country-specific focus: gate `available` to that country and restrict the set with
  `joint_trigger = { original_tag = TAG }`. Without it, other members still receive
  shared completion and rewards.
- Joint focuses pick a `text_icon` titlebar style matching the joint set, defined in
  `common/national_focus/00_titlebar_styles.txt`.

## Building effects

Use [Building Effects](../../docs/src/content/resources/scripted-effects-reference.md#building-effects)
for helper scopes, costs and grouped charges. Check each helper's actual payer and
`skip_payment` handling. Random helpers can show only the price. For a per-state
reward, keep the charge inside `every_owned_state`.

## Reward tooltips

- No `newline = yes` after `swap_ideas`, or a law or budget effect that swaps ideas. Its
  tooltip already ends in a blank line. `add_ideas` and `add_timed_idea` do not, so
  they keep their own `newline = yes`.
- `custom_effect_tooltip` states a mechanic the engine cannot render: a chance, a
  per-partner multiplier, a hidden variable. Background, motive, and caveats go in the
  focus description. Prefer `effect_tooltip` of the real effect over a custom line that
  paraphrases it.
- A decision unlock names the decision with
  `unlock_decision_tooltip = { decision = X show_effect_tooltip = yes }`. At least one
  target must be valid when the focus completes, or the category looks empty.

## Layout

- A prerequisite line must not cross another focus or a mutually exclusive marker. A
  child of a fork's parent sits beside the fork, not below the gap between its two
  sides.
- Render the changed area with `mcp__md__render_focus_tree` before handing back.
