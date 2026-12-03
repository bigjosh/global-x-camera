import sys; sys.dont_write_bytecode = True
import numpy as np
sys.argv = ['x', 'results_0.35', 'B']
import verify_rules as vr
base = vr.accept(vr.R)[1:].any(axis=(1, 2))
rng = np.random.default_rng(1)
for d in (0.03, 0.05, 0.08):
    worst = 0
    for trial in range(6):
        Rn = vr.R + rng.uniform(-d, d, vr.R.shape).astype(np.float32)
        a = vr.accept(Rn)[1:].any(axis=(1, 2))
        worst = max(worst, (a & ~base).sum())
    print(f'+-{d} V uniform reading error: extra wrong placements accepted (worst of 6 trials): {worst}')
