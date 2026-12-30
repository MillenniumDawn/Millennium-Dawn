"""Advisory country bindings for MD's foreign-influence trigger reads."""

import json
import os
import re
import sys
from collections import defaultdict, deque
from dataclasses import asdict, dataclass, replace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from equipment_variant_context import event_pool_targets, script_nodes, value
from guard_scan import read_file
from shared_utils import atomic_write_text, iter_statements, strip_comments
from validator_common import BaseValidator, run_validator_main

CONTRACTS = {
    name: ("ROOT", "THIS")
    for name in (
        "is_influencer",
        "is_top3_influencer",
        "is_top3_twenty_influencer",
        "is_top3_thirty_influencer",
        "is_top_twenty_influencer",
        "is_top_fifty_influencer",
        "is_top_eighty_influencer",
        "is_top5_influencer",
        *(
            f"influence_higher_{n}"
            for n in (5, 10, 15, 20, 25, 30, 35, 40, 50, 60, 70, 75, 80, 90)
        ),
    )
}
CONTRACTS.update(
    {
        name: ("FROM", "THIS")
        for name in (
            "sender_is_influencer",
            "sender_is_top5_influencer",
            "sender_is_top_eighty_influencer",
            "FROM_is_top3_influencer",
            *(
                f"sender_influence_higher_{n}"
                for n in (5, 10, 15, 20, 25, 30, 40, 50, 60, 70, 90)
            ),
        )
    }
)
CONTRACTS["prev_is_top3_influencer"] = ("PREV", "THIS")
CONTRACTS.update(
    {f"influence_less_{n}": ("THIS", "ROOT") for n in (5, 10, 20, 30, 40, 60, 70)}
)
CONTRACTS.update(
    {
        name: ("HOL", "THIS")
        for name in ("HOL_is_top3_influencer", "HOL_is_top5_influencer")
    }
)

_TAG = re.compile(r"[A-Z][A-Z0-9]{2}")
_COUNTRY_HOOK = re.compile(rf"on_(?:daily|weekly|monthly)(?:_({_TAG.pattern}))?")
# ROOT and FROM are countries in these hooks.
_HOOKS_WITH_FROM = frozenset({"on_subject_free"})
_SELECTORS = frozenset(
    {
        "any_country_with_original_tag",
        "owner",
        "controller",
        "overlord",
        "OVERLORD",
        "faction_leader",
        "any_of_scopes",
        "all_of_scopes",
        "every_collection_element",
        "random_collection_element",
        "any_collection_element",
        "any_country_of",
    }
)
# Each child is a named block that keeps the parent scope.
_NAMED_BLOCKS = frozenset({"triggers", "effects", "ai_acceptance"})
_PLAYER_GUI_CONTEXTS = frozenset({"player_context", "decision_category"})
_CONDITION_LISTS = frozenset(
    {
        "AND",
        "limit",
        "trigger",
        "available",
        "allowed",
        "visible",
        "target_trigger",
        "target_root_trigger",
        "bypass",
        "possible",
        "selectable",
        "happened",
        "joint_trigger",
        "hidden_trigger",
        "custom_trigger_tooltip",
        "modifier",
    }
)
_NEUTRAL = _CONDITION_LISTS | {
    "OR",
    "NOT",
    "if",
    "else_if",
    "else",
    "custom_override_tooltip",
    "hidden_effect",
    "effect",
    "completion_reward",
    "completion_reward_joint_originator",
    "completion_reward_joint_member",
    "immediate",
    "after",
    "option",
    "ai_chance",
    "ai_will_do",
    "mean_time_to_happen",
    "complete_effect",
    "remove_effect",
    "cancel_effect",
    "timeout_effect",
    "select_effect",
    "ai_desire",
    "random",
    "for_each_loop",
    "for_loop_effect",
    "while_loop_effect",
    "any_of",
    "all_of",
    "desc",
    "title",
    "score",
    "targets",
    "input",
    "operators",
}
_SKIP = frozenset(
    {"meta_effect", "meta_trigger", "effect_tooltip", "custom_effect_tooltip"}
)
_PATTERNS = ["common/**/*.txt", "events/**/*.txt", "history/countries/*.txt"]
_CONTEXT_LIMIT = 64


@dataclass(frozen=True)
class Scope:
    root: str | None = None
    current: str | None = None
    previous: tuple = ()
    senders: tuple = ()

    def resolve(self, token):
        token = token.removesuffix(".id")
        if _TAG.fullmatch(token):
            return token
        if token == "ROOT":
            return self.root
        if token == "THIS":
            return self.current
        for prefix, chain in (("PREV", self.previous), ("FROM", self.senders)):
            parts = token.split(".") if "." in token else re.findall(prefix, token)
            if (
                parts
                and all(part == prefix for part in parts)
                and "".join(parts) == token.replace(".", "")
            ):
                return chain[len(parts) - 1] if len(parts) <= len(chain) else None
        return None

    def enter(self, country, depth):
        return replace(
            self, current=country, previous=(self.current, *self.previous)[:depth]
        )

    def constrain(self, nodes):
        tags = {
            node.value
            for node in nodes
            if node.key == "tag"
            and node.op == "="
            and node.value
            and _TAG.fullmatch(node.value)
        }
        if not tags:
            return self
        if len(tags) != 1:
            return None
        tag = next(iter(tags))
        if self.current and _TAG.fullmatch(self.current) and self.current != tag:
            return None
        old = self.current
        return Scope(
            tag if old is not None and self.root == old else self.root,
            tag,
            tuple(
                tag if old is not None and item == old else item
                for item in self.previous
            ),
            tuple(
                tag if old is not None and item == old else item
                for item in self.senders
            ),
        )


@dataclass(frozen=True, order=True)
class Read:
    file: str
    line: int
    trigger: str
    influencer: str
    target: str
    status: str
    caller: str

    def message(self):
        pair = f"{self.trigger}: influencer={self.influencer}; target={self.target}"
        if self.status == "self":
            detail = "foreign-influence self-comparison; review the caller's scope"
        elif self.status == "unresolved":
            detail = "binding unresolved; review candidate, not proof of an unset sender or a gameplay defect"
        else:
            detail = "resolved binding; diplomatic intent is not inferred"
        return f"{pair}; {detail}; caller={self.caller}"


def _nodes(nodes):
    for node in nodes:
        yield node
        if node.key not in _SKIP:
            yield from _nodes(node.children)


def _might_reach_read(nodes, relevant, events):
    pending = list(nodes)
    while pending:
        node = pending.pop()
        if (
            node.key in relevant
            or node.value in events
            or (node.key == "id" and node.value and node.value.strip('"') in events)
        ):
            return True
        pending.extend(node.children)
    return False


def _root(path, node):
    identity = value(node, "id") or node.key
    origins = {
        child.value
        for block in node.children
        if block.key in {"possible", "available", "allowed", "trigger"}
        for child in block.children
        if child.key == "original_tag" and child.op == "=" and child.value
    }
    hint = f"; original_tag={next(iter(origins))}" if len(origins) == 1 else ""
    return f"ROOT[{identity}{hint}]@{path}:{node.line}"


class Reader:
    def __init__(self, documents, decision_targets=None):
        self.documents = documents
        self.decision_targets = decision_targets or {}
        self.definitions = {}
        self.events = {}
        self.relevant = set(CONTRACTS)
        self.queue = deque()
        self.seen = defaultdict(set)
        self.reads = set()
        self.depth = 1
        self._index()

    def _index(self):
        keys = set()
        for path, nodes in self.documents.items():
            for node in nodes:
                if (
                    path.startswith(
                        ("common/scripted_triggers/", "common/scripted_effects/")
                    )
                    and node.key not in CONTRACTS
                ):
                    self.definitions[node.key] = (path, node)
                elif path.startswith("events/") and node.key in {
                    "country_event",
                    "news_event",
                }:
                    event = value(node, "id")
                    if event:
                        self.events[event] = "event:" + event
                        self.definitions["event:" + event] = (path, node)
            keys.update(node.key for node in _nodes(nodes))
        for key in keys:
            bare = key.replace(".", "")
            for prefix in ("PREV", "FROM"):
                if not bare.replace(prefix, ""):
                    self.depth = max(self.depth, len(bare) // len(prefix))
        # Read each body once, then spread relevance from callee to caller.
        mentions = {
            name: {
                mention
                for node in _nodes(definition.children)
                for mention in (
                    node.key,
                    self.events.get(node.value or value(node, "id")),
                )
            }
            for name, (_, definition) in self.definitions.items()
        }
        while found := {
            name
            for name, mentioned in mentions.items()
            if name not in self.relevant and not mentioned.isdisjoint(self.relevant)
        }:
            self.relevant |= found

    def _enqueue(self, name, scope, caller):
        if name not in self.relevant:
            return
        contexts = self.seen[name]
        if scope in contexts:
            return
        if len(contexts) >= _CONTEXT_LIMIT:
            scope = Scope()
            caller = "context limit reached; caller unresolved"
            if scope in contexts:
                return
        contexts.add(scope)
        self.queue.append((name, scope, caller))

    def _event(self, event, scope, caller):
        name = self.events.get(event)
        if name not in self.relevant:
            return
        path, node = self.definitions[name]
        recipient = scope.current or _root(path, node)
        self._enqueue(
            name,
            Scope(recipient, recipient, (), (scope.root, *scope.senders)[: self.depth]),
            caller,
        )
        if value(node, "major") == "yes":
            audience = _root(path, node)
            self._enqueue(
                name,
                Scope(
                    audience, audience, (), (scope.root, *scope.senders)[: self.depth]
                ),
                caller + " (broadcast audience)",
            )

    def _walk(self, path, nodes, scope, caller, preview=False):
        for node in nodes:
            if node.key in _SKIP:
                continue
            if node.key in CONTRACTS and node.value in {"yes", "no"}:
                influencer, target = (
                    scope.resolve(token) for token in CONTRACTS[node.key]
                )
                status = (
                    "unresolved"
                    if influencer is None or target is None
                    else "self" if influencer == target else "resolved"
                )
                self.reads.add(
                    Read(
                        path,
                        node.line,
                        node.key,
                        influencer or "unknown",
                        target or "unknown",
                        status,
                        caller,
                    )
                )
                continue
            if node.key in self.definitions and node.value in {"yes", "no"}:
                self._enqueue(node.key, scope, f"{path}:{node.line}")
                continue
            if node.key in {"country_event", "news_event"}:
                if not preview:
                    self._event(
                        node.value or value(node, "id"), scope, f"{path}:{node.line}"
                    )
                continue
            if node.value in self.events and node.key not in {
                "id",
                "title",
                "desc",
                "name",
                "tooltip",
            }:
                self._event(
                    node.value, Scope(), f"{path}:{node.line} (unsupported dispatch)"
                )
            if not node.children:
                continue
            if node.key == "random_list" or node.key in _NAMED_BLOCKS:
                for outcome in node.children:
                    self._walk(path, outcome.children, scope, caller, preview)
                continue
            if node.key == "for_each_scope_loop":
                self._walk_scope_loop(path, node, scope, caller, preview)
                continue
            if node.key in _NEUTRAL:
                child_scope = (
                    scope.constrain(node.children)
                    if node.key in _CONDITION_LISTS
                    else scope
                )
            elif (
                node.key in {"ROOT", "THIS"}
                or node.key.startswith(("PREV", "FROM"))
                or _TAG.fullmatch(node.key)
            ):
                child_scope = scope.enter(scope.resolve(node.key), self.depth)
            elif (
                node.key.endswith("_country")
                or node.key.startswith("var:")
                or node.key in _SELECTORS
            ):
                country = f"country[{node.key}]@{path}:{node.line}"
                # Repeating a selector need not select the same country.
                if country in (
                    scope.root,
                    scope.current,
                    *scope.previous,
                    *scope.senders,
                ):
                    country = None
                child_scope = scope.enter(country, self.depth)
            else:
                # An unmodeled block may change scope; inheriting THIS would invent a binding.
                child_scope = (
                    replace(scope, current=None, previous=())
                    if scope.current is not None or scope.previous
                    else scope
                )
            if child_scope is not None:
                self._walk(
                    path,
                    node.children,
                    child_scope,
                    caller,
                    preview or node.key in _CONDITION_LISTS,
                )

    def _walk_scope_loop(self, path, node, scope, caller, preview):
        for child in node.children:
            country = None
            if child.key == "if":
                limit = next(
                    (block for block in child.children if block.key == "limit"), None
                )
                if limit and value(limit, "exists") == "yes":
                    country = f"country[{node.key}]@{path}:{node.line}"
            self._walk(
                path, (child,), scope.enter(country, self.depth), caller, preview
            )

    def _entry(self, path, node, this=None, sender=None):
        root = _root(path, node)
        senders = (f"country[FROM; {node.key}]",) if sender else ()
        self._walk(
            path,
            node.children,
            Scope(root, this or root, (), senders),
            f"{path}:{node.line}",
        )

    def _gui_entry(self, path, node):
        context = value(node, "context_type")
        caller = f"{path}:{node.line}"
        root = _root(path, node)
        if context in _PLAYER_GUI_CONTEXTS:
            scope = Scope(root, root)
        elif context == "selected_country_context":
            scope = Scope(root, f"country[THIS; {node.key}]")
        else:
            self._walk(path, node.children, Scope(), path + " (caller unresolved)")
            return
        lists = next((c for c in node.children if c.key == "dynamic_lists"), None)
        # Element triggers and effects run in the list entry's scope.
        if lists and any(
            value(entry, "change_scope") == "yes" for entry in lists.children
        ):
            element = Scope(root, f"country[THIS; {node.key} entry]")
        else:
            element = scope
        for block in node.children:
            self._walk(
                path,
                (block,),
                element if block.key in {"triggers", "effects"} else scope,
                caller,
            )

    def _scorer_entry(self, path, node):
        # THIS is the scored target and FROM the scoring country.
        target = f"country[THIS; {node.key}]"
        self._walk(
            path,
            node.children,
            Scope(target, target, (), (f"country[FROM; {node.key}]",)),
            f"{path}:{node.line}",
        )

    def _decision_entry(self, path, node):
        root = _root(path, node)
        caller = f"{path}:{node.line}"
        targets = self.decision_targets.get((path, node.key), ())
        if not targets:
            self._entry(path, node)
            return
        unbound = Scope(root, root)
        for block in node.children:
            if block.key in {"allowed", "target_root_trigger"}:
                self._walk(path, (block,), unbound, caller)
            else:
                for target in targets:
                    self._walk(path, (block,), Scope(root, root, (), (target,)), caller)

    def scan(self):
        relevant_events = {
            event for event, name in self.events.items() if name in self.relevant
        }
        for path, nodes in self.documents.items():
            if path.startswith(
                ("common/scripted_triggers/", "common/scripted_effects/", "events/")
            ):
                continue
            if not _might_reach_read(nodes, self.relevant, relevant_events):
                continue
            if path.startswith("common/national_focus/"):
                for node in nodes:
                    focuses = node.children if node.key == "focus_tree" else [node]
                    for focus in focuses:
                        if focus.key in {"focus", "shared_focus", "joint_focus"}:
                            self._entry(path, focus)
            elif path.startswith(("common/achievements/", "common/ai_strategy/")):
                for node in nodes:
                    self._entry(path, node)
            elif path.startswith("common/continuous_focus/"):
                for palette in nodes:
                    for focus in palette.children:
                        if focus.key == "focus":
                            self._entry(path, focus)
            elif path.startswith("common/scripted_diplomatic_actions/"):
                for node in nodes:
                    for action in node.children:
                        if action.children:
                            self._entry(
                                path, action, this=f"country[THIS; {action.key}]"
                            )
            elif path.startswith(("common/raids/", "common/operations/")):
                for node in nodes:
                    entries = node.children if node.key == "types" else (node,)
                    for entry in entries:
                        if entry.children:
                            self._entry(path, entry, sender=True)
            elif path.startswith("common/scripted_guis/"):
                for node in nodes:
                    for gui in node.children:
                        if gui.children:
                            self._gui_entry(path, gui)
            elif path.startswith("common/scorers/country/"):
                for node in nodes:
                    self._scorer_entry(path, node)
            elif path.startswith("common/decisions/"):
                for category in nodes:
                    for decision in category.children:
                        if decision.children:
                            self._decision_entry(path, decision)
            elif path.startswith("common/on_actions/"):
                for node in nodes:
                    hooks = node.children if node.key == "on_actions" else (node,)
                    for hook in hooks:
                        match = _COUNTRY_HOOK.fullmatch(hook.key)
                        if hook.key in _HOOKS_WITH_FROM:
                            self._entry(path, hook, sender=True)
                        elif match and not match[1]:
                            self._entry(path, hook)
                        elif match:
                            tag = match[1]
                            self._walk(
                                path,
                                hook.children,
                                Scope(tag, tag),
                                f"{path}:{hook.line}",
                            )
                        else:
                            self._walk(
                                path, (hook,), Scope(), path + " (caller unresolved)"
                            )
            elif path.startswith("history/countries/"):
                match = re.match(
                    r"([A-Z][A-Z0-9]{2})(?:\s|\.)", path.rsplit("/", 1)[-1]
                )
                country = match[1] if match else None
                self._walk(path, nodes, Scope(country, country), path)
            else:
                self._walk(path, nodes, Scope(), path + " (caller unresolved)")
        for event, name in self.events.items():
            path, node = self.definitions[name]
            if value(node, "is_triggered_only") != "yes":
                self._event(
                    event,
                    Scope(),
                    f"{path}:{node.line} (automatic or unresolved caller)",
                )
        self._drain()
        for name in sorted(self.relevant & self.definitions.keys()):
            if not self.seen[name]:
                path, node = self.definitions[name]
                root = _root(path, node) if name.startswith("event:") else None
                self._enqueue(
                    name, Scope(root, root), f"{path}:{node.line} (caller unresolved)"
                )
        self._drain()
        return sorted(self.reads)

    def _drain(self):
        while self.queue:
            name, scope, caller = self.queue.popleft()
            path, node = self.definitions[name]
            if name.startswith("event:"):
                trigger = next(
                    (child for child in node.children if child.key == "trigger"), None
                )
                scope = scope.constrain(trigger.children) if trigger else scope
            if scope is not None:
                self._walk(path, node.children, scope, caller)


def _decision_country_targets(text):
    # The assignment-only AST does not preserve bare tokens in targets = { ... }.
    for _, _, category in iter_statements(strip_comments(text)):
        if category is None:
            continue
        for name, _, body in iter_statements(category):
            if body is None:
                continue
            fields = {
                key: block if block is not None else scalar
                for key, scalar, block in iter_statements(body)
            }
            if fields.get("state_target", "no") != "no":
                continue
            targets = (fields.get("targets") or "").split()
            if fields.get("target_array"):
                yield name, (f"country[FROM; {name}]",)
            elif targets and all(_TAG.fullmatch(tag) for tag in targets):
                if fields.get("targets_dynamic") == "yes":
                    yield name, (f"country[FROM; {name}]",)
                else:
                    yield name, tuple(targets)


def scan_documents(documents):
    """Return bindings from relative script paths mapped to raw text."""
    parsed = {}
    pools = set()
    decision_targets = {}
    for path, text in sorted(documents.items()):
        parsed[path] = script_nodes(text)
        pools.update(event_pool_targets(text))
        if path.startswith("common/decisions/") and not path.startswith(
            "common/decisions/categories/"
        ):
            for name, targets in _decision_country_targets(text):
                decision_targets[path, name] = targets
    reader = Reader(parsed, decision_targets)
    for event in sorted(pools):
        reader._event(event, Scope(), "event pool (caller unresolved)")
    return reader.scan()


class Validator(BaseValidator):
    TITLE = "INFLUENCE TRIGGER READ VALIDATION"

    def validate_influence_reads(self):
        self._log_section("Foreign-influence trigger bindings (advisory)")
        files = self._collect_files(_PATTERNS, ignore_staged=True)
        documents = {}
        for path in sorted(files):
            text = read_file(path)
            relative = os.path.relpath(path, self.mod_path).replace(os.sep, "/")
            documents[relative] = text
        selected = None
        if self.staged_only:
            selected = {
                os.path.relpath(path, self.mod_path).replace(os.sep, "/")
                for path in self._collect_files(_PATTERNS)
            }
        self.bindings = [
            row
            for row in scan_documents(documents)
            if selected is None or row.file in selected
        ]
        for row in self.bindings:
            if row.status != "resolved":
                category = (
                    "influence-read-self"
                    if row.status == "self"
                    else "influence-read-unresolved"
                )
                self.add_warning(category, row.message(), row.file, row.line)
            self.log(f"  {row.file}:{row.line} - {row.message()}")
        self.log(
            f"Reviewed {len(self.bindings)} influence-read binding(s); resolved pairs are not defect findings"
        )

    def run_validations(self):
        self.validate_influence_reads()

    def save_output(self):
        super().save_output()
        if self.output_file:
            path = os.path.splitext(self.output_file)[0] + ".bindings.jsonl"
            atomic_write_text(
                path,
                "".join(
                    json.dumps(asdict(row), sort_keys=True) + "\n"
                    for row in getattr(self, "bindings", [])
                ),
            )


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Review country bindings in foreign-influence trigger reads (advisory)",
    )
