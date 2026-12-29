# Zombie mutant idle for [#8044](https://github.com/MillenniumDawn/Millennium-Dawn/pull/8044)

The original is static. The draft keeps the feet and claws planted while the chest, neck and head move. The loop shows the upper body over 5.2 seconds. Frame 55 is the largest sampled movement.

- Base `0da7658a074aff1697828b29b5eda2808d0ce71a`
- Reviewed head `51db4047eaab987c3823fbbe5fbc5c76eed1a17d`

The PNGs place main above the draft. The GIF puts main on the left and the draft on the right, sampling every third frame at 10 fps. Use the PNGs for color and edge detail. Matched offline OpenGL renders use diffuse textures and vertex lighting. Native shaders, gameplay visibility and performance remain unverified.

- [Zombie mutant idle idle comparison](idle.gif) (340,006 bytes)
- [Peak motion at frame 55 with a neck close-up and ground view](peak.png) (636,314 bytes)
- [Frame zero with identical bind positions](start.png) (636,985 bytes)
