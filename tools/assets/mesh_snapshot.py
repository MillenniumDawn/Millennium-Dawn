"""Content provenance for the exact inputs to a model review."""

import hashlib
import json
from pathlib import Path

import mesh_bindings
import mesh_pack
import mesh_review
import pdx_mesh


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _settings(renderer):
    script = Path(__file__).with_name("blender_pdx.py")
    return {
        "renderer": str(renderer),
        "binary": file_hash(Path(renderer)) if Path(renderer).is_file() else None,
        "script": file_hash(script),
        "views": list(map(list, mesh_pack.VIEWS)),
        "size": mesh_review.CLOSEUP,
    }


def targets(item):
    return [item["rel"], *item["copies"]]


def source_hashes(item):
    prepared = item.get("source_hashes")
    if not prepared:
        raise ValueError("unversioned source: prepare a new run")
    if set(targets(item)) != set(prepared):
        raise ValueError("target list changed since prepare")
    return prepared


def target_hash(repo, rel):
    path = repo / rel
    resolved = path.resolve()
    if (
        not resolved.is_relative_to(repo.resolve())
        or resolved != path.absolute()
        or path.is_symlink()
        or not path.is_file()
        or path.suffix.lower() != ".mesh"
    ):
        raise ValueError(f"not a regular target in this tree: {path}")
    return file_hash(path)


def sources(repo, run, item, expected_outputs=None):
    """Verify immutable originals and allow exact reviewed destinations on apply."""
    prepared = source_hashes(item)
    observed = {}
    for rel in targets(item):
        current = target_hash(repo, rel)
        output = expected_outputs.get(rel) if expected_outputs is not None else None
        if expected_outputs is not None and item.get("status") == "applied":
            if current != output:
                raise ValueError(f"{rel} differs from its applied bytes")
        elif current not in (prepared[rel], output):
            raise ValueError(f"{rel} changed since prepare")
        observed[rel] = current
    if file_hash(run / "before" / item["rel"]) != prepared[item["rel"]]:
        raise ValueError(f"source snapshot changed: {item['rel']}")
    return observed


def _binding_stamps(repo, items, paths, originals):
    # Restore only this group's originals. Other groups remain live dependencies.
    recovered = {
        tuple(item.get("group", targets(item)))
        for item in items
        if any(path in originals for path in targets(item))
    }
    stamps = {}
    for group in sorted(recovered):
        mesh_sources = {path: originals[path] for path in group if path in originals}
        stamps.update(
            mesh_bindings.dependency_fingerprints(
                repo, group, mesh_sources=mesh_sources
            )
        )
    stamps.update(
        mesh_bindings.dependency_fingerprints(repo, set(paths) - stamps.keys())
    )
    return stamps


def _identity(item):
    return {
        "group": item.get("group", targets(item)),
        "sources": item["source_hashes"],
        "frame": item["frame"],
        "budget": item["budget"],
        "limit": item.get("limit"),
    }


def applied_inputs(item, metrics):
    """A completed destination needs its own recorded review even on a no-op."""
    snapshot = metrics.get("inputs")
    rel = item["rel"]
    prepared = item["source_hashes"][rel]
    if (
        not isinstance(snapshot, dict)
        or any(
            not isinstance(snapshot.get(key), dict)
            for key in ("bindings", "settings", "before", "after", rel)
        )
        or any(snapshot.get(key) != value for key, value in _identity(item).items())
        or set(snapshot["bindings"]) != {rel}
        or not isinstance(snapshot["bindings"][rel], dict)
        or not {"renderer", "script", "binary", "size", "views"}
        <= snapshot["settings"].keys()
        or snapshot["before"].get("mesh") != prepared
        or snapshot[rel].get("mesh") != prepared
    ):
        raise ValueError(f"{rel}: missing or mismatched applied review provenance")
    return snapshot


def capture(repo, run, items, renderer, index, *, verified_hashes=None):
    """Resolve each live binding and hash each texture once per verification pass."""
    inputs = {}
    files = {}
    settings = _settings(renderer)
    paths = [p for item in items for p in targets(item)]
    if len(set(paths)) != len(paths):
        raise ValueError("duplicate review target")
    originals = {}
    for item in items:
        if verified_hashes is None:
            sources(repo, run, item)
            continue
        for path, source in item["source_hashes"].items():
            if verified_hashes[path] != source:
                data = (run / "before" / path).read_bytes()
                if digest(data) != source:
                    raise ValueError(f"source snapshot changed: {path}")
                originals[path] = data
    dependencies = _binding_stamps(repo, items, paths, originals)
    for item in items:
        rel = item["rel"]
        review = {
            **_identity(item),
            "bindings": {path: dependencies[path] for path in targets(item)},
            "settings": settings,
        }
        for label, path in [
            ("before", run / "before" / rel),
            ("after", run / "after" / rel),
            *((p, repo / p) for p in targets(item)),
        ]:
            data = originals[label] if label in originals else path.read_bytes()
            textures = {}
            for name in mesh_review.texture_names(pdx_mesh.parse(data)):
                tex = mesh_review.texture_path(path.parent, name, {})
                if tex is None:
                    tex = mesh_review.texture_path((repo / rel).parent, name, index)
                if tex is not None and tex not in files:
                    files[tex] = file_hash(tex)
                textures[name] = [str(tex), files[tex]] if tex else None
            review[label] = {"mesh": digest(data), "textures": textures}
        inputs[item["id"]] = review
    return inputs


def changed(expected, current):
    """Return keys identifying stale inputs without printing long hashes."""
    if isinstance(current, dict) and isinstance(expected, dict):
        return [
            f"{key}/{suffix}".rstrip("/")
            for key in sorted(set(expected) | set(current))
            for suffix in changed(expected.get(key), current.get(key))
        ]
    return [] if expected == current else [""]


def original_key(snapshot):
    """A new candidate alone never invalidates the reference views."""
    return digest(
        json.dumps(
            {k: v for k, v in snapshot.items() if k != "after"}, sort_keys=True
        ).encode()
    )


def equivalent(primary, other):
    """Require both static binding proof and identical render inputs, including the rig."""
    left, right = (
        next(iter(s["bindings"].values())).get("static_review_key")
        for s in (primary, other)
    )
    return bool(
        left
        and left == right
        and all(
            primary[k] == other[k]
            for k in ("before", "after", "settings", "frame", "limit", "budget")
        )
    )
