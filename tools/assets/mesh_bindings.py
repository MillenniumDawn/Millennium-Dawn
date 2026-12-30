"""Resolve effective graphical assets and screen locally assigned animation clips."""

import hashlib
import json
import os
import posixpath
import re
import struct
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

TOOLS = Path(__file__).resolve().parents[1]
for directory in (TOOLS, TOOLS / "validation"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from equipment_variant_context import script_nodes
from validate_mesh_textures import (
    SLOTS,
    TEXTURE_EXTENSIONS,
    effective_materials,
    parse_mesh_materials,
)

SCHEMA = "md-mesh-bindings-v1"
DEFINITION_DIRS = ("gfx/entities/", "gfx/models/")
BLOCKS = frozenset(("entity", "pdxmesh", "animation"))
WRAPPERS = frozenset(("objecttypes", "object_types", "entities", "animations"))
AVAILABLE = frozenset(("resolved", "identical"))
WATCH_EXTENSIONS = frozenset((".asset", ".gfx", ".mesh", ".anim", *TEXTURE_EXTENSIONS))
GIT_TIMEOUT = 90
MAX_ATTACHMENT_DEPTH = 24


def register(commands, repo_root):
    """Register the read-only commands with optimise_models.py."""
    step = commands.add_parser(
        "bindings", help="resolve an entity's local dependencies"
    )
    step.add_argument("entity")
    step.add_argument("--root", type=Path, default=repo_root, help="mod repository")
    step.add_argument("--tree", help="local Git revision (default: working tree)")
    step.add_argument(
        "--game-root", type=Path, help="optional unpacked local game root"
    )
    step.add_argument(
        "--json", action="store_true", help="emit a JSON binding manifest"
    )
    step.add_argument("--require-complete", action="store_true")
    step.set_defaults(handler=bindings_handler)
    step = commands.add_parser(
        "coverage", help="screen clips assigned by a binding manifest"
    )
    step.add_argument("bindings", type=Path, help="JSON output from bindings --json")
    step.add_argument(
        "--view", action="append", help="repeat for multiple review views"
    )
    step.add_argument("--crop", type=int, nargs=4, default=(0, 0, 1024, 1024))
    step.add_argument(
        "--max-samples", type=int, default=3, help="samples per clip, 1–32"
    )
    step.add_argument("--require-complete", action="store_true")
    step.set_defaults(handler=coverage_handler)


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _json_digest(value):
    return _digest(json.dumps(value, sort_keys=True, ensure_ascii=True).encode())


def _key(path):
    return posixpath.normpath(str(path).replace("\\", "/").lstrip("/")).casefold()


def _assignments(node, key=None):
    return [
        c
        for c in node.children
        if c.op == "=" and (key is None or c.key.casefold() == key)
    ]


def _value(node, key):
    values = _assignments(node, key)
    return _scalar(values[-1]) if values else None


def _scalar(node):
    return node.value.strip('"') if node.value is not None else None


def _structure(node):
    return [
        node.key.casefold(),
        node.op,
        node.value,
        [_structure(child) for child in node.children],
    ]


def _definitions(nodes):
    for node in nodes:
        key = node.key.casefold()
        if node.op != "=" or node.value is not None:
            continue
        if key in BLOCKS:
            if _value(node, "name"):
                yield key, node
        elif key in WRAPPERS:
            yield from _definitions(node.children)


@lru_cache(maxsize=8)
def _parsed_definition_file(data):
    return tuple(_definitions(script_nodes(data.decode("utf-8-sig"))))


def _git(root, *args, data=None):
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        input=data,
        capture_output=True,
        timeout=GIT_TIMEOUT,
        check=False,
    )
    if result.returncode:
        message = result.stderr.decode("utf-8", "replace").strip()
        raise ValueError(message or f"git {args[0]} exited {result.returncode}")
    return result.stdout


def _exact_revision(root, revision):
    return (
        _git(root, "rev-parse", "--verify", "--end-of-options", revision + "^{commit}")
        .decode()
        .strip()
    )


def _usage_path(path):
    if not isinstance(path, str) or not path.startswith("gfx/"):
        raise ValueError(f"expected a relative gfx path, got {path!r}")
    if "\\" in path or any(p in {"", ".", ".."} for p in path.split("/")):
        raise ValueError(f"invalid relative asset path {path!r}")
    return path


def _local_asset(root, path):
    resolved = (root / _usage_path(path)).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"asset leaves its source root: {path}")
    return resolved


def read_asset(manifest, record):
    """Read a resolved record from the selected tree and verify its recorded digest."""
    if record.get("status") not in AVAILABLE:
        raise ValueError(f"unresolved asset: {record.get('name')}")
    origin = record["origin"]
    if origin not in {"mod", "game"}:
        raise ValueError(f"unknown asset origin {origin!r}")
    path = _usage_path(record["path"])
    root = Path(manifest["root" if origin == "mod" else "game_root"]).resolve()
    revision = manifest.get("revision") if origin == "mod" else None
    if revision and not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision):
        raise ValueError("binding manifest needs an exact Git revision hash")
    data = (
        _git(root, "show", f"{revision}:{path}")
        if revision
        else _local_asset(root, path).read_bytes()
    )
    if _digest(data) != record["sha256"]:
        raise ValueError(f"asset changed since bindings were recorded: {path}")
    return data


def read_manifest(path):
    with Path(path).open(encoding="utf-8") as fh:
        manifest = json.load(fh)
    if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA:
        raise ValueError("expected a JSON manifest from bindings --json")
    if not isinstance(manifest.get("variants"), list):
        raise ValueError("binding manifest is missing its variants")
    return manifest


class AssetTree:
    """Index names once and load only the files needed by the requested model."""

    def __init__(self, root, *, revision=None, origin="mod", mesh_sources=None):
        self.root = Path(root).resolve()
        self.origin = origin
        self.mesh_sources = mesh_sources or {}
        if not (self.root / "gfx").is_dir() and not revision:
            if origin == "game":
                raise ValueError(f"{self.root} has no unpacked gfx directory")
        self.revision = _exact_revision(self.root, revision) if revision else None
        self.paths = defaultdict(list)
        self.textures = defaultdict(list)
        self.blobs = {}
        self.identities = {}
        self._index()

    def _index(self):
        if self.revision:
            rows = _git(
                self.root, "ls-tree", "-rz", "--full-tree", self.revision, "--", "gfx"
            ).split(b"\0")
            for row in filter(None, rows):
                meta, name = row.split(b"\t", 1)
                mode, kind, oid = meta.decode().split()
                if kind == "blob" and mode != "120000":
                    self.blobs[os.fsdecode(name)] = oid
            paths = list(self.blobs)
        else:
            paths = [
                (Path(directory) / name).relative_to(self.root).as_posix()
                for directory, _, files in os.walk(self.root / "gfx")
                for name in files
            ]
        for path in sorted(paths):
            suffix = Path(path).suffix.casefold()
            if suffix in WATCH_EXTENSIONS:
                self.paths[path.casefold()].append(path)
            if suffix in TEXTURE_EXTENSIONS:
                self.textures[posixpath.basename(path).casefold()].append(path)

    def data(self, path):
        if self.revision:
            return _git(self.root, "cat-file", "blob", self.blobs[path])
        if path in self.mesh_sources:
            return self.mesh_sources[path]
        return _local_asset(self.root, path).read_bytes()

    def record(self, path, data=None):
        if path not in self.identities:
            data = self.data(path) if data is None else data
            pointer = data.startswith(b"version https://git-lfs.github.com/spec/v1\n")
            self.identities[path] = {
                "path": path,
                "origin": self.origin,
                "size": len(data),
                "sha256": _digest(data),
                "status": "unavailable" if pointer else "resolved",
            }
            if path.casefold().endswith(".dds") and not pointer:
                self.identities[path].update(_dds_size(data))
        return self.identities[path]

    def definitions(self, kinds=BLOCKS, shadowed=()):
        paths = [
            p
            for key, files in self.paths.items()
            for p in files
            if key.startswith(DEFINITION_DIRS)
            and key.endswith((".gfx", ".asset"))
            and key not in shadowed
        ]
        result = defaultdict(list)
        for path, data in self._definition_data(paths):
            for kind, node in _parsed_definition_file(data):
                if kind in kinds:
                    definition = Definition(self.origin, path, kind, node)
                    result[(kind, definition.name.casefold())].append(definition)
        return result

    def _definition_data(self, paths):
        if not self.revision:
            for path in paths:
                yield path, self.data(path)
            return
        # Use bounded batches to avoid a separate Git process per declaration file.
        for start in range(0, len(paths), 24):
            batch = paths[start : start + 24]
            request = "\n".join(self.blobs[p] for p in batch) + "\n"
            response = _git(self.root, "cat-file", "--batch", data=request.encode())
            offset = 0
            for path in batch:
                end = response.index(b"\n", offset)
                size = int(response[offset:end].rsplit(b" ", 1)[1])
                yield path, response[end + 1 : end + 1 + size]
                offset = end + size + 2


@dataclass(frozen=True)
class Definition:
    origin: str
    path: str
    kind: str
    node: object

    @property
    def name(self):
        return _value(self.node, "name")

    def location(self, node=None):
        return {
            "origin": self.origin,
            "path": self.path,
            "line": (node or self.node).line,
            "name": self.name,
            "sha256": self.stamp,
        }

    @cached_property
    def stamp(self):
        # Relative file assignments in identically spelled blocks may bind different assets.
        return _json_digest([posixpath.dirname(self.path), _structure(self.node)])


def pdxmesh_files(repo_root):
    """Return the single file path all declarations of a prepare alias reference."""
    tree = AssetTree(repo_root)
    result = {}
    for (_, name), declarations in tree.definitions({"pdxmesh"}).items():
        paths = {
            _file_context(_value(d.node, "file"), d) if _value(d.node, "file") else None
            for d in declarations
        }
        if len(paths) == 1 and (path := next(iter(paths))):
            result[name] = path.replace("\\", "/")
    return result


def _dds_size(data):
    import dds_mipmaps

    texture, reason = dds_mipmaps.read_header(data)
    if texture is None:
        return {"mip_bytes": None, "mip_error": reason}
    if texture.mipmaps > texture.full_chain:
        return {"mip_bytes": None, "mip_error": "too many declared mip levels"}
    size = sum(texture.level_size(level) for level in range(texture.mipmaps))
    if len(data) < dds_mipmaps.HEADER_SIZE + size:
        return {"mip_bytes": None, "mip_error": "truncated mip chain"}
    return {"mip_bytes": size}


def _unresolved(name, status, candidates=()):
    return {
        "name": name,
        "status": status,
        "path": None,
        "origin": None,
        "sha256": None,
        "candidates": list(candidates),
    }


def _effective_fields(chain):
    grouped = {}
    keyed = {"state", "state_alias", "attach", "locator", "node", "slot", "animation"}
    repeated = {"variant", "lod", "meshsettings"}
    for declaration in chain:
        local = defaultdict(list)
        for node in _assignments(declaration.node):
            key = node.key.casefold()
            name = _value(node, "name") if key in keyed else None
            if key == "animation":
                name = _value(node, "id")
            if key == "attach" and not name:
                name = next(iter(_assignments(node)), node).key
            local[(key, (name or "").casefold())].append((declaration, node))
        grouped.update(local)
    result = defaultdict(list)
    for (key, _), fields in grouped.items():
        result[key].extend(fields if key in keyed | repeated else fields[-1:])
    return result


def _field(fields, key):
    entries = fields[key]
    return _scalar(entries[-1][1]) if entries else None


def _named_block(node):
    return {
        child.key.strip('"'): _scalar(child)
        for child in _assignments(node)
        if child.value is not None
    }


def _file_context(name, declaration):
    value = name.replace("\\", "/")
    if value.lstrip("/").casefold().startswith("gfx/"):
        return posixpath.normpath(value.lstrip("/"))
    if declaration and not value.startswith("/"):
        return posixpath.normpath(
            posixpath.join(posixpath.dirname(declaration.path), value)
        )
    return ""


def _selector(declaration, node):
    key = node.key.casefold()
    return {
        "kind": key,
        "name": _value(node, "pdxmesh") or _value(node, "mesh") or _scalar(node),
        "file": _value(node, "file"),
        "distance": _value(node, "distance"),
        "weight": _value(node, "weight"),
        "definition": declaration.location(node),
    }


@dataclass(frozen=True)
class Selector:
    definition: Definition
    node: object
    binding: str | None = None

    def record(self):
        if self.node is not None:
            return _selector(self.definition, self.node)
        return {
            "kind": "primary",
            "name": self.binding,
            "file": None,
            "definition": self.definition.location(),
        }


def _selectors(declaration, nodes):
    for node in nodes:
        key = node.key.casefold()
        if key in {"variant", "lod"} or re.fullmatch(r"lod_?\d+", key):
            yield Selector(declaration, node)


def _entity_selectors(declarations, fields):
    primary = fields["pdxmesh"]
    source = primary[-1][0] if primary else declarations[-1]
    yield Selector(source, None, _field(fields, "pdxmesh"))
    for entries in fields.values():
        for definition, node in entries:
            yield from _selectors(definition, (node,))


def _settings(entries):
    for definition, node in entries:
        index = _value(node, "index") or "0"
        yield {
            "name": _value(node, "name"),
            "index": int(index) if index.isdecimal() else -1,
            "shader": _value(node, "shader"),
            "textures": {
                slot: value
                for slot in SLOTS.values()
                if (value := _value(node, slot)) is not None
            },
            "definition": definition.location(node),
        }


def _material_targets(materials, setting):
    name, index = setting["name"], setting["index"]
    if name is not None:
        return [
            i for i, m in enumerate(materials) if m.shape == name and m.index == index
        ]
    return [index] if 0 <= index < len(materials) else []


def _mesh_metadata(data):
    import pdx_mesh

    root = pdx_mesh.parse(data)
    drawn = [p for p in pdx_mesh.mesh_parts(root) if p.rendered and p.triangles]
    if not drawn:
        raise ValueError("mesh has no drawn faces")
    skinned = any(p.skin is not None for p in drawn)
    sockets = {
        member.name
        for node in pdx_mesh.walk(root)
        if node.name in {"skeleton", "locator", "locators"}
        for member in node.children
    }
    return skinned, sorted(sockets)


class BindingResolver:
    """Follow declarations and collect evidence with conservative fallback rules."""

    def __init__(self, root, *, revision=None, game_root=None, mesh_sources=None):
        self.mod = AssetTree(root, revision=revision, mesh_sources=mesh_sources)
        self.game = AssetTree(game_root, origin="game") if game_root else None
        self.index = self.mod.definitions()
        if self.game:
            for key, entries in self.game.definitions(shadowed=self.mod.paths).items():
                self.index.setdefault(key, entries)
        self.material_cache = {}
        self.clip_cache = {}
        self.texture_cache = {}

    def declaration(self, kind, name, issues):
        entries = self.index.get((kind, name.casefold()), ())
        if not entries:
            issues.append(
                {
                    "kind": kind,
                    "name": name,
                    "status": "missing" if self.game else "unavailable",
                }
            )
            return None
        if len(entries) > 1 and len({d.stamp for d in entries}) > 1:
            issues.append(
                {
                    "kind": kind,
                    "name": name,
                    "status": "ambiguous",
                    "candidates": [d.location() for d in entries],
                }
            )
            return None
        return entries[0]

    def chain(self, name, issues):
        chain = []
        seen = set()
        while name:
            if name.casefold() in seen:
                issues.append(
                    {
                        "kind": "clone",
                        "name": name,
                        "status": "cycle",
                        "chain": [d.location() for d in chain],
                    }
                )
                break
            seen.add(name.casefold())
            entry = self.declaration("entity", name, issues)
            if entry is None:
                break
            chain.append(entry)
            name = _value(entry.node, "clone")
        return chain[::-1]

    def select_records(self, name, paths, missing):
        if not paths:
            return _unresolved(name, missing)
        records = [tree.record(path) for tree, path in paths]
        if len({r["sha256"] for r in records}) > 1:
            return _unresolved(name, "ambiguous", records)
        first = records[0]
        status = (
            "identical"
            if len(records) > 1 and first["status"] == "resolved"
            else first["status"]
        )
        return {
            "name": name,
            **first,
            "status": status,
            "candidates": records if len(records) > 1 else [],
        }

    def file(self, name, declaration=None):
        if not name:
            return _unresolved(name, "missing")
        relative = _file_context(name, declaration)
        if not relative.casefold().startswith("gfx/"):
            return _unresolved(name, "invalid_path")
        paths = []
        for tree in (self.mod, self.game):
            if tree:
                paths = [(tree, p) for p in tree.paths.get(relative.casefold(), ())]
            if paths:
                break
        bare_missing = declaration and not _key(name).startswith("gfx/")
        missing = (
            "missing_mod_path"
            if bare_missing and declaration.origin == "mod"
            else "unavailable"
        )
        if self.game and missing == "unavailable":
            missing = "missing"
        return self.select_records(name, paths, missing)

    def texture(self, name):
        if not name:
            return _unresolved(name, "empty")
        key = posixpath.basename(_key(name))
        if key not in self.texture_cache:
            paths = []
            for tree in (self.mod, self.game):
                if tree:
                    paths = [(tree, path) for path in tree.textures.get(key, ())]
                if paths:
                    break
            self.texture_cache[key] = self.select_records(
                key,
                paths,
                "missing" if self.game else "unavailable",
            )
        return {**self.texture_cache[key], "name": name}

    def asset_data(self, record):
        tree = self.mod if record["origin"] == "mod" else self.game
        return tree.data(record["path"])

    def materials(self, mesh, settings, issues):
        if mesh["status"] not in AVAILABLE:
            issues.append({"kind": "mesh_file", **mesh})
            return [], None, []
        identity = mesh["sha256"]
        if identity not in self.material_cache:
            try:
                data = self.asset_data(mesh)
                material = parse_mesh_materials(data)
                skinned, sockets = _mesh_metadata(data)
            except (ValueError, OSError, IndexError, struct.error) as exc:
                issues.append(
                    {
                        "kind": "mesh_format",
                        "name": mesh["path"],
                        "status": "unsupported",
                        "error": str(exc),
                    }
                )
                return [], None, []
            self.material_cache[identity] = material, skinned, sockets
        embedded, skinned, sockets = self.material_cache[identity]
        rendered = [m for m in embedded if m.shader.casefold() != "collision"]
        shaders = [m.shader for m in rendered]
        applicable = []
        for setting in settings:
            targets = _material_targets(rendered, setting)
            if not targets:
                issues.append(
                    {
                        "kind": "meshsettings",
                        "status": "unresolved",
                        "name": setting["name"],
                        "index": setting["index"],
                        "definition": setting["definition"],
                    }
                )
                continue
            applicable.append(setting)
            if setting["shader"] is not None:
                for target in targets:
                    shaders[target] = setting["shader"]
        result = []
        for material, shader in zip(effective_materials(embedded, applicable), shaders):
            if shader.casefold() == "collision":
                continue
            slots = {
                slot: self.texture(name) for slot, name in material.textures.items()
            }
            for slot, record in slots.items():
                if record.get("mip_error"):
                    issues.append(
                        {
                            "kind": "texture_data",
                            "name": record["path"],
                            "status": "unsupported",
                            "error": record["mip_error"],
                        }
                    )
                if record["status"] not in AVAILABLE:
                    issues.append(
                        {
                            "kind": "texture",
                            "shape": material.shape,
                            "index": material.index,
                            "slot": slot,
                            **record,
                        }
                    )
            result.append(
                {
                    "shape": material.shape,
                    "index": material.index,
                    "shader": shader,
                    "textures": slots,
                }
            )
        return result, skinned, sockets

    def clip(self, clip_type, issues):
        definition = self.declaration("animation", clip_type, issues)
        if definition is None:
            return {"type": clip_type, "asset": None, "expected_frames": None}
        asset = self.file(_value(definition.node, "file"), definition)
        frames = None
        if asset["status"] not in AVAILABLE:
            issues.append({"kind": "clip_file", **asset})
        else:
            frames, error = self.clip_info(asset)
            if error:
                issues.append(
                    {
                        "kind": "clip_format",
                        "name": asset["path"],
                        "status": "unsupported",
                        "error": error,
                    }
                )
        return {
            "type": clip_type,
            "asset": asset,
            "definition": definition.location(),
            "expected_frames": frames,
        }

    def clip_info(self, asset):
        import pdx_mesh

        identity = asset["sha256"]
        if identity not in self.clip_cache:
            try:
                info = pdx_mesh.parse(self.asset_data(asset)).child("info")
                if info is None:
                    raise ValueError("missing clip info")
                frames = pdx_mesh.joint_index(info, "sa")
                if frames is None or frames < 1:
                    raise ValueError("invalid sample count")
                self.clip_cache[identity] = (frames, None)
            except (OSError, ValueError) as exc:
                self.clip_cache[identity] = (None, str(exc))
        return self.clip_cache[identity]

    def entity_report(self, entity):
        issues, variants, attachments, definitions, states = [], [], [], [], []
        pending = [(entity, (), [])]
        while pending:
            if len(states) + len(pending) > 512:
                issues.append(
                    {"kind": "attach", "name": entity, "status": "work_limit"}
                )
                break
            name, chain, propagated = pending.pop()
            if len(chain) >= MAX_ATTACHMENT_DEPTH or name.casefold() in {
                step["parent"].casefold() for step in chain
            }:
                issues.append(
                    {
                        "kind": "attach",
                        "name": name,
                        "status": "cycle_or_depth_limit",
                        "chain": list(chain),
                    }
                )
                continue
            declarations = self.chain(name, issues)
            if not declarations:
                continue
            definitions.extend(d.location() for d in declarations)
            fields = _effective_fields(declarations)
            state_rows = _state_rows(fields, issues)
            targets = [
                _field(fields, "default_state"),
                *(p["target_state"] for p in propagated),
                *(s["next_state"] for s in state_rows),
            ]
            known = {s["name"].casefold() for s in state_rows}
            for state in dict.fromkeys(targets):
                if state and state.casefold() not in known:
                    issues.append(
                        {
                            "kind": "state_target",
                            "entity": name,
                            "name": state,
                            "status": "unresolved",
                        }
                    )
            states.append(
                {
                    "entity": name,
                    "attachments": list(chain),
                    "default_state": _field(fields, "default_state"),
                    "states": state_rows,
                }
            )
            own_models = self.variants(
                name,
                chain,
                fields,
                state_rows,
                _entity_selectors(declarations, fields),
                issues,
            )
            if not own_models and not fields["attach"]:
                issues.append({"kind": "pdxmesh", "name": name, "status": "unresolved"})
            variants.extend(own_models)
            attached = _attachment_rows(
                name, chain, fields, state_rows, own_models, issues
            )
            attachments.extend(attached)
            pending.extend(
                (
                    row["entity"],
                    (
                        *chain,
                        {"parent": name, "name": row["name"], "socket": row["socket"]},
                    ),
                    row["propagated_states"],
                )
                for row in reversed(attached)
            )
        if not variants and not issues:
            issues.append({"kind": "pdxmesh", "name": entity, "status": "unresolved"})
        resolved_textures = {
            (record["origin"], record["path"]): record
            for variant in variants
            for material in variant["materials"]
            for record in material["textures"].values()
            if record["status"] in AVAILABLE
        }
        motion = "assigned" if any(v["clips"] for v in variants) else "not_applicable"
        if motion == "not_applicable" and (
            not variants or any(v["skinned"] is not False for v in variants)
        ):
            motion = "unknown"
        return {
            "schema": SCHEMA,
            "root": str(self.mod.root),
            "game_root": str(self.game.root) if self.game else None,
            "revision": self.mod.revision,
            "entity": entity,
            "definitions": definitions,
            "states": states,
            "variants": variants,
            "attachments": attachments,
            "issues": issues,
            "effective_texture_bytes": sum(
                r["size"] for r in resolved_textures.values()
            ),
            "effective_mip_bytes": sum(
                r.get("mip_bytes") or 0 for r in resolved_textures.values()
            ),
            "mip_bytes_unmeasured": [
                r["path"]
                for r in resolved_textures.values()
                if r.get("mip_bytes") is None
            ],
            "motion": motion,
            "complete": not issues and motion != "unknown",
        }

    def event_meshes(self, staged):
        """Yield effective state events on their owner's local mesh variants."""
        for kind, name in self.index:
            if kind != "entity":
                continue
            issues = []
            chain = self.chain(name, issues)
            if issues:
                continue
            fields = _effective_fields(chain)
            locators = entity_locators(fields)
            events = {}
            for source, state in fields["state"]:
                for event in _assignments(state, "event"):
                    for node in _assignments(event, "node"):
                        socket = _scalar(node)
                        # A root reference alone does not prove an exported locator is required.
                        if socket and socket != "root" and socket not in locators:
                            events.setdefault(
                                (source.path, source.name, socket), node.line
                            )
            if not events:
                continue
            selectors = _entity_selectors(chain, fields)
            sources = list(self.variant_sources(name, selectors, issues))
            changed = (
                not staged
                or any(d.path in staged for d in chain)
                or any(d and d.path in staged for _, _, d, *_ in sources)
            )
            for selection, _, definition, path, _, _ in sources:
                key = _file_context(path, definition or selection.definition).casefold()
                paths = self.mod.paths.get(key, ())
                if len(paths) == 1 and (changed or paths[0] in staged):
                    yield chain[-1].name, events, paths[0]

    def variant_sources(self, entity, selectors, issues):
        """Resolve files and overrides without loading textures or animation clips."""
        pending = [(x, (), None, []) for x in reversed(list(selectors))]
        count = 0
        while pending:
            if count + len(pending) > 512:
                issues.append(
                    {"kind": "lod_or_variant", "name": entity, "status": "work_limit"}
                )
                break
            selection, visited, base, inherited = pending.pop()
            selector = selection.record()
            name, path = selector["name"], selector["file"]
            if name and name.casefold().endswith(".mesh") and not path:
                path, name = name, None
            if not name and not path and selector["kind"] == "primary":
                continue
            definition = self.declaration("pdxmesh", name, issues) if name else None
            if name and definition is None:
                continue
            if name and (
                name.casefold() in visited or len(visited) >= MAX_ATTACHMENT_DEPTH
            ):
                issues.append(
                    {"kind": "lod_or_variant", "name": name, "status": "cycle"}
                )
                continue
            if definition:
                path = _value(definition.node, "file")
            if not path:
                issues.append(
                    {
                        "kind": selector["kind"],
                        "name": name,
                        "status": "unresolved",
                        "definition": selector["definition"],
                    }
                )
                continue
            style = definition or base
            nodes = _assignments(style.node) if style else []
            overrides = (
                inherited
                + [
                    (selection.definition, n)
                    for n in _assignments(selection.node, "meshsettings")
                ]
                if selection.node
                else inherited
            )
            count += 1
            yield selection, selector, definition, path, style, overrides
            if definition:
                pending.extend(
                    (child, (*visited, name.casefold()), style, overrides)
                    for child in reversed(list(_selectors(definition, nodes)))
                )

    def variants(self, entity, chain, fields, states, selectors, issues):
        variants = []
        for (
            selection,
            selector,
            definition,
            path,
            style,
            overrides,
        ) in self.variant_sources(entity, selectors, issues):
            mesh = self.file(path, definition or selection.definition)
            nodes = _assignments(style.node) if style else []
            entries = [(style, n) for n in nodes if n.key.casefold() == "meshsettings"]
            settings = list(_settings(entries + fields["meshsettings"] + overrides))
            materials, skinned, sockets = self.materials(mesh, settings, issues)
            selector_clips = (
                _assignments(selection.node, "animation") if selection.node else []
            )
            clips = self.variant_clips(nodes, fields, selector_clips, states, issues)
            if skinned and not clips:
                issues.append(
                    {
                        "kind": "assigned_animation",
                        "name": selector["name"] or selector["file"],
                        "status": "unknown",
                        "reason": "no assigned clip found for skinned mesh",
                    }
                )
            entity_scale = _field(fields, "scale") or "1"
            mesh_scale = (
                (_value(selection.node, "scale") if selection.node else None)
                or (_value(style.node, "scale") if style else None)
                or "1"
            )
            variants.append(
                {
                    "entity": entity,
                    "attachment_chain": list(chain),
                    "selector": selector,
                    "definition": definition.location() if definition else None,
                    "mesh": mesh,
                    "materials": materials,
                    "clips": clips,
                    "skinned": skinned,
                    "sockets": sockets,
                    "entity_scale": entity_scale,
                    "mesh_scale": mesh_scale,
                    "meshsettings": settings,
                }
            )
        return variants

    def variant_clips(self, nodes, fields, selector_clips, states, issues):
        animation = [n for n in nodes if n.key.casefold() == "animation"]
        types = _animation_types(animation)
        types.update(_animation_types(n for _, n in fields["animation"]))
        types.update(_animation_types(selector_clips))
        assigned = defaultdict(list)
        for state in states:
            for slot in state["animations"]:
                assigned[slot.casefold()].append(state["name"])
        if not states:
            assigned.update({slot: [] for slot in types})
        result = []
        for slot, state_names in assigned.items():
            matches = sorted(types.get(slot, ()))
            if len(matches) != 1:
                issues.append(
                    {
                        "kind": "animation_id",
                        "name": slot,
                        "status": "ambiguous" if matches else "unresolved",
                        "candidates": matches,
                        "states": state_names,
                    }
                )
                result.append(
                    {
                        "id": slot,
                        "states": state_names,
                        "asset": None,
                        "expected_frames": None,
                    }
                )
                continue
            result.append(
                {"id": slot, "states": state_names, **self.clip(matches[0], issues)}
            )
        return result


def _animation_types(nodes):
    result = defaultdict(dict)
    for node in nodes:
        slot, clip_type = _value(node, "id"), _value(node, "type")
        if slot and clip_type:
            result[slot.casefold()][clip_type.casefold()] = clip_type
    return {slot: sorted(types.values()) for slot, types in result.items()}


def _state_rows(fields, issues):
    rows = []
    by_name = defaultdict(list)
    for definition, node in fields["state"] + fields["state_alias"]:
        name = _value(node, "name")
        if not name:
            issues.append(
                {
                    "kind": "state",
                    "status": "unresolved",
                    "definition": definition.location(node),
                }
            )
            continue
        alias = _value(node, "alias") or _value(node, "target")
        if not alias and node.key.casefold() == "state_alias":
            alias = _value(node, "state")
        row = {
            "name": name,
            "alias": alias,
            "next_state": _value(node, "next_state"),
            "definition": definition.location(node),
            "animations": [
                v for n in _assignments(node, "animation") if (v := _scalar(n))
            ],
            "propagate": [
                dict(_named_block(n)) for n in _assignments(node, "propagate_state")
            ],
            "events": [_structure(n) for n in _assignments(node, "event")],
        }
        rows.append(row)
        by_name[name.casefold()].append(row)
    for row in rows:
        if row["alias"]:
            row["animations"] = _state_animations(row, by_name, issues)
    return rows


def _state_animations(start, by_name, issues):
    pending = [(start, ())]
    result = []
    while pending:
        row, seen = pending.pop()
        result.extend(row["animations"])
        alias = row["alias"]
        if alias:
            key = alias.casefold()
            if key in seen or len(seen) >= MAX_ATTACHMENT_DEPTH or key not in by_name:
                issues.append(
                    {
                        "kind": "state_alias",
                        "name": alias,
                        "status": (
                            "cycle_or_depth_limit" if key in by_name else "unresolved"
                        ),
                        "state": row["name"],
                        "definition": row["definition"],
                    }
                )
            else:
                pending.extend(
                    (other, (*seen, key)) for other in reversed(by_name[key])
                )
    return list(dict.fromkeys(result))


def entity_locators(fields):
    return {
        name
        for key in ("locator", "node")
        for _, node in fields[key]
        if (name := _value(node, "name"))
    }


def _attachment_rows(entity, chain, fields, states, variants, issues):
    rows = []
    locators = entity_locators(fields)
    for definition, node in fields["attach"]:
        sockets = set()
        for entry in _assignments(node):
            socket, target = entry.key.strip('"'), _scalar(entry)
            if socket.casefold() in sockets or not target:
                issues.append(
                    {
                        "kind": "attach",
                        "name": socket,
                        "status": "ambiguous" if target else "unresolved",
                        "definition": definition.location(entry),
                    }
                )
            sockets.add(socket.casefold())
            if not target:
                continue
            if socket.casefold() == "name":
                continue
            label = _value(node, "name") or socket
            socket_status = [
                {
                    "path": variant["mesh"]["path"],
                    "status": (
                        "unknown"
                        if variant["skinned"] is None
                        else (
                            "resolved"
                            if socket in set(variant["sockets"]) | locators
                            else "unresolved"
                        )
                    ),
                }
                for variant in variants
            ]
            if (
                any(row["status"] != "resolved" for row in socket_status)
                or not socket_status
            ):
                issues.append(
                    {
                        "kind": "attachment_socket",
                        "name": socket,
                        "status": "unresolved",
                        "definition": definition.location(node),
                        "meshes": socket_status,
                    }
                )
            propagated = [
                {"parent_state": state["name"], "target_state": target_state}
                for state in states
                for block in state["propagate"]
                for name, target_state in block.items()
                if name.casefold() == label.casefold()
            ]
            rows.append(
                {
                    "parent": entity,
                    "chain": list(chain),
                    "name": label,
                    "socket": socket,
                    "entity": target,
                    "socket_status": socket_status,
                    "definition": definition.location(node),
                    "propagated_states": propagated,
                    "visibility": "native_undetermined",
                }
            )
    return rows


def _definition_key(definition):
    return f"{definition.path}#{definition.kind}:{definition.name.casefold()}"


def _stamp_materials(target, materials, issues):
    for material in materials:
        for slot in material["textures"].values():
            paths = slot.get("candidates") or ([slot] if slot["path"] else [])
            for record in paths:
                target[record["path"]] = record["sha256"]
            if not paths:
                target[f"texture:{slot['name']}"] = slot["status"]
    for issue in issues:
        if issue["kind"] in {"mesh_format", "mesh_file"}:
            target[f"mesh:{issue['name']}"] = issue["status"]


def _binding_edges(index):
    """Reverse index from file to model and from definition to consumers."""
    reverse = defaultdict(set)
    for (kind, name), entries in index.items():
        if kind not in {"entity", "pdxmesh"}:
            continue
        holder = kind, name
        for entry in entries:
            clones = _value(entry.node, "clone")
            if kind == "entity" and clones:
                reverse["entity", clones.casefold()].add(holder)
            selectors = [
                x.record() for x in _selectors(entry, _assignments(entry.node))
            ]
            selectors.append(
                {
                    "file": _value(entry.node, "file"),
                    "name": _value(entry.node, "pdxmesh"),
                }
            )
            for selector in selectors:
                path, ref = selector["file"], selector["name"]
                if not path and ref and ref.casefold().endswith(".mesh"):
                    path, ref = ref, None
                if path:
                    reverse["file", _file_context(path, entry).casefold()].add(holder)
                if ref:
                    reverse["pdxmesh", ref.casefold()].add(holder)
    return reverse


def _affected_definitions(reverse, root):
    seen, pending = set(), [root]
    while pending:
        for consumer in sorted(reverse.get(pending.pop(), ())):
            if consumer not in seen:
                seen.add(consumer)
                pending.append(consumer)
    return sorted(seen)


def _stamp_variants(path, target, variants):
    for v in variants:
        mesh = v["mesh"]
        matches = [r["path"] for r in mesh["candidates"]]
        matches.append(mesh["path"])
        if not any(name and _key(name) == _key(path) for name in matches):
            continue
        _stamp_materials(target, v["materials"], ())
        for clip in v["clips"]:
            location = clip.get("definition")
            if location:
                target[
                    f"{location['path']}#animation:{location['name'].casefold()}"
                ] = location["sha256"]
            asset = clip["asset"]
            if asset:
                candidates = asset["candidates"] or ([asset] if asset["path"] else [])
                for record in candidates:
                    target[record["path"]] = record["sha256"]
                if not candidates:
                    target[f"clip:{asset['name']}"] = asset["status"]


def _static_identity(resolver, report, path):
    """Permit proof sharing only for a single resolved, unanimated primary draw set."""
    name = report["entity"]
    if (
        not report["complete"]
        or report["attachments"]
        or report["motion"] != "not_applicable"
        or len(report["variants"]) != 1
        or len(report["definitions"]) != 1
    ):
        return None
    variant = report["variants"][0]
    if (
        variant["mesh"]["path"] != path
        or variant["selector"]["kind"] != "primary"
        or not variant["definition"]
    ):
        return None
    # Keep all declaration fields except the identity of this entity and its mesh.
    evidence = [variant["materials"], variant["mesh"]["sha256"]]
    for kind, key, ignored in (
        ("entity", name, {"name", "pdxmesh"}),
        ("pdxmesh", variant["definition"]["name"], {"name", "file"}),
    ):
        entries = resolver.index[kind, key.casefold()]
        if len(entries) != 1:
            return None
        evidence.append(
            [
                _structure(child)
                for child in entries[0].node.children
                if child.key.casefold() not in ignored
            ]
        )
    return _json_digest(evidence)


def dependency_fingerprints(repo_root, mesh_paths, *, mesh_sources=None):
    """Return per-mesh stamps for current binding declarations, textures and clips."""
    paths = sorted(set(map(str, mesh_paths)))
    if not paths:
        return {}
    resolver = BindingResolver(repo_root, mesh_sources=mesh_sources)
    reverse = _binding_edges(resolver.index)

    entity_report = lru_cache(maxsize=64)(resolver.entity_report)

    @lru_cache(maxsize=128)
    def bound(kind, name):
        entries = resolver.index[kind, name]
        if kind == "entity":
            report = entity_report(name)
            entries = resolver.chain(name, []) or entries
            # Include attachments and ambiguity, without invalidating unrelated sibling LOD files.
            related = {
                k: report[k] for k in ("attachments", "states", "definitions", "issues")
            }
            related["attached_models"] = [
                v for v in report["variants"] if v["attachment_chain"]
            ]
            variants = [v for v in report["variants"] if not v["attachment_chain"]]
        else:
            selectors = [Selector(entry, None, name) for entry in entries[:1]]
            related = []
            variants = resolver.variants(
                name, (), defaultdict(list), [], selectors, related
            )
        stamps = {}
        if related:
            stamps[f"{kind}:{name}"] = _json_digest(_binding_content(related))
            files = defaultdict(set)
            _binding_locations(related, files)
            for label, hashes in files.items():
                stamps[label] = _json_digest(sorted(hashes))
        return variants, entries, stamps

    result = {}
    for path in paths:
        issues = []
        mesh = resolver.file(path)
        materials, _, _ = resolver.materials(mesh, [], issues)
        target = {}
        _stamp_materials(target, materials, issues)
        affected = _affected_definitions(reverse, ("file", _key(path)))
        if not issues and [kind for kind, _ in affected] == ["entity", "pdxmesh"]:
            target["static_review_key"] = _static_identity(
                resolver, entity_report(affected[0][1]), path
            )
        for kind, name in affected:
            variants, entries, stamps = bound(kind, name)
            target.update(stamps)
            locations = defaultdict(set)
            for entry in entries:
                locations[_definition_key(entry)].add(entry.stamp)
            for label, stamps in locations.items():
                target[label] = _json_digest(sorted(stamps))
            _stamp_variants(path, target, variants)
        result[path] = target
    return result


def bindings_handler(args):
    try:
        resolver = BindingResolver(
            args.root, revision=args.tree, game_root=args.game_root
        )
        report = resolver.entity_report(args.entity)
        try:
            report["head"] = resolver.mod.revision or _exact_revision(args.root, "HEAD")
        except (ValueError, OSError, subprocess.TimeoutExpired):
            report["head"] = None
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(
            f"{args.entity} | {len(report['variants'])} mesh bindings | "
            f"{len(report['issues'])} unresolved dependencies | "
            f"{report['effective_texture_bytes']:,} bytes in resolved textures"
        )
        for variant in report["variants"]:
            print(
                f"  {variant['entity']}  {variant['mesh']['path'] or variant['mesh']['name']}"
            )
        for issue in report["issues"]:
            print(f"  {issue['kind']} {issue['status']}: {issue.get('name')}")
    return int(args.require_complete and not report["complete"])


def _samples(count, maximum):
    length = min(count, maximum)
    if length == 1:
        return [0]
    return [i * (count - 1) // (length - 1) for i in range(length)]


def _usable_path(manifest, record, scratch):
    data = read_asset(manifest, record)
    if manifest["revision"] and record["origin"] == "mod":
        snapshot = scratch / (record["sha256"] + Path(record["path"]).suffix)
        if not snapshot.exists():
            snapshot.write_bytes(data)
        return snapshot
    root = manifest["root" if record["origin"] == "mod" else "game_root"]
    return _local_asset(Path(root).resolve(), record["path"])


def _run_view(clip_path, mesh_paths, sample, view, box):
    import mesh_pose

    try:
        report = mesh_pose.review(mesh_paths, clip_path, sample, view, box)
        # Keep cached reports independent of aliases and the temporary Git snapshot.
        del report["clip"]
        for result in report["meshes"]:
            del result["path"]
    except (
        OSError,
        ImportError,
        ValueError,
        RuntimeError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
    ) as exc:
        return {"status": "unsupported", "error": str(exc)}
    return {"status": "sampled", "result": report}


def _coverage_clip(clip, variant, manifest, options):
    views, maximum, alternatives, box, scratch, cache = options
    asset, model = clip["asset"], variant["mesh"]
    expected = clip["expected_frames"]
    result = {
        "id": clip["id"],
        "type": clip.get("type"),
        "states": clip["states"],
        "asset": asset,
        "expected_frames": expected,
        "scheduled_frames": [],
        "sampled_frames": [],
        "views": views,
        "results": [],
    }
    if (
        not asset
        or asset["status"] not in AVAILABLE
        or not expected
        or model["status"] not in AVAILABLE
    ):
        return {**result, "status": "unavailable"}
    samples = _samples(expected, maximum)
    result["scheduled_frames"] = samples
    alternative_paths = (
        alternatives
        if not variant["attachment_chain"] and variant["selector"]["kind"] == "primary"
        else ()
    )
    try:
        mesh_paths = [_usable_path(manifest, model, scratch), *alternative_paths]
        clip_path = _usable_path(manifest, asset, scratch)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return {**result, "status": "stale_or_unavailable", "error": str(exc)}
    for sample in samples:
        for view in views:
            key = (
                model["sha256"],
                asset["sha256"],
                tuple(alternative_paths),
                sample,
                view,
            )
            if key not in cache and len(cache) < 256:
                cache[key] = _run_view(clip_path, mesh_paths, sample, view, box)
            row = cache.get(key, {"status": "work_limit"})
            result["results"].append({"sample": sample, "view": view, **row})
    result["sampled_frames"] = [
        sample
        for sample in samples
        if all(
            r["status"] == "sampled" for r in result["results"] if r["sample"] == sample
        )
    ]
    result["status"] = (
        "sampled" if len(result["sampled_frames"]) == len(samples) else "incomplete"
    )
    return result


def _binding_content(value):
    if isinstance(value, list):
        return [_binding_content(item) for item in value]
    if isinstance(value, dict):
        return {k: _binding_content(v) for k, v in value.items() if k != "line"}
    return value


def _binding_locations(value, records):
    if isinstance(value, list):
        for item in value:
            _binding_locations(item, records)
    elif isinstance(value, dict):
        if value.get("path") and value.get("sha256"):
            label = value["path"]
            if "line" in value:
                label += "#" + value["name"]
            if value.get("origin") == "game":
                label = "game:" + label
            records[label].add(value["sha256"])
        for item in value.values():
            _binding_locations(item, records)


def stale_bindings(manifest):
    resolver = BindingResolver(
        manifest["root"], revision=manifest["revision"], game_root=manifest["game_root"]
    )
    current = resolver.entity_report(manifest["entity"])
    previous = {key: manifest.get(key) for key in current}
    if _binding_content(previous) == _binding_content(current):
        return []
    before, after = defaultdict(set), defaultdict(set)
    _binding_locations(previous, before)
    _binding_locations(current, after)
    return sorted(k for k in before.keys() | after.keys() if before[k] != after[k]) or [
        "effective assignments or unresolved dependencies"
    ]


def coverage(manifest, views, max_samples=3, meshes=(), box=(0, 0, 1024, 1024)):
    """Screen a deterministic bounded subset of the actual assigned frames."""
    import mesh_pack

    selected = tuple(dict.fromkeys(views))
    if not selected or any(
        view not in {v[0] for v in mesh_pack.VIEWS} for view in selected
    ):
        raise ValueError(
            "views must be selected from " + ", ".join(v[0] for v in mesh_pack.VIEWS)
        )
    if not 1 <= max_samples <= 32:
        raise ValueError("--max-samples must be between 1 and 32")
    cache = {}
    rows = []
    if meshes and not any(
        v["clips"] and not v["attachment_chain"] and v["selector"]["kind"] == "primary"
        for v in manifest["variants"]
    ):
        raise ValueError("--compare needs a primary mesh with assigned clips")
    stale = stale_bindings(manifest)
    with TemporaryDirectory(prefix="md-bindings-") as directory:
        options = (
            selected,
            max_samples,
            tuple(Path(p) for p in meshes),
            list(box),
            Path(directory),
            cache,
        )
        for variant in ([] if stale else manifest["variants"]):
            clips = [
                _coverage_clip(c, variant, manifest, options) for c in variant["clips"]
            ]
            static = not clips and variant["skinned"] is False
            rows.append(
                {
                    "entity": variant["entity"],
                    "selector": variant["selector"],
                    "mesh": variant["mesh"],
                    "attachment_chain": variant["attachment_chain"],
                    "clips": clips,
                    "static": static,
                    "complete": static
                    or (bool(clips) and all(c["status"] == "sampled" for c in clips)),
                }
            )
    return {
        "schema": "md-mesh-coverage-v1",
        "entity": manifest["entity"],
        "revision": manifest["revision"],
        "motion": manifest["motion"],
        "variants": rows,
        "issues": manifest["issues"],
        "attachments": manifest["attachments"],
        "unique_sample_view_evaluations": len(cache),
        "complete": not stale
        and manifest["complete"]
        and all(v["complete"] for v in rows),
        "stale_inputs": stale,
        "comparison_meshes": [str(p) for p in meshes],
        "coverage_limit": "Samples of statically assigned clips on isolated meshes. "
        "Native visibility, attachment composition, scale, LOD selection and blended transitions are unverified.",
    }


def coverage_handler(args):
    try:
        manifest = read_manifest(args.bindings)
        views = args.view or ("front",)
        if isinstance(views, str):
            views = (views,)
        report = coverage(
            manifest,
            views,
            getattr(args, "max_samples", 3),
            getattr(args, "meshes", ()) or (),
            getattr(args, "crop", (0, 0, 1024, 1024)),
        )
    except (ValueError, OSError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(args.require_complete and not report["complete"])
