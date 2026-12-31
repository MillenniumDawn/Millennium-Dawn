"""Produce contact sheets and paired review turntables after render.py."""

from render import *
from PIL import ImageOps

e = out / "publish"
e.mkdir(exist_ok=True)
bg = "#0c1826"
panel = "#1a2532"
accent = "#73dfc2"
white = "#f1f6fa"
muted = "#a7b9c9"


def font(px, bold=False):
    return ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans"
        + ("-Bold" if bold else "")
        + ".ttf",
        px,
    )


def label(pic, x, y, t, px=20, color=white, bold=False):
    ImageDraw.Draw(pic).text((x, y), t, font=font(px, bold), fill=color)


def expose(img):
    a = np.array(img)
    hits = (a != [26, 37, 50]).any(2)
    a[hits] = np.rint((a[hits] / 255.0) ** 0.75 * 255).astype("u1")
    return Image.fromarray(a)


def img(name, view, sz, i):
    return expose(Image.open(tmp / f"{name}-{view}-{sz}-{i}.png"))


def place(sheet, src, x, y, size):
    sheet.paste(src.resize((size, size), Image.Resampling.LANCZOS), (x, y))


assets = ["western", "capitol", "skyscraper1", "skyscraper2", "skyscraper3"]
titles = [
    "Western city block",
    "U.S. Capitol",
    "Skyscraper 1",
    "Skyscraper 2",
    "Skyscraper 3",
]
summary = [
    "Two matching meshes share one file",
    "The roof keeps its opaque color at every mip",
    "137 to 130 vertices",
    "517 to 511 vertices",
    "413 to 316 vertices",
]
# pixel-exact source crops in the 1024 frame
crop = [
    ("front", 512, 510),
    ("front", 550, 410),
    ("low", 493, 254),
    ("front", 508, 190),
    ("front", 509, 171),
]


def pages():
    hero = Image.new("RGB", (1340, 1642), bg)
    label(hero, 34, 20, "City buildings  /  matched views", 35, white, True)
    label(
        hero,
        35,
        73,
        "Offline projections   •   back-face culling on   •   trilinear DDS sampling   •   identical display curve",
        20,
        muted,
    )
    for j, t in enumerate(["Before", "After", "Before  /  detail", "After  /  detail"]):
        label(hero, 276 + 262 * j, 120, t, 20, accent, True)
    for k, name in enumerate(assets):
        page = Image.new("RGB", (1600, 2030), bg)
        label(page, 30, 18, titles[k], 36, white, True)
        label(page, 30, 70, summary[k], 23, accent)
        y = 162 + k * 294
        label(hero, 32, y + 76, titles[k], 21, white, True)
        for j, txt in enumerate(
            [
                ["One shared mesh", "37.33 KiB saved"],
                ["128 px to 16 px roof", "10.50 KiB saved"],
                ["137 to 130 vertices", "4.24% smaller"],
                ["517 to 511 vertices", "1.01% smaller"],
                ["413 to 316 vertices", "21.15% smaller"],
            ][k]
        ):
            label(hero, 32, y + 115 + 27 * j, txt, 18, muted)
        for i in (0, 1):
            place(hero, img(name, "front", 1024, i), 276 + i * 262, y, 254)
            view, x0, y0 = crop[k]
            tile = img(name, view, 1024, i).crop(
                (x0 - 128, y0 - 128, x0 + 128, y0 + 128)
            )
            place(hero, tile, 800 + i * 262, y, 254)
        for j, (v, az, el) in enumerate(views):
            x = 30 + (j % 2) * 780
            yy = 114 + (j // 2) * 432
            for i in (0, 1):
                label(
                    page,
                    x + 380 * i,
                    yy,
                    ("After" if i else "Before") + f"   /   {v}   {az}° · {el}°",
                    19,
                    accent if i else white,
                    True,
                )
                place(page, img(name, v, 1024, i), x + 380 * i, yy + 36, 372)
        for j, v in enumerate(["front", "high"]):
            for i in (0, 1):
                x = 30 + 780 * j + 380 * i
                page.paste(img(name, v, 48, i), (x, 1916))
                page.paste(img(name, v, 128, i), (x + 68, 1876))
                label(
                    page,
                    x + 212,
                    1891,
                    "After" if i else "Before",
                    19,
                    accent if i else white,
                    True,
                )
                label(page, x + 212, 1922, v + " view", 18, muted)
                label(page, x + 212, 1949, "48 px  /  128 px", 18, muted)
        page.save(e / (name + ".png"))
    hero.save(e / "comparison.png")


def movies():
    for ids, filename in [([0, 1], "buildings.gif"), ([2, 3, 4], "towers.gif")]:
        frames = []
        models = [
            [load(side, entities[2 * k]) for side in ["before", "after"]] for k in ids
        ]
        for angle in range(0, 360, 15):
            pic = Image.new("RGB", (812, 62 + len(ids) * 300), bg)
            label(pic, 217, 16, "Before", 22, white, True)
            label(pic, 515, 16, "After", 22, accent, True)
            for j, k in enumerate(ids):
                y = 60 + j * 300
                label(
                    pic,
                    15,
                    y + 115,
                    titles[k].replace(" city block", " block"),
                    19,
                    white,
                    True,
                )
                label(pic, 15, y + 149, f"{angle:03}°  /  25° elevation", 16, muted)
                a, b = [render(m, ("turn", angle, 25), 290, True, 0) for m in models[j]]
                assert np.array_equal(a[:, :, :5], b[:, :, :5]) and np.array_equal(
                    a[:, :, 14:], b[:, :, 14:]
                )
                assert np.max(np.abs(a[:, :, 8:14] - b[:, :, 8:14])) < 0.05
                for i, m in enumerate([a, b]):
                    pic.paste(expose(preview(m)), (217 + i * 298, y))
            frames.append(
                pic.quantize(
                    256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE
                )
            )
        frames[0].save(
            e / filename,
            save_all=True,
            append_images=frames[1:],
            duration=155,
            loop=0,
            optimize=False,
            disposal=2,
        )


if __name__ == "__main__":
    pages()
    if "pages" not in sys.argv:
        movies()
