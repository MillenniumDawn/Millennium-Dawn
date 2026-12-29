"""Synthetic detail and contact regressions through the model optimizer CLI."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

import optimise_models
import pdx_mesh
from shared.suite import MESH_QUAD, dds_texture, mesh_bytes, mesh_root


def _json(path, data):
    with path.open("w", encoding="utf-8", newline="") as file:
        json.dump(data, file)
    return path


def _quad(left=0, bottom=0, right=1, top=1, z=0):
    values = (z, z) if isinstance(z, (int, float)) else z
    return {
        **MESH_QUAD,
        "p": [
            [left, bottom, values[0]],
            [right, bottom, values[1]],
            [right, top, values[1]],
            [left, top, values[0]],
        ],
    }


def _fixture(tmp_path, source, candidate, *, region=None, layers=None):
    paths = tmp_path / "before.mesh", tmp_path / "after.mesh"
    for path, parts in zip(paths, (source, candidate)):
        path.write_bytes(mesh_bytes(*parts) if isinstance(parts, list) else parts)
    views = _json(tmp_path / "views.json", {"direct": [180, 0]})
    regions = _json(
        tmp_path / "regions.json", {"detail": {"views": ["direct"], **(region or {})}}
    )
    args = [
        "detail",
        *map(str, paths),
        "--regions",
        str(regions),
        "--stress-views",
        str(views),
        "--size",
        "64",
    ]
    if layers is not None:
        args.extend(["--layers", str(_json(tmp_path / "layers.json", layers))])
        if layers.get("pairs"):
            args.append("--depth")
    return args


def _run(args, capsys):
    assert optimise_models.main(args) == 0
    return json.loads(capsys.readouterr().out)


def _detail(report, *, sample=0, state="off"):
    return report["frames"][sample]["attachment_states"][state]["direct"]["detail"][
        "comparisons"
    ]["candidate"]


def _layer_spec():
    return {
        "groups": {
            "front": {"source": {"0": "all"}, "candidate": {"0": "all"}},
            "back": {"source": {"1": "all"}, "candidate": {"1": "all"}},
        },
        "pairs": [["front", "back"]],
    }


@pytest.mark.parametrize("defect", ["slit", "rim", "bar"])
def test_small_static_details_show_the_direction_of_change(defect, tmp_path, capsys):
    if defect == "slit":
        source = [
            _quad(right=0.496),
            _quad(left=0.504),
            _quad(0.496, 0, 0.504, 0.41),
            _quad(0.496, 0.59, 0.504),
        ]
        candidate = [_quad()]
        bounds = [0.43, 0.37, 0, 0.57, 0.63, 0]
    elif defect == "rim":
        source = [_quad(), _quad(0.496, 0.41, 0.504, 0.59, 0.012)]
        candidate = [_quad()]
        bounds = [0.43, 0.37, 0, 0.57, 0.63, 0]
    else:
        source = [_quad(right=0.4), _quad(0.41, 0.41, 0.425, 0.7)]
        candidate = [_quad(right=0.4)]
        bounds = [0.35, 0.35, 0, 0.5, 0.75, 0]
    args = _fixture(tmp_path, source, candidate, region={"bounds": bounds})
    detail = _detail(_run(args, capsys))
    assert detail["status"] == "repeatable_samples"
    assert detail["changed_regions"]
    if defect == "slit":
        assert detail["pixels_gained"] > 0
        assert detail["source_gaps"]["horizontal"]["count"] > 0
        assert detail["compared_gaps"]["horizontal"]["count"] == 0
    elif defect == "rim":
        assert detail["pixels_gained"] == detail["pixels_lost"] == 0
        assert detail["first_depth_changed"] > 0
        assert detail["edge_changes"]["horizontal"]["depth"]["lost"] > 0
    else:
        assert (
            detail["pixels_lost"] > 0 and detail["signed_area_change_model_units2"] < 0
        )


@pytest.mark.parametrize("has_visible_crop", [False, True])
def test_worst_summary_prefers_sampled_crops(has_visible_crop, tmp_path, capsys):
    outside = {"views": ["direct"], "bounds": [2, 2, 0, 3, 3, 0]}
    args = _fixture(tmp_path, [_quad()], [_quad()], region=outside)
    if has_visible_crop:
        _json(
            tmp_path / "regions.json",
            {"detail": outside, "visible": {"views": ["direct"]}},
        )
    report = _run(args, capsys)
    finding = _detail(report)
    assert finding["status"] == "not_sampled"
    assert finding["coverage"]["source"]["projected_samples"] == 0
    summary = report["worst_by_affected_samples"]["candidate"]
    assert summary["region"] == ("visible" if has_visible_crop else "detail")
    assert summary["status"] == (
        "no_sampled_change" if has_visible_crop else "not_sampled"
    )
    assert summary["unsampled_crops"] == 1 and summary["sampled_crops"] == int(
        has_visible_crop
    )
    assert all(
        bool(row["visible_samples"]) == has_visible_crop
        for row in summary["coverage"].values()
    )


def test_worst_summary_prefers_incomplete_mapping_when_counts_tie(tmp_path, capsys):
    args = _fixture(
        tmp_path,
        [_quad(), _quad(z=-0.05)],
        [_quad()],
        layers={"groups": {"target": {"source": {"0": "all", "1": "all"}}}},
    )
    _json(
        tmp_path / "regions.json",
        {
            "clean": {"views": ["direct"]},
            "incomplete": {"views": ["direct"], "group": "target"},
        },
    )
    report = _run(args, capsys)
    crops = report["frames"][0]["attachment_states"]["off"]["direct"]
    clean, incomplete = (crop["comparisons"]["candidate"] for crop in crops.values())
    assert clean["affected_samples"] == incomplete["affected_samples"] == 0
    assert clean["status"] == "no_sampled_change"
    assert incomplete["status"] == "incomplete_focus_mapping"
    summary = report["worst_by_affected_samples"]["candidate"]
    assert summary["region"] == "incomplete"
    assert summary["status"] == "incomplete_focus_mapping"
    assert summary["sampled_crops"] == 2


# Axis, focused panel bounds, neighboring panel bounds, outline box on the focus.
_FOCUSED_EDGE_CASES = {
    "right": ("horizontal", {"left": 0.5}, {"right": 0.5}, [32, 4, 33, 60]),
    "left": ("horizontal", {"right": 0.5}, {"left": 0.5}, [31, 4, 32, 60]),
    "below": ("vertical", {"top": 0.5}, {"bottom": 0.5}, [4, 32, 60, 33]),
    "above": ("vertical", {"bottom": 0.5}, {"top": 0.5}, [4, 31, 60, 32]),
}


def _panel_comparison(tmp_path, capsys, panels, target, neighbor):
    args = _fixture(
        tmp_path,
        [*panels, _quad(**neighbor, z=0.002)],
        [*panels, _quad(**neighbor, z=0.0035)],
        region={"group": "target"},
        layers={"groups": {"target": {"source": {target: "all"}}}},
    )
    return _detail(_run(args, capsys))


@pytest.mark.parametrize(
    "axis, target, neighbor, box", _FOCUSED_EDGE_CASES.values(), ids=_FOCUSED_EDGE_CASES
)
def test_edge_changes_mark_the_focused_endpoint(
    axis, target, neighbor, box, tmp_path, capsys
):
    finding = _panel_comparison(tmp_path, capsys, [_quad(**target)], "0", neighbor)
    assert finding["first_depth_changed"] == 0
    count = finding["edge_changes"][axis]["depth"]["gained"]
    assert finding["affected_samples"] == count == 56
    assert finding["changed_regions"] == [{"samples": count, "box": box}]
    assert finding["outside_visible_focus_affected_samples"] == 0
    assert finding["status"] == "repeatable_samples"


def test_edge_changes_between_unrelated_panels_are_excluded(tmp_path, capsys):
    unchanged = [_quad(right=0.25), _quad(left=0.75)]
    finding = _panel_comparison(
        tmp_path, capsys, unchanged, "1", {"left": 0.25, "right": 0.65}
    )
    assert finding["source_covered"] == finding["compared_covered"] > 0
    assert (
        finding["outside_visible_focus_affected_samples"]
        == finding["edge_changes"]["horizontal"]["depth"]["gained"]
        > 0
    )
    assert finding["affected_samples"] == 0
    assert finding["status"] == "no_sampled_change"


_HIDDEN_FOCUS_CASES = {
    "occluded": (_quad(z=0.1), _quad(z=0.2), _quad()),
    "backface_only": (_quad(), _quad(), {**_quad(z=0.1), "tri": [2, 1, 0, 3, 2, 0]}),
    "unresolved": (_quad(), _quad(), _quad()),
}


@pytest.mark.parametrize("reason", _HIDDEN_FOCUS_CASES)
def test_focus_reports_why_quads_were_never_visible(reason, tmp_path, capsys):
    before, after, target = _HIDDEN_FOCUS_CASES[reason]
    args = _fixture(
        tmp_path,
        [before, target],
        [after, target],
        region={"group": "target"},
        layers={"groups": {"target": {"source": {"1": "all"}}}},
    )
    finding = _detail(_run(args, capsys))
    assert finding["status"] == "not_sampled" and finding["affected_samples"] == 0
    for row in finding["coverage"].values():
        assert row["visible_samples"] == 0
        assert row[f"{reason}_samples"] == row["projected_samples"] > 0
    if reason == "occluded":
        assert finding["outside_visible_focus_affected_samples"] > 0


@pytest.mark.parametrize("occluded", [False, True])
def test_visible_focus_loss_remains_observable(occluded, tmp_path, capsys):
    candidate = [_quad(z=0.1), _quad()] if occluded else [_quad(z=-0.1)]
    args = _fixture(
        tmp_path,
        [_quad(z=-0.1), _quad()],
        candidate,
        region={"group": "target"},
        layers={"groups": {"target": {"source": {"1": "all"}}}},
    )
    finding = _detail(_run(args, capsys))
    assert finding["source_covered"] == finding["pixels_lost"] > 0
    assert finding["compared_covered"] == 0 and finding["affected_samples"] > 0
    coverage = finding["coverage"]["compared"]
    assert bool(coverage["occluded_samples"]) == occluded
    assert finding["focus_mapping_complete"] is occluded
    assert finding["status"] == (
        "repeatable_samples" if occluded else "incomplete_focus_mapping"
    )


def test_subpixel_edge_shift_only_requests_another_sample(tmp_path, capsys):
    args = _fixture(
        tmp_path,
        [_quad()],
        [_quad(right=0.996)],
        region={"bounds": [0, 0, 0, 1, 1, 0], "padding": 0.1},
    )
    detail = _detail(_run(args, capsys))
    assert detail["pixels_lost"] > 0
    assert detail["status"] == "resample_only"
    assert detail["phase_check"]["shifted_affected_samples"] == 0
    assert detail["finer_grid"]["size"] == 128


def test_layer_order_swap_is_observable_at_identical_coverage(tmp_path, capsys):
    before = [_quad(z=0.012), _quad()]
    after = [_quad(), _quad(z=0.012)]
    args = _fixture(tmp_path, before, after, layers=_layer_spec())
    detail = _detail(_run(args, capsys))
    layer = detail["layer_contacts"][0]
    assert (
        detail["pixels_lost"]
        == detail["pixels_gained"]
        == detail["first_depth_changed"]
        == 0
    )
    assert layer["visible_order_reversal"] > 3000
    assert layer["source"]["signed_gap_min_median_max"][1] < 0
    assert layer["compared"]["signed_gap_min_median_max"][1] > 0
    assert layer["source"]["hit_examples"][0]["first"]["draw"] == "0"
    assert layer["source"]["hit_examples"][0]["next"]["draw"] == "1"
    assert layer["compared"]["hit_examples"][0]["first"]["draw"] == "1"


@pytest.mark.parametrize(
    "case", ["new_contact", "opening", "unrelated", "hidden_focus", "hidden_contact"]
)
def test_focused_layer_pair_changes_include_only_exposed_relevant_contact(
    case, tmp_path, capsys
):
    layers = _layer_spec()
    # The visible piece of the back group is separated by a gap, so this comparison
    # has no opaque edge change to substitute for contact under the front panel.
    panels = [_quad(right=0.5), _quad(left=0.55)]
    focus = "back"
    if case == "unrelated":
        layers["groups"]["other"] = {"source": {"2": "all"}}
        focus = "other"
    elif case != "hidden_focus":
        for assignment in layers["groups"]["back"].values():
            assignment["2"] = "all"
    if case == "hidden_contact":
        panels.append(_quad(right=0.5, z=0.05))
    near, far = 0.0026, 0.003
    source, candidate = (near, far) if case == "opening" else (far, near)
    args = _fixture(
        tmp_path,
        [_quad(right=0.5, z=source), *panels],
        [_quad(right=0.5, z=candidate), *panels],
        region={"group": focus},
        layers=layers,
    )
    finding = _detail(_run(args, capsys))
    layer = finding["layer_contacts"][0]
    event = "opening" if case == "opening" else "new_visible_contact"
    count = layer[event]
    assert count == (0 if case == "hidden_contact" else 1568)
    assert finding["first_depth_changed"] == 0
    if case in ("new_contact", "opening"):
        assert finding["status"] == "repeatable_samples"
        assert finding["affected_samples"] == count
        assert finding["outside_visible_focus_affected_samples"] == 0
    else:
        assert finding["status"] == (
            "not_sampled" if case == "hidden_focus" else "no_sampled_change"
        )
        assert finding["affected_samples"] == 0
        assert finding["outside_visible_focus_affected_samples"] == count
    if case == "hidden_contact":
        assert layer["compared"]["occluded_near"] == 1568


@pytest.mark.parametrize("crosses", [True, False])
def test_explicit_occluder_hides_contact_without_altering_geometry(
    crosses, tmp_path, capsys
):
    before = [_quad(), _quad(z=(-0.1, 0.1) if crosses else 0)]
    args = _fixture(tmp_path, before, before, layers=_layer_spec())
    cover = tmp_path / "cover.mesh"
    cover.write_bytes(mesh_bytes(_quad(z=0.5)))
    args.extend(["--attachment", f"cover={cover}", "--attachments", "both"])
    report = _run(args, capsys)
    open_view, covered = (
        _detail(report, state=state)["layer_contacts"][0]["source"]
        for state in ("off", "on")
    )
    assert open_view["visible_near"] > 0 and open_view["occluded_near"] == 0
    assert covered["visible_near"] == 0 and covered["occluded_near"] > 0
    if crosses:
        assert open_view["intersection_segments"]["by_visibility"] == {"visible": 2}
        assert covered["intersection_segments"]["by_visibility"] == {"occluded": 2}
    else:
        assert open_view["intersection_segments"]["examined_segments"] == 0


def test_reversed_winding_has_real_geometry_under_the_culled_gap(tmp_path, capsys):
    args = _fixture(tmp_path, [_quad()], [{**_quad(), "tri": [2, 1, 0, 3, 2, 0]}])
    detail = _detail(_run(args, capsys))
    assert detail["newly_backface_only"] == detail["pixels_lost"] > 0


def test_ungrouped_crop_keeps_culling_changes_outside_the_visible_mask(
    tmp_path, capsys
):
    visible = _quad(right=0.45)
    reversed = {**_quad(left=0.55), "tri": [2, 1, 0, 3, 2, 0]}
    args = _fixture(tmp_path, [visible, reversed], [visible])
    finding = _detail(_run(args, capsys))
    assert finding["source_covered"] == finding["compared_covered"] > 0
    assert finding["affected_samples"] == finding["no_longer_backface_only"] > 0
    assert finding["status"] == "repeatable_samples"


def test_below_band_occluder_does_not_count_as_exposed_contact(tmp_path, capsys):
    before = [_quad(), _quad()]
    args = _fixture(tmp_path, before, before, layers=_layer_spec())
    cover = tmp_path / "cover.mesh"
    cover.write_bytes(mesh_bytes(_quad(z=0.0001)))
    args.extend(["--attachment", f"cover={cover}", "--attachments", "on"])
    layer = _detail(_run(args, capsys), state="on")["layer_contacts"][0]["source"]
    assert layer["occluded_near"] > 3000 and layer["visible_near"] == 0


def test_opening_preserves_coverage_and_keeps_inherited_control_separate(
    tmp_path, capsys
):
    source = [_quad(), _quad()]
    candidate = [_quad(), _quad(z=-0.025)]
    args = _fixture(tmp_path, source, candidate, layers=_layer_spec())
    args.extend(["--control", f"shipping={tmp_path / 'before.mesh'}"])
    report = _run(args, capsys)
    findings = report["frames"][0]["attachment_states"]["off"]["direct"]["detail"][
        "comparisons"
    ]
    assert findings["shipping"]["status"] == "no_sampled_change"
    candidate = findings["candidate"]
    assert candidate["layer_contacts"][0]["opening"] > 3000
    assert candidate["pixels_gained"] == candidate["pixels_lost"] == 0


def test_detects_normal_and_explicit_diffuse_changes_and_writes_matched_pngs(tmp_path):
    source = [_quad()]
    candidate = [{**_quad(), "n": [[1, 0, 0]] * 4}]
    args = _fixture(tmp_path, source, candidate)
    for label, color in (("source", "red"), ("candidate", "blue")):
        path = tmp_path / f"{label}.png"
        Image.new("RGB", (2, 2), color).save(path)
        args.extend(["--diffuse", f"{label}:0={path}"])
    output = tmp_path / "evidence"
    args.extend(["--output", str(output)])
    actual = subprocess.run(
        [sys.executable, str(Path(optimise_models.__file__)), *args],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    report = json.loads(actual.stdout)
    finding = _detail(report)
    assert finding["surface_normal_changed"] == finding["diffuse_color_changed"] > 0
    assert json.loads((output / "report.json").read_text(encoding="utf-8")) == report
    with Image.open(output / "rest/off/direct/map/source.png") as image:
        assert image.size == (96, 96)
    with Image.open(output / "rest/off/direct/detail/candidate.png") as image:
        assert image.size == (64, 64)


# Texture size, UV to wrap, expected texel at (x, y).
_REPEAT_DIFFUSE_CASES = {
    "negative_u_at_edge": ((3, 7), (-1e-17, 0.25), (0, 1)),
    "negative_v_at_edge": ((3, 7), (0.5, -1e-17), (1, 0)),
    "single_column": ((1, 7), (-1e-17, 0.25), (0, 1)),
    "single_row": ((3, 1), (0.5, -1e-17), (1, 0)),
    "inside_tile": ((3, 7), (0.5, 0.75), (1, 5)),
    "just_below_tile_edge": ((3, 7), (-1e-6, -1e-6), (2, 6)),
    "negative_tiles": ((3, 7), (-2.5, -3.125), (1, 6)),
}


@pytest.mark.parametrize(
    "size, uv, texel", _REPEAT_DIFFUSE_CASES.values(), ids=_REPEAT_DIFFUSE_CASES
)
def test_diffuse_uv_wrap_samples_expected_texel(size, uv, texel, tmp_path, capsys):
    center = [(index + 0.5) / dimension for index, dimension in zip(texel, size)]
    source = {**_quad(), "u0": [uv] * 4}
    candidate = {**_quad(), "u0": [center] * 4}
    args = _fixture(tmp_path, [source], [candidate])
    width, height = size
    texture = tmp_path / "distinct_texels.png"
    image = Image.new("RGB", size)
    image.putdata([(64 * x, 36 * y, 0) for y in range(height) for x in range(width)])
    image.save(texture)
    args.extend(
        ["--diffuse", f"source:0={texture}", "--diffuse", f"candidate:0={texture}"]
    )

    assert _detail(_run(args, capsys))["diffuse_color_changed"] == 0


@pytest.mark.parametrize("image_error", ["unsupported_fourcc", "pillow_size_limit"])
def test_diffuse_decode_failures_name_the_image_and_write_nothing(
    image_error, tmp_path, monkeypatch
):
    args = _fixture(tmp_path, [_quad()], [_quad()])
    if image_error == "unsupported_fourcc":
        texture = tmp_path / "legacy-float.dds"
        # Legacy D3DFMT_A16B16G16R16F with one 64-bit-per-texel level.
        texture.write_bytes(
            dds_texture(4, 4, fourcc=(113).to_bytes(4, "little"), body=bytes(4 * 4 * 8))
        )
        message = "Unimplemented pixel format 113"
    else:
        texture = tmp_path / "large.png"
        Image.new("RGB", (4, 4)).save(texture)
        monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 4)
        message = "decompression bomb"
    output = tmp_path / "unused"
    with pytest.raises(
        SystemExit, match=f"cannot decode diffuse preview.*{message}"
    ) as error:
        optimise_models.main(
            [*args, "--output", str(output), "--diffuse", f"source:0={texture}"]
        )
    assert str(texture) in str(error.value)
    assert not output.exists()


def _motion(tmp_path):
    clip = pdx_mesh.Node("", 0)
    info, samples = pdx_mesh.Node("info", 1), pdx_mesh.Node("samples", 1)
    info.props["sa"] = ("i", [2])
    clip.children = [info, samples]
    for i in range(2):
        joint = pdx_mesh.Node(f"joint{i}", 2)
        for name, values in {"s": [1], "t": [0, 0, 0], "q": [0, 0, 0, 1]}.items():
            joint.props[name] = ("f", values)
        joint.props["sa"] = ("s", [b"t"] if i else [b""])
        info.children.append(joint)
    samples.props["t"] = ("f", [0, 0, 0, -0.07, 0, 0])
    path = tmp_path / "motion.anim"
    path.write_bytes(pdx_mesh.write(clip))
    return path


def _digits(added):
    parts = []
    for joint, quad in enumerate(
        [_quad(right=0.44 + added, z=0.01), _quad(left=0.55, z=0.01)]
    ):
        parts.append({**quad, "ix": [[joint, -1, -1, -1]] * 4, "w": [[1, 0, 0, 0]] * 4})
    # Static backing prevents the slit from appearing in the whole opaque mask.
    root = mesh_root(*parts, _quad(), joints=2)
    for part in pdx_mesh.mesh_parts(root):
        for joint in part.shape.child("skeleton").children:
            joint.props["tx"] = ("f", np.eye(4, dtype="<f4")[:, :3].ravel())
    return pdx_mesh.write(root)


def test_posed_landmarks_measure_a_finger_gap_even_with_a_backing_plate(
    tmp_path, capsys
):
    layers = {
        "groups": {
            "digits": {
                "source": {"0": "all", "1": "all"},
                "candidate": {"0": "all", "1": "all"},
            },
            "backing": {"source": {"2": "all"}},
        },
        "pairs": [["digits", "backing"]],
    }
    args = _fixture(
        tmp_path,
        _digits(0),
        _digits(0.12),
        region={"group": "digits", "vertices": {"0": "all", "1": "all"}},
        layers=layers,
    )
    args.extend(["--clip", str(_motion(tmp_path)), "--sample", "0", "--sample", "1"])
    report = _run(args, capsys)
    a, b = _detail(report), _detail(report, sample=1)
    assert (
        a["source_gaps"]["horizontal"]["width_min_median_max_px"][0]
        > b["source_gaps"]["horizontal"]["width_min_median_max_px"][0]
        > 0
    )
    assert (
        a["compared_gaps"]["horizontal"]["count"]
        == b["compared_gaps"]["horizontal"]["count"]
        == 0
    )
    assert report["clip"]["coverage"] == "explicit_samples_only"
    assert report["worst_by_affected_samples"]["candidate"]["view"] == "direct"


def test_ambiguous_automatic_face_mapping_is_reported(tmp_path, capsys):
    source = [_quad(), _quad(z=0.01)]
    duplicate = {**_quad(), "tri": [*MESH_QUAD["tri"], *MESH_QUAD["tri"]]}
    layers = _layer_spec()
    del layers["groups"]["front"]["candidate"]
    args = _fixture(tmp_path, source, [duplicate, _quad(z=0.01)], layers=layers)
    report = _run(args, capsys)
    assert (
        report["frames"][0]["layer_mapping"]["candidate"]["front"]["ambiguous_faces"]
        == 2
    )


@pytest.mark.parametrize(
    "invalid, message",
    [
        (["--sample", "1"], "needs --clip"),
        (["--attachments", "on"], "need at least one"),
        (["--depth"], "at least one layer pair"),
    ],
)
def test_invalid_review_does_not_create_output(invalid, message, tmp_path):
    args = _fixture(tmp_path, [_quad()], [_quad()])
    output = tmp_path / "unused"
    with pytest.raises(SystemExit, match=message):
        optimise_models.main([*args, "--output", str(output), *invalid])
    assert not output.exists()


_NAME_COLLISIONS = {
    "reserved_thumbnail": ("--regions", '{"Map": {}}', "reserved name 'Map'"),
    "case_alias_region": (
        "--regions",
        '{"Edge": {}, "edge": {}}',
        "duplicate name 'edge'",
    ),
    "repeated_json_key": (
        "--regions",
        '{"edge": {"padding": 0.1, "padding": 0.2}}',
        "duplicate JSON key 'padding'",
    ),
    "implicit_view": ("--stress-views", '{"Front": [180, 0]}', "reserved name 'Front'"),
    "case_alias_extra_view": (
        "--stress-views",
        '{"Tilt": [180, 0], "tilt": [180, 0]}',
        "duplicate name 'tilt'",
    ),
    "device_directory": ("--regions", '{"AUX": {}}', "reserved name 'AUX'"),
    "device_filename": ("--control", ("lPt1",), "reserved name 'lPt1'"),
    "source_control": ("--control", ("Source",), "reserved name 'Source'"),
    "candidate_control": ("--control", ("Candidate",), "reserved name 'Candidate'"),
    "case_alias_controls": ("--control", ("Shipping", "shipping"), "unique LABEL=PATH"),
    "case_alias_attachments": ("--attachment", ("Cover", "cover"), "unique LABEL=PATH"),
    "case_alias_diffuse": ("--diffuse", ("Source:0", "source:0"), "unique LABEL=PATH"),
}


@pytest.mark.parametrize(
    "flag, values, message", _NAME_COLLISIONS.values(), ids=_NAME_COLLISIONS
)
def test_review_output_names_are_unique_on_case_insensitive_filesystems(
    flag, values, message, tmp_path
):
    args = _fixture(tmp_path, [_quad()], [_quad()])
    output = tmp_path / "unused"
    if isinstance(values, str):
        path = tmp_path / "conflicting-names.json"
        path.write_bytes(values.encode("utf-8"))
        extra = [flag, str(path)]
    else:
        extra = [arg for value in values for arg in (flag, f"{value}={args[1]}")]
    with pytest.raises(SystemExit, match=message):
        optimise_models.main([*args, "--output", str(output), *extra])
    assert not output.exists()


@pytest.mark.parametrize(
    "version, selector, message",
    [
        ("source", {}, "has no face selectors for 'source'"),
        ("source", {"0": []}, "empty face selector.*'source' draw '0'"),
        ("candidate", {"0": []}, "empty face selector.*'candidate' draw '0'"),
    ],
)
def test_empty_explicit_focus_assignments_are_rejected(
    version, selector, message, tmp_path
):
    source = {"source": {"0": "all"}}
    args = _fixture(
        tmp_path,
        [_quad()],
        [_quad()],
        region={"group": "target"},
        layers={"groups": {"target": {**source, version: selector}}},
    )
    output = tmp_path / "unused"
    with pytest.raises(SystemExit, match=message):
        optimise_models.main([*args, "--output", str(output)])
    assert not output.exists()


def test_uv_and_normal_interpolation_preserves_cyclic_triangle_order(tmp_path, capsys):
    source = {**MESH_QUAD, "n": [[0, 0, 1], [0, 1, 0], [0, 0, 1], [1, 0, 0]]}
    candidate = {**source, "tri": [1, 2, 0, 2, 3, 0]}
    args = _fixture(tmp_path, [source], [candidate])
    texture = tmp_path / "quadrants.png"
    Image.frombytes("RGB", (2, 2), bytes.fromhex("ff00000000ff00ff00ffffff")).save(
        texture
    )
    for label in ("source", "candidate"):
        args.extend(["--diffuse", f"{label}:0={texture}"])
    report = _detail(_run(args, capsys))
    assert report["diffuse_color_changed"] == report["surface_normal_changed"] == 0


@pytest.mark.parametrize("automatic", [True, False])
def test_first_owner_change_within_tolerance_and_mapping_gaps(
    tmp_path, capsys, automatic
):
    layers = _layer_spec()
    if automatic:
        for group in layers["groups"].values():
            del group["candidate"]
    args = _fixture(
        tmp_path, [_quad(z=0.001), _quad()], [_quad(), _quad(z=0.001)], layers=layers
    )
    report = _detail(_run(args, capsys))
    if automatic:
        assert report["status"] == "incomplete_layer_mapping"
    else:
        assert report["status"] == "repeatable_samples"
        layer = report["layer_contacts"][0]
        assert layer["first_drawn_owner_changed"] > 3000
        assert layer["visible_order_reversal"] == 0


def test_same_group_can_hide_a_crossing_on_different_faces(tmp_path, capsys):
    parts = [_quad(), _quad(z=(-0.1, 0.1)), _quad(z=0.011)]
    layers = _layer_spec()
    for selectors in layers["groups"]["front"].values():
        selectors["2"] = "all"
    args = _fixture(tmp_path, parts, parts, layers=layers)
    report = _detail(_run(args, capsys))["layer_contacts"][0]
    assert report["source"]["intersection_segments"]["by_visibility"] == {
        "occluded": 2,
        "visible": 2,
    }
