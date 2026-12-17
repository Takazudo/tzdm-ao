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
| committed | Same pipeline, 480 s | freerouting reported 3 left; 0 open after import |
| t20 (not committed) | Critical parts placed before the power-entry chain (RN2 4.8 and RN3 6.2 from U2, instead of 11.1 and 15.3), 480 s | 5 after import; the finisher joined 2, then its rip-up crashed the KiCad 10 python bindings |

t20 would shorten the summing junctions (`board-review.md`). It needs a rip-up that does not hit the SWIG instability, or a longer freerouting budget, before it can replace the committed session.

## The committed board replays the committed session

`cad/build.sh` runs `route_board.py` without `--reroute`. That rebuilds the pre-route and imports `route/tzdm-ao-1u.ses`, so the build is deterministic and takes about 10 s. `route_board.py --reroute --seconds N` re-runs freerouting and writes a new session. The maze finisher runs after every import and asserts that nothing is left open.
