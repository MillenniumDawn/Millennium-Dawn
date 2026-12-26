# Content Review Checks

Use the applicable sections of the [team checklist](../../docs/src/content/resources/content-review-guide.md).
Read [New General Guidelines](../../docs/src/content/resources/new-general-guidelines.md)
only for commanders and advisors. Compare focus variety with Iran or Spain, not
just the changed branch.

Sweep the full affected file for these patterns. Confirm each match in context:

- Pricing: trace `skip_payment` and each helper's charge. Check double charges,
  split treasury lines, missing costs and raw construction against
  [Building Effects](../../docs/src/content/resources/scripted-effects-reference.md#building-effects).
- Focuses: check spending against [the bankruptcy guard](search-filters.md#bankruptcy-guard),
  and spacing and crossings against [Reward tooltips and Layout](focus-tree-reference.md#reward-tooltips).
- Events: check option balance and situation weights in `event-reference.md`.
  Trace opinion, influence and the value being changed. Watch for a proxy that
  makes the sensible response impossible.
- Presentation: resolve all referenced tooltip, idea and modifier keys in English,
  not just new keys. For party changes check [hooks and sprites](party-loc-reference.md).
- Dynamic modifiers: trace reachable paths to the first add. Check whether
  another path already adds the same modifier before flagging a missing guard.
- New tags: follow history to the actual OOB, laws, leader and
  [name lists](namelist-reference.md). Check branch chiefs against the roster.
