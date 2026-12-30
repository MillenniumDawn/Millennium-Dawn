#!/usr/bin/env python3
"""Shared sprite-name index for validators that cross-reference GFX sprites.

A sprite reference (event `picture`, focus `icon`, idea `picture`) resolves to
a spriteType whose `name = "..."` matches the value verbatim. This module reads
every interface/*.gfx in the mod plus the vanilla install (when discoverable)
and returns the set of defined sprite names so a validator can flag references
that point at nothing.
"""

import os
import re
import sys
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(__file__))

import disk_cache
from image_size import read_image_size
from shared_utils import extract_block_from_text, list_files
from validate_gfx_references import (
    _GFX_SPRITE_TYPES,
    _load_vanilla_sprite_manifest,
    _load_vanilla_sprite_sizes,
    _strip_comments,
    _vanilla_gfx_files,
    sprite_defs_from_gfx_text,
)

_NAME_IN_BLOCK = re.compile(r'\bname\s*=\s*(?:"([^"]+)"|([^\s}]+))')


def _parse_names(raw: str) -> List[str]:
    """Return every spriteType name in one .gfx file's text (block-scoped)."""
    text = _strip_comments(raw)
    names: List[str] = []
    for m in _GFX_SPRITE_TYPES.finditer(text):
        block, end = extract_block_from_text(text, m.end() - 1)
        if end == -1:
            line_end = text.find("\n", m.start())
            block = text[m.end() : line_end if line_end != -1 else m.end() + 200]
        nm = _NAME_IN_BLOCK.search(block)
        if nm:
            names.append(nm.group(1) or nm.group(2))
    return names


def _names_in_file(filepath: str, mod_path: Optional[str] = None) -> List[str]:
    """Return every spriteType name defined in one .gfx file.

    When *mod_path* is given the parse is content-cached on disk, so a warm run
    only re-parses .gfx files whose bytes changed (e.g. a newly added one).
    """
    try:
        with open(filepath, encoding="utf-8-sig", errors="replace") as fh:
            raw = fh.read()
    except Exception:
        return []
    if mod_path is None:
        return _parse_names(raw)
    return disk_cache.per_file_cached_by_content(
        mod_path, "sprite_index.names", filepath, raw, lambda: _parse_names(raw)
    )


def _names_in_file_pair(args) -> List[str]:
    """Pool-worker wrapper: unpack ``(filepath, mod_path)`` for pool.map."""
    filepath, mod_path = args
    return _names_in_file(filepath, mod_path)


def build_sprite_index(
    mod_path: str, gfx_only: bool = False, pool_map=None, include_vanilla: bool = True
) -> frozenset:
    """Return every sprite name defined in interface/*.gfx.

    Args:
        mod_path: mod root; its `interface/` is scanned.
        gfx_only: when True, keep only `GFX_`-prefixed names (event/idea
            pictures are always prefixed; focus icons are not).
        pool_map: optional BaseValidator._pool_map for parallel reads; falls
            back to a sequential scan when None.
        include_vanilla: when True, also scan the vanilla HOI4 install (if
            discoverable). Event pictures must be MD-defined, so the event check
            passes False — that keeps it accurate in CI, where vanilla is absent.
            Focus/idea/decision icons may legitimately reuse vanilla sprites, so
            those keep the default.
    """
    gfx_files: List[str] = list_files(os.path.join(mod_path, "interface"), ("*.gfx",))
    if include_vanilla:
        gfx_files.extend(_vanilla_gfx_files())

    names = set()
    if pool_map is not None:
        for sub in pool_map(_names_in_file_pair, [(f, mod_path) for f in gfx_files]):
            names.update(sub)
    else:
        for f in gfx_files:
            names.update(_names_in_file(f, mod_path))

    if gfx_only:
        names = {n for n in names if n.startswith("GFX_")}
    return frozenset(names)


def build_icon_sprite_index(mod_path: str) -> frozenset:
    """Return every sprite name an icon can resolve to, mod and vanilla.

    Vanilla names come from a live install, else from vanilla_sprites.txt (CI).
    Returns an empty set when the sprite definitions did not load, so the
    caller skips its check instead of flagging every icon. The manifest is
    added after that test so it cannot mask a failed load. Built sequentially:
    a 'spawn' pool worker that fails to start could leave the index empty.
    """
    sprites = build_sprite_index(mod_path, gfx_only=False)
    if len(sprites) < 1000:
        return frozenset()
    if not _vanilla_gfx_files():
        sprites = sprites | _load_vanilla_sprite_manifest()
    return sprites


def _gfx_root(filepath: str) -> str:
    """Return the root a .gfx file's `texturefile` paths are relative to.

    That is the directory holding `interface/`: the mod root, the vanilla
    install, or an individual `dlc/<name>/` — DLC art ships beside its own .gfx.
    """
    normalized = filepath.replace("\\", "/")
    root, sep, _rest = normalized.partition("/interface/")
    return root if sep else os.path.dirname(normalized)


def _textures_in_file(args) -> List[List[str]]:
    """Pool-worker: return ``[sprite_name, absolute texture path]`` pairs."""
    filepath, mod_path = args
    root = _gfx_root(filepath)
    try:
        with open(filepath, encoding="utf-8-sig", errors="replace") as fh:
            raw = fh.read()
    except OSError:
        return []

    def _compute() -> List[List[str]]:
        pairs = []
        for name, texture, _line in sprite_defs_from_gfx_text(raw):
            if not texture:
                continue
            rel = texture.replace("\\", "/").lstrip("/")
            pairs.append([name, rel])
        return pairs

    cached = disk_cache.per_file_cached_by_content(
        mod_path, "sprite_index.textures", filepath, raw, _compute
    )
    return [[name, os.path.normpath(os.path.join(root, rel))] for name, rel in cached]


def build_sprite_texture_index(
    mod_path: str, pool_map=None, include_vanilla: bool = True
) -> Dict[str, str]:
    """Return sprite name -> absolute path of the texture it renders.

    Mod definitions are applied last so a mod sprite overriding a vanilla name
    wins, matching load order. Sprites with no `texturefile` (frame strips built
    from other sprites, `textfile` entries) are absent rather than empty.
    """
    jobs: List = []
    if include_vanilla:
        jobs.extend((f, mod_path) for f in _vanilla_gfx_files())
    jobs.extend(
        (f, mod_path)
        for f in list_files(os.path.join(mod_path, "interface"), ("*.gfx",))
    )

    mapper = pool_map if pool_map is not None else lambda fn, it: map(fn, it)
    index: Dict[str, str] = {}
    for pairs in mapper(_textures_in_file, jobs):
        for name, path in pairs:
            index[name] = path
    return index


# Stand-in art: the sprite loads, but shows no real icon until its art lands.
_WIP_TEXTURES = frozenset({"wip_idea.dds"})


def is_wip_texture(texture: str) -> bool:
    """Return True for WIP stand-in art that is still pending a real icon."""
    base = texture.replace("\\", "/").rsplit("/", 1)[-1]
    return base.lower() in _WIP_TEXTURES


def build_wip_sprite_index(mod_path: str) -> frozenset:
    """Return the mod's sprite names drawn from WIP stand-in art."""
    textures = build_sprite_texture_index(mod_path, include_vanilla=False)
    return frozenset(name for name, path in textures.items() if is_wip_texture(path))


class SpriteSizeIndex:
    """Sprite name -> texture pixel size, from textures on disk else the manifest.

    A name in the texture index is measured from its file, so a mod sprite that
    shadows a vanilla name wins; anything else falls back to the size column of
    ``vanilla_sprites.txt``. ``unreadable`` counts textures the index names but
    could not be read — in CI that is every art directory the prepared workspace
    does not ship, so callers report it rather than silently skipping.
    """

    def __init__(
        self,
        textures: Dict[str, str],
        vanilla_sizes: Optional[Dict[str, Tuple[int, int]]] = None,
    ):
        self._textures = textures
        self._vanilla = vanilla_sizes or {}
        self.unreadable = 0

    def __contains__(self, name: object) -> bool:
        return name in self._textures or name in self._vanilla

    def __len__(self) -> int:
        return len(self._textures) + len(self._vanilla)

    @property
    def manifest_backed(self) -> bool:
        return bool(self._vanilla)

    def is_vanilla_only(self, name: str) -> bool:
        return name not in self._textures and name in self._vanilla

    def size(self, name: str) -> Optional[Tuple[int, int]]:
        path = self._textures.get(name)
        if path is None:
            return self._vanilla.get(name)
        size = read_image_size(path)
        if size is None:
            self.unreadable += 1
        return size


def build_sprite_size_index(mod_path: str, pool_map=None) -> SpriteSizeIndex:
    """Return a size index over mod + vanilla sprites.

    Same precedence as validate_gfx_references: a live install is read directly,
    and the committed manifest stands in only when no install is discoverable.
    """
    textures = build_sprite_texture_index(mod_path, pool_map)
    vanilla = {} if _vanilla_gfx_files() else _load_vanilla_sprite_sizes()
    return SpriteSizeIndex(textures, vanilla)
