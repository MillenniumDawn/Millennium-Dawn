#!/usr/bin/env python3
"""Disk-backed cache for expensive validator computations.

`per_file_cached` keys each entry on `(filename, mtime_ns, size)` so a re-run
only re-scans files that changed. `per_file_cached_by_content` keys on a content
hash instead (survives git checkouts that reset mtimes). `aggregate_cached`
invalidates a single merged result when any contributing file's stat changes.
Files under the checkout are keyed relative to `mod_path` so a copied cache can
hit at another root. Each stored payload records that root and rehomes embedded
paths on restore. Paths outside the checkout (a live vanilla install) stay
absolute and do not reuse across installations.

Storage is a single SQLite database at `.validation_cache/v<N>/cache.db`
(gitignored). One row per `(namespace, key)`; re-writing an entry overwrites the
prior row in place, so the on-disk file count stays at one regardless of how many
entries exist (the old layout wrote one pickle per entry — 100k+ files). WAL mode
lets the many pool workers, spread across many validator processes, read
concurrently and write under a short serialized lock.

Bypass: set ``MD_NO_CACHE=1`` in the environment or pass ``--no-cache`` to any
validator (which sets the env var automatically). Both skip every lookup and
every write.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import sys
import threading
import time
from decimal import Decimal, InvalidOperation
from itertools import chain
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from shared_utils import VALIDATION_CONFIG_PATH, list_files, write_text_under

# Bump to invalidate every entry after a schema change. v5 replaced the
# one-pickle-per-entry layout with a single SQLite db; prune_old_versions drops
# the orphaned v4 tree (100k+ files) on the next suite run. v6 invalidated the
# scripted_params token cache after the 3-tuple → 4-tuple token format change
# (the cache keys on file content, not validator source, so a format change in
# the token shape requires a version bump to avoid stale 3-tuple entries).
# v9 stores checkout-relative keys and records the checkout root on each
# payload so embedded paths rehome when the cache is restored at another root.
# v10 is a rowid table: rows hold pickles up to megabytes, and a WITHOUT ROWID
# b-tree keeps whole rows in its interior pages, so concurrent inserts crawled.
# v11 uses data-only JSON. Never deserialize old pickle rows, even on a cache hit.
CACHE_VERSION = 11


# Cache entries include the owning validator and shared cache/parser code so a
# change to one validator does not invalidate every unrelated namespace.
_VALIDATOR_NAMESPACES = {
    "agency": "validate_agency_upgrades.py",
    "agency_upgrades": "validate_agency_upgrades.py",
    "ai_scan": "validate_ai.py",
    "building_guards_scan_v11": "validate_building_guards.py",
    "common_mistakes": "validate_common_mistakes.py",
    "country_graphical_cultures": "validate_countries.py",
    "cosmetic": "validate_cosmetic_tags.py",
    "decisions": "validate_decisions.py",
    "dlc_guards_scan": "validate_dlc_guards.py",
    "dynamic_modifier_guards_scan_v1": "validate_dynamic_modifier_guards.py",
    "entity_references": "validate_entity_references.py",
    "events": "validate_events.py",
    "focus_tree": "validate_focus_tree.py",
    "gfx_ref": "validate_gfx_references.py",
    "graphical_culture_registry": "validate_countries.py",
    "history_techs": "validate_history.py",
    "ideas": "validate_ideas.py",
    "influence_calls_scan_v2": "validate_influence_calls.py",
    "influence_self_target_scan_v1": "validate_influence_calls.py",
    "loc": "validate_localisation.py",
    "math_expr": "validate_math_expressions.py",
    "modifiers": "validate_modifiers.py",
    "oob_units": "validate_oob_units.py",
    "on_actions": "validate_on_actions.py",
    "party_loc": "validate_party_loc.py",
    "scripted_gui": "validate_scripted_gui.py",
    "sgui": "validate_scripted_gui.py",
    "scripted_loc": "validate_scripted_localisation.py",
    "scripted_params": "validate_scripted_params.py",
    "set_variables": "validate_set_variables.py",
    "simplifications": "validate_simplifications.py",
    "sprite_index": "sprite_index.py",
    "style": "validate_style.py",
    "unused_scripted": "validate_unused_scripted.py",
    "unused_textures": "validate_unused_textures.py",
    "variables": "validate_variables.py",
}

_FINGERPRINT_CACHE: Dict[str, Tuple[Tuple[Tuple[str, int, int], ...], str]] = {}
_TOOLS_ROOT = Path(__file__).resolve().parent.parent
_CACHE_RECORD = f"md.cache.v{CACHE_VERSION}"

# Every first-party module an owner imports, transitively, beyond the shared
# files every fingerprint covers. A change to any of them must invalidate the
# owning namespace without making unrelated namespaces cold.
_CHECK_COMMON_MISTAKES = ("../cleanup_or.py", "../linting/check_common_mistakes.py")
_GFX = ("equipment_module_slots.py", "validate_gfx_references.py")
_SPRITES = (*_GFX, "image_size.py", "sprite_index.py")
_EQUIPMENT = ("equipment_module_slots.py", "equipment_variant_context.py")
_ID_CASE = ("id_case.py", "validate_localisation.py", "validate_party_loc.py")
_HELPER_DEPENDENCIES = {
    "ai_scan": ("guard_scan.py",),
    "building_guards_scan_v11": ("guard_scan.py",),
    "common_mistakes": (*_CHECK_COMMON_MISTAKES, "operation_rules.py"),
    "decisions": (
        *_CHECK_COMMON_MISTAKES,
        *_SPRITES,
        *_ID_CASE,
        "../linting/fix_loc_yaml.py",
        "script_references.py",
        "validate_events.py",
    ),
    "dlc_guards_scan": (*_CHECK_COMMON_MISTAKES, *_EQUIPMENT, "validate_history.py"),
    "dynamic_modifier_guards_scan_v1": ("guard_scan.py",),
    "entity_references": (
        *_CHECK_COMMON_MISTAKES,
        *_EQUIPMENT,
        "../assets/mesh_bindings.py",
        "validate_mesh_textures.py",
    ),
    "events": (*_CHECK_COMMON_MISTAKES, *_SPRITES),
    "focus_tree": (
        *_CHECK_COMMON_MISTAKES,
        *_SPRITES,
        "focus_geometry.py",
        "validate_events.py",
    ),
    "gfx_ref": ("equipment_module_slots.py",),
    "history_techs": (*_CHECK_COMMON_MISTAKES, *_EQUIPMENT),
    "ideas": (
        *_SPRITES,
        *_ID_CASE,
        "../linting/fix_loc_yaml.py",
        "equipment_stats.py",
        "script_references.py",
    ),
    "influence_calls_scan_v2": ("guard_scan.py",),
    "influence_self_target_scan_v1": ("guard_scan.py",),
    "loc": ("../linting/fix_loc_yaml.py", "script_references.py"),
    "math_expr": ("guard_scan.py",),
    "modifiers": ("equipment_module_slots.py",),
    "oob_units": (
        *_CHECK_COMMON_MISTAKES,
        *_EQUIPMENT,
        "validate_equipment_variants.py",
    ),
    "scripted_gui": ("script_references.py",),
    "scripted_loc": _GFX,
    "scripted_params": ("script_references.py", "validate_unused_scripted.py"),
    "set_variables": ("script_references.py",),
    "sgui": ("script_references.py",),
    "sprite_index": (*_GFX, "image_size.py"),
    "unused_textures": _GFX,
    "variables": (
        *_CHECK_COMMON_MISTAKES,
        *_SPRITES,
        "focus_geometry.py",
        "script_references.py",
        "validate_dynamic_tokens.py",
        "validate_events.py",
        "validate_focus_tree.py",
    ),
}


def _fingerprint_identity(path: Path) -> str:
    try:
        resolved = path.resolve()
    except OSError:
        return path.name
    try:
        return resolved.relative_to(_TOOLS_ROOT).as_posix()
    except ValueError:
        return path.name


def _source_key(mod_path: str, source_path: str) -> str:
    if not source_path:
        return source_path
    if not os.path.isabs(source_path):
        return source_path.replace("\\", "/")
    try:
        rel = os.path.relpath(source_path, mod_path)
    except ValueError:
        return os.path.normpath(source_path).replace("\\", "/")
    if rel == ".":
        return "."
    if rel.startswith(".."):
        return os.path.normpath(source_path).replace("\\", "/")
    return rel.replace("\\", "/")


def _rehome_str(value: str, old_root: str, new_root: str) -> str:
    old = os.path.normpath(old_root).replace("\\", "/")
    new = os.path.normpath(new_root).replace("\\", "/")
    current = value.replace("\\", "/")
    if current == old:
        if "/" in value and "\\" not in value:
            return new
        return os.path.normpath(new_root)
    prefix = old.rstrip("/") + "/"
    if not current.startswith(prefix):
        return value
    tail = current[len(prefix) :]
    rehoused = os.path.join(new_root, *tail.split("/"))
    if "/" in value and "\\" not in value:
        return rehoused.replace("\\", "/")
    return rehoused


def _rehome_mod_paths(
    obj: Any, old_root: str, new_root: str, _seen: Optional[set] = None
) -> Any:
    if obj is None or isinstance(obj, (int, float, bool, bytes, complex)):
        return obj
    if isinstance(obj, str):
        return _rehome_str(obj, old_root, new_root)
    if _seen is None:
        _seen = set()
    obj_id = id(obj)
    if obj_id in _seen:
        return obj
    _seen.add(obj_id)
    if isinstance(obj, dict):
        return {
            _rehome_mod_paths(key, old_root, new_root, _seen): _rehome_mod_paths(
                value, old_root, new_root, _seen
            )
            for key, value in obj.items()
        }
    if isinstance(obj, list):
        return [_rehome_mod_paths(item, old_root, new_root, _seen) for item in obj]
    if isinstance(obj, tuple):
        rebuilt = tuple(
            _rehome_mod_paths(item, old_root, new_root, _seen) for item in obj
        )
        if hasattr(obj, "_fields"):
            return type(obj)(*rebuilt)
        return rebuilt
    if isinstance(obj, set):
        return {_rehome_mod_paths(item, old_root, new_root, _seen) for item in obj}
    if isinstance(obj, frozenset):
        return frozenset(
            _rehome_mod_paths(item, old_root, new_root, _seen) for item in obj
        )
    return obj


_CONTAINERS = {cls.__name__: cls for cls in (list, tuple, set, frozenset)}
_SCALARS = frozenset((str, int, float, bool, type(None)))


def _encode(value: Any) -> Any:
    """Lead each container with its type so tuple keys and sets round-trip through JSON."""
    kind = type(value)
    if kind in _SCALARS:
        return value
    if kind is Decimal:
        return ["decimal", str(value)]
    items = value
    if kind is dict:
        items = chain.from_iterable(value.items())
    elif kind not in _CONTAINERS.values():
        raise TypeError("unsupported cache value")
    encoded = [kind.__name__]
    encoded += [item if type(item) in _SCALARS else _encode(item) for item in items]
    return encoded


def _decode(value: Any) -> Any:
    if type(value) in _SCALARS:
        return value
    if type(value) is not list:
        raise ValueError("invalid cache value")
    kind, *items = value
    # Most containers hold only scalars, so check them without a call per item.
    if not _SCALARS.issuperset(map(type, items)):
        items = [item if type(item) in _SCALARS else _decode(item) for item in items]
    if kind == "dict":
        pairs = iter(items)
        return dict(zip(pairs, pairs, strict=True))
    if kind == "decimal":
        if len(items) != 1 or not isinstance(items[0], str):
            raise ValueError("invalid cached decimal")
        return Decimal(items[0])
    if kind not in _CONTAINERS:
        raise ValueError("unknown cache container")
    return items if kind == "list" else _CONTAINERS[kind](items)


def _pack(mod_path: str, result: Any) -> bytes:
    record = [_CACHE_RECORD, mod_path, _encode(result)]
    return json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _unpack(mod_path: str, blob: bytes) -> Any:
    if not isinstance(blob, bytes):
        raise ValueError("expected cache bytes")
    stored = json.loads(blob.decode("utf-8"))
    if not (
        isinstance(stored, list)
        and len(stored) == 3
        and stored[0] == _CACHE_RECORD
        and isinstance(stored[1], str)
    ):
        raise ValueError("invalid cache record")
    old_root, payload = stored[1], _decode(stored[2])
    if old_root == mod_path:
        return payload
    return _rehome_mod_paths(payload, old_root, mod_path)


@functools.lru_cache(maxsize=None)
def _fingerprint_paths(namespace: str) -> tuple[Path, ...]:
    paths = [
        Path(__file__),
        Path(__file__).parent.parent / "shared_utils.py",
        Path(__file__).parent / "validator_common.py",
        Path(VALIDATION_CONFIG_PATH),
    ]
    prefix = namespace.split(".", 1)[0]
    owner = _VALIDATOR_NAMESPACES.get(prefix)
    if owner:
        paths.append(Path(__file__).parent / owner)
    else:
        paths.extend(
            map(Path, list_files(Path(__file__).parent, ("*.py",), recursive=False))
        )
    for dependency in _HELPER_DEPENDENCIES.get(prefix, ()):
        paths.append(Path(__file__).parent / dependency)
    return tuple(sorted(set(paths)))


def _validator_code_fingerprint(namespace: str = "") -> str:
    paths = _fingerprint_paths(namespace)
    signatures = []
    for path in paths:
        try:
            stat = path.stat()
            signatures.append((str(path), stat.st_mtime_ns, stat.st_size))
        except OSError:
            signatures.append((str(path), 0, 0))
    signature = tuple(signatures)
    cached = _FINGERPRINT_CACHE.get(namespace)
    if cached and cached[0] == signature:
        return cached[1]
    digest = hashlib.sha256()
    for path in paths:
        digest.update(_fingerprint_identity(path).encode("utf-8"))
        digest.update(b"\0")
        try:
            digest.update(path.read_bytes())
        except OSError:
            continue
    result = digest.hexdigest()
    _FINGERPRINT_CACHE[namespace] = (signature, result)
    return result


_CACHE_DIR_NAME = ".validation_cache"
# Records when the cache was created / last cleared (one unix timestamp), so the
# suite can auto-reset a cache that has been accumulating orphaned rows for a
# while. Lives at the cache root (version-independent), not inside a v<N> dir.
_CREATED_MARKER = "created"

# A SQLite connection cannot be shared across a fork, so each process (the main
# validator and every pool worker) opens its own on first use, keyed by pid. The
# lock guards the rare threaded caller — pool workers are separate processes.
_conns: Dict[Tuple[int, str], sqlite3.Connection] = {}
_conns_lock = threading.Lock()

_DB_ERRORS = (
    sqlite3.Error,
    OSError,
    ValueError,
    TypeError,
    RecursionError,
    InvalidOperation,
)


# Setting MD_NO_CACHE=1 in the environment bypasses every cache lookup and
# every cache write. Subprocesses launched from run_all inherit it.
def _cache_disabled() -> bool:
    return os.environ.get("MD_NO_CACHE") == "1"


def cache_root(mod_path: str) -> Path:
    return Path(mod_path) / _CACHE_DIR_NAME / f"v{CACHE_VERSION}"


def _db_path(mod_path: str) -> Path:
    return cache_root(mod_path) / "cache.db"


def _linked(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _unsafe_cache_file(path: Path) -> bool:
    try:
        info = path.stat(follow_symlinks=False)
    except FileNotFoundError:
        return False
    return not stat.S_ISREG(info.st_mode) or info.st_nlink != 1


def _connect(mod_path: str) -> Optional[sqlite3.Connection]:
    key = (os.getpid(), str(_db_path(mod_path)))
    conn = _conns.get(key)
    if conn is not None:
        return conn
    with _conns_lock:
        conn = _conns.get(key)
        if conn is not None:
            return conn
        try:
            db = _db_path(mod_path)
            if _linked(db.parent.parent) or _linked(db.parent):
                return None
            for suffix in ("", "-wal", "-shm", "-journal"):
                path = Path(f"{db}{suffix}")
                if _unsafe_cache_file(path):
                    return None
            db.parent.mkdir(parents=True, exist_ok=True)
            # isolation_level=None -> autocommit; busy_timeout makes concurrent
            # writers wait for the WAL write lock rather than erroring out.
            conn = sqlite3.connect(
                str(db), timeout=30.0, isolation_level=None, check_same_thread=False
            )
            conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 32 * 1024 * 1024)
            conn.execute("PRAGMA trusted_schema=OFF")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA busy_timeout=30000")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS entries ("
                " namespace TEXT NOT NULL,"
                " key TEXT NOT NULL,"
                " tag TEXT NOT NULL,"
                " value BLOB NOT NULL,"
                " PRIMARY KEY (namespace, key)"
                ")"
            )
        except (OSError, sqlite3.Error):
            if conn is not None:
                conn.close()
            return None
        _conns[key] = conn
        return conn


def _get(mod_path: str, namespace: str, key: str, tag: str) -> Tuple[bool, Any]:
    """Return (hit, result). hit is False on miss, stale tag, or any error."""
    conn = _connect(mod_path)
    if conn is None:
        return (False, None)
    try:
        with _conns_lock:
            row = conn.execute(
                "SELECT tag, value FROM entries WHERE namespace = ? AND key = ?",
                (namespace, key),
            ).fetchone()
        if row is not None and row[0] == tag:
            return (True, _unpack(mod_path, row[1]))
    except _DB_ERRORS:
        return (False, None)
    return (False, None)


def _put(mod_path: str, namespace: str, key: str, tag: str, result: Any) -> None:
    # Caching is opportunistic — never fail the validator over a cache write.
    conn = _connect(mod_path)
    if conn is None:
        return
    try:
        blob = _pack(mod_path, result)
        with _conns_lock:
            conn.execute(
                "INSERT OR REPLACE INTO entries (namespace, key, tag, value)"
                " VALUES (?, ?, ?, ?)",
                (namespace, key, tag, blob),
            )
    except _DB_ERRORS:
        pass


def _file_stat(path: str) -> Optional[Tuple[int, int]]:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def per_file_cached(
    mod_path: str,
    namespace: str,
    source_path: str,
    compute_fn: Callable[[], Any],
) -> Any:
    if _cache_disabled():
        return compute_fn()
    current_stat = _file_stat(source_path)
    if current_stat is None:
        return compute_fn()
    tag = f"s:{_validator_code_fingerprint(namespace)}:{current_stat[0]}:{current_stat[1]}"
    key = _source_key(mod_path, source_path)
    hit, result = _get(mod_path, namespace, key, tag)
    if hit:
        return result
    result = compute_fn()
    _put(mod_path, namespace, key, tag, result)
    return result


def per_file_cached_by_content(
    mod_path: str,
    namespace: str,
    source_path: str,
    content: str,
    compute_fn: Callable[[], Any],
) -> Any:
    """Like ``per_file_cached`` but keyed on a content hash instead of file stat.

    The caller supplies ``content`` it has already read, so this adds no extra
    file read. Keying on ``(len, sha256)`` survives git checkouts, which reset
    mtimes and make the stat-based key in ``per_file_cached`` miss on every entry
    on CI. The tag is prefixed ``c:`` (vs ``s:`` for stat keys), so a stale
    stat-keyed row under the same namespace simply fails the tag check and gets
    recomputed rather than being misread.
    """
    if _cache_disabled():
        return compute_fn()
    tag = f"c:{_validator_code_fingerprint(namespace)}:{len(content)}:{hashlib.sha256(content.encode('utf-8')).hexdigest()}"
    key = _source_key(mod_path, source_path)
    hit, result = _get(mod_path, namespace, key, tag)
    if hit:
        return result
    result = compute_fn()
    _put(mod_path, namespace, key, tag, result)
    return result


def _stats_tag(
    stats: Dict[str, Optional[Tuple[int, int]]],
    namespace: str = "",
    mod_path: str = "",
    salt: str = "",
) -> str:
    parts = [salt] if salt else []
    for p in sorted(stats):
        v = stats[p]
        name = _source_key(mod_path, p) if mod_path else p
        parts.append(f"{name}={v[0]}:{v[1]}" if v else f"{name}=x")
    return (
        "a:"
        + _validator_code_fingerprint(namespace)
        + ":"
        + hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()
    )


def aggregate_cached(
    mod_path: str,
    key: str,
    tracked_files: Iterable[str],
    factory_fn: Callable[[], Any],
    *,
    namespace: str = "",
    salt: str = "",
) -> Any:
    """*salt* keys the entry on inputs that are not files, such as a digest."""
    if _cache_disabled():
        return factory_fn()
    tracked: List[str] = list(tracked_files)
    current_stats = {p: _file_stat(p) for p in tracked}
    tag = _stats_tag(current_stats, namespace, mod_path, salt)
    hit, result = _get(mod_path, "__aggregate__", key, tag)
    if hit:
        return result
    result = factory_fn()
    _put(mod_path, "__aggregate__", key, tag, result)
    return result


def _is_version_dir(name: str) -> bool:
    return len(name) > 1 and name[0] == "v" and name[1:].isdigit()


def prune_old_versions(mod_path: str) -> List[str]:
    """Delete cache dirs left behind by older CACHE_VERSIONs.

    ``cache_root`` only ever writes to ``v{CACHE_VERSION}``; bumping the version
    orphans the previous version's tree (the v4 pickle layout was 100k+ files)
    on disk forever. Removing them keeps the cache from growing without bound
    across schema bumps. Only non-current version dirs are touched, so a run
    still using the current version is unaffected. Returns the names removed
    (e.g. ``["v4"]``).
    """
    root = Path(mod_path) / _CACHE_DIR_NAME
    if _cache_disabled() or _linked(root) or not root.exists():
        return []
    current = f"v{CACHE_VERSION}"
    removed: List[str] = []
    try:
        children = list(root.iterdir())
    except OSError:
        return []
    for child in children:
        if child.name == current or not _is_version_dir(child.name):
            continue
        try:
            if not _linked(child) and child.is_dir():
                shutil.rmtree(child)
                removed.append(child.name)
        except OSError:
            pass
    return removed


def close_connections(mod_path: str | None = None) -> None:
    """Release one checkout's databases or all of them, without deleting entries."""
    db = str(_db_path(mod_path)) if mod_path is not None else None
    with _conns_lock:
        for key in list(_conns):
            if db is not None and key[1] != db:
                continue
            try:
                _conns.pop(key).close()
            except (OSError, sqlite3.Error):
                pass


def clear(mod_path: str) -> None:
    close_connections(mod_path)
    root = Path(mod_path) / _CACHE_DIR_NAME
    if not _linked(root) and root.exists():
        try:
            shutil.rmtree(root, ignore_errors=True)
        except OSError:
            pass


def _marker_path(mod_path: str) -> Path:
    return Path(mod_path) / _CACHE_DIR_NAME / _CREATED_MARKER


def stamp_created(mod_path: str) -> None:
    """Record 'now' as the cache creation time, but only if unset.

    Idempotent so the marker tracks creation/last-clear, not last use. Called
    after a clear (the marker was just removed with the tree) and on the first
    run that sees a cache with no marker yet.
    """
    marker = _marker_path(mod_path)
    if _linked(marker.parent) or _linked(marker) or marker.exists():
        return
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        write_text_under(str(marker), mod_path, str(time.time()))
    except (OSError, ValueError):
        pass


def cache_age_days(mod_path: str) -> Optional[float]:
    """Days since the cache was created/last cleared, or None if not stamped."""
    try:
        marker = _marker_path(mod_path)
        if _linked(marker.parent) or _unsafe_cache_file(marker):
            return None
        with marker.open("rb") as stream:
            timestamp = stream.read(65)
        if len(timestamp) > 64:
            return None
        created = float(timestamp)
    except (OSError, ValueError):
        return None
    return max(0.0, (time.time() - created) / 86400.0)


def clear_if_stale(mod_path: str, max_age_days: float) -> bool:
    """Clear the whole cache when it is older than ``max_age_days``.

    Returns True if it cleared. A non-positive ``max_age_days`` disables the
    check. When there is no marker yet (fresh cache or pre-existing one from
    before this feature) the creation time is stamped now, so the age clock
    starts from this run rather than triggering an immediate clear.
    """
    if _cache_disabled() or max_age_days <= 0:
        return False
    age = cache_age_days(mod_path)
    if age is None:
        stamp_created(mod_path)
        return False
    if age > max_age_days:
        clear(mod_path)
        stamp_created(mod_path)
        return True
    return False
