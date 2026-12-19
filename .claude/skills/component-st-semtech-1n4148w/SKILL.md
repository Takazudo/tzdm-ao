---
name: component-st-semtech-1n4148w
description: Resolve the ST(Semtech) 1N4148W SOD-123 switching diode candidate (LCSC C81598) for the AO indicator bridges: identity, pins, limits, low-current gaps and open checks. Use whenever 1N4148W, C81598 or a BAS16GW-QX bridge substitution is relevant.
---

# Exact component evidence owner (audited candidate)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. This record is an audited **candidate** (`candidate-1n4148w-c81598` in `candidates.json`): it has no inventory line, no placement and no schematic, generator or board use. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A data sheet does not qualify procurement, physical fit or the circuit.

## Record

- rec-1n4148w-c81598: Semtech Electronics Ltd. 1N4148W (SOD-123), LCSC C81598: indicator bridge switching diode candidate (D5-D8, D10-D13, D15-D18).

## Open review points

- Only the LCSC-hosted copy of the Semtech Electronics Ltd. data sheet was inspected; every electrical fact is mirror-only (NEEDS BENCH).
- Never a substitute for the BAV199-7-F input clamps D3/D4 (leakage budget).
- No VF guarantee below 1 mA; lamp symmetry and zero current at about 0.5 mA belong to A15 and bench.
- Adoption is decided in A17 (Takazudo/tzdm-ao#39); the pin-map nets are the intended mapping of the replaced part, not a verified placement.
