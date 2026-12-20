---
name: component-yageo-cc0603krx7r9bb104
description: Resolve the YAGEO CC0603KRX7R9BB104 100 nF 50 V X7R 0603 capacitor (LCSC C14663), the A21 same-land replacement candidate for the Murata GRM188R71H104KA93D decouplers. Use whenever CC0603KRX7R9BB104, C14663 or the 100 nF decoupler replacement is relevant.
---

# Exact component evidence owner (audited candidate)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. A21 (Takazudo/tzdm-ao#56) audited this record as candidate `candidate-cc0603krx7r9bb104`, replacing `line-grm188r71h104ka93d` (Murata GRM188R71H104KA93D C77055), which Murata lists as planned for discontinuation with only a 0402 alternative. It has no inventory line or placement; the fit is deferred to the A22 board regeneration. Preserve `UNSOURCED` and `NEEDS BENCH`; typical curves never become limits. A data sheet does not qualify procurement, physical fit or the circuit.

## Record

- rec-cc0603krx7r9bb104: YAGEO CC0603KRX7R9BB104 (0603/1608), LCSC C14663: 100 nF X7R supply decoupling candidate for C7, C8, C11, C12, C15, C16, C19-C22.

## Open review points

- DC bias comes from a YAGEO K-SIM simulation chart (about -6 % near 12.5 V) against Murata's about -3.8 % at 12.6 V; both are typical, and the effective capacitance stays NEEDS BENCH.
- JLCPCB lists C14663 as Basic, so the swap removes one Extended line per order.
- The sheet states X7R without a numeric capacitance-change limit.
