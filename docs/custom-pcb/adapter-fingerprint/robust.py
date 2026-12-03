"""Seated acceptance under tolerances beyond the four corners used to set the bands."""
import sys; sys.dont_write_bytecode = True
import itertools, json
import numpy as np
import circuit as c, geometry as g, run as rr
sys.argv = ['x', 'results_0.35', 'B']
import verify_rules as vr
pats = rr.patterns()
st = c.camera_states()
bad = 0; tot = 0; worst = {}
for RS, VDD, k, Is, ro in itertools.product((46.53e3, 47.47e3), (3.25, 3.35), (0.99, 1.01), (1e-16, 1e-10), (np.inf, 10e3)):
    c.RS, c.VDD_A = RS, VDD
    b, (ti, si, ci, pi) = c.build([g.SEATED], st, [dict(Is=Is, rother=ro, k=k)], [p['pat'] for p in pats])
    v = b.solve()
    Rr = np.stack([c.reading(v, p) for p in c.SENSED], axis=1).reshape(1, len(st), 1, len(pats), 5)
    a = vr.accept(Rr)[0, :, 0]
    for s in range(len(st)):
        if st[s]['vcell'] < 2.7 and st[s]['cell'] == 'src':
            continue
        tot += 1
        if not a[s]:
            bad += 1
            print('rejected:', st[s]['name'], RS, VDD, k, Is, ro, np.round(Rr[0, s, 0, [vr.S1, vr.S2]], 3).tolist())
print(f'seated rejected in {bad} of {tot} tolerance cases (Rs +-1%, adapter 3.3 V +-1.5%, camera R +-1%, ESD Is 1e-16..1e-10, extra rail load none/10 k)')
