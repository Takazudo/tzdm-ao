---
name: component-st-semtech-1n4148w
description: Resolve the ST(Semtech) 1N4148W SOD-123 switching diode (LCSC C81598) for the AO indicator bridges: identity, pins, limits, low-current gaps and open checks. Use whenever 1N4148W, C81598 or a BAS16GW-QX bridge substitution is relevant.
---

# Exact component evidence owner (fitted draft line)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. A17 (Takazudo/tzdm-ao#39) adopted this record as inventory line `line-1n4148w` at D5-D8, D10-D13, D15-D18 on both tzdm-ao-1u and tzdm-ao-3u, replacing BAS16GW-QX. The adoption is a draft design selection: it is not assembled, measured or qualified. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A data sheet does not qualify procurement, physical fit or the circuit.

## Record

- rec-semtech-1n4148w-c81598: Semtech Electronics Ltd. 1N4148W (SOD-123), LCSC C81598: indicator bridge switching diode (D5-D8, D10-D13, D15-D18).

## Open review points

- Only the LCSC-hosted copy of the Semtech Electronics Ltd. data sheet was inspected; every electrical fact is mirror-only (NEEDS BENCH). A21 (Takazudo/tzdm-ao#56) searched again on 2026-12-20 and found no manufacturer-hosted copy; it audited Diodes Incorporated 1N4148W-7-F C83528 (component-diodes-1n4148w-7-f) as the same-land replacement candidate, with equal guaranteed VF, IR and CT rows.
- Never a substitute for the BAV199-7-F input clamps D3/D4 (leakage budget).
- No VF guarantee below 1 mA; lamp symmetry and zero current at about 0.5 mA belong to A15 and bench.
- Adopted in A17 (Takazudo/tzdm-ao#39); the pin-map nets follow the regenerated `hardware/shared/ao.kicad_sch`.
