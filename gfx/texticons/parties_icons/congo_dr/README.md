# DRC party interface logos

Nine distinct 22 x 22 RGBA DDS textures are registered in
`interface/MD_parties_icons.gfx`. The political-party localization and icon
lookups select these images; they do not change parties or gameplay.

| Party | Provenance | Artwork |
| --- | --- | --- |
| PALU | User-supplied party logo | Exact supplied fist, laurel and PALU lettering; resized only. |
| UDPS | User-supplied party logo | Exact supplied map, tools and UDPS lettering; resized only. |
| MPR | User-supplied party logo | Exact supplied green/yellow torch emblem with MPR lettering; resized only. |
| FONUS | Sourced party artwork | Flag artwork from the [FONUS website](https://fonusrdc.weebly.com/), independently consistent with the flag photographed in [2017 reporting](https://depeche.cd/2017/05/01/politique-la-serie-continue-la-secretaire-generale-adjointe-des-fonus-dolenghankoy-quitte-le-parti/). Its exact introduction date was not established; no claim is made that this version dates to 2000. |
| UFERI | Historical flag reproduction | [Flags of the World](https://www.crwflags.com/fotw/flags/cd%7Dmlc.html) documents a flag observed in 1992, reproduced by Rob Raeside in 2004 from Michel Lupant's report. Uses that existing reproduction, not newly invented artwork. This is an archival drawing, not an original party-issued image. |
| PDSC | Custom, not authentic | Sky-blue book and cross for Christian democracy and civilian institutions. No reliable historical emblem was located. |
| CPP | Custom, not authentic | Ochre triangular badge and a red popular assembly for the People's Power Committees. No reliable historical emblem was located. |
| PRN | Custom, fictional organization | Navy bridge and orange sunrise for the mod's interim Presidential Reconstruction Network. Not the PPRD logo. |
| CRC | Custom, alternate history | Purple diamond, invented woven royal cap and council staffs for a coalition of royal traditions. Does not claim to be any dynasty's authentic insignia. |

## Sources and research

- FONUS image: https://fonusrdc.weebly.com/uploads/8/8/5/4/88543476/12909523-1587248224920424-8189285567886489395-o_orig.jpg
- UFERI image mirror: https://www.fahnenversand.de/fotw/images/c/cd%7Duferi.gif
- PDSC background: https://fr.wikipedia.org/wiki/Parti_d%C3%A9mocrate_et_social_chr%C3%A9tien and https://www.adiac-congo.com/content/vie-des-partis-le-pdsc-relance-officiellement-ses-activites-78843
- CPP period documentation: https://www.africamuseum.be/nl/research/collections_libraries/human_sciences/libraries/contemporary_history/reference/16898/africa_museum

Research on November 20, 2026 included full French party names and abbreviations,
logo/emblem/flag searches, image searches, party pages, news photographs, historical
references and flag archives. Results for unrelated parties and companies, including
Ghana's CPP, Congo-Brazzaville's PCT, the distinct Congolese PDC, and the Swedish
Fonus business, were excluded. Failure to locate an emblem is not proof one never
existed. PRN and CRC are identified as invented organizations by the existing game
descriptions, rather than equated with similarly abbreviated real parties.

## Conversion and interface behavior

Original artwork is resized proportionally using Lanczos resampling and centered on
a transparent 22 x 22 canvas. Source backgrounds and colors remain intact. DDS is
uncompressed RGBA, matching existing party textures. No recoloring, redrawing,
background removal or cropping was applied to the three supplied logos. The same
conversion is used for the sourced and generated artwork.

CPP, PRN and PALU icon hooks use the same identity conditions as their existing name
hooks. When the AFDL is reconstituted, the PPRD is formed, or MNC-L wins the joint-list
nomination, those other organizations retain their existing icons. This prevents a
CPP/PRN/PALU logo from incorrectly labeling a different party.

The four custom images were created with the built-in image-generation tool. Design
briefs: PDSC, a blue book/cross badge; CPP, a triangular popular-assembly badge; PRN,
a bridge and sunrise; CRC, a purple diamond with an invented woven cap and council
staffs. They are illustrative game art, not historical evidence.
