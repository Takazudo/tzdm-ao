# AO channel model-based SPICE verification (A3)

Schematic-derived ngspice verification of the shared AO channel against `project/a2/LIMITS.md`. It augments
`hardware/shared/gen/loaded.py` (ideal-device arithmetic), which stays unchanged. Nothing here is a hardware
qualification: every result is a statement about vendor or substitute models under stated assumptions.

## Run it

```sh
python3 hardware/shared/sim/models/fetch.py            # network once: TI vendor models into .circuit-cache/models
python3 hardware/shared/sim/models/fetch.py --verify   # offline check of the cached models
python3 hardware/shared/sim/models/fit.py --check     # fitted substitute library matches its generator
python3 hardware/shared/sim/run.py --quick --out /tmp/ao-sim-quick --jobs 2           # CI subset, ~6 min (< 10 min)
python3 hardware/shared/sim/run.py --out /tmp/ao-sim --jobs 2 --record                  # full gate set, ~45 min
```

`run.py` exits 0 when every gate that ran is PASS, 1 on any FAIL and 3 when the vendor models are missing (it never
substitutes silently). `NOT RUN` and `REPORT` rows never count as PASS. `--record` copies the summaries into
`results/`. Tools: KiCad CLI 10 (`kicad-cli sch export netlist --format kicadxml`), ngspice 42 with
`set ngbehavior=psa`, Python 3 with numpy (THD+N fit). At most `--jobs` ngspice processes run at once. `--quick`
keeps every gate block but runs one nominal case per block (rails 12/12 V, 25 °C, 20 Monte Carlo draws, no inrush
bisection); it is a smoke check, not the evidence in `results/`, and its exit status is 1 because inrush fails.

## What is derived, never transcribed

- `netlist.py` exports both variant root schematics to native KiCad XML, requires identical connectivity, hashes the
  canonical connectivity (`netlist_connectivity_sha256` in `summary.json`) and maps every reference to a model by
  symbol, MPN and value (`R_CLASSES`, `ARRAYS`, `C_PARTS`). The Vishay ACAS AT arrays (RN1 2×10 kΩ, RN2/RN3
  4×100 kΩ) become one element per isolated resistor, named `RN2_1` … from the data-sheet pin pairs (1-4/2-3 and
  1-8/2-7/3-6/4-5); the gate code finds the ratio elements by the nets they join (`run.RATIO_SIGNS`), never by
  reference number, and stops if the array elements and that table disagree. An unknown part, a connected pot tab, a connected jack TN contact, a REF5050 DNC/TEMP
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
| OPA4197 | TI SBOMA34 OPAx197 PSpice Rev D (Final 1.3) | vendor; noise generator neutralised except in the noise gate |
| LM393B | TI SLCJ016 (subckt LM2903B, listed for LM393B) | vendor; `GND` pin renamed (see below) |
| REF5050 | TI SLIM175 REF5050 Rev A | vendor; noise diodes/sources neutralised except in the noise gate, 1 pF at node 62 |
| TMUX7412F | `models/tmux7412f-behavioral.lib` (TI offers IBIS only) | behavioural substitute from SCDS404B parameters |
| BAV199-7-F | `BAV199_LEAK` in `models/fitted-diodes.lib` (Diodes Inc. product page answers HTTP 403; not circumvented) | datasheet-fitted substitute: DS30232 max-VF table; reverse current = typical Fig. 3 shape scaled to the IR maxima 5 nA (75 V, 25 °C) and 80 nA (75 V, 150 °C), log-linear in temperature; `lks = 1` is that maximum |
| BAS16GW | `models/fitted-diodes.lib` (Nexperia model URLs answer HTTP 403; not circumvented) | fitted to max-VF table; leakage from table values; `lks = 1` is the maximum |
| Resistors | ACAS AT arrays: package absolute 0.1 %/10 ppm/K plus element matching 0.05 %/5 ppm/K tracking (owner bundle `component-vishay-acas-at-arrays`); Yageo RC 1 %/100 ppm/K; Kamaya FRC32 2.2 Ω 5 %, +1000 ppm/K | data-sheet tolerances |
| MLCCs | nominal in signal/reference benches; inrush uses the Samsung typical DC-bias readings (fitted C0/(1+(V/V0)^n)) and, separately, C0 × 1.1 with no derating | typical curve, not a guaranteed minimum |
| SS14 | fitted to Vishay SS12-SS16 Fig. 3 typical readings | datasheet-fitted substitute |
| Kingbright LEDs | fitted to the vector IF–VF curves | datasheet-fitted substitute |

Patches (`models/fetch.py` `PATCHES`, counts enforced): the noise generators of OPAx197 and REF5050 are replaced by
noiseless elements (they stall the operating point of the large benches). The noise gate uses separate copies
(`NOISE_PATCHES`) that keep every vendor noise generator. They also restate OPAx197's `R_NOISELESS` model, which
PSpice reads through `T_ABS=-273.15`, as ngspice's `noisy=0`: ngspice ignores `T_ABS` (a test divider showed full
4kTR noise), and without the change the OPAx197 internal resistors add about 0.6 mVrms of fictitious output noise. REF5050 node 62
gets 1 pF (dynamic-only, no DC effect). The LM2903B subcircuit names its V− pin `GND`, which ngspice treats as global
ground; without renaming, split-supply operation is wrong (the comparator saw V− = 0 V and parked its output at
mid-supply). `models/fit.py --check` proves the fitted library matches its generator.

Solver settings, each with evidence: `method=gear` (trapezoidal integration collapses the TI 1 F internal nodes
and gave wrong DC values); `abstol=1e-10` (the default lets OPAx197 chatter at ~10 ns steps; node voltages move
<0.01 µV on the quick DC batch); the reference bench uses `gmin=1e-11` so its operating point is the powered state.
Fallbacks (looser `reltol`, 2 µs step cap, single-vector supply decks) are logged per deck to `retries.log`; their
count is in `summary.json`. Where ngspice's own operating point fails or is false (bridge drivers at +4/+5 V, the REF
buffers at the 5 V REF_RAW bias, the reference noise bench), `circuit.tran_nodeset` runs the same circuit as a
transient that ramps the bias from 0 V and hands every final node voltage (internal model nodes included) to
`.nodeset`; the loop gate still rejects any solution whose amplifier inputs differ by more than 1 mV or whose REF
pair is not at ±REF_RAW (`op_hint` column of `stability.csv`). The inrush decks with DC-bias capacitors use
`abstol=1e-6` (ngspice's expression capacitors stall the step control at 1e-10 once the rails settle).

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
| Step / frequency | Overshoot, settling, 10 Hz–1 MHz small-signal response | Real distortion mechanisms |
| THD+N | 1 kHz, 9 V peak at OUT_TIP (IN 5 V + CV 4 V peak, g = +1) on the full signal bench at 11.4 and 12.6 V rails, 10 k/100 k loads: no clipping or flat top, THD+N from a least-squares fundamental fit (20 Hz–20 kHz) | Distortion: the macromodels are near-linear and the TMUX RON is constant, so the figure sits near the numerical floor |
| Noise | 20 Hz–20 kHz unweighted output noise, inputs grounded, centre manual, g = −1/0/+1, RL 10 k/100 k, 25/50 °C, vendor noise generators active, reference-path noise at MANUAL_G added in power | Pickup, lamp-switching and supply noise; TMUX noise beyond RON |
| Loop stability | Middlebrook double injection at each amplifier output, PM/GM per loop, bridge drivers at ±1/±2.5/±5 V, REF buffers at 0 V and 5 V bias | The bridge loop bench drives the divider top from an ideal source |
| Input impedance | Incremental DC (±1, ±5 V) and 1 kHz magnitude with clamp leakage at zero and at the fitted maximum; off-state (switches commanded off, powered) recorded | Unpowered off-state impedance (no model, see isolation) |
| Lamps | 5 V current, polarity mismatch, zero current and monotonicity for IN, CV and OUT monitors | Brightness, bleed, visibility |
| Supply / inrush / thermal | Steady current per rail with lamps and CLIP lit; inrush for J4 rise 1 µs, 100 µs, 1, 2, 5, 10 ms with typical DC-bias and with C0 × 1.1 capacitors, minimum passing rise by bisection; limiter feasibility (`limiter.py`); Tj estimate from RθJA | Cable inductance, PSU limit, REF start-up current in the inrush, board thermal model, 30 min case rise |
| Faults (powered) | Healthy-input shift while the other jack is forced ±12 V via 1 kΩ, output short current, supply reversal | Unpowered isolation, rail loss, latch (NOT RUN: no model of the TMUX7412F powered-off source path) |

Deviations from LIMITS.md, all stated in the gate notes: DC hold is 2 ms per vector with the last 25 % averaged
(not 100 ms/10 ms; 2 ms vs 6 ms holds differ by <0.1 µV); the DC grid is the listed batch set, not every discrete
combination; Monte Carlo runs 1000 draws on 10 vectors (g = ±1 at IN = ±5 V, manual and CV endpoints, ±9 V
cases); loads 100 pF–2.2 nF are DC-irrelevant and appear in the dynamic gates; unpowered isolation, partial power,
rail loss, missing wiper and open sense are NOT RUN.

## Recorded results

`results/` holds the full run (`--jobs 2`, 2861 s) of commit 88af369 on base 973a0b8 (arrays RN1–RN3, Kamaya fusible
R1/R2, CL31B475 C3, compensation capacitors C23–C26, 1 kΩ clamp series and BAV199 clamps); `summary.json` lists the
script hashes, the connectivity hash `0c76e48b…` and 35 solver fallbacks (`retries.log`). The previous recorded run
(schematic of cbb135e, BAT54S clamps, discrete 0.05 % resistors) is kept unchanged in `results/history/cbb135e/`.

| Gate | Limit | Worst value | Worst vector | Status |
| --- | --- | --- | --- | --- |
| Combined loaded error | ≤100 mV | 38.57 mV | id 142 (−9 V case), corner−, 12.6/12.6 V, 50 °C, pot 8 k | PASS |
| Gain / CV unity | ≤0.005 V/V | 0.0050 (0.004999963), centre 0.00103 | g = −1, corner−, 11.4/11.4 V, 50 °C | PASS (at the limit) |
| Manual offset endpoints / centre | 35 / 15 mV | 22.73 / 3.65 mV | M = −5, corner− | PASS |
| R01 in supplied order | ≤100 mV, polarity | 13.84 mV; over-range 9.988–11.092 V | id 114, nominal | PASS |
| Monte Carlo (1000 draws, 10 vectors) | ≤100 mV | 27.56 mV | id 142, draw 457 | PASS |
| REF5/REFN5 incl. FF sink | 12 mV | 8.89 mV | 12.6/12.6 V, 50 °C, corner−, FF 70 Ω | PASS |
| REF start / excursion | ≤100 ms / ±5.3 V | 47.5 ms / 5.044 V | 11.4 V 50 °C sym / 12.6 V 50 °C pos-first | PASS |
| Clip onset | 9.90–10.10 V | 10.0124 V | 11.4/12.6 V, Vos −, negative | PASS |
| Overload recovery | ≤1 ms | 15.6 µs | 12.6/12.6 V, 10 k, −15 V → −2 V | PASS |
| Step | ≤15 %, 1 % in 100 µs | 2.88 %, 6.4 µs | 100 k ‖ 2.2 nF, −5 V | PASS |
| Loop stability (all 12 loops, bridges ±1/±2.5/±5 V, REF at 0/5 V) | PM ≥50°, GM ≥8 dB | PM 61.1° (U1B), GM 13.4 dB (U1C) | 10 k ‖ 2.2 nF | PASS |
| Frequency response | ±0.5 dB to 20 kHz, −3 dB ≥50 kHz | 0.210 dB, −3 dB 83.2 kHz | J1, g = −1, 10 k | PASS |
| Input impedance DC / 1 kHz | 98–102 / 95–105 kΩ | 99.775–100.275 / 99.757–100.257 kΩ | J1, 0 °C, max clamp leakage | PASS |
| Off-state input impedance (powered, SW_EN = 0) | record | DC 8.8×10¹¹ Ω (substitute), 1 kHz 15.9 MΩ | — | REPORT |
| Noise 20 Hz–20 kHz | ≤100 µVrms | 17.65 µVrms (signal 17.54, reference 1.94) | g = 0, 100 k, 50 °C | PASS |
| THD+N 1 kHz 9 V peak | ≤0.2 %, no flat tops | 8.3×10⁻⁶ % (floor 2×10⁻⁶ %), crest 0.007 mV, 8.989 V peak | 11.4/11.4 V, 10 k | PASS (model-limited) |
| Lamps | 0.40–0.65 mA, ≤15 %, ≤10 µA | 0.527–0.535 mA, 0.01 %, 0.005 µA | 50 °C corners | PASS |
| Healthy-input shift / output short / reversal | <10 mV / ≤60 mA / report | 0.000 mV / 20.09 mA / 2.4 µA | — | PASS / PASS / REPORT |
| Steady supply per rail | ≤40 mA | 21.31 mA | 12.6 V, 50 °C, overload + | PASS |
| Inrush (typical DC bias) | ≤150 mA, <40 mA by 100 ms | 5298 / 1739 / 223 / 115 / 47 / 32 mA at 0.001 / 0.1 / 1 / 2 / 5 / 10 ms | 1 µs rise | FAIL |
| Inrush (MLCC C0 × 1.1, no derating) | same | 5303 / 2226 / 273 / 147 / 72 / 47 mA | 1 µs rise | FAIL |
| Minimum passing J4 rise time | author decision | 1.52 ms (typical bias) / 1.96 ms (C0 × 1.1) | bisection | REPORT |
| Thermal | Tj ≤105 °C | 63.1 °C | U3, 50 °C | PASS |
| Unpowered isolation, rail loss, missing wiper, open sense, latch | ≤10 µA per tip | — | — | NOT RUN |

Model fidelity per row is in `gates.csv`; THD+N and noise rows name their model limits there.

### Baseline (cbb135e) versus revised (973a0b8)

| Gate | cbb135e | 973a0b8 | Cause of the change |
| --- | --- | --- | --- |
| Combined loaded error | 103.11 mV FAIL | 38.57 mV PASS | BAV199 leakage (≤ about 6 nA at 50 °C) replaces BAT54S (µA); 1 kΩ clamp series |
| Gain / CV unity | 0.0123 FAIL | 0.0050 PASS | same, plus array tracking 5 ppm/K instead of the earlier opposing ±10 ppm/K |
| Input impedance DC | 94.1 kΩ FAIL | 99.775 kΩ PASS | clamp leakage |
| Step overshoot | 99 % FAIL | 2.88 % PASS | 10 pF / 22 pF feedback compensation |
| Loop stability | PM 12.3° FAIL; bridges +5 V NOT RUN | PM 61.1° PASS, all loops run | compensation; transient-primed operating point |
| R01 ordered | 65.20 mV | 13.84 mV | clamp leakage |
| Monte Carlo | 35.60 mV | 27.56 mV | clamp leakage; array model |
| REF accuracy | 10.14 mV | 8.89 mV | RN1 tracking |
| Inrush at 1 ms rise | 218 mA (passes from 2 ms) | 223 mA typical bias / 273 mA C0 × 1.1 (passes from 1.52 / 1.96 ms) | C3 2.2 µF X5R → 4.7 µF X7R; DC-bias modelling added |
| Noise, THD+N | NOT RUN | 17.65 µVrms, 8.3×10⁻⁶ % PASS | vendor noise generators re-enabled; THD+N transient |
| Off-state impedance | NOT RUN | REPORT | switches commanded off |
| Unpowered isolation | NOT RUN | NOT RUN (reason stated) | no powered-off TMUX model |

### Margins worth knowing

The gain row sits 37 ppm inside its limit. Its corner places each array pair at the data-sheet matching extreme
(0.05 % each way about the medial axis, i.e. 0.1 % ratio) with 10 ppm/K differential tracking over 25 K in all three
stages, plus the 125 Ω source-and-switch loss into the 100 kΩ termination. Any unmodelled ratio error of order
40 ppm (pot end resistance, board leakage, load-life drift: the ACAS 1000 h relative drift is up to 0.05 %) moves
it over the limit. This is an allocation question for A2, not a simulation defect.

### Inrush: a decision for the author

LIMITS.md requires ≤150 mA per rail but gives no J4 rise time. With the revised capacitors the limit is met only when
J4 rises in at least 1.52 ms (typical DC-bias capacitance) or 1.96 ms (every MLCC at C0 × 1.1, no bias derating);
a hot-plug edge of 1 µs gives 5.3 A per rail, set by the SS14 and the 2.2 Ω fusible element alone. Which rise time
the specification assumes is not chosen here.

Limiter feasibility (`limiter.py`, `results/limiter.csv`, capacitors at C0 × 1.1). The present entry drops 0.369 V at
40 mA (11.4 V, 50 °C, fusible +5 %) against the 0.538 V allocation (0.45 V + 40 mA × 2.2 Ω), so 0.17 V is spare.

| Option | Peak at 1 µs / 1 ms J4 rise | Drop at 40 mA | Verdict |
| --- | --- | --- | --- |
| Larger series resistance | needs 82 Ω (1 µs), 55 Ω (1 ms); 2.2 Ω passes from 2 ms | 3.80 V / 2.65 V | infeasible: 5–7× over the drop budget |
| BJT current limit at 150 mA | — (VBE 0.6 V / 150 mA = 4 Ω sense) | about 0.63 V | over budget; base drive also spends the 40 mA |
| Gate-RC/Miller soft-start MOSFET after each SS14 (generic level-1 models, 220 nF G–S, 22 nF + 10 kΩ G–D, 100 kΩ gate bias) | 88 mA at every rise time | 0.374 V (+5 mV) | feasible within both budgets |

Trade-off of the soft-start: about five parts per rail (P-channel on +12 V, N-channel on −12 V, gate RC, Miller
capacitor with its resistor), about 63 µA standing gate-bias current per rail (12.6 V across 200 kΩ), a rail ramp of about 6 ms instead of
<1 ms (the REF start gate counts from the end of the rail ramp and has 52 ms margin), MOSFET SOA during the ramp
(about ½CV² = 1.7 mJ per rail) and a new owner-bundle evidence chain. The SS14 must stay for reverse protection: a
reverse-protection-oriented FET body diode would conduct the inrush. Without a limiter the circuit passes only if
the author fixes the J4 rise time at ≥2 ms (or ≥1.52 ms accepting the typical bias curve).

### Unpowered isolation: why NOT RUN

Every tip meets a TMUX7412F source pin first. TI publishes only an IBIS model, and the project substitute models the
powered-off source as open. SCDS404B §7.6 gives IS(FA) Grounded/Floating ±125 µA typical at VS = ±60 V without a
maximum or a curve versus VS; it neither proves nor rules out ≤10 µA at ±12 V (a resistive scaling would give
about 25 µA). This needs a bench measurement.

### Candidate fix proposals

No spec.py change is proposed for the signal path: every signal gate passes. The only FAIL rows are the inrush rows,
which depend on the unstated J4 rise time; the limiter table above is the evaluated option if the author chooses a
fast rise. Its MOSFETs are generic models, so a spec.py patch would first need exact parts with owner bundles.
