# Infantry comparison gallery

The top row is main at `4272142e2697522634adc8a17551b785e6b2ed01`. The bottom row is `e7b468977aa9e90ae294ce080654ee7329543b17`. These are offline Mesa renders using the selected diffuse DDS, stored mips, skin weights and posed vertex normals. Lighting, alpha tests, right-hand gear and placement approximate the game. Each PNG compares the same shot twice. The left and right cuff views use support 36, sleeves and grips use attack 32, the collar and knees use support 0, the belt uses support 36 and the boots use a synthetic stride. The 96-pixel map view is enlarged.

Local means the body has assigned mod clips for idle, attack and support. Stress means those clips substitute for unavailable game animations. Both strides and three interpolated lowering poses are synthetic in all cases. No native movement, shadows, shader or state-selection test was possible.

[Mesh and cache results](measurements.csv) · [19,140 paired frames](screens.csv) · [Stride-one wrist screens](wrists.csv) · [Body bindings and right-hand weapons](bindings.csv) · [Original zero-based face IDs by enclosing shell and bone](shells.json)

Additional close-ups of the original and revised hands are shown for [EEU_MDinfantry_3](EEU_MDinfantry_3-1-4.png), [ENG_MDmarine1](ENG_MDmarine1-1-4.png), [FRA_MDinfantry_4_winter](FRA_MDinfantry_4_winter-1-4.png), [FRA_MDparatrooper_3](FRA_MDparatrooper_3-1-4.png), [GER_MDpanzergren_1](GER_MDpanzergren_1-1-4.png).

### How to read the comparisons

The first pass at f0272f5586 removed only enclosed triangles and preserved all rendered samples. These 50 feature binaries include 26 follow-up repairs. We reused the earlier paired results for 24 byte-identical files. Every new image difference must be covered by the projected edited triangles in either version. See the final column in screens.csv. The wrist table checks a separate 200 by 200 stride-one crop on each side at support 36. Its counts of split corners are model-wide. Changes in silhouette are expected at the wrists.

[Repair choices](repairs.csv) · [Main hand weights](original-sockets.csv) · [Draft hand weights](hand-sockets.csv) · [Weapon and wrist intersections](contacts.csv) · [Dense transition checks](blends.csv)

RH restores 25 packed corners to RightHand where the earlier #7891 and #7910 repairs match positions, original influences and adjacent triangles. LS uses the same fixed left sleeve and its 22-triangle bridge between existing outer and lining rims. It requires exact source matches including UV, normals and tangents. The hand records affected by zero-scale equipment helpers fall from 30 to 19 on RH bodies. The left fingers remain angular and can still separate. The hand tables compare idle 15, attack 32 and support 36 in both families. Split tolerance is 0.1% of the bind diagonal.

Contact columns sum lengths of triangle intersections in model units. They are a screening proxy for clipping. The first file compares the first draft to this revision on all 748 stored frames plus 10 lowering and stride stress poses. The second covers 152 synthetic blends, 19 steps each between idle and aim, aim and support, support and idle, and firing and support in both families. Only affected patches are measured against each resolved right-hand weapon. Cuff-versus-hand rows compare the affected sleeve including the inner lining to the whole hand. Contact along the inside is expected. The blend index starts at zero, standard first. No accepted patch increases measured weapon intersection length at any tested step. Unchanged gear can still clip or float.

The shell data identifies the original removed triangles and their enclosing surfaces. The first pass checked every barrier at every stored diffuse level, with UV padding and wrapping. Modeled caches start cold for each draw. FIFO and LRU count misses. Fetch columns count bytes with direct-mapped 64-byte lines and 80-byte packed records. DDS sizes count unique body maps per mesh. No performance timing is implied.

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
