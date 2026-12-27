"""Colorblind separation contracts for the scripted map modes.

Colors are simulated with the Machado et al. (2009) matrices at full severity and
compared with CIEDE2000. Rules: .claude/docs/map-mode-reference.md.
"""

import itertools
import math
import re
from pathlib import Path

import pytest
from shared_utils import iter_statement_ops, iter_statements, read_script

ROOT = Path(__file__).resolve().parents[3]
MAP_MODE_DIR = ROOT / "common/map_modes"
LEGEND_FILE = ROOT / "localisation/english/MD_map_modes_l_english.yml"
# Text colors from interface/core.gfx that vanish on the dark tooltip background
UNREADABLE_TEXT_CODES = {"Z", "b"}

# vision: matrix applied to linear sRGB
MACHADO = {
    "normal": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "protan": (
        (0.152286, 1.052583, -0.204868),
        (0.114503, 0.786281, 0.099216),
        (-0.003882, -0.048116, 1.051998),
    ),
    "deutan": (
        (0.367322, 0.860646, -0.227968),
        (0.280085, 0.672501, 0.047413),
        (-0.011820, 0.042940, 0.968881),
    ),
    "tritan": (
        (1.255528, -0.076749, -0.178779),
        (-0.078411, 0.930809, 0.147602),
        (0.004733, 0.691367, 0.303900),
    ),
}

# vision: smallest CIEDE2000 allowed between any two colors of one map mode
CATEGORICAL_MINIMUM = {"normal": 10, "protan": 15, "deutan": 15, "tritan": 15}
# A mode with this many colors cannot reach the categorical bar.
CROWDED_COLORS = 20
CROWDED_MINIMUM = 10
# Ramps are ordered worst to best. Brightness rises and neighbors stay this far apart.
RAMP_COLORS = 5
RAMP_NEIGHBOR_MINIMUM = 10

_RGB = ("red", "green", "blue")
_BRANCHES = ("if", "else_if", "else")
_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)")


def _linear(channel):
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def _lab(rgb, vision):
    matrix = MACHADO[vision]
    linear = [_linear(channel) for channel in rgb]
    r, g, b = (
        min(1.0, max(0.0, sum(matrix[row][col] * linear[col] for col in range(3))))
        for row in range(3)
    )
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116

    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def _ciede2000(lab1, lab2):
    l1, a1, b1 = lab1
    l2, a2, b2 = lab2
    c_mean = (math.hypot(a1, b1) + math.hypot(a2, b2)) / 2
    g = 0.5 * (1 - math.sqrt(c_mean**7 / (c_mean**7 + 25**7)))
    a1, a2 = a1 * (1 + g), a2 * (1 + g)
    c1, c2 = math.hypot(a1, b1), math.hypot(a2, b2)
    h1 = math.degrees(math.atan2(b1, a1)) % 360
    h2 = math.degrees(math.atan2(b2, a2)) % 360
    dh = 0.0 if c1 * c2 == 0 else (h2 - h1 + 180) % 360 - 180
    dh_term = 2 * math.sqrt(c1 * c2) * math.sin(math.radians(dh / 2))
    l_mean, c_mean = (l1 + l2) / 2, (c1 + c2) / 2
    if c1 * c2 == 0:
        h_mean = h1 + h2
    elif abs(h1 - h2) <= 180:
        h_mean = (h1 + h2) / 2
    else:
        h_mean = (h1 + h2 + 360) / 2 if h1 + h2 < 360 else (h1 + h2 - 360) / 2
    t = (
        1
        - 0.17 * math.cos(math.radians(h_mean - 30))
        + 0.24 * math.cos(math.radians(2 * h_mean))
        + 0.32 * math.cos(math.radians(3 * h_mean + 6))
        - 0.20 * math.cos(math.radians(4 * h_mean - 63))
    )
    s_l = 1 + 0.015 * (l_mean - 50) ** 2 / math.sqrt(20 + (l_mean - 50) ** 2)
    s_c = 1 + 0.045 * c_mean
    s_h = 1 + 0.015 * c_mean * t
    r_t = (
        -2
        * math.sqrt(c_mean**7 / (c_mean**7 + 25**7))
        * math.sin(math.radians(60 * math.exp(-(((h_mean - 275) / 25) ** 2))))
    )
    dl, dc, dh_term = (l2 - l1) / s_l, (c2 - c1) / s_c, dh_term / s_h
    return math.sqrt(dl**2 + dc**2 + dh_term**2 + r_t * dc * dh_term)


def _distance(rgb1, rgb2, vision):
    return _ciede2000(_lab(rgb1, vision), _lab(rgb2, vision))


def _leaves(body, out):
    """Collect the rgb channels of every block that sets a color."""
    channels = {}
    for key, _, block in iter_statements(body):
        if block is None:
            continue
        if key == "set_temp_variable":
            for name, value, _ in iter_statements(block):
                if name in _RGB:
                    channels[name] = value
        else:
            _leaves(block, out)
    if channels:
        out.append(channels)


def _threshold_metric(branch):
    limits = [limit for key, _, limit in iter_statements(branch) if key == "limit"]
    if len(limits) != 1:
        return None
    conditions = list(iter_statement_ops(limits[0] or ""))
    if len(conditions) != 1 or conditions[0][:2] != ("check_variable", "="):
        return None
    comparison = list(iter_statement_ops(conditions[0][3] or ""))
    if len(comparison) != 1:
        return None
    name, op, bound, _ = comparison[0]
    if op.startswith(("<", ">")) and bound and _NUMBER.fullmatch(bound):
        return name, op[0]
    return None


def _is_ramp(color, color_count):
    branches = [
        (key, body)
        for key, op, _, body in iter_statement_ops(color)
        if key in _BRANCHES and op == "=" and body is not None
    ]
    kinds = [key for key, _ in branches]
    if len(kinds) < RAMP_COLORS or len(kinds) != color_count:
        return False
    if kinds != ["if"] + ["else_if"] * (len(kinds) - 2) + ["else"]:
        return False
    metrics = {_threshold_metric(branch) for _, branch in branches[:-1]}
    return len(metrics) == 1 and None not in metrics


def _mode_palette(body):
    leaves = []
    colors = []
    for layer, _, layer_body in iter_statements(body):
        if layer not in ("top", "bottom") or layer_body is None:
            continue
        _leaves(layer_body, leaves)
        colors.extend(
            block
            for key, _, block in iter_statements(layer_body)
            if key == "color" and block
        )
    return leaves, len(colors) == 1 and _is_ramp(colors[0], len(leaves))


def _parse_map_modes():
    modes = {}
    for path in sorted(MAP_MODE_DIR.glob("*.txt")):
        text = read_script(str(path))
        for _, _, root in iter_statements(text):
            for mode, _, body in iter_statements(root or ""):
                modes[mode] = _mode_palette(body or "")
    return modes


def _colors(leaves):
    return [tuple(float(channels.get(name, 0)) for name in _RGB) for channels in leaves]


def _brightness_rises(colors):
    lightness = [_lab(rgb, "normal")[0] for rgb in colors]
    return all(first < second for first, second in itertools.pairwise(lightness))


def _closest_pair(colors, vision):
    return min(
        (_distance(a, b, vision), a, b) for a, b in itertools.combinations(colors, 2)
    )


MAP_MODES = _parse_map_modes()
_RAMPS = {mode: _colors(leaves) for mode, (leaves, ramp) in MAP_MODES.items() if ramp}
_CATEGORICAL = {
    mode: _colors(leaves)
    for mode, (leaves, ramp) in MAP_MODES.items()
    if not ramp and len(leaves) > 1
}

# vision: (pair that a correct simulation keeps apart only in normal vision)
_CONFUSION_PAIRS = {
    "protan": ((0.6, 0.5, 0.2), (0.2, 0.55, 0.3)),
    "deutan": ((0.29, 0.788, 0.176), (1.0, 0.439, 0.098)),
    "tritan": ((1.0, 0.55, 0.05), (1.0, 0.5, 0.7)),
}


@pytest.mark.parametrize("vision", _CONFUSION_PAIRS)
def test_simulation_collapses_a_known_confusion_pair(vision):
    first, second = _CONFUSION_PAIRS[vision]
    assert _distance(first, second, "normal") >= 10
    assert _distance(first, second, vision) < 10


_GRAY_LEVELS = (0.0, 0.25, 0.45, 0.65, 0.90)

# case: (comparison, gray levels, ramp classification, increasing brightness)
_PALETTE_CASES = {
    "increasing thresholds": ("<", _GRAY_LEVELS, True, True),
    "decreasing thresholds": (">", _GRAY_LEVELS, True, True),
    "reversed ramp": ("<", _GRAY_LEVELS[::-1], True, False),
    "one step down": ("<", (0.0, 0.45, 0.25, 0.65, 0.90), True, False),
    "too few colors": ("<", (0.75, 1.0), False, True),
    "ascending categorical colors": ("=", _GRAY_LEVELS, False, True),
}


@pytest.mark.parametrize(
    ("op", "levels", "expected_ramp", "rising"),
    _PALETTE_CASES.values(),
    ids=_PALETTE_CASES,
)
def test_ramp_detection(op, levels, expected_ramp, rising):
    bands = [
        " ".join(f"set_temp_variable = {{ {channel} = {level} }}" for channel in _RGB)
        for level in levels
    ]
    thresholds = list(range(len(bands) - 1))
    if op == ">":
        thresholds.reverse()
    branches = [
        f"{'if' if index == 0 else 'else_if'} = {{ "
        f"limit = {{ check_variable = {{ metric {op} {threshold} }} }} {bands[index]} }}"
        for index, threshold in enumerate(thresholds)
    ]
    branches.append(f"else = {{ {bands[-1]} }}")
    leaves, ramp = _mode_palette(f"top = {{ color = {{ {' '.join(branches)} }} }}")

    assert ramp is expected_ramp
    assert _brightness_rises(_colors(leaves)) is rising


@pytest.mark.parametrize("mode", MAP_MODES)
def test_every_color_sets_all_three_channels(mode):
    leaves, _ = MAP_MODES[mode]
    for channels in leaves:
        assert set(channels) == set(_RGB), (mode, channels)


@pytest.mark.parametrize("mode", _CATEGORICAL)
@pytest.mark.parametrize("vision", MACHADO)
def test_categorical_colors_stay_apart(mode, vision):
    colors = _CATEGORICAL[mode]
    crowded = len(colors) >= CROWDED_COLORS
    minimum = CROWDED_MINIMUM if crowded else CATEGORICAL_MINIMUM[vision]
    distance, first, second = _closest_pair(colors, vision)
    assert distance >= minimum, f"{first} vs {second}: {distance:.1f} < {minimum}"


@pytest.mark.parametrize("mode", _RAMPS)
def test_ramp_brightness_rises_from_worst_to_best(mode):
    assert _brightness_rises(_RAMPS[mode])


@pytest.mark.parametrize("mode", _RAMPS)
@pytest.mark.parametrize("vision", MACHADO)
def test_ramp_neighbors_stay_apart(mode, vision):
    for first, second in itertools.pairwise(_RAMPS[mode]):
        distance = _distance(first, second, vision)
        assert distance >= RAMP_NEIGHBOR_MINIMUM, f"{first} vs {second}: {distance:.1f}"


def test_map_mode_legends_use_readable_text_colors():
    with LEGEND_FILE.open(encoding="utf-8-sig") as handle:
        legends = [line for line in handle if "_map_mode_tooltip" in line]
    codes = {code for line in legends for code in re.findall(r"§(\w)", line)}
    assert legends and not codes & UNREADABLE_TEXT_CODES
