"""Helpers shared by tools/tests. Not imported by production scripts."""

import importlib.util
import io
import json
import os
import struct
import subprocess
import sys
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from functools import lru_cache
from http.client import HTTPMessage
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import pytest
import yaml
from hypothesis import strategies as st
from report_lib.models import Issue, Severity
from shared_utils import iter_statements

from shared.paths import REPO_ROOT


def script_text(pieces, max_pieces=30):
    """Strategy for text joined from *pieces*: characters of a string, or snippets.

    The piece count is drawn evenly from 0 to *max_pieces*; a bare list strategy
    keeps most texts near five pieces and rarely nests deeply."""
    choices = st.sampled_from(tuple(pieces))
    sizes = st.integers(0, max_pieces)

    @st.composite
    def text(draw):
        return "".join(draw(choices) for _ in range(draw(sizes)))

    return text()


def imagemagick_available() -> bool:
    """Whether a real ImageMagick binary is on PATH.

    Windows ships its own `convert.exe` (the FAT-to-NTFS converter), so the
    tool's own resolver decides — the name alone proves nothing.
    """
    converter = load_tool_module("assets/md_art_convert.py")
    return converter.find_imagemagick("magick", "convert", "identify") is not None


def run_git(repository, *args):
    return subprocess.run(
        ["git", *args],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )


def initialize_git_repository(repository, *paths):
    run_git(repository, "init")
    run_git(repository, "config", "user.email", "test@example.com")
    run_git(repository, "config", "user.name", "Test User")
    run_git(repository, "config", "diff.renames", "true")
    run_git(repository, "add", *paths)
    run_git(repository, "commit", "-m", "initial")


TEST_SUITE_WORKFLOW = REPO_ROOT / ".github/workflows/test-suite-jobs.yml"


@lru_cache(maxsize=1)
def suite_workflow() -> dict:
    """Parse the checked-in workflow once per worker. Treat it as read-only."""
    return yaml.safe_load(TEST_SUITE_WORKFLOW.read_text(encoding="utf-8"))


def workflow_step(job: str, name: str) -> dict:
    """Return one named step of a validation job."""
    workflow = suite_workflow()
    return next(
        step for step in workflow["jobs"][job]["steps"] if step.get("name") == name
    )


def substitute_expressions(script: str, values: dict) -> str:
    """Replace each `${{ expr }}` with its value; every expression must be known."""
    for expression, value in values.items():
        script = script.replace("${{ " + expression + " }}", value)
    assert "${{" not in script, f"unsubstituted expression in: {script}"
    return script


def run_bash_step(script: str, cwd, env=None) -> subprocess.CompletedProcess:
    """Run a workflow `run:` script the way an ubuntu runner does: `bash -e`."""
    return subprocess.run(
        ["bash", "-e", "-c", script],
        cwd=cwd,
        env={**os.environ, **(env or {})},
        capture_output=True,
        text=True,
        timeout=60,
    )


def run_tool_script(script, *args, timeout=60) -> subprocess.CompletedProcess:
    """Run tools/<script> as its own process, the way run.py and the hooks do."""
    return subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / script), *map(str, args)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def call_main(monkeypatch, module, *argv):
    """Call module.main() in process with argv after the script name."""
    monkeypatch.setattr(sys, "argv", [module.__file__, *map(str, argv)])
    return module.main()


def run_mechanic_report(spec, *saves) -> subprocess.CompletedProcess:
    """Exercise argument parsing and output without starting another interpreter."""
    import report_mechanic_usage

    argv = [report_mechanic_usage.__file__, str(spec), *map(str, saves)]
    out, err = io.StringIO(), io.StringIO()
    with patch.object(sys, "argv", argv), redirect_stdout(out), redirect_stderr(err):
        try:
            code = report_mechanic_usage.main()
        except SystemExit as exc:
            assert isinstance(exc.code, int)
            code = exc.code
    return subprocess.CompletedProcess(argv, code, out.getvalue(), err.getvalue())


def build_validator(validator_cls, root, **kwargs):
    kwargs = {"workers": 1, "no_cache": True, **kwargs}
    return validator_cls(mod_path=str(root), use_colors=False, **kwargs)


def run_validator(validator_cls, tmp_path, **kwargs):
    validator = build_validator(validator_cls, tmp_path, **kwargs)
    validator.run_validations()
    return validator


def pooled_and_in_process(validator_cls, root, monkeypatch):
    """Issue rows from a two-worker pooled run and an in-process run, in order."""
    monkeypatch.setenv("MD_MAX_WORKERS", "2")

    def run(workers):
        validator = validator_cls(
            mod_path=str(root), use_colors=False, workers=workers, no_cache=True
        )
        validator.run_all_validations()
        return [(i.category, i.message, i.file, i.line) for i in validator._issues]

    return run(2), run(1)


def checks_called_by_run(validator, monkeypatch):
    """Stub every `validate_*` method and run the validator.

    Returns (checks the run called, checks the class defines), both sorted.
    """
    checks = sorted(name for name in dir(validator) if name.startswith("validate_"))
    called = []
    for name in checks:
        monkeypatch.setattr(
            validator, name, lambda *_args, name=name: called.append(name)
        )
    validator.run_validations()
    return sorted(called), checks


def _finding_matches(row, entry):
    if isinstance(entry, str):
        return row == entry
    return all(part in row for part in entry)


def assert_findings(results, expected):
    """One result per expected entry: a string matches a whole result, a tuple
    matches a result holding every fragment in it. A result matches once."""
    unmatched = list(results)
    for entry in expected:
        match = next((row for row in unmatched if _finding_matches(row, entry)), None)
        assert match is not None, (entry, results)
        unmatched.remove(match)
    assert not unmatched, unmatched


def assert_warning_lines(validator, category, path, lines):
    """Match every warning's category and location, with no other findings."""
    assert [(i.category, i.severity, i.file, i.line) for i in validator._issues] == [
        (category, "warning", path, line) for line in lines
    ]


def issue_categories(validator):
    return sorted(issue.category for issue in validator._issues)


def issue_messages(validator, category=None):
    return [
        issue.message
        for issue in validator._issues
        if category is None or issue.category == category
    ]


def issue_rows(validator):
    return sorted(
        (issue.category, issue.message, issue.file, issue.line)
        for issue in validator._issues
    )


_YML_SECTIONS = (
    "brackets",
    "syntax",
    "mandatory",
    "typos",
    "prose",
    "var_refs",
    "subst",
    "yaml",
)


def yml_scan(path, section: str, valid_colors=()):
    """One section of the localisation validator's shared scan of a single file."""
    import validate_localisation

    results = validate_localisation._scan_shared_yml_file(
        (str(path), list(valid_colors), False, str(path))
    )
    return results[_YML_SECTIONS.index(section)]


def yml_syntax(path, valid_colors, subst_keys=frozenset()):
    """Syntax findings as the validator reports them: substitution keys exempt."""
    pairs = yml_scan(path, "syntax", valid_colors)
    return [finding for finding, key in pairs if key not in subst_keys]


_CALL_SITE_SECTIONS = (
    "longform",
    "invalid",
    "typed",
    "counts",
    "dynamic",
    "fof",
    "major",
)


def call_site_scan(path, section: str, mod_path, tracked=frozenset()):
    """One section of the event validator's shared call-site scan of a single file."""
    import validate_events

    index = _CALL_SITE_SECTIONS.index(section)
    args = (str(path), str(mod_path), 1 << index, tracked, tracked, tracked)
    return validate_events._scan_shared_call_site_file(args)[index]


_VARIABLE_SECTIONS = {
    "math": "_F_MATH",
    "treasury": "_F_TREASURY",
    "clamp_checks": "_F_CLAMP",
    "available": "_F_AVAILABLE",
    "available_flags": "_F_AVAILABLE",
    "scripted": "_F_SCRIPTED",
    "var_tooltips": "_F_VAR_TOOLTIP",
    "missing": "_F_MISSING",
    "flag_syntax": "_F_FLAG_SYNTAX",
}


def variable_scan(
    path,
    section: str,
    mod_path,
    *,
    ai_categories=frozenset(),
    flagged_names=frozenset(),
    backing=None,
):
    """One section of the variables validator's shared scan of a single file."""
    import validate_variables

    flag = _VARIABLE_SECTIONS[section]
    args: tuple = (
        str(path),
        str(mod_path),
        getattr(validate_variables, flag),
        ai_categories,
        flagged_names,
        backing or {},
        {},
        frozenset(),
    )
    return getattr(validate_variables._scan_shared_file(args), section)


def collecting_validator(cls):
    """Wrap a Validator so `_report` appends to `.collected` instead of printing."""

    class _Collecting(cls):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.collected = []
            self.last_severity = None

        def _report(self, results, ok_msg, fail_msg, severity=None, category=""):
            self.collected.extend(results)
            self.last_severity = severity

    return _Collecting


def fake_decisions_validator(*args, **kwargs):
    import validate_decisions as V

    return collecting_validator(V.Validator)(*args, **kwargs)


def decision_factory(body, basename="X.txt"):
    import validate_decisions as V

    return V.DecisionFactory(body, source_path=basename)


def event_block(event_id, *fields, kind="country_event"):
    """One event definition: the id on line 2, then one line per field.

    `event_id=None` leaves the id out. A multi-line field carries its own tabs
    after the first line.
    """
    lines = (f"id = {event_id}",) * (event_id is not None) + fields
    return f"{kind} = {{\n" + "".join(f"\t{line}\n" for line in lines) + "}\n"


def only_block(script, name):
    """The body of the single `name = { ... }` statement directly in `script`."""
    blocks = [body for key, _, body in iter_statements(script) if key == name]
    assert len(blocks) == 1 and blocks[0] is not None, name
    return blocks[0]


def decisions_results_for(factories, monkeypatch, check="validate_missing_log"):
    """Run a `validate_decisions.Validator` check on `factories`; return its results.

    Bound to validate_decisions only — use `collecting_validator` for other validators.
    """
    import validate_decisions as V

    validator = fake_decisions_validator("/tmp")
    # Some checks pass `lowercase=` explicitly, so the stub must accept it.
    monkeypatch.setattr(
        V, "parse_all_decision_factories", lambda mod_path, lowercase=False: factories
    )
    getattr(validator, check)()
    return validator.collected


def issue_dict(severity, file="a.txt", line=1, message="m", category="c"):
    return {
        "severity": severity,
        "category": category,
        "message": message,
        "file": file,
        "line": line,
    }


def make_issue(**overrides):
    fields = {
        "severity": Severity.ERROR,
        "category": "missing_key",
        "message": "key FOO not found",
        "file": "events/MD_x.txt",
        "line": 212,
        "validator": "events",
    }
    fields.update(overrides)
    return Issue(**fields)


class _UnreadableHTTPError(urllib.error.HTTPError):
    def read(self, *_args, **_kwargs):
        raise OSError("response stream already consumed")


def http_error(code: int, body: bytes | None = b"denied"):
    error_type = _UnreadableHTTPError if body is None else urllib.error.HTTPError
    return error_type(
        "https://api.github.invalid",
        code,
        "err",
        HTTPMessage(),
        io.BytesIO(body or b""),
    )


def dds_header(
    magic: int,
    flags: int,
    height: int,
    width: int,
    linear_size: int,
    pixel_format: bytes,
    caps: int,
    mip_count: int = 0,
) -> bytes:
    return (
        struct.pack("<8I", magic, 124, flags, height, width, linear_size, 0, mip_count)
        + bytes(44)
        + pixel_format
        + struct.pack("<I", caps)
        + bytes(16)
    )


def dds_stub(width: int, height: int) -> bytes:
    """A DDS header that carries a size and nothing else."""
    header = bytearray(128)
    header[0:4] = b"DDS "
    struct.pack_into("<II", header, 12, height, width)
    return bytes(header)


# A unit square of two triangles with normals, tangents and UVs, for mesh_bytes.
MESH_QUAD = {
    "p": [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]],
    "tri": [0, 1, 2, 0, 2, 3],
    "n": [[0, 0, 1]] * 4,
    "ta": [[1, 0, 0, 1]] * 4,
    "u0": [[0, 0], [1, 0], [1, 1], [0, 1]],
}


def mesh_plate(cells=23, spike=True, offset=(0.0, 0.0, 0.0), **extra) -> dict:
    """A mesh_bytes part: a flat plate of 2 * cells^2 triangles, optionally with a thin spike."""
    import numpy as np

    side = np.arange(cells + 1, dtype=float)
    x, y = np.meshgrid(side, side)
    points = np.c_[x.ravel(), y.ravel(), np.zeros(x.size)]
    corner = np.arange(cells * (cells + 1)).reshape(cells, cells + 1)[:, :-1].ravel()
    first = np.c_[corner, corner + 1, corner + cells + 2]
    second = np.c_[corner, corner + cells + 2, corner + cells + 1]
    triangles = np.vstack([first, second])
    if spike:
        tip = len(points)
        points = np.vstack([points, [[5, 5, 0], [5.2, 5, 0], [5.1, 5, 12]]])
        triangles = np.vstack([triangles, [[tip, tip + 1, tip + 2]]])
    count = len(points)
    part = {
        "p": points + np.asarray(offset, float),
        "tri": triangles,
        "n": [[0, 0, 1]] * count,
        "ta": [[1, 0, 0, 1]] * count,
        "u0": points[:, :2] / cells,
    }
    return {**part, **extra}


def mesh_bytes(*parts, joints: int = 0) -> bytes:
    """A binary `.mesh` with one shape per part, for the model tool tests.

    A part maps `p` and `tri` to arrays, and optionally `n`, `ta`, `u0`, `ix`,
    `w` and `shader`. `joints` adds a skeleton of that size to every shape.
    """
    import numpy as np
    import pdx_mesh

    root = pdx_mesh.Node("", 0)
    root.props["pdxasset"] = ("i", np.array([1, 0], "<i4"))
    top = pdx_mesh.Node("object", 1)
    root.children.append(top)
    for number, part in enumerate(parts):
        shape = pdx_mesh.Node(f"shape{number}", 2)
        mesh = pdx_mesh.Node("mesh", 3)
        for name in ("p", "n", "ta", "u0"):
            if name in part:
                mesh.props[name] = ("f", np.asarray(part[name], "<f4").ravel())
        mesh.props["tri"] = ("i", np.asarray(part["tri"], "<i4").ravel())
        material = pdx_mesh.Node("material", 4)
        shader = part.get("shader", "PdxMeshAdvanced").encode() + b"\0"
        material.props["shader"] = ("s", [shader])
        mesh.children.append(material)
        if "ix" in part:
            skin = pdx_mesh.Node("skin", 4)
            skin.props["bones"] = ("i", np.array([part.get("bones", 4)], "<i4"))
            skin.props["ix"] = ("i", np.asarray(part["ix"], "<i4").ravel())
            skin.props["w"] = ("f", np.asarray(part["w"], "<f4").ravel())
            mesh.children.append(skin)
        shape.children.append(mesh)
        if joints:
            skeleton = pdx_mesh.Node("skeleton", 3)
            for joint in range(joints):
                node = pdx_mesh.Node(f"joint{joint}", 4)
                node.props["ix"] = ("i", np.array([joint], "<i4"))
                if joint:
                    node.props["pa"] = ("i", np.array([0], "<i4"))
                skeleton.children.append(node)
            shape.children.append(skeleton)
        top.children.append(shape)
    return pdx_mesh.write(root)


def mesh_root(*parts, joints: int = 0):
    """`mesh_bytes` parsed back into a pdx_mesh tree."""
    import pdx_mesh

    return pdx_mesh.parse(mesh_bytes(*parts, joints=joints))


def with_material(root, **textures):
    """Set material texture slots (diff, n, spec) on every part of `root`."""
    import pdx_mesh

    for part in pdx_mesh.mesh_parts(root):
        material = part.mesh.child("material")
        for slot, name in textures.items():
            material.props[slot] = ("s", [name.encode() + b"\0"])
    return root


def review_checks(open_edges, share, stretch=0.20, **weight) -> dict:
    """What `mesh_review.gate` reads about one mesh, for the model tool tests."""
    return {
        "open_edge_length": open_edges,
        "intersection_share": share,
        "uv_stretch": stretch,
        "triangles": 1000,
        "gpu_vertices": 600,
        "vertices_per_triangle": 0.6,
        "duplicate_faces": 0,
        "inverted_faces": 0,
        "uv_coverage": 0.5,
        **weight,
    }


def rigid_part() -> dict:
    """A small plate skinned to bone 1 with full weight on every vertex."""
    plate = mesh_plate(cells=2, spike=False)
    count = len(plate["p"])
    return {**plate, "ix": [[1, -1, -1, -1]] * count, "w": [[1, 0, 0, 0]] * count}


def dds_texture(width, height, fourcc=b"DXT1", mipmaps=1, body=b"", bits=32) -> bytes:
    """A DDS file: a legacy header for the size, format and level count, then `body`.

    An empty `fourcc` makes an uncompressed texture of `bits` per texel.
    """
    head = bytearray(128)
    head[0:4] = b"DDS "
    flags = 0x1007 | (0x20000 if mipmaps > 1 else 0)
    struct.pack_into("<II", head, 4, 124, flags)
    struct.pack_into("<II", head, 12, height, width)
    struct.pack_into("<I", head, 28, mipmaps if mipmaps > 1 else 0)
    struct.pack_into("<I", head, 76, 32)
    if fourcc:
        struct.pack_into("<I", head, 80, 4)
        head[84:88] = fourcc
    else:
        alpha = 0xFF000000 if bits == 32 else 0
        struct.pack_into("<I", head, 80, 0x41 if alpha else 0x40)
        struct.pack_into("<I", head, 88, bits)
        struct.pack_into("<4I", head, 92, 0xFF0000, 0xFF00, 0xFF, alpha)
    struct.pack_into("<I", head, 108, 0x1000 | (0x400008 if mipmaps > 1 else 0))
    return bytes(head) + body


def load_tool_module(
    relative_path: str, *, module_name: str | None = None, register: bool = False
) -> ModuleType:
    path = Path(__file__).resolve().parents[1] / relative_path
    name = module_name or f"_tool_test_{path.stem.replace('-', '_')}"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    if register:
        sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def write_text(path: Path, content: str) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(content)
    return path


def write_under(root: Path, relative_path: str, content: str) -> Path:
    return write_text(root / relative_path, content)


def write_under_str(root: Path, relative_path: str, content: str) -> str:
    return str(write_under(root, relative_path, content))


def write_tree(root: Path, files: dict) -> Path:
    """Write `{relative path: content}` under root."""
    for relative_path, content in files.items():
        write_under(root, relative_path, content)
    return root


def broken_symlink(path: Path) -> str:
    """A listed file whose read raises, or a skip where symlinks are unavailable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(str(path.parent / "no_such_target"), str(path))
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable on this platform")
    return str(path)


def write_focus_file(root: Path, content: str) -> Path:
    return write_under(root, "common/national_focus/test.txt", content)


def write_yml(root: Path, name: str, value_line: str) -> str:
    """One English localisation entry in a file that starts with a BOM."""
    return write_under_str(root, name, f"﻿l_english:\n {value_line}\n")


def read_text(path: Path) -> str:
    with path.open(encoding="utf-8", newline="") as handle:
        return handle.read()


def write_slug_json(base: Path, slug: str, issues: list) -> None:
    write_text(Path(base) / f"{slug}.json", json.dumps(issues))


def write_log(artifact_dir: Path, slug: str, content: str) -> None:
    write_text(Path(artifact_dir) / f"validation-{slug}.log", content)


def write_sidecar(artifact_dir: Path, slug: str, issues: list) -> None:
    write_text(Path(artifact_dir) / f"validation-{slug}.json", json.dumps(issues))


def make_results_tree(tmp_path: Path, specs: dict) -> Path:
    """Create a validation-results tree matching `specs`.

    `specs` is a dict like:
      {
          "events": {
              "log": "...",
              "issues": [{"severity": "error", ...}],
          },
      }
    """
    root = Path(tmp_path) / "validation-results"
    root.mkdir(parents=True, exist_ok=True)
    for slug, data in specs.items():
        sub = root / f"validation-{slug}-results"
        sub.mkdir(parents=True, exist_ok=True)
        if "log" in data:
            write_log(sub, slug, data["log"])
        if "issues" in data:
            write_sidecar(sub, slug, data["issues"])
    return root
