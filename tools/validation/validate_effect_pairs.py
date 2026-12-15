"""Check scripted effects that apply and revert permanent bonuses, and variable
writes that need a refresh effect after them."""

import re
from pathlib import Path

from equipment_variant_context import script_nodes
from validator_common import BaseValidator, FileOpener, run_validator_main

# add_equipment_bonus cannot be removed, so the revert effect adds the negated
# bonus. Names that differ only by these tokens form an apply/revert pair.
_PAIR_TOKENS = (("up", "down"), ("on", "off"), ("add", "remove"))

# A write to the variable must be followed, in the same effect block, by the
# refresh effect or by an effect that calls it.
_REFRESH_RULES = {"shipyard_crisis_level": "shipyard_recalc"}

_WRITE_EFFECTS = {
    "set_variable",
    "add_to_variable",
    "subtract_from_variable",
    "multiply_variable",
    "divide_variable",
    "modulo_variable",
    "round_variable",
    "clamp_variable",
}
_EFFECT_ROOTS = {
    "completion_reward",
    "complete_effect",
    "remove_effect",
    "timeout_effect",
    "immediate",
    "option",
    "effect",
}
_EFFECT_DIRS = (
    "common/scripted_effects",
    "common/national_focus",
    "common/decisions",
    "common/on_actions",
    "events",
)
_SCRIPTED_EFFECTS = "common/scripted_effects"


def _walk(nodes):
    for node in nodes:
        yield node
        yield from _walk(node.children)


def _bonus_values(definition):
    """{(bonus name, equipment, stat): value} over every add_equipment_bonus."""
    values = {}
    for node in _walk(definition.children):
        if node.key != "add_equipment_bonus":
            continue
        name = next((c.value for c in node.children if c.key == "name"), None)
        for bonus in (c for c in node.children if c.key == "bonus"):
            for equipment in bonus.children:
                for stat in equipment.children:
                    if stat.key == "instant" or stat.value is None:
                        continue
                    values[(name, equipment.key, stat.key)] = stat.value
    return values


def _partner(name):
    tokens = name.split("_")
    for apply, revert in _PAIR_TOKENS:
        if apply in tokens:
            index = len(tokens) - 1 - tokens[::-1].index(apply)
            return "_".join(tokens[:index] + [revert] + tokens[index + 1 :])
    return None


def _number(text):
    try:
        return float(text)
    except ValueError:
        return None


def _written_variable(node):
    if node.key not in _WRITE_EFFECTS:
        return None
    for child in node.children:
        if child.key == "var":
            return child.value
        if child.key not in ("min", "max", "value", "compare", "tooltip"):
            return child.key
    return None


class Validator(BaseValidator):
    TITLE = "EFFECT PAIR VALIDATION"
    STAGED_EXTENSIONS = [".txt"]
    STAGED_INCLUDE_MISSING = True

    def _files(self, directory, needle):
        root = Path(self.mod_path)
        for path in sorted((root / directory).rglob("*.txt")):
            text = FileOpener.open_text_file(str(path))
            if text and needle.search(text):
                yield path.relative_to(root).as_posix(), text

    def _definitions(self, needle):
        """{name: (file, node)} of scripted effects whose file matches."""
        found = {}
        for rel, text in self._files(_SCRIPTED_EFFECTS, needle):
            for node in script_nodes(text):
                if node.value is None:
                    found[node.key] = (rel, node)
        return found

    def validate_bonus_pairs(self):
        definitions = self._definitions(re.compile(r"\badd_equipment_bonus\b"))
        for name, (_, apply) in sorted(definitions.items()):
            partner = _partner(name)
            if partner not in definitions or partner == name:
                continue
            rel, revert = definitions[partner]
            applied, reverted = _bonus_values(apply), _bonus_values(revert)
            if not applied and not reverted:
                continue
            for key in sorted(set(applied) | set(reverted), key=str):
                plus, minus = _number(applied.get(key, "")), _number(
                    reverted.get(key, "")
                )
                if plus is None or minus is None or abs(plus + minus) > 1e-9:
                    bonus, equipment, stat = key
                    self.add_error(
                        "bonus-pair-mismatch",
                        f"'{partner}' must revert '{name}': bonus '{bonus}' "
                        f"{equipment} {stat} is {applied.get(key)} there and "
                        f"{reverted.get(key)} here",
                        rel,
                        revert.line,
                    )

    def _refreshing_effects(self, refresh):
        """Scripted effects that call the refresh effect, directly or nested."""
        calls = {
            name: {n.key for n in _walk(node.children) if n.value == "yes"}
            for name, (_, node) in self._definitions(re.compile(r"= *yes")).items()
        }
        refreshing = {refresh}
        changed = True
        while changed:
            changed = False
            for name, called in calls.items():
                if name not in refreshing and called & refreshing:
                    refreshing.add(name)
                    changed = True
        return refreshing

    def _check_block(self, rel, block, variable, refreshing):
        nodes = list(_walk(block.children))
        for index, node in enumerate(nodes):
            if _written_variable(node) != variable:
                continue
            if not any(n.key in refreshing and n.value == "yes" for n in nodes[index:]):
                self.add_error(
                    "variable-without-refresh",
                    f"'{variable}' changes without a later call that runs "
                    f"'{_REFRESH_RULES[variable]}'",
                    rel,
                    node.line,
                )

    def _effect_blocks(self, nodes, top_level):
        for node in nodes:
            if node.value is not None:
                continue
            if top_level or node.key in _EFFECT_ROOTS:
                yield node
            else:
                yield from self._effect_blocks(node.children, False)

    def validate_refresh_after_write(self):
        for variable, refresh in _REFRESH_RULES.items():
            refreshing = self._refreshing_effects(refresh)
            needle = re.compile(rf"\b{re.escape(variable)}\b")
            for directory in _EFFECT_DIRS:
                top_level = directory == _SCRIPTED_EFFECTS
                for rel, text in self._files(directory, needle):
                    for block in self._effect_blocks(script_nodes(text), top_level):
                        if block.key != refresh:
                            self._check_block(rel, block, variable, refreshing)

    def run_validations(self):
        if self.staged_only and not self.staged_touches(("common", "events")):
            return
        self.validate_bonus_pairs()
        self.validate_refresh_after_write()


if __name__ == "__main__":
    run_validator_main(Validator, "Validate permanent bonus pairs and refresh calls")
