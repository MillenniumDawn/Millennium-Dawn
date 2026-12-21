"""Compare an operation's rule whitelist with its explicit target policy.

Only project independent conjuncts: other eligibility checks are held true.
An unsupported arm inside the policy invalidates the whole comparison.
"""

from shared_utils import iter_statement_ops, iter_statements

_BOTH = frozenset({False, True})


def _rule(body):
    terms = list(iter_statement_ops(body))
    if len(terms) != 2:
        return None
    fields = {key: value for key, op, value, _ in terms if op == "=" and value}
    if fields.keys() == {"rule", "option"}:
        return fields["rule"], fields["option"]
    return None


def _whitelist(body):
    terms = list(iter_statements(body))
    if len(terms) != 1:
        return None
    if terms[0][0] == "OR":
        terms = list(iter_statements(terms[0][2] or ""))
    options = set()
    rule = None
    for key, _, child in terms:
        pair = _rule(child) if key == "has_game_rule" and child else None
        if not pair or rule not in (None, pair[0]):
            return None
        rule, option = pair
        options.add(option)
    return (rule, options) if rule else None


def _targets(terms, target):
    """A direct target condition or a tooltip wrapping that condition."""
    if len(terms) != 1:
        return None
    name, value, child = terms[0]
    if name == "FROM" and child and not target:
        return _targets(list(iter_statements(child)), True)
    if name == "custom_trigger_tooltip" and child:
        return _targets(
            [term for term in iter_statements(child) if term[0] != "tooltip"], target
        )
    if value not in {"yes", "no"}:
        return None
    if name == "always":
        return _BOTH if value == "yes" else frozenset()
    if name == "is_ai" and target:
        return frozenset({value == "yes"})
    return None


def _arm(key, body, conditional):
    """Separate the single rule option from the target test in one arm."""
    if not conditional and key == "has_game_rule":
        return _rule(body), []
    terms = list(iter_statements(body))
    if conditional and terms and terms[0][0] == "limit":
        checks = list(iter_statements(terms.pop(0)[2] or ""))
    elif not conditional and key == "AND":
        checks = [term for term in terms if term[0] == "has_game_rule"]
        terms = [term for term in terms if term[0] != "has_game_rule"]
    else:
        return None, []
    if len(checks) != 1 or checks[0][0] != "has_game_rule":
        return None, []
    return _rule(checks[0][2] or ""), terms


def _policy(arms, rule, target, allowed, conditional):
    results = {}
    for key, _, child in arms:
        pair, terms = _arm(key, child or "", conditional)
        if not pair or pair[0] != rule or pair[1] in results:
            return None
        targets = _targets(terms, target) if terms else _BOTH
        if targets is None:
            return None
        results[pair[1]] = targets
    if conditional:
        for option in allowed:
            results.setdefault(option, _BOTH)
    return results


def _conflicting_filter(key, value, child, target, triggers):
    """An additional target restriction could rule out the projected target."""
    if not child:
        return (key == "is_ai" and target) or (key == "always" and value == "no")
    if key not in {"NOT", "OR", "custom_trigger_tooltip"} or "has_game_rule" in child:
        return False
    pending = [child]
    while pending:
        for name, _, nested in iter_statements(pending.pop()):
            if (
                name in {"FROM", "always"}
                or (target and name == "is_ai")
                or name in triggers
            ):
                return True
            if nested and name in {
                "AND",
                "OR",
                "NOT",
                "hidden_trigger",
                "custom_trigger_tooltip",
            }:
                pending.append(nested)
    return False


def _conjuncts(available, triggers):
    """Expand positive helper calls and preserve the actor/target boundary."""
    groups = []
    pending = [(available, False)]
    seen = set()
    while pending:
        body, target = pending.pop()
        terms = []
        for key, value, child in iter_statements(body):
            if key in {"FROM", "AND", "hidden_trigger"} and child:
                if key == "FROM" and target:
                    return None
                pending.append((child, target or key == "FROM"))
            elif key in triggers:
                if value != "yes" or (key, target) in seen:
                    return None
                seen.add((key, target))
                pending.append((triggers[key], target))
            elif _conflicting_filter(key, value, child, target, triggers):
                return None
            else:
                terms.append((key, value, child))
        groups.append((terms, target))
    return groups


def operation_gates(allowed, available, triggers):
    """Return (rule, allowed options, eligible targets by option) or unknown."""
    outer = _whitelist(allowed)
    if not outer:
        return None
    rule, options = outer
    candidates = []
    for terms, target in _conjuncts(available, triggers) or ():
        chain = []
        for key, value, child in terms:
            if chain and key == "else":
                return None
            if key == "has_game_rule":
                return None
            if not child or "has_game_rule" not in child:
                if chain and key == "else_if":
                    return None
                continue
            if key == "OR":
                candidates.append(
                    _policy(iter_statements(child), rule, target, options, False)
                )
            elif key == ("else_if" if chain else "if"):
                chain.append((key, value, child))
            else:
                return None
        if chain:
            candidates.append(_policy(chain, rule, target, options, True))
    if len(candidates) != 1 or not candidates[0]:
        return None
    return rule, options, candidates[0]
