---
name: component-yageo-ac1210fr-07499rl
description: Resolve the YAGEO AC1210FR-07499RL automotive 499 Ohm 1210 resistor (LCSC C230259) for R15/R16: identity, power and voltage ratings, missing pulse rating and open fault checks. Use whenever AC1210FR-07499RL, C230259 or an R15/R16 substitution is relevant.
---

# Exact component evidence owner (fitted draft line)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. A17 (Takazudo/tzdm-ao#39) adopted this record as inventory line `line-ac1210fr-07499rl` at R15, R16 on both tzdm-ao-1u and tzdm-ao-3u, replacing RC1210FR-07499RL. The adoption is a draft design selection: it is not assembled, measured or qualified. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A data sheet does not qualify procurement, physical fit or the circuit.

## Record

- rec-ac1210fr-07499rl: YAGEO AC1210FR-07499RL (1210), LCSC C230259: output isolation resistor (R15, R16).

## Open review points

- Primary data sheet V.11 and exact-part specsheet retained; 0.5 W at 70 C, 200 V working, 500 V overload.
- No pulse-load curve exists in the retained sources: the jack-short and forced-opposite fault energy stays UNSOURCED / NEEDS BENCH.
- Adopted in A17 (Takazudo/tzdm-ao#39); the pin-map nets follow the regenerated `hardware/shared/ao.kicad_sch`.
