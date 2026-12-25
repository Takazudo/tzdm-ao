# tzdm-ao-1u routing attempts · width decision

**14HP selected: 12HP did not route over a continuous inner AGND plane.** Every 12HP run stalled with 17–50 connections open, and the final placer cannot fit all 97 parts on the 12HP board. 14HP (70.8 face, 70.0 × 21.6 board) routes completely: KiCad DRC with schematic parity reports 0 violations, 0 unconnected and 0 parity issues.

Router: freerouting 2.1.0 (`-mt 1`, single process). It runs through `cad/route/FrDriver.java`, a watchdog that snapshots the best session and stops the job, because the 2.1.0 CLI ignores its pass and time limits. Runs used a 480–1800 s budget. "Open" counts connections still unrouted when the session is imported into KiCad.

## Every 12HP run left connections open

| Run | Change from the previous run | Open at the end |
| --- | --- | --- |
| t1 | No plane; In1 routed as a signal layer | 0, but no AGND plane, so it fails the brief |
| t2, t3 | In1 a plane (`type power`); phase-A greedy placement | ~50 |
| t4 | Clearances relaxed toward the JLC minima | ~39 |
| t6 | AGND SMD pads fanned out to In1 before routing | ~31 after 10 min |
| t8, t9 | Sense clearance 0.25 → 0.20; router widths 0.15 signal / 0.25 power | 17–20 at the minimum |
| final pipeline | Locality placer (power-entry chain, critical parts at IC pins, refinement) with 0.30 / 0.25 / 0.20 courtyard gaps | not placeable: D18, D17 or D5 has no legal position |

The 12HP board is 59.8 × 21.6. Six THT keepouts and the J4 header take most of the rear, and the rear courtyards alone need 753 mm² of 1292 mm². The sense and power classes need 0.20 clearance, so the 0.15/0.15 signal grid has no room for the bridge diodes and the summing networks to stay near their IC pins.

## 14HP: placement locality, not width, closed the last connections

| Run | Change | Open at the end |
| --- | --- | --- |
| t5 | 14HP with the phase-A greedy placer | ~37 |
| t10 | AGND fanout plus Kelvin pre-route | 3 at the minimum |
| t11 | Kelvin lanes through the middle of the board | plateau ~12 |
| t12 | Kelvin lanes along the bottom edge; sense leg routed first | 9 at the minimum |
| t13, t14 | Courtyard gap 0.30 | plateau 3–4 |
| t16 | Wirelength refinement (both sides, 4 rotations, 3 mm window) | 3; the grid maze finisher (`cad/maze.py`) closed all 3 |
| t18, t19 | Power-entry chain at J4; critical and IC parts locked during refinement | plateau 3 |
| t17 | Same pipeline, 480 s (committed before the pinout window) | freerouting reported 3 left; 0 open after import |
| t21 (not committed) | J4 pinout silk window reserved beside J4 after the ICs (54 parts move), 900 s | 6 after import; the finisher's rip-up cycled and left 7 nets open |
| t22, committed | Same placement, 1500 s; best snapshot | 0 open after import; one OFFSET_BUFFER via nudged 0.05 for hole-to-hole |
| t20 (not committed) | Critical parts placed before the power-entry chain (RN2 4.8 and RN3 6.2 from U2, instead of 11.1 and 15.3), 480 s | 5 after import; the finisher joined 2, then its rip-up crashed the KiCad 10 python bindings |

t20 would shorten the summing junctions (`board-review.md`). It needs a rip-up that does not hit the SWIG instability, or a longer freerouting budget, before it can replace the committed session.

## The committed board replays the committed session

`cad/build.sh` runs `route_board.py` without `--reroute`. That rebuilds the pre-route and imports `route/tzdm-ao-1u.ses`, so the build is deterministic and takes about 40 s. After the import, `route_board.py` moves any router via closer than 0.45 hole-to-hole to another drill the shortest distance that keeps every clearance; the Specctra via clearance does not enforce hole-to-hole.

t21/t22 were needed because the J4 pinout had been placed under the RV2 body on the front silk. The placer now reserves a rear silk window beside J4 before the power-entry chain. Reserving it later leaves no window within 3 mm of J4 (tested after the power-entry chain and after the critical parts). `route_board.py --reroute --seconds N` re-runs freerouting and writes a new session. The maze finisher runs after every import and asserts that nothing is left open.

## A10 (issue #24): the plane moved to In2, RN2/RN3 at U2

**Adopted: routing `a10`** (`cad/layout.py` `ROUTINGS`, default). The A4 board stays reproducible with `AO1U_ROUTING=a4` (byte-identical to the A4 commit) and is the comparator in `routing-compare.md`. Same rules, same clearances, same fit checks; freerouting 2.1.0 (`freerouting-2.1.0.jar`, 66,978,394 bytes, SHA-256 `2c07d58f75dac03782664081e7a58b41c25400d871a9fcf166a2ea6fe60d5def`, the GitHub release asset; the repo pins no hash), `-mt 1`, 1500 s.

| Run | Change | Result |
| --- | --- | --- |
| a10 t1 | Plane on In2, tracks on F/In1/B; critical parts before the power-entry chain | 7 open after import; the finisher's whole-net rip-up cycled (IN_PROT ↔ CV_PROT), 6 left. Placement wirelength 1224 vs 1078: R7, R3, R11 stranded 10–25 mm from their nets |
| a10-plane t2 | Plane on In2, A4 placement, re-routed | 5 open after import; finisher left 4. The A4 placement routes only marginally (A4 t22 needed a lucky snapshot) |
| a10 t3 | t1 + an 8 mm refinement window (2 sweeps, then 3 mm × 2): wirelength 1070 | freerouting plateau 4; 5 open after import. **The negotiated finisher closes all 5 in 35 s** (committed `route/tzdm-ao-1u-a10.ses`) |
| a10 t4 (not committed) | t3 with ATTEN_SJ/INV_SJ/SUM_SJ/OUT_FB restricted to B (Specctra `use_layer`) | 10 open; INV_SJ ↔ SUM_SJ cycled, 1 left |
| a10 t5 (not committed) | t3's session, then the SJ copper off B stripped and re-joined on B by the finisher | routed, but 1259 segments, 133 vias and maze staircases on B; rejected |
| a10-plane (reference) | A4 session replayed with its In2 wires on In1 | 0 open, identical lengths; kept as `AO1U_ROUTING=a10-plane` for the return-path effect alone |

- The negotiated finisher (`maze.finish(negotiated=True)`, used by `a10`): a walled-in net may cross other unlocked signal copper at a per-cell cost of 4 × 2^(times that net was ripped), and only the segments and vias it actually hits are removed; the victims re-join locally. Afterwards stubs left by partial rip-ups are removed, unless removing one would split its net, in which case its overhanging free end is cut back to its first contact. The A4 whole-net rip-up stays the `a4` path.
- Why a10 over a10-plane: both give the solid In2 plane next to B. a10 also halves INV_SJ and SUM_SJ, brings RN2/RN3 6 mm closer to U2 and saves 66 mm of copper, at the cost of a longer ATTEN_SJ (13.8 → 20.9, 11.9 on F, 2 vias). Numbers in `board-review.md` and `routing-compare.md`.
- `route_board.py --reroute --keep DIR` keeps the DSN, router log and both sessions for review.

## J4 Eurorack header: the a10 session re-cut for the new placement

J4 became the PZ254V-12-10P 2×5 header between the RV1 and RV2 mounting tabs. The placer re-packed 70 parts around it, so `route/tzdm-ao-1u-a10.ses` was re-run (`route_board.py --reroute`). The `a4` and `a10-plane` sessions belong to the JST placement: they replay only at fb64025, and `routing-compare.md` keeps their measured numbers from there.

| Run | Change | Result |
| --- | --- | --- |
| j1 (1800 s) | J4 at its first position, stock courtyard | plateau 4; 1 open after import (VCC at U5.11). The finisher ripped FAULT_N for it, then FAULT_N stuck between U5 pins 9 and 11 |
| j2 (1500 s) | As j1 | 2 open after the finisher (FAULT_N, MANUAL_OFFSET) |
| j3 (1200 s) | As j1 | routed, but superseded: tightening the J4 courtyard to the XFCN body moved the placement |
| j4 (1500 s) | J4 courtyard = XFCN body + 0.25; placement re-packed | **0 open after import** (best snapshot). Committed. Three LOUT_SNS segments from the snapshot crossed a LOUT_HALF via; `route_board.py` now drops router segments within the class clearance of other-net copper, and the finisher re-joined LOUT_SNS |
| j5 (1200 s), j6 (1800 s) | As j4 | 5 and 7 open after import; not used |

Return-path and decoupling numbers fell with the re-pack (`board-review.md`).

## A18 (issue #40): decoupler placement groups, routing `a18`

**Adopted for review: routing `a18`, candidate A2** (`cad/layout.py` `ROUTINGS['a18']`, session `route/tzdm-ao-1u-a18.ses`). The board also takes the A17/A18 lands: R7/R9 on `R_0805_2012Metric` (RT0805BRD07101KL) and D9/D14/D19 on `LED0402-XL-1005UWC`. Same rules, clearances, keep-outs and 14HP outline; freerouting 2.1.0, `-mt 1`. Metrics: `a18-metrics.json` (bypass paths from `hardware/shared/test/routed_paths.py`, copper from `measure_routing.py`). Images: `cad/drawings/a18/` from `test/a18_views.py`.

What `a18` adds to `a10`, all in `cad/gen_board.py` and `cad/route_board.py`:
- Placement groups: right after the ICs, each 100 nF decoupler (and C3 at U6.2) takes the legal spot with the shortest stub to its supply pin. It sits on the IC's side, rail pad facing the pin tip, and the straight stub keeps power-class clearance from the IC's other pins and from THT keep-outs. When no such spot exists within 4 mm, the opposite side through one via is tried, then both within 6 mm. The stub and via areas become keep-outs for every later part, the refinement included. `route_board.py` draws the stubs locked before anything else.
- OUT_SENSE (U5.5 to R17.1) is pre-routed on In1 along the first clear lane from the top edge.
- SW_EN: U5 pins 6/7 and 14/15 are bridged in pairs and joined through two vias by one In1 track under the package. Without it, the best run left only SW_EN open.
- The REF5050 output network (C5, R6, C4) is placed and locked at U6 straight after the groups.
- `remove_covered` drops router segments lying wholly on a same-net segment, which KiCad reports as dangling.

| Candidate / run | Change | Result |
| --- | --- | --- |
| A, runs 1–4 (25–60 min) | groups + stubs + OUT_SENSE lane | 9, 5, 3 and 9 open after import. The negotiated finisher cycled and ended with 8–11 open (U5 escape: SW_EN, IN_PROT, CV_PROT; references) |
| A, run 5 | without C3 in the groups | finisher closed all; one LIN_P stub removal then split the net (not used) |
| A, run 6 | U5 decouplers not scripted | 10 open after import (stopped) |
| A1, run H2 | A + SW_EN bridge | **0 open after import**; routed, DRC 0. Rejected: the groups pushed C5/R6 away from U6, so REF_OUT grew 20.6 → 59 mm |
| A2, runs J1–J3 | A1 + REF5050 output network locked at U6; refiner respects the stub keep-outs | J1 6 open (stopped); J2 routed (REF_OUT 28.3, C12 32.6 mm); **J3 routed (2 open, closed by the finisher), committed** |
| A3, runs K1–K3 | A2 with U6 rotated 180° (output pins facing U1) + a reserved U5.3 ground via | 4, 12 and 7 open after import; plateau 6–17; the finisher did not close them. Not routed |
| B (placement only) | every decoupler on the opposite side over its pin, one via each | **Not placeable**: D8 finds no legal position once ten front decouplers take the space under the pots and jacks |

Strategy B could not be placed at all, so the comparison is A2 against the `a10` baseline. Group placement routes much less readily than `a10` did: one run in three completes, against the 1–2 open that `a10` j4 reached.

### Before (750362a, `a10`) and after (A2)

| Metric | Before | After |
| --- | --- | --- |
| Decoupler path mean (10 × 100 nF) | 6.12 mm | **4.16 mm** |
| Within 2.1 mm / within 5 mm | 0 / 5 | **5 / 9** |
| C7→U1.4, C8→U1.11 | 9.68 / 14.12 (1 via) | 2.10 / 2.10 |
| C11→U2.4, C12→U2.11 | 2.53 / 11.68 (2 vias) | 2.02 / **21.66 (4 vias)** |
| C15→U3.4, C16→U3.11 | 6.03 / 2.11 | 3.88 (1 via, C15 on F) / 2.15 |
| C19→U4.8, C20→U4.4 | 4.84 / 2.14 | 2.14 / 2.14 |
| C21→U5.11, C22→U5.2 | 5.10 (2 vias) / 3.01 (1 via) | 1.65 / 1.76 |
| C3→U6.2 | 11.83 | **2.79** |
| OUT_SENSE | 61.16 mm, 8 vias | **44.53 mm, 2 vias** |
| OUT_TIP (both Kelvin legs) | 128.6 | 117.0 |
| OUT_DRV | 59.4 | 5.8 |
| OUT_FB | 15.0, 2 vias | 14.2, 0 vias |
| ATTEN_SJ / INV_SJ / SUM_SJ | 12.6 (2 vias) / 11.8 / 16.1 | **17.7 (3 vias)** / 11.9 / 12.8 |
| REF_OUT | 20.6 | **30.9** (92 % over tight AGND, was 71 %) |
| CV_PROT / IN_PROT | 18.0 / 10.0 | **38.8** / 12.3 |
| Signal length over tight AGND | 71.3 % | 72.7 % (pre-header 79.1 %) |
| In2 AGND plane | 1 piece, 83.9 % | 1 piece, 84.1 %, no tracks |
| Copper | 1808 mm, 139 vias | 1780 mm, 132 vias |

Targets not met, with the reason:
- C12 at U2.11: U2.11 points at the RV1 pins, and the front above it is the RV1 body, so no straight stub or through-via spot exists within 6 mm. The router's path is longer than before. Fixing it needs U2 rotated or moved, which re-packs the centre of the board.
- Within 2.1 mm: five of ten. The TSSOP-8 pins (C19/C20) and U3.11 (C16) stop at 2.14–2.15 mm, because the 0.30 courtyard gap is kept. C15 sits on F with one via.
- REF_OUT is 10 mm over the baseline. Its route length is set by the U6-to-U1 distance (about 21 mm straight). Turning U6 so its output faces U1 (A3) did not route. REF_OUT is the 10 µF-bypassed output of the R6/C5 filter, and U1.10 draws only bias current, so the extra length adds no DC error. It is now 92 % over tight AGND.
- ATTEN_SJ (+5 mm, 3 vias) and CV_PROT (+21 mm) are longer. OUT_MID (R15 on F at U3, R16 on B at U5) now crosses the card, which is why OUT_DRV is short. All of it lies inside the Kelvin loop.

## A22 (issue #57): soft-start parts and re-pack, routing `a22`

**Adopted: routing `a22`, strategy A** (`cad/layout.py` `ROUTINGS['a22']`, session `route/tzdm-ao-1u-a22.ses`). The board takes the A20 soft-start parts (Q1/Q2 AO3401A/AO3400A, C27–C30, R31–R36) and the A21 value changes (CC0603KRX7R9BB104, 1N4148W-7-F; same lands). Same rules, clearances, keep-outs, J4 end-stop zones and 14HP outline; freerouting 2.1.0, `-mt 1`. `a18` replays only at edd48e0, before the soft-start parts. Metrics: `a22-metrics.json` from `test/a22_metrics.py`. Images: `cad/drawings/a22/`.

What `a22` adds to `a18`, all in `cad/gen_board.py` and `cad/route_board.py`:
- Soft-start in the power chain (`soft_start`): D2, D1, then each FET at its SS14 output, then R2/R1 at the FET drain and C2/C1. Each FET's gate network (hold, Miller, series, pull-on, divider) is placed and locked within `GATE_REACH` = 4.5 mm of the gate (R31/R34 of the Miller node); if it does not fit, the FET takes its next legal spot on a 0.5 mm search grid. The FET and its network share one side; the power entry may use either side. Result: Q1 on B beside J3, Q2 on F beside U4, each with its network on its own side. Nearest pad to the gate pad: C27/C29 2.4 mm, C28/C30 4.2 mm, R33/R35 3.7 mm, R32/R36 4.4 mm; R31/R34 sit 6.2 mm away because they are placed at the Miller node (C28/C30 pad 2).
- Each FET drain gets a 0.8 mm-margin pour around the SOT-23 on its own side (`fet_copper`, priority above the AGND pour, solid connection) for the ~0.7 W, ~20 ms start-up pulse. POS_SOFT/NEG_SOFT are in the power class.
- `extra_critical`: R9/R10 at U5.13 (CV_PROT) and R7/R8 at U5.16 (IN_PROT) are placed with the precision parts.
- `big_early`: test pads, then the large leftovers (SOD-123 bridges, SOT-23 clamps) before the 0603s. `late_place`: a part the greedy pass strands is placed against the refined state.
- `gnd_via` / `agnd_first`: the U5.3 ground via spot is kept clear on both sides and fanned out first; with the denser board, a front part over U5 otherwise took it.
- `remove_spurs`: after the zone fill, unlocked spurs the negotiated finisher leaves with a free end (KiCad `track_dangling` / `via_dangling`) are removed when the net stays one island.

| Strategy / run | Change | Result |
| --- | --- | --- |
| SOIC-14 trial (local, not committed) | U1–U3 on OPA4197IDR SOIC-14, soft-start included | **(b) does not fit**: no SOIC centre between J1/J2 (U1's site); only the RV1 band, the RV2 band right of the J4 pinout window and the x≈59 column take one. Three anchor sets left 1, 3 and 5 parts unplaced (TSSOP with the same placer: 0); C3→U6.2 28.7 mm straight. Manager kept TSSOP (#57) |
| a18 placer + soft-start, unchanged order | Q/gate parts as ordinary leftovers | placed, but gate networks scattered up to 15 mm from their FETs; rejected |
| A0 | gate networks locked at their gates after the power chain | 1–3 SOD-123 bridges or test pads with no legal position |
| **A** | + `big_early`, late placement, `gnd_via` | **all 109 placed** |
| B1 (placement only) | A with U2 turned 90° so C12 gets a stub at U2.11 | **Not placeable**: C11 then has no stub at U2.4, and Q1's gate network finds no spot within 4.5 mm |
| B2 (placement only) | A with U2 moved beside RV2 (anchor 47.6, 21) | **Not placeable**: Q1's gate network finds no spot |
| B3 (placement only) | A with the power chain and FET clusters placed before the decoupler groups and precision parts | **Not placeable**: 1–4 SOD-123 bridges stranded |
| A, run 1 (1800 s) | | 11 open after import; **the finisher closed all**; DRC 0 after `remove_spurs`. **Committed** |
| A, runs 2–3 (1800 s) | | 13 and 6 open after import; finishers still cycling at 12 min, stopped |
| A-link, runs 4–8 (1500–2400 s) | C12 joined to U2.11 by a scripted grid path (12.2 mm on B, 0 vias) before freerouting | 8–14 open after import; the finisher failed (7–12 left) or cycled; run 1's session replayed over the link also did not close. The 12 mm B track under the RV1 pins walls off the summing-network corner |
| A-link-after | the same path added after routing | no free corridor left |

Strategy B moved the centre of the board (U2, then the power chain) to recover C12 and ATTEN_SJ; every version failed to place, because the soft-start adds about 85 mm² of courtyard to a rear that A18 already filled. Strategy A keeps the A18 IC sites and recovers the board through ordering, so it is the only placeable one.

### A22 metrics, A18 → A22 (mm, routed track path; zone excluded)

| Metric | A18 (before) | A22 (after) |
| --- | --- | --- |
| C7→U1.4 | 2.1 | 2.1 |
| C8→U1.11 | 2.1 | 2.1 |
| C11→U2.4 | 2.02 | 2.1 |
| C12→U2.11 | 21.66 (4 vias) | not on tracks |
| C15→U3.4 | 3.88 (1 via) | 3.88 (1 via) |
| C16→U3.11 | 2.15 | 2.15 |
| C19→U4.8 | 2.14 | 2.14 |
| C20→U4.4 | 2.14 | 2.14 |
| C21→U5.11 | 1.65 | 1.65 |
| C22→U5.2 | 1.76 | 1.84 |
| Decoupler path mean (routed) | 4.16 (10) | 2.23 (9) |
| Within 2.1 mm / within 5 mm | 5 / 9 | 5 / 9 |
| C3→U6.2 | 2.79 | 2.79 |
| REF_OUT | 30.89 (2 vias) | 27.74 (2 vias) |
| ATTEN_SJ | 17.73 (3 vias) | 17.61 (2 vias) |
| INV_SJ | 11.85 | 12.82 |
| SUM_SJ | 12.84 | 13.25 |
| CV_PROT | 38.84 (2 vias) | 13.19 (2 vias) |
| IN_PROT | 12.27 (2 vias) | 22.22 (2 vias) |
| OUT_SENSE | 44.53 (2 vias) | 44.53 (2 vias) |
| OUT_FB | 14.24 | 13.92 |
| OUT_TIP | 116.95 (2 vias) | 116.76 (2 vias) |
| OUT_DRV | 5.83 | 36.54 (2 vias) |
| Signal length over tight AGND | 72.7% | 68.8% |
| In2 AGND plane | 1 piece, 84.1%, 0.0 mm tracks | 1 piece, 83.6%, 0.0 mm tracks |
| Copper | 1779.5 mm, 132 vias | 2083.8 mm, 149 vias |
| DRC violations / unconnected | 1083 / 0 | 0 / 0 |

- The A18 DRC count (1083) is the A18 board checked against the A22 schematic (parity errors for the new parts), so it is not comparable.
- C12→U2.11 shows "not on tracks" because `routed_paths.py` splits VEE into two track groups that meet through the zone/pad, not a track; KiCad and `maze.islands` both report VEE as one island and DRC reports 0 unconnected. U2.11 faces the RV1 pins (see A18), and the scripted link runs above show it cannot be shortened without blocking the summing corner.

Acceptance not met, with the reason: REF_OUT 27.7 mm (target ≈20.6) and ATTEN_SJ 17.6 mm/2 vias (A10 12.6/2) stay long because U6/U1/U2 keep their A18 sites, and every strategy that moved them (B1–B3) failed to place. IN_PROT (+10 mm) and OUT_DRV (+31 mm) grew: R7/R8 now sit at U5.16 with the precision parts, and OUT_MID no longer crosses the card. CV_PROT recovered to 13.2 mm (A10 18.0), the decoupler mean is 2.23 mm (≤4.16), C3 2.79 mm (≤2.8), OUT_SENSE unchanged at 44.53 mm/2 vias.

### A22 review fixes (PR #64)

- `remove_spurs` now counts a via's contact with a filled same-net zone, and keeps a removal only if KiCad's connectivity, with zones, reports no new unconnected item. `late_place` keeps each part's allowed sides; only leftover parts may be deferred, and the power chain, FET clusters, ICs and critical parts stop the run if they find no spot. The rebuilt board is byte-identical to the committed one: same placement, same 36 spurs removed, DRC 0 / 0 unconnected / parity 0.
- C12→U2.11 has no legal routed stub. U2.11 (B) points at C12.2, 4.8 mm straight down, but the B corridor between the U2.10 AGND fanout via (128.6, 125.1) and RV1.2 (THT, Ø1.7 mm) is 0.645 mm, against 0.65 mm for a 0.25 mm power-class track at 0.20 mm clearance (trial track: DRC clearance 0.121 mm at RV1.2). Moving that via 0.1 mm up clears the gap but breaks clearance to IN_BUFFER (F, 0.131 mm) and SUM_NEG (In1, 0.166 mm). A grid search (`maze.astar`, power width, all layers except In2) finds no path from the C12.2 copper to U2.11 or to any VEE copper within 3 mm of it. There is no VEE pour; C12.2 reaches U2.11 through routed copper by way of C22.2 (U5 VEE): 47.8 mm, 7 vias (A18: 21.4 mm, 4 vias), by the copper-contact meter below.
- Bypass mean, same ten caps and same meter for both boards. `routed_paths.py` (pad-centre paths) cannot follow VEE through overlapping copper, so the copper-contact meter (`a22` review; whole segments between touching items, pad edge to pad edge) gives the with-C12 figures:

| Bypass mean | A18 | A22 |
| --- | --- | --- |
| `routed_paths.py`, nine caps without C12 | 2.22 | 2.23 |
| copper-contact meter, nine caps without C12 | 1.59 | 1.53 |
| copper-contact meter, all ten with C12 | 3.57 (C12 21.4, 4 vias) | **6.16** (C12 47.8, 7 vias) |

C12 is the one bypass regression: without it the nine caps match A18; with it the mean is worse than A18. Fixing it needs the U2 centre rerouted (U2.10 fanout via, IN_BUFFER, SUM_NEG), which the routing attempts above could not close.

### A22 U2 centre pass: C12 gets its own stub (supersedes "no legal routed stub" above)

`ROUTINGS['a22']['u2_vee_stub']` → `route_board.u2_vee_stub`, after the spur cleanup:
- U2.10's AGND fanout via (128.6, 125.1) blocked the only corridor, the RV1.2–RV1.3 gap. U2.10 now joins U2.12's fanout via through the TSSOP body on B, by a 0.25 mm loop 0.225 mm clear of U2.11's pad and 0.2 mm clear of the IN_BUFFER via (127.1, 122.39). Its own via is removed.
- U2.11's routed exit under the body to its F via is removed, and U2.11 reaches VEE through C12. The F via keeps the rest of VEE joined, and KiCad reports 0 unconnected.
- A locked 0.25 mm B stub runs U2.11 → between the AGND vias → RV1.2/RV1.3 gap → C12.2: 5.51 mm, 0 vias. The function checks the U2/C12 pad geometry and stops the build if it changes.
- Nothing else moved. Placement is unchanged, and IN_BUFFER, SUM_NEG, ATTEN_SJ, REF_OUT and every other metric net are unchanged. The In2 plane is still one piece at 83.6 %. DRC is 0 (all severities), with 0 unconnected and parity 0.
- First tries that failed:
  - Rerouting the stub beside the moved via: clearance to IN_BUFFER on F was 0.131 mm, and to SUM_NEG on In1 0.166 mm.
  - A new U2.10 via inside 2.5–3 mm: no legal spot, even with ATTEN_G/ATTEN_OUT/IN_BUFFER/SUM_NEG ripped up, and ATTEN_G/ATTEN_OUT then did not rejoin.
- C12 can't sit closer: no legal B spot within 7 mm of U2.11 exists outside the row below RV1, because of the rear THT relief at the RV1 pins. The 45° detour around RV1.2 sets the 5.5 mm floor (straight distance 4.81 mm).

| Bypass (`routed_paths.py`, ten caps) | A18 | A22 |
| --- | --- | --- |
| C12→U2.11 | 21.66 (4 vias) | **5.51 (0 vias)** |
| Mean with C12 | 4.16 | **2.56** |
| Mean without C12 | 2.22 | 2.23 |

## A24: slots of RV1 and RV2 corrected on the A22 routing

The Bourns drawing gives 10.6 over the outer edges of the mounting slots, so their centres are 4.4 from the axis, not 5.3. `route_board.correct_lugs` is the last step of the build. It moves the slots, makes their pads 2.3 wide (0.25 round the slot) and applies `cad/route/lug-correction.json` to the replayed A22 routing: 98 tracks and vias out, 123 in. The build stops if one of the 98 is not there.

- U2 (−0.21), D2 (+0.15) and R23 (−0.18) moved in X to keep their courtyards 0.2 from the slot pads. `check_fit.py` asks for 0.6 everywhere else; the owner approved 0.2 for these three parts on 2026-12-24. What ends at U2 moved with it.
- New paths: the drive leg of OUT_TIP on In1, VEE, REF5, LIN_SNS and LCV_DRV on F, ATTEN_OUT and OUT_AMP on B. OUT_TIP is still a Kelvin pair that meets only at J3.
- Letting the maze finisher repair the nets did not work: it ripped up REFN5 and joined the two OUT_TIP legs beside U5.

## A25: pins of the new jack on the A24 routing

The routing session keeps the pins of the first jack (`hardware/shared/gen/jack_pads.py`). `correct_jacks` in `cad/route_board.py` moves them to the pins of the HOAUC PJ-301CM, and `cad/route/jack-correction.json` replaces the tracks in the way: CV_CLAMP, IN_PROT, LCV_N, OFFSET_BUFFER, OFFSET_TIP and SW_EN. C26, R7, R16 and R33 move by 0.16 to 0.27 mm, because they were 0.29 to 0.40 mm from the new pads and the soldering room is 0.55 mm at least; VCC and POS_D go round them. KiCad DRC reports 0 violations and 0 unconnected items.
