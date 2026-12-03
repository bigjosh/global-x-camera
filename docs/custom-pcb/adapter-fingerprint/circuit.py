"""Batched DC solver for the camera's six-contact network plus a high-impedance sensing adapter.

One fixed superset netlist; each instance switches elements on or off through its parameter arrays, so tens of
thousands of (placement, camera state, tolerance corner, stimulus pattern) cases solve together with numpy.

Reference node: the adapter's ground, hard-wired to its GND pin.
"""
import numpy as np

VT = 0.02585
NODES = ['A_3V3', 'A_TX', 'A_RX', 'A_BOOT', 'A_BAT',          # adapter pins (GND pin = reference)
         'CG', 'CBAT', 'VCELL', 'VX', 'VLATCH', 'R33', 'TXM', 'RXM', 'BTM', 'TXC', 'RXC', 'BTC',
         'VDDA'] + [f'G_{p}' for p in ('3V3', 'TX', 'RX', 'BOOT', 'BAT+')] + [f'S_{p}' for p in ('3V3', 'TX', 'RX', 'BOOT', 'BAT+')]
IX = {n: i for i, n in enumerate(NODES)}
NN = len(NODES)
REF = -1
ADAPTER_PIN_NODE = {'GND': REF, '3V3': IX['A_3V3'], 'TX': IX['A_TX'], 'RX': IX['A_RX'], 'BOOT': IX['A_BOOT'], 'BAT+': IX['A_BAT']}
SENSED = ['3V3', 'TX', 'RX', 'BOOT', 'BAT+']
CAMERA_DOT_NODE = {'GND': IX['CG'], '3V3': IX['R33'], 'TX': IX['TXC'], 'RX': IX['RXC'], 'BOOT': IX['BTC'], 'BAT+': IX['CBAT']}

# ---- camera values (repository circuit JSON) -------------------------------------------------------------------
R111, R202, R203, R205, R204 = 1e3, 1e3, 1e3, 510.0, 4.7e3
F201 = 1.0                     # MF-FSMF035X 0.20-1.40 ohm (Bourns sheet p.1); value irrelevant at uA
R_VLATCH_LOAD = 1 / (1 / 14.7e3 + 1 / 1.75e6)   # R113+R114 and R109+R110 to ground
R_CELL = 0.3                   # cell + pack FETs, est.
R_Q101_ON = 0.1
R_REG = 0.05                   # U101 output, est.
R_TX_DRV = 40.0                # GPIO37 driving high, est. (20 mA default drive)
R_WPU = 45e3                   # ESP32-P4 internal weak pull-up, typ. (datasheet v0.7 Table 5-4 p.90)
R_CONTACT = 0.1
GMIN = 1e-11

# ---- adapter values (proposal) ---------------------------------------------------------------------------------
RS = 47e3                      # stimulus resistor from an MCU GPIO (H = 3.3 V, L = 0 V, Z = open)
VDD_A = 3.3
R_ADC_SERIES, R_ADC_IN = 100e3, 10e6   # 100 k series into an ADC input of ~10 Mohm effective, est.
R_GPIO = 30.0                  # MCU output resistance, est.
IS_MCU = 1e-12                 # MCU pad clamp diodes, est.
R_LEAK = 10e6                  # residual leakage of the adapter's switched-off power paths, requirement


class Batch:
    """Parameter arrays for N instances."""

    def __init__(self, n):
        self.n = n
        self.G = np.zeros((n, NN, NN))
        self.I = np.zeros((n, NN))
        self.diodes = []           # (anode, cathode, Is array)
        idx = np.arange(NN)
        self.G[:, idx, idx] += GMIN

    def r(self, a, b, g):
        """Conductance g (array or scalar) between nodes a, b (REF allowed)."""
        g = np.broadcast_to(np.asarray(g, float), (self.n,))
        if a != REF:
            self.G[:, a, a] += g
        if b != REF:
            self.G[:, b, b] += g
        if a != REF and b != REF:
            self.G[:, a, b] -= g
            self.G[:, b, a] -= g

    def src(self, a, b, v, g):
        """Voltage source v (a above b) with series conductance g: Norton form."""
        self.r(a, b, g)
        cur = np.broadcast_to(np.asarray(v, float) * np.asarray(g, float), (self.n,))
        if a != REF:
            self.I[:, a] += cur
        if b != REF:
            self.I[:, b] -= cur

    def inj(self, a, cur):
        if a != REF:
            self.I[:, a] += cur

    def diode(self, a, c, Is):
        self.diodes.append((a, c, np.broadcast_to(np.asarray(Is, float), (self.n,)).copy()))

    def solve(self, tol=2e-6, maxit=300, vmax=0.85, step=0.5):
        G0, I0 = self.G, self.I
        v = np.clip(np.linalg.solve(G0, I0[..., None])[..., 0], -10.0, 10.0)
        act = np.arange(self.n)
        self.last = np.zeros(self.n)
        it = 0
        while act.size and it < maxit:
            it += 1
            G = G0[act].copy()
            I = I0[act].copy()
            va_all = v[act]
            for a, c, Is in self.diodes:
                va = va_all[:, a] if a != REF else 0.0
                vc = va_all[:, c] if c != REF else 0.0
                vd = va - vc
                vdc = np.minimum(vd, vmax)
                e = np.exp(vdc / VT)
                Isa = Is[act]
                gd = Isa * e / VT + 1e-15
                idd = Isa * (e - 1) + np.where(vd > vmax, gd * (vd - vmax), 0.0)
                ieq = idd - gd * vd
                if a != REF:
                    G[:, a, a] += gd
                    I[:, a] -= ieq
                if c != REF:
                    G[:, c, c] += gd
                    I[:, c] += ieq
                if a != REF and c != REF:
                    G[:, a, c] -= gd
                    G[:, c, a] -= gd
            vn = np.linalg.solve(G, I[..., None])[..., 0]
            d = vn - va_all
            m = np.abs(d).max(axis=1)
            s = np.minimum(1.0, step / np.maximum(m, 1e-30))
            v[act] = va_all + d * s[:, None]
            self.last[act] = m
            act = act[m >= tol]
        self.iterations, self.unconverged = it, act.size
        self.v = v
        return v

    def diode_currents(self):
        out = []
        for a, c, Is in self.diodes:
            va = self.v[:, a] if a != REF else 0.0
            vc = self.v[:, c] if c != REF else 0.0
            vd = va - vc
            vdc = np.minimum(vd, 0.85)
            e = np.exp(vdc / VT)
            out.append(Is * (e - 1) + np.where(vd > 0.85, Is * e / VT * (vd - 0.85), 0.0))
        return out


def reading(v, pin):
    """What the ADC reports for a sensed pin: its input node, clipped to the converter's 0..3.3 V range."""
    return np.clip(v[:, IX[f'S_{pin}']], 0.0, VDD_A)


def V(v, node):
    return np.zeros(v.shape[0]) if node == REF else v[:, node]


# camera states -----------------------------------------------------------------------------------------------
def camera_states():
    s = []
    for vc in (0.0, 1.5, 2.7, 3.0, 3.7, 4.2):
        s.append(dict(name=f'OFF cell {vc:.1f} V', on=False, cell='src', vcell=vc, rx_pu=False, family='OFF-cell'))
    s.append(dict(name='OFF cell open', on=False, cell='open', vcell=0.0, rx_pu=False, family='OFF-open'))
    s.append(dict(name='OFF pack OD-tripped (2.6 V behind charge diode)', on=False, cell='od', vcell=2.6, rx_pu=False, family='OFF-open'))
    for vc in (2.8, 3.7, 4.2):
        for pu in (False, True):
            s.append(dict(name=f'ON cell {vc:.1f} V, RX {"pull-up" if pu else "floating"}', on=True, cell='src', vcell=vc, rx_pu=pu, family='ON'))
    return s


# tolerance corners: ESD diode saturation current, extra load on the unpowered rail, resistor/regulator scale
def corners():
    c = []
    for Is in (1e-15, 1e-11):
        for rother in (np.inf, 20e3):
            for k in (0.99, 1.01):
                c.append(dict(Is=Is, rother=rother, k=k))
    return c


def contact_conductances(top):
    """top: tuple over geometry.PINS of (dot or None, gnd_art).  Returns [(adapter node, camera node)]."""
    from geometry import PINS
    links = []
    for pin, (dot, gart) in zip(PINS, top):
        a = ADAPTER_PIN_NODE[pin]
        nets = set()
        if dot:
            nets.add(CAMERA_DOT_NODE[dot])
        if gart:
            nets.add(IX['CG'])
        for cn in nets:
            links.append((a, cn))
    return links


def build(tops, states, corns, patterns, powered=None):
    """Cartesian product over the four lists, as one Batch. Returns (batch, index arrays).

    patterns: list of dicts {pin: 'H'|'L'|'Z'} for SENSED pins (sense mode), or None when `powered` is given.
    """
    T, S, C, P = len(tops), len(states), len(corns), len(patterns)
    n = T * S * C * P
    ti, si, ci, pi = np.unravel_index(np.arange(n), (T, S, C, P))
    b = Batch(n)
    # --- camera, per state and corner
    Is = np.array([corns[k]['Is'] for k in ci])
    rother = np.array([corns[k]['rother'] for k in ci])
    kk = np.array([corns[k]['k'] for k in ci])
    on = np.array([states[k]['on'] for k in si])
    cell = np.array([states[k]['cell'] for k in si])
    vcell = np.array([states[k]['vcell'] for k in si])
    rxpu = np.array([states[k]['rx_pu'] for k in si])
    cg, r33 = IX['CG'], IX['R33']
    b.r(r33, cg, 1 / (R111 * kk))
    b.r(r33, cg, np.where(np.isinf(rother), 0.0, 1 / np.where(np.isinf(rother), 1.0, rother)) * (~on))
    b.r(IX['TXM'], IX['TXC'], 1 / (R202 * kk))
    b.r(IX['RXM'], IX['RXC'], 1 / (R203 * kk))
    b.r(IX['BTM'], IX['BTC'], 1 / (R205 * kk))
    b.r(IX['BTM'], r33, 1 / (R204 * kk))
    b.r(IX['VCELL'], IX['CBAT'], 1 / F201)
    b.r(IX['VLATCH'], cg, 1 / R_VLATCH_LOAD)
    b.r(IX['VCELL'], IX['VLATCH'], on / R_Q101_ON)
    b.diode(IX['VLATCH'], IX['VCELL'], 1e-12)                       # Q101 body diode
    b.r(IX['VCELL'], IX['VX'], (cell == 'src') * 1e3)               # cell present
    b.diode(IX['VCELL'], IX['VX'], (cell == 'od') * 1e-12)           # tripped pack: charge-direction diode only
    b.src(IX['VX'], cg, vcell, (cell != 'open') / R_CELL)
    vreg = 3.3 * (2 - kk) * 1.0                                      # 3.267 / 3.333 V
    b.src(r33, cg, vreg, on / R_REG)
    b.r(IX['TXM'], r33, on / R_TX_DRV)                               # UART TX idling high
    b.r(IX['RXM'], r33, (on & rxpu) / R_WPU)
    b.r(IX['BTM'], r33, on / R_WPU)                                  # GPIO35 WPU at reset
    for m in ('TXM', 'RXM', 'BTM'):
        b.diode(IX[m], r33, Is)
        b.diode(cg, IX[m], Is)
    # --- contacts, per topology
    for t, top in enumerate(tops):
        sel = (ti == t)
        for a, cn in contact_conductances(top):
            b.r(a, cn, sel / R_CONTACT)
    # --- adapter
    vdd = IX['VDDA']
    b.src(vdd, REF, VDD_A, 100.0)
    for pin in SENSED:
        a, gk, sk = ADAPTER_PIN_NODE[pin], IX[f'G_{pin}'], IX[f'S_{pin}']
        b.r(a, REF, 1 / R_LEAK)
        b.r(a, sk, 1 / R_ADC_SERIES)
        b.r(sk, REF, 1 / R_ADC_IN)
        b.diode(sk, vdd, IS_MCU)
        b.diode(REF, sk, IS_MCU)
        if powered is None:                 # in powered mode the G nodes are the power paths' own nodes
            b.diode(gk, vdd, IS_MCU)
            b.diode(REF, gk, IS_MCU)
    if powered is None:
        for pin in SENSED:
            b.r(ADAPTER_PIN_NODE[pin], IX[f'G_{pin}'], 1 / RS)
        for k, pat in enumerate(patterns):
            sel = (pi == k)
            for pin in SENSED:
                gk = IX[f'G_{pin}']
                st = pat.get(pin, 'Z')
                if st == 'H':
                    b.r(gk, vdd, sel / R_GPIO)
                elif st == 'L':
                    b.r(gk, REF, sel / R_GPIO)
    else:
        powered(b, pi)
    return b, (ti, si, ci, pi)
