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
bisection); it is a smoke check, not the evidence in `results/`. Its supply block can abort on an OPAx197 timestep
failure at 12.0 V; that predates A20 (it fails the same way on `main` 1b11acf).

## What is derived, never transcribed

- `netlist.py` exports both variant root schematics to native KiCad XML, requires identical connectivity, hashes the
  canonical connectivity (`netlist_connectivity_sha256` in `summary.json`) and maps every reference to a model by
  symbol, MPN and value (`R_CLASSES`, `ARRAYS`, `C_PARTS`). The Vishay ACAS AT arrays (RN1 2×10 kΩ, RN2/RN3
  4×100 kΩ) become one element per isolated resistor, named `RN2_1` … from the data-sheet pin pairs (1-4/2-3 and
  1-8/2-7/3-6/4-5); the gate code finds the ratio elements by the nets they join (`run.RATIO_SIGNS`), never by
  reference number, and stops if the array elements and that table disagree. An unknown part, a connected pot tab, a connected jack TN contact, a REF5050 DNC/TEMP
  connection or a TMUX pad not on its GND pin raises and stops the run. The make of a jack is not part of the hash (`RECORDED_JACK`): only its contacts reach the simulation. With the
  A25 jack the hash is equal to the recorded one, so A25 did not need a new run. Pots are two resistors split at the electrical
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
| 1N4148W-7-F | `W1N4148W_LEAK` in `models/fitted-diodes.lib` (fitted in A17 to the Semtech 1N4148W rows; no vendor SPICE model) | datasheet-fitted substitute: max-VF table (equal to BAS16GW); leakage linear in V, exact at the IR maximum 25 nA (20 V, 25 °C), ×1000 per 125 K; `lks = 1` is the maximum. A22 fitted Diodes 1N4148W-7-F (DS30086), whose VF, IR, CT and trr maxima equal those rows, so the model is reused unchanged |
| Resistors 0.1 % | RT0603BRD07100KL at R28/R29 (class `precision`): 0.1 %, 25 ppm/K | data-sheet tolerances (adopted in A17) |
| Resistors | ACAS AT arrays: package absolute 0.1 %/10 ppm/K plus element matching 0.05 %/5 ppm/K tracking (owner bundle `component-vishay-acas-at-arrays`); Yageo RC 1 %/100 ppm/K; Kamaya FRC32 2.2 Ω 5 %, +1000 ppm/K | data-sheet tolerances |
| MLCCs | 100 nF decouplers are YAGEO CC0603KRX7R9BB104 since A22 (no retained DC-bias curve, nominal as before); nominal in signal/reference benches; inrush uses the Samsung typical DC-bias readings (fitted C0/(1+(V/V0)^n)) and, separately, C0 × 1.1 with no derating | typical curve, not a guaranteed minimum |
| SS14 | fitted to Vishay SS12-SS16 Fig. 3 typical readings | datasheet-fitted substitute |
| AO3401A / AO3400A (A20 soft-start Q1/Q2) | level-1 MOSFETs in `circuit.py` `FETS`: VTO at the AOS VGS(th) minimum, typical and maximum, KP from the maximum RDS(on), Ciss/Crss split into fixed CGS/CGD/CDS, body diode `DBODY_SS` | datasheet-fitted substitute; no gate-charge curve, no temperature dependence |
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
| Supply / inrush / thermal | Steady current per rail with lamps and CLIP lit; inrush for J4 rise 1 µs, 100 µs, 1, 2, 5, 10 ms with typical DC-bias and with C0 × 1.1 capacitors at each soft-start VGS(th) corner; soft-start ramp, FET VGS, single-pulse SOA and the entry drop at 40 mA (A20; `limiter.py` retired); Tj estimate from RθJA | Cable inductance, PSU limit, REF start-up current in the inrush, board thermal model, 30 min case rise |
| Faults (powered) | Healthy-input shift while the other jack is forced ±12 V via 1 kΩ, output short current, supply reversal | Unpowered isolation, rail loss, latch (NOT RUN: no model of the TMUX7412F powered-off source path) |

Deviations from LIMITS.md, all stated in the gate notes: DC hold is 2 ms per vector with the last 25 % averaged
(not 100 ms/10 ms; 2 ms vs 6 ms holds differ by <0.1 µV); the DC grid is the listed batch set, not every discrete
combination; Monte Carlo runs 1000 draws on 10 vectors (g = ±1 at IN = ±5 V, manual and CV endpoints, ±9 V
cases); loads 100 pF–2.2 nF are DC-irrelevant and appear in the dynamic gates; unpowered isolation, partial power,
rail loss, missing wiper and open sense are NOT RUN.

## Recorded results

`results/` holds the full run (`--jobs 4`, 1903 s) of the A20 schematic (issue #55, branch base d65cc79): KiCad
10.0.9, ngspice-42, connectivity hash `3046093b…` (`summary.json`), 31 solver fallbacks in `retries.log`. The soft-start
parts are part of the exported netlist, so every gate sees them. Against the A19 record on `main` 1b11acf, the two
inrush FAIL rows and the limiter and minimum-rise REPORT rows are replaced by the soft-start gates below; every other
gate keeps its status. Monte Carlo moves from 27.45 to 26.89 mV and the R01 grid from 13.84 to 13.75 mV because the
draws follow the netlist part order, which gained twelve parts. Two symmetric 25 ms REF start cases at 12.6 V and
FF 1 GΩ need the 1.2× slower ramp (30 ms) as the solver fallback, recorded in `reference-startup.csv` `ramp_s`.
Earlier records are in `results/history/` and in Git history.
The A15 corner studies are in `results/a15/` (see [A15 corner studies](#a15-corner-studies-issue-37)).

| Gate | Limit | Worst value | Worst vector | Status |
| --- | --- | --- | --- | --- |
| Combined loaded error | ≤100 mV | 38.57 mV | id 142 (−9 V case), corner−, 12.6/12.6 V, 50 °C, pot 8 k | PASS |
| Gain / CV unity | ≤0.005 V/V | 0.0050 (0.004999963), centre 0.00103 | g = −1, corner−, 11.4/11.4 V, 50 °C | PASS (at the limit) |
| Manual offset endpoints / centre | 35 / 15 mV | 22.73 / 3.65 mV | M = −5, corner− | PASS |
| R01 in supplied order | ≤100 mV, polarity | 13.84 mV; over-range 9.988–11.092 V | id 114, nominal | PASS |
| Monte Carlo (1000 draws, 10 vectors) | ≤100 mV | 26.89 mV | id 142 | PASS |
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
| Inrush, soft-start fitted (typical DC bias) | ≤150 mA, <40 mA by 100 ms | 74 / 74 / 74 / 74 / 74 / 85 mA at 0.001 / 0.1 / 1 / 2 / 5 / 10 ms; 21.3 mA at 100 ms | each VGS(th) corner | PASS |
| Inrush, soft-start fitted (MLCC C0 × 1.1, no derating) | same | 100 / 100 / 100 / 100 / 99 / 100 mA; 21.3 mA at 100 ms | each VGS(th) corner | PASS |
| Soft-start rail ramp to 10.9 V | report | 22.4 ms | longest row | REPORT |
| Soft-start FET \|VGS\| | <12 V | 5.79 V | all rows | PASS |
| Soft-start FET SOA (single pulse, 50 °C) | ≤5 W peak, Tj ≤150 °C | 0.702 W, 1.68 mJ, Tj 67.5 °C | all rows | PASS (chart readings) |
| Entry drop at 40 mA (SS14 + FET + fusible +5 %, 11.4 V, 50 °C) | ≤0.538 V | 0.370 V | VGS(th) max | PASS |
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

The gain row sits **0.037 ppm** (unity-relative: 0.005 − 0.004999963 V/V) inside its limit, not 37 ppm. Its corner
places each array element at the data-sheet matching extreme (0.05 % each way about the medial axis, i.e. 0.1 % per
ratio) with opposing 5 ppm/K tracking over 25 K (10 ppm/K differential) in all three stages, plus the 125 Ω
source-and-switch loss into the 100 kΩ termination. Those terms alone use the limit to within about 13 ppm
(`a15_analytic.gain_stack`); the Kelvin path (R18's current through R17 and the sense switch) and leakage use the
rest. Every general (1 %) resistor stays nominal in that corner, although LIMITS.md prescribes ±1 %: with them at their
adverse tolerance the corner fails by 12.8 ppm (A15 below). Unmodelled ratio errors (pot end resistance, board leakage,
the ACAS 1000 h relative drift of up to 0.05 %) add to that.

### Inrush: soft-start fitted (A20, issue #55)

LIMITS.md requires ≤150 mA per rail but gives no J4 rise time. Without a limiter a 1 µs hot-plug edge drew 5.3 A per
rail (set by the SS14 and the 2.2 Ω fusible element alone), and the limit held only for rises of 1.52 ms (typical
bias) or 1.96 ms (C0 × 1.1). The owner chose the A15 retuned soft-start over a rise-time rule. After each SS14 an
AO3401A (Q1, +12 V) or AO3400A (Q2, −12 V) carries the rail; its gate has 470 nF to the source, 10 nF + 10 kΩ to the
drain (Miller ramp) and 220 kΩ each to AGND and to the source, which sets |VGS| to about 6.3 V in steady state. The
gate sits at about 0.26 V when J4 steps (12.6 V × 10 nF / 480 nF), below the 0.5 V minimum |VGS(th)|. The standing gate
bias is about 29 µA per rail.

The gate run above passes inrush at every rise and VGS(th) corner, and the A15 study adds passive tolerance corners
(72 of 72 PASS, worst 113.8 mA). The cost is a rail ramp of up to 22.4 ms instead of under 1 ms. The REF start gate
therefore adds symmetric 25 ms ramp cases, and the slowest still settles at 47.5 ms. The SOA gate uses the AOS Fig. 10
single-pulse limit and the Fig. 11 ZthJA at 100 ms (25 °C/W) for 1 in² of 2 oz copper. Those are chart readings; the
A22 land sets the real copper (NEEDS BENCH). The SS14 stays for reverse protection, because a FET body diode would
conduct the inrush.

A re-plug soon after a dropout is not covered: the 470 nF gate capacitor keeps the FET on, so the A15 reconnection
cases still fail (below).

### Unpowered isolation: why NOT RUN

Every tip meets a TMUX7412F source pin first. TI publishes only an IBIS model, and the project substitute models the
powered-off source as open. SCDS404B §7.6 gives IS(FA) Grounded/Floating ±125 µA typical at VS = ±60 V without a
maximum or a curve versus VS; it neither proves nor rules out ≤10 µA at ±12 V (a resistive scaling would give
about 25 µA). This needs a bench measurement.

### Candidate fix proposals

The A15 studies below turn up three signal-path failures under the prescribed corners and one supply decision. They
were proposals for A17 (issue #39). A17 fitted item 1 (R28/R29 RT0603BRD07100KL) and re-recorded both the full run and
the A15 studies with the fitted 1N4148W bridge model; no gate changed status. The clip table rows keep their A15 labels
because `a15.py` is hashed into the record: "(present)" there means the pre-A17 1 % parts. A18 (issue #40) fitted
item 2 (R7/R9 RT0805BRD07101KL) and re-recorded both runs; no gate changed status. The gain corner with the fitted
R7/R9 at their 0.1 % limit and 25 ppm/K (`rt_terms`) passes with +6.88 ppm margin, as A15 predicted; `general1` holds
R7/R9 nominal (+9.65 ppm). The A18 change to `a15.py` touches only the gain study, which alone was re-run; the other
study rows come from the same netlist with the previous script. The table below keeps the A15 values that justified
the part. A19 re-recorded the full run and every A15 study with the current scripts (only the fidelity label in
`run.py` changed); every row and gate reproduced exactly. One retired-divider clip corner (RC0603FR 1 % at 12.0/12.0 V, T50, pol +1, trip high) stalled ngspice past the one-hour cap and is
NOT RUN; that comparison case already FAILs, and the fitted RT0603 divider passes at 9.965–10.049 V. Item 3 remains an
open decision.

1. R28/R29 (clip half divider): RC0603FR-07100KL → YAGEO RT0603BRD07100KL (LCSC C122538, 0.1 %, 25 ppm/K). Clip
   onset 9.858–10.160 V FAIL becomes 9.965–10.049 V PASS.
2. R7/R9 (IN and CV 100 kΩ terminations): a 0.1 %, 25 ppm/K part at 101 kΩ restores the gain row with 6.9 ppm
   margin; 100 kΩ at 0.1 % still fails by 5.4 ppm. The value shift compensates the 125 Ω source-and-switch loss.
   The exact orderable part is for A14/A17 sourcing.
3. J4 rise time or soft-start: either fix the J4 rise at ≥2 ms in the specification, or adopt the retuned
   AO3401A/AO3400A soft-start (A15 table) as a separate architecture change.
4. Simulation constants (`circuit.py`): use the standard-grade REF5050 (0.1 %, 8 ppm/K), the OPA4197 offset drift and
   the 4 mV full-temperature LM393B offset in the recorded gates.

## A15 corner studies (issue #37)

`a15.py` runs the corner studies on the same exported netlist and benches as `run.py`; `a15_analytic.py` holds the
data-sheet arithmetic. Results are in `results/a15/` (`a15-summary.json` carries the connectivity hash and script
hashes). `hardware/shared/test/test_a15_corners.py` regresses the clip window, the gain stack, the TMUX
orientation, capacitor bias and result freshness.

```sh
python3 hardware/shared/sim/a15.py --out /tmp/a15 --jobs 2 --record   # all studies, about 25 min
python3 hardware/shared/sim/a15.py --out /tmp/a15 --studies clip,gain  # a subset
python3 hardware/shared/sim/a15_analytic.py                            # arithmetic only, no simulator
python3 hardware/shared/test/test_a15_corners.py
```

### Gain failed by 12.8 ppm with 1 % terminations (A15); the fitted RT0805 terminations pass

| Case | Worst gain error (limit 0.005 V/V) | Margin | Status |
| --- | --- | --- | --- |
| Recorded corner, general resistors nominal | 0.004999964 | +0.036 ppm | PASS |
| Plus every general signal resistor at its adverse 1 % | 0.005012840 | −12.84 ppm | FAIL |
| R7/R9 100 kΩ 0.1 % 25 ppm/K, others adverse 1 % | 0.005005442 | −5.44 ppm | FAIL |
| R7/R9 101 kΩ 0.1 % 25 ppm/K, others adverse 1 % | 0.004993124 | +6.88 ppm | PASS |

Corner: g = −1, arrays at opposing extremes, 11.4/11.4 V, 50 °C, pot 8 kΩ, 125 Ω source-and-switch per path,
maximum clamp leakage. Sensitivity per 1 % (`a15-gain-sensitivity.csv`): R7 and R9 ±12.5 ppm, R11/R12 ±2 ppm at
g = +1, R15/R16 0.06 ppm, R17 0.10 ppm, R18 0.13 ppm. `a15_analytic.gain_stack` reproduces the array-only stack
within about 13 ppm of the limit. RN2/RN3 grade U reach 0.0625 % per element over 0–50 °C, an A2 ratio term of
43.82 mV against the 35.04 mV allocation (1.82 mV over the 100 mV total; see `project/a2/A15-NOTES.md`).

### Reference passes with the standard-grade REF5050

The fitted REF5050AIDGKR is standard grade (0.1 %, 8 ppm/K); the recorded gates used high-grade limits. With
standard-grade limits plus OPA4197 offset drift, REF5/REFN5 worst is 11.83 mV against 12 mV (PASS) at 12.6/12.6 V,
50 °C, corner −, FF 70 Ω. Manual endpoints/centre: 26.09/3.90 mV against 35/15 mV (PASS).

### Clip onset fails with the fitted 1 % divider

LM393B offset 4 mV over temperature (SLCS005AH), input bias up to 50 nA injected into the divider node, both
polarities, rails 12/12 V and unequal 11.4/12.6 V both ways, 0 and 50 °C, reference at its standard-grade
extremes, divider at its tolerance-and-drift extremes; onset and release are both recorded (hysteresis):

| R28/R29 | Onset span | Status |
| --- | --- | --- |
| RC0603FR-07100KL, 1 %, 100 ppm/K (fitted before A17) | 9.858–10.160 V | FAIL |
| RT0603BRD07100KL, 0.1 %, 25 ppm/K (C122538, fitted since A17) | 9.965–10.049 V | PASS |

### Faults are bounded in the model; unpowered isolation stays NOT RUN

| Fault | Result | Status |
| --- | --- | --- |
| J3 forced +10 V / −10 V through 1 kΩ, output commanded to the opposite 5 V | tip 10.3 mA, rail ≤18.4 mA (≤60 mA) | REPORT |
| Kelvin sense open (R17 at OUT_SENSE) | output shifts about 450 mV at 5 V (R18 closes the loop locally); rail ≤8.6 mA | REPORT |
| RV1 wiper open | gain goes to −1 (−10 V shift at g = +1, IN 5 V); rail ≤8.1 mA | REPORT |
| RV2 wiper open | manual offset goes to 0 (−5 V shift at M = +5) | REPORT |
| VEE or VCC at 0 V | outputs within ±34 mV; the TMUX substitute treats a missing rail as off, so this is model-limited | REPORT |
| Unpowered isolation ≤10 µA per tip | no powered-off TMUX model; SCDS404B gives only ±125 µA typical at ±60 V | NOT RUN |

TMUX7412F orientation from `spec.py`: every jack tip is on a source pin (S1 IN_TIP, S2 OFFSET_TIP, S3/S4 OUT_TIP) and
every protected internal node on a drain pin (D1 IN_PROT, D2 CV_PROT, D3 OUT_DRV, D4 OUT_SENSE), so the fault-protected
source terminal faces the jack as intended.

### Inrush with the soft-start passes every cold rise; a fast re-plug still fails

| Case (soft-start fitted, VGS(th) minimum) | Peak per rail | Status |
| --- | --- | --- |
| J4 rise 1 µs to 5 ms, ideal source or 0.3–2 µH with 0.1–0.5 Ω, typical bias and C0 × 1.1 | ≤150 mA | PASS (30 rows) |
| One rail 50 ms late, or one rail missing | ≤150 mA | PASS (4 rows) |
| Dropout 1 / 10 / 100 ms, then a 1 µs reconnect (1 µH, 0.3 Ω) | 1.39 / 3.99 / 0.19 A | FAIL |

Before A20 the worst row was 5.30 A at a 1 µs rise. During a short dropout the board rails discharge through the load,
but the gate capacitor holds |VGS| near 6 V (time constant about 470 nF × 110 kΩ = 52 ms), so the FET is still on when
J4 returns. A diode from AGND to each gate only clamps the gate after the rail has collapsed. In an unrecorded trial it
fixed the 100 ms row and left the 1 ms and 10 ms rows unchanged. A fast re-plug therefore needs an active gate reset,
which is an owner decision. The reference branch (REF5050, U1C/U1D, C3–C5) draws 29.1 mA on VCC and 3.5 mA on VEE while
starting from 3 V over 1 ms, which adds to the supply-bench figures.

### Soft-start corners: the as-built network passes (A20)

AO3401A and AO3400A as datasheet-fitted level-1 models at VGS(th) minimum, typical and maximum. J4 rises of 1 µs,
100 µs, 1 ms and 10 ms, with capacitors at typical bias and at C0 × 1.1. The passive corners are nominal, kick
(Cgs −10 %, Cgd +10 %) and fast (Cgs −10 %, Cgd −10 %, gate resistors −1 % / +1 %).

| Gate network (G–S, G–D, gate bias) | Rows passing | Worst peak | FET energy / peak power | Max \|VGS\| | Ramp | Drop at 40 mA |
| --- | --- | --- | --- | --- | --- | --- |
| 470 nF, 10 nF + 10 kΩ, 220 kΩ (fitted, A20) | 72 of 72 | 113.8 mA | 1.73 mJ / 0.72 W | 5.95 V | ≤22.4 ms | 0.370 V |
| 220 nF, 22 nF, 100 kΩ (generic, A15, not fitted) | 12 of 24 | 515 mA | 1.62 mJ / 4.31 W | 6.15 V | ≤9.3 ms | 0.370 V |

The generic network failed with real low-threshold parts because its capacitive divider lifts the gate to about
1.15 V at the edge.

### A14 candidates

U3 = OPA4991 (configuration A, OPA2991 macromodel SBOMB49 with Vos 850 µV; U1/U2 stay OPA4197) is **rejected**: the
lamp drivers U3B–U3D reach PM 23.9° (10 kΩ ‖ 2.2 nF, ±5 V bias) and the output driver U3A 38.1° (100 kΩ, no load
capacitance), against 50°. It would need new compensation, which is a separate design change.

| U3 = OPA4991 study | Limit | Worst | Status |
| --- | --- | --- | --- |
| Combined loaded error, corners ± | ≤100 mV | 39.40 mV | PASS |
| Lamps at 11.4 V | 0.40–0.65 mA, ≤15 %, ≤10 µA | 0.527–0.535 mA, 0.01 %, 0.024 µA | PASS |
| Step 0 → ±5 V, also 10 nF | ≤15 %, 1 % in 100 µs | 3.89 %, 6.4 µs, no late oscillation | PASS |
| Overload ±15 V → ±2 V | 20 mV in ≤1 ms | 14.3 µs in 14 of 16 cases; 2 cases at 12.6 V, 10 kΩ, positive overload stalled the solver (20 min cap) | NOT RUN |
| Output jack short | ≤60 mA per rail | 19.91 mA; R15+R16 143.6 mW | PASS |
| Noise 20 Hz–20 kHz | ≤100 µVrms | 17.57 µVrms at g = −1/0; g = +1 deck failed to load the model | NOT RUN |
| Loop stability U3A–U3D | PM ≥50°, GM ≥8 dB | PM 23.9° (U3B–D), 38.1° (U3A); GM 16.4 dB | FAIL |

The other A14 candidates are qualified on their data sheets and the existing benches:

| Candidate | Evidence | Verdict |
| --- | --- | --- |
| OPA4197IDR (C2058532, SOIC-14) for U1–U3 | SBOS737C shares one pin-function column for D and PW; RθJA 86.4 vs 92.6 °C/W | Qualified, pin map identical; same model |
| 1N4148W (C81598) or BAS16GWX (C179340) in D5–D8, D10–D13, D15–D18 | VF max 0.715 V at 1 mA and 0.855 V at 10 mA, equal to BAS16GW; IR 25 nA at 20 V; pin 1 cathode | Qualified: lamp current is set by the 4.7 kΩ sense, VF only spends headroom. CT 2 pF vs 1.5 pF is negligible beside 4.7 kΩ. Bridge symmetry is unspecified for both |
| XL-1005UWC (C20613596) white lamp | VF given only at 20 mA (2.6–3.3 V); a 3.3 V bound at 0.53 mA passes the lamp bench | Qualified electrically; visibility at 0.53 mA NEEDS BENCH |
| AC1210FR-07499RL (C230259) for R15/R16 | 0.5 W at 70 °C, 1 %, ±100 ppm/K, 200 V, as RC1210; short 68.6 mW each, a direct 12 V tip short about 0.29 W each | Qualified |
