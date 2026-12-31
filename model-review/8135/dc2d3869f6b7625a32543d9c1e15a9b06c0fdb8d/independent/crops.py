"""Inspect the primary renderer's unscaled 1024 px detail pairs at two fixed features per model."""

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

root = Path(sys.argv[1])
out = Path(__file__).parent
anchors = {
    "western": [(430, 493), (690, 394)],
    "capitol": [(480, 331), (630, 447)],
    "skyscraper1": [(506, 149), (485, 681)],
    "skyscraper2": [(479, 289), (495, 550)],
    "skyscraper3": [(514, 234), (503, 580)],
}
for name, pairs in anchors.items():
    sheet = Image.new("RGB", (1224, 322), (235, 239, 244))
    draw = ImageDraw.Draw(sheet)
    for k, ((x, y), v) in enumerate(zip(pairs, ["front", "high"])):
        pos = 612 * k
        draw.text(
            (pos + 4, 2),
            f"{name}, {v} at ({x},{y})   |   original / candidate",
            fill="#152035",
        )
        a, b = [
            Image.open(root / f"{name}-{v}-1024-{i}.png")
            .convert("RGB")
            .crop((x - 150, y - 150, x + 150, y + 150))
            for i in range(2)
        ]
        delta = np.abs(np.array(a, dtype=int) - np.array(b, dtype=int))
        print(
            name,
            v,
            "covered",
            np.any(np.array(a) != [26, 37, 50], axis=2).sum(),
            "changed",
            np.any(delta > 0, axis=2).sum(),
            delta.max(),
        )
        sheet.paste(a, (pos + 4, 20))
        sheet.paste(b, (pos + 307, 20))
    sheet.save(out / (name + "-detail.png"))
