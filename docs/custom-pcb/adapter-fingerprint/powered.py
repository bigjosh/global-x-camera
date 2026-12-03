"""What happens if the adapter powers a placement: the study's power paths switched on at once (worst case).

  3V3 pin : 3.3 V through a current-limited switch, 0.673 A (TPS2553 RILIM 43.2 k upper figure, from the study);
            modelled able to sink (worst case for the camera; whether the real switch blocks reverse current is not
            checked here)
  BAT+ pin: charger, 4.2 V CV, 0.11 A CC (MCP73831 RPROG 10 k upper figure, from the study), cannot sink
  RX pin  : the adapter's UART TXD idling high, 3.3 V through 1 k
  TX pin  : the adapter's UART RXD input behind 1 k, MCU clamp diodes
  BOOT pin: held low through 470 ohm
"""
import numpy as np

import circuit as c

I3_LIM, ICHG_LIM = 0.673, 0.11


def _adder(lim3, limc):
    def add(b, pi):
        IX, REF = c.IX, c.REF
        vdd = IX['VDDA']
        g3, a3 = IX['G_3V3'], c.ADAPTER_PIN_NODE['3V3']
        b.src(g3, REF, 3.3, (~lim3) / 0.05)
        b.inj(g3, lim3 * I3_LIM)
        b.r(g3, REF, lim3 * 1e-6)
        b.r(g3, a3, 1 / 0.05)
        gc, ab = IX['G_BAT+'], c.ADAPTER_PIN_NODE['BAT+']
        b.src(gc, REF, 4.2, (~limc) / 0.1)
        b.inj(gc, limc * ICHG_LIM)
        b.r(gc, REF, limc * 1e-6)
        b.diode(gc, ab, 1e-9)
        gr, ar = IX['G_RX'], c.ADAPTER_PIN_NODE['RX']
        b.src(gr, REF, 3.3, 1 / 30.0)
        b.r(gr, ar, 1 / 1e3)
        gt, at = IX['G_TX'], c.ADAPTER_PIN_NODE['TX']
        b.r(at, gt, 1 / 1e3)
        b.diode(gt, vdd, c.IS_MCU)
        b.diode(REF, gt, c.IS_MCU)
        b.r(c.ADAPTER_PIN_NODE['BOOT'], REF, 1 / 470.0)
    return add


def evaluate(tops, states, corner=None):
    corner = corner or dict(Is=1e-13, rother=np.inf, k=1.0)
    n = len(tops) * len(states)
    lim3 = np.zeros(n, bool)
    limc = np.zeros(n, bool)
    for _ in range(6):
        b, (ti, si, ci, pi) = c.build(tops, states, [corner], [None], powered=_adder(lim3, limc))
        v = b.solve(maxit=600)
        IX = c.IX
        I3 = np.where(lim3, I3_LIM - v[:, IX['G_3V3']] * 1e-6, (3.3 - v[:, IX['G_3V3']]) / 0.05)
        d = b.diode_currents()
        Ichg = d[-3]                                   # charger diode (added after the build's own diodes)
        new3 = lim3 | (I3 > I3_LIM)
        newc = limc | (Ichg > ICHG_LIM)
        # a limited source whose node overshoots its set voltage is not in limit after all
        new3 &= ~(lim3 & (v[:, IX['G_3V3']] > 3.3))
        newc &= ~(limc & (v[:, IX['G_BAT+']] > 4.2))
        if (new3 == lim3).all() and (newc == limc).all():
            break
        lim3, limc = new3, newc
    r = dict(
        rail=v[:, IX['R33']] - v[:, IX['CG']],
        I3=I3, lim3=lim3, Ichg=Ichg, limc=limc,
        I_F201=(v[:, IX['VCELL']] - v[:, IX['CBAT']]) / c.F201,          # + = out of the cell
        I_TX=(v[:, IX['TXC']] - v[:, IX['TXM']]) / c.R202, I_RX=(v[:, IX['RXC']] - v[:, IX['RXM']]) / c.R203,
        I_BOOT=(v[:, IX['BTC']] - v[:, IX['BTM']]) / c.R205,
        I_esd=np.stack(d[2:8], axis=1).max(axis=1),
        I_mcu=np.stack(d[-2:], axis=1).max(axis=1),
        V_cg=v[:, IX['CG']], unconv=b.unconverged)
    return r, (ti, si)


def verdict(r, i):
    """Harm list for instance i."""
    h = []
    if r['rail'][i] > 3.6:
        h.append(f'camera 3V3 rail at {r["rail"][i]:.2f} V (> 3.6 V abs max)')
    if r['rail'][i] < -0.3:
        h.append(f'camera 3V3 rail reversed ({r["rail"][i]:.2f} V)')
    for k, nm in (('I_TX', 'TX'), ('I_RX', 'RX'), ('I_BOOT', 'BOOT')):
        if abs(r[k][i]) > 5e-3:
            h.append(f'{abs(r[k][i]) * 1e3:.1f} mA through the {nm} series resistor into the module pin')
    if r['I_esd'][i] > 2e-3:
        h.append(f'{r["I_esd"][i] * 1e3:.1f} mA in a module ESD diode')
    if abs(r['I_F201'][i]) > 0.35:
        h.append(f'{abs(r["I_F201"][i]):.2f} A through F201 (above 0.35 A hold: fuse trips)')
    elif -r['I_F201'][i] > r['Ichg'][i] + 0.02:
        h.append(f'cell charged at {-r["I_F201"][i] * 1e3:.0f} mA from a non-charger path')
    elif r['I_F201'][i] > 0.05:
        h.append(f'cell discharged at {r["I_F201"][i] * 1e3:.0f} mA into the adapter')
    if r['lim3'][i]:
        h.append('adapter 3V3 output shorted (in current limit)')
    if r['I3'][i] < -0.1:      # two 3.3 V sources in parallel through 0.1 ohm contacts: tens of mA are an artefact
        h.append(f'{-r["I3"][i] * 1e3:.0f} mA pushed back into the adapter 3V3 output')
    if r['I_mcu'][i] > 1e-3:
        h.append(f'{r["I_mcu"][i] * 1e3:.1f} mA into the adapter MCU clamp on its RXD')
    return h
