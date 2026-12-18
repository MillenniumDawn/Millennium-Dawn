---
name: additional-income
description: 'Wire a country-specific income or expense stream into the MD money system: calculation block, hidden tooltip idea, loc key, and granting effect. Use when asked to add an income or expense stream, e.g. "/additional-income GRE golden_visa income".'
---

Arguments: $ARGUMENTS, as `TAG stream_name [income|expense]`. Ask for anything missing.
Also ask what activates the stream (focus, idea, flag), whether it is GDP-scaled or
flat, its display name, and which focus, decision, or event grants it.

## 1. Register and calculate the stream

In `common/scripted_effects/00_money_system.txt`, check `set_money_stream_gate`.
Add `original_tag = TAG` to its `OR` if absent. Unlisted tags skip the country-specific
calculation every week.

In `calculate_additional_income_rate` or `calculate_additional_expense_rate`, add the
inner `if` to the country's existing branch. Check both gated income chains. If no
branch matches, add an `else_if` to the country-specific chain after the gate:

```
else_if = {
	limit = { original_tag = TAG }
	if = {
		limit = { has_idea = TAG_stream_name_money }
		set_variable = { TAG_stream_name_income = { value = gdp_total multiply = 0.003 } }
		add_to_variable = { additional_income_rate = TAG_stream_name_income }
	}
}
```

- Income adds to `additional_income_rate`. Expense uses a `_expense` variable and adds
  to `additional_expenses_rate`.
- The value is GDP-scaled as above, or flat: `set_variable = { TAG_x_income = 0.500 }`.

## 2. Hidden idea

In the country's idea file, in its `hidden_ideas` block (add the block if missing):

```
hidden_ideas = {
	TAG_stream_name_money = {
		allowed_civil_war = { always = yes }
		modifier = {
			custom_modifier_tooltip = additional_income_TAG_stream_name_TT
		}
	}
}
```

Use `additional_expense_TAG_stream_name_TT` for an expense. Do not add
`allowed = { always = no }` or an empty `on_add`.

## 3. Localisation

In `localisation/english/MD_money_l_english.yml`, beside the existing entries:

```
 additional_income_TAG_stream_name_TT: "$$[?TAG_stream_name_income|+3] from §YDisplay Name§!\n"
 additional_expense_TAG_stream_name_TT: "$$[?TAG_stream_name_expense|-3] from §YDisplay Name§!\n"
```

`|+3` formats income and `|-3` formats an expense. Keep the trailing `\n`.

## 4. Grant the idea

In the effect that unlocks the stream:

```
add_ideas = TAG_stream_name_money
```

Add `remove_ideas = TAG_stream_name_money` wherever the stream should stop. The
calculation checks the same idea so removing it stops both the payment and tooltip.

## Report

Confirm the tag is in the gate and the calculation reads the right condition. On a
fresh campaign, check the weekly total and tooltip before and after activation and
removal. Report any checks not run.
