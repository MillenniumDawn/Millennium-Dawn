# Infantry comparison gallery

The top row is main at `4272142e2697522634adc8a17551b785e6b2ed01`. The bottom row is `f0272f5586a3525aa275779d2d01412a17843d0e`. These are offline Mesa renders using the selected diffuse DDS, stored mips, skin weights and posed vertex normals. Lighting, alpha tests, right-hand gear and placement approximate the game. Each PNG compares the same shot twice. The left and right cuff views use support 36, sleeves and grips use attack 32, the collar and knees use support 0, the belt uses support 36 and the boots use a synthetic stride. The 96-pixel map view is enlarged.

Local means the body has assigned mod clips for idle, attack and support. Stress means those clips substitute for unavailable game animations. Both strides and three interpolated lowering poses are synthetic in all cases. No native movement, shadows, shader or state-selection test was possible.

[Mesh and cache results](measurements.csv) · [19,140 paired frames](screens.csv) · [Stride-one wrist screens](wrists.csv) · [Body bindings and right-hand weapons](bindings.csv) · [Original zero-based face IDs by enclosing shell and bone](shells.json)

Every retained triangle keeps its three packed corner records in order. Closed oriented surfaces on the same rigid joint surround all cuts. For each stored mip of each paint we rejected barriers with nonopaque texels within the padded, wrapped UV bounds. The shipping and historical geometry comparisons in the wrist table use exact oriented triangle corner records from `deb811ee4688b498347734ffadbf6e99ac6f5b34`, before the recent packing work. The wrist coverage columns compare main with the final draft.

Caches start cold for each draw. FIFO and LRU columns count misses. Fetch columns give bytes in a direct-mapped simulation with the indicated number of 64-byte lines and 80-byte records. DDS sizes count unique body maps per mesh. No native performance measurement is implied.

### Existing hand deformation

In 45 originals, 30 packed vertices at 17 positions follow one of three equipment sockets that have zero scale in all 748 stored frames of the six local clips. The [hand measurements](hand-sockets.csv) cover every body at idle 15, attack 32 and support 36 in both families. In those 45, 11 of the 17 positions split from coincident corners by more than 0.1% of the bind diagonal. The edge column counts per-face edges with at least one affected face corner, a length change larger than this tolerance and a length ratio outside 0.5 to 2.0. The same affected position and skin records survive byte for byte.

Of those 45 bodies, 25 have a locally assigned clip family for at least one variant. The rest use substitute stress clips only. CZE_MDinfantry_1, ITA_SOF2, ITA_SOF2_winter, ITA_SOF3 and JAP_MDinfantry_2 do not have this specific zero-scale influence. Cuff openings and imperfect weapon contacts can have other causes. Check those separately in game.

|Body and variant|Clip family|Weapon|Main above draft|
|---|---|---|---|
|LAT_MDinfantry_3 · 1|Bullpup stress|HK416A7|[Poses](LAT_MDinfantry_3-1-1.png) · [Detail](LAT_MDinfantry_3-1-2.png) · [Gear](LAT_MDinfantry_3-1-3.png)|
|LAT_MDinfantry_3 · 2|Standard local|G36|[Poses](LAT_MDinfantry_3-2-1.png) · [Detail](LAT_MDinfantry_3-2-2.png) · [Gear](LAT_MDinfantry_3-2-3.png)|
|LAT_MDinfantry_3 · 3|Standard local|G36|[Poses](LAT_MDinfantry_3-3-1.png) · [Detail](LAT_MDinfantry_3-3-2.png) · [Gear](LAT_MDinfantry_3-3-3.png)|
|GER_MDinfantry_4 · 1|Standard stress|HK416A7|[Poses](GER_MDinfantry_4-1-1.png) · [Detail](GER_MDinfantry_4-1-2.png) · [Gear](GER_MDinfantry_4-1-3.png)|
|GER_MDinfantry_3 · 1|Standard stress|G36A3|[Poses](GER_MDinfantry_3-1-1.png) · [Detail](GER_MDinfantry_3-1-2.png) · [Gear](GER_MDinfantry_3-1-3.png)|
|GER_MDinfantry_3 · 2|Standard stress|G36A3|[Poses](GER_MDinfantry_3-2-1.png) · [Detail](GER_MDinfantry_3-2-2.png) · [Gear](GER_MDinfantry_3-2-3.png)|
|GER_MDinfantry_3 · 3|Standard stress|HK416A7|[Poses](GER_MDinfantry_3-3-1.png) · [Detail](GER_MDinfantry_3-3-2.png) · [Gear](GER_MDinfantry_3-3-3.png)|
|BEL_MDinfantry_3 · 1|Standard stress|scarl|[Poses](BEL_MDinfantry_3-1-1.png) · [Detail](BEL_MDinfantry_3-1-2.png) · [Gear](BEL_MDinfantry_3-1-3.png)|
|BEL_MDinfantry_3 · 2|Standard stress|scarl|[Poses](BEL_MDinfantry_3-2-1.png) · [Detail](BEL_MDinfantry_3-2-2.png) · [Gear](BEL_MDinfantry_3-2-3.png)|
|FRA_MDinfantry_4_winter · 1|Bullpup stress|HK416A7|[Poses](FRA_MDinfantry_4_winter-1-1.png) · [Detail](FRA_MDinfantry_4_winter-1-2.png) · [Gear](FRA_MDinfantry_4_winter-1-3.png)|
|EUU_MDinfantry_2_winter · 1|Bullpup stress|HK416A7|[Poses](EUU_MDinfantry_2_winter-1-1.png) · [Detail](EUU_MDinfantry_2_winter-1-2.png) · [Gear](EUU_MDinfantry_2_winter-1-3.png)|
|ENG_MDinfantry2_winter · 1|Bullpup stress|L85A1|[Poses](ENG_MDinfantry2_winter-1-1.png) · [Detail](ENG_MDinfantry2_winter-1-2.png) · [Gear](ENG_MDinfantry2_winter-1-3.png)|
|ENG_MDinfantry2_winter · 2|Bullpup stress|L85A3|[Poses](ENG_MDinfantry2_winter-2-1.png) · [Detail](ENG_MDinfantry2_winter-2-2.png) · [Gear](ENG_MDinfantry2_winter-2-3.png)|
|ENG_MDinfantry2_winter · 3|Bullpup stress|M4keymod|[Poses](ENG_MDinfantry2_winter-3-1.png) · [Detail](ENG_MDinfantry2_winter-3-2.png) · [Gear](ENG_MDinfantry2_winter-3-3.png)|
|ENG_MDinfantry2 · 1|Bullpup stress|L85A1|[Poses](ENG_MDinfantry2-1-1.png) · [Detail](ENG_MDinfantry2-1-2.png) · [Gear](ENG_MDinfantry2-1-3.png)|
|ENG_MDinfantry2 · 2|Bullpup stress|L85A3|[Poses](ENG_MDinfantry2-2-1.png) · [Detail](ENG_MDinfantry2-2-2.png) · [Gear](ENG_MDinfantry2-2-3.png)|
|ENG_MDinfantry2 · 3|Bullpup stress|M4keymod|[Poses](ENG_MDinfantry2-3-1.png) · [Detail](ENG_MDinfantry2-3-2.png) · [Gear](ENG_MDinfantry2-3-3.png)|
|ENG_MDmarine2 · 1|Bullpup stress|L85A1|[Poses](ENG_MDmarine2-1-1.png) · [Detail](ENG_MDmarine2-1-2.png) · [Gear](ENG_MDmarine2-1-3.png)|
|ENG_MDmarine2 · 2|Bullpup stress|L85A3|[Poses](ENG_MDmarine2-2-1.png) · [Detail](ENG_MDmarine2-2-2.png) · [Gear](ENG_MDmarine2-2-3.png)|
|ENG_MDmarine2 · 3|Bullpup stress|M4keymod|[Poses](ENG_MDmarine2-3-1.png) · [Detail](ENG_MDmarine2-3-2.png) · [Gear](ENG_MDmarine2-3-3.png)|
|FRA_MDinfantry_1 · 1|Bullpup local|FamasF1|[Poses](FRA_MDinfantry_1-1-1.png) · [Detail](FRA_MDinfantry_1-1-2.png) · [Gear](FRA_MDinfantry_1-1-3.png)|
|FRA_MDinfantry_1 · 2|Bullpup local|FamasF1|[Poses](FRA_MDinfantry_1-2-1.png) · [Detail](FRA_MDinfantry_1-2-2.png) · [Gear](FRA_MDinfantry_1-2-3.png)|
|FRA_MDinfantry_1 · 3|Bullpup local|FamasF1|[Poses](FRA_MDinfantry_1-3-1.png) · [Detail](FRA_MDinfantry_1-3-2.png) · [Gear](FRA_MDinfantry_1-3-3.png)|
|FRA_MDinfantry_1 · 4|Bullpup local|FamasF1|[Poses](FRA_MDinfantry_1-4-1.png) · [Detail](FRA_MDinfantry_1-4-2.png) · [Gear](FRA_MDinfantry_1-4-3.png)|
|FRA_MDinfantry_2_winter · 1|Bullpup stress|FamasF1|[Poses](FRA_MDinfantry_2_winter-1-1.png) · [Detail](FRA_MDinfantry_2_winter-1-2.png) · [Gear](FRA_MDinfantry_2_winter-1-3.png)|
|EUU_MDinfantry_1 · 1|Standard local|G36|[Poses](EUU_MDinfantry_1-1-1.png) · [Detail](EUU_MDinfantry_1-1-2.png) · [Gear](EUU_MDinfantry_1-1-3.png)|
|EUU_MDinfantry_1 · 2|Bullpup stress|HK416A7|[Poses](EUU_MDinfantry_1-2-1.png) · [Detail](EUU_MDinfantry_1-2-2.png) · [Gear](EUU_MDinfantry_1-2-3.png)|
|EUU_MDinfantry_1 · 3|Bullpup stress|M4sopmod|[Poses](EUU_MDinfantry_1-3-1.png) · [Detail](EUU_MDinfantry_1-3-2.png) · [Gear](EUU_MDinfantry_1-3-3.png)|
|FRA_MDinfantry_2 · 1|Bullpup stress|FamasF1|[Poses](FRA_MDinfantry_2-1-1.png) · [Detail](FRA_MDinfantry_2-1-2.png) · [Gear](FRA_MDinfantry_2-1-3.png)|
|FRA_MDinfantry_2 · 2|Bullpup stress|FamasF1|[Poses](FRA_MDinfantry_2-2-1.png) · [Detail](FRA_MDinfantry_2-2-2.png) · [Gear](FRA_MDinfantry_2-2-3.png)|
|FRA_MDinfantry_2 · 3|Bullpup stress|FamasF1|[Poses](FRA_MDinfantry_2-3-1.png) · [Detail](FRA_MDinfantry_2-3-2.png) · [Gear](FRA_MDinfantry_2-3-3.png)|
|FRA_MDinfantry_2 · 4|Bullpup stress|FamasF1|[Poses](FRA_MDinfantry_2-4-1.png) · [Detail](FRA_MDinfantry_2-4-2.png) · [Gear](FRA_MDinfantry_2-4-3.png)|
|EUU_MDinfantry_1_winter · 1|Standard local|G36|[Poses](EUU_MDinfantry_1_winter-1-1.png) · [Detail](EUU_MDinfantry_1_winter-1-2.png) · [Gear](EUU_MDinfantry_1_winter-1-3.png)|
|EUU_MDinfantry_1_winter · 2|Bullpup stress|HK416A7|[Poses](EUU_MDinfantry_1_winter-2-1.png) · [Detail](EUU_MDinfantry_1_winter-2-2.png) · [Gear](EUU_MDinfantry_1_winter-2-3.png)|
|EUU_MDinfantry_1_winter · 3|Bullpup stress|M4sopmod|[Poses](EUU_MDinfantry_1_winter-3-1.png) · [Detail](EUU_MDinfantry_1_winter-3-2.png) · [Gear](EUU_MDinfantry_1_winter-3-3.png)|
|GRE_SOF1 · 1|Standard stress|M4sopmod|[Poses](GRE_SOF1-1-1.png) · [Detail](GRE_SOF1-1-2.png) · [Gear](GRE_SOF1-1-3.png)|
|CAN_SOF · 1|Standard stress|M4sopmod|[Poses](CAN_SOF-1-1.png) · [Detail](CAN_SOF-1-2.png) · [Gear](CAN_SOF-1-3.png)|
|ENG_SOF · 1|Bullpup stress|M4sopmod|[Poses](ENG_SOF-1-1.png) · [Detail](ENG_SOF-1-2.png) · [Gear](ENG_SOF-1-3.png)|
|ENG_SOF · 2|Bullpup stress|MK18|[Poses](ENG_SOF-2-1.png) · [Detail](ENG_SOF-2-2.png) · [Gear](ENG_SOF-2-3.png)|
|FRA_MDparatrooper_3 · 1|Bullpup stress|HK416A7|[Poses](FRA_MDparatrooper_3-1-1.png) · [Detail](FRA_MDparatrooper_3-1-2.png) · [Gear](FRA_MDparatrooper_3-1-3.png)|
|FRA_MDparatrooper_3 · 2|Bullpup stress|HK416A7|[Poses](FRA_MDparatrooper_3-2-1.png) · [Detail](FRA_MDparatrooper_3-2-2.png) · [Gear](FRA_MDparatrooper_3-2-3.png)|
|FRA_MDparatrooper_3 · 3|Bullpup stress|HK416A7|[Poses](FRA_MDparatrooper_3-3-1.png) · [Detail](FRA_MDparatrooper_3-3-2.png) · [Gear](FRA_MDparatrooper_3-3-3.png)|
|JAP_MDinfantry_2 · 1|Standard stress|acr|[Poses](JAP_MDinfantry_2-1-1.png) · [Detail](JAP_MDinfantry_2-1-2.png) · [Gear](JAP_MDinfantry_2-1-3.png)|
|DEN_SOF1 · 1|Standard stress|MK18|[Poses](DEN_SOF1-1-1.png) · [Detail](DEN_SOF1-1-2.png) · [Gear](DEN_SOF1-1-3.png)|
|DEN_SOF · 1|Standard stress|M4sopmod|[Poses](DEN_SOF-1-1.png) · [Detail](DEN_SOF-1-2.png) · [Gear](DEN_SOF-1-3.png)|
|DEN_SOF · 2|Standard local|AK5|[Poses](DEN_SOF-2-1.png) · [Detail](DEN_SOF-2-2.png) · [Gear](DEN_SOF-2-3.png)|
|DEN_SOF · 3|Standard stress|G36KSK|[Poses](DEN_SOF-3-1.png) · [Detail](DEN_SOF-3-2.png) · [Gear](DEN_SOF-3-3.png)|
|DEN_SOF · 4|Standard local|G3|[Poses](DEN_SOF-4-1.png) · [Detail](DEN_SOF-4-2.png) · [Gear](DEN_SOF-4-3.png)|
|BEL_MDinfantry_1 · 1|Bullpup local|FNFNC|[Poses](BEL_MDinfantry_1-1-1.png) · [Detail](BEL_MDinfantry_1-1-2.png) · [Gear](BEL_MDinfantry_1-1-3.png)|
|BEL_MDinfantry_1 · 2|Standard stress|scarl|[Poses](BEL_MDinfantry_1-2-1.png) · [Detail](BEL_MDinfantry_1-2-2.png) · [Gear](BEL_MDinfantry_1-2-3.png)|
|BRA_MDinfantry_3 · 1|Standard stress|acr|[Poses](BRA_MDinfantry_3-1-1.png) · [Detail](BRA_MDinfantry_3-1-2.png) · [Gear](BRA_MDinfantry_3-1-3.png)|
|BRA_MDinfantry_3 · 2|Standard stress|AKS74SOF|[Poses](BRA_MDinfantry_3-2-1.png) · [Detail](BRA_MDinfantry_3-2-2.png) · [Gear](BRA_MDinfantry_3-2-3.png)|
|BRA_MDinfantry_3 · 3|Standard stress|G36|[Poses](BRA_MDinfantry_3-3-1.png) · [Detail](BRA_MDinfantry_3-3-2.png) · [Gear](BRA_MDinfantry_3-3-3.png)|
|BRA_MDinfantry_3 · 4|Standard stress|G36|[Poses](BRA_MDinfantry_3-4-1.png) · [Detail](BRA_MDinfantry_3-4-2.png) · [Gear](BRA_MDinfantry_3-4-3.png)|
|BRA_MDinfantry_3 · 5|Standard stress|M4keymod|[Poses](BRA_MDinfantry_3-5-1.png) · [Detail](BRA_MDinfantry_3-5-2.png) · [Gear](BRA_MDinfantry_3-5-3.png)|
|BRA_MDinfantry_3 · 6|Standard stress|M4keymod|[Poses](BRA_MDinfantry_3-6-1.png) · [Detail](BRA_MDinfantry_3-6-2.png) · [Gear](BRA_MDinfantry_3-6-3.png)|
|ITA_SOF2_winter · 1|Standard stress|M4sopmod|[Poses](ITA_SOF2_winter-1-1.png) · [Detail](ITA_SOF2_winter-1-2.png) · [Gear](ITA_SOF2_winter-1-3.png)|
|ITA_SOF2_winter · 2|Standard stress|M4sopmod_multicam|[Poses](ITA_SOF2_winter-2-1.png) · [Detail](ITA_SOF2_winter-2-2.png) · [Gear](ITA_SOF2_winter-2-3.png)|
|DEN_MDinfantry_4 · 1|Standard stress|M4keymod|[Poses](DEN_MDinfantry_4-1-1.png) · [Detail](DEN_MDinfantry_4-1-2.png) · [Gear](DEN_MDinfantry_4-1-3.png)|
|ITA_SOF3 · 1|Standard stress|M4sopmod_multicam|[Poses](ITA_SOF3-1-1.png) · [Detail](ITA_SOF3-1-2.png) · [Gear](ITA_SOF3-1-3.png)|
|ITA_SOF2 · 1|Standard stress|M4sopmod|[Poses](ITA_SOF2-1-1.png) · [Detail](ITA_SOF2-1-2.png) · [Gear](ITA_SOF2-1-3.png)|
|EEU_MDinfantry_3 · 1|Standard local|AK74M|[Poses](EEU_MDinfantry_3-1-1.png) · [Detail](EEU_MDinfantry_3-1-2.png) · [Gear](EEU_MDinfantry_3-1-3.png)|
|EEU_specialforce2 · 1|Standard stress|M4sopmod|[Poses](EEU_specialforce2-1-1.png) · [Detail](EEU_specialforce2-1-2.png) · [Gear](EEU_specialforce2-1-3.png)|
|EEU_specialforce2 · 2|Standard stress|ak12sof|[Poses](EEU_specialforce2-2-1.png) · [Detail](EEU_specialforce2-2-2.png) · [Gear](EEU_specialforce2-2-3.png)|
|GER_MDinfantry_1 · 1|Standard local|G36|[Poses](GER_MDinfantry_1-1-1.png) · [Detail](GER_MDinfantry_1-1-2.png) · [Gear](GER_MDinfantry_1-1-3.png)|
|GER_MDinfantry_1 · 2|Standard local|G36|[Poses](GER_MDinfantry_1-2-1.png) · [Detail](GER_MDinfantry_1-2-2.png) · [Gear](GER_MDinfantry_1-2-3.png)|
|GER_MDinfantry_1 · 3|Standard local|G3|[Poses](GER_MDinfantry_1-3-1.png) · [Detail](GER_MDinfantry_1-3-2.png) · [Gear](GER_MDinfantry_1-3-3.png)|
|GER_MDinfantry_1 · 4|Standard local|G3|[Poses](GER_MDinfantry_1-4-1.png) · [Detail](GER_MDinfantry_1-4-2.png) · [Gear](GER_MDinfantry_1-4-3.png)|
|GER_MDpanzergren_1 · 1|Standard local|G3|[Poses](GER_MDpanzergren_1-1-1.png) · [Detail](GER_MDpanzergren_1-1-2.png) · [Gear](GER_MDpanzergren_1-1-3.png)|
|GER_MDpanzergren_1 · 2|Standard local|G36|[Poses](GER_MDpanzergren_1-2-1.png) · [Detail](GER_MDpanzergren_1-2-2.png) · [Gear](GER_MDpanzergren_1-2-3.png)|
|GRE_SOF2 · 1|Standard stress|M4sopmod|[Poses](GRE_SOF2-1-1.png) · [Detail](GRE_SOF2-1-2.png) · [Gear](GRE_SOF2-1-3.png)|
|GRE_SOF2 · 2|Standard stress|M4sopmod|[Poses](GRE_SOF2-2-1.png) · [Detail](GRE_SOF2-2-2.png) · [Gear](GRE_SOF2-2-3.png)|
|GRE_SOF2 · 3|Standard stress|HK416A7|[Poses](GRE_SOF2-3-1.png) · [Detail](GRE_SOF2-3-2.png) · [Gear](GRE_SOF2-3-3.png)|
|DEN_MDinfantry_2 · 1|Standard local|C7A2|[Poses](DEN_MDinfantry_2-1-1.png) · [Detail](DEN_MDinfantry_2-1-2.png) · [Gear](DEN_MDinfantry_2-1-3.png)|
|DEN_MDinfantry_2 · 2|Standard local|C7A2|[Poses](DEN_MDinfantry_2-2-1.png) · [Detail](DEN_MDinfantry_2-2-2.png) · [Gear](DEN_MDinfantry_2-2-3.png)|
|DEN_MDinfantry_2 · 3|Standard stress|M4A1|[Poses](DEN_MDinfantry_2-3-1.png) · [Detail](DEN_MDinfantry_2-3-2.png) · [Gear](DEN_MDinfantry_2-3-3.png)|
|CZE_MDinfantry_1 · 1|Standard local|USA_M16|[Poses](CZE_MDinfantry_1-1-1.png) · [Detail](CZE_MDinfantry_1-1-2.png) · [Gear](CZE_MDinfantry_1-1-3.png)|
|CZE_MDinfantry_1 · 2|Standard local|vz58|[Poses](CZE_MDinfantry_1-2-1.png) · [Detail](CZE_MDinfantry_1-2-2.png) · [Gear](CZE_MDinfantry_1-2-3.png)|
|CZE_MDinfantry_1 · 3|Standard local|vz58|[Poses](CZE_MDinfantry_1-3-1.png) · [Detail](CZE_MDinfantry_1-3-2.png) · [Gear](CZE_MDinfantry_1-3-3.png)|
|CZE_MDinfantry_1 · 4|Standard local|vz58|[Poses](CZE_MDinfantry_1-4-1.png) · [Detail](CZE_MDinfantry_1-4-2.png) · [Gear](CZE_MDinfantry_1-4-3.png)|
|KOR_SOF3 · 1|Standard stress|MK18|[Poses](KOR_SOF3-1-1.png) · [Detail](KOR_SOF3-1-2.png) · [Gear](KOR_SOF3-1-3.png)|
|FIN_MDinfantry_3_winter · 1|Standard local|rk62|[Poses](FIN_MDinfantry_3_winter-1-1.png) · [Detail](FIN_MDinfantry_3_winter-1-2.png) · [Gear](FIN_MDinfantry_3_winter-1-3.png)|
|FIN_MDinfantry_3 · 1|Standard local|rk62|[Poses](FIN_MDinfantry_3-1-1.png) · [Detail](FIN_MDinfantry_3-1-2.png) · [Gear](FIN_MDinfantry_3-1-3.png)|
|HEZ_MDinfantry · 1|Standard local|AKM|[Poses](HEZ_MDinfantry-1-1.png) · [Detail](HEZ_MDinfantry-1-2.png) · [Gear](HEZ_MDinfantry-1-3.png)|
|HEZ_MDinfantry · 2|Standard stress|SOV_AKM|[Poses](HEZ_MDinfantry-2-1.png) · [Detail](HEZ_MDinfantry-2-2.png) · [Gear](HEZ_MDinfantry-2-3.png)|
|LAT_MDinfantry_2 · 1|Standard local|G3|[Poses](LAT_MDinfantry_2-1-1.png) · [Detail](LAT_MDinfantry_2-1-2.png) · [Gear](LAT_MDinfantry_2-1-3.png)|
|FIN_MDinfantry_2 · 1|Standard local|rk62|[Poses](FIN_MDinfantry_2-1-1.png) · [Detail](FIN_MDinfantry_2-1-2.png) · [Gear](FIN_MDinfantry_2-1-3.png)|
|FIN_MDinfantry_2_winter · 1|Standard local|rk62|[Poses](FIN_MDinfantry_2_winter-1-1.png) · [Detail](FIN_MDinfantry_2_winter-1-2.png) · [Gear](FIN_MDinfantry_2_winter-1-3.png)|
|FIN_MDinfantry_1 · 1|Standard local|rk62|[Poses](FIN_MDinfantry_1-1-1.png) · [Detail](FIN_MDinfantry_1-1-2.png) · [Gear](FIN_MDinfantry_1-1-3.png)|
|FIN_MDinfantry_1_winter · 1|Standard local|rk62|[Poses](FIN_MDinfantry_1_winter-1-1.png) · [Detail](FIN_MDinfantry_1_winter-1-2.png) · [Gear](FIN_MDinfantry_1_winter-1-3.png)|
|CHI_MDinfantry_1 · 1|Standard local|AKM|[Poses](CHI_MDinfantry_1-1-1.png) · [Detail](CHI_MDinfantry_1-1-2.png) · [Gear](CHI_MDinfantry_1-1-3.png)|
|CHI_MDinfantry_1 · 2|Standard local|AKM|[Poses](CHI_MDinfantry_1-2-1.png) · [Detail](CHI_MDinfantry_1-2-2.png) · [Gear](CHI_MDinfantry_1-2-3.png)|
|CHE_MDinfantry · 1|Standard local|AK74|[Poses](CHE_MDinfantry-1-1.png) · [Detail](CHE_MDinfantry-1-2.png) · [Gear](CHE_MDinfantry-1-3.png)|
|CHE_MDinfantry · 2|Standard local|AK74|[Poses](CHE_MDinfantry-2-1.png) · [Detail](CHE_MDinfantry-2-2.png) · [Gear](CHE_MDinfantry-2-3.png)|
|IRQ_MDinfantry_2 · 1|Standard local|AK74M|[Poses](IRQ_MDinfantry_2-1-1.png) · [Detail](IRQ_MDinfantry_2-1-2.png) · [Gear](IRQ_MDinfantry_2-1-3.png)|
|IRQ_MDinfantry_2 · 2|Standard local|AKM|[Poses](IRQ_MDinfantry_2-2-1.png) · [Detail](IRQ_MDinfantry_2-2-2.png) · [Gear](IRQ_MDinfantry_2-2-3.png)|
|IRQ_MDinfantry_2 · 3|Standard local|AKM|[Poses](IRQ_MDinfantry_2-3-1.png) · [Detail](IRQ_MDinfantry_2-3-2.png) · [Gear](IRQ_MDinfantry_2-3-3.png)|
|IRQ_MDinfantry_2 · 4|Standard local|AK74M|[Poses](IRQ_MDinfantry_2-4-1.png) · [Detail](IRQ_MDinfantry_2-4-2.png) · [Gear](IRQ_MDinfantry_2-4-3.png)|
|IRQ_MDinfantry_3 · 1|Standard local|AK74M|[Poses](IRQ_MDinfantry_3-1-1.png) · [Detail](IRQ_MDinfantry_3-1-2.png) · [Gear](IRQ_MDinfantry_3-1-3.png)|
|IRQ_MDinfantry_3 · 2|Standard stress|ak12|[Poses](IRQ_MDinfantry_3-2-1.png) · [Detail](IRQ_MDinfantry_3-2-2.png) · [Gear](IRQ_MDinfantry_3-2-3.png)|
|ENG_MDinfantry1_desert · 1|Standard local|FAL|[Poses](ENG_MDinfantry1_desert-1-1.png) · [Detail](ENG_MDinfantry1_desert-1-2.png) · [Gear](ENG_MDinfantry1_desert-1-3.png)|
|ENG_MDinfantry1_desert · 2|Bullpup local|L85A1|[Poses](ENG_MDinfantry1_desert-2-1.png) · [Detail](ENG_MDinfantry1_desert-2-2.png) · [Gear](ENG_MDinfantry1_desert-2-3.png)|
|ENG_MDmarine1 · 1|Standard local|FAL|[Poses](ENG_MDmarine1-1-1.png) · [Detail](ENG_MDmarine1-1-2.png) · [Gear](ENG_MDmarine1-1-3.png)|
|ENG_MDmarine1 · 2|Bullpup local|L85A1|[Poses](ENG_MDmarine1-2-1.png) · [Detail](ENG_MDmarine1-2-2.png) · [Gear](ENG_MDmarine1-2-3.png)|
|ENG_MDinfantry1 · 1|Bullpup stress|ENG_L85|[Poses](ENG_MDinfantry1-1-1.png) · [Detail](ENG_MDinfantry1-1-2.png) · [Gear](ENG_MDinfantry1-1-3.png)|
|ENG_MDinfantry1 · 2|Standard local|FAL|[Poses](ENG_MDinfantry1-2-1.png) · [Detail](ENG_MDinfantry1-2-2.png) · [Gear](ENG_MDinfantry1-2-3.png)|
|ENG_MDinfantry1 · 3|Bullpup local|L85A1|[Poses](ENG_MDinfantry1-3-1.png) · [Detail](ENG_MDinfantry1-3-2.png) · [Gear](ENG_MDinfantry1-3-3.png)|
|ENG_MDinfantry1 · 4|Standard local|FAL|[Poses](ENG_MDinfantry1-4-1.png) · [Detail](ENG_MDinfantry1-4-2.png) · [Gear](ENG_MDinfantry1-4-3.png)|
|ENG_MDinfantry1 · 5|Bullpup local|L85A1|[Poses](ENG_MDinfantry1-5-1.png) · [Detail](ENG_MDinfantry1-5-2.png) · [Gear](ENG_MDinfantry1-5-3.png)|
|ENG_MDinfantry1 · 6|Bullpup local|aug|[Poses](ENG_MDinfantry1-6-1.png) · [Detail](ENG_MDinfantry1-6-2.png) · [Gear](ENG_MDinfantry1-6-3.png)|
