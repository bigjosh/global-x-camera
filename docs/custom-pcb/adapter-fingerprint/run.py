"""Solve every (placement, camera state, tolerance corner, stimulus pattern) and save the fingerprints.

python3 run.py [tip_radius_mm]   -> results_<r>.npz + placements_<r>.json
"""
import sys
sys.dont_write_bytecode = True
import json
import time
from multiprocessing import Pool

import numpy as np

import circuit as c
import geometry as g

TIP = float(sys.argv[1]) if __name__ == '__main__' and len(sys.argv) > 1 else g.TIP_R
OUT = f'results_{TIP:.2f}'


def patterns():
    P = [dict(name='all Z', pat={})]
    for p in c.SENSED:
        P.append(dict(name=f'{p} H', pat={p: 'H'}))
    for p in c.SENSED:
        P.append(dict(name=f'{p} L', pat={p: 'L'}))
    for p in c.SENSED:
        P.append(dict(name=f'{p} H, rest L', pat={q: ('H' if q == p else 'L') for q in c.SENSED}))
    for p in c.SENSED:
        P.append(dict(name=f'{p} L, rest H', pat={q: ('L' if q == p else 'H') for q in c.SENSED}))
    P.append(dict(name='all H', pat={q: 'H' for q in c.SENSED}))
    P.append(dict(name='all L', pat={q: 'L' for q in c.SENSED}))
    return P


def elec_key(top):
    out = []
    for dot, gart in top:
        nets = set()
        if dot:
            nets.add(dot)
        if gart:
            nets.add('GND')
        out.append(tuple(sorted(nets)))
    return tuple(out)


def key_to_top(key):
    """A representative geometric topology for an electrical key (GND art stands for any ground contact)."""
    top = []
    for nets in key:
        dots = [n for n in nets if n != 'GND']
        if dots:
            top.append((dots[0], 'GND' in nets))
        elif 'GND' in nets:
            top.append(('GND', False))
        else:
            top.append((None, False))
    return tuple(top)


def placements():
    """{electrical key: info}: geometric positions that produce it, and lift-off variants."""
    info = {}

    def add(key, kind, rec):
        d = info.setdefault(key, dict(geo=0, lift=0, examples=[], min_off=None, geo_list=[]))
        d[kind] += 1
        if kind == 'geo':
            off = float(np.hypot(rec[0], rec[1]))
            if d['min_off'] is None or off < d['min_off'] - 1e-9 or (abs(off - d['min_off']) < 1e-9):
                d['min_off'] = off if d['min_off'] is None else min(off, d['min_off'])
            d['geo_list'].append(rec)
        if len(d['examples']) < 4:
            d['examples'].append((kind, rec))

    geo = {}
    for rots, step in (((0.0,), 0.05), ((-10.0, -5.0, 5.0, 10.0), 0.1)):
        n = round(2.4 / step)
        for flip in (1, -1):
            for rot in rots:
                for i in range(-n, n + 1):
                    for j in range(-n, n + 1):
                        dx, dy = round(i * step, 3), round(j * step, 3)
                        top = g.topology(dx, dy, flip, rot, tip_r=TIP)
                        geo.setdefault(top, []).append((dx, dy, flip, rot))
                        add(elec_key(top), 'geo', (dx, dy, flip, rot))
    for top in list(geo):
        idx = [k for k, (d, ga) in enumerate(top) if d or ga]
        for m in range(1, 1 << len(idx)):
            tt = list(top)
            lifted = []
            for b, k in enumerate(idx):
                if m >> b & 1:
                    tt[k] = (None, False)
                    lifted.append(g.PINS[k])
            add(elec_key(tuple(tt)), 'lift', (g.describe(top), lifted))
    return info


def work(args):
    keys, states, corns, pats = args
    tops = [key_to_top(k) for k in keys]
    b, (ti, si, ci, pi) = c.build(tops, states, corns, [p['pat'] for p in pats])
    v = b.solve()
    R = np.stack([c.reading(v, p) for p in c.SENSED], axis=1).astype(np.float32)
    # current from the adapter into each sensed pin, through its stimulus, ADC and leakage branches
    Ipin = []
    for p in c.SENSED:
        a, gk, sk = c.ADAPTER_PIN_NODE[p], c.IX[f'G_{p}'], c.IX[f'S_{p}']
        Ipin.append((v[:, gk] - v[:, a]) / c.RS + (v[:, sk] - v[:, a]) / c.R_ADC_SERIES - v[:, a] / c.R_LEAK)
    Ipin = np.stack(Ipin, axis=1)
    Ignd = -Ipin.sum(axis=1)
    Imax_pin = np.maximum(np.abs(Ipin).max(axis=1), np.abs(Ignd))
    I_res = np.stack([np.abs(v[:, c.IX['TXC']] - v[:, c.IX['TXM']]) / c.R202,
                      np.abs(v[:, c.IX['RXC']] - v[:, c.IX['RXM']]) / c.R203,
                      np.abs(v[:, c.IX['BTC']] - v[:, c.IX['BTM']]) / c.R205], axis=1)
    dcur = b.diode_currents()
    I_esd = np.stack(dcur[2:8], axis=1).max(axis=1)
    I_clamp = np.stack(dcur[8:], axis=1).max(axis=1)
    pin_nodes = [c.ADAPTER_PIN_NODE[p] for p in c.SENSED]
    Vpin = v[:, pin_nodes]
    # stimulus-induced rise of the camera rail above its own ground
    Vrail = v[:, c.IX['R33']] - v[:, c.IX['CG']]
    shape = (len(keys), len(states), len(corns), len(pats))
    return dict(R=R.reshape(shape + (5,)), Imax_pin=Imax_pin.reshape(shape).astype(np.float32),
                Isensed=np.abs(Ipin).reshape(shape + (5,)).astype(np.float32), Ignd=np.abs(Ignd).reshape(shape).astype(np.float32),
                I_res=I_res.reshape(shape + (3,)).astype(np.float32), I_esd=I_esd.reshape(shape).astype(np.float32),
                I_clamp=I_clamp.reshape(shape).astype(np.float32), Vmin=Vpin.min(axis=1).reshape(shape).astype(np.float32),
                Vmax=Vpin.max(axis=1).reshape(shape).astype(np.float32), Vrail=Vrail.reshape(shape).astype(np.float32),
                resid=b.last.reshape(shape).astype(np.float32), unconv=b.unconverged)


def main():
    t0 = time.time()
    info = placements()
    keys = sorted(info, key=lambda k: (-info[k]['geo'], str(k)))
    seated = elec_key(g.SEATED)
    keys.remove(seated)
    keys.insert(0, seated)
    states, corns, pats = c.camera_states(), [x for x in c.corners() if x['k'] == 0.99], patterns()
    for x in corns:
        x['k'] = 1.0
    print(f'tip radius {TIP} mm: {len(keys)} electrically distinct placements '
          f'({sum(1 for k in keys if info[k]["geo"])} reached geometrically), {len(states)} states, {len(corns)} corners, '
          f'{len(pats)} patterns', flush=True)
    chunk = 6
    jobs = [(keys[i:i + chunk], states, corns, pats) for i in range(0, len(keys), chunk)]
    with Pool(4) as pool:
        res = pool.map(work, jobs)
    out = {k: np.concatenate([r[k] for r in res]) for k in res[0] if k != 'unconv'}
    unconv = sum(r['unconv'] for r in res)
    np.savez_compressed(OUT + '.npz', **out)
    meta = dict(tip=TIP, keys=[list(map(list, k)) for k in keys], states=states, corners=corns,
                patterns=[p['name'] for p in pats], pattern_defs=[p['pat'] for p in pats],
                info=[dict(geo=info[k]['geo'], lift=info[k]['lift'], min_off=info[k]['min_off'],
                           examples=info[k]['examples'], geo_list=info[k]['geo_list']) for k in keys],
                unconverged=int(unconv))
    json.dump(meta, open(OUT + '.json', 'w'), default=float)
    print(f'done in {time.time() - t0:.0f} s; unconverged instances: {unconv}')


if __name__ == '__main__':
    main()
