"""Mechanical facts independent of the electronics: where a single tip bridges a dot and the bare ground artwork,
and where the seated topology survives (all six pins on their own dots and nothing else)."""
import sys
sys.dont_write_bytecode = True
import math

import geometry as g

for tip in (0.35, 0.25, 0.15):
    bridge = {}
    seated_r = 0.0
    seated_box = []
    step = 0.025
    n = round(2.4 / step)
    for i in range(-n, n + 1):
        for j in range(-n, n + 1):
            dx, dy = i * step, j * step
            top = g.topology(dx, dy, 1, 0.0, tip_r=tip)
            off = math.hypot(dx, dy)
            for pin, (dot, ga) in zip(g.PINS, top):
                if dot and ga and dot != 'GND':
                    if dot not in bridge or off < bridge[dot][0]:
                        bridge[dot] = (off, dx, dy, pin)
            if top == g.SEATED:
                seated_box.append(off)
    # largest radius r such that every offset within r is still exactly seated
    bad = sorted(math.hypot(i * step, j * step) for i in range(-n, n + 1) for j in range(-n, n + 1)
                 if g.topology(i * step, j * step, 1, 0.0, tip_r=tip) != g.SEATED)
    print(f'tip radius {tip} mm: seated topology holds for every offset below {bad[0]:.3f} mm (grid {step} mm); '
          f'farthest offset still seated {max(seated_box):.2f} mm')
    for dot, (off, dx, dy, pin) in sorted(bridge.items(), key=lambda x: x[1][0]):
        print(f'   {dot:5} dot bridged to ground artwork by the adapter\'s {pin} tip from {off:.2f} mm off (dx {dx:+.2f}, dy {dy:+.2f})')
    rev = g.topology(0, 0, -1, 0.0, tip_r=tip)
    print('   turned half a turn, centred:', g.describe(rev))
