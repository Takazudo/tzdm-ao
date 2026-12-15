# A2 evidence ledger

Checked for comparison on 2026-12-15 UTC. Identifiers below point into [the URL and SHA-256 ledger](sources.json). PDF locators use zero-based file index / printed page, ADD for package addendum. The ledger locks the exact bytes read, not future downloads. Inspect changed documents before updating hashes. Manufacturer limits apply only at their documented conditions. This is authored candidate research. No exact fitted owner record or LCSC qualification has been created.

## Reconciliation at the pinned commit

Start at the [R01 source index](../reference/ao/r01/upstream.json), which gives 14 path-specific SHA-256 and Git blob pairs. The native audit requires a clean checkout of [d999b9294e7f78d4cff384ba3511597bba7894d7](https://github.com/Takazudo/zudo-osc-hole-field/tree/d999b9294e7f78d4cff384ba3511597bba7894d7). Additional paths below are relative to that revision.

| Evidence | Observation |
| --- | --- |
| `design/spec/modules/offset.py`, `io_partition.py`, `design/spec/instrument.py` and `design/partition/precision-tssop-retention.json` | Read family generation through `refined`, region reassignment, spare packing and template split. `schematic/zudo-osc-hole-field.kicad_sch` has A01–03 and A05–06 on offset, A04 on offset_tssop. |
| `schematic/sheets/offset*.kicad_sch`, `schematic/zudo-osc-hole-field.kicad_pro` | Project metadata v1, generator 10.0, sheet schema 20260306. Six × 90 actual references in the native hierarchy. No blanket BOM inference. |
| `schematic/boards/osc-{core,jack-right,control}.net` and `design/reports/board-net-tokens.json` | Decode partition tokens to original names. Native XML comparison on each instance gave 271/271 connected pins equal, excluding explicit no-connects. Combined sorted ref.pin/net SHA-256 `42b431b986b8ba245faa8e81f6727436927588e75416f77ce79fcdc725055da3`. Check both orientations and supply pins again on any new schematic. |
| `schematic/{sym,fp}-lib-table`, `symbols/zudo-osc-hole-field.kicad_sym` and `footprints/kicad` | All 25 used symbol names and 13 footprint files found. 12 declared models resolve from the board project root, zero from the shallower schematic root because of relative KIPRJMOD. R_1210_3225Metric has no declared model. File presence does not validate geometry. Require revision-matched symbols, footprints, verified STEP/WRL and native inspection in A3–A5 on a KiCad 10 Linux host. |
| `design/reports/current/offset.json` | Typical per cell +17.8/−14.78 and +5 draw 0.1 mA. Planning +31.425/−28.525 and +5 draw 0.3 mA. Worksheet's whole proposal 188.55/171.15/1.8 mA differs from narrative 196.95/173.55/1.8. Maxima null. Worksheet describes TMUX as an unadopted comparison. |
| `design/reports/spice/offset.json` and `design/spec/modules/spice/offset-*.cir` | Inspected the ideal VCVS projection. In [oracle](../reference/ao/r01/linear-oracle.json) order the rerun gave −0.999992, 0, 0.999992, −4.99998, 14.99990, −0.00000200012 and −2.99998 V. The fourth input combination has algebraic result −5 V. All within 1 mV internally, including an impossible hardware +15 V case. The wider 135-vector screen covers both overload signs. |

## Vendor drawings and operating limits

| Key and identity | Locator and limited finding |
| --- | --- |
| tmux7412f • TI SCDS404B | 2/3 Table 6-1, 4/5 `7.4, 7/8 `7.6, 32/33 `9.3.2.2, 35/36 Table 9-2, 40/ADD1. TMUX7412FRRPR RRP 16, 4 × 4 nominal, high connects, S protected and D unprotected. 8–44 V differential, VDD ≥5 V. 8.3 Ω typical from 0/1 and supply allocation from ±16.5 V conditions require requalification at local rails. |
| adg • Analog Devices ADG5412F/13F Rev C | 12/13 Table 7, figures 3–4 and 27/28 ordering guide. BRUZ RU-16 vs BCPZ-RL7 CP-16-17 exposed pad distinction. |
| opa4197 • TI SBOS737C | 6/7 offset and drift, 7/8 swing and IQ at data-sheet conditions, 34/ADD2 PW-14 listing. 1.5 mA per amplifier over temperature at no output load. 0.5 V at 2 kΩ used as study headroom only. |
| opa4196 • TI SBOS869 | 7/8 IQ, historical OPA4196IDR low-power quad, 140 µA typical per channel at no load. |
| lm393 • TI SLCS005AH | 5/6 LM393B common mode, saturation and total IQ (0.8 mA at 36 V over −40…85°C), 26/ADD5 LM393BIPWR. The bipolar half-scale inputs remain well below VCC−2 V. |
| ref50 • TI SBOS410O | 6/7 standard accuracy ±0.1%, 8 ppm/°C, 7/8 1.2 mA temperature allowance, 28/29 `9.4.1.1 bypass and ESR, 38/ADD7 REF5050AIDGKR. Verify VSSOP pin functions against new symbol. |
| ptv • Bourns PTV09 | Manufacturer PDF from frozen tree, 0/1 rear footprint and schematic, 1/2 PTV09A-4 and F shaft. Live PDF endpoint returned HTTP 403. [B103](https://www.digikey.com/en/products/detail/bourns-inc/PTV09A-4020F-B103/3534181) and [B104](https://www.digikey.com/en/products/detail/bourns-inc/PTV09A-4020F-B104/3781124) have distributor identities. Verify live availability and JLC acceptance. No stock promise. |
| jack • Thonk PJ398SM drawing v1 | Single sheet, top/side, land pattern and ±0.15 title block. The [current WQP518MA page](https://www.thonk.co.uk/shop/thonkiconn/) still links the same hash and specifies footprint equivalence. No exact new threaded bushing, nut tolerance or seating-plane guarantee. |
| pt6 • Piher PT6 via distributor | 1/2 order code, 2/3 V and H drilling, 4/5 fig 2. Body Ø6.3, 2.5/5 hole grid, K rotor and 6132 fit need confirmation. Standard life 1000 cycles is a service concern. Check long-life non-detent and factory shaft assembly. |
| pj • XKB PJ-320A Rev A0 via distributor | 0/1 outline and terminal map. 6.1 wide × 5.0 high, 6.8 including tails, nose 2.0, body 12.2, axis height 2.5. One-decimal general ±0.1. Verify terminal layout, drawing interpretation and insertion retention independently. |
| jst • JST PH | 0/1 THT layouts, 1/2 crimp contacts, 2/3 housing and headers. 0.8–1.6 PCB range, 2±0.05 nonaccumulating pitch, 7.9 length, 8 reference top mating and 9.6 side mating. Check tail and hole dimensions with vendor. |
| holes, rails • Intellijel | Two PNG originals from technical specifications. Nominal geometry only. See [fit assumptions, current process pages and comparison commits](FIT.md). |

**Open procurement checks.** Historical supplier fields including C2982617 and C9900052034 remain unverified. No assurance of label equivalence, JLC order code, life, availability, temperature profile or factory insertion. Recheck exact LED flux bins, clamp leakage, diode polarity and forward loss, resistor power, capacitor effective values, THT lead protrusions, light guides, harness termination and fit. Reject any alternate without an updated evidence and impact review.
