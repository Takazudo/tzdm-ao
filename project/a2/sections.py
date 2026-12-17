"""Re-import ASCII STL. Check closed mesh edges and measure an interior section of each card."""
from collections import Counter
from pathlib import Path
import sys

for case, width in zip(('2P','2S','3P','4P','10','12','14'), (9.8,9.8,14.9,20,50.5,60.6,70.8)):
    path = Path(sys.argv[1]) / (case+'.stl')
    vertices = [tuple(map(float, s.split()[1:])) for s in path.read_text().splitlines() if 'vertex' in s]
    assert vertices and len(vertices)%3 == 0
    edges = Counter(tuple(sorted((p, vertices[i-2 if i%3 == 2 else i+1]))) for i,p in enumerate(vertices))
    assert set(edges.values()) == {2}
    # Cut through PCB thickness, away from other bodies. Intersect every spanning triangle edge.
    side = case == '2S'
    axis, at = (0,2.0) if side else (2,9.4)
    points = []
    for a,b in edges:
        if min(a[axis],b[axis]) < at < max(a[axis],b[axis]):
            t = (at-a[axis])/(b[axis]-a[axis])
            pt = [x+t*(y-x) for x,y in zip(a,b)]
            if not side or pt[2] > .01:
                points.append(pt)
    xx, yy, zz = zip(*vertices)
    section = [round(max(v)-min(v),3) for i,v in enumerate(zip(*points)) if i != axis]
    print(case, 'outer X', max(xx)-min(xx), 'Y', max(yy)-min(yy), 'rear', max(zz), 'section', section)
    assert abs(max(zz)-(45 if side else 27.8)) < .001
    assert abs(max(xx)-min(xx)-(10.05 if side else width)) < .001
    assert section == ([108,34] if side else [14.2 if case=='3P' else round(width-.8,2),
                                              21.6 if case.isnumeric() else 108])
