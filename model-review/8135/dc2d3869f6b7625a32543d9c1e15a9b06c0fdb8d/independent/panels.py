"""Combine the independent before and after images produced by projections.py."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

root = Path(__file__).parent
names = [
    "Western",
    "Capitol",
    "Tower 1",
    "Tower 2",
    "Tower 3",
    "Tower 1 small",
    "Tower 3 small",
]
for label, group in [("structures", names[:2]), ("towers", names[2:])]:
    panel = Image.new("RGB", (1712, 86 + len(group) * 324), (249, 248, 246))
    draw = ImageDraw.Draw(panel)
    draw.text(
        (14, 10),
        "Independent static review    /    69 px per map unit    /    source left, candidate right",
        fill="#1d3341",
        font=ImageFont.load_default(size=22),
    )
    for j, (az, el) in enumerate([(51, 31), (179, 79), (-67, 9)]):
        draw.text(
            (14 + j * 568, 51),
            f"Azimuth {az}°    Elevation {el}°",
            fill="#325965",
            font=ImageFont.load_default(size=17),
        )
        for i, name in enumerate(group):
            tile = Image.open(root / (name.replace(" ", "-") + f"-{az}.png"))
            off = 10 + j * 568
            top = 86 + i * 324
            panel.paste(tile, (off, top))
            draw.line((off + 280, top, off + 280, top + 280), fill="#f9f8f6", width=2)
            if j == 0:
                draw.text(
                    (14, top + 288),
                    name,
                    fill="#1d3341",
                    font=ImageFont.load_default(size=17),
                )
    panel.save(root / (label + ".png"))
