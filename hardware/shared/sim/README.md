# AO channel model-based SPICE verification (A3)

Schematic-derived ngspice verification of the shared AO channel against `project/a2/LIMITS.md`. It augments
`hardware/shared/gen/loaded.py` (ideal-device arithmetic), which stays unchanged. Nothing here is a hardware
qualification: every result is a statement about vendor or substitute models under stated assumptions.

## Run it

```sh
python3 hardware/shared/sim/models/fetch.py            # network once: TI vendor models into .circuit-cache/models
python3 hardware/shared/sim/models/fetch.py --verify   # offline check of the cached models
python3 hardware/shared/sim/run.py --quick --out /tmp/ao-sim-quick --jobs 2           # ~15 min smoke subset
python3 hardware/shared/sim/run.py --out /tmp/ao-sim --jobs 2 --record                  # full gate set, hours
```

`run.py` exits 0 when every gate that ran is PASS, 1 on any FAIL and 3 when the vendor models are missing (it never
substitutes silently). `NOT RUN` and `REPORT` rows never count as PASS. `--record` copies the summaries into
`results/`. Tools: KiCad CLI 10 (`kicad-cli sch export netlist --format kicadxml`), ngspice 42 with
`set ngbehavior=psa`, Python 3. At most `--jobs` ngspice processes run at once.

## What is derived, never transcribed

- `netlist.py` exports both variant root schematics to native KiCad XML, requires identical connectivity, hashes the
  canonical connectivity (`netlist_connectivity_sha256` in `summary.json`) and maps every reference to a model by
  symbol, MPN and value class. An unknown part, a connected pot tab, a connected jack TN contact, a REF5050 DNC/TEMP
  connection or a TMUX pad not on its GND pin raises and stops the run. Pots are two resistors split at the electrical
  fraction; jacks are tip fixtures relative to their sleeve (source with Rs, or R‖C load); J4 is three independent rail
  sources (+raw, AGND, −raw).
- `bench.py` partitions the derived netlist into a supply bench (J4, SS14, fusible resistors, bulk and local
  decoupling), a reference bench (REF5050, NR/output capacitors, U1C/U1D, R5, RV2 and its guard) and a signal bench,
  cut only at the nets VCC, VEE, REF5 and REFN5. `check()` fails closed if any other net crosses a bench boundary.
  The cut nets are then driven by ideal sources at the values solved on the neighbouring bench for the same operating
  case (`rails_for`, `refs_for`). Reason: no whole-board operating point exists in ngspice 42 (REF5050 start latch,
  OPAx197 multistage false solutions); the partition keeps each vendor model inside a bench that converges.
- Signal-bench variants: `dc` (no lamp bridges, no CLIP comparator), `lamps` (bridges, no comparator), `clip`
  (comparator and CLIP LED, no bridges) and `full`. The bridges and comparators load op amp outputs only through
  100 kΩ dividers; on in-range vectors the `lamps` and `dc` jack voltages agree to <0.01 µV. With the bridges fitted
  the vendor OPAx197 models abort ("timestep too small") whenever an amplifier enters its rail clamp, under every solver
  option tried, so over-range and overload cases run on `dc` or `clip`.

## Models

Receipts (URL, resolved URL, retrieval date, SHA-256 of archive and file, version, licence) are in
`models/receipts.json`. TI model text is "all rights reserved" with no redistribution grant, so it is not stored:
`models/fetch.py` downloads into `.circuit-cache/models/`, verifies both hashes and writes patched copies there.

| Part | Model | Fidelity |
| --- | --- | --- |
| OPA4197 | TI SBOMA34 OPAx197 PSpice Rev D (Final 1.3) | vendor; noise generator neutralised |
| LM393B | TI SLCJ016 (subckt LM2903B, listed for LM393B) | vendor; `GND` pin renamed (see below) |
| REF5050 | TI SLIM175 REF5050 Rev A | vendor; noise diodes/sources neutralised, 1 pF at node 62 |
| TMUX7412F | `models/tmux7412f-behavioral.lib` (TI offers IBIS only) | behavioural substitute from SCDS404B parameters |
| BAT54S, BAS16GW | `models/fitted-diodes.lib` (Nexperia model URLs answer HTTP 403; not circumvented) | fitted to max-VF tables; leakage from Fig./table values |
| SS14 | fitted to Vishay SS12-SS16 Fig. 3 typical readings | datasheet-fitted substitute |
| Kingbright LEDs | fitted to the vector IF–VF curves | datasheet-fitted substitute |

Patches (`models/fetch.py` `PATCHES`, counts enforced): the noise generators of OPAx197 and REF5050 are replaced by
noiseless elements (they prevent any operating point), so **noise cannot be simulated** (NOT RUN). REF5050 node 62
gets 1 pF (dynamic-only, no DC effect). The LM2903B subcircuit names its V− pin `GND`, which ngspice treats as global
ground; without renaming, split-supply operation is wrong (the comparator saw V− = 0 V and parked its output at
mid-supply). `models/fit.py --check` proves the fitted library matches its generator.

Solver settings, each with evidence: `method=gear` (trapezoidal integration collapses the TI 1 F internal nodes
and gave wrong DC values); `abstol=1e-10` (the default lets OPAx197 chatter at ~10 ns steps; node voltages move
<0.01 µV on the quick DC batch); the reference bench uses `gmin=1e-11` so its operating point is the powered state.
Fallbacks (looser `reltol`, 2 µs step cap) are logged per deck to `retries.log`; their count is in `summary.json`.

## Gates

`results/gates.csv` and `results/summary.json` hold one row per gate: limit, worst value, worst vector with its
conditions, PASS / FAIL / NOT RUN / REPORT and model fidelity. Per-case CSVs sit beside them; `dc-grid.csv.gz` and
`mc.csv.gz` hold every vector. `wave-*.csv.gz` are the worst-case waveforms only.

| Gate | Proves (in the models) | Does not prove |
| --- | --- | --- |
| Combined loaded error | ≤100 mV vs generator ideal for every R01 vector with abs(S) ≤ 9 V (113 of 144), over the rail, temperature, Rs, pot-track, switch-resistance and opposing-corner batches listed below | Physical end stops, taper, wiper noise; leakage beyond the stated Schottky curve |
| R01 in supplied order | All 135 + 7 frozen + ±9 V vectors in order, over-range rows keep polarity | Clip timing (clip gate) |
| Gain / CV unity, manual offset | Electrical fractions only | Physical endpoints, marked centre |
| Monte Carlo | Seed 2102, uniform within assigned tolerances, nominal operating case | Distributions other than uniform |
| Reference | REF5/REFN5 within 12 mV including R5 fault sink; cold start to band; excursion with 50 ms rail skew | Ramps below 3 V VCC (model aborts below ~1.7 V); REF5050 over-temperature drift beyond its model |
| Clip onset | CLIP_N sink at 9.90–10.10 V OUT_INTERNAL with comparator Vos corners | Comparator bias beyond the model's typical value |
| Overload | ±15 V for 100 ms, release to ±2 V over 10 µs, recovery to 20 mV, CLIP asserted, half-step check | Behaviour with lamp bridges fitted (see bench variants) |
| Step / frequency | Overshoot, settling, 10 Hz–1 MHz small-signal response | Large-signal distortion (THD+N NOT RUN) |
| Loop stability | Middlebrook double injection at each amplifier output, PM/GM per loop, both bridge polarities | Loops with no ngspice operating point (listed as NOT RUN) |
| Input impedance | Incremental DC (±1, ±5 V) and 1 kHz magnitude including clamp leakage | Off-state impedance |
| Lamps | 5 V current, polarity mismatch, zero current and monotonicity for IN, CV and OUT monitors | Brightness, bleed, visibility |
| Supply / inrush / thermal | Steady current per rail with lamps and CLIP lit; inrush for listed J4 rise times; Tj estimate from RθJA | Cable inductance, PSU limit, board thermal model, 30 min case rise |
| Faults (powered) | Healthy-input shift while the other jack is forced ±12 V via 1 kΩ, output short current, supply reversal | Unpowered isolation, rail loss, latch (NOT RUN) |

Deviations from LIMITS.md, all stated in the gate notes: DC hold is 2 ms per vector with the last 25 % averaged
(not 100 ms/10 ms; 2 ms vs 6 ms holds differ by <0.1 µV); the DC grid is the listed batch set, not every discrete
combination; Monte Carlo runs 1000 draws on 10 vectors (g = ±1 at IN = ±5 V, manual and CV endpoints, ±9 V
cases); loads 100 pF–2.2 nF are DC-irrelevant and appear in the dynamic gates; noise, THD+N, unpowered isolation,
partial power, rail loss, missing wiper and open sense are NOT RUN.

## Recorded results

See `results/gates.csv`. The circuit changes proposed from these results are evaluated on a scratch copy only; this
directory never edits `hardware/shared/gen/spec.py`.
