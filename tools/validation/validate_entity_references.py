"""Check clone parents, attachment targets and visual event nodes."""

import struct
import sys
from collections import defaultdict
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "assets"))

import disk_cache
import mesh_bindings
from equipment_variant_context import script_nodes, value
from validate_mesh_textures import parse_mesh_materials
from validator_common import BaseValidator, FileOpener, list_files, run_validator_main

ENTITY_DIRS = ("gfx/entities", "gfx/models")
VANILLA_ENTITIES = Path(__file__).with_name("vanilla_entities.txt")


def _parse_entities(text: str) -> tuple[set[str], list[tuple[str, str, str, int]]]:
    names = set()
    references = []
    for entity in script_nodes(text):
        if entity.key != "entity" or entity.op != "=":
            continue
        name = value(entity, "name")
        if not name:
            continue
        names.add(name.casefold())
        for field in entity.children:
            if field.op != "=":
                continue
            if field.key == "clone" and field.value:
                references.append((name, "clone", field.value.strip('"'), field.line))
            if field.key == "attach" and field.value is None:
                for target in field.children:
                    if target.key != "name" and target.op == "=" and target.value:
                        references.append(
                            (name, "attach", target.value.strip('"'), target.line)
                        )
    return names, references


class Validator(BaseValidator):
    TITLE = "ENTITY REFERENCE VALIDATION"
    STAGED_EXTENSIONS = [".asset", ".gfx", ".mesh"]
    STAGED_INCLUDE_MISSING = True

    def validate_entity_references(self):
        root = Path(self.mod_path)
        entities = {}
        for directory in ENTITY_DIRS:
            for path in list_files(root / directory, ("*.asset", "*.gfx")):
                text = FileOpener.open_text_file(path)
                entities[path] = disk_cache.per_file_cached_by_content(
                    self.mod_path,
                    "entity_references",
                    path,
                    text,
                    partial(_parse_entities, text),
                )
        if not any(references for _, references in entities.values()):
            return
        defined = set()
        for line in VANILLA_ENTITIES.read_text(encoding="utf-8").splitlines():
            entry = line.strip()
            if entry and not entry.startswith("#"):
                defined.add(entry.casefold())
        for names, _ in entities.values():
            defined.update(names)
        for path, (_, references) in entities.items():
            relative = Path(path).relative_to(root).as_posix()
            for name, kind, target, line in references:
                if target.casefold() not in defined:
                    self.add_warning(
                        f"entity-missing-{kind}",
                        f"Entity '{name}' references undefined {kind} target '{target}'",
                        relative,
                        line,
                    )

    def validate_event_nodes(self):
        root = Path(self.mod_path)
        # Hosted validation has definitions only. Meshes are available locally.
        if not any((root / "gfx/models").rglob("*.mesh")):
            return
        staged = {Path(p).relative_to(root).as_posix() for p in self.staged_files or ()}
        resolver = mesh_bindings.BindingResolver(root)
        cache = {}
        missing = defaultdict(dict)
        for owner, events, path in resolver.event_meshes(staged):
            if path not in cache:
                sockets = set()
                try:
                    data = resolver.mod.data(path)
                    if resolver.mod.record(path, data)["status"] == "unavailable":
                        cache[path] = None
                        continue
                    parse_mesh_materials(data, sockets=sockets)
                except (ValueError, OSError, IndexError, struct.error) as exc:
                    self.add_warning(
                        "entity-unreadable-mesh",
                        f"Cannot inspect event nodes: {exc}",
                        path,
                    )
                    cache[path] = None
                else:
                    cache[path] = sockets
            if cache[path] is None:
                continue
            for (file, source, socket), line in events.items():
                if socket not in cache[path]:
                    missing[file, source, socket, path].setdefault(owner, line)
        for (file, source, socket, path), owners in missing.items():
            affected = ", ".join(list(owners)[:2])
            if len(owners) > 2:
                affected += f" and {len(owners) - 2} more"
            self.add_warning(
                "entity-missing-node",
                f"Event node '{socket}' from '{source}' missing on '{path}' ({affected})",
                file,
                min(owners.values()),
            )

    def run_validations(self):
        if self.staged_only and not self.staged_touches(ENTITY_DIRS):
            return
        self.validate_entity_references()
        self.validate_event_nodes()


if __name__ == "__main__":
    run_validator_main(
        Validator, "Validate clone, attachment and visual event node references"
    )
