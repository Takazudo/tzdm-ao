# Shared AO channel • A3 draft

Refs [#4](https://github.com/Takazudo/tzdm-ao/issues/4). **HOLD** for layout, physical work and release. Edit gen/spec.py, regenerate with python3 hardware/shared/gen/generate.py and review both native projects against the single ao.kicad_sch sheet.

## Reproduce from repository root

Use KiCad CLI 10.0.9, Python 3.12 and Bash. For the full comparison export OSC pointing at a clean d999b9294e7f78d4cff384ba3511597bba7894d7 checkout of Takazudo/zudo-osc-hole-field, CENTRAL at a checkout of Takazudo/tzdm-central that has the pinned commit (the shared jack), and KICAD_SHARE pointing at the KiCad 10.0.9 share directory with symbols and footprints. The PR lane runs offline after installation using committed libraries and skips the separate upstream rebuild.

```sh
D=$(mktemp -d)
bash verification/a3.sh "$D"
python3 hardware/shared/gen/evidence.py "$D" --strict  # expected HOLD
```

Keep the output outside the repo. It contains both ERC reports, XML, CSV, isolated U2 pin 2/3 and 8/14 mutations, loaded and recovery tables. The run prints hashes for the XML (including KiCad path/time metadata), input sheet and model script. Structural checks require 269 matching pins per variant, empty ERC, fitted reference parity, expanded grouped quantities, values, footprints, manufacturer and MPN including known blanks. Each BOM is tested against missing and duplicate rows and corruption of each column.

## Identity and model holds

R5 now uses the existing YAGEO RC0603FR-071KL 1 kΩ selection from FF to REF5. [TI TMUX7412FRRPR, SCDS404B Table 6-1](https://www.ti.com/lit/ds/symlink/tmux7412f.pdf), PDF index 2, printed 3, FF pin 10 specifies 1 kΩ to 1.8–5.5 V. Inspected PDF matches project/a2/sources.json. REF5 needs a fault-load test near 5 mA plus startup and partial-power checks.

87 fitted per variant. The fusible series pair is Kamaya FRC32C2B2R2JTP (R1–2, 1206), the REFN5 pair is one Vishay ACASN1002U1002P1AT network (RN1) and the eight precision 100 kΩ elements are two Vishay ACASA1003U1003P1AT networks (RN2–3, units ordered as the former R17–24 slots). C3 is Samsung CL31B475KBHNNNE, sized for effective capacitance at the installed bias. Passive identities have owner records, inventory lines and LCSC fields where a listing was verified; ICs, diodes, LEDs, jacks, pots and the power connector are bound by their own owner bundles. gen/evidence.py binds every fitted BOM row to exactly one inventory line, compares placements per board, LCSC fields and owner records, rejects five identity mutations, and lists the remaining identity gaps. --strict fails while any identity or model gap remains. Eight bundled OSC WRLs have file provenance only. External stock STEP references are unresolved here. No supplier geometry or mated fit established.

## Loaded engineering screen

The model in gen/loaded.py requires both XML exports to match the expected pin map and values. It reads resistances from the first verified export and solves a fixed reduction of U1–3 with enabled U5, loaded wipers, ideal buffer inputs and both DC output feedback paths. Revisit the equations on topology changes. Rows 0–134 follow R01 order, 135–141 are the seven frozen cases and 142–143 add ±9 V. The ideal column is the generator sum. Internal, amplifier and loaded tip are separate.

Independent 11.4/12/12.6 V rail magnitudes, 0/100 Ω sources, 10/100 kΩ loads, 8.3/25 Ω switches and common 8/10/12 kΩ tracks. Rail losses use A2 assumptions of 0.45 V, 40 mA through R1/R2 and 0.5 V headroom. Worst error within ±9 V was 13.05 mV against 100 mV. Any 1 kΩ source is report-only (102.01 mV worst). This is a steady-state calculation at nominal component values.

Recovery starts at the settled ±15 V commanded overload (100 ms assumed), then ±2 V, 100 Ω sources and 10 kΩ tracks. A behavioral 50 kHz pole cascades into the passive loaded RC. Binary search samples the monotone response at 100 and 50 ns resolution. Worst time to stay within 20 mV was 25.0 µs through 2.2 nF and 71.3 µs at 10 nF stress. The model omits saturation storage, active loop compensation, clamps, leakage, clip comparator and lamps. These times cannot qualify real recovery. Nonlinear models, actual waveforms, full tolerance, temperature, random, fault and loop analysis remain open under [A2 limits](../../project/a2/LIMITS.md).
