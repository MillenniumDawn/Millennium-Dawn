#!/usr/bin/env python3

"""
Millennium Dawn MIO Standardizer
Standardizes HOI4 military industrial organization files according to
Millennium Dawn coding standards.
"""

import re
from typing import Any, Dict, List

from common_utils import BaseStandardizer, opener_with_comment, run_standardizer
from shared_utils import (
    blank_quoted_strings,
    collapse_or_compact,
    compact_block,
    extract_block,
    iter_direct_child_blocks,
    iter_statement_ops,
    normalize_spacing,
    strip_comments,
    strip_inline_comment,
)

_UPGRADE_PAYMENTS = (
    "expenditure_for_mio_upgrade",
    "expenditure_medium_for_mio_upgrade",
    "expenditure_large_for_mio_upgrade",
)
_COMPLETION_BLOCK = re.compile(r"\b(\w+)\s*=\s*\{")


def _has_mio_payment(body: str) -> bool:
    for key, op, value, block in iter_statement_ops(body):
        if op != "=":
            continue
        if value == "yes" and key in _UPGRADE_PAYMENTS:
            return True
        if key == "hidden_effect" and block and _has_mio_payment(block):
            return True
    return False


def _without_legacy_payments(body: str) -> str:
    # Keep offsets into the original script, including comments and quoted strings.
    clean = blank_quoted_strings(
        "\n".join(
            strip_inline_comment(line).ljust(len(line)) for line in body.split("\n")
        )
    )
    kept = []
    start = 0
    blocks = list(iter_direct_child_blocks(clean, _COMPLETION_BLOCK))
    for index, (match, _, closing) in enumerate(blocks):
        if match.start() < start:
            continue
        block = clean[match.start() : closing + 1]
        if "free_trait_picks" not in block and "small_expenditure" not in block:
            continue
        if _has_mio_payment(block):
            continue
        # Drop the legacy choice as a unit, even if one branch displays a payment.
        if match[1] == "if" and "free_trait_picks" in block and index + 1 < len(blocks):
            other, opening, end = blocks[index + 1]
            if (
                other[1] == "else"
                and not clean[closing + 1 : other.start()].strip()
                and "small_expenditure" in clean[opening + 1 : end]
            ):
                closing = end
        kept.append(body[start : match.start()])
        start = closing + 1
    kept.append(body[start:])
    return "".join(kept)


class MIOStandardizer(BaseStandardizer):
    """Standardizer for HOI4 military industrial organizations"""

    MANUFACTURER_CALLBACK_NAMES = (
        "on_design_team_assigned_to_tech",
        "on_design_team_assigned_to_variant",
        "on_industrial_manufacturer_assigned",
        "on_tech_research_cancelled",
        "on_tech_research_completed",
        "on_industrial_manufacturer_unassigned",
    )

    def get_block_pattern(self) -> str:
        """Return regex pattern to identify MIO organization blocks"""
        return r"^[A-Za-z0-9_:.@\-]+\s*=\s*{"

    def extract_properties(self, block_lines: List[str]) -> Dict[str, Any]:
        """Extract properties from a MIO block"""
        block_lines = [normalize_spacing(line) for line in block_lines]
        props: Dict[str, Any] = {
            "organization_id": "",
            "name": "",
            "allowed": [],
            "icon": [],
            "include": "",
            "task_capacity": "",
            "available": [],
            "visible": [],
            "on_callbacks": [],
            "ai_will_do": [],
            "equipment_type": [],
            "research_categories": [],
            "tree_header_text": [],
            "initial_trait": [],
            "traits": [],
            "other": [],
        }

        first_line = block_lines[0].strip()
        props["organization_id"] = first_line.split("=", 1)[0].strip()
        props["opener"] = opener_with_comment(props["organization_id"], first_line)

        i = 1

        while i < len(block_lines) - 1:
            line = block_lines[i].strip()

            if not line:
                i += 1
                continue

            if line.startswith("name ="):
                props["name"] = line
            elif line.startswith("allowed ="):
                block, next_i = extract_block(block_lines, i)
                props["allowed"].append(block)
                i = next_i
                continue
            elif line.startswith("available ="):
                block, next_i = extract_block(block_lines, i)
                props["available"].append(block)
                i = next_i
                continue
            elif line.startswith("visible ="):
                block, next_i = extract_block(block_lines, i)
                props["visible"].append(block)
                i = next_i
                continue
            elif line.startswith("icon ="):
                if "{" in line:
                    block, next_i = extract_block(block_lines, i)
                    props["icon"].append(block)
                    i = next_i
                    continue
                props["icon"].append([f"\t{line}"])
            elif line.startswith("include ="):
                props["include"] = line
            elif line.startswith("ai_will_do ="):
                block, next_i = extract_block(block_lines, i)
                props["ai_will_do"].append(block)
                i = next_i
                continue
            elif line.startswith("task_capacity ="):
                props["task_capacity"] = line
            elif any(
                line.startswith(f"{name} =")
                for name in self.MANUFACTURER_CALLBACK_NAMES
            ):
                callback_name = line.split("=", 1)[0].strip()
                block, next_i = extract_block(block_lines, i)
                props["on_callbacks"].append((callback_name, block))
                i = next_i
                continue
            elif line.startswith("equipment_type ="):
                block, next_i = extract_block(block_lines, i)
                props["equipment_type"].append(block)
                i = next_i
                continue
            elif line.startswith("research_categories ="):
                block, next_i = extract_block(block_lines, i)
                props["research_categories"].append(block)
                i = next_i
                continue
            elif line.startswith("tree_header_text ="):
                block, next_i = extract_block(block_lines, i)
                props["tree_header_text"].append(block)
                i = next_i
                continue
            elif line.startswith("initial_trait ="):
                block, next_i = extract_block(block_lines, i)
                props["initial_trait"].append(block)
                i = next_i
                continue
            elif line.startswith("trait ="):
                block, next_i = extract_block(block_lines, i)
                props["traits"].append(block)
                i = next_i
                continue
            else:
                props["other"].append(block_lines[i])

            i += 1

        return props

    def format_block(self, props: Dict[str, Any]) -> List[str]:
        """Format MIO according to Millennium Dawn standard"""
        lines = [props["opener"]]

        if props["allowed"]:
            lines.extend(self._format_allowed_blocks(props["allowed"]))

        if props["name"]:
            lines.append(f"\t{props['name']}")

        if props["icon"]:
            self._add_blocks(lines, props["icon"])

        if props["include"]:
            lines.append(f"\t{props['include']}")

        # Every section below opens with `_add_blank_line_if_needed`, which is a
        # separator: it only fires when something precedes it. A section must not
        # also close with a blank, or the last one leaves a dead line before `}`.
        if props["task_capacity"]:
            self._add_blank_line_if_needed(lines)
            lines.append(f"\t{props['task_capacity']}")

        for key in ("available", "visible"):
            for block in props[key]:
                self._add_blank_line_if_needed(lines)
                lines.extend(self.format_nested_block(block, "\t"))

        for _name, block in props["on_callbacks"]:
            self._add_blank_line_if_needed(lines)
            lines.extend(self.format_nested_block(block, "\t"))

        if props["other"]:
            self._add_blank_line_if_needed(lines)
            self._add_comments(lines, props["other"])

        if props["ai_will_do"]:
            self._add_blank_line_if_needed(lines)
            self._add_blocks(lines, props["ai_will_do"])

        for key in ("equipment_type", "research_categories"):
            if props[key]:
                self._add_blank_line_if_needed(lines)
                self._add_token_list_blocks(lines, props[key], key, "\t")

        if props["tree_header_text"]:
            self._add_blank_line_if_needed(lines)
            self._add_blocks(lines, props["tree_header_text"])

        for key in ("initial_trait", "traits"):
            if props[key]:
                self._add_blank_line_if_needed(lines)
                self._add_blocks(lines, props[key], is_trait=True)

        lines.append("}")
        return self._clean_blank_lines(lines)

    def format_nested_block(
        self, block_lines: List[str], base_indent: str
    ) -> List[str]:
        """Re-emit a parsed block at base_indent, recomputing each inner line's
        indent from running brace depth. Drops blank lines and trailing whitespace."""
        result: List[str] = []
        depth = 0
        for line in block_lines:
            stripped = line.strip()
            if not stripped:
                continue
            leading_closes = 0
            for ch in stripped:
                if ch == "}":
                    leading_closes += 1
                elif not ch.isspace():
                    break
            emit_depth = max(0, depth - leading_closes)
            result.append(base_indent + ("\t" * emit_depth) + stripped)
            depth = max(0, depth + stripped.count("{") - stripped.count("}"))
        return result

    def normalize_on_complete(self, block_lines: List[str]) -> List[str]:
        """Replace legacy free-pick handling without reordering modern payments."""
        content = blank_quoted_strings(strip_comments("\n".join(block_lines)))
        if (
            not content.lstrip().startswith("on_complete")
            or "free_trait_picks" not in content
        ):
            return block_lines
        indent = block_lines[0][: len(block_lines[0]) - len(block_lines[0].lstrip())]
        inner_indent = indent + "\t"

        text = "\n".join([*block_lines[:-1], strip_inline_comment(block_lines[-1])])
        body = text.partition("{")[2].rpartition("}")[0]
        remaining = _without_legacy_payments(body)
        if len(block_lines) == 1:
            if remaining == body:
                if _has_mio_payment(content.partition("{")[2]):
                    return block_lines
                remaining = ""
            else:
                remaining = inner_indent + remaining.strip()
        other_lines = [line.rstrip() for line in remaining.splitlines() if line.strip()]
        if not other_lines:
            return [f"{indent}on_complete = {{ expenditure_for_mio_upgrade = yes }}"]

        result = [f"{indent}on_complete = {{", *other_lines]
        kept_content = blank_quoted_strings(strip_comments("\n".join(other_lines)))
        if not _has_mio_payment(kept_content):
            result.append(f"{inner_indent}expenditure_for_mio_upgrade = yes")
        result.append(f"{indent}}}")
        return result

    def _normalize_token_list(
        self, block_lines: List[str], key: str, indent: str
    ) -> List[str]:
        """Format `key = { tokens }` as single-line for 1 token, multi-line for 2+.
        Falls back to compact_block if the block contains comments (to preserve them),
        or collapse_or_compact if the block wraps a nested block (e.g.
        `parent = { traits = { ... } }`) whose inner `{`/`}`/`=` must not be
        flattened into stray tokens.
        """
        for line in block_lines:
            if line.strip().startswith("#"):
                return compact_block(block_lines)

        full = " ".join(l.strip() for l in block_lines if l.strip())
        if "{" in full and "}" in full:
            inner = full.split("{", 1)[1].rsplit("}", 1)[0].strip()
            if "{" in inner or "}" in inner:
                return collapse_or_compact(block_lines, indent)

        content_tokens = []
        for line in block_lines:
            stripped = line.strip()
            if not stripped or stripped in ("{", "}"):
                continue
            if stripped.startswith(key):
                if "{" in stripped:
                    inner = stripped.split("{", 1)[1]
                    if "}" in inner:
                        inner = inner.rsplit("}", 1)[0]
                    if inner.strip():
                        content_tokens.extend(inner.split())
            elif stripped != "}":
                content_tokens.extend(stripped.rstrip("}").split())

        if not content_tokens:
            return compact_block(block_lines)
        if len(content_tokens) == 1:
            return [f"{indent}{key} = {{ {content_tokens[0]} }}"]

        inner_indent = indent + "\t"
        result = [f"{indent}{key} = {{"]
        for tok in content_tokens:
            result.append(f"{inner_indent}{tok}")
        result.append(f"{indent}}}")
        return result

    def _normalize_modifier_block(
        self, block_lines: List[str], key: str, indent: str
    ) -> List[str]:
        """Format `key = { stat = value ... }` as single-line for 1 modifier, multi-line for 2+.
        Falls back to compact_block if the block contains comments or nested blocks.
        """
        for line in block_lines:
            if line.strip().startswith("#"):
                return compact_block(block_lines)

        full = " ".join(l.strip() for l in block_lines if l.strip())
        if not full.startswith(key) or "{" not in full or "}" not in full:
            return compact_block(block_lines)

        inner = full.split("{", 1)[1].rsplit("}", 1)[0].strip()
        if "{" in inner or "}" in inner:
            # Nested block: collapse single-leaf chains to one line, else keep
            # multi-line via compact_block (the helper's own fallback).
            return collapse_or_compact(block_lines, indent)

        tokens = inner.split()
        if not tokens:
            return compact_block(block_lines)
        if len(tokens) % 3 != 0:
            return compact_block(block_lines)

        pairs = []
        for j in range(0, len(tokens), 3):
            if tokens[j + 1] != "=":
                return compact_block(block_lines)
            pairs.append(f"{tokens[j]} = {tokens[j + 2]}")

        if len(pairs) == 1:
            return [f"{indent}{key} = {{ {pairs[0]} }}"]

        inner_indent = indent + "\t"
        result = [f"{indent}{key} = {{"]
        for p in pairs:
            result.append(f"{inner_indent}{p}")
        result.append(f"{indent}}}")
        return result

    def _merge_and_normalize_modifier_blocks(
        self, blocks: List[List[str]], key: str, indent: str
    ) -> List[str]:
        """Merge multiple blocks with the same key into a single block, deduping
        modifiers (last value wins). Falls back to per-block normalization if any
        block contains comments or nested blocks.
        """
        if not blocks:
            return []
        if len(blocks) == 1:
            return self._normalize_modifier_block(blocks[0], key, indent)

        merged_pairs: Dict[str, str] = {}
        for block in blocks:
            for line in block:
                if line.strip().startswith("#"):
                    return self._fallback_concat_modifier_blocks(blocks, key, indent)

            full = " ".join(l.strip() for l in block if l.strip())
            if not full.startswith(key) or "{" not in full or "}" not in full:
                return self._fallback_concat_modifier_blocks(blocks, key, indent)

            inner = full.split("{", 1)[1].rsplit("}", 1)[0].strip()
            if "{" in inner or "}" in inner:
                return self._fallback_concat_modifier_blocks(blocks, key, indent)

            tokens = inner.split()
            if not tokens:
                continue
            if len(tokens) % 3 != 0:
                return self._fallback_concat_modifier_blocks(blocks, key, indent)

            for j in range(0, len(tokens), 3):
                if tokens[j + 1] != "=":
                    return self._fallback_concat_modifier_blocks(blocks, key, indent)
                merged_pairs[tokens[j]] = tokens[j + 2]

        if not merged_pairs:
            return self._normalize_modifier_block(blocks[0], key, indent)

        if len(merged_pairs) == 1:
            stat, value = next(iter(merged_pairs.items()))
            return [f"{indent}{key} = {{ {stat} = {value} }}"]

        inner_indent = indent + "\t"
        result = [f"{indent}{key} = {{"]
        for stat, value in merged_pairs.items():
            result.append(f"{inner_indent}{stat} = {value}")
        result.append(f"{indent}}}")
        return result

    def _fallback_concat_modifier_blocks(
        self, blocks: List[List[str]], key: str, indent: str
    ) -> List[str]:
        """Concat each block separately when merge isn't safe (comments/nested)."""
        result: List[str] = []
        for block in blocks:
            result.extend(self._normalize_modifier_block(block, key, indent))
        return result

    def normalize_mutually_exclusive(
        self, block_lines: List[str], inner_indent: str
    ) -> List[str]:
        """Format mutually_exclusive based on token count (single-line for 1, multi-line for 2+)"""
        return self._normalize_token_list(
            block_lines, "mutually_exclusive", inner_indent
        )

    def normalize_limit_to_equipment_type(
        self, block_lines: List[str], inner_indent: str
    ) -> List[str]:
        """Format limit_to_equipment_type based on token count (single-line for 1, multi-line for 2+)"""
        return self._normalize_token_list(
            block_lines, "limit_to_equipment_type", inner_indent
        )

    def format_trait_block(self, block_lines: List[str]) -> List[str]:
        """Format a trait block with blank lines between logical sections"""
        if not block_lines:
            return block_lines

        outer_indent = block_lines[0][
            : len(block_lines[0]) - len(block_lines[0].lstrip())
        ]
        inner_indent = outer_indent + "\t"

        sections: Dict[str, List[str]] = {
            "identity": [],
            "available": [],
            "visible": [],
            "parents": [],
            "position": [],
            "mutually_exclusive": [],
            "limit": [],
            "equipment_bonus": [],
            "production_bonus": [],
            "organization_modifier": [],
            "on_complete": [],
            "ai_will_do": [],
            "other": [],
        }
        modifier_blocks: Dict[str, List[List[str]]] = {
            "equipment_bonus": [],
            "production_bonus": [],
            "organization_modifier": [],
        }

        i = 1
        while i < len(block_lines) - 1:
            line = block_lines[i]
            stripped = line.strip()
            if not stripped:
                i += 1
                continue

            if stripped.startswith(
                ("token =", "name =", "icon =", "special_trait_background =")
            ):
                if "{" in stripped:
                    sub, i = extract_block(block_lines, i)
                    sections["identity"].extend(compact_block(sub))
                else:
                    sections["identity"].append(f"{inner_indent}{stripped}")
                    i += 1
            elif stripped.startswith("available ="):
                sub, i = extract_block(block_lines, i)
                sections["available"].extend(
                    self.format_nested_block(sub, inner_indent)
                )
            elif stripped.startswith("visible ="):
                sub, i = extract_block(block_lines, i)
                sections["visible"].extend(self.format_nested_block(sub, inner_indent))
            elif stripped.startswith(("all_parents =", "any_parent =", "parent =")):
                key_name = stripped.split("=", 1)[0].strip()
                if "{" in stripped:
                    sub, i = extract_block(block_lines, i)
                    sections["parents"].extend(
                        self._normalize_token_list(sub, key_name, inner_indent)
                    )
                else:
                    sections["parents"].append(f"{inner_indent}{stripped}")
                    i += 1
            elif stripped.startswith(("position =", "relative_position_id =")):
                if "{" in stripped:
                    sub, i = extract_block(block_lines, i)
                    sections["position"].extend(compact_block(sub))
                else:
                    sections["position"].append(f"{inner_indent}{stripped}")
                    i += 1
            elif stripped.startswith("mutually_exclusive ="):
                sub, i = extract_block(block_lines, i)
                sections["mutually_exclusive"].extend(
                    self.normalize_mutually_exclusive(sub, inner_indent)
                )
            elif stripped.startswith("limit_to_equipment_type ="):
                sub, i = extract_block(block_lines, i)
                sections["limit"].extend(
                    self.normalize_limit_to_equipment_type(sub, inner_indent)
                )
            elif stripped.startswith("equipment_bonus ="):
                sub, i = extract_block(block_lines, i)
                modifier_blocks["equipment_bonus"].append(sub)
            elif stripped.startswith("production_bonus ="):
                sub, i = extract_block(block_lines, i)
                modifier_blocks["production_bonus"].append(sub)
            elif stripped.startswith("organization_modifier ="):
                sub, i = extract_block(block_lines, i)
                modifier_blocks["organization_modifier"].append(sub)
            elif stripped.startswith("on_complete ="):
                sub, i = extract_block(block_lines, i)
                sections["on_complete"].extend(self.normalize_on_complete(sub))
            elif stripped.startswith("ai_will_do ="):
                sub, i = extract_block(block_lines, i)
                sections["ai_will_do"].extend(compact_block(sub))
            else:
                sections["other"].append(f"{inner_indent}{stripped}")
                i += 1

        for mod_key, blocks in modifier_blocks.items():
            if blocks:
                sections[mod_key].extend(
                    self._merge_and_normalize_modifier_blocks(
                        blocks, mod_key, inner_indent
                    )
                )

        result = [block_lines[0].rstrip()]
        section_order = [
            "identity",
            "available",
            "visible",
            "parents",
            "position",
            "mutually_exclusive",
            "limit",
            "equipment_bonus",
            "production_bonus",
            "organization_modifier",
            "on_complete",
            "ai_will_do",
            "other",
        ]
        first = True
        for key in section_order:
            if not sections[key]:
                continue
            if not first:
                result.append("")
            for line in sections[key]:
                result.append(line.rstrip())
            first = False

        result.append(block_lines[-1].rstrip())
        return result

    def compact_allowed_block(self, block_lines: List[str]) -> str:
        """Compact allowed block into a single standardized line.

        Preserves nested braces (e.g. `OR = { ... }`) by extracting the content
        between the outermost `{` and `}` of the `allowed` block as a whole,
        rather than dropping every `}` token individually.
        """
        if not block_lines:
            return "\tallowed = { }"

        full = " ".join(line.strip() for line in block_lines if line.strip())
        if "{" not in full or "}" not in full:
            return "\tallowed = { }"

        content = full.split("{", 1)[1].rsplit("}", 1)[0].strip()
        content = " ".join(content.split())
        content = content.replace("{ ", "{").replace(" }", "}")
        content = content.replace("=", " = ")
        content = " ".join(content.split())
        return f"\tallowed = {{ {content} }}"

    def _add_blocks(
        self, lines: List[str], blocks: List[List[str]], is_trait: bool = False
    ) -> None:
        for index, block in enumerate(blocks):
            formatter = self.format_trait_block if is_trait else compact_block
            for line in formatter(block[:]):
                lines.append(line)
            if index < len(blocks) - 1:
                lines.append("")

    def _add_token_list_blocks(
        self,
        lines: List[str],
        blocks: List[List[str]],
        key: str,
        indent: str,
    ) -> None:
        for index, block in enumerate(blocks):
            for line in self._normalize_token_list(block, key, indent):
                lines.append(line)
            if index < len(blocks) - 1:
                lines.append("")

    def _format_allowed_blocks(self, blocks: List[List[str]]) -> List[str]:
        return [self.compact_allowed_block(block) for block in blocks]

    def _add_comments(self, lines: List[str], comments: List[str]) -> None:
        for comment in comments:
            if comment.strip():
                lines.append(comment.rstrip())

    def _add_blank_line_if_needed(self, lines: List[str]) -> None:
        if len(lines) > 1 and lines[-1].strip():
            lines.append("")

    def _clean_blank_lines(self, lines: List[str]) -> List[str]:
        cleaned_lines = []
        blank_count = 0

        for line in lines:
            if line.strip():
                blank_count = 0
                cleaned_lines.append(line)
            else:
                blank_count += 1
                if blank_count <= 1:
                    cleaned_lines.append("")

        return cleaned_lines


def main():
    run_standardizer(
        MIOStandardizer,
        "Standardize HOI4 military industrial organization files according to Millennium Dawn coding standards",
    )


if __name__ == "__main__":
    main()
