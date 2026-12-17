# tzdm-ao-3u routing record

The card is routed at **4HP (19.20 × 108 card, 20.00 panel)**. At 3HP (14.25 card) the router never closed. Ten documented attempts left at least 5 connections open (see the attempt log below), so the variant stepped to 4HP. 4HP is the A5 width ceiling and was not exceeded.

## Method

| Stage | Tool | Output |
| --- | --- | --- |
| Placement | `gen/gen_board.py` (group packer, pre-route keep-outs from `gen/preroutes.py`) | `placement.json` (positions and silk report) |
| Planes and pre-routes | `gen/route.py prep` | In2 AGND zone, locked Kelvin pair and SW_EN ties, Specctra DSN with net classes |
| Autoroute | `gen/route.sh`: freerouting 2.1.0 through `gen/frdriver/Ao3uRoute.java`, 2 threads, 100 passes, keeps the best pass | `pass1.ses`, `pass1-log.txt`, `route.json` |
| Completion | `gen/route.py finish`: import session, add `FIXUPS`, pour In1 VCC/VEE, fill, normalise | `../tzdm-ao-3u.kicad_pcb` |

`build.sh` refuses to apply `pass1.ses` when the DSN made from the current placement and rules differs from the one recorded in `route.json` (SHA-256 without the path line), or when the session's hash differs.

The driver is needed because the freerouting 2.1.0 CLI ignores its pass limit and timeout here and writes the session only when it finishes. The driver runs the passes itself, counts the open connections after each pass and saves the session whenever the count improves. Router settings come from a private `java.io.tmpdir`, so the shared `/tmp/freerouting` settings file is neither read nor written.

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

Lamp to sense and lamp to refcore clearance is 0.50, set as class-to-class rules and also enforced by the `lamp to sense` DRC rule. AGND is the only net allowed on In2.

### Pre-routes and fix-ups

- **OUT Kelvin pair** (`preroutes.py`). The ADG1611 drive switch (U5 S3, pin 9) and sense switch (U5 S4, pin 4) each run their own 0.25 mm OUT_TIP leg: B stub, via, then F to the J3 tip pad. The legs join only at that pad, so the sense leg carries no drive current. The router added no OUT_TIP copper (37.7 mm total, all pre-routed).
- **SW_EN ties**. U5 pins 6–7 and 14–15 are joined at the package edge.
- **OFFSET_BUFFER** (`route.py FIXUPS`). The best pass left one connection open: the router reached a via at (18.43, 11.48) but not U1 pin 7. The fix-up adds a B hop from the pin to a via at (7.60, 11.45) and 10.3 mm of In1 along the top edge to the router's via. DRC checks it like any other copper. A new session from `route.sh` means measuring this again.

## Result (4HP)

| Item | Value |
| --- | --- |
| Best pass | 68 of 100, 1 open connection (log: `pass1-log.txt`) |
| After FIXUPS | 0 unconnected, 0 DRC violations, 0 schematic-parity issues, no exclusions (`kicad-cli pcb drc --schematic-parity --severity-all`) |
| Track length | 2219.9 mm: F 893.5, In1 533.0, B 793.5. In2 has no tracks. |
| Vias | 146 (0.45 / 0.20) |
| Zones | In2 AGND 1766.2 mm² in 1 piece (85 % of the 2073.6 mm² card). In1 VCC 512.1 mm² in 2 pieces, VEE 594.1 mm² in 2 pieces. The pours fill around the In1 tracks. VCC and VEE are fully connected by tracks without them. |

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
| 10 | **4HP**, same groups, pre-route keep-outs | As 8 | driver, 100 passes | **1** | Closed with one fix-up |

Why 3HP did not route. Between the jack courtyards (9.5 wide on the axis) a 14.25 card leaves 2.0–2.1 mm strips on each side for everything that runs the length of the card. Those strips carry IN_PROT and CV_PROT (U1 sits at the top, 60–70 mm from the inputs), both reference rails, both supply rails and the three lamp drives. Every 3HP run ran out of track channels around J1–J3. The leftovers moved between runs but never fell below 5. The TSSOP-14 courtyard (6.0 × 7.7) is wider than the 5.9 mm axis band between jack pads and the 5.5 mm side strips, so U1–U3 cannot leave the pot and bottom regions to shorten the runs.

The 3HP precision-outline route also had a fabrication problem. On the JLCPCB capability page, the ±0.10 routed-edge tolerance needs a board at least 50 × 50 with three tooling holes. A single 14.25 card could get it only inside an array. 4HP passes the width study at the regular ±0.20.

## Rebuilds can change the In1 pour outlines slightly

The KiCad 10.0.9 zone filler does not give byte-identical In1 VCC/VEE fills from run to run. Between two builds from the same committed inputs, the VCC fill came out at 512.167 and 512.098 mm², and the VEE fill at 593.998 and 594.072 mm². The In2 AGND fill, tracks, vias and footprints were identical. A rebuild can therefore show a diff confined to `filled_polygon` blocks. `test/check_board.py` is the acceptance gate. Byte equality of the board file is not.
