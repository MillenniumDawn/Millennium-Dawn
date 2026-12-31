from pack import *
from PIL import Image, ImageDraw, ImageFont

panels = [
    (i, p, j)
    for i, p in enumerate(paths, 76)
    for j, look in enumerate(routes[p]["looks"])
]
for start in range(0, len(panels), 12):
    sub = panels[start : start + 12]
    out = Image.new("RGB", (1296, 92 + 147 * ((len(sub) + 2) // 3)), (20, 26, 34))
    dr = ImageDraw.Draw(out)

    def label(x, y, s, size, col):
        dr.text((x, y), s, font=ImageFont.truetype("DejaVuSans.ttf", size), fill=col)

    label(
        20,
        15,
        "Map scale     /     Infantry bodies    •    "
        + str(start + 1)
        + " to "
        + str(start + len(sub))
        + " of "
        + str(len(panels))
        + " paints",
        24,
        "white",
    )
    label(
        20,
        53,
        "Each row shows front and rear at 96 px.    Each pair reads main, then draft.    Bind pose with diffuse texture only.",
        18,
        "#c1d3d8",
    )
    for k, (i, p, j) in enumerate(sub):
        x = 20 + 432 * (k % 3)
        y = 88 + 147 * (k // 3)
        label(
            x, y, str(i) + "    " + Path(p).stem + "   /   " + str(j + 1), 16, "#79d8d0"
        )
        for a in range(4):
            out.paste(
                Image.open(D / "map" / f"{i}-{j}-{a}.png"),
                (x + 99 * a + 10 * (a // 2), y + 28),
            )
    out.save(E / f"map-{start // 12 + 1:02}.png")
