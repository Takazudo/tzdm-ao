# AO • architecture review A2

[Decision tracker #3](https://github.com/Takazudo/tzdm-ao/issues/3) · [parent #1](https://github.com/Takazudo/tzdm-ao/issues/1) · [integrated A1 tree](https://github.com/Takazudo/tzdm-ao/tree/bbad58d75de3c4e95165ee67807a1ef8db3fc55f)

**Decision for Moya.** Keep one locally buffered channel. Qualify one shared switch with separate OUT drive and feedback paths. Use the same panel parts and rear power interface on two parallel-board trials. No components enter the fitted inventory here.

| Decision | Handoff | What unlocks the next step |
| --- | --- | --- |
| [Common core](CORE.md) | **Ready for A3 design review** once Moya accepts this record | Freeze the [limits](LIMITS.md). Prove loop stability, cross-channel faults and off-state leakage before releasing a shared schematic. |
| [3U](FIT.md) | **HOLD**. 3HP is the parallel target. 2HP has priority on new evidence. | A5 must first resolve the narrow jack and side-card stack or document a failed placement. Obtain exact hardware and harness drawings, solve solder access, route and check mechanical samples. 4HP requires a measured 3HP failure. |
| [1U](FIT.md) | **HOLD**. 12HP is the target. | A4 must overlay the 1U rail and plug fixtures, confirm the M3 grid, THT process and rear placement. Retry staggered 10HP if new parts change the bounds. Use 14HP only after a documented 12HP failure. |

The holds apply to physical and layout acceptance independently. They do not prevent electrical work after review. [Evidence ledger](SOURCES.md) records what was read, including mismatches. No production, ordering, placement, routing, native AO schematic, ERC or DRC is implied by this study.

[Open the dimensioned comparison](views.svg)

![Front, edge and mated rear envelopes, showing the conflicting and fallback trials](views.svg)

## Reproduce from the repository root

Use normal Python 3.10+ with assertions enabled, OpenSCAD 2021.01, ngspice 44.2 and KiCad CLI 10.0.9. Set `OSC` to a clean, read-only checkout of [the frozen source](https://github.com/Takazudo/zudo-osc-hole-field/tree/d999b9294e7f78d4cff384ba3511597bba7894d7). No other branch, including PR 371, is an input. All generated studies stay outside the checkout.

```sh
set -eu
D=$(mktemp -d)
sha256sum -c verification/ao.sha256
python3 project/reference/ao/r01/screen.py --upstream "$OSC"
python3 verification/check.py
kicad-cli sch export netlist --format kicadxml -o "$D/native.xml" "$OSC/schematic/zudo-osc-hole-field.kicad_sch"
python3 project/a2/audit.py "$OSC" "$D/native.xml"
for deck in "$OSC"/design/spec/modules/spice/offset-*.cir
do
  ngspice -n -b "$deck" > "$D/$(basename "$deck").log"
  grep 'v(out)' "$D/$(basename "$deck").log"
done
python3 project/a2/limits.py
python3 project/a2/fit.py "$D"
cmp "$D/views.svg" project/a2/views.svg
for f in "$D"/*.scad
do
  openscad -o "${f%.scad}.stl" "$f"
done
python3 project/a2/sections.py "$D"
pnpm circuit:check
```

Inspect each `.scad` in OpenSCAD. The companion SVG uses the same solids projected to scale. `sections.py` reads the exported triangle coordinates, checks edge incidence and measures the board plane and overall mated extents. A valid mesh includes deliberately overlapping failed trials. Its incidence check cannot qualify clearance. Vendor drawings are linked and hashed, excluded from the distribution. Use [the repository validation commands](../../verification/README.md) for site CI. The empty manual inventory still skips CAD bindings.

## Review history

A1 arrived as a squash with tree `87af0ff4ee3a9f04e98841cabc0f0393aaf34764`. The six-input receipt SHA-256 is `4dbd94d359c0829d4ae814866124b546d3939ab53431198743e9c3ea09619ece`. KiCad 9.0.2 failed on this source. A separate 10.0.9 installation exported it without editing upstream. An early 14.1 mm trial left no lateral reserve. The 14.2 mm trial still needs an edge check. A tangent at the slim shaft broke the first side mesh. Correcting its axis and moving to a 5.6 mm trial bore closed the mesh while exposing a real envelope conflict. Keep the rejected trial visible.
