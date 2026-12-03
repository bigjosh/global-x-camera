"""The proposed rule set written as plain thresholds, checked against every simulated instance.

Two stimulus steps (47 k from 3.3 V / to ground; 100 k-series ADC on each pin; adapter GND pin = reference):
  S1  all five sensed pins high-Z                      read TX, BOOT, BAT+
  S2  3V3 pin pulled DOWN, TX/RX/BOOT/BAT+ pulled UP   read 3V3, TX, RX, BOOT, BAT+

python3 verify_rules.py results_0.35 [A|B]
"""
import sys
sys.dont_write_bytecode = True
import json

import numpy as np

import geometry as g
import run as rr

BASE = sys.argv[1] if len(sys.argv) > 1 else 'results_0.35'
POLICY = sys.argv[2] if len(sys.argv) > 2 else 'B'
D = np.load(BASE + '.npz')
M = json.load(open(BASE + '.json'))
R = D['R']
pats = M['patterns']
keys = [tuple(tuple(n) for n in k) for k in M['keys']]
states = M['states']
S1, S2 = pats.index('all Z'), pats.index('3V3 L, rest H')
V3, TX, RX, BT, BA = range(5)


import os
BAND = dict(V3=(0.12, 0.20), TX=(0.57, 0.90), BT=(0.42, 0.52)) if os.environ.get('NARROW') else \
    dict(V3=(0.08, 0.25), TX=(0.45, 1.05), BT=(0.36, 0.58))      # widened for ESD-diode spread


def inside(x, lo, hi):
    return (x >= lo) & (x <= hi)


def accept(r):
    """r: [..., P, 5] readings.  Returns (accepted, regime) boolean arrays."""
    a, b = r[..., S1, :], r[..., S2, :]
    off = inside(a[..., TX], -1, 0.03) & inside(a[..., BT], -1, 0.03)
    on = inside(a[..., TX], 3.14, 3.40) & inside(a[..., BT], 3.14, 3.40)
    # BAT+: cell present (low-impedance source) or open / tripped pack
    if POLICY == 'B':
        cell = (a[..., BA] >= 2.56) & (np.abs(b[..., BA] - a[..., BA]) <= 0.10)
    else:
        cell = (np.abs(b[..., BA] - a[..., BA]) <= 0.10) & ~(a[..., BA] <= 0.03) | ((a[..., BA] <= 0.03) & (b[..., BA] <= 0.03))
    opened = (a[..., BA] <= 0.03) & inside(b[..., BA], 2.85, 3.36)
    ok_off = off & inside(b[..., V3], *BAND['V3']) & inside(b[..., TX], *BAND['TX']) & inside(b[..., RX], *BAND['TX']) \
        & inside(b[..., BT], *BAND['BT']) & (cell | opened)
    ok_on = on & inside(b[..., V3], 3.14, 3.40) & inside(b[..., TX], 3.14, 3.40) & inside(b[..., RX], 3.11, 3.38) \
        & inside(b[..., BT], 3.14, 3.40) & (a[..., BA] >= 2.66) & (b[..., BA] >= 2.66)
    return ok_off | ok_on


acc = accept(R)                                     # [K, S, C]
seated_ok = acc[0]
print(f'{BASE} policy {POLICY}: seated accepted in {seated_ok.sum()}/{seated_ok.size} (state, corner) instances')
for s in range(len(states)):
    if not seated_ok[s].all():
        print('   seated REJECTED in', states[s]['name'])
wrong = acc[1:]
print(f'wrong instances accepted: {wrong.sum()} of {wrong.size}; placements: {wrong.any(axis=(1, 2)).sum()}')
for k in np.nonzero(wrong.any(axis=(1, 2)))[0]:
    ss = [states[s]['name'] for s in range(len(states)) if wrong[k, s].any()]
    print(f'   {g.describe(rr.key_to_top(keys[k + 1]))}: {", ".join(ss)}')
# margin to the nearest band edge for the seated instances (robustness), S2 readings
