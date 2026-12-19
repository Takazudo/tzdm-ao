---
name: component-yageo-ac1210fr-07499rl
description: Resolve the YAGEO AC1210FR-07499RL automotive 499 Ohm 1210 resistor candidate (LCSC C230259) for R15/R16: identity, power and voltage ratings, missing pulse rating and open fault checks. Use whenever AC1210FR-07499RL, C230259 or an R15/R16 substitution is relevant.
---

# Exact component evidence owner (audited candidate)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. This record is an audited **candidate** (`candidate-ac1210fr-07499rl` in `candidates.json`): it has no inventory line, no placement and no schematic, generator or board use. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A data sheet does not qualify procurement, physical fit or the circuit.

## Record

- rec-ac1210fr-07499rl: YAGEO AC1210FR-07499RL (1210), LCSC C230259: output isolation resistor candidate (R15, R16).

## Open review points

- Primary data sheet V.11 and exact-part specsheet retained; 0.5 W at 70 C, 200 V working, 500 V overload.
- No pulse-load curve exists in the retained sources: the jack-short and forced-opposite fault energy stays UNSOURCED / NEEDS BENCH.
- Adoption is decided in A17 (Takazudo/tzdm-ao#39); the pin-map nets are the intended mapping of the replaced part, not a verified placement.
