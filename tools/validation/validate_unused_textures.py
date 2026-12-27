#!/usr/bin/env python3
"""Find textures in gfx/ that nothing loads, .mesh files no pdxmesh uses, and
references that point at missing files. A texture counts as used when a .gfx
or .gui key, a game file, a loc text icon, a used mesh, a bitmapfont stem or
an achievement key loads it; paths match regardless of case. A texture only an
unused mesh names counts as unused. Vanilla HoI4 installs are auto-detected so
vanilla sprite and mesh refs don't get flagged; pass --hoi4-path to override.
Without an install, MD files that replace vanilla files at the same path read
as unused."""

import os
import re
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import disk_cache
from shared_utils import (
    WORD_BLOCK_LINE_RE,
    extract_block_from_text,
    find_hoi4_install,
    list_files,
    strip_comments,
    strip_inline_comment,
)
from validate_gfx_references import (
    _GFX_SPRITE_TYPES,
    _GFX_TEXTUREFILE,
    _quoted_or_bare,
)
from validator_common import (
    BaseValidator,
    Colors,
    FileOpener,
    Severity,
    run_validator_main,
    should_skip_file,
)

_TEXTURE_REF_PATTERNS = [
    re.compile(r'portrait\s*=\s*"([^"]+\.(?:dds|tga|png))"', re.IGNORECASE),
    re.compile(r'picture\s*=\s*"([^"]+\.(?:dds|tga|png))"', re.IGNORECASE),
    re.compile(r'"(gfx/[^"]+\.(?:dds|tga|png))"', re.IGNORECASE),
]
_DOUBLE_SLASH = re.compile(r"/{2,}")

# Loc text icons: £stem and £GFX_stem both resolve to spriteType GFX_stem.
_TEXT_ICON_REF = re.compile(r"£([A-Za-z0-9_.]+)")
_SPRITE_NAME_IN_BLOCK = re.compile(r'\bname\s*=\s*"([^"]+)"')
# Every key a .gfx or .gui names a texture with, quoted or bare. Unanchored on
# purpose: `animationtexturefile` counts as a reference too, and progress bars
# name `textureFile1` and `textureFile2`.
_GFX_TEXTURE_REF = re.compile(
    r"(?:texturefile\d*|animationmaskfile|texture_(?:diffuse|normal|specular))"
    r"\s*=\s*"
    r'(?:"([^"]*)"|([^\s#{}]+))',
    re.IGNORECASE,
)
_MESH_FILE_REF = re.compile(r'\bfile\s*=\s*"([^"]+\.mesh)"', re.IGNORECASE)
# A bitmapfont names each font by path without extension; the engine loads the
# .fnt and its texture from that stem.
_FONTFILES = re.compile(r"\bfontfiles\s*=\s*\{([^}]*)\}", re.IGNORECASE)
_QUOTED = re.compile(r'"([^"]+)"')
# Achievement icons load by name: gfx/achievements/<key>.dds plus its
# _grey and _not_eligible variants, for each achievement key.
_ACHIEVEMENT_ICON = re.compile(
    r"gfx/achievements/(.+?)(?:_grey|_not_eligible)?\.dds", re.IGNORECASE
)


def _normalize_texture_path(texture_path: str) -> str:
    texture_path = texture_path.replace("\\", "/").lstrip("/")
    while "//" in texture_path:
        texture_path = texture_path.replace("//", "/")
    return texture_path


def build_texture_lookup(texture_files: Iterable[str]) -> Dict[str, List[str]]:
    """Map each casefolded texture path, and each casefolded bare filename, to
    the texture paths on disk. A path always holds a `/` and a bare filename
    never does, so one dict serves both without collisions."""
    lookup: Dict[str, List[str]] = {}
    for path in texture_files:
        lookup.setdefault(path.casefold(), []).append(path)
        lookup.setdefault(os.path.basename(path).casefold(), []).append(path)
    return lookup


def _resolve_texture_ref(ref: str, lookup: Dict[str, List[str]]) -> Iterable[str]:
    """On-disk textures a normalized reference loads, ignoring case.

    A reference with a directory is a full path and must match it, as
    interface sprites load. A bare filename is how entity .gfx files name mesh
    textures, which the engine finds anywhere under gfx/.
    """
    return lookup.get(ref.casefold(), ())


TEXTURE_EXTENSIONS = [".dds", ".tga", ".png"]

EXTRA_SKIP_PATTERNS = ["resources", "loadingscreens"]

# Flags are loaded by naming convention, never referenced from a .gfx: the engine
# resolves gfx/flags/<TAG>.tga plus its _<ideology> variants and any cosmetic-tag
# name. Scanning them makes every flag in the mod look unused.
_FLAG_DIR_PREFIX = "gfx/flags/"


def find_texture_files(mod_path: str) -> Set[str]:
    """Find all texture files in the gfx/ directory."""
    gfx_path = str(Path(mod_path) / "gfx")
    texture_files = set()

    for ext in TEXTURE_EXTENSIONS:
        for filename in list_files(gfx_path, (f"*{ext}",)):
            # Check only for specific skip patterns (not the default gfx skip)
            skip = False
            for pattern in EXTRA_SKIP_PATTERNS:
                if pattern in filename:
                    skip = True
                    break
            if skip:
                continue
            rel_path = os.path.relpath(filename, mod_path).replace("\\", "/")
            if rel_path.startswith(_FLAG_DIR_PREFIX):
                continue

            # Store relative path from mod root for easier comparison
            texture_files.add(rel_path)

    return texture_files


def find_mesh_references(root: str) -> Set[str]:
    """Lower-cased .mesh paths named by the .gfx and .asset files under root."""
    refs: Set[str] = set()
    for folder in ("gfx", "interface"):
        for filename in list_files(os.path.join(root, folder), ("*.gfx", "*.asset")):
            # A game install's files are not all valid UTF-8, as in process_gfx_file.
            try:
                with open(filename, encoding="utf-8-sig", errors="replace") as fh:
                    content = strip_comments(fh.read())
            except OSError:
                continue
            refs.update(
                _normalize_texture_path(ref).lower()
                for ref in _MESH_FILE_REF.findall(content)
            )
    return refs


# Worker globals for the texture index, set once per worker by _textures_init
# instead of shipped with every task — the index is several MB pickled.
_W_MOD = ""
_W_LOOKUP: Dict[str, List[str]] = {}


def _textures_init(mod_path: str, lookup: Dict[str, List[str]]) -> None:
    global _W_MOD, _W_LOOKUP
    _W_MOD = mod_path
    _W_LOOKUP = lookup


def process_gfx_file(filename: str) -> Tuple[Set[str], Set[str]]:
    """
    Process a single .gfx file and extract all texturefile references.

    Returns ``(resolved, raw)``: *resolved* is the set of on-disk texture paths
    the references load — used for the unused check; *raw* is every normalized
    reference path as written — used for the missing check (a raw ref that
    resolves to nothing is a missing texture).
    """
    referenced_textures: Set[str] = set()
    raw_references: Set[str] = set()

    # Not the strict repository reader: a game install often sits behind a
    # symlinked Steam library and its .gfx files are not all valid UTF-8.
    try:
        with open(filename, encoding="utf-8-sig", errors="replace") as fh:
            content = strip_comments(fh.read())
    except OSError:
        return referenced_textures, raw_references

    for match in _GFX_TEXTURE_REF.finditer(content):
        texture_path = _normalize_texture_path(_quoted_or_bare(match))
        raw_references.add(texture_path)
        referenced_textures.update(_resolve_texture_ref(texture_path, _W_LOOKUP))

    for block in _FONTFILES.findall(content):
        for stem in _QUOTED.findall(block):
            stem = _normalize_texture_path(stem)
            for ext in TEXTURE_EXTENSIONS:
                referenced_textures.update(_resolve_texture_ref(stem + ext, _W_LOOKUP))

    return referenced_textures, raw_references


def find_achievement_textures(mod_path: str, texture_files: Iterable[str]) -> Set[str]:
    """Achievement icons whose key an achievement file under common/ defines."""
    keys: Set[str] = set()
    for filename in list_files(os.path.join(mod_path, "common", "achievements")):
        content = FileOpener.open_text_file(
            filename, lowercase=False, strip_comments_flag=True
        )
        keys.update(key.casefold() for key in WORD_BLOCK_LINE_RE.findall(content))
    return {
        path
        for path in texture_files
        if (m := _ACHIEVEMENT_ICON.fullmatch(path)) and m.group(1).casefold() in keys
    }


def _sprite_name_to_texture(gfx_files: List[str]) -> Dict[str, str]:
    """Map spriteType `name` -> its normalized `texturefile` path.

    Used to resolve loc £stem / £GFX_stem text-icon references (which name a
    sprite, not a file) down to the texture path they render.
    """
    mapping: Dict[str, str] = {}
    for filename in gfx_files:
        content = FileOpener.open_text_file(
            filename, lowercase=False, strip_comments_flag=True
        )
        for m in _GFX_SPRITE_TYPES.finditer(content):
            block, end = extract_block_from_text(content, m.end() - 1)
            if end == -1:
                continue
            nm = _SPRITE_NAME_IN_BLOCK.search(block)
            tf = _GFX_TEXTUREFILE.search(block)
            if not (nm and tf):
                continue
            mapping[nm.group(1)] = _normalize_texture_path(_quoted_or_bare(tf))
    return mapping


def _extract_texture_refs(content: str) -> Set[str]:
    refs: Set[str] = set()
    for pat in _TEXTURE_REF_PATTERNS:
        for match in pat.finditer(content):
            ref = match.group(1).replace("\\", "/").lstrip("/")
            refs.add(_DOUBLE_SLASH.sub("/", ref))
    return refs


def process_game_file(filename: str) -> Set[str]:
    # Cached path extraction is keyed on the file alone (no mod path / texture
    # set leak into the cache). Matching against the current texture index
    # runs in the worker after the cache hit.
    mod_path = _W_MOD
    try:
        content = FileOpener.open_text_file(
            filename, lowercase=False, strip_comments_flag=True
        )
    except Exception:
        content = ""
    refs = disk_cache.per_file_cached_by_content(
        mod_path,
        "unused_textures.refs",
        filename,
        content,
        lambda: _extract_texture_refs(content),
    )
    matched: Set[str] = set()
    for ref in refs:
        matched.update(_resolve_texture_ref(ref, _W_LOOKUP))
    return matched


class Validator(BaseValidator):
    TITLE = "UNUSED TEXTURE VALIDATION"
    STAGED_EXTENSIONS = [".gfx", ".dds", ".tga", ".png"]

    def __init__(self, *args, hoi4_path=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.texture_files = set()
        self.texture_lookup = {}  # See build_texture_lookup
        self.referenced_textures = set()
        self.raw_referenced_textures = set()
        self.vanilla_referenced_textures = set()
        self.vanilla_raw_referenced_textures = set()
        self.game_file_textures = set()
        self.text_icon_referenced_textures = set()
        self.unused_count = 0
        self.unused_mesh_count = 0
        self.missing_count = 0
        self.hoi4_path = hoi4_path
        self._detect_hoi4_installation()

    def _detect_hoi4_installation(self):
        """Detect Hearts of Iron IV installation path."""
        if self.hoi4_path:
            # Expand user path (e.g., ~ to home directory)
            self.hoi4_path = os.path.expanduser(self.hoi4_path)
            if os.path.exists(self.hoi4_path):
                self.log(f"Using provided HoI4 path: {self.hoi4_path}")
                return
            else:
                self.log(
                    f"{Colors.YELLOW}Warning: Provided HoI4 path does not exist: {self.hoi4_path}{Colors.ENDC}",
                    "warning",
                )
                self.hoi4_path = None

        # Auto-detect (also honours $HOI4_PATH)
        detected = find_hoi4_install()
        if detected:
            self.hoi4_path = detected
            self.log(f"Auto-detected HoI4 installation: {self.hoi4_path}")
            return

        self.log(
            f"{Colors.YELLOW}Warning: Could not find HoI4 installation. Vanilla .gfx files will not be checked.{Colors.ENDC}",
            "warning",
        )
        self.log("  Use --hoi4-path to specify the installation directory.")

    def _find_all_gfx_files(
        self, search_path: Optional[str] = None, patterns=("*.gfx",)
    ) -> List[str]:
        """Find .gfx files, or files matching patterns, in the mod or vanilla."""
        gfx_files = []
        base_path = search_path if search_path else self.mod_path

        # Search in both gfx/ and interface/ directories (common locations for .gfx files)
        search_dirs = [
            str(Path(base_path) / "gfx"),
            str(Path(base_path) / "interface"),
        ]

        for search_dir in search_dirs:
            if os.path.exists(search_dir):
                for filename in list_files(search_dir, patterns):
                    # Check only for specific skip patterns (not the default gfx skip)
                    skip = False
                    for pattern in EXTRA_SKIP_PATTERNS:
                        if pattern in filename:
                            skip = True
                            break
                    if skip:
                        continue
                    gfx_files.append(filename)

        return gfx_files

    def _get_all_referenced_textures(
        self, search_path: Optional[str] = None, label: str = "mod"
    ) -> Tuple[Set[str], Set[str]]:
        """
        Get all texture files referenced in .gfx files using multiprocessing.

        Returns ``(resolved, raw)``: resolved on-disk paths (unused check) and
        every normalized reference as written (missing check).
        """
        # .gui elements such as editBoxType name their textures directly.
        gfx_files = self._find_all_gfx_files(search_path, ("*.gfx", "*.gui"))
        self.log(f"  Found {len(gfx_files)} {label} .gfx and .gui files to process")

        all_results = self._pool_map_init(
            process_gfx_file,
            gfx_files,
            _textures_init,
            (search_path if search_path else self.mod_path, self.texture_lookup),
            chunksize=10,
        )

        referenced_textures = set()
        raw_references = set()
        for resolved_set, raw_set in all_results:
            referenced_textures.update(resolved_set)
            raw_references.update(raw_set)

        return referenced_textures, raw_references

    def _get_game_file_references(self) -> Set[str]:
        """
        Scan common/, history/, events/, and portraits/ files for texture references.
        Returns a set of texture paths that are referenced.
        """
        game_files = []
        # gfx/ carries .txt databases that name texturefiles directly — the
        # equipment-designer graphic_db, army icons, train gfx — and particle
        # .asset files, so a texture used only there would otherwise read as
        # unused.
        search_dirs = ["common", "history", "events", "portraits", "gfx"]

        for dir_name in search_dirs:
            search_path = str(Path(self.mod_path) / dir_name)
            patterns = ("*.txt", "*.asset") if dir_name == "gfx" else ("*.txt",)
            if os.path.exists(search_path):
                for filename in list_files(search_path, patterns):
                    # should_skip_file ignores gfx/ wholesale; here we want it,
                    # because that is where the texture databases live.
                    if dir_name != "gfx" and should_skip_file(
                        filename, mod_path=self.mod_path
                    ):
                        continue
                    game_files.append(filename)

        self.log(f"  Found {len(game_files)} game files to scan")

        all_results = self._pool_map_init(
            process_game_file,
            game_files,
            _textures_init,
            (self.mod_path, self.texture_lookup),
            chunksize=10,
        )

        matched_textures = set()
        for texture_set in all_results:
            matched_textures.update(texture_set)

        return matched_textures

    def _split_meshes(self) -> Tuple[List[str], List[str]]:
        """(used, unused) .mesh files under gfx/. A used one is a pdxmesh `file`."""
        refs = find_mesh_references(self.mod_path)
        if self.hoi4_path:
            refs |= find_mesh_references(self.hoi4_path)
        used, unused = [], []
        for filename in list_files(Path(self.mod_path) / "gfx", ("*.mesh",)):
            rel_path = os.path.relpath(filename, self.mod_path).replace("\\", "/")
            (used if rel_path.lower() in refs else unused).append(filename)
        return used, unused

    def _get_mesh_referenced_textures(self, mesh_files: List[str]) -> Set[str]:
        """Resolve textures named inside the given .mesh files to texture paths.

        Unit model textures are bound by the .mesh, not by a .gfx entry. The
        files are binary but store texture filenames as plain ASCII, so a
        basename scan is enough to mark them used.
        """
        matched: Set[str] = set()
        pattern = re.compile(rb"[A-Za-z0-9_\-.]+\.(?:dds|tga)", re.IGNORECASE)
        count = 0
        for filename in mesh_files:
            count += 1
            try:
                with open(filename, "rb") as fh:
                    blob = fh.read()
            except OSError:
                continue
            for raw in pattern.findall(blob):
                base = raw.decode("ascii", "ignore")
                matched.update(self.texture_lookup.get(base.casefold(), []))
        self.log(f"  Scanned {count} .mesh files")
        return matched

    def _get_text_icon_referenced_textures(self) -> Set[str]:
        """Resolve loc £stem / £GFX_stem text-icon references to texture paths.

        English-only: text icons are a usage signal, not a translation-coverage
        check, and non-English .yml are allowed to lag behind (AGENTS.md).
        Scanning all languages would multiply the loc read ~10x for no benefit.
        """
        loc_files = self._collect_files(
            ["localisation/english/**/*.yml"], ignore_staged=True
        )
        stems: Set[str] = set()
        for filepath in loc_files:
            try:
                with open(filepath, encoding="utf-8-sig", errors="replace") as f:
                    text = "\n".join(
                        strip_inline_comment(line) for line in f.read().splitlines()
                    )
                    stems.update(_TEXT_ICON_REF.findall(text))
            except Exception:
                continue

        if not stems:
            return set()

        name_to_texture = _sprite_name_to_texture(self._find_all_gfx_files())

        referenced: Set[str] = set()
        for stem in stems:
            candidates = [f"GFX_{stem}"]
            if stem.startswith("GFX_"):
                candidates.append(stem)
            for name in candidates:
                texture_path = name_to_texture.get(name)
                if texture_path:
                    referenced.update(
                        _resolve_texture_ref(texture_path, self.texture_lookup)
                    )
        return referenced

    def validate_unused_textures(self):
        self._log_section("Finding all texture files in gfx/...")

        self.texture_files = find_texture_files(self.mod_path)
        self.log(f"  Found {len(self.texture_files)} texture files")

        self.texture_lookup = build_texture_lookup(self.texture_files)

        self._log_section("Scanning .gfx files for texture references...")

        self.referenced_textures, self.raw_referenced_textures = (
            self._get_all_referenced_textures(label="mod")
        )
        self.log(
            f"  Found {len(self.referenced_textures)} unique texture references in mod"
        )

        if self.hoi4_path:
            self._log_section("Scanning vanilla HoI4 .gfx files...")
            self.vanilla_referenced_textures, self.vanilla_raw_referenced_textures = (
                self._get_all_referenced_textures(
                    search_path=self.hoi4_path, label="vanilla"
                )
            )
            self.log(
                f"  Found {len(self.vanilla_raw_referenced_textures)} unique texture references in vanilla"
            )

        self._log_section(
            "Scanning game files (common/history/events/portraits) for texture references..."
        )
        self.game_file_textures = self._get_game_file_references()
        self.log(
            f"  Found {len(self.game_file_textures)} textures referenced in game files"
        )

        self._log_section("Scanning localisation for £text_icon references...")
        self.text_icon_referenced_textures = self._get_text_icon_referenced_textures()
        self.log(
            f"  Found {len(self.text_icon_referenced_textures)} textures referenced via loc text icons"
        )

        achievement_textures = find_achievement_textures(
            self.mod_path, self.texture_files
        )

        self._log_section("Scanning used .mesh files for model texture references...")
        used_meshes, unused_meshes = self._split_meshes()
        self.mesh_referenced_textures = self._get_mesh_referenced_textures(used_meshes)
        self.log(
            f"  Found {len(self.mesh_referenced_textures)} textures referenced by .mesh files"
        )

        self._log_section("Checking for unused textures...")

        # Find unused textures (not in .gfx files, game files, .mesh, OR loc text icons)
        unused_textures = []
        for texture_path in sorted(self.texture_files):
            if (
                texture_path not in self.referenced_textures
                and texture_path not in self.game_file_textures
                and texture_path not in self.text_icon_referenced_textures
                and texture_path not in self.mesh_referenced_textures
                and texture_path not in achievement_textures
            ):
                unused_textures.append(texture_path)

        self.unused_count = len(unused_textures)

        self._report(
            unused_textures,
            "✓ All texture files are referenced in .gfx or game files",
            "Texture files not referenced in any .gfx or game files:",
        )

        self.unused_mesh_count = len(unused_meshes)
        self._report(
            sorted(
                os.path.relpath(f, self.mod_path).replace("\\", "/")
                for f in unused_meshes
            ),
            "✓ Every .mesh file is used by a pdxmesh",
            "Mesh files no pdxmesh uses:",
            category="unused-mesh",
        )

    def validate_missing_textures(self):
        """Check for texture references in .gfx files that point to missing files."""
        self._log_section("Checking for missing texture files...")

        missing_textures = []
        for texture_ref in sorted(self.raw_referenced_textures):
            if _resolve_texture_ref(texture_ref, self.texture_lookup):
                continue
            if os.path.exists(os.path.join(self.mod_path, texture_ref)):
                continue
            # Referenced or present in vanilla — not the mod's problem.
            if (
                texture_ref in self.vanilla_referenced_textures
                or texture_ref in self.vanilla_raw_referenced_textures
            ):
                continue
            # On disk in the vanilla install but not declared by a vanilla .gfx
            # (e.g. atlas/icon strips loaded by convention). Still a real file
            # in-game, so the reference is valid.
            if self.hoi4_path and os.path.exists(
                os.path.join(self.hoi4_path, texture_ref)
            ):
                continue
            missing_textures.append(texture_ref)

        self.missing_count = len(missing_textures)

        if self.hoi4_path:
            msg = "Referenced textures that do not exist in mod or vanilla .gfx files:"
            severity = Severity.ERROR
        else:
            # Without a vanilla install the vanilla_* reference sets are empty, so
            # every ref that resolves to a real vanilla texture looks "missing".
            # Report as WARNING rather than emit hundreds of unverifiable errors.
            msg = "Referenced textures that do not exist (vanilla not checked — WARNING only):"
            severity = Severity.WARNING
            self.log(
                "  No HOI4 install detected — missing-texture findings reported as "
                "warnings (vanilla textures cannot be verified)",
                "warning",
            )

        self._report(
            missing_textures,
            "✓ All referenced textures exist",
            msg,
            severity=severity,
        )

    def run_validations(self):
        self.validate_unused_textures()
        self.validate_missing_textures()

        # Add summary
        self._log_section("SUMMARY")
        self.log(f"  Total texture files in gfx/: {len(self.texture_files)}", "always")
        self.log(
            f"  Texture references in mod .gfx files: {len(self.referenced_textures)}",
            "always",
        )
        self.log(
            f"  Texture references in game files: {len(self.game_file_textures)}",
            "always",
        )
        self.log(
            f"  Texture references via loc text icons: {len(self.text_icon_referenced_textures)}",
            "always",
        )
        if self.hoi4_path:
            self.log(
                f"  Texture references in vanilla .gfx files: {len(self.vanilla_raw_referenced_textures)}",
                "always",
            )
        self.log(f"  Unused texture files: {self.unused_count}", "always")
        self.log(f"  Unused mesh files: {self.unused_mesh_count}", "always")
        self.log(f"  Missing texture references: {self.missing_count}", "always")

        if self.unused_count > 0:
            self.log(
                f"\n  {Colors.YELLOW}Note: Unused textures may be legacy files that can be removed to reduce mod size.{Colors.ENDC}"
            )

        if self.missing_count > 0:
            if self.hoi4_path:
                self.log(
                    f"  {Colors.YELLOW}Note: Missing textures are not found in mod, vanilla textures, or vanilla .gfx files.{Colors.ENDC}"
                )
            else:
                self.log(
                    f"  {Colors.YELLOW}Note: Missing textures check is incomplete. Use --hoi4-path to check vanilla .gfx files.{Colors.ENDC}"
                )
        self.log(f"{'=' * 80}")


def add_extra_args(parser):
    """Add extra command-line arguments specific to this validator."""
    parser.add_argument(
        "--hoi4-path",
        type=str,
        default=None,
        help="Path to Hearts of Iron IV installation (auto-detected if not provided)",
    )


if __name__ == "__main__":
    run_validator_main(
        Validator,
        "Find unused texture files in Millennium Dawn mod",
        extra_args_fn=add_extra_args,
    )
