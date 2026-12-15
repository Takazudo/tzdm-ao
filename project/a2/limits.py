"""A2 allocation checks. No SPICE device, layout or production qualification."""
from itertools import product
from math import sqrt, pi, exp
from pathlib import Path
import json

oracle = json.loads((Path(__file__).resolve().parent.parent / 'reference/ao/r01/linear-oracle.json').read_text())
for g, x, m, c, target in oracle["runs"]:
    assert g*x + m + c == target

# Resistances in ohms, currents in mA, voltages at generator unless specified.
def estimate(g, x, m, cv, load, source, ron, pot):
    def wiper(f):
        return 1e7/(1e7 + 1000 + pot*f*(1-f))

    attenuation = 100000/(100000+source+ron)
    beta = (g+1)/2
    gain = 2*beta*wiper(beta)-1
    manual = m*wiper((m+5)/10)
    pre = (gain*x+cv)*attenuation+manual
    # 1M local DC return in parallel with Cf. Ideal amplifier, negligible gate current.
    # Vdrive = Vtip * (1 + Rout/Rload), Vminus from both drive and sense.
    k = (100+ron)/(1e6+100+ron)
    return pre, pre/(1+k*(998+ron)/load)

levels = (-5, 0, 5)
grid = list(product((-1,-.5,0,.5,1),levels,levels,levels))
assert len(grid) == 135
for load, source in product((10000,100000),(0,100,1000)):
    errors = []
    for g,x,m,c in grid:
        ideal = g*x+m+c
        if abs(ideal) > 9:
            continue
        for ron,pot in product((8.3,25),(8000,12000)):
            _, tip = estimate(g,x,m,c,load,source,ron,pot)
            errors.append(abs(tip-ideal))
    print(f'Rs {source:4} RL {load:6}  max ideal-device error {max(errors)*1000:6.2f} mV')
    if source <= 100:
        assert max(errors) < .02

# Absolute engineering allocations, not statistical combination. Resistive ratio error
# at unity, 0.05% elements in opposition. Bound multiple paths even on cancellation.
ratio = 1.0005/.9995
ratio_error = 5*(ratio**3-1)+10*(ratio**2-1)
bound = .020+ratio_error+.012+.006+.010+.010
print(f'Ratio {ratio_error*1000:.2f} mV, allocated combined {bound*1000:.2f} mV')
assert bound < .100
# Clip divider extremes, 2.5 mV allocated comparator offset + 2.5 mV bias error.
limits = [(5+sign*.012+sign*.005)*(1+ratio**sign) for sign in (-1,1)]
print('Trip interval V', *(round(n,4) for n in limits))
assert 9.9 <= limits[0] <= limits[1] <= 10.1
rail = 11.4-.45-.040*2.2
swing = (rail-.50)/(1+1024/10000)
assert swing > 9
print(f'Low rail {rail:.3f} V, 10k headroom ceiling {swing:.3f} V')
# Simple overload proxy: hard rail limit and first-order return, no recovery delay.
for sign in (-1,1):
    limit = min(rail-.50,swing)
    clipped = max(-limit,min(limit,15*sign))
    for us in range(1001):
        tip = 2*sign+(clipped-2*sign)*exp(-2*pi*50000*us*1e-6)
        if abs(tip-2*sign)<.020:
            break
    print(f'Overload proxy {clipped:+.3f} V, to {2*sign:+d} V within 20mV at {us} us')
    assert us <= 1000

# White noise: input series R x2, wipers x2, attenuator x2, summer x4, restore x2.
# Include unity paths, gain-of-two nodes and summer. Deliberately inflate effective R.
rnoise = 2*10000+2*4000*4+8*100000
noise = sqrt((4*1.380649e-23*323*rnoise+40*(6e-9)**2)*(20000-20))
print(f'White estimate {noise*1e6:.2f} uVrms')
assert noise < .0001
mag = 3*6.3/(4.7*.99)
clip = 25.2/(22.1*.99)
both = 12*1.5+.8+mag+clip+1.0+1.9+3.5
plus, minus = (both+.6+1.2)*1.2, (both+.5)*1.2
print(f'Lights {mag+clip:.3f} mA, with contingency +{plus:.3f} / -{minus:.3f} mA')
assert max(plus,minus) <= 40
print(f'At limits {2*12.6*.040:.3f} W. Short proxy {12.6**2/(998*.99):.3f} W for pair')
