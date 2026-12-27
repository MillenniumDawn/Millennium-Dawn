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


def sources(repo, run, item):
    """Match the worktree and the working copy against immutable prepare hashes."""
    if not item.get("source_hashes"):
        raise ValueError("unversioned source: prepare a new run")
    if set(targets(item)) != set(item["source_hashes"]):
        raise ValueError("target list changed since prepare")
    for rel in targets(item):
        path = repo / rel
        if (
            not path.resolve().is_relative_to(repo.resolve())
            or path.is_symlink()
            or path.suffix.lower() != ".mesh"
        ):
            raise ValueError(f"not a regular target in this tree: {path}")
        if file_hash(path) != item["source_hashes"][rel]:
            raise ValueError(f"{rel} changed since prepare")
    if file_hash(run / "before" / item["rel"]) != item["source_hashes"][item["rel"]]:
        raise ValueError(f"source snapshot changed: {item['rel']}")


def capture(repo, run, items, renderer, index):
    """Resolve each live binding and hash each texture once per verification pass."""
    inputs = {}
    files = {}
    settings = _settings(renderer)
    paths = [p for item in items for p in targets(item)]
    if len(set(paths)) != len(paths):
        raise ValueError("duplicate review target")
    for item in items:
        sources(repo, run, item)
    dependencies = mesh_bindings.dependency_fingerprints(repo, paths)
    for item in items:
        rel = item["rel"]
        review = {
            "group": item.get("group", targets(item)),
            "sources": item["source_hashes"],
            "bindings": {path: dependencies[path] for path in targets(item)},
            "frame": item["frame"],
            "settings": settings,
            "budget": item["budget"],
            "limit": item.get("limit"),
        }
        for label, path in [
            ("before", run / "before" / rel),
            ("after", run / "after" / rel),
            *((p, repo / p) for p in targets(item)),
        ]:
            data = path.read_bytes()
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
