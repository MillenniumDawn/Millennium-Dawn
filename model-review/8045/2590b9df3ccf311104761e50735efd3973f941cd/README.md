# Shared clothing atlas for [#8045](https://github.com/MillenniumDawn/Millennium-Dawn/pull/8045)

Three Turkish tiers now resolve the existing Norwegian atlas. The 12 stored mips are byte-identical. The static comparison uses the actual diffuse binding on each side. Assigned animation clips were unavailable locally.

- Base `0da7658a074aff1697828b29b5eda2808d0ce71a`
- Reviewed head `2590b9df3ccf311104761e50735efd3973f941cd`

The PNGs place main above the draft. Matched offline OpenGL renders use diffuse textures and vertex lighting. Native shaders, gameplay visibility and performance remain unverified.

- [Turkish body with the original and shared diffuse bindings](turkey.png) (330,182 bytes)
- [Norwegian atlas control](norway.png) (330,483 bytes)
