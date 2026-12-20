# tzdm-ao-3u routing record

The card is routed at **4HP (19.20 × 108 card, 20.00 panel)**. At 3HP (14.25 card) the router never closed. Ten documented attempts left at least 5 connections open (see the attempt log below), so the variant stepped to 4HP. 4HP is the A5 width ceiling and was not exceeded.

## Method

| Stage | Tool | Output |
| --- | --- | --- |
| Placement | `gen/gen_board.py` (group packer, pre-route keep-outs from `gen/preroutes.py`) | `placement.json` (positions and silk report) |
| Planes and pre-routes | `gen/route.py prep` | In2 AGND zone, locked Kelvin pair, SW_EN ties and U4 CLIP_N/REFN5 stubs, Specctra DSN with net classes |
| Autoroute | `gen/route.sh`: freerouting 2.1.0 through `gen/frdriver/Ao3uRoute.java`, 2 threads, 100 passes, keeps the best pass | `pass1.ses`, `pass1-log.txt`, `route.json` |
| Completion | `gen/route.py finish`: import session, drop router stubs, add `FIXUPS`, trim In2 beside J4, pour In1 VCC/VEE, fill, normalise | `../tzdm-ao-3u.kicad_pcb` |

Pre-route keep-outs: pre-routes that touch no pad are keep-outs from the start. Pre-routes that start on a pad (the U5 Kelvin stubs, the U4 stubs) become keep-outs when their part is placed, for the parts of each segment that lie outside that part's courtyard. The packer also rejects a position whose stubs would cross a courtyard that is already placed. The U5 OUT_TIP stubs reach Y 96.4–97.1, beyond U5's courtyard edge at Y 95.7. That keep-out moved R5 (FAULT_N pull-up) to a hinted spot at (4.90, 95.75), and moved U4 0.5 mm down.

`route.sh` accepts a session only when all of these hold. The driver exited 0: it exits 1 when the routing thread throws or no pass completed, and `pipefail` stops the script. The log ends with `best incomplete N`, and N equals the best `pass` line. The session file is not empty. KiCad's unconnected count after importing the session (`route.py open`, In2 filled, no FIXUPS) is at most the limit, which defaults to 3. Two rejected runs are in the attempt log (12 and 13).

`build.sh` refuses to apply `pass1.ses` when the DSN made from the current placement and rules differs from the one recorded in `route.json` (SHA-256 without the path line), or when the session's hash differs.

The driver is needed because the freerouting 2.1.0 CLI ignores its pass limit and timeout here and writes the session only when it finishes. The driver runs the passes itself, counts the open connections after each pass and saves the session whenever the count improves. The DSN routing boundary is inset 0.18 mm from the card edge. That is the 0.3 edge rule minus 0.12, the smallest class clearance, so no class can place copper closer than 0.3 to the edge. Router settings come from a private `java.io.tmpdir`, so the shared `/tmp/freerouting` settings file is neither read nor written.

### Net classes in the DSN (width / clearance, mm)

| Class | Nets | Width / clearance | Layers |
| --- | --- | --- | --- |
| signal | everything else | 0.15 / 0.12 | F, In1, B |
| power | VCC, VEE | 0.25 / 0.15 | F, In1, B |
| raw | POS_RAW, NEG_RAW, POS_D, NEG_D | 0.30 / 0.20 | F, In1, B |
| ground | AGND | 0.25 / 0.15 | F, In2, B |
| sense | SUM_SJ, ATTEN_SJ, INV_SJ, ATTEN_G, MANUAL_G, IN_CLAMP, CV_CLAMP, REF_NR | 0.15 / 0.20 | F, In1, B |
| refcore | REF5, REFN5 | 0.15 / 0.15 | F, In1, B |
| refs | REF_OUT, REF_RAW, REF_INV, OUT_SENSE, OUT_FB, OUT_TIP | 0.15 / 0.15 | F, In1, B |
| lamp | LIN_P/N, LCV_P/N, LOUT_P/N | 0.20 / 0.25 | F, In1, B |
| lampdrv | LIN/LCV/LOUT _DRV and _SNS, CLIP_N, CLIP_A | 0.15 / 0.15 | F, In1, B |

Lamp and lampdrv keep 0.50 to sense and to refcore, set as class-to-class rules. The `lamp to sense` DRC rule enforces 0.50 from all 14 lamp and lampdrv nets to SUM_SJ, ATTEN_SJ, INV_SJ, REF5 and REFN5. lampdrv nets are the rest of each lamp current loop (U3 output, sense resistor) and the CLIP LED loop. They are routed at signal width because they leave TSSOP pins between other U3 outputs. AGND is the only net allowed on In2.

### Pre-routes and fix-ups

- **OUT Kelvin pair** (`preroutes.py`). The ADG1611 drive switch (U5 S3, pin 9) and sense switch (U5 S4, pin 4) each run their own 0.25 mm OUT_TIP leg: B stub, via, then F to the J3 tip pad. The legs join only at that pad, so the sense leg carries no drive current. The router added no OUT_TIP copper (37.7 mm total, all pre-routed).
- **SW_EN ties**. U5 pins 6–7 and 14–15 are joined at the package edge.
- **U4 CLIP_N and REFN5 stubs** (`preroutes.py`). The LM393 pinout puts CLIP_N (pin 7) next to REFN5 (pin 6), with the pads 0.25 apart. A track from either pad centre would be 0.35 from the other pad. Both stubs therefore leave 0.135 off centre, on the side away from the neighbour. CLIP_N ties pin 7 to pin 1 under the body. Its closest approach to REF5 is 0.715, measured by `check_board.py`. REFN5 leaves the package edge before the router takes over. All CLIP_N and REFN5 copper outside the two pads is at least 0.51 apart. The DRC rule exempts only U4's own pad pairs, through `memberOfFootprint('U4')` on both items. `U4` is fixed at 90° so the stub offsets stay valid, and `route.py` asserts that each stub starts on its pad.
- **FIXUPS** (`route.py`), all re-measured on the A22 session (attempt 24), all checked by DRC. The router closed every connection, so FIXUPS completes none. It adds a direct 0.25 mm supply track from each first decoupler (C7, C8, C11, C12, C15, C16, C19, C20, C21, C22) and C3 to its IC pin, entering the pin from its outer end, and one AGND via beside C7 (its nearest return via was 2.61 mm away). C15's ground pad (2.62 mm) has no free via spot within 1.8 mm. This session needs no VCC stitch vias and no SW_EN stub: DRC finds no isolated In1 pour and no dangling track without them. A new session from `route.sh` means measuring them again.
- **Soft-start drain copper** (`route.py` `FET_COPPER`, A22). An F.Cu zone on POS_SOFT around Q1 and on NEG_SOFT around Q2, solid-connected to the drain pad. It fills only the copper left free after routing: 10.3 and 11.0 mm².

## Result (4HP, A22)

| Item | Value |
| --- | --- |
| Router | Best freerouting count 2 of 100 passes (`pass1-log.txt`). KiCad sees 0 unconnected after import (`route.json`): freerouting counts the two off-centre U4 stubs as unattached to their pads. |
| After FIXUPS | 0 unconnected, 0 DRC violations, 0 schematic-parity issues, no exclusions (`kicad-cli pcb drc --schematic-parity --severity-all`) |
| Track length | 2046.0 mm: F 607.2, In1 624.0, B 814.8. In2 has no tracks. |
| Vias | 147 (0.45 / 0.20) |
| Zones | In2 AGND 1739.4 mm² in 1 piece. In1 VCC 154.1 mm² in 2 pieces, VEE 222.6 mm² in 1 piece (A18: 305.0 / 425.4): this session runs more supply and signal copper on In1. F.Cu POS_SOFT 10.3 mm², NEG_SOFT 11.0 mm². VCC and VEE are fully connected by tracks without the pours. |

Per-net numbers for the critical nets are in `../../test/board-report.json` (`baseline.stats.critical`). The design review is in [../BOARD-REVIEW.md](../BOARD-REVIEW.md).

## Attempt log

The first nine attempts were at 3HP (14.25 card). "Open" is freerouting's incomplete-connection count, except where KiCad's unconnected count is given after a finish.

| # | Placement | Layer setup | Router | Best open | Outcome |
| --- | --- | --- | --- | --- | --- |
| 1 | Phase A | In1 VCC/VEE split planes, In2 AGND, signals on all layers | CLI | 2–4 | Rejected: IN_PROT routed 41 mm on In2, cutting the AGND plane |
| 2 | Phase A | Inner layers typed `power` | CLI | 78 at pass 47 | Stopped |
| 2b | Phase A | Signals F/B only, no In1 planes, AGND on F/B only | CLI | 52 | Stopped (AGND cannot reach In2) |
| 2c | Phase A | Planes, plus In1 signals | driver v1 | 41–61 | v1 saved stale boards, so it was rewritten |
| 3 | U4 and R25–R27 moved, via 0.45/0.2, relaxed classes | Planes, In1 signals | CLI / driver v2 | 45 / 20 | KiCad 30 unconnected, mostly VCC/VEE plane fragments |
| 4 | As 3 | Signals F/B only, In1/In2 planes | driver | 36 | Stuck |
| 5 | U5 moved onto the axis between J2 and J3, rotated 180°, new Kelvin pre-routes | Planes | driver | 26 | — |
| 6 | As 5, plus SW_EN ties, relaxed clearances | Planes, then a second In1 pass | driver | 18 → 15 | — |
| 7 | R19–R27 moved to the F side by their lamps | Planes, then a second pass | driver | 15 → 10 | KiCad 10 unconnected. VCC 4 and VEE 3 from In1 plane fragmentation |
| 8 | As 7 | No In1 planes during routing (pours added after), AGND F/In2/B | driver, 100 passes | 7 | KiCad 5 unconnected (CLIP_A, REF5, CV_PROT, MANUAL_G, OFFSET_BUFFER). A locked second pass stayed at 7. An unlocked repair pass stayed at 6. |
| 9 | As 7 | As 8, signal 0.125 wide, lamp 0.15/0.15 | driver, 100 passes | 9 | Worse; widths reverted |
| 10 | **4HP**, same groups, pre-route keep-outs | As 8 | driver, 100 passes | 1 | Closed with one fix-up. Superseded: lamp-drive and CLIP nets were outside the 0.5 rule (CLIP_N 0.20 from REF5, LCV_DRV 0.24 from REF5) |
| 11 | As 10, plus lampdrv class, U4 stubs, keep-outs outside the U5 courtyard, 0.18 boundary inset | As 8 | driver, 100 passes | **2 (KiCad 0)** | Committed until the J4 change. No connection fix-up needed |
| 12 | As 11 | As 8, sense class on In1 and B only | driver, 100 passes | 6 | Rejected by `route.sh`: KiCad 4 unconnected |
| 13 | As 11 | As 8, only SUM_SJ, ATTEN_SJ and INV_SJ on In1 and B | driver, 100 passes | 6 | Rejected by `route.sh`: KiCad 4 unconnected |
| 14 | J4 becomes the PZ254V-12-10P 2×5 header in the left strip beside J1 (card X 1.45) | As 8 | driver, 100 passes | 3 (KiCad 1) | Superseded: the J4 courtyard was 0.37 outside the card |
| 15 | J4 at card X 1.9 | As 8 | driver, 100 passes | 3 (KiCad 1) | Superseded: J4's pin-2 column holes entered the J1 courtyard |
| 16 | J4 at card X 1.6, courtyard tightened to the XFCN body + 0.25 | As 8 | driver, 100 passes | 3 (KiCad 1, INV_SJ at C25) | Not used: no via spot in the C25 pocket clears the F and In1 copper |
| 17 | As 16 | As 8 | driver, 160 passes | 3 (KiCad 1, AGND at C16) | Not used: no free AGND via spot beside C16 |
| 18 | As 16 | As 8 | driver, 130 passes | **2 (KiCad 0)** | Committed until A18. FIXUPS add three AGND return vias (C8, C10, C21). A router via between J4's rows cut an In2 sliver off the plane, so `route.py finish` leaves In2 unfilled from the J4 left column to the card edge |
| 19, 20 | As 16, plus a via keep-out over the J4 pin field | As 8 | driver, 130 / 100 passes | 7 / 11 | Rejected by `route.sh` |
| 21 | A18: R7/R9 on the 0805 land, XL-1005UWC lamps, same groups (candidate A) | As 8 | driver, 100 and 200 passes | 5 / 3 (KiCad 3) | Not used: three long connections open (ATTEN_W RV1 to R11, REFN5 to U4, SW_EN), and IN_PROT/CV_PROT stay 93–95 mm |
| 22 | A18 candidate B: U1 group packed after the supply group and U2, target (15.2, 72), so U1 lands right of J1 between the IN and OFFSET CV jacks | As 8 | driver, 100 then 200 passes | 5, then 2 (KiCad 0) | Superseded: placed C4 and U6 in the A16 pin-1 end-stop zone beside J4 |
| 23 | As 22, plus both A16 end-stop zones as placer keep-outs and the RED STRIPE legend | As 8 | driver, 200 passes, two runs | 2 and 2 (KiCad 0) | Committed until A22. The run with the shorter protected inputs was kept (IN_PROT 29.2 / CV_PROT 27.3 against 43.4 / 23.8) |
| 24 | A22: A18 B side unchanged, soft-start Q1/Q2 + gate networks on F between the RV2 pins and J1; POS_SOFT/NEG_SOFT in the raw class | As 8 | driver, 100 passes, four runs | 2, 2, 7, 3 (KiCad 0, 0, 5, 1) | **Committed: run 2.** 0 DRC before FIXUPS; IN_PROT 28.0, CV_PROT 23.0, REF_OUT 27.4 (run 1: 28.0 / 26.5 / 27.9, but 30 DRC findings and an open REFN5 before fix-ups) |
| 24-SOIC | As 24 with U1–U3 on SOIC-14 (local trial, not committed; U2 hinted to x 9.95) | As 8 | driver, 100 passes | 5 (KiCad 3) | Rejected: U2's decouplers cannot sit beside pins 4/11 (straight-line mean 3.31 mm); see `../drawings/a22/a22-metrics.json` |

Attempts 12 and 13 tried to keep the summing junctions off F. In the committed A18 route, only ATTEN_SJ has copper on F (3.05 mm; BOARD-REVIEW.md). `route.py finish` also drops router stubs (duplicate and dangling signal segments) before the FIXUPS.

Why 3HP did not route. Between the jack courtyards (9.5 wide on the axis) a 14.25 card leaves 2.0–2.1 mm strips on each side for everything that runs the length of the card. Those strips carry IN_PROT and CV_PROT (U1 sits at the top, 60–70 mm from the inputs), both reference rails, both supply rails and the three lamp drives. Every 3HP run ran out of track channels around J1–J3. The leftovers moved between runs but never fell below 5. The TSSOP-14 courtyard (6.0 × 7.7) is wider than the 5.9 mm axis band between jack pads and the 5.5 mm side strips, so at 3HP U1–U3 cannot leave the pot and bottom regions to shorten the runs. At 4HP, A18 found that U1 fits turned 90° right of J1 (attempt 23).

The 3HP precision-outline route also had a fabrication problem. On the JLCPCB capability page, the ±0.10 routed-edge tolerance needs a board at least 50 × 50 with three tooling holes. A single 14.25 card could get it only inside an array. 4HP passes the width study at the regular ±0.20.

## Rebuilds can change the In1 pour outlines slightly

The KiCad 10.0.9 zone filler does not give byte-identical In1 VCC/VEE fills from run to run. On the attempt 10 route, two builds from the same committed inputs gave VCC fills of 512.167 and 512.098 mm², and VEE fills of 593.998 and 594.072 mm². The In2 AGND fill, tracks, vias and footprints were identical. A rebuild can therefore show a diff confined to `filled_polygon` blocks. `test/check_board.py` is the acceptance gate. Byte equality of the board file is not.
