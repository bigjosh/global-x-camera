"""If the adapter powered blindly: how many reachable wrong placements would do harm, and of what kind."""
import sys; sys.dont_write_bytecode = True
import json
from collections import Counter
import numpy as np
import circuit as c, geometry as g, powered as pw, run as rr
M = json.load(open('results_0.35.json'))
keys = [tuple(tuple(n) for n in k) for k in M['keys']]
geo = [k for k, inf in zip(keys, M['info']) if inf['geo'] > 0][1:]
allst = c.camera_states()
st = [s for s in allst if s['name'] in ('OFF cell 4.2 V', 'OFF cell open', 'ON cell 3.7 V, RX floating')]
T = [rr.key_to_top(k) for k in geo]
res, (ti, si) = pw.evaluate(T, st)
# harm already present before power (tip bridges): unpowered all-Z solve
b, _ = c.build(T, st, [dict(Is=1e-13, rother=np.inf, k=1.0)], [{}])
v = b.solve()
pre = np.abs((v[:, c.IX['VCELL']] - v[:, c.IX['CBAT']]) / c.F201) > 0.35
pre |= (v[:, c.IX['R33']] - v[:, c.IX['CG']] < 2.5) & np.array([st[s]['on'] for s in si])
print('unconverged', res['unconv'], b.unconverged)
for s in range(len(st)):
    kinds = Counter(); harmful = 0; preonly = 0
    for i in np.nonzero(si == s)[0]:
        h = [x for x in pw.verdict(res, i) if 'shorted (in current limit)' not in x]
        if h:
            harmful += 1
            if pre[i]:
                preonly += 1
            for x in h:
                kinds[x.split(' (')[0].split(' at ')[0] if 'rail' in x else ''.join(ch for ch in x if not ch.isdigit() and ch != '.').strip()] += 1
    print(f'{st[s]["name"]}: {harmful} of {len(geo)} reachable wrong placements harmful if powered blindly '
          f'({preonly} of them already harmful before power: tip short)')
    for k, n in kinds.most_common(8):
        print(f'     {n:4}  {k}')
