---
name: component-yageo-rt0805brd07101kl
description: Resolve the YAGEO RT0805BRD07101KL 101 kOhm 0.1% 25 ppm/C thin-film resistor (LCSC C7302896) for the R7/R9 IN and CV terminations: identity, ratings, tolerance, stability and open checks. Use whenever RT0805BRD07101KL, C7302896 or the input-termination gain accuracy is relevant.
---

# Exact component evidence owner (fitted draft line)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. A18 (Takazudo/tzdm-ao#40) adopted this record as inventory line `line-rt0805brd07101kl` at R7, R9 on both tzdm-ao-1u and tzdm-ao-3u, replacing RC0603FR-07100KL there. The adoption is a draft design selection: it is not assembled, measured or qualified. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A data sheet does not qualify procurement, physical fit or the circuit.

## Record

- rec-rt0805brd07101kl: YAGEO RT0805BRD07101KL (0805), LCSC C7302896: IN and CV termination precision resistor (R7, R9).

## Open review points

- RT series data sheet V.17 and the exact-part specsheet are retained.
- 101 kOhm, not 100 kOhm: A15 shows 100 kOhm 0.1 % still fails the gain row by 5.4 ppm; 101 kOhm passes with 6.9 ppm margin.
- Applies to R7/R9 only; RC0603FR-07100KL stays at the other 100 kOhm positions.
- Life-test drift (0.5 %) is larger than the gain margin and is outside the A2.1 corner set.
