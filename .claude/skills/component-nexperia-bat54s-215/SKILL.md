---
name: component-nexperia-bat54s-215
description: Preserved evidence for the rejected Nexperia BAT54S,215 input clamp candidate: identity, LCSC code, pins, limits, leakage and the simulation result that removed it from D3/D4. Use whenever BAT54S,215, its rejection or a clamp substitution is relevant.
---

# Exact component evidence owner

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Keep each record aligned with its inventory line and direct-routing fixture. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A datasheet does not qualify procurement, physical fit or the circuit.

## Status: rejected candidate

This record is an audited candidate (`candidate-bat54s-215` in
`.claude/skills/component-spec-audit/references/candidates.json`) with no placements. The
schematic-derived simulation (`hardware/shared/sim`, `src-bat54s-215-sim`) found 94.1 kOhm input
impedance at 50 C with this part's maximum leakage, outside the 98-102 kOhm gate, and the gate
still failed after the 1 kOhm series and compensation fix. D3/D4 now use Diodes Incorporated
BAV199-7-F (`component-diodes-bav199-7-f`). Candidates are not published; see the
[component catalog](/docs/components/catalog/) for fitted parts.

## Open review points

- Nexperia site returned HTTP 403; bytes reused from the OSC archive after re-hashing.
- The ,215 suffix is distributor-only evidence.
- The rejection rests on a datasheet-fitted leakage model (NEEDS BENCH), not a measurement.
