"""
Check for common scripting mistakes in HOI4 mod files.

Detects mechanically-checkable rule violations:
  - threat/has_war_support/has_stability comparisons >= 1 (all are 0.0-1.0 ranges)
  - add_stability / add_war_support set to a numeric literal of magnitude 1 or
    more (both take a fraction; a variable or an expression is left alone)
  - allowed = { always = no } in country/hidden_ideas idea categories (redundant default; checked once at load, bypassed by add_ideas)
  - allowed = { tag = TAG } in country/hidden_ideas (breaks civil war split-offs; use original_tag)
  - allowed_civil_war = { always = no } in ideas (no effect, remove it)
  - cancel = { always = no } in ideas (checked hourly, never true; redundant default)
  - ai_will_do root-level factor = N (should be base = N; factor only valid in modifier children)
  - recruit_character outside the mod's history/ tree
  - Division instead of multiplication (/ 100 -> * 0.01)
  - Multiple values of a single-valued trigger (has_government, tag, original_tag,
    has_country_leader_ideology) at the same AND/NOT depth — always false (AND) or
    always true (NOT); caller meant OR = { ... } or separate NOT blocks.
  - Multiple has_idea checks from the same mutex group (e.g. intervention doctrines)
    at the same AND/NOT depth — same logic as above; only one slot can be filled at a
    time so the block is always false (AND) or always true (NOT).
  - NOT = { country_exists = TAG } alongside a TAG = { ... } scope switch in the
    same AND block — always false; caller meant OR = { ... }. Multi-statement
    NOTs (NAND) and scopes checking only flags/variables (valid on dead tags)
    are exempt.
  - Consecutive same-tag scope blocks that should be merged
  - send_embargo/break_embargo without has_dlc = "By Blood Alone" guard
  - divide_variable by a variable without a zero guard
  - Duplicate consecutive add_to_variable / add_to_temp_variable lines
  - Direct additions to or subtractions from internal faction opinion outside
    history/ and the shared faction effects
  - every_country with has_idea = X_member when a pre-built array exists
    (display_individual_scopes loops exempt -- conversion collapses their output)
  - is_in_faction = TAG (boolean trigger misused with a tag; should be is_in_faction_with)
  - has_trade_agreement_with (not a valid trigger; MD uses is_in_array = { trade_agreement_partners = TAG })
  - The trade agreement and investment treaty opinion modifiers outside
    common/scripted_effects/00_economic_effects.txt (set_improved_trade_agreement
    and set_mutual_investment_treaty apply them with the partner arrays)
  - Stat comparisons with the wrong trigger name (stability > 0.5 -> has_stability,
    has_command_power -> command_power); bare names inside variable blocks are game variables
  - Dynamic triggers inside decision allowed blocks (allowed is evaluated once at game start)
  - is_X_nation triggers in runtime contexts (available, effect, limit) — use has_country_flag = X_flag instead
  - check_variable with inline >= or <= (silently mis-parsed; use compare = ... or a strict inequality)
  - Tautological OR = { X = yes X = no } (always true; remove the OR)
  - percent_change set without a reachable change_influence_percentage = yes (silent no-op / loop-scope bug)
  - check_expr operand chained with a raw comparator symbol (greater_than > 6),
    a check_variable-style leftover; block form or a bare scalar are both valid
  - every_owned_controlled_state (does not exist; use every_controlled_state)
  - random_select_amount set to a variable/decimal instead of an integer literal
  - log = "...Focus X" / "...Decision X" / "...Event X" / a stock idea log where X
    doesn't match the enclosing focus/decision/event/idea id (copy-paste bug from
    duplicating a neighbor)
  - Country names instead of tags in logs, or a tag for a decision's state target
  - An idea on_add/on_remove log beside nothing but tooltips, which records no state
    change (warning)
  - Event AI choices that all reach factor 0 when historical focus and the
    bankruptcy mission are both active
  - hidden_trigger = { } directly inside custom_trigger_tooltip (redundant nesting)
  - Retired set_/has_ ideology country flags in runtime scripts (use ruling_party).
  - Malformed leader rotations in common/scripted_effects/*_political_leaders.txt:
    a tier that advances its counter by anything but 1, a do_not_retire guard that
    doesn't undo its own tier's increment, a gap or an undiscriminated duplicate in a
    branch's tier numbers, an always-false NOT = { check_variable = { b = 0 } }, and a
    branch counting with another ideology's leader counter. set_leader kills the
    country leader before dispatching, so every one of these hands the country a
    randomly generated leader.
  - add_to_faction = X where X is not a country (a faction name like BRICS, or a
    lowercase id) -- add_to_faction adds the ARGUMENT country to the current
    scope's faction; it takes a country tag or scope ref, never a faction name.
  - create_faction = X (deprecated; use create_faction_from_template = TEMPLATE
    for DLC compatibility)
  - NOR = { ... } (not a HOI4 trigger keyword; silently never matches)
  - is_at_war = yes/no (not a HOI4 trigger; use has_war)
  - has_opinion_modifier = { ... } (the trigger takes a single modifier ID)
  - max_iterations inside while_loop_effect (silently ignored by the engine)
  - var:x^i array-index shorthand (needs the full variable name)
  - limit as a direct child of an else block (else takes no condition, so the
    engine rejects the block and the branch never runs; the author meant else_if)
  - a log string carrying a second quoted run (a swallowed `# "comment"` closes
    the value early and the remainder parses as effects)
  - add_equipment_bonus with no name/project, or a bonus type outside
    script_enum_equipment_bonus_type -- either way the engine drops the effect
  - add_equipment_to_stockpile / send_equipment / add_equipment_production /
    add_equipment_subsidy / create_equipment_variant naming equipment that
    common/units/equipment/ doesn't define (a vanilla archetype MD renamed, or a
    miscased variant), and has_equipment / stockpile_ratio archetype /
    num_equipment@ reading such a name
  - has_active_mission / has_active_decision / has_active_timed_decision naming
    no decision (the trigger reads false forever)
  - add_opinion_modifier / add_relation_modifier naming an undefined modifier
  - a bare word inside a trigger/effect block (NOT = { my_trigger }), a
    scripted call missing "= yes" that the parser rejects
  - an else_if whose limit implies an earlier branch's limit in the same chain
    (the same statements, or a stricter > / < bound), so it never runs
"""

import os
import re
import sys
from bisect import bisect_left, bisect_right
from functools import cached_property, lru_cache, partial
from itertools import accumulate
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from shared_utils import AVAILABLE_OPEN_RE as _RE_AVAILABLE_OPEN
from shared_utils import IDENTIFIER_BLOCK_START_RE as _RE_AI_STRATEGY_BLOCK
from shared_utils import MODIFIER_OPEN_RE as _RE_AI_MODIFIER_OPEN
from shared_utils import OPTION_OPEN_RE as _RE_OPTION_BLOCK_OPEN
from shared_utils import STOCK_IDEA_LOG_RE
from shared_utils import TRIGGER_OPEN_RE as _RE_TRIGGER_BLOCK_OPEN
from shared_utils import WORD_BLOCK_LINE_RE as _RE_MODIFIER_ENTRY
from shared_utils import WORD_BLOCK_START_RE as _RE_CATEGORY

_RE_THREAT = re.compile(r"(?<!\w)threat\s*([><]=?)\s*(\d+\.?\d*)")
_RE_WAR_SUPPORT = re.compile(r"(?<!\w)has_war_support\s*([><]=?)\s*(\d+\.?\d*)")
_RE_STABILITY = re.compile(r"(?<!\w)has_stability\s*([><]=?)\s*(\d+\.?\d*)")
_RE_ALLOWED_ALWAYS_NO = re.compile(r"allowed\s*=\s*\{\s*always\s*=\s*no\s*\}")
_RE_ALLOWED_OPEN = re.compile(r"allowed\s*=\s*\{")
_RE_ALLOWED_OPEN_WB = re.compile(r"\ballowed\s*=\s*\{")
_RE_POSSIBLE_OPEN_WB = re.compile(r"\bpossible\s*=\s*\{")
_RE_ALLOWED_TAG = re.compile(r"allowed\s*=\s*\{\s*tag\s*=\s*\w+\s*\}")
_RE_ALLOWED_CIVIL_WAR = re.compile(r"allowed_civil_war\s*=\s*\{\s*always\s*=\s*no\s*\}")
_RE_CANCEL = re.compile(r"cancel\s*=\s*\{\s*always\s*=\s*no\s*\}")
_RE_AI_WILL_DO = re.compile(r"ai_will_do\s*=\s*\{[^{]*?\bfactor\b\s*=")
_RE_DIVISION = re.compile(r"/\s*(100|1000|10|50|200|500)\b")
# check_variable only accepts =, >, < inline; >= and <= are silently mis-parsed
# (no error.log entry) and the check never matches. Long form needs compare = ...
_RE_CHECK_VAR_GE_LE = re.compile(r"check_variable\s*=\s*\{[^}]*?(>=|<=)")
# check_expr operands accept block form (greater_than = { value = X }) or a bare
# scalar (greater_than = 6) -- both are valid. A raw comparator symbol chained
# after the operator keyword (greater_than > 6) is a check_variable-style
# leftover that parses silently wrong. Longest names first so alternation
# doesn't stop at a prefix.
_RE_CHECK_EXPR_OPEN = re.compile(r"\bcheck_expr\s*=\s*\{")
_RE_CHECK_EXPR_BAD_OPERAND = re.compile(
    r"\b(greater_than_or_equals|less_than_or_equals|greater_than|less_than|"
    r"not_equals|equals)\s*([><])\s*\S"
)
_RE_EVERY_OWNED_CONTROLLED_STATE = re.compile(r"\bevery_owned_controlled_state\b")
_RE_NOR = re.compile(r"\bNOR\s*=\s*\{")
_RE_IS_AT_WAR = re.compile(r"\bis_at_war\s*=\s*(?:yes|no)\b")
_RE_HAS_OPINION_MODIFIER_BLOCK = re.compile(r"\bhas_opinion_modifier\s*=\s*\{")
_RE_WHILE_LOOP_OPEN = re.compile(r"\bwhile_loop_effect\s*=\s*\{")
_RE_MAX_ITERATIONS = re.compile(r"\bmax_iterations\s*=")
_RE_DAILY_MASTERY_OPEN = re.compile(r"\badd_daily_mastery\s*=\s*\{")
_RE_MASTERY_INDEX = re.compile(r"\bindex\s*=")
# var:x^i needs the full variable name; a one-letter base is the shorthand the
# engine silently resolves to nothing.
_RE_VAR_INDEX_SHORTHAND = re.compile(r"\bvar:([A-Za-z])\^")
_RE_BUILDING_TYPE = re.compile(r"\btype\s*=\s*(\w+)")
_RE_ELSE_OPEN = re.compile(r"(?<!_)\belse\s*=\s*\{")
_RE_LIMIT_OPEN = re.compile(r"\blimit\s*=\s*\{")
_RE_LOG_MULTI_QUOTE = re.compile(r'\blog\s*=\s*"[^"]*"[^"]*"')
_RE_EQUIPMENT_BONUS_OPEN = re.compile(r"\badd_equipment_bonus\s*=\s*\{")
_RE_BONUS_OPEN = re.compile(r"\bbonus\s*=\s*\{")
_RE_BLOCK_ENTRY = re.compile(r"(\w+)\s*=\s*\{")
_RE_EQUIPMENT_BONUS_NAME = re.compile(r"\b(?:name|project)\s*=")
# Effects whose `type =` names an equipment definition rather than a building,
# a mission, or any of the other things `type` is overloaded for.
_RE_EQUIPMENT_EFFECT_OPEN = re.compile(
    r"\b(add_equipment_to_stockpile|send_equipment|add_equipment_production|"
    r"add_equipment_subsidy|create_equipment_variant)\s*=\s*\{"
)
_RE_HAS_EQUIPMENT_OPEN = re.compile(r"\bhas_equipment\s*=\s*\{")
_RE_HAS_EQUIPMENT_ENTRY = re.compile(r"([A-Za-z_]\w*)\s*[<>]")
_RE_STOCKPILE_RATIO_OPEN = re.compile(r"\bstockpile_ratio\s*=\s*\{")
# A dynamic name (num_equipment@var:x) is left alone.
_RE_EQUIPMENT_COUNT_VAR = re.compile(
    r"\b(num_equipment(?:_in_armies(?:_k)?)?)@([A-Za-z_]\w*)(?![\w:^.])"
)
_RE_EQUIPMENT_ENTRY = re.compile(r"^\t(\w+)\s*=\s*\{", re.M)
_RE_ARCHETYPE = re.compile(r"\barchetype\s*=\s*([A-Za-z_]\w*)")
_RE_ACTIVE_DECISION = re.compile(
    r"\b(has_active_mission|has_active_decision|has_active_timed_decision)"
    r"\s*=\s*([A-Za-z_]\w*)"
)
_RE_DECISION_ENTRY = re.compile(r"^\t(\w+)\s*=\s*\{", re.M)
_RE_RELATION_MODIFIER = re.compile(
    r"\badd_(relation|opinion)_modifier\s*=\s*\{[^{}]*?\bmodifier\s*=\s*([A-Za-z_]\w*)"
)
_RE_RANDOM_SELECT_AMOUNT = re.compile(r"\brandom_select_amount\s*=\s*([^\s}]+)")
_RE_BARE_INT = re.compile(r"^-?\d+$")
_RE_BARE_NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")
_RE_STAT_EFFECT_VALUE = re.compile(r"\b(add_stability|add_war_support)\s*=\s*(\S+)")
_RE_STAT_EFFECT_MATH = re.compile(r"\s*[-+*/]")
# Tautological OR covering both polarities of one trigger (X = yes / X = no) is
# always true. Captures both tokens + values; caller checks token match in code.
_RE_TAUTOLOGICAL_OR = re.compile(
    r"\bOR\s*=\s*\{\s*(\w+)\s*=\s*(yes|no)\s+(\w+)\s*=\s*(yes|no)\s*\}"
)
# percent_change is the shared temp-var argument for the whole influence-percentage
# effect family (change_influence_percentage, change_domestic_influence_percentage,
# change_current_influencer_index_percentage). Any of them counts as a consumer.
_RE_PERCENT_CHANGE_SETTER = re.compile(r"\bpercent_change\b")
_RE_CHANGE_INFLUENCE_CALL = re.compile(
    r"\bchange_[a-z_]*influence[a-z_]*percentage\s*=\s*yes\b"
)
# Country-iteration loops re-scope each pass, so loop-local temp vars are only
# valid if the invocation lives inside the same loop block.
_RE_INFLUENCE_LOOP_OPEN = re.compile(
    r"^\s*(?:every|random)_[a-z_]*country[a-z_]*\s*=\s*\{"
)
_RE_IDEAS_BLOCK = re.compile(r"^ideas\s*=\s*\{")
_RE_AVAILABLE_ALWAYS_NO = re.compile(r"\bavailable\s*=\s*\{\s*always\s*=\s*no\s*\}")
_RE_VISIBLE_ALWAYS_NO = re.compile(r"\bvisible\s*=\s*\{\s*always\s*=\s*no\s*\}")
_RE_BYPASS_OPEN = re.compile(r"\bbypass\s*=\s*\{")
_RE_DECISION_MARKER = re.compile(
    r"\bcomplete_effect\s*=\s*\{|\bfire_only_once\s*=|\bactivation\s*=\s*\{|\bdays_mission_timeout\s*="
)
_RE_FOCUS_ID_IN_BLOCK = re.compile(r"\bid\s*=\s*([\w-]+)")
_RE_COMPLETE_FOCUS = re.compile(r"\bcomplete_national_focus\s*=\s*([\w-]+)")
_RE_UNLOCK_FOCUS = re.compile(r"\bunlock_national_focus\s*=\s*([\w-]+)")
_RE_ACTIVATE_DECISION = re.compile(r"\bactivate_decision\s*=\s*([\w-]+)")
_RE_FOCUS_ANY_BLOCK_OPEN = re.compile(
    r"^\s*(?:focus|shared_focus|joint_focus)\s*=\s*\{"
)
_RE_LOG_FOCUS_TOKEN = re.compile(r'log\s*=\s*"[^"]*\bFocus\s+([\w-]+)', re.IGNORECASE)
# Run reports key log lines on the subject tag; a display name is not unique.
_RE_LOG_TEXT = re.compile(r'\blog\s*=\s*"([^"\n]*)"', re.IGNORECASE)
_RE_DISABLED_LOG = re.compile(r"^\s*#\s*log\s*=", re.IGNORECASE)
_RE_LOG_SUBJECT = re.compile(r"\[GetDateText\]:\s*(?=\[[\w.]+\]:)", re.IGNORECASE)
# A literal before a content ID is a subject, unlike free-form diagnostic labels.
_RE_LOG_LITERAL = re.compile(
    r"\[GetDateText\]:\s*([^\[\]:]+):\s*"
    r"(?=[A-Z0-9]{3}_|\w+\.\d+\.|(?i:Focus|Decision|Mission|Event|Idea)\b)"
)
_RE_LOG_GETTER = re.compile(r"\[(\w+)\.(GetName|GetTag)\]", re.IGNORECASE)
_RE_LOG_FROM = re.compile(r"\[From\.Get", re.IGNORECASE)
_LOG_NOT_NEEDED_KEYS = {"log", "custom_effect_tooltip", "effect_tooltip"}
# "Decision <keyword...> <id>" (or "Mission ...") tolerates a chain of filler
# words before the real id: the block-name keywords (remove/complete/completed/
# timeout/cancel/add, describing which effect block logged the line), the block
# names themselves ("Mission timeout_effect X"), and, in a couple of legacy
# logs, a spelled-out "effect" after the keyword ("Decision cancel effect X"
# for a cancel_effect block). Strip all leading filler tokens, then compare
# whatever's left to the decision's own id.
_DECISION_LOG_FILLER_WORDS = {
    "remove",
    "complete",
    "completed",
    "timeout",
    "cancel",
    "add",
    "effect",
    "complete_effect",
    "remove_effect",
    "timeout_effect",
    "cancel_effect",
}
_RE_LOG_DECISION_MARKER = re.compile(
    r'log\s*=\s*"[^"]*\b(?:Decision|Mission)\b', re.IGNORECASE
)
_RE_NEXT_WORD = re.compile(r"\s+([\w-]+)")
# A log with no "Decision" word still names its decision when it is the standard
# prefix, filler words, and one id that ends the string. Longer free text is not
# a copied id.
_LOG_FILLER_ALT = "|".join(sorted(_DECISION_LOG_FILLER_WORDS))
_RE_LOG_BARE_ID = re.compile(
    r'log\s*=\s*"\[GetDateText\]:\s*\[\w+\.Get(?:Name|Tag)\]:'
    rf"(?:\s+(?:{_LOG_FILLER_ALT})\b)*\s+(?!(?:{_LOG_FILLER_ALT})\b)([\w-]+)\s*\"",
    re.IGNORECASE,
)
# Event ids are namespace.number (dots), unlike focus/decision ids -- \w+ alone
# would truncate at the dot.
_RE_EVENT_DEF_OPEN = re.compile(
    r"^(?:country_event|news_event|operative_leader_event|unit_leader_event)\s*=\s*\{"
)
_RE_EVENT_ID_IN_BLOCK = re.compile(r"^\s*id\s*=\s*([\w.]+)")
_RE_OPTION_NAME_IN_BLOCK = re.compile(r"^\s*name\s*=\s*([\w.]+)")
_RE_AI_CHANCE_OPEN = re.compile(r"\bai_chance\s*=\s*\{")
_RE_AI_ASSIGNMENT = re.compile(r"\b([A-Za-z_]+)\s*=\s*([-A-Za-z0-9_.]+)")
# Two log conventions coexist: the bare event id followed by a separate
# "Option <letter>" phrase ("Event HKG_contract.1 Option a"), and the option's
# own full dotted name standing in for the id ("event satellites.2.a" ==
# namespace.number.letter). [\w.]+ is greedy, so on the second style it
# swallows the trailing ".<letter>" into the token -- checked against both
# forms below rather than assuming the bare id alone. The canonical form omits
# the Event word: "[GetDateText]: [This.GetTag]: tag_ns.N.a executed".
_RE_LOG_EVENT_TOKEN = re.compile(r'log\s*=\s*"[^"]*\bEvent\s+([\w.]+)', re.IGNORECASE)
_RE_LOG_EVENT_OPTION_SUFFIX = re.compile(r"\s+Option\s+([a-zA-Z])\b", re.IGNORECASE)
_RE_LOG_EVENT_EXECUTED_TOKEN = re.compile(
    r'log\s*=\s*"[^"]*\]:\s*([\w.]+)\s+(?:option\s+)?executed',
    re.IGNORECASE,
)
# A bare event id at the end of the string needs a numeric id segment. Event
# namespaces can end in digits (e.g. `md4` and `CZE_Army_2000`), but a token in
# the version-like `v1.2` form is not an event id.
_RE_LOG_EVENT_BARE_TOKEN = re.compile(
    r'log\s*=\s*"[^"]*\]:\s*((?![vV]\d+\.\d+(?:\.[A-Za-z]\w*)?\")'
    r'[A-Za-z_]\w*\.\d+(?:\.[A-Za-z]\w*)?)"'
)
_RE_CUSTOM_TRIGGER_TOOLTIP_OPEN = re.compile(r"\bcustom_trigger_tooltip\s*=\s*\{")
_RE_HIDDEN_TRIGGER_OPEN = re.compile(r"\bhidden_trigger\s*=\s*\{")
_RE_FOCUS_BLOCK_OPEN = re.compile(r"^\s*focus\s*=\s*\{")
# A focus block that declares war via create_wargoal/declare_war at the focus
# OWNER's scope must carry the matching will_lead_to_war_with hint so the AI
# prepares. A war effect nested inside another country's scope (SAU = {
# declare_war_on = ... }) makes that THIRD PARTY go to war, not the owner, so it
# obligates no hint. effect_tooltip / hidden_effect / if / OR preserve the owner
# scope and still count; ROOT/THIS reset back to the owner.
_RE_WILL_LEAD_TO_WAR = re.compile(r"\bwill_lead_to_war_with\b")
_RE_SCRIPT_TOKEN = re.compile(r"[{}=]|[A-Za-z_][\w:.@]*")
_RE_QUOTED_STRING = re.compile(r'"[^"]*"')
# Event sends from effects: braced `country_event = { id = X days = N }` (the id
# may sit on a later line, hence [^}]*? with DOTALL) or bare `country_event = X`.
# Delayed sends (days/hours) still lead to war, so they resolve the same way.
_RE_EVENT_SEND = re.compile(
    r"\b(?:country_event|news_event)\s*=\s*(?:\{[^}]*?id\s*=\s*([\w.]+)|([\w.]+))",
    re.DOTALL,
)
_RE_EVENT_DEFINITION_OPEN = re.compile(r"\b(?:country_event|news_event)\s*=\s*\{")
_RE_BRACE = re.compile(r"[{}]")
_RE_EVENT_ID = re.compile(r"\bid\s*=\s*([\w.]+)")
# Markers that only appear in an event DEFINITION, never in an effect send:
# sends carry id/days/hours, definitions carry title/triggers/options.
_RE_EVENT_DEFINITION_MARKER = re.compile(r"\b(?:title|is_triggered_only|option)\s*=")
# effect_tooltip only displays; a country_event nested in one never fires.
_TOOLTIP_SCOPE_OPENERS = {"effect_tooltip", "custom_effect_tooltip"}
# Focus -> event -> event hops followed before giving up. Deeper chains are
# gameplay telephone; the focus still needs the hint, but resolving further is
# not worth the scan.
_EVENT_CHAIN_MAX_DEPTH = 3
# Tokens for the leader-rotation tree parser: braces, the comparison operators a
# limit can use, and everything else as one word (ideology names carry '-').
_RE_SCRIPT_NODE = re.compile(r"[{}]|[<>]=?|=|[^\s{}=<>]+")
_NODE_OPERATORS = {"=", "<", ">", "<=", ">="}
# Blocks whose children are all key = value statements; a lone word there is a
# scripted trigger/effect call missing "= yes".
_STATEMENT_BLOCK_KEYS = {
    "NOT",
    "OR",
    "AND",
    "limit",
    "trigger",
    "available",
    "allowed",
    "visible",
    "potential",
    "if",
    "else_if",
    "else",
    "hidden_trigger",
    "hidden_effect",
    "immediate",
    "option",
    "effect",
    "completion_reward",
}
# mission_type_stats = { limit = { cas ... } } lists mission types.
_LIST_PARENT_KEYS = {"mission_type_stats"}
_RE_BARE_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_TIER_KEYWORDS = {"if", "else_if"}
_LEADER_EFFECT_PREFIX = "set_leader_"
_LEADER_COUNTER_SUFFIX = "_leader"
_SET_IDEOLOGY_PREFIX = "set_"
_DO_NOT_RETIRE_FLAG = "do_not_retire"
_RE_TAG_SCOPE = re.compile(r"^[A-Z]{2,3}$")
_LOGIC_SCOPE_TOKENS = {"AND", "OR", "NOT"}
_OWNER_RESET_SCOPE_TOKENS = {"ROOT", "THIS"}
_FOREIGN_COUNTRY_SCOPE_TOKENS = {
    "FROM",
    "OWNER",
    "create_dynamic_country",
    "owner",
    "random_country",
    "random_other_country",
    "every_country",
    "every_other_country",
    "every_neighbor_country",
    "random_neighbor_country",
    "every_enemy_country",
    "random_enemy_country",
    "every_subject_country",
    "random_subject_country",
    # A country created mid-effect acts as itself, so a war it declares on the
    # focus owner is the new state's, not the owner's.
    "create_dynamic_country",
}
_RE_WHITESPACE_COLLAPSE = re.compile(r"\s+")
_RE_TOPLEVEL_WORD = re.compile(r"^\w")
_RE_INDENTED_WORD = re.compile(r"^\s+\w")
_RE_BLOCK_ID = re.compile(r"\s*([\w-]+)\s*=\s*\{")
_RE_LOGIC_SCOPE = re.compile(r"^\s*(NOT|OR|AND)\s*=\s*\{")
_RE_CLOSE_BRACE_LINE = re.compile(r"^(\s*)\}\s*$")
_RE_LEADING_INDENT = re.compile(r"^(\s*)")
_RE_IF_OPEN = re.compile(r"\bif\s*=\s*\{")
_RE_ELSE_OPEN = re.compile(r"\belse\s*=\s*\{")
_RE_CLAMP_GUARD = re.compile(
    r"clamp(?:_temp)?_variable\s*=\s*\{[^}]*var\s*=\s*(\S+)[^}]*min\s*=\s*([\d.]+)"
)
_RE_CHECK_VAR_GT = re.compile(r"check_variable\s*=\s*\{\s*(\S+)\s*>\s*[\d.]+\s*\}")
_RE_CHECK_VAR_LE = re.compile(r"check_variable\s*=\s*\{\s*(\S+)\s*[<=]\s*[\d.]+\s*\}")
_RE_SET_VAR_NONZERO = re.compile(r"set_variable\s*=\s*\{\s*(\S+)\s*=\s*(-?[\d.]+)\s*\}")
_RE_LIMIT_OPEN = re.compile(r"\blimit\s*=\s*\{")
_RE_IF_ELSE_OPEN = re.compile(r"\b(if|else_if|else)\s*=\s*\{")
_RE_HAS_IDEA = re.compile(r"has_idea\s*=\s*(\w+)")
_RE_OR_CONTENT = re.compile(r"OR\s*=\s*\{([^}]*)\}")
_RE_LOG_ONLY_EFFECT = re.compile(r"log\s*=\s*\"[^\"]*\"\s*$")
_OPTION_NON_EFFECT_KEYS = {"name", "log", "trigger", "ai_chance"}
# Every block the engine runs as an effect list and MD logs from (#4456).
_RE_LOGGED_EFFECT_BLOCK_OPEN = re.compile(
    r"\b(option|complete_effect|remove_effect|timeout_effect|cancel_effect"
    r"|on_add|on_remove|completion_reward|select_effect|immediate)\s*=\s*\{"
)
_RE_IS_IN_FACTION_TAG = re.compile(r"\bis_in_faction\s*=\s*(?!yes\b|no\b)(\w+)")
_RE_TRADE_AGREEMENT_WITH = re.compile(r"\bhas_trade_agreement_with\s*=")
_FACTION_EFFECTS = "common/scripted_effects/00_internal_faction_effects.txt"
_OPINION_WRITES = ("add_to_variable", "subtract_from_variable")
_TRADE_MODIFIER_HOME = "common/scripted_effects/00_economic_effects.txt"
_RE_TRADE_MODIFIER = re.compile(
    r"\b(has_opinion_modifier|modifier)\s*=\s*(mutual_trade_agreement|mutual_trade_opinion"
    r"|mutual_investment_treaty_opinion|mutual_investment_treaty_trade_opinion)\b"
)
_WRONG_STAT_TRIGGERS = {
    "stability": "has_stability",
    "war_support": "has_war_support",
    "political_power": "has_political_power",
    "manpower": "has_manpower",
    "army_experience": "has_army_experience",
    "navy_experience": "has_navy_experience",
    "air_experience": "has_air_experience",
    "legitimacy": "has_legitimacy",
    "fuel": "has_fuel",
    "has_command_power": "command_power",
    "has_threat": "threat",
    "has_surrender_progress": "surrender_progress",
}
_RE_WRONG_STAT_TRIGGER = re.compile(
    r"(?<![\w.:@])(" + "|".join(_WRONG_STAT_TRIGGERS) + r")\s*([<>])"
)
_RE_VARIABLE_BLOCK_OPEN = re.compile(r"\b(?:\w*_variable|check_expr)\s*=\s*\{")
# add_to_faction adds the ARGUMENT country to the current scope's faction, so it
# takes a country tag or scope ref -- never a faction id (add_to_faction = BRICS
# is a no-op; BRICS is a faction, not a country). The value captures identifier
# chars only so a trailing } / whitespace ends the token.
_RE_ADD_TO_FACTION = re.compile(r"\badd_to_faction\s*=\s*([A-Za-z0-9_:.@\[\]]+)")
# create_faction is deprecated in MD; factions must be built via
# create_faction_from_template for DLC compatibility. The trailing \s*=
# requirement alone rules out create_faction_from_template (the replacement),
# and \b at the start rules out on_create_faction (the on_actions hook) since
# _ is a word char and leaves no boundary between the trailing on_ and create.
_RE_CREATE_FACTION_DEPRECATED = re.compile(r"\bcreate_faction\s*=")
_ADD_TO_FACTION_SCOPE_KEYWORDS = {
    "ROOT",
    "FROM",
    "PREV",
    "THIS",
    "OWNER",
    "CONTROLLER",
    "CAPITAL",
}
_RE_DECISION_ALLOWED_DYNAMIC = re.compile(
    r"\b(?:num_of_factories|has_opinion|strength_ratio|"
    r"has_army_size|has_navy_size|has_political_power|date)\b"
)
_RE_IS_X_NATION = re.compile(r"\bis_([a-z][a-z_]*_)?nation\s*=\s*yes\b")
_RE_SET_NATION_FLAG = re.compile(
    r"set_country_flag\s*=\s*(?:\{\s*flag\s*=\s*)?(\w+_nation_flag)\b"
)

# Single-valued country triggers. A country has exactly one government/tag/etc,
# so two checks at the same AND depth can never both be true — caller almost
# always meant to wrap them in OR. Inside NOT, the block is always true and
# pointless — caller meant separate NOT blocks or NOT = { OR = { ... } }.
_MUTUALLY_EXCLUSIVE_TRIGGERS = {
    "has_government",
    "tag",
    "original_tag",
    "has_country_leader_ideology",
}

# Idea slots where only one idea from the group can be active at a time. Two
# `has_idea = X` checks for ideas in the same group inside a single AND block
# are always false; inside a NOT block they are always true. The classic bug
# is `NOT = { has_idea = intervention_isolation
# has_idea = intervention_local_security }` — silently true forever because no
# country has both intervention doctrines at once.
# Keep in sync with the mutually-exclusive idea slots defined in common/ideas/.
# Hand-maintained: add a group here when a new exclusive-idea slot is introduced
# (grep common/ideas/ for the slot's idea names), or the AND/NOT-trap check
# silently won't cover it.
_MUTEX_IDEA_GROUPS = {
    "intervention_doctrine": {
        "intervention_isolation",
        "intervention_local_security",
        "intervention_limited_interventionism",
        "intervention_regional_interventionism",
        "intervention_global_interventionism",
    },
}
# Reverse index: idea -> group_name (for O(1) lookup)
_IDEA_TO_MUTEX_GROUP = {
    idea: group_name
    for group_name, ideas in _MUTEX_IDEA_GROUPS.items()
    for idea in ideas
}
# Token scanner for the mutex check: finds braces and has_idea tokens in order so
# single-line patterns like `NOT = { has_idea = X has_idea = Y }` are caught.
_RE_MUTEX_TOKEN = re.compile(r"\{|\}|has_idea\s*=\s*(\w+)")
_RE_NOT_EQ = re.compile(r"\bNOT\s*=\s*$")
_RE_OR_EQ = re.compile(r"\bOR\s*=\s*$")
# Token scanner for the single-valued-trigger contradiction check: braces and
# `trigger = value` for each mutually-exclusive trigger, in source order, so
# single-line `NOT = { tag = USA tag = CHI }` is caught alongside multi-line.
# Built from _MUTUALLY_EXCLUSIVE_TRIGGERS (single source of truth) so adding a
# trigger there extends the check; longest name first so original_tag wins the
# alternation over tag.
_RE_MUTEX_TRIGGER_TOKEN = re.compile(
    r"\{|\}|\b("
    + "|".join(
        re.escape(t)
        for t in sorted(_MUTUALLY_EXCLUSIVE_TRIGGERS, key=lambda t: (-len(t), t))
    )
    + r")\s*=\s*([\w.]+)"
)

# Populated by main() before spawning Pool workers; propagated via initializer.
_SCRIPT_COMPLETED_FOCUSES: set = set()
_SCRIPT_COMPLETED_DECISIONS: set = set()
# Nation-group flags actually set somewhere (set_country_flag = X_nation_flag).
# The is_X_nation check only suggests a flag that really exists.
_REAL_NATION_FLAGS: set = set()


def _init_worker(focuses, decisions, nation_flags):
    global _SCRIPT_COMPLETED_FOCUSES, _SCRIPT_COMPLETED_DECISIONS, _REAL_NATION_FLAGS
    _SCRIPT_COMPLETED_FOCUSES = focuses
    _SCRIPT_COMPLETED_DECISIONS = decisions
    _REAL_NATION_FLAGS = nation_flags


from cleanup_or import find_redundant_and_blocks, find_single_condition_or_blocks
from shared_utils import (
    NON_COUNTRY_LOG_EVENTS,
    PARTY_SLOT_NAMES,
    Timer,
    clean_filepath,
    collect_files_by_mode,
    create_linting_parser,
    decision_target_getter,
    find_unquoted_brace_close,
    get_non_selectable_idea_categories,
    get_root_dir,
    list_files,
    print_timing_summary,
    run_with_pool,
    strip_comments,
    strip_inline_comment,
)


def _scan_global_refs(root_dir):
    """Return (focus_ids, decision_ids, nation_flags) gathered across the codebase.

    Scans all .txt files for:
      - complete_national_focus = ID / unlock_national_focus = ID / activate_decision
        = ID, so the checkers can skip flagging items reached by script. A focus gated
        behind available = { always = no } is reachable once a parent focus unlocks it.
      - set_country_flag = X_nation_flag, so the is_X_nation check only suggests a
        flag that the codebase actually sets (e.g. cartel has no nation flag).
    """
    focuses: set = set()
    decisions: set = set()
    nation_flags: set = set()
    for directory in ["common", "events", "history"]:
        for fp in list_files(os.path.join(root_dir, directory)):
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
            except OSError:
                continue
            # A \b-led pattern gets no literal-prefix scan, so test the
            # literal every match contains before running it.
            if "complete_national_focus" in content:
                focuses.update(_RE_COMPLETE_FOCUS.findall(content))
            if "unlock_national_focus" in content:
                focuses.update(_RE_UNLOCK_FOCUS.findall(content))
            if "activate_decision" in content:
                decisions.update(_RE_ACTIVATE_DECISION.findall(content))
            if "_nation_flag" in content:
                nation_flags.update(_RE_SET_NATION_FLAG.findall(content))
    return focuses, decisions, nation_flags


def _targeted_mode(args) -> bool:
    """True when the run is scoped to an explicit small file set (pre-commit
    positional args, --files, --mode staged/diff) rather than the whole repo."""
    return (
        bool(getattr(args, "filenames", None))
        or bool(getattr(args, "files", None))
        or getattr(args, "mode", "all") in ("staged", "diff")
    )


def _files_need_global_refs(files_list) -> bool:
    """True if any targeted file could trigger a check that consumes the global
    reference sets: focus/decision available = { always = no } (needs completion
    refs) or is_X_nation (needs real nation flags). Reads the small targeted set
    once so a clean set can skip the ~2s full-tree scan; unreadable files force
    the scan to stay safe.
    """
    for fp in files_list:
        nf = fp.replace("\\", "/")
        try:
            with open(fp, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
        except OSError:
            return True
        if _RE_IS_X_NATION.search(content):
            return True
        if (
            "common/national_focus" in nf or "common/decisions" in nf
        ) and _RE_AVAILABLE_ALWAYS_NO.search(content):
            return True
    return False


def _get_block(lines, start):
    """Collect the complete brace-delimited block starting at lines[start].
    Returns (block_lines, next_idx) where next_idx is the first index after the block.
    Works on any list — passing a sub-list is safe.
    """
    code = _code_for_depth(lines[start])
    depth = code.count("{") - code.count("}")
    j = start + 1
    while depth > 0 and j < len(lines):
        code = _code_for_depth(lines[j])
        depth += code.count("{") - code.count("}")
        j += 1
    return lines[start:j], j


def _code_for_depth(line):
    """Like strip_inline_comment, but also blanks quoted strings before brace
    counting. A log string can contain a stray brace (e.g. a formatted-loc
    placeholder); left unblanked it would drift the depth count for whatever
    manual brace-tracking scans past it.
    """
    if '"' not in line:
        return strip_inline_comment(line)
    return _RE_QUOTED_STRING.sub('""', strip_inline_comment(line))


class _Source(list):
    """A file's lines plus what the checks derive from them, each built once.

    code is each line without its comment (strip_inline_comment) and
    depth_code also blanks quoted strings (_code_for_depth). The rest is
    derived on first use, since file-level gates skip many checks.
    """

    def __init__(self, lines):
        super().__init__(lines)
        self.raw = "".join(lines)
        self.code = [strip_inline_comment(line) for line in lines]
        self.depth_code = [
            _RE_QUOTED_STRING.sub('""', code) if '"' in code else code
            for code in self.code
        ]

    @cached_property
    def starts(self):
        """Offset of each line in raw, plus one past the end."""
        return list(accumulate(map(len, self), initial=0))

    @cached_property
    def text(self):
        """depth_code joined one line per line, for whole-file block scans."""
        return "".join([code.rstrip("\n") + "\n" for code in self.depth_code])

    @cached_property
    def delta(self):
        """Net braces per line of depth_code, as _get_block counts them."""
        return [code.count("{") - code.count("}") for code in self.depth_code]

    @cached_property
    def opens(self):
        return [code.count("{") for code in self.code]

    @cached_property
    def closes(self):
        return [code.count("}") for code in self.code]

    @cached_property
    def brace_lines(self):
        """Indexes of the lines whose code has a brace."""
        return [i for i, code in enumerate(self.code) if "{" in code or "}" in code]

    @cached_property
    def tokens(self):
        """(token, 1-based line) pairs of depth_code for the script-tree parser."""
        return [
            (token, line_num)
            for line_num, code in enumerate(self.depth_code, 1)
            for token in _RE_SCRIPT_NODE.findall(code)
        ]

    @cached_property
    def tree(self):
        return _parse_script_nodes(self.tokens, 0)[0]


def _source(lines):
    """lines as a _Source, so a check called on a plain list still works."""
    return lines if isinstance(lines, _Source) else _Source(lines)


def _lines_with(src, *literals):
    """Indexes, in order, of the lines whose raw text contains any literal.

    A check may visit only these lines when each of its findings needs one of
    the literals on that line. code and depth_code are cut from the raw line,
    so a literal with no quote in it is in the raw line whenever it is in either.
    """
    found = set()
    for literal in literals:
        pos = src.raw.find(literal)
        while pos != -1:
            index = bisect_right(src.starts, pos) - 1
            found.add(index)
            pos = src.raw.find(literal, src.starts[index + 1])
    return sorted(found)


def _block_end(src, start):
    """Index after the block opening at src[start], counted as _get_block does."""
    delta = src.delta
    depth = delta[start]
    j = start + 1
    n = len(delta)
    while depth > 0 and j < n:
        depth += delta[j]
        j += 1
    return j


def _outer_blocks(src, candidates, opener):
    """Yield (start, end, match) for each candidate line opener(start) matches.

    A line inside a block already yielded is skipped, which is the walk a
    `while i < n` loop makes when it jumps past each block it handles.
    """
    end = 0
    for start in candidates:
        if start < end:
            continue
        match = opener(start)
        if match:
            end = _block_end(src, start)
            yield start, end, match


def _check_focus_available_always_no(lines):
    """Flag available = { always = no } with no completion mechanism.

    Valid completion mechanisms (all skip the flag):
      - bypass block present (focus auto-bypasses when conditions fire)
      - complete_national_focus = FOCUS_ID found elsewhere in the codebase
      - unlock_national_focus = FOCUS_ID found elsewhere (a parent focus unlocks it,
        which overrides the always = no gate)

    Only flags when available=always-no AND no mechanism is present,
    meaning the focus is permanently unreachable.
    """
    src = _source(lines)
    issues = []
    for start, end, _match in _outer_blocks(
        src,
        _lines_with(src, "focus"),
        lambda i: _RE_FOCUS_BLOCK_OPEN.match(src[i]),
    ):
        block = src[start:end]
        norm = _RE_WHITESPACE_COLLAPSE.sub(" ", "".join(block))
        if _RE_AVAILABLE_ALWAYS_NO.search(norm):
            id_match = _RE_FOCUS_ID_IN_BLOCK.search(norm)
            focus_id = id_match.group(1) if id_match else None
            has_bypass = bool(_RE_BYPASS_OPEN.search(norm))
            script_completed = focus_id and focus_id in _SCRIPT_COMPLETED_FOCUSES
            if not has_bypass and not script_completed:
                for k, bl in enumerate(block):
                    if _RE_AVAILABLE_OPEN.search(bl):
                        issues.append(
                            (
                                start + k + 1,
                                "available = { always = no } with no bypass, complete_national_focus,"
                                " or unlock_national_focus -- focus is permanently unreachable;"
                                " add a bypass block or reach it via complete/unlock_national_focus",
                            )
                        )
                        break
    return issues


def _scope_frame_kind(opener, owner_tag=None):
    """Classify a `<opener> = { ... }` block by how it affects country scope."""
    if opener is None or opener in _LOGIC_SCOPE_TOKENS:
        return "neutral"
    if opener in _OWNER_RESET_SCOPE_TOKENS or (owner_tag and opener == owner_tag):
        return "reset"
    if opener in _FOREIGN_COUNTRY_SCOPE_TOKENS:
        return "foreign"
    if opener.startswith("var:") or opener.startswith("event_target:"):
        return "foreign"
    if _RE_TAG_SCOPE.match(opener):
        return "foreign"
    return "neutral"


def _focus_owner_tag(code):
    """Owner tag inferred from the focus id prefix (e.g. PER_alawites -> PER)."""
    id_match = _RE_FOCUS_ID_IN_BLOCK.search("".join(code))
    if id_match:
        prefix = id_match.group(1).split("_", 1)[0]
        if _RE_TAG_SCOPE.match(prefix):
            return prefix
    return None


def _scope_is_owner(stack):
    """True when a scope stack resolves to the focus owner's country.

    Innermost foreign scope wins (a sponsored proxy war); an explicit reset
    (ROOT/THIS/owner tag) wins over anything outside it; anything enclosing a
    display-only tooltip never fires, so it never counts as the owner."""
    if "tooltip" in stack or "inapplicable" in stack:
        return False
    for kind in reversed(stack):
        if kind == "foreign":
            return False
        if kind == "reset":
            return True
    return True


def _war_at_scope(text, owner_tag):
    """True if create_wargoal/declare_war_on fires at the owner's scope."""
    stack = []
    openers = []
    previous_owner_if = {}
    last_ident = None
    opener_pending = None
    for match in _RE_SCRIPT_TOKEN.finditer(text):
        tok = match.group(0)
        if tok == "=":
            opener_pending = last_ident
        elif tok == "{":
            opener = opener_pending
            limit = None
            if opener in ("if", "else_if"):
                limit = re.match(
                    r"\s*limit\s*=\s*\{\s*(?:original_tag|tag)\s*=\s*([A-Z]{2,3})\s*\}",
                    text[match.end() :],
                )
            blocked_by_previous = bool(
                opener in ("else", "else_if") and previous_owner_if.get(len(stack))
            )
            owner_if = (
                bool(limit and owner_tag == limit.group(1)) or blocked_by_previous
            )
            impossible = (limit and owner_tag != limit.group(1)) or blocked_by_previous
            stack.append(
                "inapplicable" if impossible else _scope_frame_kind(opener, owner_tag)
            )
            openers.append((opener, owner_if))
            previous_owner_if.pop(len(stack) - 1, None)
            opener_pending = None
            last_ident = None
        elif tok == "}":
            if stack:
                stack.pop()
                opener, owner_if = openers.pop()
                previous_owner_if[len(stack)] = (
                    owner_if if opener in ("if", "else_if") else False
                )
            opener_pending = None
            last_ident = None
        else:
            if tok in ("create_wargoal", "declare_war_on") and _scope_is_owner(stack):
                return True
            last_ident = tok
            opener_pending = None
    return False


def _war_declared_at_owner_scope(code):
    """True if a create_wargoal/declare_war fires at the focus owner's scope.

    Walks the block's brace structure tracking country-scope changes. A war
    effect inside a foreign-country scope (SAU = { declare_war_on = ... }) is a
    proxy war the owner sponsors, not the owner going to war, so it does not
    require a will_lead_to_war_with hint. ROOT/THIS and the owner's own tag
    (PER = { ... } inside a PER_ focus) reset back to the owner.
    """
    owner_tag = _focus_owner_tag(code)
    text = _RE_QUOTED_STRING.sub('""', "\n".join(code))
    return _war_at_scope(text, owner_tag)


def _owner_scope_event_sends(text, owner_tag):
    """Event ids a block sends while scoped to the focus owner's country.

    A send inside a foreign-country scope runs as that country, so a war in
    the sent event is theirs, not the owner's. A send inside effect_tooltip
    never fires (display-only). Both are skipped."""
    blank = _RE_QUOTED_STRING.sub('""', text)
    pending = sorted(
        (
            (match.group(1) or match.group(2), match.start())
            for match in _RE_EVENT_SEND.finditer(blank)
        ),
        key=lambda send: send[1],
    )
    found = []
    if not pending:
        return found
    stack = []
    last_ident = None
    opener_pending = None
    idx = 0
    for tok_match in _RE_SCRIPT_TOKEN.finditer(blank):
        while idx < len(pending) and pending[idx][1] < tok_match.start():
            if _scope_is_owner(stack):
                found.append(pending[idx][0])
            idx += 1
        tok = tok_match.group(0)
        if tok == "=":
            opener_pending = last_ident
        elif tok == "{":
            if opener_pending in _TOOLTIP_SCOPE_OPENERS:
                stack.append("tooltip")
            else:
                stack.append(_scope_frame_kind(opener_pending, owner_tag))
            opener_pending = None
            last_ident = None
        elif tok == "}":
            if stack:
                stack.pop()
            opener_pending = None
            last_ident = None
        else:
            last_ident = tok
            opener_pending = None
    while idx < len(pending):
        if _scope_is_owner(stack):
            found.append(pending[idx][0])
        idx += 1
    return list(dict.fromkeys(found))


_EVENT_INDEX: dict = {}
_EVENT_INDEX_BUILT = False
_EVENT_BLOCKS: dict = {}


def _iter_event_definitions(content):
    """Yield definition block texts for country_event/news_event in content."""
    blank = "\n".join(_code_for_depth(line) for line in content.splitlines())
    block_end = 0
    for open_match in _RE_EVENT_DEFINITION_OPEN.finditer(blank):
        if open_match.start() < block_end:
            continue
        depth = 0
        for brace in _RE_BRACE.finditer(blank, open_match.end() - 1):
            if brace.group() == "{":
                depth += 1
            else:
                depth -= 1
                if depth == 0:
                    block_end = brace.end()
                    yield blank[open_match.start() : block_end]
                    break


def _build_event_index(root_dir):
    """Map event id -> defining file for every event definition in events/."""
    index = {}
    if not root_dir:
        return index
    events_dir = os.path.join(root_dir, "events")
    if not os.path.isdir(events_dir):
        return index
    for dirpath, _, filenames in os.walk(events_dir):
        for filename in filenames:
            if not filename.endswith(".txt"):
                continue
            filepath = os.path.join(dirpath, filename)
            try:
                with open(filepath, "r", encoding="utf-8", errors="replace") as handle:
                    content = handle.read()
            except OSError:
                continue
            for block in _iter_event_definitions(content):
                if not _RE_EVENT_DEFINITION_MARKER.search(block):
                    continue
                id_match = _RE_EVENT_ID.search(block)
                if id_match:
                    index.setdefault(id_match.group(1), filepath)
    return index


def _get_event_block(event_id, event_blocks=None, event_index=None):
    """Return the definition block text for an event id, or None."""
    if event_blocks is not None:
        return event_blocks.get(event_id)
    global _EVENT_INDEX, _EVENT_INDEX_BUILT
    if event_index is None:
        if not _EVENT_INDEX_BUILT:
            _EVENT_INDEX = _build_event_index(get_root_dir())
            _EVENT_INDEX_BUILT = True
        event_index = _EVENT_INDEX
    filepath = event_index.get(event_id)
    if not filepath:
        return None
    blocks = _EVENT_BLOCKS.get(filepath)
    if blocks is None:
        try:
            with open(filepath, "r", encoding="utf-8", errors="replace") as handle:
                content = handle.read()
        except OSError:
            content = ""
        # Parse the file once: a tree sends many events from the same file.
        blocks = {}
        for candidate in _iter_event_definitions(content):
            id_match = _RE_EVENT_ID.search(candidate)
            if id_match:
                blocks.setdefault(id_match.group(1), candidate)
        _EVENT_BLOCKS[filepath] = blocks
    return blocks.get(event_id)


def _event_chain_leads_to_war(
    event_id, owner_tag, event_blocks=None, _seen=None, _depth=0, event_index=None
):
    """Follow a sent event (and its chained sends) for owner-scope war.

    Returns (leads_to_war, chain): chain lists the event ids from the
    focus-sent event down to the one declaring war (wargoal grants count as
    demands leading to war). Unresolvable ids end the chain quietly.
    """
    if _seen is None:
        _seen = set()
    if _depth > _EVENT_CHAIN_MAX_DEPTH or event_id in _seen:
        return False, []
    _seen = _seen | {event_id}
    block = _get_event_block(event_id, event_blocks, event_index)
    if not block:
        return False, []
    if _war_at_scope(block, owner_tag):
        return True, [event_id]
    for sent_id in _owner_scope_event_sends(block, owner_tag):
        leads, chain = _event_chain_leads_to_war(
            sent_id, owner_tag, event_blocks, _seen, _depth + 1, event_index
        )
        if leads:
            return True, [event_id] + chain
    return False, []


def _check_focus_missing_war_hint(lines, event_blocks=None):
    """Flag focus blocks that lead to war but carry no will_lead_to_war_with hint.

    A focus whose completion_reward calls create_wargoal/declare_war at the
    OWNER's scope should set will_lead_to_war_with = TAG so the AI prepares for
    the war -- and so should a focus whose completion_reward sends an event
    (country_event/news_event) whose immediate/option effects, or a chained
    event they send in turn, declare war at the owner's scope. Wargoal grants
    count: they are demands that lead to war. create_wargoal inside an
    effect_tooltip still counts; a war effect nested in another country's scope
    (a sponsored proxy war, including an event sent TO another country) does
    not. The hint anywhere in the block clears the focus. Live runs resolve
    events against the events/ tree; tests inject event_blocks (id -> text).
    """
    src = _source(lines)
    issues = []
    for start, end, _match in _outer_blocks(
        src,
        _lines_with(src, "focus"),
        lambda i: _RE_FOCUS_BLOCK_OPEN.match(src[i]),
    ):
        code = src.code[start:end]
        if any(_RE_WILL_LEAD_TO_WAR.search(c) for c in code):
            continue
        id_match = _RE_FOCUS_ID_IN_BLOCK.search("".join(code))
        focus_id = id_match.group(1) if id_match else "<unknown>"
        text = "\n".join(code)
        # The scope walk only returns True on one of these two tokens.
        if (
            "create_wargoal" in text or "declare_war_on" in text
        ) and _war_declared_at_owner_scope(code):
            issues.append(
                (
                    start + 1,
                    f"Focus {focus_id} has create_wargoal but no will_lead_to_war_with"
                    " -- add will_lead_to_war_with = TAG so the AI prepares for war",
                )
            )
            continue
        owner_tag = _focus_owner_tag(code)
        for sent_id in _owner_scope_event_sends(text, owner_tag):
            leads, chain = _event_chain_leads_to_war(sent_id, owner_tag, event_blocks)
            if leads:
                issues.append(
                    (
                        start + 1,
                        f"Focus {focus_id} sends event {' -> '.join(chain)} leading to"
                        " war but has no will_lead_to_war_with"
                        " -- add will_lead_to_war_with = TAG so the AI prepares for war",
                    )
                )
                break
    return issues


def _iter_mutex_conflicts(codes, rows, token_pattern, entry_for_match):
    """Yield (line, group, values, is_not) for conflicting AND-frame entries.

    rows must hold every index of codes where token_pattern can match; the
    other lines carry no token and leave the frames alone. A frame keeps the
    text before its brace and reads NOT=/OR= from it only when it closes
    holding entries.
    """
    stack = [("", {})]
    for row in rows:
        line_number = row + 1
        code = codes[row]
        if not code.strip():
            continue

        last_end = 0
        for match in token_pattern.finditer(code):
            token = match.group(0)
            if token == "{":
                stack.append((code[last_end : match.start()], {}))
            elif token == "}" and len(stack) > 1:
                preceding, entries_by_group = stack.pop()
                if entries_by_group and not _RE_OR_EQ.search(preceding):
                    is_not = bool(_RE_NOT_EQ.search(preceding))
                    for group, entries in entries_by_group.items():
                        values = {value for _, value in entries}
                        if len(values) > 1:
                            yield entries[0][0], group, values, is_not
            elif token != "}":
                entry = entry_for_match(match)
                if entry is not None:
                    group, value = entry
                    stack[-1][1].setdefault(group, []).append((line_number, value))
            last_end = match.end()


def _check_mutually_exclusive_contradictions(lines):
    """Flag blocks with multiple values of a single-valued trigger at the same AND depth."""
    src = _source(lines)
    # A conflict needs two entries of one trigger, each its own occurrence.
    if all(src.raw.count(t) < 2 for t in _MUTUALLY_EXCLUSIVE_TRIGGERS):
        return []
    issues = []
    rows = sorted(
        set(src.brace_lines).union(_lines_with(src, *_MUTUALLY_EXCLUSIVE_TRIGGERS))
    )
    for line, trigger, values, is_not in _iter_mutex_conflicts(
        src.depth_code,
        rows,
        _RE_MUTEX_TRIGGER_TOKEN,
        lambda match: (match.group(1), match.group(2)),
    ):
        values_text = ", ".join(sorted(values))
        if is_not:
            message = (
                f"NOT = {{ }} contains multiple '{trigger}' values ({values_text}) -- "
                f"always true since a country has only one {trigger}; use separate NOT "
                "blocks or NOT = { OR = { ... } }"
            )
        else:
            message = (
                f"multiple '{trigger}' values in same AND block ({values_text}) -- "
                f"always false since a country has only one {trigger}; wrap in OR = {{ }} "
                "to match any"
            )
        issues.append((line, message))
    return issues


def _check_has_idea_mutex_in_not_block(lines):
    """Flag NOT/AND blocks containing 2+ has_idea checks from the same mutex group."""
    src = _source(lines)
    if src.raw.count("has_idea") < 2 or not any(
        idea in src.raw for idea in _IDEA_TO_MUTEX_GROUP
    ):
        return []
    issues = []

    def idea_entry(match):
        idea = match.group(1)
        group = _IDEA_TO_MUTEX_GROUP.get(idea)
        return (group, idea) if group is not None else None

    rows = sorted(set(src.brace_lines).union(_lines_with(src, "has_idea")))
    for line, group, ideas, is_not in _iter_mutex_conflicts(
        src.code, rows, _RE_MUTEX_TOKEN, idea_entry
    ):
        ideas_text = ", ".join(sorted(ideas))
        if is_not:
            message = (
                f"NOT = {{ }} contains multiple {group} ideas ({ideas_text}) -- always "
                "true since they're mutually exclusive; use NOT = { OR = { ... } } or "
                "separate NOT blocks per idea"
            )
        else:
            message = (
                f"AND block contains multiple {group} ideas ({ideas_text}) -- always "
                "false since they're mutually exclusive; wrap in OR = { } to match any"
            )
        issues.append((line, message))
    return issues


_RE_DAYS_MISSION_TIMEOUT = re.compile(r"\bdays_mission_timeout\s*=")

_RE_COUNTRY_SCOPE_OPEN = re.compile(
    r"^(\s*)([A-Z]{3}|FROM|ROOT|PREV|OWNER|CAPITAL)\s*=\s*\{"
)
_LOGIC_KEYWORDS = {"NOT", "OR", "AND", "IF", "GFX", "GUI", "ROW"}
# Ordered tokens for the embargo DLC-guard scan: braces, the BBA guard, and the
# embargo effects, so an inline guard is attributed to the correct frame.
_RE_DLC_TOKEN = re.compile(
    r'\{|\}|has_dlc\s*=\s*"By Blood Alone"|\b(?:send_embargo|break_embargo)\b'
)
_RE_IF_BEFORE_BRACE = re.compile(r"\b(?:if|else_if)\s*=\s*$")
# trigger/available/visible/allowed gate the whole enclosing object, so a guard
# inside one covers its siblings (unlike an if, which only guards its own body).
_RE_GATE_BEFORE_BRACE = re.compile(r"\b(?:trigger|available|visible|allowed)\s*=\s*$")
_RE_ADD_TO_VAR = re.compile(
    r"^\s*(add_to_variable|add_to_temp_variable)\s*=\s*\{.*\}\s*$"
)
_RE_DIVIDE_VAR = re.compile(r"\bdivide_variable\s*=\s*\{\s*(\S+)\s*=\s*(\S+)\s*\}")

# Globals that are guaranteed non-zero at game start, so dividing by them
# never produces NaN. Hand-maintained: add a global here when it represents a
# count/population/total that the mod initialises to a positive value in
# scripted_effects or history. The `^num` suffix counts an array's entries.
_NONZERO_GLOBAL_DIVISORS = frozenset(
    {
        "global.UN_general_assembly^num",
    }
)
_RE_EVERY_COUNTRY_OPEN = re.compile(r"^\s*(every_other_country|every_country)\s*=\s*\{")
_RE_ANY_COUNTRY_OPEN = re.compile(r"^\s*(any_other_country|any_country)\s*=\s*\{")
# Maps each bloc-membership idea to the global array that should track it.
# MD-specific; hand-maintained. When a new bloc with a membership idea + backing
# array is added (see common/ideas/ and the bloc's scripted_effects), add it here
# or the idea/array consistency check won't cover it. Array names are
# inconsistently pluralized in the mod; these are the canonical spellings.
# LoAS variants: a swap_ideas upgrade means members hold ONE of the two, so a
# loop over either idea alone undercounts -- the array is the source of truth.
# Multi-array ideas (p5_member, at_member, RAJ_BRICS) are excluded: one loop
# over a single array cannot express them.
_MEMBER_IDEA_TO_ARRAY = {
    "EU_member": "global.EU_member",
    "NATO_member": "global.nato_members",
    "CSTO_member": "global.CSTO_member",
    "AU_member": "global.AU_member",
    "LoAS_member": "global.arab_league_members",
    "LoAS_member_upd": "global.arab_league_members",
    "OAU_member": "global.OAU_member",
    "ecowas_member_state": "global.ECOWAS_member",
    "idea_gcc_member_state": "global.gcc_member_state",
    "faction_warsaw_pact_idea": "global.WARSAW_PACT_member",
    "RAJ_BRICS_associate": "global.BRICS_associates",
    "RAJ_BRICS_observer": "global.BRICS_observers",
}
_MEMBER_IDEA_PATTERNS = {
    idea: (
        re.compile(r"has_idea\s*=\s*" + re.escape(idea)),
        re.compile(r"NOT\s*=\s*\{[^}]*has_idea\s*=\s*" + re.escape(idea)),
        re.compile(
            r"(OVERLORD|FACTION_LEADER)\s*=\s*\{[^}]*has_idea\s*=\s*" + re.escape(idea)
        ),
    )
    for idea in _MEMBER_IDEA_TO_ARRAY
}


# Tokens for the country_exists-vs-scope contradiction: braces and
# `country_exists = TAG` assignments. The preceding text before each `{`
# is inspected to classify it as NOT / OR / country-scope / plain AND.
_RE_CE_TOKEN = re.compile(r"\{|\}|country_exists\s*=\s*([A-Z]{3})")
_RE_CE_SCOPE_TAG = re.compile(r"\b([A-Z]{3})\s*=\s*$")
_CE_LOGIC_TAGS = {"AND", "OR", "NOT", "FOR", "ALL"}
_RE_CE_STMT = re.compile(r"[=<>]+")
_RE_CE_TRIGGER_KEY = re.compile(r"\b([a-z][a-zA-Z0-9_@.:]*)\s*[=<>]")
_RE_CE_BRACE_BLOCK = re.compile(r"\{[^{}]*\}")
# Flag/variable trigger blocks carry arbitrary parameter and variable names;
# blank them before the key scan so those names don't read as live triggers.
_RE_CE_VAR_BLOCK = re.compile(
    r"\b(?:check_variable|has_variable|is_variable_equals|has_country_flag"
    r"|has_global_flag)\s*=\s*\{[^{}]*\}"
)
# Triggers that hold on a non-existent tag (flags and variables persist on
# dead/unreleased countries). A scope block built only from these is
# satisfiable alongside NOT = { country_exists = TAG }.
_CE_DEAD_TAG_SAFE = {
    "has_country_flag",
    "has_global_flag",
    "has_variable",
    "check_variable",
    "is_variable_equals",
}


def _ce_blank_nested(text, pattern):
    while True:
        new = pattern.sub(" ", text)
        if new == text:
            return text
        text = new


def _ce_tested_tags(src):
    """Only scopes named by a literal existence test need a dead-tag scan."""
    if "country_exists" not in src.raw or "NOT" not in src.raw:
        return set()
    return {
        match[1]
        for row in _lines_with(src, "country_exists")
        for match in _RE_CE_TOKEN.finditer(src.depth_code[row])
        if match[1] and match[1] not in _CE_LOGIC_TAGS
    }


def _check_country_exists_scope_contradiction(lines):
    """Flag an AND block with both `NOT = { country_exists = TAG }` and a
    `TAG = { ... }` country-scope switch as direct siblings.

    The scope switch to TAG fails (always false) when TAG is absent, and the
    NOT is only true when TAG is absent, so their AND is unconditionally false
    -- a dead bypass/available gate. The caller meant OR = { ... }.

    Not flagged: the positive guard-then-scope idiom (`country_exists = TAG`
    next to `TAG = { ... }`), a NOT with several statements (NAND -- no child
    is individually negated), and scope blocks whose triggers all hold on a
    non-existent tag (flag/variable checks -- see _CE_DEAD_TAG_SAFE).
    """
    issues = []
    # Stack frame: [is_or, is_not, opens_tag, open_line, children, texts].
    # opens_tag is "" for non-scope blocks (plain AND / OR / NOT) and the
    # 3-letter tag for a country-scope switch. texts interleaves the frame's
    # own code with each closed child's re-bracketed text, so a frame's full
    # source can be reconstructed for the NAND and dead-tag-safe scans.
    # children entries: (line, kind, tag) where kind is "country_exists"
    # (raw, inside a NOT), "not_country_exists" (emitted from a closed NOT),
    # or "scope_switch" (emitted from a closed country-scope block).
    src = _source(lines)
    tested_tags = _ce_tested_tags(src)
    if not tested_tags:
        return issues
    stack = [[False, False, "", 0, [], []]]

    for i, code in enumerate(src.depth_code):
        if not code.strip():
            continue
        # A line with no token only adds its text to the open frame.
        if "{" not in code and "}" not in code and "country_exists" not in code:
            stack[-1][5].append(code)
            continue
        last_end = 0
        for m in _RE_CE_TOKEN.finditer(code):
            tok = m.group(0)
            preceding = code[last_end : m.start()]
            stack[-1][5].append(preceding)
            if tok == "{":
                is_not = "NOT" in preceding and bool(_RE_NOT_EQ.search(preceding))
                is_or = "OR" in preceding and bool(_RE_OR_EQ.search(preceding))
                opens_tag = ""
                if not is_not and not is_or:
                    sm = _RE_CE_SCOPE_TAG.search(preceding)
                    if sm and sm.group(1) not in _CE_LOGIC_TAGS:
                        opens_tag = sm.group(1) or ""
                stack.append([is_or, is_not, opens_tag, i + 1, [], []])
            elif tok == "}":
                if len(stack) > 1:
                    popped = stack.pop()
                    (
                        popped_or,
                        popped_not,
                        popped_tag,
                        pop_line,
                        popped_children,
                        popped_texts,
                    ) = popped
                    block_text = " ".join(popped_texts)
                    stack[-1][5].append("{ " + block_text + " }")
                    parent = stack[-1][4]
                    if popped_or or (popped_tag and popped_tag not in tested_tags):
                        pass
                    elif popped_not:
                        ce_children = [
                            (cl, ctag)
                            for cl, ck, ctag in popped_children
                            if ck == "country_exists"
                        ]
                        # A NOT with multiple statements is NAND, not a negated test.
                        if len(ce_children) == 1 and not _RE_CE_STMT.search(
                            _ce_blank_nested(block_text, _RE_CE_BRACE_BLOCK)
                        ):
                            cl, ctag = ce_children[0]
                            parent.append((cl, "not_country_exists", ctag))
                    elif popped_tag:
                        scan = _ce_blank_nested(block_text, _RE_CE_VAR_BLOCK)
                        keys = _RE_CE_TRIGGER_KEY.findall(scan)
                        if keys and not all(k in _CE_DEAD_TAG_SAFE for k in keys):
                            parent.append((pop_line, "scope_switch", popped_tag))
                    elif len(popped_children) >= 2:
                        not_exists = [
                            (cl, ctag)
                            for cl, ck, ctag in popped_children
                            if ck == "not_country_exists"
                        ]
                        scopes = {
                            ctag
                            for _cl, ck, ctag in popped_children
                            if ck == "scope_switch"
                        }
                        for n_line, n_tag in not_exists:
                            if n_tag in scopes:
                                issues.append(
                                    (
                                        n_line,
                                        f"AND block has NOT = {{ "
                                        f"country_exists = {n_tag} }} alongside"
                                        f" a {n_tag} = {{ ... }} scope switch --"
                                        f" always false (the scope fails when"
                                        f" {n_tag} is absent, the NOT is only"
                                        f" true then); use OR = {{ ... }} to"
                                        f" match either condition",
                                    )
                                )
            else:
                tag = m.group(1)
                stack[-1][4].append((i + 1, "country_exists", tag))
            last_end = m.end()
        stack[-1][5].append(code[last_end:])

    return issues


def _check_decision_available_always_no(lines):
    """Flag available = { always = no } in decisions with no valid completion mechanism.

    Valid mechanisms (all skip the flag):
      - visible = { always = no } (decision is script-triggered, invisible to player)
      - days_mission_timeout (timer missions auto-complete via timeout_effect)
      - activate_decision = DECISION_ID found elsewhere in the codebase

    Only flags when available=always-no AND none of the above are present.
    """
    src = _source(lines)
    issues = []
    for start, end in _iter_decision_subblocks(src):
        dec_block = src[start:end]
        norm = _RE_WHITESPACE_COLLAPSE.sub(" ", "".join(dec_block))
        dec_id_match = _RE_BLOCK_ID.match(src[start])
        dec_id = dec_id_match.group(1) if dec_id_match else None
        if (
            _RE_DECISION_MARKER.search(norm)
            and _RE_AVAILABLE_ALWAYS_NO.search(norm)
            and not _RE_VISIBLE_ALWAYS_NO.search(norm)
            and not _RE_DAYS_MISSION_TIMEOUT.search(norm)
            and (dec_id is None or dec_id not in _SCRIPT_COMPLETED_DECISIONS)
        ):
            for p, dbl in enumerate(dec_block):
                if _RE_AVAILABLE_OPEN.search(dbl):
                    issues.append(
                        (
                            start + p + 1,
                            "available = { always = no } without visible = { always = no }"
                            " -- add visible = { always = no } for script-triggered decisions,"
                            " or set a real available condition",
                        )
                    )
                    break
    return issues


def _iter_decision_subblocks(src):
    """Yield (start, end) for each decision sub-block of a _Source.

    Walks toplevel category blocks (a column-0 word and {) and, one level in,
    every indented child block -- the category/decision layout of
    common/decisions/ files. A decision ends inside its category, so its
    absolute end matches a walk over the category's own lines.
    """
    brace = src.brace_lines
    for cat_start, cat_end, _match in _outer_blocks(
        src,
        brace,
        lambda i: _RE_TOPLEVEL_WORD.match(src[i]) and "{" in src.code[i],
    ):
        # Children sit after the header line and before the closing line.
        inner = brace[bisect_right(brace, cat_start) : bisect_left(brace, cat_end - 1)]
        for start, end, _match in _outer_blocks(
            src,
            inner,
            lambda k: _RE_INDENTED_WORD.match(src[k]) and "{" in src.code[k],
        ):
            yield start, end


def _check_decision_allowed_dynamic(lines):
    """Flag dynamic triggers inside decision allowed blocks.

    Decision `allowed` is evaluated once at game start and locked. Dynamic
    game-state conditions (factory counts, opinion, government, flags, variables)
    belong in `available` or `visible` instead.

    Only checks files in common/decisions/.
    """
    src = _source(lines)
    issues = []
    for start, end in _iter_decision_subblocks(src):
        norm = _RE_WHITESPACE_COLLAPSE.sub(" ", "".join(src[start:end]))
        if not _RE_DECISION_MARKER.search(norm):
            continue
        in_allowed = False
        allowed_depth = 0
        for row in range(start, end):
            dbl_code = src.code[row]
            delta = src.opens[row] - src.closes[row]
            # if/else, not two ifs: the opening line's delta must
            # only be counted once (via the entry branch), or
            # allowed_depth never returns to <=0 at the block's
            # real close and in_allowed leaks into the rest of the
            # decision.
            if not in_allowed:
                if (
                    _RE_ALLOWED_OPEN_WB.search(dbl_code)
                    and "allowed_civil_war" not in dbl_code
                ):
                    in_allowed = True
                    allowed_depth = delta
            else:
                allowed_depth += delta
            if in_allowed:
                dynamic_trigger = _RE_DECISION_ALLOWED_DYNAMIC.search(dbl_code)
                if dynamic_trigger:
                    trigger = dynamic_trigger.group()
                    if trigger not in ("original_tag", "tag"):
                        issues.append(
                            (
                                row + 1,
                                f"dynamic trigger '{trigger}' in decision allowed block -- allowed is evaluated once at game start; move to available",
                            )
                        )
                if allowed_depth <= 0:
                    in_allowed = False
    return issues


def _check_consecutive_scope_blocks(lines):
    """Flag consecutive scope blocks targeting the same country tag.

    Two adjacent TAG = { } blocks (separated only by blank lines) can be merged
    into one, reducing tooltip nesting for the player.

    Suppresses when:
      - Blocks are inside OR, NOT, or AND parents (merging changes logic)
      - Blocks are in different parent scopes (depth dipped between them)
      - Blocks are direct children of `available`, where each block gets its
        own tick in the requirements tooltip
    """
    issues = []
    # Use a full brace stack to track all scope opens/closes.
    # Each entry: (tag_or_None, depth_at_open, lineno)
    stack = []
    depth = 0
    # Track the last closed country-tag block
    prev_tag = None
    prev_indent = None
    prev_open = None
    prev_close = None
    prev_close_depth = None
    # Track minimum depth seen since last tag-block close
    min_depth_since_close = 999999
    # Track OR/NOT/AND depths
    logic_depths = set()
    available_depths = set()
    src = _source(lines)

    # The gap check below already rejects intervening nonblank lines.
    for i in src.brace_lines:
        line = src[i]
        opens = src.opens[i]
        closes = src.closes[i]
        lineno = i + 1
        code = src.code[i]
        stripped = code.strip()

        # Detect logic keyword scopes
        if _RE_LOGIC_SCOPE.match(code):
            logic_depths.add(depth + 1)
        elif _RE_AVAILABLE_OPEN.match(stripped):
            available_depths.add(depth + 1)

        m_tag_open = _RE_COUNTRY_SCOPE_OPEN.match(line) if opens else None

        # Push opens
        for k in range(opens):
            tag = None
            if k == 0 and m_tag_open and m_tag_open.group(2) not in _LOGIC_KEYWORDS:
                tag = m_tag_open.group(2)
            stack.append((tag, depth + k + 1, lineno))

        # Check for consecutive tag blocks BEFORE popping closes
        if m_tag_open and m_tag_open.group(2) not in _LOGIC_KEYWORDS:
            tag = m_tag_open.group(2)
            indent = m_tag_open.group(1)
            inside_logic = any(d <= depth for d in logic_depths)
            in_available = depth in available_depths
            # Same parent = depth never dipped below where both blocks live
            same_parent = (
                prev_close_depth is not None and min_depth_since_close >= depth
            )
            if (
                not inside_logic
                and not in_available
                and same_parent
                and prev_tag == tag
                and prev_indent == indent
                and prev_close is not None
                and (lineno - prev_close) <= 4
            ):
                between = lines[prev_close:i]
                if all(l.strip() == "" for l in between):
                    issues.append(
                        (
                            lineno,
                            f"consecutive {tag} = {{ }} blocks (first at line"
                            f" {prev_open}) -- merge into a single scope block"
                            f" to reduce tooltip nesting",
                        )
                    )

        # Pop closes and track tag-block closings
        for k in range(closes):
            if stack:
                closed_tag, closed_depth, closed_open_line = stack.pop()
                if closed_tag:
                    prev_tag = closed_tag
                    indent_match = _RE_LEADING_INDENT.match(lines[closed_open_line - 1])
                    prev_indent = indent_match.group(1) if indent_match else ""
                    prev_open = closed_open_line
                    prev_close = lineno
                    prev_close_depth = depth + opens - (k + 1)
                    min_depth_since_close = prev_close_depth

        new_depth = depth + opens - closes

        # Track min depth for same-parent detection
        if prev_close is not None:
            min_depth_since_close = min(min_depth_since_close, new_depth)

        # Clean up logic depths
        for depths in (logic_depths, available_depths):
            for d in list(depths):
                if d > new_depth:
                    depths.discard(d)

        # Non-blank, non-scope lines reset prev_tag at the same indent
        if (
            prev_tag is not None
            and stripped
            and not m_tag_open
            and not _RE_CLOSE_BRACE_LINE.match(line)
        ):
            indent_match = _RE_LEADING_INDENT.match(line)
            line_indent = indent_match.group(1) if indent_match else ""
            if line_indent == prev_indent:
                prev_tag = None

        depth = new_depth

    return issues


def _check_embargo_dlc_guard(lines):
    """Flag send_embargo/break_embargo without a has_dlc = "By Blood Alone" guard.

    These effects crash or silently fail without the BBA DLC. Every call must
    be inside an if block that checks has_dlc = "By Blood Alone".
    """
    issues = []
    # Each frame: [is_if, guarded, is_gate]. A has_dlc token marks the nearest
    # enclosing if-frame guarded so an inline `if = { limit = { has_dlc } }` guard
    # stays scoped to that if and cannot leak to a sibling embargo in the parent
    # frame. With no enclosing if, a has_dlc inside a gate (trigger/available/
    # visible/allowed) instead marks that gate's PARENT, since the gate covers the
    # whole enclosing object and every sibling effect in it.
    stack = []
    src = _source(lines)
    # Every finding is an embargo token; other lines matter only for their
    # braces or a has_dlc guard.
    if "_embargo" not in src.raw:
        return issues
    rows = sorted(set(src.brace_lines).union(_lines_with(src, "has_dlc", "_embargo")))

    for i in rows:
        # Blank quoted strings so a stray { or } in a log/loc string can't desync
        # the if/guard stack; keep the BBA guard literal so its token still matches.
        code = _RE_QUOTED_STRING.sub(
            lambda mm: mm.group(0) if mm.group(0) == '"By Blood Alone"' else '""',
            src.code[i],
        )
        last_end = 0
        for m in _RE_DLC_TOKEN.finditer(code):
            tok = m.group(0)
            if tok == "{":
                preceding = code[last_end : m.start()]
                stack.append(
                    [
                        bool(_RE_IF_BEFORE_BRACE.search(preceding)),
                        False,
                        bool(_RE_GATE_BEFORE_BRACE.search(preceding)),
                    ]
                )
            elif tok == "}":
                if stack:
                    stack.pop()
            elif tok.startswith("has_dlc"):
                target = next((f for f in reversed(stack) if f[0]), None)
                if target is not None:
                    target[1] = True
                else:
                    gate_idx = next(
                        (idx for idx in range(len(stack) - 1, -1, -1) if stack[idx][2]),
                        None,
                    )
                    if gate_idx is not None:
                        stack[gate_idx - 1 if gate_idx > 0 else 0][1] = True
                    elif stack:
                        stack[-1][1] = True
            else:
                if not any(f[1] for f in stack):
                    issues.append(
                        (
                            i + 1,
                            f'{tok} without has_dlc = "By Blood Alone" guard'
                            f' -- wrap in if = {{ limit = {{ has_dlc = "By Blood Alone" }} }}',
                        )
                    )
            last_end = m.end()

    return issues


def _check_divide_variable_zero_guard(lines):
    """Flag divide_variable where the divisor is a variable without a zero guard.

    Division by a variable that could be zero produces NaN.
    Recognized guards (suppress the warning):
      - check_variable { divisor > 0 } in enclosing scope
      - clamp_variable / clamp_temp_variable { var = divisor min = N } where N > 0
      - set_variable { divisor = N } where N != 0 (variable is initialized)
      - Division inside an else block whose sibling if checks divisor = 0 or < threshold
    """
    issues = []
    guarded_vars = set()
    depth = 0
    depth_stack = []  # stack of (depth, set_of_vars_guarded_at_this_depth)
    # Track the last if-block's checked variable for else-block inference
    last_if_checked_var = None
    src = _source(lines)
    if "divide_variable" not in src.raw:
        return issues

    for i, code in enumerate(src.code):
        opens = src.opens[i]
        closes = src.closes[i]

        # Detect if-block checking a variable = 0 or < threshold
        if _RE_IF_OPEN.search(code):
            check_m = _RE_CHECK_VAR_LE.search(code)
            if check_m:
                last_if_checked_var = check_m.group(1)
            else:
                last_if_checked_var = None

        # Detect else block — the if's checked var is safe in this branch
        if _RE_ELSE_OPEN.search(code) and last_if_checked_var:
            guarded_vars.add(last_if_checked_var)
            depth_stack.append((depth + opens, last_if_checked_var))
            last_if_checked_var = None

        # Detect clamp guards
        clamp_m = _RE_CLAMP_GUARD.search(code)
        if clamp_m:
            try:
                if float(clamp_m.group(2)) > 0:
                    guarded_vars.add(clamp_m.group(1))
            except ValueError:
                pass

        # Detect check_variable > 0 guards
        check_guard_m = _RE_CHECK_VAR_GT.search(code)
        if check_guard_m:
            guarded_vars.add(check_guard_m.group(1))

        # Detect set_variable with a non-zero literal (variable is initialized)
        set_var_m = _RE_SET_VAR_NONZERO.search(code)
        if set_var_m:
            try:
                if float(set_var_m.group(2)) != 0:
                    guarded_vars.add(set_var_m.group(1))
            except ValueError:
                pass

        # Check divide_variable
        m = _RE_DIVIDE_VAR.search(code)
        if m:
            divisor = m.group(2)
            try:
                float(divisor)
            except ValueError:
                if (
                    divisor not in guarded_vars
                    and divisor not in _NONZERO_GLOBAL_DIVISORS
                ):
                    issues.append(
                        (
                            i + 1,
                            f"divide_variable by '{divisor}' without a zero guard"
                            f" -- add check_variable = {{ {divisor} > 0 }} before dividing",
                        )
                    )

        # Update depth and clean up guarded vars when scopes close
        new_depth = depth + opens - closes
        while depth_stack and depth_stack[-1][0] > new_depth:
            _, var = depth_stack.pop()
            guarded_vars.discard(var)
        depth = new_depth

    return issues


def _check_duplicate_add_to_variable(lines):
    """Flag exact-duplicate consecutive add_to_variable / add_to_temp_variable lines.

    Identical adjacent lines are almost always copy-paste errors. Legitimate
    double-adds (e.g., intentionally adding 0.10 twice) should use the summed
    value directly.
    """
    src = _source(lines)
    issues = []
    for i in _lines_with(src, "add_to_"):
        # A matching line is neither blank nor a comment, so an equal previous
        # line is the unbroken chain the duplicate needs.
        if i and _RE_ADD_TO_VAR.match(src[i]) and src[i - 1].strip() == src[i].strip():
            issues.append(
                (
                    i + 1,
                    f"duplicate consecutive add_to_variable line (same as line"
                    f" {i}) -- likely copy-paste error; use the"
                    f" combined value in a single line",
                )
            )
    return issues


def _option_has_no_effects(src, start, end):
    """Whether the option block at src[start:end] holds nothing but a log."""
    tokens = src.tokens
    first = bisect_left(tokens, start + 1, key=lambda token: token[1])
    after = bisect_left(tokens, end + 1, key=lambda token: token[1])
    option = next(
        (
            node
            for node in _parse_script_nodes(tokens[first:after], 0)[0]
            if node.key == "option"
        ),
        None,
    )
    if option is None:
        return False
    keys = {child.key for child in option.children}
    return "log" in keys and keys <= _OPTION_NON_EFFECT_KEYS


def _check_empty_log_only_blocks(lines):
    """Flag effect blocks where log is the only effect.

    Covers every block MD logs from: event option / immediate, decision
    complete/remove/timeout/cancel_effect, idea on_add / on_remove, focus
    completion_reward / select_effect. A log with no effect beside it records
    a state change that never happened, so the whole block is dead -- delete
    it. Both the multi-line and the packed `key = { log = "..." }` shape are
    read; an empty block is left to the missing-log checks.
    """
    src = _source(lines)
    issues = []
    # Each finding needs a log statement in the block.
    if "log" not in src.raw:
        return issues
    openers = _lines_with(
        src,
        "option",
        "_effect",
        "on_add",
        "on_remove",
        "completion_reward",
        "immediate",
    )
    for start, end, match in _outer_blocks(
        src, openers, lambda i: _RE_LOGGED_EFFECT_BLOCK_OPEN.search(src.code[i])
    ):
        if match.group(1) == "option":
            log_only = _option_has_no_effects(src, start, end)
        else:
            if end - start == 1:
                code = src.code[start]
                inner = code[match.end() : code.rindex("}")].strip()
                content_lines = [inner] if inner else []
            else:
                content_lines = []
                for code in src.code[start + 1 : end - 1]:
                    code = code.strip()
                    if code:
                        content_lines.append(code)
            log_only = bool(content_lines) and all(
                _RE_LOG_ONLY_EFFECT.match(line) for line in content_lines
            )

        if log_only:
            issues.append(
                (
                    start + 1,
                    f'log = "..." is the only effect in this {match.group(1)} block -- '
                    "delete the block (a log records an effect that never runs)",
                )
            )
    return issues


def _check_is_x_nation_runtime(lines, filepath=""):
    """Flag is_X_nation triggers in runtime contexts (available, visible, effect).

    The is_X_nation scripted triggers iterate over tag lists and are relatively
    expensive. In runtime contexts (available, visible, effect blocks, limit clauses),
    use the pre-computed has_country_flag = X_flag instead for O(1) lookup.

    Safe to use in allowed = { } which is evaluated once at game start, in
    achievements' possible = { } (effectively an allowed -- evaluated once), and
    in common/scripted_triggers/ where these triggers are defined and compose each
    other (e.g. is_horn_of_africa_nation references is_somali_nation) -- the cost
    is realized at the call site, not the definition.
    """
    if "common/scripted_triggers" in filepath.replace("\\", "/"):
        return []
    src = _source(lines)
    if "_nation" not in src.raw:
        return []
    issues = []
    in_allowed = False
    allowed_depth = 0
    brace_depth = 0

    # Lines with no brace and no trigger move no depth and open no allowed.
    for row in sorted(set(src.brace_lines).union(_lines_with(src, "_nation"))):
        i = row + 1
        code = src.code[row]

        opens = src.opens[row]
        closes = src.closes[row]

        # Check for allowed / possible block start (possible = game-start gate too)
        if (
            _RE_ALLOWED_OPEN_WB.search(code) and "allowed_civil_war" not in code
        ) or _RE_POSSIBLE_OPEN_WB.search(code):
            in_allowed = True
            allowed_depth = brace_depth + opens - closes

        # Update brace depth after checking for allowed
        brace_depth += opens - closes

        # Check if we exited allowed block
        if in_allowed and brace_depth <= allowed_depth - 1:
            in_allowed = False
            allowed_depth = 0

        # Flag is_X_nation if not in allowed block
        if not in_allowed:
            match = _RE_IS_X_NATION.search(code)
            if match:
                nation_type = match.group(1) if match.group(1) else ""
                flag_name = (
                    f"{nation_type}nation_flag" if nation_type else "nation_flag"
                )
                # Only suggest a flag the codebase actually sets. Some triggers
                # (e.g. is_cartel_nation) have no flag fast path, so there is no
                # O(1) replacement to recommend.
                if flag_name not in _REAL_NATION_FLAGS:
                    continue
                # Skip the flag-definition site: an `if = { limit = { is_X_nation = yes } ... }`
                # whose body sets the matching X_nation_flag. That is the trigger->flag
                # conversion this check recommends; the O(n) trigger is unavoidable there.
                window = " ".join(lines[i - 1 : i + 2])
                if re.search(
                    r"set_country_flag\s*=\s*(?:\{\s*flag\s*=\s*)?"
                    + re.escape(flag_name)
                    + r"\b",
                    window,
                ):
                    continue
                issues.append(
                    (
                        i,
                        f"is_X_nation in runtime context -- use has_country_flag = {flag_name} for O(1) lookup (allowed = {{ }} is OK for game-start checks)",
                    )
                )

    return issues


def _match_member_ideas(text):
    """Return [(idea, array)] for each array-backed membership idea *text* tests.

    Returns [] (suppressed) when:
      - has_idea is inside a NOT block (filtering OUT members, not iterating them)
      - has_idea is nested inside an OVERLORD or other sub-scope check
      - The text contains an OR with non-array-backed ideas (too complex to convert)
    """
    hits = []
    for idea, array in _MEMBER_IDEA_TO_ARRAY.items():
        re_has, re_not, re_scope = _MEMBER_IDEA_PATTERNS[idea]
        if not re_has.search(text):
            continue
        if re_not.search(text):
            continue
        if re_scope.search(text):
            continue
        hits.append((idea, array))
    if hits:
        or_match = _RE_OR_CONTENT.search(text)
        if or_match:
            other_ideas = _RE_HAS_IDEA.findall(or_match.group(1))
            if any(x not in _MEMBER_IDEA_TO_ARRAY for x in other_ideas):
                return []
    return hits


_RE_ON_HOOK_OPEN = re.compile(r"\bon_(add|remove)\s*=\s*\{")
_RE_ADD_TO_GLOBAL_ARRAY = re.compile(
    r"add_to_array\s*=\s*\{\s*(?:array\s*=\s*)?(global\.\w+)"
)
_RE_REMOVE_FROM_GLOBAL_ARRAY = re.compile(
    r"remove_from_array\s*=\s*\{\s*(?:array\s*=\s*)?(global\.\w+)"
)


def _check_on_add_array_symmetry(lines):
    """Flag on_add blocks that add to a global array the sibling on_remove
    never removes from.

    An idea granted then removed leaves a stale array entry (the Arab League
    membership bug class). Siblings share the same enclosing block, so hooks
    are grouped by the innermost open block at their line.
    """
    issues = []
    src = _source(lines)
    # A finding is an add_to_array inside an on_add block.
    if "on_add" not in src.raw or "add_to_array" not in src.raw:
        return issues
    stack = []
    groups = {}
    # A hook opens a brace, so braceless lines touch neither hooks nor stack.
    for i in src.brace_lines:
        code = src.code[i]
        m = _RE_ON_HOOK_OPEN.search(code)
        if m:
            parent = stack[-1] if stack else -1
            text = " ".join(src.code[i : _block_end(src, i)])
            entry = groups.setdefault(parent, {"adds": [], "removes": set()})
            if m.group(1) == "add":
                for arr in _RE_ADD_TO_GLOBAL_ARRAY.findall(text):
                    entry["adds"].append((arr, i + 1))
            else:
                entry["removes"].update(_RE_REMOVE_FROM_GLOBAL_ARRAY.findall(text))
        for ch in _RE_BRACE.findall(code):
            if ch == "{":
                stack.append(i)
            elif stack:
                stack.pop()
    for entry in groups.values():
        for arr, ln in entry["adds"]:
            if arr not in entry["removes"]:
                issues.append(
                    (
                        ln,
                        f"on_add adds to {arr} but the sibling on_remove never"
                        f" removes from it -- removing the idea leaves a stale"
                        f" array entry",
                    )
                )
    return issues


def _check_every_country_member_array(lines):
    """Flag every_country/every_other_country over a membership idea when a
    pre-built array exists.

    The known member ideas (see _MEMBER_IDEA_TO_ARRAY) all have corresponding
    global arrays. for_each_scope_loop over the array iterates ~30 members
    instead of 200+ tags. See simplification-patterns.md § "Bloc membership
    loops".
    """
    issues = []
    src = _source(lines)
    # A finding needs a member has_idea in the loop's limit.
    if "has_idea" not in src.raw:
        return issues
    for open_line, end, open_match in _outer_blocks(
        src,
        _lines_with(src, "every_"),
        lambda i: _RE_EVERY_COUNTRY_OPEN.match(src[i]),
    ):
        block_code = src.code[open_line:end]
        # Display-only loops: for_each_scope_loop's tooltip param collapses
        # the per-country output these loops exist to render.
        if any("display_individual_scopes" in bc for bc in block_code):
            continue
        # Only check the first-level limit block, not nested if-limits.
        # The limit is typically within the first 5 lines of every_country.
        limit_text = ""
        depth = 0
        in_limit = False
        limit_depth_start = 0
        for bc in block_code[:30]:
            # Only match the every_country's own limit (depth == 1,
            # i.e. directly inside every_country = { }).
            # Reject lines where limit is preceded by if/else on the
            # same line (those are nested limits, not the top-level one).
            if (
                _RE_LIMIT_OPEN.search(bc)
                and depth == 1
                and not in_limit
                and not _RE_IF_ELSE_OPEN.search(bc)
            ):
                in_limit = True
                limit_depth_start = depth
            if in_limit:
                limit_text += " " + bc.strip()
                depth += bc.count("{") - bc.count("}")
                if depth <= limit_depth_start:
                    break
            else:
                depth += bc.count("{") - bc.count("}")

        hits = _match_member_ideas(limit_text)
        if hits:
            ideas = ", ".join(idea for idea, _ in hits)
            arrays = sorted({array for _, array in hits})
            token = open_match.group(1)
            guard = (
                " and keep the self-exclusion as if = { limit = { NOT = { tag = ROOT } } }"
                if token == "every_other_country"
                else ""
            )
            if len(arrays) == 1:
                advice = (
                    f"use for_each_scope_loop = {{ array = {arrays[0]} }}"
                    f" instead (narrower iteration, better performance){guard}"
                )
            else:
                advice = (
                    f"split into one for_each_scope_loop per array"
                    f" ({', '.join(arrays)}) with mutual-exclusion guards"
                    f" (see simplification-patterns.md){guard}"
                )
            issues.append(
                (open_line + 1, f"{token} with has_idea = {ideas} -- {advice}")
            )
    return issues


def _check_any_country_member_array(lines):
    """Flag any_country/any_other_country testing a membership idea when a
    pre-built array exists.

    any_of_scopes over the bloc's global array checks ~30 members instead of
    all 200+ tags. Trigger aggregations do NOT auto-skip dead array entries
    (annexed tags linger), so negated / all-quantified forms need an
    OR = { <condition> exists = no } guard.
    """
    issues = []
    src = _source(lines)
    # A finding needs a member has_idea in the loop body.
    if "has_idea" not in src.raw:
        return issues
    for open_line, end, open_match in _outer_blocks(
        src,
        _lines_with(src, "any_"),
        lambda i: _RE_ANY_COUNTRY_OPEN.match(src[i]),
    ):
        body = " ".join(code.strip() for code in src.code[open_line:end][:30])
        hits = _match_member_ideas(body)
        if hits:
            ideas = ", ".join(idea for idea, _ in hits)
            arrays = sorted({array for _, array in hits})
            if len(arrays) == 1:
                advice = f"use any_of_scopes = {{ array = {arrays[0]} }} instead"
            else:
                advice = (
                    f"use one any_of_scopes per array"
                    f" ({', '.join(arrays)}) inside an OR instead"
                )
            issues.append(
                (
                    open_line + 1,
                    f"{open_match.group(1)} with has_idea = {ideas} -- {advice}"
                    f" (checks only members; when negating or using"
                    f" all_of_scopes, add OR = {{ ... exists = no }} --"
                    f" stale array entries do not auto-skip in triggers)",
                )
            )
    return issues


def _check_influence_setter_scope(lines):
    """Flag change_influence_percentage temp-var setters that never reach the effect.

    Two silent no-op patterns (both valid syntax, so the engine logs nothing):
      - A `percent_change` setter in a file that never calls change_influence_percentage.
      - `percent_change` set inside an every_/random_*country loop with no
        change_influence_percentage = yes inside that same loop block; the loop
        re-scopes each pass, so the call (outside the loop) sees stale/default values.

    Does NOT touch absent tag_index/influence_target -- those default to
    ROOT.id / THIS.id and are intentionally omitted across the codebase.
    """
    issues = []
    src = _source(lines)
    setters = [
        i
        for i in _lines_with(src, "percent_change")
        if _RE_PERCENT_CHANGE_SETTER.search(src.code[i])
    ]
    if not setters:
        return issues

    file_has_call = any(
        _RE_CHANGE_INFLUENCE_CALL.search(src.code[i])
        for i in _lines_with(src, "percentage")
    )
    if not file_has_call:
        for i in setters:
            issues.append(
                (
                    i + 1,
                    "percent_change is set but change_influence_percentage = yes is never "
                    "called in this file -- the setter is a silent no-op",
                )
            )
        return issues

    for start, end, _match in _outer_blocks(
        src,
        _lines_with(src, "country"),
        lambda i: _RE_INFLUENCE_LOOP_OPEN.match(src.code[i]),
    ):
        block_code = src.code[start:end]
        has_setter = any(_RE_PERCENT_CHANGE_SETTER.search(c) for c in block_code)
        has_call = any(_RE_CHANGE_INFLUENCE_CALL.search(c) for c in block_code)
        if has_setter and not has_call:
            issues.append(
                (
                    start + 1,
                    "percent_change set inside a country-iteration loop with no "
                    "change_influence_percentage = yes in the same loop -- the call must "
                    "live inside the loop or it runs on stale/default values",
                )
            )
    return issues


def _check_check_var_ge_le(lines):
    """Flag check_variable blocks using inline >= or <= (silently mis-parsed)."""
    src = _source(lines)
    issues = []
    for i in _lines_with(src, "check_variable"):
        line_num = i + 1
        if src[i].strip().startswith("#"):
            continue
        cv_match = _RE_CHECK_VAR_GE_LE.search(src.code[i])
        if cv_match:
            op = cv_match.group(1)
            kind = "greater_than_or_equals" if op == ">=" else "less_than_or_equals"
            issues.append(
                (
                    line_num,
                    f"check_variable does not accept '{op}' inline (silently mis-parsed) -- "
                    f"use compare = {kind} or rewrite as a strict inequality",
                )
            )
    return issues


def _check_check_expr_bad_operand(lines):
    """Flag check_expr operands chained with a raw >/< comparator symbol
    (a check_variable-style leftover) instead of block form or a bare scalar."""
    src = _source(lines)
    issues = []
    for start, end, _match in _outer_blocks(
        src,
        _lines_with(src, "check_expr"),
        lambda i: _RE_CHECK_EXPR_OPEN.search(src.code[i]),
    ):
        for row in range(start, end):
            m = _RE_CHECK_EXPR_BAD_OPERAND.search(src.code[row])
            if m:
                op, sym = m.group(1), m.group(2)
                issues.append(
                    (
                        row + 1,
                        f"check_expr operand '{op}' chained with a raw '{sym}' -- "
                        f"use block form {op} = {{ value = X }} or a bare scalar "
                        f"({op} = X), not '{op} {sym} X'",
                    )
                )
    return issues


def _check_every_owned_controlled_state(lines):
    """Flag every_owned_controlled_state, which does not exist -- use every_controlled_state."""
    src = _source(lines)
    issues = []
    for i in _lines_with(src, "every_owned_controlled_state"):
        if src[i].strip().startswith("#"):
            continue
        if _RE_EVERY_OWNED_CONTROLLED_STATE.search(src.code[i]):
            issues.append(
                (
                    i + 1,
                    "every_owned_controlled_state does not exist -- use every_controlled_state",
                )
            )
    return issues


def _check_wrong_stat_trigger(lines):
    """Flag stat comparisons that use a nonexistent trigger name.

    The engine drops the unknown trigger, so the gate is never enforced. Inside
    check_variable and similar blocks the bare names are valid game variables.
    """
    issues = []
    src = _source(lines)
    # A wrong-stat match needs a < or > on its own line.
    if "<" not in src.raw and ">" not in src.raw:
        return issues
    depth = 0
    variable_depth = None
    # Braceless lines with no comparison move no depth and open no block.
    rows = sorted(set(src.brace_lines).union(_lines_with(src, "<", ">")))
    for row in rows:
        line_num = row + 1
        code = src.depth_code[row]
        if variable_depth is None:
            if _RE_VARIABLE_BLOCK_OPEN.search(code):
                variable_depth = depth
            else:
                for match in _RE_WRONG_STAT_TRIGGER.finditer(code):
                    wrong, op = match.groups()
                    right = _WRONG_STAT_TRIGGERS[wrong]
                    issues.append(
                        (
                            line_num,
                            f"{wrong} {op} is not a trigger -- use {right} {op}",
                        )
                    )
        depth += src.delta[row]
        if variable_depth is not None and depth <= variable_depth:
            variable_depth = None
    return issues


def _check_nor_block(lines):
    """Flag NOR, which is not a HOI4 trigger keyword.

    It parses as an unknown trigger and silently never matches. "Neither A nor
    B" is separate NOT blocks, or NOT = { OR = { A B } }.
    """
    src = _source(lines)
    issues = []
    for i in _lines_with(src, "NOR"):
        if src[i].strip().startswith("#"):
            continue
        if _RE_NOR.search(src.code[i]):
            issues.append(
                (
                    i + 1,
                    "NOR is not a HOI4 trigger keyword -- use separate NOT blocks "
                    "or NOT = { OR = { ... } }",
                )
            )
    return issues


_RE_ON_DAILY_TAG = re.compile(r"^\s*(on_daily_[A-Z]{3}[A-Z_]*)\s*=\s*\{")
_RE_SET_COUNTRY_FLAG = re.compile(r"\bset_country_flag\s*=\s*(\S+)")
_RE_CLR_COUNTRY_FLAG = re.compile(r"\bclr_country_flag\s*=\s*(\S+)")
_RE_STATEMENT_HEAD = re.compile(r"^([A-Za-z_][A-Za-z0-9_.]*)\s*=")

# Statement heads that carry no work of their own: control flow, the on_action
# wrapper, and the flag writes the check is looking for.
_AI_DAILY_CACHE_STRUCTURAL = frozenset(
    {
        "effect",
        "if",
        "else",
        "else_if",
        "hidden_effect",
        "set_country_flag",
        "clr_country_flag",
    }
)


def _check_ai_daily_flag_cache(lines, filepath=""):
    """Flag an on_daily_TAG block that only refreshes country flags.

    A daily set/clear pass over a boolean costs a tick and lags real game state
    by up to a day. When the readers are `ai_strategy` `enable` blocks or focus
    `ai_will_do` modifiers -- both already evaluated lazily by the engine -- the
    cache makes the check more expensive than writing the condition inline.
    """
    if "common/on_actions" not in filepath.replace("\\", "/"):
        return []

    src = _source(lines)
    issues = []
    for i, next_idx, header in _outer_blocks(
        src,
        _lines_with(src, "on_daily_"),
        lambda row: _RE_ON_DAILY_TAG.match(src.depth_code[row]),
    ):
        name = header.group(1)
        set_flags, clr_flags = set(), set()
        does_real_work = False
        limit_depth = None
        depth = 0
        for offset, code in enumerate(src.depth_code[i:next_idx]):
            stripped = code.strip()
            head = _RE_STATEMENT_HEAD.match(stripped)
            token = head.group(1) if head else None
            # Everything inside a limit is a trigger, not work the block performs.
            if limit_depth is None:
                if token == "limit":
                    limit_depth = depth
                elif offset and token and token != name:
                    set_flags.update(_RE_SET_COUNTRY_FLAG.findall(code))
                    clr_flags.update(_RE_CLR_COUNTRY_FLAG.findall(code))
                    if token not in _AI_DAILY_CACHE_STRUCTURAL:
                        does_real_work = True
            depth += src.delta[i + offset]
            if limit_depth is not None and depth <= limit_depth:
                limit_depth = None

        refreshed = sorted(set_flags & clr_flags)
        if refreshed and not does_real_work:
            issues.append(
                (
                    i + 1,
                    f"{name} only refreshes country flags ({', '.join(refreshed)}) -- "
                    "ai_strategy enable and focus ai_will_do are already evaluated "
                    "lazily; write the condition inline instead of caching it daily",
                )
            )
    return issues


_RE_ENEMIES_STRENGTH_RATIO = re.compile(r"\benemies_strength_ratio\s*>\s*([\d.]+)")
_RE_AI_STRATEGY_TYPE = re.compile(r"\bai_strategy\s*=\s*\{[^}]*?\btype\s*=\s*(\w+)")

# common/ai_strategy/MD_war_declaration_ai.txt brakes every country above this.
_MOD_WIDE_WAR_BRAKE_RATIO = 0.75


def _check_redundant_avoid_starting_wars(lines, filepath=""):
    """Flag a per-tag war brake already covered mod-wide.

    MD_avoid_new_wars_when_outmatched fires for every country at
    enemies_strength_ratio > 0.75. A per-tag avoid_starting_wars on a stricter
    ratio is a strict subset of it and can never fire on a tick it does not
    already own.
    """
    normalized = filepath.replace("\\", "/")
    if "common/ai_strategy/" not in normalized or normalized.endswith(
        "MD_war_declaration_ai.txt"
    ):
        return []

    src = _source(lines)
    issues = []
    # A finding needs both the ratio gate and the strategy type it brakes.
    if "enemies_strength_ratio" not in src.raw or "avoid_starting_wars" not in src.raw:
        return issues
    for i, next_idx, header in _outer_blocks(
        src,
        src.brace_lines,
        lambda row: not src[row].startswith((" ", "\t"))
        and _RE_AI_STRATEGY_BLOCK.match(src.depth_code[row]),
    ):
        block_code = src.depth_code[i:next_idx]
        text = "\n".join(block_code)
        enable_idx = next(
            (
                i + k
                for k, code in enumerate(block_code)
                if code.strip().startswith("enable")
            ),
            None,
        )
        if enable_idx is None:
            continue
        # The enable block closes inside the strategy, so its absolute end
        # is the one a walk over the strategy's own lines finds.
        enable_text = "\n".join(
            src.depth_code[enable_idx : _block_end(src, enable_idx)]
        )
        ratio = _RE_ENEMIES_STRENGTH_RATIO.search(enable_text)
        types = set(_RE_AI_STRATEGY_TYPE.findall(text))
        if (
            ratio
            and float(ratio.group(1)) >= _MOD_WIDE_WAR_BRAKE_RATIO
            and "has_war = yes" in enable_text
            and types == {"avoid_starting_wars"}
        ):
            issues.append(
                (
                    i + 1,
                    f"{header.group(1)} gates avoid_starting_wars on "
                    f"enemies_strength_ratio > {ratio.group(1)} -- a strict subset of "
                    "MD_avoid_new_wars_when_outmatched (> 0.75), so it never fires on "
                    "a tick that block does not already own",
                )
            )
    return issues


def _find_brace_close(text, open_pos):
    """Return the index in `text` of the brace matching the `{` at `open_pos`.

    Depth-counts every `{`/`}` from `open_pos` onward with no quote
    awareness. Returns `len(text)` if the braces never balance. Shared by
    the whole-file brace scans below.
    """
    close = find_unquoted_brace_close(text, open_pos)
    return len(text) if close == -1 else close


def _check_invalid_is_at_war(lines):
    """Flag is_at_war, which the engine rejects as an unknown trigger."""
    src = _source(lines)
    issues = []
    for i in _lines_with(src, "is_at_war"):
        if _RE_IS_AT_WAR.search(src.depth_code[i]):
            issues.append(
                (
                    i + 1,
                    "is_at_war is not a HOI4 trigger -- use has_war = yes/no",
                )
            )
    return issues


def _check_trade_modifier_outside_shared_effects(lines, filepath=""):
    """Flag the trade agreement and treaty opinion modifiers outside their shared effects.

    set_improved_trade_agreement and set_mutual_investment_treaty, which the
    diplomatic actions also call, apply them together with the partner arrays. A
    bare modifier gives the opinion with no agreement behind it, and checking the
    modifier misses agreements that exist.
    """
    if filepath.replace("\\", "/").endswith(_TRADE_MODIFIER_HOME):
        return []
    src = _source(lines)
    issues = []
    for i in _lines_with(src, "mutual_"):
        match = _RE_TRADE_MODIFIER.search(src.depth_code[i])
        if not match:
            continue
        keyword, modifier = match.groups()
        is_treaty = "investment" in modifier
        if keyword == "has_opinion_modifier":
            array = (
                "investment_treaty_partners"
                if is_treaty
                else "trade_agreement_partners"
            )
            fix = f"check is_in_array = {{ {array} = TAG }}"
        else:
            effect = (
                "set_mutual_investment_treaty"
                if is_treaty
                else "set_improved_trade_agreement"
            )
            fix = f"call {effect}"
        issues.append(
            (
                i + 1,
                f"{modifier} belongs to the shared effects in {_TRADE_MODIFIER_HOME} -- {fix} instead",
            )
        )
    return issues


def _check_has_opinion_modifier_block(lines):
    """Flag block-form has_opinion_modifier, which only accepts a modifier ID."""
    src = _source(lines)
    issues = []
    for i in _lines_with(src, "has_opinion_modifier"):
        if _RE_HAS_OPINION_MODIFIER_BLOCK.search(src.depth_code[i]):
            issues.append(
                (
                    i + 1,
                    "has_opinion_modifier takes a modifier ID, not a block",
                )
            )
    return issues


def _check_while_loop_max_iterations(lines):
    """Flag max_iterations inside while_loop_effect -- the engine ignores it.

    The loop keeps running on its own break condition, so the key reads as a
    safety bound that isn't there. Use `break = <var>` instead.
    """
    issues = []
    src = _source(lines)
    if "while_loop_effect" not in src.raw:
        return issues
    text = src.text
    for match in _RE_WHILE_LOOP_OPEN.finditer(text):
        i = _find_brace_close(text, match.end() - 1)
        body = text[match.end() : i]
        found = _RE_MAX_ITERATIONS.search(body)
        if found:
            issues.append(
                (
                    text.count("\n", 0, match.end() + found.start()) + 1,
                    "max_iterations is not a valid while_loop_effect key -- the "
                    "engine ignores it; bound the loop with its break variable",
                )
            )
    return issues


def _check_daily_mastery_index(lines):
    """Flag index inside add_daily_mastery -- the engine rejects it.

    The vanilla effects documentation lists an index filter, but the game logs
    Invalid effect 'index' for every such call.
    """
    issues = []
    src = _source(lines)
    if "add_daily_mastery" not in src.raw:
        return issues
    text = src.text
    for match in _RE_DAILY_MASTERY_OPEN.finditer(text):
        i = _find_brace_close(text, match.end() - 1)
        body = text[match.end() : i]
        for found in _RE_MASTERY_INDEX.finditer(body):
            issues.append(
                (
                    text.count("\n", 0, match.end() + found.start()) + 1,
                    "index is not a valid add_daily_mastery key -- the engine "
                    "rejects it (Invalid effect 'index'); filter with track, "
                    "sub_doctrine, grand_doctrine or folder",
                )
            )
    return issues


def _check_var_index_shorthand(lines):
    """Flag var:x^i shorthand -- an array read needs the full variable name."""
    src = _source(lines)
    issues = []
    for i in _lines_with(src, "var:"):
        if src[i].strip().startswith("#"):
            continue
        for match in _RE_VAR_INDEX_SHORTHAND.finditer(src.code[i]):
            issues.append(
                (
                    i + 1,
                    f"var:{match.group(1)}^ is the shorthand form -- write the "
                    f"full array name, e.g. var:my_array^i",
                )
            )
    return issues


def _block_body(text, body_start):
    """Body of the block whose opening brace is the character before body_start."""
    return text[body_start : _find_brace_close(text, body_start - 1)]


def _direct_child_matches(body, pattern):
    """Matches of pattern sitting at depth 0 of body -- its direct children."""
    found, depth, pos = [], 0, 0
    for match in pattern.finditer(body):
        segment = body[pos : match.start()]
        depth += segment.count("{") - segment.count("}")
        pos = match.start()
        if depth == 0:
            found.append(match)
    return found


def _read_dir_text(*parts, root=None):
    """Concatenated text of every .txt directly under the given mod directory."""
    directory = os.path.join(root or get_root_dir(), *parts)
    chunks = []
    try:
        filenames = sorted(os.listdir(directory))
    except OSError:
        return None
    for fname in filenames:
        if not fname.endswith(".txt"):
            continue
        try:
            with open(os.path.join(directory, fname), encoding="utf-8") as f:
                chunks.append(f.read())
        except OSError:
            continue
    return "\n".join(chunks)


@lru_cache(maxsize=None)
def _equipment_bonus_enum():
    return read_equipment_bonus_enum(get_root_dir())


def read_equipment_bonus_enum(root):
    """Tokens script_enum_equipment_bonus_type accepts, from common/script_enums.txt.

    Returns None when the file can't be read, which disables the check rather
    than reporting every bonus as unknown.
    """
    path = os.path.join(root, "common", "script_enums.txt")
    try:
        with open(path, encoding="utf-8-sig") as f:
            text = strip_comments(f.read())
    except OSError:
        return None
    match = re.search(r"\bscript_enum_equipment_bonus_type\s*=\s*\{", text)
    if not match:
        return None
    return frozenset(re.findall(r"[A-Za-z_]\w*", _block_body(text, match.end())))


@lru_cache(maxsize=None)
def _equipment_names():
    return read_equipment_names(get_root_dir())


def read_equipment_names(root):
    """Every equipment id the engine ends up with from common/units/equipment/.

    A clone is generated once per variant of the archetype it copies, so
    medium_tank_destroyer_chassis (cloning medium_tank_chassis) also yields
    medium_tank_destroyer_chassis_0 .. _6 -- names nothing declares but history
    files legitimately use. The directory is replace_path'd, so this is the whole
    universe. None when it can't be read.
    """
    text = _read_dir_text("common", "units", "equipment", root=root)
    if text is None:
        return None
    text = strip_comments(text)
    declared = set()
    clones = {}
    for block in _direct_child_matches(text, _RE_BLOCK_ENTRY):
        if block[1] not in {"equipments", "duplicate_archetypes"}:
            continue
        body = _block_body(text, block.end())
        for entry in _direct_child_matches(body, _RE_BLOCK_ENTRY):
            declared.add(entry[1])
            if block[1] == "duplicate_archetypes":
                base = _RE_ARCHETYPE.search(_block_body(body, entry.end()))
                if base:
                    clones[entry[1]] = base[1]
    generated = {
        clone + name[len(base) :]
        for clone, base in clones.items()
        for name in declared
        if name.startswith(base + "_")
    }
    return frozenset(declared | generated)


@lru_cache(maxsize=None)
def _decision_ids():
    """Every decision id in common/decisions/ (one tab in, under its category)."""
    text = _read_dir_text("common", "decisions")
    if text is None:
        return None
    return frozenset(_RE_DECISION_ENTRY.findall(text))


@lru_cache(maxsize=None)
def _opinion_modifier_names():
    """Every opinion modifier in common/opinion_modifiers/ (one tab in)."""
    text = _read_dir_text("common", "opinion_modifiers")
    if text is None:
        return None
    return frozenset(_RE_EQUIPMENT_ENTRY.findall(text))


@lru_cache(maxsize=None)
def _static_modifier_names():
    """Every static modifier in common/modifiers/ (column 0).

    Vanilla's own static modifiers load alongside these, so this set only backs
    the relation-modifier check, where every name MD uses is its own.
    """
    text = _read_dir_text("common", "modifiers")
    if text is None:
        return None
    return frozenset(_RE_MODIFIER_ENTRY.findall(text))


def _check_else_with_limit(lines):
    """Flag a limit as a direct child of an else block.

    else carries no condition of its own, so the engine rejects the block
    ("Unexpected limit in an else block") and the branch never runs -- the
    author meant else_if.
    """
    issues = []
    src = _source(lines)
    if "else" not in src.raw or "limit" not in src.raw:
        return issues
    text = src.text
    for match in _RE_ELSE_OPEN.finditer(text):
        body = _block_body(text, match.end())
        for limit in _direct_child_matches(body, _RE_LIMIT_OPEN):
            issues.append(
                (
                    text.count("\n", 0, match.end() + limit.start()) + 1,
                    "limit inside an else block -- else takes no condition, so the "
                    "engine rejects the block and the branch never runs; use else_if",
                )
            )
    return issues


def _check_log_nested_quote(lines):
    """Flag a log string carrying a second quoted run.

    A trailing `# "comment"` swallowed into the value closes the string early,
    and the engine reads the rest as effect tokens ("Unknown effect-type:
    Excellent"). The log line takes one quoted string and nothing else.
    """
    src = _source(lines)
    issues = []
    for i in _lines_with(src, "log"):
        line = src[i]
        if line.strip().startswith("#"):
            continue
        if _RE_LOG_MULTI_QUOTE.search(line):
            issues.append(
                (
                    i + 1,
                    "log string contains a second quoted run -- it closes the value "
                    "early and the engine parses the remainder as effects; keep the "
                    "log to one quoted string",
                )
            )
    return issues


def _check_equipment_bonus(lines):
    """Flag add_equipment_bonus with no name/project, or an unknown bonus type.

    Without `name` (a loc key) or `project` the engine drops the whole effect
    ("Name or special project need to be set"), and a bonus keyed on anything
    outside script_enum_equipment_bonus_type is rejected the same way. Vanilla
    archetype names (infantry_equipment, util_vehicle_equipment) are the usual
    culprit -- MD renamed them.
    """
    issues = []
    src = _source(lines)
    if "add_equipment_bonus" not in src.raw:
        return issues
    text = src.text
    for match in _RE_EQUIPMENT_BONUS_OPEN.finditer(text):
        enum = _equipment_bonus_enum()
        body = _block_body(text, match.end())
        line_num = text.count("\n", 0, match.start()) + 1
        if not _RE_EQUIPMENT_BONUS_NAME.search(body):
            issues.append(
                (
                    line_num,
                    "add_equipment_bonus has no name = <loc key> (or project) -- the "
                    "engine drops the whole effect",
                )
            )
        if enum is None:
            continue
        for bonus in _direct_child_matches(body, _RE_BONUS_OPEN):
            bonus_body = _block_body(body, bonus.end())
            for entry in _direct_child_matches(bonus_body, _RE_BLOCK_ENTRY):
                if entry.group(1) not in enum:
                    issues.append(
                        (
                            line_num,
                            f"add_equipment_bonus bonus type '{entry.group(1)}' is "
                            f"not in script_enum_equipment_bonus_type -- the engine "
                            f"rejects the bonus",
                        )
                    )
    return issues


def _check_equipment_type_defined(lines):
    """Flag an equipment effect naming equipment nothing defines.

    add_equipment_to_stockpile and friends take an id from
    common/units/equipment/; a vanilla archetype MD renamed (infantry_equipment,
    support_equipment) or a miscased variant is a silent no-op.
    """
    issues = []
    src = _source(lines)
    if not any(
        literal in src.raw
        for literal in ("add_equipment_", "send_equipment", "create_equipment_variant")
    ):
        return issues
    text = src.text
    for match in _RE_EQUIPMENT_EFFECT_OPEN.finditer(text):
        body = _block_body(text, match.end())
        type_match = _RE_BUILDING_TYPE.search(body)
        if not type_match:
            continue
        # Resolved only once a candidate is in hand (and cached from there), so a
        # file with no equipment effect never pays for the directory read.
        names = _equipment_names()
        if names is None or type_match.group(1) in names:
            continue
        issues.append(
            (
                text.count("\n", 0, match.end() + type_match.start()) + 1,
                f"{match.group(1)} type = {type_match.group(1)} is not defined in "
                f"common/units/equipment/ -- the effect is a silent no-op",
            )
        )
    return issues


def _check_equipment_read_defined(lines):
    """Flag a trigger or variable reading equipment nothing defines.

    has_equipment, stockpile_ratio's archetype and num_equipment@ take an id from
    common/units/equipment/. A renamed archetype left behind reads zero with no
    error, so the condition quietly never passes.
    """
    issues = []
    src = _source(lines)
    if not any(
        literal in src.raw
        for literal in ("has_equipment", "stockpile_ratio", "num_equipment")
    ):
        return issues
    text = src.text
    refs = []
    for match in _RE_HAS_EQUIPMENT_OPEN.finditer(text):
        body = _block_body(text, match.end())
        for entry in _RE_HAS_EQUIPMENT_ENTRY.finditer(body):
            refs.append(
                (match.end() + entry.start(), f"has_equipment {entry[1]}", entry[1])
            )
    for match in _RE_STOCKPILE_RATIO_OPEN.finditer(text):
        archetype = _RE_ARCHETYPE.search(_block_body(text, match.end()))
        if archetype:
            refs.append(
                (
                    match.end() + archetype.start(),
                    f"stockpile_ratio archetype = {archetype[1]}",
                    archetype[1],
                )
            )
    for match in _RE_EQUIPMENT_COUNT_VAR.finditer(text):
        refs.append((match.start(), match[0], match[2]))
    if not refs:
        return issues
    names = _equipment_names()
    if names is None:
        return issues
    for pos, ref, name in sorted(refs):
        if name not in names:
            issues.append(
                (
                    text.count("\n", 0, pos) + 1,
                    f"{ref} is not defined in common/units/equipment/ -- it always "
                    f"reads zero",
                )
            )
    return issues


def _check_active_decision_defined(lines):
    """Flag has_active_mission / has_active_decision naming no decision.

    The trigger resolves against common/decisions/; an id that isn't there logs
    "Invalid decision in has_active_timed_decision trigger" and reads as false
    forever, so whatever it guards fires unconditionally.
    """
    src = _source(lines)
    issues = []
    for i in _lines_with(src, "has_active_"):
        if src[i].strip().startswith("#"):
            continue
        for match in _RE_ACTIVE_DECISION.finditer(src.depth_code[i]):
            ids = _decision_ids()
            if ids is None or match.group(2) in ids:
                continue
            issues.append(
                (
                    i + 1,
                    f"{match.group(1)} = {match.group(2)} names no decision in "
                    f"common/decisions/ -- the trigger is always false",
                )
            )
    return issues


def _check_modifier_ref_defined(lines):
    """Flag add_opinion_modifier / add_relation_modifier naming nothing.

    Opinion modifiers come from the replace_path'd common/opinion_modifiers/,
    relation modifiers from common/modifiers/; either way the engine logs
    "missing static modifier definition" and applies nothing. Case counts on
    Linux, which is how UKR_World_Economical_Relations died beside the
    lowercase definition.
    """
    issues = []
    sources = {
        "opinion": ("common/opinion_modifiers/", _opinion_modifier_names),
        "relation": ("common/modifiers/", _static_modifier_names),
    }
    src = _source(lines)
    if "add_relation_modifier" not in src.raw and "add_opinion_modifier" not in src.raw:
        return issues
    text = src.text
    for match in _RE_RELATION_MODIFIER.finditer(text):
        directory, load = sources[match.group(1)]
        names = load()
        if names is None or match.group(2) in names:
            continue
        issues.append(
            (
                text.count("\n", 0, match.start(2)) + 1,
                f"add_{match.group(1)}_modifier modifier = {match.group(2)} is not "
                f"defined in {directory} -- nothing is applied",
            )
        )
    return issues


def _add_to_faction_value_ok(value):
    """True when value is a country add_to_faction can take: a 3-letter tag, a
    country scope keyword or dotted scope chain (PREV.PREV), a var:/event_target:
    ref, or a dynamic [square-bracket] token. A faction name (BRICS, lowercase
    ids) is none of these and is flagged.
    """
    return (
        (len(value) == 3 and _RE_TAG_SCOPE.match(value) is not None)
        or value in _ADD_TO_FACTION_SCOPE_KEYWORDS
        or value.startswith(("var:", "event_target:"))
        or "." in value
        or "[" in value
    )


def _check_add_to_faction_country(lines):
    """Flag add_to_faction with a non-country argument (a faction name).

    add_to_faction adds the ARGUMENT country to the current scope's faction, so
    it takes a country tag or scope ref (ROOT/FROM/PREV/THIS/var:), never a
    faction id -- add_to_faction = BRICS silently does nothing since BRICS is a
    faction, not a country. To add a member to a bloc, scope to a faction member
    and pass the new member's tag.
    """
    src = _source(lines)
    issues = []
    for i in _lines_with(src, "add_to_faction"):
        if src[i].strip().startswith("#"):
            continue
        for m in _RE_ADD_TO_FACTION.finditer(src.depth_code[i]):
            value = m.group(1)
            if not _add_to_faction_value_ok(value):
                issues.append(
                    (
                        i + 1,
                        f"add_to_faction = {value} is not a country -- add_to_faction "
                        f"takes a country tag or scope (ROOT/FROM/PREV/THIS/var:), not a "
                        f"faction name; it adds that country to the current scope's faction",
                    )
                )
    return issues


def _check_create_faction_deprecated(lines):
    """Flag create_faction = X, deprecated in MD in favor of
    create_faction_from_template for DLC compatibility.
    """
    src = _source(lines)
    issues = []
    for i in _lines_with(src, "create_faction"):
        if src[i].strip().startswith("#"):
            continue
        if _RE_CREATE_FACTION_DEPRECATED.search(src.depth_code[i]):
            issues.append(
                (
                    i + 1,
                    "create_faction is deprecated -- use create_faction_from_template "
                    "= TEMPLATE instead for DLC compatibility",
                )
            )
    return issues


def _check_random_select_amount_literal(lines):
    """Flag random_select_amount set to anything but an integer literal."""
    src = _source(lines)
    issues = []
    for i in _lines_with(src, "random_select_amount"):
        if src[i].strip().startswith("#"):
            continue
        m = _RE_RANDOM_SELECT_AMOUNT.search(src.code[i])
        if m and not _RE_BARE_INT.match(m.group(1)):
            issues.append(
                (
                    i + 1,
                    f"random_select_amount = {m.group(1)} is not an integer literal -- "
                    f"random_select_amount requires a literal int",
                )
            )
    return issues


def _check_stat_effect_magnitude(lines):
    """Flag add_stability / add_war_support set to a literal of magnitude 1 or more.

    Both effects take a fraction. A variable or an expression is left alone.
    """
    src = _source(lines)
    issues = []
    for i in _lines_with(src, "add_stability", "add_war_support"):
        if src[i].strip().startswith("#"):
            continue
        code = src.depth_code[i]
        for match in _RE_STAT_EFFECT_VALUE.finditer(code):
            token = match.group(2).rstrip("}")
            if not _RE_BARE_NUMBER.match(token):
                continue
            if _RE_STAT_EFFECT_MATH.match(code[match.end() :]):
                continue
            if abs(float(token)) < 1:
                continue
            effect = match.group(1)
            issues.append(
                (
                    i + 1,
                    f"{effect} = {token} is at least 100% -- "
                    f"{effect} takes a fraction (0.05 is 5%)",
                )
            )
    return issues


def _check_tautological_or(lines):
    """Flag OR = { X = yes X = no } blocks, which are always true."""
    src = _source(lines)
    issues = []
    for i in _lines_with(src, "OR"):
        line_num = i + 1
        if src[i].strip().startswith("#"):
            continue
        or_match = _RE_TAUTOLOGICAL_OR.search(src.code[i])
        if (
            or_match
            and or_match.group(1) == or_match.group(3)
            and ({or_match.group(2), or_match.group(4)} == {"yes", "no"})
        ):
            token = or_match.group(1)
            issues.append(
                (
                    line_num,
                    f"tautological OR = {{ {token} = yes {token} = no }} is always true -- "
                    "remove the OR (fold any intended amount into base = N)",
                )
            )
    return issues


def _find_focus_log_mismatches(lines):
    """Return (line_idx, tok_start, tok_end, focus_id, bad_token) for each
    log = "...Focus <token>" line inside a focus/shared_focus/joint_focus block
    where token doesn't match the block's own id.

    Suppressed when the mismatched token is completed/unlocked elsewhere in the
    same block via complete_national_focus / unlock_national_focus -- that's a
    focus intentionally completing or unlocking a sibling and logging the
    sibling's id, not a copy-paste bug. Shared by _check_focus_log_id and
    fix_log_ids.py so both use the same detection.
    """
    src = _source(lines)
    results = []
    for start, end, _match in _outer_blocks(
        src,
        _lines_with(src, "focus"),
        lambda i: _RE_FOCUS_ANY_BLOCK_OPEN.match(src[i]),
    ):
        code_lines = src.code[start:end]
        text = "".join(code_lines)
        id_match = _RE_FOCUS_ID_IN_BLOCK.search(text)
        if not id_match:
            continue
        focus_id = id_match.group(1)
        suppressed = set(_RE_COMPLETE_FOCUS.findall(text)) | set(
            _RE_UNLOCK_FOCUS.findall(text)
        )
        for k, cl in enumerate(code_lines):
            m = _RE_LOG_FOCUS_TOKEN.search(cl)
            if m:
                token = m.group(1)
                if token != focus_id and token not in suppressed:
                    results.append((start + k, m.start(1), m.end(1), focus_id, token))
    return results


def _check_focus_log_id(lines):
    """Flag log = "...Focus <token>" lines whose token doesn't match the
    enclosing focus/shared_focus/joint_focus block's own id -- almost always a
    copy-paste leftover from duplicating a neighboring focus.
    """
    issues = []
    for line_idx, _s, _e, focus_id, token in _find_focus_log_mismatches(lines):
        issues.append(
            (
                line_idx + 1,
                f"log references Focus {token}, but the enclosing focus is "
                f"{focus_id} -- likely copy-paste; fix the log id",
            )
        )
    return issues


def _log_messages(src):
    for row in _lines_with(src, "log"):
        line = src.code[row]
        if _RE_DISABLED_LOG.match(src[row]):
            line = strip_inline_comment(src[row].replace("#", " ", 1))
        for log in _RE_LOG_TEXT.finditer(line):
            yield row, line, *log.span(1)


def _log_block_getters(src, key, scopes):
    opener = re.compile(rf"\b{key}\s*=\s*\{{")
    disabled_opener = re.compile(rf"^\s*#\s*{key}\s*=\s*\{{")
    for start in _lines_with(src, key):
        disabled = disabled_opener.match(src[start])
        if not disabled and not opener.search(src.depth_code[start]):
            continue
        depth = 0
        for row in range(start, len(src)):
            code = src.depth_code[row]
            if disabled:
                if code.strip():  # A partial comment block must not scope live code.
                    break
                code = _code_for_depth(src[row].replace("#", " ", 1))
            if "log" in src[row]:
                # A block nested inside the option or effect can change THIS.
                prefix = code.partition("log")[0]
                direct = depth + prefix.count("{") - prefix.count("}") <= 2
                yield row, {**scopes, "THIS": "GetName" if direct else None}
            depth += code.count("{") - code.count("}")
            if depth <= 0:
                break


def _log_scope_getters(src, decisions):
    """Only infer non-subject scopes where the enclosing block defines them."""
    if decisions:
        if not _RE_LOG_FROM.search(src.raw):
            return
        for start, end in _iter_decision_subblocks(src):
            rows = [i for i in range(start, end) if _RE_LOG_FROM.search(src[i])]
            if rows:
                getter = decision_target_getter(src[start:end])
                for row in rows:
                    yield row, {"FROM": getter}
        return
    for key in NON_COUNTRY_LOG_EVENTS:
        yield from _log_block_getters(src, key, {"ROOT": "GetName"})
    yield from _log_block_getters(
        src, "on_operation_completed", {"FROM": "GetTag", "ROOT": "GetTag"}
    )


def _find_log_subject_names(lines, decisions=False):
    """Yield log replacement spans. A literal country has no safe inferred scope."""
    src = _source(lines)
    getters = dict(_log_scope_getters(src, decisions))
    for row, line, start, end in _log_messages(src):
        literal = _RE_LOG_LITERAL.match(line, start, end)
        if literal and literal[1].strip() not in {"ERROR", "GLOBAL"}:
            yield row, *literal.span(1), None, literal[1]
        subject = _RE_LOG_SUBJECT.match(line, start, end)
        scopes = getters.get(row, {})
        for ref in _RE_LOG_GETTER.finditer(line, start, end):
            is_subject = subject and ref.start() == subject.end()
            expected = scopes.get(ref[1].upper(), "GetTag" if is_subject else None)
            if expected and ref[2] != expected:
                yield row, *ref.span(2), expected, ref[2]


def _check_log_subject_name(lines, decisions=False):
    """Check the country subject and targets whose scope the script establishes."""
    issues = []
    for row, _, _, fix, found in _find_log_subject_names(lines, decisions):
        if fix == "GetName":
            message = f"log uses {found} for a non-country scope -- use GetName"
        else:
            message = (
                f"log names its country with {found} -- use GetTag so run reports "
                "can tell countries apart"
            )
        issues.append((row + 1, message))
    return issues


def _idea_lifecycle_nodes(src):
    """Yield (idea_id, node) for each on_add/on_remove directly in an idea, read from
    the ideas > category > idea layout of common/ideas/ files."""
    for root in src.tree:
        if root.key != "ideas":
            continue
        for category in root.children:
            for idea in category.children:
                for node in idea.children:
                    if node.key in ("on_add", "on_remove"):
                        yield idea.key, node


def _find_idea_log_mismatches(lines):
    """Return (line_idx, tok_start, tok_end, idea_id, bad_token) for each stock
    on_add/on_remove log naming an idea other than the enclosing one. Shared by
    _check_idea_log_id and fix_log_ids.py.
    """
    src = _source(lines)
    results = []
    if "log" not in src.raw:
        return results
    owners = {node.line - 1: idea for idea, node in _idea_lifecycle_nodes(src)}
    for start, end, _match in _outer_blocks(src, sorted(owners), lambda _i: True):
        for row in range(start, end):
            m = STOCK_IDEA_LOG_RE.search(src.code[row])
            if m and m.lastgroup is not None and m[m.lastgroup] != owners[start]:
                tstart, tend = m.span(m.lastgroup)
                results.append((row, tstart, tend, owners[start], m[m.lastgroup]))
    return results


def _check_idea_log_id(lines):
    """Flag stock idea logs naming another idea -- almost always a copy-paste
    leftover from duplicating a neighboring idea."""
    return [
        (
            line_idx + 1,
            f"log references idea {token}, but the enclosing idea is {idea_id} -- "
            "likely copy-paste; fix the log id",
        )
        for line_idx, _s, _e, idea_id, token in _find_idea_log_mismatches(lines)
    ]


def _check_idea_log_not_needed(lines):
    """Warn on an idea on_add/on_remove log beside nothing but tooltips. A tooltip
    changes no state, so the log records nothing and only adds I/O. A block with no
    other statement is _check_empty_log_only_blocks' finding."""
    src = _source(lines)
    issues = []
    if "log" not in src.raw:
        return issues
    for idea, node in _idea_lifecycle_nodes(src):
        keys = {child.key for child in node.children}
        if "log" in keys and len(keys) > 1 and keys <= _LOG_NOT_NEEDED_KEYS:
            issues.append(
                (
                    node.line,
                    f"{node.key} of {idea} only shows tooltips, so its log records "
                    "no state change -- drop the log",
                )
            )
    return issues


def _decision_log_token_span(line):
    """Return (token, start, end) for the id referenced by a
    `log = "...Decision ..."` line, skipping leading filler words
    (_DECISION_LOG_FILLER_WORDS), or None if the line has no such log
    statement (or nothing substantive follows the filler words). A log with
    no "Decision" word counts when it is only the standard prefix and one id.
    """
    marker = _RE_LOG_DECISION_MARKER.search(line)
    if not marker:
        bare = _RE_LOG_BARE_ID.search(line)
        return (bare.group(1), bare.start(1), bare.end(1)) if bare else None
    pos = marker.end()
    while True:
        m = _RE_NEXT_WORD.match(line, pos)
        if not m:
            return None
        token = m.group(1)
        if token.lower() in _DECISION_LOG_FILLER_WORDS:
            pos = m.end()
            continue
        # An id that runs into [?...] is built at runtime.
        if line.startswith("[", m.end(1)):
            return None
        return token, m.start(1), m.end(1)


def _find_decision_log_mismatches(lines):
    """Return (line_idx, tok_start, tok_end, decision_id, bad_token) for each
    log = "...Decision ..." line inside a decision block whose referenced id
    doesn't match the enclosing decision's own key.

    Enclosing decision = the block key at depth 1 (the category is depth 0),
    same category/decision traversal as _check_decision_allowed_dynamic.
    Shared by _check_decision_log_id and fix_log_ids.py.
    """
    src = _source(lines)
    results = []
    for start, end in _iter_decision_subblocks(src):
        dec_id_match = _RE_BLOCK_ID.match(src[start])
        dec_id = dec_id_match.group(1) if dec_id_match else None
        if not dec_id:
            continue
        for row in range(start, end):
            token_span = _decision_log_token_span(src.code[row])
            if token_span:
                token, tstart, tend = token_span
                if token != dec_id:
                    results.append((row, tstart, tend, dec_id, token))
    return results


def _check_decision_log_id(lines):
    """Flag log = "...Decision ..." lines whose referenced id doesn't match
    the enclosing decision (tolerating remove/complete/completed/timeout/
    cancel/effect filler words: "Decision remove X", "Decision cancel effect
    X") -- almost always a copy-paste leftover from duplicating a neighboring
    decision.
    """
    issues = []
    for line_idx, _s, _e, dec_id, token in _find_decision_log_mismatches(lines):
        issues.append(
            (
                line_idx + 1,
                f"log references Decision {token}, but the enclosing decision "
                f"is {dec_id} -- likely copy-paste; fix the log id",
            )
        )
    return issues


def _iter_event_log_mismatches(lines):
    """Yield (line_idx, start, end, replacement, token, own_name, kind).

    kind is "id" when the log cites a different option/event id, or "letter"
    when a bare event id is followed by the wrong "Option <letter>". Shared
    by _find_event_log_mismatches and _check_event_log_id.
    """
    src = _source(lines)
    option_rows = _lines_with(src, "option")
    for start, end, _match in _outer_blocks(
        src,
        _lines_with(src, "_event"),
        lambda i: _RE_EVENT_DEF_OPEN.match(src[i]),
    ):
        event_id = None
        for code in src.code[start:end]:
            m = _RE_EVENT_ID_IN_BLOCK.match(code)
            if m:
                event_id = m.group(1)
                break
        if not event_id:
            continue
        # Options sit after the header line and before the closing line, and
        # each closes inside the event.
        inner = option_rows[
            bisect_right(option_rows, start) : bisect_left(option_rows, end - 1)
        ]
        for opt_start, opt_end, _option in _outer_blocks(
            src, inner, lambda j: _RE_OPTION_BLOCK_OPEN.search(src.code[j])
        ):
            own_name = None
            depth = 0
            for row in range(opt_start, opt_end):
                # Deeper than 1 is an effect's own name (add_tech_bonus).
                if depth == 1:
                    nm = _RE_OPTION_NAME_IN_BLOCK.match(src.code[row])
                    if nm:
                        own_name = nm.group(1)
                        break
                depth += src.delta[row]
            own_suffix = None
            if own_name and own_name.startswith(event_id + "."):
                own_suffix = own_name[len(event_id) + 1 :]
            for row in range(opt_start, opt_end):
                obl_code = src.code[row]
                used_event_word = True
                m = _RE_LOG_EVENT_TOKEN.search(obl_code)
                if m is None:
                    used_event_word = False
                    m = _RE_LOG_EVENT_EXECUTED_TOKEN.search(
                        obl_code
                    ) or _RE_LOG_EVENT_BARE_TOKEN.search(obl_code)
                if m is None:
                    continue
                token = m.group(1)
                if own_name and token == own_name:
                    continue
                if token == event_id:
                    if used_event_word:
                        om = _RE_LOG_EVENT_OPTION_SUFFIX.match(obl_code, m.end())
                        if (
                            om
                            and own_suffix
                            and om.group(1).lower() != own_suffix.lower()
                        ):
                            yield (
                                row,
                                om.start(1),
                                om.end(1),
                                own_suffix,
                                om.group(1),
                                own_name,
                                "letter",
                            )
                    continue
                # News/cartel options often reuse another event's loc key in
                # `name =` while the log cites this event's own dotted id.
                this_event_dotted = token.startswith(event_id + ".")
                name_is_this_event = bool(
                    own_name and own_name.startswith(event_id + ".")
                )
                if this_event_dotted and not name_is_this_event:
                    continue
                if own_name:
                    yield (
                        row,
                        m.start(1),
                        m.end(1),
                        own_name,
                        token,
                        own_name,
                        "id",
                    )


def _find_event_log_mismatches(lines):
    """Return (line_idx, tok_start, tok_end, replacement, bad_token) for each
    option log whose cited id doesn't match the option's own `name = `.

    Shared by _check_event_log_id and fix_log_ids.py so both use the same
    detection.
    """
    return [
        (row, start, end, replacement, token)
        for row, start, end, replacement, token, _name, _kind in _iter_event_log_mismatches(
            lines
        )
    ]


def _check_event_log_id(lines):
    """Flag option logs whose cited id doesn't match the option's own name.

    Covers `Event <token>` (with optional `Option <letter>`), and the
    canonical `<id> executed` form that omits the Event word.

    Ground-truthed against the option's own `name = ` line rather than a
    computed sequential letter: option lettering isn't always contiguous
    (e.g. singapore.101 skips from .c straight to .e), so a position-based
    a/b/c/... expectation would false-positive on those.

    Only top-level event definitions count (column 0); a nested
    `country_event = { id = X days = N }` is a scheduling effect call, not a
    definition, and is skipped since it never starts at column 0.
    """
    issues = []
    for row, _s, _e, _repl, token, own_name, kind in _iter_event_log_mismatches(lines):
        if kind == "letter":
            issues.append(
                (
                    row + 1,
                    f"log says Option {token} but "
                    f"this option's own name is "
                    f"{own_name} -- fix the option "
                    f"letter",
                )
            )
        else:
            issues.append(
                (
                    row + 1,
                    f"log references Event {token}, but this "
                    f"option's own name is {own_name} -- "
                    f"likely copy-paste; fix the log id",
                )
            )
    return issues


def _explode_braces(line):
    """Split one line into pseudo-lines at every brace.

    `ai_chance = { base = 5 modifier = { factor = 2 has_war = no } }` is valid
    and appears in events/, but a one-element block hides its children from the
    scan below. Exploding on braces gives those children a line each.
    """
    out, buf = [], ""
    for ch in line:
        buf += ch
        if ch in "{}":
            out.append(buf)
            buf = ""
    if buf.strip():
        out.append(buf)
    return out


def _direct_child_blocks(lines, opener):
    """Yield direct child blocks matching opener as (offset, block)."""
    if len(lines) == 1:
        lines = _explode_braces(lines[0])
    i = 1
    while i < len(lines) - 1:
        code = strip_inline_comment(lines[i])
        if opener.search(code):
            block, i_next = _get_block(lines, i)
            yield i, block
            i = i_next
        elif "{" in _code_for_depth(lines[i]):
            _block, i = _get_block(lines, i)
        else:
            i += 1


def _ai_zero_modifier_conditions(modifier_block):
    """Classify one ai_chance modifier as it applies under the target state.

    Returns (kind, is_bankruptcy) where kind is "zero" for a factor = 0 gated on
    historical focus or bankruptcy, "add" for a positive addition gated the same
    way, and "none" for anything this check cannot reason about.
    """
    code = " ".join(strip_inline_comment(line) for line in modifier_block)
    if re.search(r"\bNOT\s*=", code):
        return "none", False

    body_start = code.find("{")
    body_end = code.rfind("}")
    if body_start < 0 or body_end <= body_start:
        return "none", False

    body = code[body_start + 1 : body_end]
    assignments = []
    cursor = 0
    for match in _RE_AI_ASSIGNMENT.finditer(body):
        if body[cursor : match.start()].strip():
            return "none", False
        assignments.append(match.groups())
        cursor = match.end()
    if body[cursor:].strip():
        return "none", False

    factor_zero = False
    positive_add = False
    has_target_condition = False
    has_bankruptcy_condition = False
    for key, value in assignments:
        if key == "factor" and value in {"0", "0.0", "0.00"}:
            factor_zero = True
        elif key == "add":
            try:
                positive_add = float(value) > 0
            except ValueError:
                return "none", False
            if not positive_add:
                return "none", False
        elif key == "is_historical_focus_on" and value == "yes":
            has_target_condition = True
        elif key == "has_active_mission" and value == "bankruptcy_incoming_collapse":
            has_target_condition = True
            has_bankruptcy_condition = True
        else:
            return "none", False

    if factor_zero and has_target_condition:
        return "zero", has_bankruptcy_condition
    if positive_add and (has_target_condition or len(assignments) == 1):
        # An addition with no condition of its own applies under the target
        # state as well, so it restores an option an earlier factor = 0 zeroed.
        return "add", has_bankruptcy_condition
    return "none", False


def _event_option_zeroes_historical_bankruptcy(option_block):
    for _offset, ai_block in _direct_child_blocks(option_block, _RE_AI_CHANCE_OPEN):
        # AI weight operations apply in order, so a later addition undoes an
        # earlier factor = 0 and the option stays selectable.
        zeroes_option = False
        has_bankruptcy_zero = False
        for _modifier_offset, modifier_block in _direct_child_blocks(
            ai_block, _RE_AI_MODIFIER_OPEN
        ):
            kind, is_bankruptcy = _ai_zero_modifier_conditions(modifier_block)
            if kind == "zero":
                zeroes_option = True
                has_bankruptcy_zero = has_bankruptcy_zero or is_bankruptcy
            elif kind == "add":
                zeroes_option = False
                has_bankruptcy_zero = False
        return zeroes_option, has_bankruptcy_zero
    return False, False


_RE_NOT_BLOCK_OPEN = re.compile(r"\bNOT\s*=\s*\{")


def _negates_bankruptcy_mission(code):
    """Whether the bankruptcy mission sits inside a NOT block in `code`.

    Testing for a NOT and for the mission independently would also match an
    unrelated negation standing beside a positive mission check.
    """
    cursor = 0
    while True:
        match = _RE_NOT_BLOCK_OPEN.search(code, cursor)
        if not match:
            return False
        open_pos = code.index("{", match.start())
        close_pos = _find_brace_close(code, open_pos)
        if (
            "has_active_mission = bankruptcy_incoming_collapse"
            in code[open_pos:close_pos]
        ):
            return True
        cursor = match.end()


def _option_unavailable_under_bankruptcy(option_block):
    """Whether the option's own trigger rules it out under bankruptcy.

    Such an option is not a usable fallback, so it must not suppress the
    finding just because its AI weight was never zeroed.
    """
    for _offset, trigger_block in _direct_child_blocks(
        option_block, _RE_TRIGGER_BLOCK_OPEN
    ):
        code = " ".join(strip_inline_comment(line) for line in trigger_block)
        if _negates_bankruptcy_mission(code):
            return True
    return False


def _check_event_ai_historical_bankruptcy_fallback(lines):
    """Require an eligible AI fallback when bankruptcy disables event spending."""
    issues = []
    src = _source(lines)
    # A finding needs one option zeroed on the bankruptcy mission itself.
    if "bankruptcy_incoming_collapse" not in src.raw:
        return issues
    for start, end, _match in _outer_blocks(
        src,
        _lines_with(src, "_event"),
        lambda i: _RE_EVENT_DEF_OPEN.match(src[i]),
    ):
        event_block = src[start:end]
        event_id = None
        for code in src.code[start:end]:
            match = _RE_EVENT_ID_IN_BLOCK.match(code)
            if match:
                event_id = match.group(1)
                break

        option_states = []
        for _offset, option_block in _direct_child_blocks(
            event_block, _RE_OPTION_BLOCK_OPEN
        ):
            zeroes, bankruptcy = _event_option_zeroes_historical_bankruptcy(
                option_block
            )
            if _option_unavailable_under_bankruptcy(option_block):
                zeroes = True
            option_states.append((zeroes, bankruptcy))

        if (
            event_id
            and option_states
            and all(zeroes for zeroes, _bankruptcy in option_states)
            and any(bankruptcy for _zeroes, bankruptcy in option_states)
        ):
            issues.append(
                (
                    start + 1,
                    f"event {event_id} gives every AI option factor 0 under "
                    "historical focus plus bankruptcy -- keep at least one "
                    "sub-$5 or non-spending fallback eligible",
                )
            )

    return issues


def _check_hidden_trigger_in_ctt(lines):
    """Flag hidden_trigger = { } at relative depth 1 inside
    custom_trigger_tooltip.

    Everything inside custom_trigger_tooltip besides the tooltip line is
    already the hidden trigger the tooltip describes -- wrapping it in
    hidden_trigger adds a redundant nesting level with no effect.
    """
    issues = []
    src = _source(lines)
    if "hidden_trigger" not in src.raw:
        return issues
    for start, end, _match in _outer_blocks(
        src,
        _lines_with(src, "custom_trigger_tooltip"),
        lambda i: _RE_CUSTOM_TRIGGER_TOOLTIP_OPEN.search(src.depth_code[i]),
    ):
        depth = src.delta[start]
        for j in range(start + 1, end):
            if depth == 1 and _RE_HIDDEN_TRIGGER_OPEN.search(src.depth_code[j]):
                issues.append(
                    (
                        j + 1,
                        "hidden_trigger = { } directly inside "
                        "custom_trigger_tooltip is redundant -- unwrap its "
                        "children to the tooltip's own depth",
                    )
                )
            depth += src.delta[j]
    return issues


class _Node:
    """One `key = value` or `key = { ... }` statement, with its 1-based line."""

    __slots__ = ("key", "op", "value", "line", "children")

    def __init__(self, key, op, value, line, children):
        self.key = key
        self.op = op
        self.value = value
        self.line = line
        self.children = children


def _parse_script_nodes(tokens, i):
    """Recursive-descent parse of (token, line) pairs into a _Node tree.
    Returns (children, index_after_the_closing_brace).
    """
    children = []
    n = len(tokens)
    while i < n:
        tok, line = tokens[i]
        if tok == "}":
            return children, i + 1
        if i + 2 < n and tokens[i + 1][0] in _NODE_OPERATORS:
            op = tokens[i + 1][0]
            if tokens[i + 2][0] == "{":
                sub, i = _parse_script_nodes(tokens, i + 3)
                children.append(_Node(tok, op, None, line, sub))
            else:
                children.append(_Node(tok, op, tokens[i + 2][0], line, []))
                i += 3
            continue
        i += 1
    return children, i


def _check_bare_statement_token(lines):
    """Flag a lone word inside a trigger/effect block (NOT = { my_trigger }).
    The parser rejects it as an unexpected token; the call needs "= yes".
    """
    tokens = _source(lines).tokens
    issues = []
    stack = []
    i = 0
    n = len(tokens)
    while i < n:
        tok, line = tokens[i]
        if tok == "{":
            opened_by_key = i >= 2 and tokens[i - 1][0] in _NODE_OPERATORS
            stack.append(tokens[i - 2][0] if opened_by_key else None)
            i += 1
            continue
        if tok == "}":
            if stack:
                stack.pop()
            i += 1
            continue
        if i + 1 < n and tokens[i + 1][0] in _NODE_OPERATORS:
            i += 2 if i + 2 < n and tokens[i + 2][0] == "{" else 3
            continue
        if (
            stack
            and stack[-1] in _STATEMENT_BLOCK_KEYS
            and not (len(stack) > 1 and stack[-2] in _LIST_PARENT_KEYS)
            and _RE_BARE_IDENTIFIER.match(tok)
        ):
            issues.append(
                (
                    line,
                    f'bare "{tok}" inside {stack[-1]} = {{ }}: '
                    'add "= yes" to call the scripted trigger/effect',
                )
            )
        i += 1
    return issues


def _first_child(node, key):
    for child in node.children:
        if child.key == key:
            return child
    return None


def _is_b_guard(node):
    """NOT = { check_variable = { b = N } } -- the cascade guard every tier past the
    first carries, not a discriminating condition."""
    if node.key != "NOT" or len(node.children) != 1:
        return False
    check = node.children[0]
    return (
        check.key == "check_variable"
        and len(check.children) == 1
        and check.children[0].key == "b"
    )


def _leader_tier_check(limit):
    """(counter_name, tier_number) for a limit's `check_variable = { X_leader = N }`."""
    for child in limit.children:
        if child.key != "check_variable" or len(child.children) != 1:
            continue
        var = child.children[0]
        if (
            var.key.endswith(_LEADER_COUNTER_SUFFIX)
            and var.op == "="
            and var.value
            and _RE_BARE_INT.match(var.value)
        ):
            return var.key, int(var.value)
    return None


def _tier_discriminates(limit, counter):
    """True when a tier gates on anything beyond its counter check and the b-guard.

    Duplicate tier numbers are legitimate when a second condition picks between them
    (ERI splits on an ETH flag, ISR on party flags, CZE on a date), so a discriminated
    tier is never reported as a duplicate.
    """
    for child in limit.children:
        if (
            child.key == "check_variable"
            and len(child.children) == 1
            and child.children[0].key == counter
        ):
            continue
        if _is_b_guard(child):
            continue
        return True
    return False


def _slot_branch_token(slot):
    name = PARTY_SLOT_NAMES.get(slot)
    if name is None:
        return None
    return _SET_IDEOLOGY_PREFIX + name


def _branch_gate_token(child):
    if child.key == "western_autocrats_are_in_power" and child.value == "yes":
        return "set_Western_Autocracy"
    if child.key != "check_variable" or len(child.children) != 1:
        return None
    inner = child.children[0]
    if inner.key != "ruling_party" or not inner.value:
        return None
    if not _RE_BARE_INT.match(inner.value):
        return None
    return _slot_branch_token(int(inner.value))


def _is_branch_gate(child, token=None):
    found = _branch_gate_token(child)
    return found is not None and (token is None or found == token)


def _branch_flag(node):
    """The set_<ideology> token an if/else_if branch gates on, or None."""
    limit = _first_child(node, "limit")
    if limit is None:
        return None
    for child in limit.children:
        found = _branch_gate_token(child)
        if found:
            return found
    return None


def _branch_discriminates(node, flag):
    limit = _first_child(node, "limit")
    return limit is not None and any(
        not _is_branch_gate(child, flag) for child in limit.children
    )


def _collect_leader_tiers(node, guarded, tiers):
    """Gather the tier if/else_if blocks under one ideology branch.

    Tiers may sit directly under the branch or inside a nested container (JAP wraps
    them in date blocks) -- a container's own limit discriminates every tier below it,
    so the same tier number appearing under two containers is not a duplicate.
    """
    if node is None:
        return
    for child in node.children:
        if child.key not in _TIER_KEYWORDS or _branch_flag(child):
            continue
        limit = _first_child(child, "limit")
        if limit is None:
            continue
        tier = _leader_tier_check(limit)
        if tier:
            counter, number = tier
            tiers.append(
                (child, counter, number, guarded or _tier_discriminates(limit, counter))
            )
        else:
            _collect_leader_tiers(child, True, tiers)


def _counter_delta(node, effect_key):
    """The variable leaf of a `<effect_key> = { <var> = N }` directly under node."""
    for child in node.children:
        if child.key != effect_key or len(child.children) != 1:
            continue
        var = child.children[0]
        if var.value and _RE_BARE_INT.match(var.value):
            return var
    return None


def _do_not_retire_subtract(tier):
    for child in tier.children:
        if child.key not in _TIER_KEYWORDS:
            continue
        limit = _first_child(child, "limit")
        if limit is None:
            continue
        flag = _first_child(limit, "has_country_flag")
        if flag is None or flag.value != _DO_NOT_RETIRE_FLAG:
            continue
        return _counter_delta(child, "subtract_from_variable")
    return None


def _check_leader_tier(tier, counter, number, issues):
    """Increment and do_not_retire rollback for one tier."""
    add = _counter_delta(tier, "add_to_variable")
    step = None
    if add and add.key == counter:
        step = int(add.value)
        if step != 1:
            issues.append(
                (
                    add.line,
                    f"tier {counter} = {number} advances the counter by {step} -- every "
                    f"tier must advance it by exactly 1 (the tier index is not the step); "
                    f"{step} leaves later leaders unreachable",
                )
            )

    subtract = _do_not_retire_subtract(tier)
    if subtract is None:
        return
    if subtract.key != counter:
        issues.append(
            (
                subtract.line,
                f"do_not_retire subtracts from {subtract.key}, but this tier advances "
                f"{counter} -- the leader retires anyway and {subtract.key} is driven "
                f"below its own tier 0",
            )
        )
    elif step is not None and int(subtract.value) != step:
        issues.append(
            (
                subtract.line,
                f"do_not_retire subtracts {subtract.value} from {counter} but the tier "
                f"added {step} -- they must cancel out or do_not_retire does not keep "
                f"the leader",
            )
        )


def _check_leader_branch(branch, flag, tiers, counter_owners, issues):
    groups = {}
    for tier, counter, number, discriminated in tiers:
        groups.setdefault(counter, []).append((tier, number, discriminated))

    own_counter = flag[len(_SET_IDEOLOGY_PREFIX) :] + _LEADER_COUNTER_SUFFIX
    for counter, entries in groups.items():
        # An off-name counter used nowhere else is just an odd name (socalism_leader);
        # one that another ideology also drives, or that sits next to this branch's own
        # counter, is a copy-paste -- the two rotations then share one index.
        borrowed = counter != own_counter and (
            own_counter in groups or len(counter_owners[counter]) > 1
        )
        if borrowed:
            issues.append(
                (
                    entries[0][0].line,
                    f"tiers under {flag} count with {counter}, not {own_counter} -- the "
                    f"two ideologies share one counter, so each election skips leaders in "
                    f"the other's rotation",
                )
            )

        increments = False
        plain_tiers = {}
        for tier, number, discriminated in entries:
            add = _counter_delta(tier, "add_to_variable")
            increments = increments or (add is not None and add.key == counter)
            _check_leader_tier(tier, counter, number, issues)
            if discriminated:
                continue
            if number in plain_tiers:
                issues.append(
                    (
                        tier.line,
                        f"duplicate tier {counter} = {number} (already handled at line "
                        f"{plain_tiers[number]}) with no further condition to tell the two "
                        f"apart -- one of the leaders is unreachable",
                    )
                )
            else:
                plain_tiers[number] = tier.line

        # A lookup-table branch sets its counter elsewhere and never advances it, so its
        # tier numbers carry no ordering to check. A borrowed counter is numbered against
        # the branch it was copied from.
        if not increments or borrowed:
            continue
        numbers = sorted({number for _t, number, _d in entries})
        missing = [n for n in range(numbers[-1]) if n not in numbers]
        if missing:
            gap = missing[0]
            stranded = next(tier for tier, number, _d in entries if number > gap)
            issues.append(
                (
                    stranded.line,
                    f"no tier for {counter} = {gap} under {flag} -- the counter never "
                    f"reaches {gap + 1}, so this leader and every later one can never fire",
                )
            )


def _collect_leader_branches(container, branches, issues):
    """Gather the ideology branches under a set_leader_TAG body, flagging any that a
    same-flag branch earlier in its if/else_if chain already shadows."""
    plain_branches = {}
    for child in container.children:
        if not child.children:
            continue
        if child.key == "if":
            plain_branches = {}
        flag = _branch_flag(child) if child.key in _TIER_KEYWORDS else None
        if flag is None:
            _collect_leader_branches(child, branches, issues)
            continue
        if flag in plain_branches:
            issues.append(
                (
                    child.line,
                    f"duplicate {flag} branch (already handled at line "
                    f"{plain_branches[flag]}) -- if/else_if stops at the first match, so "
                    f"this branch never runs",
                )
            )
        elif not _branch_discriminates(child, flag):
            plain_branches[flag] = child.line
        branches.append((child, flag))


def _check_impossible_b_guards(node, issues):
    for child in node.children:
        if _is_b_guard(child) and child.children[0].children[0].value == "0":
            issues.append(
                (
                    child.line,
                    "NOT = { check_variable = { b = 0 } } is always false -- b reads 0 "
                    "when unset, so this tier can never fire (the guard counts from 1)",
                )
            )
        _check_impossible_b_guards(child, issues)


def _check_retired_ideology_flags(lines):
    retired_flags = {f"set_{name}" for name in PARTY_SLOT_NAMES.values()}
    operations = {"has_country_flag", "set_country_flag", "clr_country_flag"}
    issues = []
    src = _source(lines)
    # Each finding is a flag operation whose value token is a retired flag.
    if "_country_flag" not in src.raw or not any(
        flag in src.raw for flag in retired_flags
    ):
        return issues

    def walk(nodes):
        for node in nodes:
            value = node.value
            line = node.line
            if node.key in operations and value is None:
                flag = _first_child(node, "flag")
                if flag is not None:
                    value = flag.value
                    line = flag.line
            if node.key in operations and value in retired_flags:
                issues.append(
                    (
                        line,
                        f"retired ideology flag {value} -- gate on "
                        "ruling_party (slot 0: western_autocrats_are_in_power)",
                    )
                )
            walk(node.children)

    walk(src.tree)
    return sorted(issues)


def _check_leader_rotation(lines):
    """Flag malformed leader rotations in common/scripted_effects/*_political_leaders.txt.

    set_leader kills the country leader before dispatching to set_leader_TAG, so a tier
    that can never fire hands the country a randomly generated leader instead of the
    authored one.
    """
    issues = []
    for root in _source(lines).tree:
        if not root.key.startswith(_LEADER_EFFECT_PREFIX):
            continue
        branches = []
        _collect_leader_branches(root, branches, issues)

        branch_tiers = []
        counter_owners = {}
        for branch, flag in branches:
            tiers = []
            _collect_leader_tiers(branch, False, tiers)
            branch_tiers.append((branch, flag, tiers))
            for _tier, counter, _number, _discriminated in tiers:
                counter_owners.setdefault(counter, set()).add(flag)

        for branch, flag, tiers in branch_tiers:
            _check_leader_branch(branch, flag, tiers, counter_owners, issues)
        _check_impossible_b_guards(root, issues)
    return sorted(issues)


def _condition_key(node):
    """A comparable form of one trigger statement, or None when it holds a quoted
    value: the parser sees every quoted string as "", so two of them never compare."""
    if node.value is not None:
        return None if node.value == '""' else (node.key, node.op, node.value)
    children = tuple(_condition_key(child) for child in node.children)
    return None if None in children else (node.key, node.op, children)


def _strict_bound(node):
    """(subject, op, number) for a bare or check_variable `X > N` / `X < N`."""
    subject = (node.key,)
    if node.key == "check_variable" and len(node.children) == 1:
        node = node.children[0]
        subject = ("check_variable", node.key)
    if node.op in ("<", ">") and node.value and _RE_BARE_NUMBER.match(node.value):
        return subject, node.op, float(node.value)
    return None


def _covers(later, earlier):
    """True when the later condition holds only if the earlier one does."""
    if later[0] is not None and later[0] == earlier[0]:
        return True
    if later[1] is None or earlier[1] is None:
        return False
    subject, op, number = later[1]
    earlier_subject, earlier_op, earlier_number = earlier[1]
    if subject != earlier_subject or op != earlier_op:
        return False
    return number >= earlier_number if op == ">" else number <= earlier_number


def _nested_branches(branch):
    """else_if/else written inside a branch body, before any inner if claims them."""
    found = []
    for child in branch.children:
        if child.key == "if":
            break
        if child.key in ("else_if", "else") and child.value is None:
            found.append(child)
            found.extend(_nested_branches(child))
    return found


def _branch_chains(nodes):
    for index, node in enumerate(nodes):
        if node.key != "if" or node.value is not None:
            continue
        chain = [node, *_nested_branches(node)]
        for follower in nodes[index + 1 :]:
            if follower.key not in ("else_if", "else"):
                break
            chain.append(follower)
        yield chain


def _check_shadowed_branches(lines):
    """Flag an else_if that an earlier branch of its chain always takes first.

    if/else_if stops at the first branch whose limit holds. When every condition
    of an earlier limit also holds whenever a later limit does (the same statement,
    or a stricter `>` / `<` bound on the same value), the later branch never runs.
    """
    issues = []
    src = _source(lines)
    if "else_if" not in src.raw:
        return issues

    def walk(nodes):
        for chain in _branch_chains(nodes):
            earlier = []
            for branch in chain:
                limit = _first_child(branch, "limit")
                if limit is None:
                    continue
                conditions = [
                    (_condition_key(child), _strict_bound(child))
                    for child in limit.children
                ]
                if branch.key == "else_if":
                    for line, before in earlier:
                        if all(any(_covers(c, b) for c in conditions) for b in before):
                            issues.append(
                                (
                                    branch.line,
                                    f"else_if never runs -- the branch at line {line} "
                                    "already matches whenever this limit holds, and "
                                    "if/else_if stops at the first match",
                                )
                            )
                            break
                earlier.append((branch.line, conditions))
        for node in nodes:
            walk(node.children)

    walk(src.tree)
    return issues


def classify_file_path(filepath):
    """Return which per-directory checks apply to `filepath`.

    Separators are normalised first: on Windows the paths arrive with
    backslashes, and matching "common/ideas" against them would silently
    disable every directory-scoped check.
    """
    normalized = filepath.replace("\\", "/")
    is_ideas = "common/ideas" in normalized
    is_focus_file = "common/national_focus" in normalized
    is_decision_file = "common/decisions" in normalized
    is_ai_file = (
        is_focus_file
        or is_decision_file
        or "common/military_industrial_organization" in normalized
    )
    is_common_or_events_file = "common/" in normalized or "events/" in normalized
    is_event_file = "events/" in normalized
    is_political_leaders_file = normalized.endswith("_political_leaders.txt")
    return (
        is_ideas,
        is_focus_file,
        is_decision_file,
        is_ai_file,
        is_common_or_events_file,
        is_event_file,
        is_political_leaders_file,
    )


def read_faction_opinions(root):
    """Map each internal faction's opinion variable to its change effect."""
    path = Path(root) / "common/ideas/00_law_internal_factions_ideas.txt"
    try:
        with path.open(encoding="utf-8-sig") as handle:
            source = _Source(handle.readlines())
    except FileNotFoundError:
        return {}
    effects = {}
    for block in source.tree:
        if block.key != "ideas":
            continue
        for category in block.children:
            if category.key != "internal_factions":
                continue
            for idea in category.children:
                if idea.value is None:
                    name = f"{idea.key}_opinion"
                    prefix = "change_the_" if idea.key == "wahabi_ulema" else "change_"
                    effects[name] = prefix + name
    return effects


def _check_faction_opinion_changes(lines, filepath, mod_path, faction_opinions):
    raw = lines.raw
    if "_opinion" not in raw or not any(op in raw for op in _OPINION_WRITES):
        return []
    root = Path(os.path.abspath(mod_path or get_root_dir()))
    path = Path(os.path.abspath(filepath))
    if path.is_relative_to(root / "history") or path == root / _FACTION_EFFECTS:
        return []
    if faction_opinions is None:
        faction_opinions = read_faction_opinions(root)

    issues = []
    pending = list(lines.tree)
    while pending:
        node = pending.pop()
        pending.extend(node.children)
        if node.op != "=" or node.key not in _OPINION_WRITES:
            continue
        for child in node.children:
            target = child.value if child.key == "var" else child.key
            if not target or target.startswith(("global.", "var:global.")):
                continue
            name = target.rsplit(".", 1)[-1].removeprefix("var:")
            if effect := faction_opinions.get(name):
                issues.append(
                    (
                        node.line,
                        f"{node.key} bypasses the opinion limits for {name} -- "
                        f"use set_temp_variable = {{ temp_opinion = <signed change> }} "
                        f"then {effect} = yes",
                    )
                )
    return sorted(issues)


def _check_recruit_character_location(lines, filepath, mod_path):
    if "recruit_character" not in lines.raw:
        return []
    path = Path(os.path.abspath(filepath))
    history = Path(os.path.abspath(mod_path or get_root_dir())) / "history"
    if path.is_relative_to(history):
        return []

    pending = list(lines.tree)
    call_lines = []
    while pending:
        node = pending.pop()
        if node.key == "recruit_character" and node.op == "=":
            call_lines.append(node.line)
        pending.extend(node.children)
    return [
        (line, "recruit_character is only allowed in history/ files")
        for line in sorted(call_lines)
    ]


def check_file(filepath, *, mod_path=None, faction_opinions=None):
    """Check a single file for common mistakes. Returns (errors, shadowed, warnings),
    each a list of (filepath, line_num, message) tuples. Shadowed branches and
    warnings are kept apart so the validator can report them under their own
    categories."""
    issues = []

    try:
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            lines = _Source(f.readlines())
    except Exception:
        return issues, [], []

    (
        is_ideas,
        is_focus_file,
        is_decision_file,
        is_ai_file,
        is_common_or_events_file,
        is_event_file,
        is_political_leaders_file,
    ) = classify_file_path(filepath)

    # Only track idea categories for idea files (non-selectable vs selectable)
    # Dynamically parsed from common/idea_tags/*.txt
    FLAGGED_IDEA_CATEGORIES = get_non_selectable_idea_categories()
    current_category = None
    brace_depth = 0
    ideas_depth = None
    # Multi-line allowed block tracking (flags only if sole content is always = no)
    in_allowed_block = False
    allowed_block_start_line = 0
    allowed_block_depth = 0
    allowed_block_lines = []

    # Idea files track categories on every line. Elsewhere each check below
    # fires only on a line holding its literal.
    if is_ideas:
        rows = range(len(lines))
    else:
        rows = _lines_with(
            lines,
            "threat",
            "has_war_support",
            "has_stability",
            "ai_will_do",
            "is_in_faction",
            "has_trade_agreement_with",
            "/",
        )
    for row in rows:
        line_num = row + 1
        line = lines[row]
        stripped = line.strip()

        if is_ideas:
            brace_depth += lines.delta[row]

            if _RE_IDEAS_BLOCK.match(stripped):
                ideas_depth = brace_depth - 1
            if ideas_depth is not None and brace_depth == ideas_depth + 2:
                cat_match = _RE_CATEGORY.match(stripped)
                if cat_match:
                    current_category = cat_match.group(1)
            elif ideas_depth is not None and brace_depth <= ideas_depth + 1:
                current_category = None

        if stripped.startswith("#"):
            continue

        code_part = lines.code[row]

        # threat is 0.0-1.0; exclude add_threat/named_threat which use absolute values
        threat_match = _RE_THREAT.search(code_part)
        if (
            threat_match
            and "add_threat" not in code_part
            and "named_threat" not in code_part
        ):
            value = float(threat_match.group(2))
            if value >= 1.0:
                issues.append(
                    (
                        line_num,
                        f"threat {threat_match.group(1)} {value} looks like a percentage -- threat is 0.0-1.0 (use {round(value / 100.0, 4)}?)",
                    )
                )

        for trigger_name, pattern in (
            ("has_war_support", _RE_WAR_SUPPORT),
            ("has_stability", _RE_STABILITY),
        ):
            ws_match = pattern.search(code_part)
            if ws_match:
                value = float(ws_match.group(2))
                if value >= 1.0:
                    issues.append(
                        (
                            line_num,
                            f"{trigger_name} {ws_match.group(1)} {ws_match.group(2)} looks like a percentage -- {trigger_name} is 0.0-1.0 (use {round(value / 100.0, 4)}?)",
                        )
                    )

        if is_ideas and current_category in FLAGGED_IDEA_CATEGORIES:
            if _RE_ALLOWED_ALWAYS_NO.search(code_part):
                issues.append(
                    (
                        line_num,
                        f"allowed = {{ always = no }} is the default for ideas in '{current_category}' -- remove it (checked once at load; add_ideas bypasses it)",
                    )
                )
            elif _RE_ALLOWED_OPEN.search(code_part) and "}" not in code_part:
                in_allowed_block = True
                allowed_block_start_line = line_num
                allowed_block_depth = brace_depth
                allowed_block_lines = []
            if _RE_ALLOWED_TAG.search(code_part):
                issues.append(
                    (
                        line_num,
                        "allowed = { tag = TAG } breaks for civil war split-offs -- use original_tag = TAG instead",
                    )
                )

        # Multi-line allowed block: flag only if sole content is always = no
        if in_allowed_block:
            if brace_depth < allowed_block_depth:
                content_lines = [
                    l for l in allowed_block_lines if l not in ("", "{", "}")
                ]
                if content_lines == ["always = no"]:
                    issues.append(
                        (
                            allowed_block_start_line,
                            f"allowed = {{ always = no }} is the default for ideas in '{current_category}' -- remove it (checked once at load; add_ideas bypasses it)",
                        )
                    )
                in_allowed_block = False
                allowed_block_lines = []
            elif stripped and not _RE_ALLOWED_OPEN.match(stripped):
                allowed_block_lines.append(stripped)

        if is_ideas:
            if _RE_ALLOWED_CIVIL_WAR.search(code_part):
                issues.append(
                    (
                        line_num,
                        "allowed_civil_war = { always = no } has no effect -- remove it",
                    )
                )
            if _RE_CANCEL.search(code_part):
                issues.append(
                    (
                        line_num,
                        "cancel = { always = no } is checked hourly and never true -- remove it (redundant default)",
                    )
                )

        # [^{]*? stops before any nested { so modifier = { factor = X } children are not flagged
        if is_ai_file and _RE_AI_WILL_DO.search(code_part):
            issues.append(
                (
                    line_num,
                    "ai_will_do root-level 'factor =' should be 'base =' -- factor is only valid inside modifier = { } children",
                )
            )

        faction_match = _RE_IS_IN_FACTION_TAG.search(code_part)
        if faction_match:
            tag = faction_match.group(1)
            issues.append(
                (
                    line_num,
                    f"is_in_faction = {tag} is invalid -- is_in_faction takes yes/no; use is_in_faction_with = {tag}",
                )
            )

        if _RE_TRADE_AGREEMENT_WITH.search(code_part):
            issues.append(
                (
                    line_num,
                    "has_trade_agreement_with is not a valid trigger -- use is_in_array = { trade_agreement_partners = TAG }",
                )
            )

        div_match = _RE_DIVISION.search(lines.depth_code[row])
        if div_match:
            divisor = int(div_match.group(1))
            multiplier = 1.0 / divisor
            mult_str = (
                str(int(multiplier))
                if multiplier == int(multiplier)
                else f"{multiplier:g}"
            )
            issues.append(
                (
                    line_num,
                    f"use multiplication instead of division (/ {divisor} -> * {mult_str})",
                )
            )

    for ln, msg in find_single_condition_or_blocks(lines):
        issues.append((ln, msg))
    for ln, msg in find_redundant_and_blocks(lines):
        issues.append((ln, msg))
    issues.extend(_check_recruit_character_location(lines, filepath, mod_path))
    issues.extend(
        _check_faction_opinion_changes(lines, filepath, mod_path, faction_opinions)
    )
    issues.extend(_check_mutually_exclusive_contradictions(lines))
    issues.extend(_check_has_idea_mutex_in_not_block(lines))
    issues.extend(_check_country_exists_scope_contradiction(lines))
    issues.extend(_check_retired_ideology_flags(lines))

    if is_focus_file:
        issues.extend(_check_focus_available_always_no(lines))
        issues.extend(_check_focus_missing_war_hint(lines))
        issues.extend(_check_focus_log_id(lines))
    if is_decision_file:
        issues.extend(_check_decision_available_always_no(lines))
        issues.extend(_check_decision_allowed_dynamic(lines))
        issues.extend(_check_decision_log_id(lines))
    if is_event_file:
        issues.extend(_check_event_ai_historical_bankruptcy_fallback(lines))
        issues.extend(_check_event_log_id(lines))
    if is_ideas:
        issues.extend(_check_idea_log_id(lines))
    if is_political_leaders_file:
        issues.extend(_check_leader_rotation(lines))

    issues.extend(_check_hidden_trigger_in_ctt(lines))
    issues.extend(_check_consecutive_scope_blocks(lines))
    issues.extend(_check_embargo_dlc_guard(lines))
    issues.extend(_check_divide_variable_zero_guard(lines))
    issues.extend(_check_duplicate_add_to_variable(lines))
    issues.extend(_check_every_country_member_array(lines))
    issues.extend(_check_any_country_member_array(lines))
    issues.extend(_check_on_add_array_symmetry(lines))
    issues.extend(_check_empty_log_only_blocks(lines))
    issues.extend(_check_is_x_nation_runtime(lines, filepath))
    issues.extend(_check_ai_daily_flag_cache(lines, filepath))
    issues.extend(_check_redundant_avoid_starting_wars(lines, filepath))
    issues.extend(_check_influence_setter_scope(lines))
    issues.extend(_check_check_var_ge_le(lines))
    issues.extend(_check_add_to_faction_country(lines))
    issues.extend(_check_create_faction_deprecated(lines))
    issues.extend(_check_tautological_or(lines))
    issues.extend(_check_check_expr_bad_operand(lines))
    issues.extend(_check_random_select_amount_literal(lines))
    issues.extend(_check_nor_block(lines))
    issues.extend(_check_wrong_stat_trigger(lines))
    issues.extend(_check_stat_effect_magnitude(lines))
    issues.extend(_check_invalid_is_at_war(lines))
    issues.extend(_check_has_opinion_modifier_block(lines))
    issues.extend(_check_trade_modifier_outside_shared_effects(lines, filepath))
    issues.extend(_check_while_loop_max_iterations(lines))
    issues.extend(_check_daily_mastery_index(lines))
    issues.extend(_check_var_index_shorthand(lines))
    issues.extend(_check_else_with_limit(lines))
    issues.extend(_check_log_nested_quote(lines))
    issues.extend(_check_equipment_bonus(lines))
    issues.extend(_check_equipment_type_defined(lines))
    issues.extend(_check_equipment_read_defined(lines))
    issues.extend(_check_active_decision_defined(lines))
    issues.extend(_check_modifier_ref_defined(lines))
    if is_common_or_events_file:
        issues.extend(_check_log_subject_name(lines, is_decision_file))
        issues.extend(_check_every_owned_controlled_state(lines))
        issues.extend(_check_bare_statement_token(lines))

    # The leader rotation check already reports duplicate branches in these files.
    shadowed = [] if is_political_leaders_file else _check_shadowed_branches(lines)
    warnings = _check_idea_log_not_needed(lines) if is_ideas else []
    return (
        [(filepath, ln, msg) for ln, msg in issues],
        [(filepath, ln, msg) for ln, msg in shadowed],
        [(filepath, ln, msg) for ln, msg in warnings],
    )


def main():
    parser = create_linting_parser("Check for common HOI4 scripting mistakes")
    args = parser.parse_args()

    timings = []
    root_dir = get_root_dir()

    with Timer("file collection") as t:
        files_list = collect_files_by_mode(args, root_dir)
    timings.append(("file collection", t.elapsed))

    if not files_list:
        print("No files to check")
        return 0

    # The available=always-no and is_X_nation checks need completion refs and
    # real nation flags gathered from the whole tree (~2s). A full `all` run
    # always scans. A targeted run (pre-commit args, --files, staged/diff) skips
    # the scan only when none of its files can trigger those checks; scanning
    # otherwise, so a script-completed focus in an unstaged file is not
    # false-positived.
    global _SCRIPT_COMPLETED_FOCUSES, _SCRIPT_COMPLETED_DECISIONS, _REAL_NATION_FLAGS
    if _targeted_mode(args) and not _files_need_global_refs(files_list):
        _SCRIPT_COMPLETED_FOCUSES = set()
        _SCRIPT_COMPLETED_DECISIONS = set()
        _REAL_NATION_FLAGS = set()
        timings.append(("scan global refs (skipped)", 0.0))
    else:
        with Timer("scan global refs") as t:
            (
                _SCRIPT_COMPLETED_FOCUSES,
                _SCRIPT_COMPLETED_DECISIONS,
                _REAL_NATION_FLAGS,
            ) = _scan_global_refs(root_dir)
        timings.append(("scan global refs", t.elapsed))

    print(f"Checking {len(files_list)} files for common mistakes...")

    with Timer("checking") as t:
        results = run_with_pool(
            partial(check_file, faction_opinions=read_faction_opinions(root_dir)),
            files_list,
            args.workers,
            initializer=_init_worker,
            initargs=(
                _SCRIPT_COMPLETED_FOCUSES,
                _SCRIPT_COMPLETED_DECISIONS,
                _REAL_NATION_FLAGS,
            ),
        )
    timings.append(("checking", t.elapsed))

    all_issues = sorted(
        issue for errors, shadowed, _warnings in results for issue in errors + shadowed
    )

    for filepath, line_num, message in all_issues:
        print(f"{clean_filepath(filepath)}:{line_num}: {message}")
    for filepath, line_num, message in sorted(
        warning for _errors, _shadowed, warnings in results for warning in warnings
    ):
        print(f"{clean_filepath(filepath)}:{line_num}: warning: {message}")
    # Summary after processing all issues
    print(f"------\nChecked {len(files_list)} files")

    if all_issues:
        print(f"Found {len(all_issues)} issue(s)")
        print("Issues found - fix them before committing")
        print_timing_summary(timings)
        return 1
    print("No issues found")
    print("Check PASSED")
    print_timing_summary(timings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
