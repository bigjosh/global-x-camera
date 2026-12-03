"""Find the minimal rule set that accepts the seated adapter in every camera state and rejects every other placement.

python3 analyze.py results_0.35
"""
import sys
sys.dont_write_bytecode = True
import json

import numpy as np

import circuit as c
import geometry as g
import powered as pw
import run as rr

BASE = sys.argv[1] if len(sys.argv) > 1 else 'results_0.35'
D = np.load(BASE + '.npz')
M = json.load(open(BASE + '.json'))
R = D['R']                                   # [K, S, C, P, 5]
K, S, C, P, _ = R.shape
keys = [tuple(tuple(n) for n in k) for k in M['keys']]
states, pats = M['states'], M['patterns']
info = M['info']
assert keys[0] == tuple((nm,) for nm in g.PINS)
NM = P * 5
MEAS = [(p, q) for p in range(P) for q in range(5)]
mname = lambda m: f'[{pats[MEAS[m][0]]}] read {c.SENSED[MEAS[m][1]]}'
desc = lambda k: g.describe(rr.key_to_top(keys[k]))
resid = D['resid'] if 'resid' in D.files else None
if resid is not None:
    print(f'{BASE}: Newton step at exit > 1e-4 V in {(resid > 1e-4).sum()} of {resid.size} instances; > 1e-3 V in {(resid > 1e-3).sum()}')


def margin(v):
    return 0.03 + 0.03 * np.abs(v)            # ADC + reference + resistor tolerance, est.


sidx = {s['name']: i for i, s in enumerate(states)}


def families(min_cell):
    off_cell = [i for i, s in enumerate(states) if s['family'] == 'OFF-cell' and s['vcell'] >= min_cell - 1e-9]
    on = [i for i, s in enumerate(states) if s['family'] == 'ON']
    on_v = sorted({states[i]['vcell'] for i in on})
    fam = {}
    for a, b in zip(off_cell, off_cell[1:]):
        fam[f'OFF, cell {states[a]["vcell"]:.1f}-{states[b]["vcell"]:.1f} V'] = [a, b]
    fam['OFF, cell open'] = [sidx['OFF cell open']]
    fam['OFF, pack OD-tripped'] = [i for i, s in enumerate(states) if s['name'].startswith('OFF pack')]
    for a, b in zip(on_v, on_v[1:]):
        fam[f'ON, cell {a:.1f}-{b:.1f} V'] = [i for i in on if a <= states[i]['vcell'] <= b]
    return fam


def analyse(min_cell, label):
    FAM = families(min_cell)
    FN = list(FAM)
    F = len(FN)
    lo = np.zeros((F, NM))
    hi = np.zeros((F, NM))
    for f, nm in enumerate(FN):
        x = R[0][FAM[nm]].reshape(-1, NM)
        lo[f], hi[f] = x.min(0), x.max(0)
    acc_lo, acc_hi = lo - margin(lo), hi + margin(hi)
    rej_lo, rej_hi = lo - 2 * margin(lo), hi + 2 * margin(hi)
    W = R[1:].reshape(K - 1, S, C, NM)
    cover = np.stack([(W < rej_lo[f]) | (W > rej_hi[f]) for f in range(F)], axis=3)   # [K-1,S,C,F,NM]
    any_rej = cover.any(axis=4)
    indist = ~any_rej.all(axis=3)
    print(f'\n===== {label}\nfamilies: {"; ".join(FN)}')
    print(f'{K - 1} wrong electrical placements x {S} states x {C} corners: instances no reading in the library can reject: '
          f'{indist.sum()} (placements: {indist.any(axis=(1, 2)).sum()})')

    def greedy(groups):
        need = any_rej.copy()
        chosen = []
        covsets = [cover[..., g_].any(axis=4) for g_ in groups]
        while need.any():
            gains = [(need & cs).sum() for cs in covsets]
            best = int(np.argmax(gains))
            if gains[best] == 0:
                break
            chosen.append(best)
            need &= ~covsets[best]
        return chosen, int(need.sum())

    pat_groups = [[p * 5 + q for q in range(5)] for p in range(P)]
    chosen_p, left = greedy(pat_groups)
    print('minimal stimulus patterns (greedy):', [pats[i] for i in chosen_p], '; left uncovered:', left)
    meas_in = [m for p in chosen_p for m in pat_groups[p]]
    cm, left_m = greedy([[m] for m in meas_in])
    cm = [meas_in[i] for i in cm]
    print(f'readings needed within them ({len(cm)}):', [mname(m) for m in cm], '; left:', left_m)
    ca, left_a = greedy([[m] for m in range(NM)])
    print(f'fewest single readings over the whole library ({len(ca)}):', [mname(m) for m in ca], '; left:', left_a)
    print('bands (accept, V) for the readings within the chosen patterns:')
    for m in sorted(meas_in):
        bands = '; '.join(f'{FN[f]}: {acc_lo[f, m]:+.2f}..{acc_hi[f, m]:+.2f}' for f in range(F))
        print(f'  {"*" if m in cm else " "} {mname(m)}\n        {bands}')
    acc = ~cover[..., np.array(cm)].any(axis=4).all(axis=3)            # [K-1,S,C]
    print(f'wrong instances accepted with the chosen readings: {acc.sum()} (equal to the library limit: {(acc == indist).all()})')
    ut = sorted({k + 1 for k in np.nonzero(acc.any(axis=(1, 2)))[0]})
    if ut:
        T = [rr.key_to_top(keys[k]) for k in ut]
        res, (ti, si) = pw.evaluate(T, states)
        # the same placements with the adapter unpowered (all pins high-Z): harm that exists before any power
        b, (t2, s2, _, _) = c.build(T, states, [dict(Is=1e-13, rother=np.inf, k=1.0)], [{}])
        v = b.solve()
        f_off = (v[:, c.IX['VCELL']] - v[:, c.IX['CBAT']]) / c.F201
        print('accepted wrong placements, the camera states in which they pass, how they arise, and the effect of powering:')
        for n_, k in enumerate(ut):
            inf = info[k]
            print(f'  {desc(k)}   [{inf["geo"]} grid positions, {inf["lift"]} lift-off variants; nearest offset '
                  f'{inf["min_off"] if inf["min_off"] is None else round(inf["min_off"], 2)} mm; e.g. {inf["examples"][0]}]')
            for s in range(S):
                if acc[k - 1, s].any():
                    i = n_ * S + s
                    pre = f'   (before power: {abs(f_off[i]):.2f} A in F201)' if abs(f_off[i]) > 0.05 else ''
                    print(f'      {states[s]["name"]:48} -> {"; ".join(pw.verdict(res, i)) or "no harm found"}{pre}')
    return cm, FAM, acc_lo, acc_hi


cmA, *_ = analyse(0.0, 'A: as asked - every cell state accepted, 0 V and 1.5 V low-impedance cells included')
cmB, *_ = analyse(2.7, 'B: a protected pack never shows a low-impedance source below its 2.8 V over-discharge cut-off, so BAT+ hard-low is rejected')

# ---- fingerprints of the named placements, for the two patterns the rule sets use
named = {'seated': (0, 0, 1), 'one pitch left': (-2.2, 0, 1), 'one pitch right': (2.2, 0, 1), 'one row up': (0, -2.2, 1),
         'one row down': (0, 2.2, 1), 'turned half a turn': (0, 0, -1)}
show_p = [pats.index('all Z'), pats.index('3V3 L, rest H')]
show_s = [sidx['OFF cell 0.0 V'], sidx['OFF cell 3.7 V'], sidx['OFF cell open'], sidx['ON cell 3.7 V, RX floating']]
print('\nFINGERPRINTS (V; readings at 3V3, TX, RX, BOOT, BAT+; tolerance corner 0):')
kidx = {k: i for i, k in enumerate(keys)}
for nm, (dx, dy, fl) in named.items():
    top = g.topology(dx, dy, fl, tip_r=M['tip'])
    k = kidx[rr.elec_key(top)]
    print(f'  {nm:18} {g.describe(top)}')
    for s in show_s:
        print(f'     {states[s]["name"][:26]:26} ' + ' | '.join(f'{pats[p]}: ' + ' '.join(f'{x:4.2f}' for x in R[k, s, 0, p]) for p in show_p))

# ---- maximum stimulus currents anywhere
print('\nMAXIMA over every placement, state, corner and pattern (sense mode, power paths off):')
off = [i for i in range(S) if not states[i]['on']]
Is_ = D['Isensed']
for q, pin in enumerate(c.SENSED):
    x = Is_[..., q]
    i = np.unravel_index(np.argmax(x), x.shape)
    print(f'  current through the adapter {pin:4} pin: {x[i] * 1e6:6.1f} uA  ({desc(i[0])} / {states[i[1]]["name"]} / {pats[i[3]]})')
x = D['Ignd']
i = np.unravel_index(np.argmax(x), x.shape)
print(f'  current through the adapter GND pin (sum of the five): {x[i] * 1e6:6.1f} uA  ({desc(i[0])} / {states[i[1]]["name"]} / {pats[i[3]]})')
x = D['I_res'][:, off]
i = np.unravel_index(np.argmax(x), x.shape)
print(f'  through R202/R203/R205 into a module pin, camera OFF: {x[i] * 1e6:.1f} uA ({["R202", "R203", "R205"][i[4]]}, {desc(i[0])} / {states[off[i[1]]]["name"]} / {pats[i[3]]})')
x = D['I_esd'][:, off]
print(f'  in any module ESD diode, camera OFF: {x.max() * 1e6:.1f} uA')
x = D['I_res'][:, [i for i in range(S) if states[i]['on']]]
print(f'  through R202/R203/R205 with the camera ON (includes the module driving TX into a tip short): {x.max() * 1e3:.2f} mA')
print(f'  into an adapter MCU clamp diode: {D["I_clamp"].max() * 1e6:.1f} uA')
print(f'  adapter pin voltage range: {D["Vmin"].min():.2f} .. {D["Vmax"].max():.2f} V (relative to adapter ground)')
print(f'  camera 3V3 rail raised by stimuli with the camera OFF: max {D["Vrail"][:, off].max():.3f} V')
