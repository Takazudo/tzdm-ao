---
name: component-xinglight-xl-1005uwc
description: Resolve the XINGLIGHT XL-1005UWC 0402 white LED (LCSC C20613596) for D9/D14/D19: identity, polarity, land, 20 mA ratings, low-current gaps and open checks. Use whenever XL-1005UWC, C20613596 or an APHHS1005QWF/D substitution is relevant.
---

# Exact component evidence owner (fitted draft line)

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. A18 (Takazudo/tzdm-ao#40) adopted this record as inventory line `line-xl-1005uwc` at D9, D14, D19 on both tzdm-ao-1u and tzdm-ao-3u, replacing APHHS1005QWF/D, on the new land `tzdm-ao:LED0402-XL-1005UWC`. The adoption is a draft design selection: it is not assembled, measured or qualified; visibility at about 0.5 mA is NEEDS BENCH. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A data sheet does not qualify procurement, physical fit or the circuit.

## Record

- rec-xl-1005uwc-c20613596: XINGLIGHT XL-1005UWC (0402 (1.0 x 0.5 x 0.4 mm)), LCSC C20613596: white indicator LED (D9, D14, D19).

## Open review points

- Only the LCSC-hosted XINGLIGHT data sheet was inspected; facts are mirror-only (NEEDS BENCH). A21 (Takazudo/tzdm-ao#56) searched again on 2026-12-20: xinglight.cn has no XL-1005 page or data sheet, and no stocked white 0402 with a manufacturer-hosted data sheet was found (NationStar NCD0402W1 has none on nationstar.com, Bivar SM0402UWC has stock 0, Kingbright APHHS1005QWF/D has no LCSC listing). The line stays UNRESOLVED.
- The C20613596 catalogue line (1 cd at 5 mA) disagrees with the data sheet (350-1000 mcd at 20 mA).
- Its recommended land (0.30 x 0.55 mm pads, 0.80 mm centres) is generated as `LED0402-XL-1005UWC` by hardware/shared/gen/library.py (FOOTPRINT_EDITS).
- Adopted in A18 (Takazudo/tzdm-ao#40); the pin-map nets follow the regenerated `hardware/shared/ao.kicad_sch`. The simulation uses a bounding model (VF 3.3 V at 0.53 mA), not a fit.
