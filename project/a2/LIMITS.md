# Pre-layout acceptance • revision A2.1

Freeze before A3. A failure triggers a circuit revision or explicit Moya review of a new limit with the old failure retained. No pitch or qualification claim. The following values are engineering acceptance targets, not device specifications.

## Reproducible conditions

Use both rail magnitudes independently at 11.4, 12 and 12.6 V before protection, temperatures 0, 25 and 50°C, source resistances 0 and 100 Ω independently, and loads 10 kΩ and 100 kΩ in parallel with 0, 100 pF, 1 nF and 2.2 nF. Reference AGND at J4 and measure each tip relative to its own sleeve. Test 1 kΩ source and 10 nF load separately as stress cases. Use 0.05% independent opposing precision resistors including drift, ±1% general resistors, pot tracks 8/10/12 kΩ, effective capacitors 80/100/120%, ±25% compensation sensitivity. Sweep switch resistance through 8.3 and 25 Ω per path and include device leakage corners. These last values are study assumptions. Add verified limits and device models before sign-off. Test all listed discrete operating combinations, opposing extrema per function and seeded random combinations (seed 2102, 1000 draws uniformly within assigned tolerances per nominal operating case). Preserve the worst vector, model hash, netlist revision, raw waveforms and reconnection conditions.

Use the 135-vector R01 grid in the supplied order, plus the seven frozen cases. Set electrical fractions for a = (g+1)/2 and b = (manual+5)/10. Check motor-free physical sweep separately at measured end stops and marked midpoints. For DC hold 100 ms after settling and average the last 10 ms. Resolve 0.1 mV or better. For dynamics sample ≥10 MS/s, verify convergence at half step. Clip comparison uses pre-isolation voltage, DC accuracy uses loaded jack voltage.

| Function | Numerical gate | Required proof |
| --- | --- | --- |
| Gain and CV | Other terms zero, apply ±5 V separately. Half-difference divided by 5 within 0.005 V/V of each g and CV unity. At electrical centre require absolute gain ≤0.005. Physical endpoints within 0.03 and centre within 0.05 V/V. | Loaded corner simulation and bench, both directions |
| Offset and zero | With input tips grounded, manual electrical endpoints ±5 V within 35 mV, centre within 15 mV. Physical stop error ≤150 mV, marked centre ≤250 mV. Null residual after trimming by controls ≤15 mV. | Simulation, then actual tapers and repeatability |
| Combined and usable swing | Require ≤100 mV absolute loaded error vs generator ideal for every abs(S) ≤9 V at electrical fractions. Add ±9 V cases with g=1, IN=±5, CV=±4 and manual zero. 1 kHz, 9 V peak, ≤0.2% THD+N and no flat tops. | DC and transient corners, then analyzer |
| Input impedance | Incremental ΔVtip/ΔI from ±1 and ±5 V DC, 98–102 kΩ per input. At 1 kHz require 95–105 kΩ magnitude. Record off-state separately. | AC/DC simulation and bench |
| Reference | REF5 and REFN5 within 12 mV of target loaded, start to within band in 100 ms, no excursion beyond ±5.3 V even with asymmetric sequencing. | Model startup and load steps, then scope |
| Clip onset | Ramp ideal sum from 0 to each ±12 V and back at 1 V/ms. First CLIP_N sink ≥0.5 mA at abs(OUT_INTERNAL) 9.90–10.10 V, release within 100 mV, no extra crossings. Record where jack error first exceeds 100 mV separately. | Comparator simulation and bench including unequal rails |
| Overload | Apply both ±15 V ideal combinations for 100 ms, then ±2 V and opposite polarity 2 V. Report actual rail limits and clamp current. Correct polarity, no latch, CLIP asserted at sustained overload. Recover within 20 mV in ≤1 ms and stay there 10 ms. | Nonlinear macromodel and scope, no ideal-source waiver |
| Stability and bandwidth | Phase margin ≥50°, gain margin ≥8 dB every loop, especially sense and bridge at both polarities. For 0 to ±5 V steps (1 µs rise) ≤15% overshoot, within 1% in 100 µs, no sustained oscillation at 10 nF. Sweep 10 Hz–1 MHz at 100 mV peak, g=±1 and CV, ±0.5 dB through 20 kHz vs DC, −3 dB ≥50 kHz. | Loop breaks preserving bias, transient corners, then load fixture |
| Noise and lamps | Grounded inputs, g=−1/0/+1, centre manual, 20 Hz–20 kHz unweighted ≤100 µVrms. For each monitor at ±1/2.5/5 V require monotonic light, 5 V 0.40–0.65 mA, polarity mismatch ≤15%, zero ≤10 µA. Switching lights shifts jack DC ≤2 mV and adds ≤25 µVrms. | Noise model and analyzer. Brightness, bleed and sign visibility require physical inspection. |
| Current and heat | Each rail ≤40 mA steady over all vectors including lamps, local raw +5 draw zero. Inrush ≤150 mA per rail and below 40 mA within 100 ms. Allow fault ≤60 mA steady per rail for a 60 s jack short. At 50°C ambient require estimated Tj ≤105°C and case rise ≤35°C after 30 min. | Transient, thermal and derating review before current-limited bench checks |
| Isolation and faults | Both rails grounded then floating, force each jack separately to 0 and ±12 V through 1 kΩ. After 1 s require ≤10 µA per tip and floating rails <0.3 V. Sweep supply order and loss of one rail, reversal, jack short, forced opposite ±10 V through 1 kΩ, missing wiper and open sense. No rating violation, sustained oscillation or latch. Healthy input must shift <10 mV during other-input overvoltage at the same commanded operating point. Return to limits within 100 ms of restoration. | Fault model with supply sinks included. Partial power, reverse leakage, thermal and short survival require independent hardware authorization. |

## What the A2 arithmetic establishes

`python3 project/a2/limits.py` screens ideal devices. Under matched input conditions at Rs ≤100 Ω the worst grid error within ±9 V was 13.05 mV into 10 kΩ. At 1 kΩ source it was **102.01 mV**. Source loading alone can break the generator-based limit. The script's grid uses equal Rs, with full independent corner tests still required.

An opposing ratio r = 1.0005/0.9995 contributes ≤5(r³−1)+10(r²−1) = 35.04 mV. Reserve 20 mV for source, switch and wiper loading, 12 mV reference, 6 mV amplifier offsets and drift, 10 mV leakage and 10 mV residual return/load/indicator errors. Total 93.04 mV, leaving 6.96 mV. Verify the combined budget under simultaneous errors, particularly bridge crossover and the hot clamps. A nominal 100 µV op amp offset at noise gain 4 contributes 0.4 mV in the summer. The 6 mV allowance is conditional, not a guaranteed sum. For the half divider use 12 mV reference, 2.5 mV comparator and 2.5 mV bias allocations. Trip estimate 9.961–10.039 V. Comparator bias over temperature could exceed that allocation.

Low filtered rail 11.4−0.45−0.04×2.2 = 10.862 V. Allowing 0.5 V amplifier headroom and 1024 Ω feed gives a 9.399 V ceiling into 10 kΩ. A hard limiter followed by one 50 kHz pole recovers to same-sign 2 V within 20 mV in 19 µs in either direction. This excludes saturation storage, switch faults and loop dynamics. Hardware recovery remains unknown. A 100 kΩ node with 10 pF alone poles near 159 kHz. At 32 pF that falls to 49.7 kHz. The 100 Ω/1 nF feedback path alone has a 1.59 MHz scale. None is a stability proof.

At 323 K use 852 kΩ equivalent white-noise resistance for eight 100 kΩ contributions, two 10 kΩ input series elements and two 4 kΩ taps at gain two. Add 40 times (6 nV/√Hz)² for amplifier noise power and integrate over 19,980 Hz. Estimate **18.23 µVrms** excluding 1/f, reference, bias noise, pickup, clamp current, loop peaking and lamp switching.

| Dual-rail allocation in mA | Positive | Negative magnitude |
| --- | ---: | ---: |
| Three quads at 1.5 per channel | 18.00 | 18.00 |
| TMUX, comparator | 0.60 + 0.80 | 0.50 + 0.80 |
| REF5050 | 1.20 | 0 |
| Three bridges and clip, ignoring LED drops at high rail and −1% resistors | 5.214 | 5.214 |
| External 9 V load, references and pot, remaining signal/enable/bias reserve | 1 + 1.9 + 3.5 | 1 + 1.9 + 3.5 |
| With 20% contingency | 38.656 | 37.096 |

These planning allocations combine different data-sheet test conditions. The +5 V bus is unused. At the 40 mA limits, 2×12.6×0.040 = 1.008 W input. A ground short places up to 12.6²/(998×0.99) ≈ 0.161 W in the pair before foldback, about 81 mW each. With two driven outputs the differential can be larger. Analyze both driver safe operating limits and resistor pulse ratings. No manufacturer maximum, thermal pass or tested protection is implied.
