# A15 correction note to A2.1 (issue #37)

This note corrects wording and records corner findings against the frozen A2.1 limits. It changes no limit in
`LIMITS.md`. Every number below is from a model run or arithmetic on data-sheet limits, not from a bench.

## Gain margin is 0.037 ppm, not 37 ppm

The recorded gain/CV unity row is 0.004999963 against 0.005 V/V. The margin is 0.000000037 V/V, which is
0.037 ppm of unity gain. Earlier wording put this margin at 37 ppm, a thousandfold overstatement.

## The recorded gain corner keeps general resistors nominal

LIMITS.md prescribes ±1 % general resistors. With every general resistor in the signal path at its adverse 1 %
extreme (R7 −1 %, R8 +1 %, R15 +1 %, R16 +1 %, R17 +1 %, R18 −1 %) on the recorded worst corner, the gain row fails
by 12.8 ppm (0.0050128 V/V). R7 and R9 dominate (±12.5 ppm each per 1 %); they terminate IN and CV in 100 kΩ and so
set the input divider against the source-and-switch resistance. Fitting R7/R9 as 100 kΩ 0.1 % 25 ppm/K still fails
by 5.4 ppm; 101 kΩ 0.1 % 25 ppm/K passes with 6.9 ppm margin. See `hardware/shared/sim/README.md`.

## The A2 ratio allocation does not close with the fitted arrays

The A2 opposing-ratio term assumes 0.05 % including drift (35.04 mV). The fitted ACAS grade U arrays reach 0.0625 %
per element over 0–50 °C, giving 43.82 mV. With the other A2 allocations unchanged the sum is 101.82 mV, 1.82 mV over
the 100 mV limit; adding the ACAS 1000 h relative drift (0.05 %) gives 136.97 mV. The simulated combined error
(38.57 mV) passes because the A2 allocations for the other terms are conservative, so this is a budget-wording
decision, not a measured failure.

## The reference allocation assumed the high grade

The fitted REF5050AIDGKR is the standard grade (0.1 %, 8 ppm/K). Re-running the reference gate with those limits
and amplifier offset drift gives 11.83 mV against 12 mV (PASS, 0.17 mV margin).

## The half-divider clip allocation is too small

LIMITS.md allocates 2.5 mV comparator offset and 2.5 mV bias. LM393B guarantees 4 mV offset over temperature and
50 nA bias. With the fitted RC0603FR 1 % divider R28/R29 the clip onset spans 9.858–10.160 V (FAIL against
9.90–10.10 V). YAGEO RT0603BRD07100KL (0.1 %, 25 ppm/K) gives 9.965–10.049 V (PASS).

## Bulk capacitors under bias

C1/C2 (CL31A106KBHNNNE) are about 3.2 µF typical at 12.6 V; C5 is about 7.3 µF at 5 V, inside the REF5050 1–50 µF
output range. The A2 "10 µF effective" wording cannot be met by any 1206 or 1210 part; it needs restating as a
nominal value.
