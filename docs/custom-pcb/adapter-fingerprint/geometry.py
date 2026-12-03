"""Where each adapter pin lands on the camera's back: dot, bare ground outline (pocket frame or magnet collar), or nothing.

Geometry is taken from the repository's tools/build_contacts_footprint.py (imported read-only; main() is never called,
so the footprint library file is not rewritten).
"""
import math
import sys
from pathlib import Path

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / 'tools'))
import build_contacts_footprint as fp  # noqa: E402

PINS = ['GND', '3V3', 'TX', 'RX', 'BOOT', 'BAT+']           # adapter pins, named by the dot they meet when seated
CENTRE = {nm: fp.pad_centres()[n] for n, nm, *_ in fp.PADS}   # camera dots, footprint coords (back view, y down)
DOT_R = fp.PAD_GOLD / 2                                     # 0.70 mm gold radius
TIP_R = 0.35                                                # assumed contact-tip radius (0.7 mm head), conservative
_xs = [c[0] for c in CENTRE.values()]
_ys = [c[1] for c in CENTRE.values()]
FRAME_BOX = (min(_xs), min(_ys), max(_xs), max(_ys))        # corner-dot centres; the frame's centre line is FRAME_R outside
FRAME_R, FRAME_HALF = fp.FRAME_R, fp.FRAME_LINE / 2
COLLAR = (fp.MAGNET_X, 0.0, fp.COLLAR_IN, fp.COLLAR_OUT)


def frame_sdf(x, y):
    """Signed distance from (x, y) to the centre line of the pocket outline (rounded rectangle), + outside."""
    x0, y0, x1, y1 = FRAME_BOX
    dx, dy = max(x0 - x, x - x1), max(y0 - y, y - y1)
    return math.hypot(max(dx, 0), max(dy, 0)) + min(max(dx, dy), 0) - FRAME_R


def lands(x, y, tip_r=TIP_R):
    """(dot name or None, touches bare ground artwork) for a tip centred at (x, y)."""
    dot = None
    for nm, (cx, cy) in CENTRE.items():
        if math.hypot(x - cx, y - cy) <= DOT_R + tip_r:
            dot = nm
    gnd = abs(frame_sdf(x, y)) <= FRAME_HALF + tip_r
    mx, my, rin, rout = COLLAR
    d = math.hypot(x - mx, y - my)
    gnd = gnd or (rin - tip_r <= d <= rout + tip_r)
    return dot, gnd


def pin_positions(dx=0.0, dy=0.0, flip=1, rot_deg=0.0):
    """Adapter pin centres in camera coordinates. flip=-1 is the adapter turned half a turn (magnets repel)."""
    a = math.radians(rot_deg)
    out = {}
    for nm in PINS:
        x, y = CENTRE[nm]
        x, y = flip * x, flip * y
        out[nm] = (x * math.cos(a) - y * math.sin(a) + dx, x * math.sin(a) + y * math.cos(a) + dy)
    return out


def topology(dx=0.0, dy=0.0, flip=1, rot_deg=0.0, tip_r=TIP_R):
    """Tuple over PINS of (dot, gnd_art) pairs."""
    pos = pin_positions(dx, dy, flip, rot_deg)
    return tuple(lands(*pos[nm], tip_r=tip_r) for nm in PINS)


SEATED = topology()


def describe(top):
    parts = []
    for nm, (dot, g) in zip(PINS, top):
        if dot is None and not g:
            parts.append(f'{nm}>-')
        else:
            parts.append(f'{nm}>' + (dot or '') + ('+gnd' if g and dot else ('gndart' if g else '')))
    return ' '.join(parts)


def self_check():
    # the pocket outline polygon from the repository's own artwork(): every outer-ring point is +half, inner -half
    art, _ = fp.artwork()
    outer, holes = art['pocket']
    eo = max(abs(frame_sdf(x, y) - FRAME_HALF) for x, y in outer)
    ei = max(abs(frame_sdf(x, y) + FRAME_HALF) for x, y in holes[0])
    assert eo < 1e-3 and ei < 1e-3, (eo, ei)
    assert SEATED == tuple((nm, False) for nm in PINS), SEATED
    # agree with misfit(): every pin landing on a dot there is found here too
    cases = {'one pitch left': (-fp.PITCH, 0, 1), 'one pitch right': (fp.PITCH, 0, 1), 'one row up': (0, -fp.PITCH, 1),
             'one row down': (0, fp.PITCH, 1), 'turned half a turn': (0, 0, -1)}
    mf = fp.misfit()
    for case, (dx, dy, s) in cases.items():
        top = dict(zip(PINS, topology(dx, dy, s)))
        for pin, (pad, _) in mf[case].items():
            if pad:
                assert top[pin][0] == pad, (case, pin, pad, top[pin])
    return eo, ei


if __name__ == '__main__':
    print('self check (max sdf error outer, inner):', self_check())
    print('seated:', describe(SEATED))
    for case, (dx, dy, s) in {'one pitch left': (-2.2, 0, 1), 'one pitch right': (2.2, 0, 1), 'one row up': (0, -2.2, 1),
                              'one row down': (0, 2.2, 1), 'turned half a turn': (0, 0, -1)}.items():
        print(f'{case:20}', describe(topology(dx, dy, s)))
