# Utility vehicle comparisons for [#8040](https://github.com/MillenniumDawn/Millennium-Dawn/pull/8040)

The left panel uses the original BC3 diffuse map. The right uses BC1. Each file saves 174,776 bytes and all ten mip levels decode identically.

- Baseline `0da7658a074aff1697828b29b5eda2808d0ce71a`
- Reviewed head `2e7e4d0cdc0e9b7e5fe4b4e6002a5bc66972c60e`

| Model | Rest pose | Movement detail | Movement turntable |
| --- | --- | --- | --- |
| Iveco, Czech model | [Nine views](iveco-cze-views.png) | [Full-size PNG](iveco-cze-detail.png) | [GIF](iveco-cze-turn.gif) |
| Iveco, Italian model | [Nine views](iveco-ita-views.png) | [Full-size PNG](iveco-ita-detail.png) | [GIF](iveco-ita-turn.gif) |

These offline renders use the original mesh, tangent frames and compressed material maps. Each 3.12-second GIF shows 24 samples from the assigned movement clip with a rotating camera. GIF palettes are illustrative. Use the PNGs for detail. The two sides matched in RGBA and depth before GIF encoding.

Native material handling, attachment placement, scale and transitions still need in-game review.
The two Iveco mesh selectors differ only by case. Both possible models are shown. Native selector priority is unverified.
