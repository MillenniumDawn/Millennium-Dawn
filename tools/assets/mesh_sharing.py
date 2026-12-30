"""Read-only sharing candidates and checkout byte accounting for explicit pairs."""

import json
import posixpath
import re
import struct
from collections import Counter, defaultdict
from pathlib import Path

import audit_models
import mesh_bindings
import mesh_pack
import mesh_snapshot
import pdx_mesh
from equipment_variant_context import script_nodes

ASSETS = {".dds", ".mesh"}
CONFIG = {".gfx", ".asset", ".gui", ".txt"}


def register(commands, root):
    step = commands.add_parser(
        "sharing", help="inventory duplicates or measure explicit sharing pairs"
    )
    step.add_argument(
        "paths", nargs="*", help="files or folders under gfx/ relative to --root"
    )
    step.add_argument("--root", type=Path, default=root)
    step.add_argument(
        "--pair", nargs=2, action="append", default=[], metavar=("SOURCE", "TARGET")
    )
    step.add_argument(
        "--after", type=Path, help="complete second checkout for measured savings"
    )
    step.set_defaults(handler=sharing)


def size(count):
    for scale, unit in ((1024**3, "GiB"), (1024**2, "MiB"), (1024, "KiB")):
        if abs(count) >= scale:
            return f"{count / scale:,.2f} {unit}"
    return f"{count:,} B"


def validate_layout(root, data):
    """Check typed fields before geometry checks use them as arrays or indices."""
    if pdx_mesh.write(root) != data:
        raise pdx_mesh.MeshParseError("mesh does not round-trip byte for byte")
    for node in pdx_mesh.walk(root):
        if node.name == "mesh":
            if not {"p", "tri"} <= node.props.keys():
                raise pdx_mesh.MeshParseError(
                    "missing mesh positions or triangle indices"
                )
            expected = dict.fromkeys(pdx_mesh.VERTEX_ATTRS, "f") | {"tri": "i"}
        elif node.name == "skin":
            expected = {"ix": "i", "w": "f"}
        elif node.name == "material":
            expected = dict.fromkeys(("shader", "diff", "n", "spec"), "s")
        else:
            continue
        for key in sorted(expected.keys() & node.props.keys()):
            kind, values = node.props[key]
            if kind != expected[key] or (kind == "s" and len(values) != 1):
                raise pdx_mesh.MeshParseError(f"invalid {node.name}.{key} property")
    if not audit_models.rendered_triangles(root):
        raise pdx_mesh.MeshParseError("expected rendered triangles")


def _mesh_key(data):
    root = pdx_mesh.parse(data)
    validate_layout(root, data)
    if audit_models.unsafe_geometry(audit_models.mesh_findings(root)):
        raise ValueError("unsafe geometry")
    diffuse = []
    for number, part in mesh_pack.rendered_parts(root):
        material = part.mesh.child("material")
        if material is None or "diff" not in material.props:
            continue
        _, names = material.props["diff"]
        name = names[0].removesuffix(b"\0")
        if b"\0" in name or not name.lower().endswith(b".dds"):
            raise ValueError("invalid diffuse DDS name")
        diffuse.append(
            {"draw": number, "shape": part.shape.name, "name": name.decode("latin-1")}
        )
        # Preserve the string terminator, property layout and all other bytes.
        material.props["diff"] = ("s", [names[0][len(name) :]])
    return mesh_snapshot.digest(pdx_mesh.write(root)), diffuse


def _asset(tree, path):
    data = tree.data(path)
    record = tree.record(path, data)
    if record["status"] != "resolved" or record.get("mip_error"):
        raise ValueError(f"{path}: {record.get('mip_error', record['status'])}")
    if path.lower().endswith(".mesh"):
        try:
            record["match_sha256"], record["diffuse"] = _mesh_key(data)
        except ValueError as exc:
            raise ValueError(f"{path}: {exc}") from exc
    else:
        record["match_sha256"] = record["sha256"]
    record["display_size"] = size(len(data))
    return record


def _inputs(tree, args):
    paths = {
        p
        for key, files in tree.paths.items()
        if Path(key).suffix in ASSETS
        for p in files
    }
    selected = set()
    for item in args.paths:
        prefix = item.rstrip("/") + "/"
        found = {path for path in paths if path == item or path.startswith(prefix)}
        if not found:
            raise ValueError(f"no DDS or mesh files at {item}")
        selected.update(found)
    sources = [source for source, _ in args.pair]
    targets = {target for _, target in args.pair}
    if len(set(sources)) != len(sources) or set(sources) & targets:
        raise ValueError("sources must be unique and cannot be retained targets")
    for path in [*sources, *sorted(targets)]:
        if path not in paths:
            raise ValueError(f"missing input: {path}")
        selected.add(path)
    if not selected or (args.after and not sources):
        raise ValueError("specify input paths or --pair (required with --after)")
    return {path: _asset(tree, path) for path in sorted(selected)}


def _raise(error):
    raise error


def _reference_path(path, literal):
    value = literal.replace("\\", "/")
    if value.lstrip("/").casefold().startswith("gfx/"):
        return posixpath.normpath(value.lstrip("/"))
    return posixpath.normpath(posixpath.join(posixpath.dirname(path), value))


def _owner_label(node, selectors, path, pairs):
    key = node.key.casefold()
    selector = key in {"lod", "variant"} or re.fullmatch(r"lod_?\d+", key)
    fields = {"name", "index"}
    if selector:
        fields.update(("distance", "weight", "file", "mesh", "pdxmesh"))
    label = (key,)
    for child in node.children:
        field = child.key.casefold()
        if field not in fields or not child.value:
            continue
        value = child.value.strip('"')
        # A selector keeps its identity when its own mesh is explicitly paired.
        if field in {"file", "mesh", "pdxmesh"} and value.casefold().endswith(".mesh"):
            resolved = _reference_path(path, value)
            value = pairs.get(resolved, resolved)
        label += ((field, value),)
    if selector:
        selectors[label] += 1
        label += (("occurrence", selectors[label]),)
    return label


def _config_refs(nodes, path, references, pairs, owner=()):
    selectors = Counter()
    for node in nodes:
        key = node.key.casefold()
        if node.value is None:
            label = _owner_label(node, selectors, path, pairs)
            _config_refs(node.children, path, references, pairs, (*owner, label))
            continue
        literal = node.value.strip('"').replace("\\", "/")
        name = posixpath.basename(literal).casefold()
        if name in references:
            references[name].append(
                {
                    "path": path,
                    "line": node.line,
                    "owner": owner,
                    "slot": key,
                    "literal": literal,
                }
            )


def _scan(root, names, pairs):
    """Conservative basename references, even outside the selected model folders."""
    sizes = {}
    references = {name: [] for name in names}
    matches = defaultdict(list)
    scan_meshes = any(n.endswith(".dds") for n in names)
    for folder in ("gfx", "interface"):
        if folder == "interface" and not (root / folder).exists():
            continue
        if (root / folder).is_symlink():
            raise ValueError(f"unexpected symlink: {folder}")
        for directory, subdirs, files in (root / folder).walk(on_error=_raise):
            subdirs.sort()
            for filename in sorted(files):
                file = directory / filename
                if file.is_symlink() or not file.is_file():
                    raise ValueError(f"not a regular file: {file}")
                path = file.relative_to(root).as_posix()
                sizes[path] = file.stat().st_size
                suffix = file.suffix.casefold()
                name = filename.casefold()
                if name in names:
                    matches[name].append(path)
                if suffix in CONFIG:
                    text = file.read_text(encoding="utf-8-sig")
                    folded = text.casefold()
                    if any(name in folded for name in names):
                        _config_refs(script_nodes(text), path, references, pairs)
                elif suffix == ".mesh" and scan_meshes:
                    try:
                        materials = mesh_bindings.parse_mesh_materials(
                            file.read_bytes()
                        )
                    except (IndexError, struct.error, ValueError) as exc:
                        raise ValueError(
                            f"{path}: cannot inspect materials: {exc}"
                        ) from exc
                    for material in materials:
                        for slot, value in material.textures.items():
                            key = value.replace("\\", "/").split("/")[-1].casefold()
                            if key in names:
                                references[key].append(
                                    {
                                        "path": path,
                                        "shape": material.shape,
                                        "index": material.index,
                                        "slot": slot,
                                        "literal": value,
                                    }
                                )
    return sizes, {
        n: {"files": matches[n], "references": references[n]} for n in sorted(names)
    }


def _consumers(row, path, holds, removed=()):
    identities = Counter()
    for ref in row["references"]:
        if ref["path"] in removed:
            continue
        literal = ref["literal"].replace("\\", "/")
        if "/" in literal or path.casefold().endswith(".mesh"):
            if _reference_path(ref["path"], literal) != path:
                holds.append(f"unresolved path in {ref['path']}: {ref['literal']}")
        identities[
            (
                ref["path"],
                ref.get("owner"),
                ref.get("shape"),
                ref.get("index"),
                ref["slot"],
            )
        ] += 1
    return identities


def _measure(args, records, report):
    pairs = dict(sorted(args.pair))
    paths = sorted(set(pairs) | set(pairs.values()))
    names = {Path(path).name.casefold() for path in paths}
    for source, target in pairs.items():
        if records[source]["match_sha256"] != records[target]["match_sha256"]:
            raise ValueError(f"not sharing candidates: {source} and {target}")
    before, consumers = _scan(args.root, names, pairs)
    holds = report["holds"]
    report["pairs"] = pairs
    report["consumers_before"] = consumers
    report["assets"] = {path: records[path] for path in paths}
    expected = defaultdict(Counter)
    for path in paths:
        target = pairs.get(path, path)
        expected[target].update(
            _consumers(consumers[Path(path).name.casefold()], path, holds, pairs)
        )
        if records[path]["sha256"] != records[target]["sha256"]:
            holds.append(f"verify effective diffuse overrides for every draw: {path}")
    for source in pairs:
        if not consumers[Path(source).name.casefold()]["references"]:
            holds.append(f"no source reference found: {source}")
    for path in paths:
        if consumers[Path(path).name.casefold()]["files"] != [path]:
            holds.append(f"ambiguous filename: {path}")
    gross = sum(before[path] for path in pairs)
    report["gross_bytes"] = gross
    report["gross"] = size(gross)
    if not args.after:
        return

    after, current = _scan(args.after, names, pairs)
    report["consumers_after"] = current
    for source in pairs:
        removed = current[Path(source).name.casefold()]
        if removed["files"] or removed["references"]:
            holds.append(f"source or reference remains: {source}")
    for target in sorted(set(pairs.values())):
        retained = current[Path(target).name.casefold()]
        if (
            retained["files"] != [target]
            or mesh_snapshot.file_hash(args.after / target) != records[target]["sha256"]
        ):
            holds.append(f"missing, ambiguous or modified target: {target}")
        if not retained["references"]:
            holds.append(f"no target reference found: {target}")
        if expected[target] - _consumers(retained, target, holds):
            holds.append(f"consumer references lost: {target}")
    changes = {
        p: after.get(p, 0) - before.get(p, 0)
        for p in sorted(before.keys() | after.keys())
        if before.get(p) != after.get(p)
    }
    owners = {
        ref["path"]
        for scan in (consumers, current)
        for row in scan.values()
        for ref in row["references"]
    }
    for path in sorted(changes.keys() - pairs.keys() - owners):
        holds.append(f"unexplained size change: {path}")
    config = sum(
        delta for p, delta in changes.items() if Path(p).suffix.casefold() in CONFIG
    )
    net = -sum(changes.values())
    report.update(
        size_changes=changes,
        before_bytes=sum(before.values()),
        after_bytes=sum(after.values()),
        before=size(sum(before.values())),
        after=size(sum(after.values())),
        config_delta_bytes=config,
        config_delta=size(config),
        net_bytes=net,
        net=size(net),
    )
    if net <= 0:
        holds.append("no net reduction")


def sharing(args):
    records = _inputs(mesh_bindings.AssetTree(args.root), args)
    groups = defaultdict(list)
    for path, record in records.items():
        groups[(Path(path).suffix.lower(), record["match_sha256"])].append(record)
    report = {
        "inspected": len(records),
        "candidates": [items for _, items in sorted(groups.items()) if len(items) > 1],
        "holds": [],
        "review": "Manual binding, render and in-game review required. No files changed.",
    }
    if args.pair:
        _measure(args, records, report)
    print(json.dumps(report, indent=2, allow_nan=False))
    return int(bool(report["holds"]))
