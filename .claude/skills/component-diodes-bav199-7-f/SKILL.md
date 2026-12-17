---
name: component-diodes-bav199-7-f
description: Resolve exact Diodes Incorporated BAV199-7-F low-leakage series diode pair evidence (LCSC C155248): identity, pins, limits, leakage, project clamp nets and open checks. Use whenever BAV199-7-F, the AO input rail clamps D3/D4, their leakage or a substitution is relevant.
---

# Diodes Incorporated BAV199-7-F

Run `pnpm circuit:check`, read every local JSON record, and cite fact and source IDs with
conditions and exact locators. Route only by exact manufacturer plus complete MPN or LCSC code;
BAV199Q, -N and -13 variants and BAV99 are different orderables. Preserve `UNSOURCED` and
`NEEDS BENCH`; typical curves never become limits. A data sheet does not qualify procurement,
physical fit or the circuit.

This part replaced the Nexperia BAT54S,215 clamp, kept as a rejected candidate in
`component-nexperia-bat54s-215`, because that part's leakage broke the input impedance gate in
`hardware/shared/sim`.

## Human component reference

- [rec-bav199-7-f](/docs/components/records/bav199-7-f/): Diodes Incorporated BAV199-7-F (SOT23)

See the [component catalog](/docs/components/catalog/) and
[cross-component rules](/docs/components/integration/). These pages are generated from this
bundle's JSON files and add nothing to them.

## Open review points

- DS30232 prints no pin numbers; pin 1/2/3 rests on the generic SOT23 convention.
- The simulation suite has not been re-run with a BAV199 model.
- Silicon VF (0.9 V at 1 mA) lets the clamp node pass the OPA4197 input range before this pair conducts.
