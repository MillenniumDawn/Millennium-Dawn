# Utility vehicle comparisons for [#8039](https://github.com/MillenniumDawn/Millennium-Dawn/pull/8039)

The left panel uses the original BC3 diffuse map. The right uses BC1. Each file saves 174,776 bytes and all ten mip levels decode identically.

- Baseline `0da7658a074aff1697828b29b5eda2808d0ce71a`
- Reviewed head `bb5785e6bef19dc7c3e09c850d71c2459e7c1f5a`

| Model | Rest pose | Movement detail | Movement turntable |
| --- | --- | --- | --- |
| Land Cruiser | [Nine views](land-cruiser-views.png) | [Full-size PNG](land-cruiser-detail.png) | [GIF](land-cruiser-turn.gif) |
| Generic utility vehicle | [Nine views](generic-utility-views.png) | [Full-size PNG](generic-utility-detail.png) | [GIF](generic-utility-turn.gif) |

These offline renders use the original mesh, tangent frames and compressed material maps. Each 3.12-second GIF shows 24 samples from the assigned movement clip with a rotating camera. GIF palettes are illustrative. Use the PNGs for detail. The two sides matched in RGBA and depth before GIF encoding.

Native material handling, attachment placement, scale and transitions still need in-game review.
