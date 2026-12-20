---
name: component-yageo-cc0603krx7r9bb104
description: Resolve the YAGEO CC0603KRX7R9BB104 100 nF 50 V X7R 0603 capacitor (LCSC C14663), fitted in A22 as the 100 nF supply decouplers in place of Murata GRM188R71H104KA93D. Use whenever CC0603KRX7R9BB104, C14663 or the 100 nF decoupler replacement is relevant.
---

# Exact component evidence owner (fitted draft line)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. A21 (Takazudo/tzdm-ao#56) audited this record and A22 (Takazudo/tzdm-ao#57) fitted it as inventory line `line-cc0603krx7r9bb104` at C7, C8, C11, C12, C15, C16, C19-C22 on both tzdm-ao-1u and tzdm-ao-3u, replacing Murata GRM188R71H104KA93D C77055, which Murata lists as planned for discontinuation with only a 0402 alternative. The adoption is a draft design selection: it is not assembled, measured or qualified. Preserve `UNSOURCED` and `NEEDS BENCH`; typical curves never become limits. A data sheet does not qualify procurement, physical fit or the circuit.

## Record

- rec-cc0603krx7r9bb104: YAGEO CC0603KRX7R9BB104 (0603/1608), LCSC C14663: 100 nF X7R supply decoupling for C7, C8, C11, C12, C15, C16, C19-C22.

## Open review points

- DC bias comes from a YAGEO K-SIM simulation chart (about -6 % near 12.5 V) against Murata's about -3.8 % at 12.6 V; both are typical, and the effective capacitance stays NEEDS BENCH.
- JLCPCB lists C14663 as Basic, so the swap removes one Extended line per order.
- The sheet states X7R without a numeric capacitance-change limit.
