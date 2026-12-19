---
name: component-wurth-wr-bhd-idc-socket
description: Resolve the Wurth 61201023021 2x5 IDC socket with strain relief and the Doepfer A-100BM10 10-to-16 bus cable used as the J4 cable reference: socket envelope, key side, polarity and open fit checks. Use whenever the J4 Eurorack cable, its socket geometry, key orientation or the A-100BM10 is relevant.
---

# Exact component evidence owner

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Both records are candidates (external cable parts, no placements). Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; a drawing does not qualify a real cable's fit.

## Records

- rec-61201023021: Wurth Elektronik 61201023021 (2x5 female IDC socket with strain relief), the reference envelope for J4.
- rec-a-100bm10: Doepfer A-100BM10 (10-to-16 pin bus cable, 20 cm), the named commercial cable.

## Open review points

- Only the RS-hosted copy of the Wurth PDF was inspected; we-online.com returned HTTP 403 on 2026-12-19.
- The strain-relief height is scaled from the drawing, not dimensioned.
- The key side on J4 depends on the cable crimp. On 3U a key toward the pin-1 column projects 0.73 mm (1.18 worst) past the panel face; on 1U it reaches the RV1/RV2 tabs, which must be cut. See `hardware/shared/test/connector/j4-connector.json`.
- The A-100BM10 socket geometry is unpublished; check a real cable unpowered on both boards.
