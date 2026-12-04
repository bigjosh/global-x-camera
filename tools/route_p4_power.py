#!/usr/bin/env python3
"""Supply copper of the ESP32-P4 beta board, laid by rule before the router runs, and ground stitching after it.

Run:  python3 tools/route_p4_power.py --in-place                 before tools/route_p4_b.py (tools/build_p4_all.py does)
      python3 tools/route_p4_power.py --loads --in-place         then: every supply net's loads joined at class width
      python3 tools/route_p4_power.py --stitch --in-place        after the router: ground stitching vias, wherever they block nothing
      python3 tools/route_p4_power.py --board X --out Y          on a copy

Why this script exists. The router (tools/route_p4_b.py) treats every net alike: class width, one via per layer
change, shortest way round whatever was routed before. That gave the cell's 1 A a 111 mm, 0.4 mm wide path through
single vias, the regulator 0.22 mm necks, and the module a 0.56 mm neck of 3.3 V pour (review of December 2). The
copper that carries current is therefore laid here first, by rule, and locked; the router keeps existing copper,
joins the light branches to it anywhere along its length, and routes the signals round it.

What is laid, in this order (front-view board coordinates in the log; every piece is checked against the exact
shapes of everything near it with the router's own clearance test, and a piece that does not clear stops the run):

 1. The regulator corner (U101 with L101, C104, C105, C106, C202 in the placer's template; TI's layout example,
    datasheets/power/TI_TPS63802_datasheet.pdf p.28). VIN: one 0.8 mm strap over both input capacitors' pads and
    onto pin 10. VOUT: the same from pin 6 over both output capacitors. L1 and L2: the pad's 0.25 mm between the
    pins, 0.5 mm from the pins' ends to the coil. Ground: a 0.5 mm strip up the middle channel under the IC from
    the input capacitors' ground pads through pins 8, 2 and 3 to the output capacitors' ground pads, so the front
    ground is one piece; a via to the plane beside each capacitor's ground pad. A group of vias beyond the VIN
    capacitors (where the cell trunk arrives) and beyond the VOUT capacitors (into the 3.3 V pour).
 2. The cell trunk. VCELL from J101 (cell +) to Q101's source: a group of vias beside each pad; where the module
    stands between them, In2 leads under its pad rows to groups of vias just inside, and a wide FRONT track under
    the module between those (on In2 it would cut the module's underside in two for every other net). VLATCH from
    Q101's drain to the VIN vias: one wide In2 track. Every layer change is a group of vias in parallel.
 3. The 3.3 V spine: one wide In2 track (SPINE_WIDTHS) from the VOUT vias to a group of vias beside module pads
    84 to 86. KiCad's pour flows over it (same net) and no other net's track or via can come inside it, so the
    module's supply no longer depends on what the router leaves of the pour. Where it runs is a matter of cost
    (steer): free along the board's edge, where nothing has to cross it, dear under the module and under parts
    with many pins. The regulator stands with its output toward the top edge for this (tools/place_p4.py).
    The module's 22 uF (MODULE_BULK) is joined to those vias by a wide front track down the outer side of the
    module's pad column, so that it is on the same copper as pads 84 to 86; it gets vias of its own into the
    pour and ground vias. tools/place_p4.py stands it in line below the vias for this.
 4. Branches of the spine (BRANCH_WIDTHS) to a via at the card socket's VDD pad and at each camera regulator's
    input; the card's two capacitors joined on the front, with their own vias, and an In2 track from the socket's
    via to theirs that keeps off the other card pads' ways out; ground vias beside them.
 5. Ground vias beside the cell - pad J102.
 6. CAM_2V8: regulator output to one capacitor, to the next, to the connector pad's escape, each leg a front track
    of its own at class width (0.3 mm where two pads leave no more), so the capacitors are on the path.

Then (--loads, a second run on the board the first one wrote): on every supply net that is not a plane, the pads
that are supply loads (an IC pin, a connector, a bulk capacitor: route_p4_b.light_ref says which are not) are
joined to each other and to the copper above by the router's own search, front and In2, at class width, and
locked: the connections of the net's shortest tree that lie between two loads (Router.load_tree). The router then has only the light branches of those nets left, which are 0.2 mm tracks and may end
anywhere; no load can come to hang on one of them. (Left to the router, a load's connection competes with the
signals for the same room and the board did not complete: December 2.)

After the router (--stitch): a row of ground vias along the antenna keep-out's edges on the ground side (at
STITCH_PITCH, then one in every gap that is still wider than STITCH_GAP, which is how the keep-out's corners and
the two sides of the feed get theirs), and a ground via wherever the board is further than STITCH_FAR from one
(grid STITCH_GRID). A via is placed only where
the router's via test passes against the routed board; rule areas that forbid vias (logo, contact row) are
honoured by that test. tools/check_p4_routing.py measures the result on the filled board and fails the build.

Exit 0 done, 2 a condition does not hold (nothing written).
"""
import argparse
import json
import math
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import route_p4_b as rb

ROOT = Path(__file__).resolve().parents[1]
P4 = ROOT / 'hardware/beta/p4'
BOARD = P4 / 'gxb.kicad_pcb'

# ---- figures chosen here ---------------------------------------------------------------------------------
GRID = 0.05
TRUNK_WIDTHS = (1.5, 1.2, 1.0)        # the cell's path, widest first; the build stops if 1.0 mm does not fit
SPINE_WIDTHS = (2.2, 2.1)             # 3.3 V to the module: the check asks for 2.0 mm
BRANCH_WIDTHS = (1.0, 0.9)            # 3.3 V to the card socket and the camera regulators: the check asks for 0.8 mm
PEN_OPEN, PEN_PART, PEN_MODULE = 12, 64, 96  # see steer(): what a millimetre of trunk or spine costs, by where it runs
EDGE_BAND = 2.4                       # the spine and its branches cost nothing extra within this of the board's edge
LANE_MOUTH = 1.5                      # see steer(), lanes
CARD_EXIT = 3.0                       # how far each card pad's way out on In2 is kept open while the card's 3.3 V link is laid,
CARD_EXIT_R = 0.25                    # and how wide to each side
VIA_PITCH = 0.9                       # vias of one group: 0.6 mm lands 0.3 mm apart, holes 0.6 mm apart
VIA_GAP = rb.PAD_VIA_GAP + 0.02       # a via's land from the pad it serves (the router's figure for hand soldering)
CELL_LEAD, CELL_LEAD_W = 0.75, 0.9    # at the cell pad: In2 leads this long and wide from the vias to where the trunk starts
STRAP_W = 0.6                         # In2 track that joins the vias of a group, and the track from a via to its pad
REGULATOR = 'U101'
REG_TEMPLATE = {                      # the placer's template (tools/place_p4.py, TEMPLATES) in U101's own frame
    ('U101', '10'): (0.75, -1.0), ('U101', '6'): (0.75, 1.0), ('U101', '9'): (0.75, -0.5), ('U101', '7'): (0.75, 0.5),
    ('U101', '8'): (0.55, 0.0), ('U101', '2'): (-0.9, -0.5), ('U101', '3'): (-0.9, 0.0),
    ('C104', '1'): (1.225, -2.57), ('C104', '2'): (-0.325, -2.57), ('C105', '1'): (1.225, -4.12), ('C105', '2'): (-0.325, -4.12),
    ('C106', '1'): (1.225, 2.57), ('C106', '2'): (-0.325, 2.57), ('C202', '1'): (1.225, 4.12), ('C202', '2'): (-0.325, 4.12),
    ('L101', '1'): (2.6, -0.725), ('L101', '2'): (2.6, 0.725),
}
CELL_PLUS, CELL_MINUS, LATCH_FET = 'J101', 'J102', 'Q101'
MODULE, MODULE_3V3 = 'U201', ('84', '85', '86')
MODULE_BULK = 'C201'                  # the module's 22 uF: joined on the front to the vias that end the spine (see module_bulk)
BULK_WIDTHS = (1.5, 1.2, 1.0, 0.8)    # that track, widest first
CAMERA_REGS = (('U301', '1'), ('U302', '1'), ('U303', '1'))      # TLV700 pin 1 is IN
CARD, CARD_VDD, CARD_CAPS = 'J401', '4', ('C403', 'C404')
CAM_2V8_CHAIN = (('U301', '5'), ('C307', '1'), ('C308', '1'), ('J301', '1'))
FREE_END_AHEAD, FREE_END_ROOM = 0.6, 0.5   # see supply_loads: no via's land within the second of the first stretch ahead of a fan-out track's end
STITCH_EDGE = 0.55                    # antenna row: via centre this far outside the keep-out's edge
STITCH_PITCH = 2.5                    # along the keep-out's edges
STITCH_GAP = 2.8                      # after the row is laid: a gap between neighbours wider than this gets the legal via nearest its
                                      # middle (round the keep-out's corners, and on each side of the feed, where the pitch finds none)
STITCH_ROW = rb.GROUND_EDGE           # a ground via or plated ground hole within this of the keep-out counts as part of the row
STITCH_OFFSETS = (STITCH_EDGE, 0.4, 0.7, 0.85, 1.0, 1.15)   # a gap's via: its centre this far outside the keep-out's edge, tried in this order
STITCH_APART = 0.9                    # two row vias are at least this far apart
FEED_SIDE = 1.0                       # no stitching via's centre nearer than this to the centre line of the antenna feed (the tracks
                                      # and pads of the radio-frequency nets): antenna.json, ground_vias, "centres 1.0 mm from the
                                      # track's centre line". The router's own clearance would let one stand 0.25 mm from the feed pad.
STITCH_GRID = 8.0                     # ground vias elsewhere: one within about this of any point where one fits
STITCH_REACH = 7.5                    # after the grid: no place where a via may stand is left further than this from a ground via
STITCH_FAR = 6.0                      # a grid via is added only where the nearest ground via is further than this


class Stop(Exception):
    """A condition this script depends on does not hold."""


def need(cond, msg):
    if not cond:
        raise Stop(msg)


T0 = time.time()


def log(*a):
    print(f'[{time.time() - T0:5.1f}s]', *a, flush=True)


class Lay:
    """The router's design, fields and search, used to lay copper piece by piece."""

    def __init__(self, path, min_cap):
        rb.QUIET = True
        self.d = d = rb.Design(path)
        lib = rb.compile_core()
        need(lib is not None, 'no C compiler: the search core of tools/route_p4_b.py cannot be built')
        self.r = rb.Router(d, GRID, lib, 3600, min_cap=min_cap)
        self.r.prepare()
        self.F = self.r.F
        self.FRONT = 0
        self.IN2 = d.lname.index('In2.Cu')
        need(self.IN2 in self.r.rl_of, 'In2.Cu is not a routing layer on this board')
        self.byname = {n.name: n for n in d.nets.values()}
        self.made = []                       # (route, tag)
        self.fp = {str(f.GetReference()): f for f in d.board.GetFootprints()}

    # -- lookups ---------------------------------------------------------------------------------------------
    def net(self, name):
        need(name in self.byname, f'net {name} is not on the board')
        return self.byname[name]

    def pad(self, ref, num):
        got = [p for p in self.d.pads if p.ref == ref and p.num == num and 0 in p.prims]
        need(got, f'{ref} pad {num} is not on the front of the board')
        return got[0]

    def b(self, x, y):
        return tuple(self.r.bxy(x, y))

    def box(self, pad):
        return rb.prim_bbox(pad.prims[0])

    def snap(self, x, y):
        return self.F.xy(self.F.ix(x), self.F.iy(y))

    # -- legality --------------------------------------------------------------------------------------------
    def track_ok(self, net, fl, pts, w):
        return self.F.exact_ok(fl, rb.sample(pts), w / 2, self.r.own(net), net.clr)

    def via_ok(self, net, x, y):
        F, d = self.F, self.d
        ij = F.on(x, y)
        if ij is None or not (2 <= ij[0] < F.nx - 2 and 2 <= ij[1] < F.ny - 2):
            return False
        ix, iy = ij
        if F.padd[iy, ix] <= net.via_d / 2 or F.hole[iy, ix] <= net.via_drill / 2 + d.hole2hole + rb.LATTICE_MARGIN:
            return False
        own = self.r.own(net)
        for fl in range(d.nfl):
            if float(F.eff(fl, ix, iy, own)) <= self.r.via_need(net):
                return False
            if not F.exact_ok(fl, np.array([[x, y]]), net.via_d / 2, own, net.clr):
                return False
        return True

    # -- laying ----------------------------------------------------------------------------------------------
    def lay(self, net, fl, pts, w, tag, must=True):
        pts = [(float(x), float(y)) for x, y in pts]
        if not self.track_ok(net, fl, pts, w):
            need(not must, f'{tag}: a {w} mm {net.name} track on {self.d.lname[fl]} through '
                           f'{[self.b(*p) for p in pts]} does not clear its surroundings')
            return None
        rt = rb.Route(net.code, 'pre')
        rt.segs = [(fl, pts, w)]
        rt.locked = True
        self.r.commit(rt)
        self.made.append((rt, tag))
        return rt

    def via(self, net, x, y, tag):
        rt = rb.Route(net.code, 'pre')
        rt.vias = [(x, y)]
        rt.locked = True
        self.r.commit(rt)
        self.made.append((rt, tag))
        return rt

    def beside(self, pad, side, w):
        """Places for vias along one side of a pad ('N' is toward -y): (via x, via y, where its track ends in the pad)."""
        x0, y0, x1, y1 = self.box(pad)
        r = self.d.nets[pad.net].via_d / 2
        length = (x1 - x0) if side in 'NS' else (y1 - y0)
        m = int(math.floor(length / VIA_PITCH + 1e-6)) + 1
        out = []
        for k in sorted(range(m), key=lambda k: abs(k - (m - 1) / 2)):
            o = (k - (m - 1) / 2) * VIA_PITCH
            inset = min(w / 2, length / 2 - 0.02)
            if side in 'NS':
                vx = (x0 + x1) / 2 + o
                vy = y0 - VIA_GAP - r if side == 'N' else y1 + VIA_GAP + r
                px, py = min(max(vx, x0 + inset), x1 - inset), (y0 + y1) / 2
            else:
                vy = (y0 + y1) / 2 + o
                vx = x0 - VIA_GAP - r if side == 'W' else x1 + VIA_GAP + r
                px, py = (x0 + x1) / 2, min(max(vy, y0 + inset), y1 - inset)
            # onto the lattice, away from the pad
            ix, iy = self.F.ix(vx), self.F.iy(vy)
            sx, sy = self.F.xy(ix, iy)
            if side == 'N' and sy > vy + 1e-6:
                iy -= 1
            if side == 'S' and sy < vy - 1e-6:
                iy += 1
            if side == 'W' and sx > vx + 1e-6:
                ix -= 1
            if side == 'E' and sx < vx - 1e-6:
                ix += 1
            sx, sy = self.F.xy(ix, iy)
            out.append((sx, sy, (px, py)))
        return out

    def group(self, net, pads, want, least, sides, tag, strap=None):
        """Up to `want` vias beside these pads (which are one piece of copper), nearest the preferred sides first,
        each joined to its pad on the front; with strap (a layer) the vias are also joined to each other there.
        Returns the via positions; stops the run if fewer than `least` can be placed (and, with strap, joined)."""
        got = []
        for side in sides:
            for pad in pads:
                x0, y0, x1, y1 = self.box(pad)
                w = max(0.25, min(STRAP_W, ((x1 - x0) if side in 'NS' else (y1 - y0)) - 0.1))
                for vx, vy, at in self.beside(pad, side, w):
                    if len(got) >= want:
                        break
                    if any(math.hypot(vx - g[0], vy - g[1]) < VIA_PITCH - 0.11 for g in got):
                        continue
                    if not self.via_ok(net, vx, vy) or not self.track_ok(net, self.FRONT, [(vx, vy), at], w):
                        continue
                    if strap is not None and got:
                        near = min(got, key=lambda g: math.hypot(vx - g[0], vy - g[1]))
                        if not self.track_ok(net, strap, [(vx, vy), near], STRAP_W):
                            continue
                        self.via(net, vx, vy, f'{tag}: via')
                        self.lay(net, strap, [(vx, vy), near], STRAP_W, f'{tag}: vias joined on {self.d.lname[strap]}')
                    else:
                        self.via(net, vx, vy, f'{tag}: via')
                    self.lay(net, self.FRONT, [(vx, vy), at], w, f'{tag}: via to {pad.name}')
                    got.append((vx, vy))
        need(len(got) >= least, f'{tag}: only {len(got)} of the {least} vias wanted fit beside {", ".join(p.name for p in pads)}')
        log(f'{tag}: {len(got)} vias at ' + ' '.join('(%.2f, %.2f)' % self.b(*g) for g in got))
        return got

    def toward(self, pad, target):
        """The four sides of a pad, the one facing `target` (x, y) first."""
        dx, dy = target[0] - pad.x, target[1] - pad.y
        score = {'N': -dy, 'S': dy, 'W': -dx, 'E': dx}
        return ''.join(sorted('NSWE', key=lambda s: -score[s]))

    def run(self, net, fl, src, dst, widths, tag, hweight=1.2, must=True):
        """One track on one layer from any of the points `src` to any of `dst`, at the widest of `widths` that fits."""
        F, r = self.F, self.r
        rl = r.rl_of[fl]

        def terms(pts):
            out = []
            for p in pts:
                if isinstance(p, rb.Term):
                    out.append(p)
                else:
                    ij = F.on(*p)
                    need(ij is not None, f'{tag}: ({p[0]:.3f}, {p[1]:.3f}) is not on the routing lattice')
                    out.append(rb.Term(rl, ij[0], ij[1]))
            return out
        for w in widths:
            for extra in (0.0, 0.04):
                s, t = terms(src), terms(dst)
                p = r.params(net, w, [fl], allow_via=False, max_expand=60000000, need=r.need(net, w) + extra)
                p.hweight = hweight
                path, cost = r.search(p, s, t)
                if path is None:
                    break
                rt = r.build(net, w, path, s, t, 'pre')
                if rt is None:
                    continue
                rt.locked = True
                r.commit(rt)
                self.made.append((rt, tag))
                log(f'{tag}: {w} mm on {self.d.lname[fl]}, {rt.length():.1f} mm, from (%.2f, %.2f) to (%.2f, %.2f)'
                    % (self.b(*rt.segs[0][1][0]) + self.b(*rt.segs[-1][1][-1])))
                return rt
        need(not must, f'{tag}: no {widths[-1]} mm way on {self.d.lname[fl]}')
        return None

    def drop(self, rt):
        self.r.uncommit(rt)
        self.made = [m for m in self.made if m[0] is not rt]

    def taps(self, routes, fl):
        """Every lattice point along these routes on a layer: places a branch may join."""
        rl = self.r.rl_of[fl]
        return [t for rt in routes for t in rt.terms if t.rl == rl]

    # -- writing ---------------------------------------------------------------------------------------------
    def write(self, out):
        d, b = self.d, self.d.board
        nm = lambda v: int(round(v * 1e6))
        tracks = vias = 0
        for rt, _ in self.made:
            n = d.nets[rt.net]
            for fl, pts, w in rt.segs:
                for p, q in zip(pts, pts[1:]):
                    a, e = pcbnew.VECTOR2I(nm(p[0]), nm(p[1])), pcbnew.VECTOR2I(nm(q[0]), nm(q[1]))
                    if a == e:
                        continue
                    t = pcbnew.PCB_TRACK(b)
                    t.SetStart(a)
                    t.SetEnd(e)
                    t.SetWidth(nm(w))
                    t.SetLayer(d.cu[fl])
                    t.SetNetCode(d.kicad[rt.net])              # the router numbers nets by name (rb.Design._nets)
                    t.SetLocked(True)
                    b.Add(t)
                    tracks += 1
            for x, y in rt.vias:
                v = pcbnew.PCB_VIA(b)
                v.SetViaType(pcbnew.VIATYPE_THROUGH)
                v.SetPosition(pcbnew.VECTOR2I(nm(x), nm(y)))
                v.SetLayerPair(d.cu[0], d.cu[-1])
                v.SetWidth(nm(n.via_d))
                v.SetDrill(nm(n.via_drill))
                v.SetNetCode(d.kicad[rt.net])
                v.SetLocked(True)
                b.Add(v)
                vias += 1
        pcbnew.SaveBoard(str(out), b)
        return tracks, vias


# ---- 1. the regulator corner ------------------------------------------------------------------------------
def regulator(L):
    fp = L.fp.get(REGULATOR)
    need(fp is not None, f'{REGULATOR} is not on the board')
    cx, cy = fp.GetPosition().x / 1e6, fp.GetPosition().y / 1e6
    a = math.radians(fp.GetOrientationDegrees())
    c, s = math.cos(a), math.sin(a)
    P = lambda x, y: (cx + x * c + y * s, cy - x * s + y * c)            # the IC's frame -> the page (KiCad turns counter-clockwise, y down)
    for (ref, num), (x, y) in REG_TEMPLATE.items():
        p = L.pad(ref, num)
        ex, ey = P(x, y)
        need(math.hypot(p.x - ex, p.y - ey) < 0.06,
             f'{ref}.{num} is at ({p.x - L.d.bbox[0]:.2f}, {p.y - L.d.bbox[1]:.2f}), not where the regulator template of tools/place_p4.py puts it; '
             'the straps of tools/route_p4_power.py are drawn for that template')
    vlatch, v33, gnd = L.pad(REGULATOR, '10'), L.pad(REGULATOR, '6'), L.net('GND')
    l1, l2 = L.pad(REGULATOR, '9'), L.pad(REGULATOR, '7')
    need(L.pad('C104', '1').net == vlatch.net == L.pad('C105', '1').net, 'C104.1 and C105.1 are not on the regulator\'s VIN net')
    need(L.pad('C106', '1').net == v33.net == L.pad('C202', '1').net, 'C106.1 and C202.1 are not on the regulator\'s VOUT net')
    need(all(L.pad(r, '2').net == gnd.code for r in ('C104', 'C105', 'C106', 'C202')) and L.pad(REGULATOR, '8').net == gnd.code,
         'the regulator capacitors\' second pads and pin 8 are not all ground')
    need(L.pad('L101', '1').net == l1.net and L.pad('L101', '2').net == l2.net, 'L101 is not across pins 9 and 7')
    nv, n3, n1, n2 = L.d.nets[vlatch.net], L.d.nets[v33.net], L.d.nets[l1.net], L.d.nets[l2.net]
    f = L.FRONT
    line = lambda net, pts, w, tag: L.lay(net, f, [P(*q) for q in pts], w, 'regulator: ' + tag)
    for sgn, net, name in ((-1, nv, 'VIN'), (1, n3, 'VOUT')):
        line(net, [(1.0, sgn * 4.12), (1.0, sgn * 2.57)], 0.8, f'{name} strap between the capacitors')
        line(net, [(1.0, sgn * 2.57), (1.0, sgn * 1.22)], 0.8, f'{name} strap onto the pin')
        line(net, [(1.0, sgn * 1.22), (1.0, sgn * 1.0), (0.75, sgn * 1.0)], 0.22, f'{name} strap to the pin\'s centre')
    for sgn, net, name in ((-1, n1, 'L1'), (1, n2, 'L2')):
        line(net, [(0.75, sgn * 0.5), (1.55, sgn * 0.5), (1.65, sgn * 0.6)], 0.25, f'{name} between the pins')
        line(net, [(1.65, sgn * 0.6), (2.6, sgn * 0.6)], 0.5, f'{name} to the coil')
        line(net, [(2.6, sgn * 0.6), (2.6, sgn * 0.725)], 0.5, f'{name} to the coil pad\'s centre')
    ys = [-4.12, -2.57, -0.5, 0.0, 2.57, 4.12]
    for y0, y1 in zip(ys, ys[1:]):
        line(gnd, [(-0.15, y0), (-0.15, y1)], 0.5, 'ground strip in the channel under the IC')
    for y in (-4.12, -2.57, 2.57, 4.12):
        line(gnd, [(-0.325, y), (-0.15, y)], 0.5, 'ground strip to a capacitor pad\'s centre')
    line(gnd, [(-0.9, -0.5), (-0.15, -0.5)], 0.25, 'pin 2 to the ground strip')
    line(gnd, [(-0.9, 0.0), (-0.15, 0.0)], 0.25, 'pin 3 to the ground strip')
    line(gnd, [(-0.15, 0.0), (0.55, 0.0)], 0.25, 'pin 8 to the ground strip')
    # ground vias beside the capacitors' ground pads: away from the IC's power side first
    away = P(-3.0, 0.0)
    gv = []
    for ref in ('C104', 'C106', 'C105', 'C202'):
        pad = L.pad(ref, '2')
        sides = L.toward(pad, (pad.x + (away[0] - cx), pad.y + (away[1] - cy)))
        gv += L.group(gnd, [pad], 1, 0, sides, f'regulator: ground via at {ref}')
    need(len(gv) >= 3, f'regulator: only {len(gv)} ground vias fit beside the capacitors\' ground pads; three are wanted')
    return dict(vin_pads=[L.pad('C105', '1'), L.pad('C104', '1')], vout_pads=[L.pad('C106', '1'), L.pad('C202', '1')],
                nv=nv, n3=n3, centre=(cx, cy), ground_vias=gv)


# ---- 2 to 5 --------------------------------------------------------------------------------------------------
def steer(L, half, module=False, edge=0.0, lanes=False):
    """What a millimetre of wide In2 track costs, on top of its length (in sixteenths of a millimetre): PEN_OPEN in
    open board; PEN_PART under a part with more than two pads, whose pins want their vias there; with module,
    PEN_MODULE under the module and its pad rows, where every pad's way in or out needs In2; nothing within `edge`
    of the board's edge, where no net has to cross; with lanes, PEN_PART where the front may carry no copper
    (under the card socket's shell): no via can stand there, so In2 is the only way through for the card's own
    lines. The search then finds the cheapest way, not the shortest."""
    d, F = L.d, L.F
    pen = F.pen[L.IN2]
    pen[:] = PEN_OPEN
    count = {}
    for p in d.pads:
        count[p.ref] = count.get(p.ref, 0) + 1
    for ref, fp in L.fp.items():
        if count.get(ref, 0) > 2 and ref != MODULE and not fp.IsFlipped() and fp.GetCourtyard(pcbnew.F_CrtYd).OutlineCount():
            bb = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
            box = (bb.GetLeft() / 1e6, bb.GetTop() / 1e6, bb.GetRight() / 1e6, bb.GetBottom() / 1e6)
            if (box[2] - box[0]) * (box[3] - box[1]) < 60:        # not the card socket or a dial: their middles are empty board
                w = F.window(box, half)
                pen[w[1]:w[3] + 1, w[0]:w[2] + 1] = PEN_PART
    if module:
        ring = [L.box(p) for p in d.pads if p.ref == MODULE]
        w = F.window((min(b[0] for b in ring), min(b[1] for b in ring), max(b[2] for b in ring), max(b[3] for b in ring)), half + 0.5)
        pen[w[1]:w[3] + 1, w[0]:w[2] + 1] = PEN_MODULE
    if edge:
        from scipy import ndimage
        near = (ndimage.distance_transform_edt(F.inside) * F.h <= edge) & F.inside
        pen[near] = 0
    if lanes:
        for r in d.rules:
            if r['tracks'] and 0 in r['fls'] and L.IN2 not in r['fls']:
                w = F.window(r['geom'].bounds, half + LANE_MOUTH)          # and a little beyond it, where those lines come out
                pen[w[1]:w[3] + 1, w[0]:w[2] + 1] = np.maximum(pen[w[1]:w[3] + 1, w[0]:w[2] + 1], PEN_PART)


def cell_trunk(L, vcell, cell, g_cell, g_src):
    """VCELL from the cell pad's vias to the FET's. Where the module stands between them the trunk crosses under it
    on the FRONT: on In2 it would cut the module's underside in two, and every net that crosses from the module's
    one side to the other does so there. In on In2 under the pad row, a group of vias just inside the row, a front
    track, vias just inside the far row, out on In2. Otherwise one In2 track."""
    d, F, IN2, f = L.d, L.F, L.IN2, L.FRONT
    box = next((u for u in d.under if u[0] < min(g[0] for g in g_cell) and max(g[0] for g in g_cell) < u[2]), None)
    b = L.box(cell)
    if box and b[1] > box[3] and max(g[1] for g in g_src) < box[1] and all(box[0] + 0.6 < g[0] < box[2] - 0.6 for g in g_src):
        def inside(vias, sign, tag):
            """From each of these vias straight under the pad row (sign -1: toward -y) to a via just inside it."""
            got = []
            for vx, vy in sorted(vias):
                edge = box[3] if sign < 0 else box[1]
                for k in range(8):
                    p = L.snap(vx, edge + sign * (max(TRUNK_WIDTHS) / 2 + 0.2 + 0.1 * k))      # far enough in for the trunk to start at the via
                    if L.via_ok(vcell, *p) and L.track_ok(vcell, IN2, [(vx, vy), p], CELL_LEAD_W):
                        L.lay(vcell, IN2, [(vx, vy), p], CELL_LEAD_W, f'{tag}: In2 lead under the module\'s pad row')
                        L.via(vcell, p[0], p[1], f'{tag}: via inside the module\'s pad row')
                        if got and L.track_ok(vcell, f, [got[-1], p], CELL_LEAD_W):
                            L.lay(vcell, f, [got[-1], p], CELL_LEAD_W, f'{tag}: vias joined on the front')
                        got.append(p)
                        break
            need(len(got) >= 2, f'{tag}: fewer than two vias fit just inside the module\'s pad row')
            log(f'{tag}: {len(got)} vias inside the module\'s pad row at ' + ' '.join('(%.2f, %.2f)' % L.b(*g) for g in got))
            return got
        a = inside(g_cell, -1, f'VCELL at {CELL_PLUS}')
        bb = inside(g_src, 1, f'VCELL at {LATCH_FET} source')
        return [L.run(vcell, f, a, bb, TRUNK_WIDTHS, 'cell trunk, VCELL, on the front under the module', hweight=1.0005)]
    # no module in the way: In2 all the way, from short leads so that the trunk's round end stays off the cell pad's lane
    leads = []
    for vx, vy in g_cell:
        dx = -1 if vx < b[0] else (1 if vx > b[2] else 0)
        dy = -1 if vy < b[1] else (1 if vy > b[3] else 0)
        p = L.snap(vx + dx * CELL_LEAD, vy + dy * CELL_LEAD)
        if L.lay(vcell, IN2, [(vx, vy), p], CELL_LEAD_W, f'VCELL at {CELL_PLUS}: lead from a via to the trunk', must=False):
            leads.append(p)
    need(len(leads) >= 2, f'VCELL at {CELL_PLUS}: fewer than two vias have room for their lead to the trunk')
    for p, q in zip(leads, leads[1:]):
        L.lay(vcell, IN2, [p, q], CELL_LEAD_W, f'VCELL at {CELL_PLUS}: leads joined', must=False)
    return [L.run(vcell, IN2, leads, g_src, TRUNK_WIDTHS, 'cell trunk, VCELL')]


def module_bulk(L, n3, mod, g_mod):
    """The module's bulk capacitor on the same front copper as its supply pads: a straight track from the vias
    beside pads 84 to 86 along the outer side of the pad column to the capacitor's 3.3 V pad, as wide as the
    column's next pads leave (they are other nets), or failing a straight way the widest the search finds. Vias of
    its own into the 3.3 V pour, and ground vias at its other pad."""
    if MODULE_BULK not in L.fp:
        return
    cap, gpad = L.pad(MODULE_BULK, '1'), L.pad(MODULE_BULK, '2')
    need(cap.net == n3.code, f'{MODULE_BULK}.1 is not on {n3.name}')
    gnd = L.net('GND')
    need(gpad.net == gnd.code, f'{MODULE_BULK}.2 is not ground')
    f = L.FRONT
    cb = L.box(cap)
    boxes = [L.box(p) for p in mod]
    stacked = max(b[3] for b in boxes) - min(b[1] for b in boxes) > max(b[2] for b in boxes) - min(b[0] for b in boxes)   # the pads are one above the other
    vx, vy = sum(g[0] for g in g_mod) / len(g_mod), sum(g[1] for g in g_mod) / len(g_mod)
    laid = None
    for w in BULK_WIDTHS:
        if laid:
            break
        for k in range(12):
            if stacked:
                left = vx < boxes[0][0]
                edge = min(b[0] for b in boxes) if left else max(b[2] for b in boxes)
                xc = edge + (-1 if left else 1) * (n3.clr + w / 2 + 0.02 + 0.05 * k)
                far = max((g[1] for g in g_mod), key=lambda y: abs(y - cap.y))
                a, e = L.snap(xc, far), L.snap(xc, cap.y)
                on_pad = cb[0] + 0.05 < a[0] < cb[2] - 0.05
            else:
                top = vy < boxes[0][1]
                edge = min(b[1] for b in boxes) if top else max(b[3] for b in boxes)
                yc = edge + (-1 if top else 1) * (n3.clr + w / 2 + 0.02 + 0.05 * k)
                far = max((g[0] for g in g_mod), key=lambda x: abs(x - cap.x))
                a, e = L.snap(far, yc), L.snap(cap.x, yc)
                on_pad = cb[1] + 0.05 < a[1] < cb[3] - 0.05
            reach = all(math.hypot(g[0] - (a[0] if stacked else g[0]), g[1] - (g[1] if stacked else a[1])) < w / 2 for g in g_mod)   # over every via
            if on_pad and reach and L.lay(n3, f, [a, e], w, f'3V3 from the vias at {MODULE} pads to {MODULE_BULK}', must=False):
                laid = (w, a, e)
                break
    if laid:
        log(f'{MODULE_BULK}: {laid[0]} mm front track, {math.hypot(laid[2][0] - laid[1][0], laid[2][1] - laid[1][1]):.1f} mm, from (%.2f, %.2f) to (%.2f, %.2f)'
            % (L.b(*laid[1]) + L.b(*laid[2])))
    else:
        L.r.reserve(cap, False)
        rt = None
        for w in BULK_WIDTHS[1:] + (0.6,):
            t = L.r.pad_terms(cap, n3, w)
            if t:
                rt = L.run(n3, f, list(g_mod), t, (w,), f'3V3 from the vias at {MODULE} pads to {MODULE_BULK} (no straight way)', must=False)
                if rt:
                    break
        need(rt is not None, f'{MODULE_BULK}.1 could not be joined on the front to the vias beside {MODULE} pads {MODULE_3V3[0]} to {MODULE_3V3[-1]}')
    L.group(n3, [cap], 2, 1, L.toward(cap, (2 * cap.x - gpad.x, 2 * cap.y - gpad.y)), f'3V3 at {MODULE_BULK}')
    L.group(gnd, [gpad], 2, 1, L.toward(gpad, (2 * gpad.x - cap.x, 2 * gpad.y - cap.y)), f'ground vias at {MODULE_BULK}')


def supply(L, reg):
    d, F = L.d, L.F
    IN2 = L.IN2
    cell = L.pad(CELL_PLUS, '1')
    vcell = d.nets[cell.net]
    need(vcell.name == 'VCELL', f'{CELL_PLUS}.1 is on {vcell.name}, not VCELL')
    fet = [p for p in d.pads if p.ref == LATCH_FET]
    fet_s = next((p for p in fet if p.net == vcell.code), None)
    fet_d = next((p for p in fet if p.net == reg['nv'].code), None)
    need(fet_s is not None and fet_d is not None, f'{LATCH_FET} does not stand between VCELL and the regulator\'s VIN net')
    nv, n3 = reg['nv'], reg['n3']
    # at the regulator the vias stand beyond the capacitors, seen from the IC, so the current passes the capacitors on its way
    cx, cy = reg['centre']
    beyond = lambda pad: L.toward(pad, (2 * pad.x - cx, 2 * pad.y - cy))[:3]
    g_vin = L.group(nv, reg['vin_pads'], 3, 2, beyond(reg['vin_pads'][0]), 'VLATCH at the regulator\'s input capacitors', strap=IN2)
    g_vout = L.group(n3, reg['vout_pads'][::-1], 4, 3, beyond(reg['vout_pads'][1]), '3V3 at the regulator\'s output capacitors', strap=IN2)
    g_cell = L.group(vcell, [cell], 3, 2, L.toward(cell, (fet_s.x, fet_s.y)), f'VCELL at {CELL_PLUS}', strap=IN2)
    g_src = L.group(vcell, [fet_s], 2, 2, L.toward(fet_s, (cell.x, cell.y)), f'VCELL at {LATCH_FET} source', strap=IN2)
    g_drn = L.group(nv, [fet_d], 2, 2, L.toward(fet_d, reg['centre']), f'VLATCH at {LATCH_FET} drain', strap=IN2)
    cell_trunk(L, vcell, cell, g_cell, g_src)

    # The 3.3 V spine: from the VOUT vias to vias beside module pads 84 to 86, on the pads' outer side. It runs along
    # the board's edge as far as it can (nothing has to cross it there) and keeps off the module and from under
    # parts with many pins. The regulator stands with its output toward the edge for this (tools/place_p4.py).
    mod = [L.pad(MODULE, n) for n in MODULE_3V3]
    need(all(p.net == n3.code for p in mod), f'{MODULE} pads {", ".join(MODULE_3V3)} are not all on {n3.name}')
    mfp = L.fp[MODULE]
    mc = (mfp.GetPosition().x / 1e6, mfp.GetPosition().y / 1e6)
    g_mod = L.group(n3, mod, 3, 3, L.toward(mod[1], (2 * mod[1].x - mc[0], 2 * mod[1].y - mc[1]))[0],
                    f'3V3 at {MODULE} pads {MODULE_3V3[0]} to {MODULE_3V3[-1]}', strap=IN2)
    module_bulk(L, n3, mod, g_mod)
    steer(L, max(SPINE_WIDTHS) / 2, module=True, edge=EDGE_BAND)
    spine = L.run(n3, IN2, g_vout, g_mod, SPINE_WIDTHS, f'3V3 spine to {MODULE}', hweight=1.0005)
    tree = [spine]
    # VLATCH on In2, after the spine and beside it: the two then make one band along the edge with nothing between
    # them, instead of walling in a strip of parts (the test pads by the top edge) that every net would have to
    # climb into.
    steer(L, max(TRUNK_WIDTHS) / 2, module=True, edge=EDGE_BAND + max(SPINE_WIDTHS) + max(TRUNK_WIDTHS))
    L.run(nv, IN2, g_drn, g_vin, TRUNK_WIDTHS, 'cell trunk, VLATCH', hweight=1.0005)
    card = L.pad(CARD, CARD_VDD)
    need(card.net == n3.code, f'{CARD}.{CARD_VDD} is not on {n3.name}')
    # The card socket: its VDD pad's via, the capacitors' vias, and In2 copper between them. The socket's other
    # pads leave on In2 from a via at the same end as the VDD pad's: those ways out are kept open (walls for the
    # length of these searches), so the link runs under the pads themselves, not across their exits.
    g_card = L.group(n3, [card], 1, 1, 'WENS', f'3V3 at {CARD}.{CARD_VDD}')
    caps = [L.pad(r, '1') for r in CARD_CAPS]
    need(all(p.net == n3.code for p in caps), f'{", ".join(CARD_CAPS)} pad 1 are not on {n3.name}')
    L.r.reserve(caps[0], False)
    L.r.reserve(caps[1], False)
    joined = None
    for w in (0.5, 0.4, 0.3):
        s, t = L.r.pad_terms(caps[0], n3, w), L.r.pad_terms(caps[1], n3, w)
        if s and t:
            joined = L.run(n3, L.FRONT, s, t, (w,), f'{CARD_CAPS[0]} to {CARD_CAPS[1]} on the front', must=False)
            if joined:
                break
    need(joined is not None, f'{CARD_CAPS[0]}.1 and {CARD_CAPS[1]}.1 could not be joined on the front')
    g_caps = L.group(n3, caps, 2, 1, L.toward(caps[0], (card.x, card.y)), f'3V3 at {", ".join(CARD_CAPS)}', strap=IN2)
    vx = g_card[0][0]
    sgn = 1 if vx > card.x else -1
    walls = []
    for p in d.pads:
        if p.ref == CARD and p.fine and p.net != n3.code and abs(p.x - card.x) < 0.1:
            px = p.x + (vx - card.x)
            walls += F.add(IN2, ('cap', px, p.y, px + sgn * CARD_EXIT, p.y, CARD_EXIT_R), 0, 0.0, virtual=True)
    steer(L, max(BRANCH_WIDTHS) / 2, module=True, edge=EDGE_BAND, lanes=True)
    tree.append(L.run(n3, IN2, g_card, g_caps, BRANCH_WIDTHS, f'3V3 from {CARD}.{CARD_VDD} to its capacitors', hweight=1.0005))
    tree.append(L.run(n3, IN2, g_card, L.taps(tree[:1], IN2) + [rb.Term(L.r.rl_of[IN2], *F.on(*g)) for g in g_vout], BRANCH_WIDTHS,
                      f'3V3 spine branch to {CARD}.{CARD_VDD}', hweight=1.0005))
    F.remove(walls)
    steer(L, max(BRANCH_WIDTHS) / 2, module=True, edge=EDGE_BAND, lanes=True)
    for ref, num in CAMERA_REGS:
        pad = L.pad(ref, num)
        need(pad.net == n3.code, f'{ref}.{num} is not on {n3.name}')
        fx, fy = L.fp[ref].GetPosition().x / 1e6, L.fp[ref].GetPosition().y / 1e6
        g = L.group(n3, [pad], 1, 1, L.toward(pad, (2 * pad.x - fx, 2 * pad.y - fy)), f'3V3 at {ref} input')
        tree.append(L.run(n3, IN2, g, L.taps(tree, IN2), BRANCH_WIDTHS, f'3V3 spine branch to {ref} input', hweight=1.0005))
    F.pen[IN2][:] = 0
    gnd = L.net('GND')
    L.group(gnd, [L.pad(ref, '2') for ref in CARD_CAPS], 2, 1, 'SWEN', f'ground vias at {", ".join(CARD_CAPS)}')
    minus = L.pad(CELL_MINUS, '1')
    need(minus.net == gnd.code, f'{CELL_MINUS}.1 is not ground')
    L.group(gnd, [minus], 4, 3, L.toward(minus, (minus.x, minus.y - 5)), f'ground vias at {CELL_MINUS}')


# ---- 6. the sensor's analog supply --------------------------------------------------------------------------
def analog_supply(L):
    """CAM_2V8 from the regulator's output through each capacitor to the connector pad's escape, leg by leg on the
    front at class width: the capacitors are on the path, not on a spur."""
    d = L.d
    pads = [L.pad(ref, num) for ref, num in CAM_2V8_CHAIN]
    net = d.nets[pads[0].net]
    need(all(p.net == net.code for p in pads), 'the pads of CAM_2V8_CHAIN are not all on one net')
    reg, conn, caps = pads[0], pads[-1], pads[1:-1]
    # the connector end: where the camera fan-out left its escape (a free end of existing copper), or the pad itself
    grp = next((g for g in L.r.groups[net.code] if conn in g.pads), None)
    ends = [(x, y) for fls, x, y, _ in (grp.ends if grp else []) if fls == [L.FRONT]]
    here, total, order = reg, 0.0, [reg]
    todo = list(caps)
    while todo:                                                   # nearest capacitor next
        nxt = min(todo, key=lambda p: math.hypot(p.x - here.x, p.y - here.y))
        todo.remove(nxt)
        rt = None
        for w in (net.width, 0.3):                                # class width, unless a neck between two pads saves a long way round
            L.r.reserve(here, False)
            L.r.reserve(nxt, False)
            s, t = L.r.pad_terms(here, net, w), L.r.pad_terms(nxt, net, w)
            got = L.run(net, L.FRONT, s, t, (w,), f'{net.name}: {here.name} to {nxt.name}', hweight=1.0005, must=False) if s and t else None
            if got and rt and got.length() > rt.length() / 1.3:
                L.drop(got)
            elif got:
                if rt:
                    L.drop(rt)
                rt = got
            if rt and rt.length() <= 1.5 * math.hypot(nxt.x - here.x, nxt.y - here.y) + 1.0:
                break
        need(rt is not None, f'{net.name}: no front-layer way from {here.name} to {nxt.name}')
        total += rt.length()
        here = nxt
        order.append(nxt)
    rt = None
    for w in (net.width, 0.3, 0.2):
        s = L.r.pad_terms(here, net, w)
        if ends:
            t = []
            for x, y in ends:
                ix, iy = L.F.ix(x), L.F.iy(y)
                if float(L.F.eff(L.FRONT, ix, iy, L.r.own(net))) > L.r.need(net, w):
                    t.append(rb.Term(L.r.rl_of[L.FRONT], ix, iy, exact=(x, y)))
        else:
            t = L.r.pad_terms(conn, net, w)
        if s and t:
            rt = L.run(net, L.FRONT, s, t, (w,), f'{net.name}: {here.name} to {conn.name}', hweight=1.0005, must=False)
            if rt:
                break
    need(rt is not None, f'{net.name}: no front-layer way from {here.name} to the escape of {conn.name}')
    log(f'{net.name}: {" > ".join(p.name for p in order)} > {conn.name} in line, {total + rt.length():.1f} mm of new track on the front')


# ---- second run: the loads of every supply net ----------------------------------------------------------------
def supply_loads(L):
    """Join the supply loads of every routed supply net (see the module's text). Uses the router's own net routine
    with loads_only, on the front and In2; what it lays is locked like the rest."""
    r, d, F = L.r, L.d, L.F
    # Room these connections must leave, kept for the length of this pass only (nothing of it is written):
    # - a via beside every ground and 3.3 V pad, placed the way the router will place them (a load's track across
    #   the only place for a capacitor's ground via left that pad without one);
    # - no via just ahead of the free end of a fan-out track (the camera connector's escapes): three of them end
    #   side by side 0.35 mm apart below C311 and C312, the middle one has one place for its via, and a supply via
    #   dropped there shut it in for good.
    r.plane_stubs()
    for (code, fl, x, y), (ux, uy) in sorted(r.kept_free.items()):
        if len(d.nets[code].pads) > 1:
            prim = ('cap', x, y, x + ux * FREE_END_AHEAD, y + uy * FREE_END_AHEAD, FREE_END_ROOM)
            w = F.window(rb.prim_bbox(prim), 1.0)
            if w:
                sl = (slice(w[1], w[3] + 1), slice(w[0], w[2] + 1))
                e = rb.prim_dist(prim, F.xs[w[0]:w[2] + 1][None, :], F.ys[w[1]:w[3] + 1][:, None]).astype(np.float32)
                np.minimum(F.padd[sl], e, out=F.padd[sl])
    done = []
    for n in sorted((n for n in d.nets.values() if n.kind == 'power' and n.pads), key=lambda n: (r.span(n), n.name)):
        groups = r.groups[n.code]
        loads = [g for g in groups if r.heavy_group(g)]
        if len(loads) < 2:
            continue
        before = list(r.routes[n.code])
        r.route_net(n, 1, 'power', loads_only=True)
        new = [rt for rt in r.routes[n.code] if not any(rt is b for b in before)]
        for rt in new:
            rt.locked = True
            L.made.append((rt, f'{n.name}: supply loads joined'))
        left = [g for g in r.groups[n.code] if r.heavy_group(g)]
        narrow = sum(rb.poly_len(pts) for rt in new for _, pts, w in rt.segs if w < n.width - 1e-9)
        log(f'{n.name}: {len(loads)} groups of supply loads joined by {len(new)} connections, {sum(rt.length() for rt in new):.1f} mm, '
            f'{sum(len(rt.vias) for rt in new)} vias, {narrow:.1f} mm under {n.width} mm' + (f'; {len(left)} groups still apart' if len(left) > 1 else ''))
        need(len(left) < 2, f'{n.name}: the supply loads at {" and ".join(g.pads[0].name for g in left)} could not be joined at class width')
        done.append(n.name)
    return done


# ---- after the router: ground stitching -------------------------------------------------------------------
def stitch(L):
    """Ground vias where they block nothing: a row along the antenna keep-out's edges, then one wherever the board
    is further than STITCH_FAR from any ground via. Every via passes the router's via test against the routed
    board, which knows the areas where no via may stand (logo, contact row, antenna)."""
    from shapely.geometry import LineString, Point
    from shapely.ops import unary_union
    d = L.d
    need(d.ground is not None, 'no ground net found')
    gnd = d.nets[d.ground]
    have = [(k['x'], k['y']) for k in d.kept if k['kind'] == 'via' and k['net'] == gnd.code]
    have += [(p.x, p.y) for p in gnd.pads if p.hole is not None and not p.smd]
    before = len(have)
    feed = [LineString(k['pts']) for k in d.kept if k['kind'] == 'track' and d.nets[k['net']].kind == 'rf' and len(k['pts']) > 1]
    feed += [Point(p.x, p.y) for n in d.nets.values() if n.kind == 'rf' for p in n.pads]
    feed = unary_union(feed) if feed else None

    def put(x, y, tag):
        x, y = L.snap(x, y)
        if feed is not None and feed.distance(Point(x, y)) < FEED_SIDE - 1e-6:
            return False
        if not L.via_ok(gnd, x, y):
            return False
        L.via(gnd, x, y, tag)
        have.append((x, y))
        return True
    row = grid = 0
    bare = [r['geom'] for r in d.rules if r['tracks'] and r['vias'] and r['pour'] and len(r['fls']) >= d.nfl]
    if bare:
        area = unary_union(bare)
        ring = area.buffer(STITCH_EDGE, join_style=2).exterior
        edge = area.exterior
        inside = d.outline.buffer(-(d.edge_clr + gnd.via_d / 2 + 0.05))
        total = ring.length
        # Along the ring from a point that is off the board (the keep-out runs to the board's edge), so that no
        # stretch of the row is cut in two where shapely happens to start the ring: on December 2 that was the
        # corner where the left edge meets the ground edge, and the gap round it went unseen.
        ss = np.arange(0.0, total, 0.05)
        onb = np.array([inside.contains(ring.interpolate(float(v))) for v in ss])
        s0 = 0.0 if onb.all() else float(ss[int(np.argmin(onb))])
        at = lambda t: ring.interpolate((t + s0) % total)
        t_of = lambda x, y: (ring.project(Point(x, y)) - s0) % total
        ts = np.sort(np.array([(float(v) - s0) % total for v in ss[onb]]))
        runs, start = [], None
        for i, t in enumerate(ts):
            if start is None:
                start = float(t)
            if i == len(ts) - 1 or ts[i + 1] - t > 0.08:
                runs.append((start, float(t)))
                start = None
        s = 0.0                                               # 1. at the pitch, from the ring's first corner
        while s < total:
            p = ring.interpolate(s)
            if inside.contains(p) and not any(math.hypot(p.x - x, p.y - y) < STITCH_PITCH * 0.6 for x, y in have):
                for o in (0.0, 0.25, -0.25, 0.5, -0.5, 0.75, -0.75, 1.0, -1.0):
                    q = ring.interpolate((s + o) % total)
                    if inside.contains(q) and not any(math.hypot(q.x - x, q.y - y) < STITCH_APART for x, y in have) \
                            and put(q.x, q.y, 'ground stitching: antenna row'):
                        row += 1
                        break
            s += STITCH_PITCH
        # 2. the gaps that leaves. A gap is measured along the ring between neighbours of the row (every ground via or
        # plated ground hole within STITCH_ROW of the keep-out, wherever it came from) and between the row's last via
        # and the board's edge, as tools/check_p4_routing.py measures it. The widest gap over STITCH_GAP gets the legal
        # via nearest its middle, again and again. Where the feed stands the middle is taken (FEED_SIDE); that gap
        # gets a via on each side of the feed where one fits, FEED_SIDE from its centre line.
        hopeless, filled, left = set(), 0, []
        while True:
            marks = sorted(t_of(x, y) for x, y in have if area.distance(Point(x, y)) <= STITCH_ROW)
            gaps = []
            for a0, a1 in runs:
                m = [a0] + [t for t in marks if a0 <= t <= a1] + [a1]
                gaps += [(v - u, u, v) for u, v in zip(m, m[1:]) if v - u > STITCH_GAP and (round(u, 2), round(v, 2)) not in hopeless]
            if not gaps:
                break
            _, u, v = max(gaps)
            mid, done = (u + v) / 2, False
            for off in STITCH_OFFSETS:                          # on the row's own line first, then nearer the keep-out or further from it
                for t in sorted(np.arange(u + 0.3, v - 0.3 + 1e-9, 0.05), key=lambda t: abs(t - mid)):
                    q = at(float(t))
                    n = edge.interpolate(edge.project(q))
                    qx, qy = n.x + (q.x - n.x) * off / STITCH_EDGE, n.y + (q.y - n.y) * off / STITCH_EDGE
                    if not any(math.hypot(qx - x, qy - y) < STITCH_APART for x, y in have) and put(qx, qy, 'ground stitching: antenna row, a gap filled'):
                        row += 1
                        filled += 1
                        done = True
                        break
                if done:
                    break
            if not done:
                hopeless.add((round(u, 2), round(v, 2)))
                left.append('%.2f mm between (%.2f, %.2f) and (%.2f, %.2f)' % ((v - u,) + L.b(at(u).x, at(u).y) + L.b(at(v).x, at(v).y)))
        log(f'ground stitching: antenna row, {row - filled} vias at {STITCH_PITCH:g} mm pitch and {filled} in gaps over {STITCH_GAP:g} mm'
            + ('; no via fits in: ' + '; '.join(left) if left else ''))
    x0, y0, x1, y1 = d.bbox
    for gy in np.arange(y0 + STITCH_GRID / 2, y1, STITCH_GRID):
        for gx in np.arange(x0 + STITCH_GRID / 2, x1, STITCH_GRID):
            if min(math.hypot(gx - x, gy - y) for x, y in have) <= STITCH_FAR:
                continue
            done = False
            for r in np.arange(0.0, 3.01, 0.5):                     # the nearest legal place, within 3 mm
                for k in range(max(1, int(round(2 * math.pi * r / 0.5)))):
                    a = 2 * math.pi * k / max(1, int(round(2 * math.pi * r / 0.5)))
                    if put(gx + r * math.cos(a), gy + r * math.sin(a), 'ground stitching: grid'):
                        grid += 1
                        done = True
                        break
                if done:
                    break
    # What the grid left: the place farthest from any ground via, again and again, until none is further than
    # STITCH_REACH or no via fits near it. Places where no via may stand at all (logo, contact row, antenna) are
    # not counted, as in tools/check_p4_routing.py.
    import shapely
    xs, ys = np.arange(x0 + 1.0, x1, 1.0), np.arange(y0 + 1.0, y1, 1.0)
    X, Y = np.meshgrid(xs, ys)
    ok = shapely.contains_xy(d.outline.buffer(-1.0), X, Y)
    novia = [r['geom'] for r in d.rules if r['vias']]
    if novia:
        ok &= ~shapely.contains_xy(unary_union(novia).buffer(0.5), X, Y)
    fill = 0
    for _ in range(80):
        G = np.array(have)
        dist = np.sqrt(((X[..., None] - G[:, 0]) ** 2 + (Y[..., None] - G[:, 1]) ** 2).min(axis=-1))
        dist[~ok] = -1.0
        iy, ix = np.unravel_index(np.argmax(dist), dist.shape)
        if dist[iy, ix] <= STITCH_REACH:
            break
        px, py = float(X[iy, ix]), float(Y[iy, ix])
        done = False
        for r in np.arange(0.0, 4.01, 0.5):
            n = max(1, int(round(2 * math.pi * r / 0.5)))
            for k in range(n):
                a = 2 * math.pi * k / n
                if put(px + r * math.cos(a), py + r * math.sin(a), 'ground stitching: fill'):
                    fill += 1
                    done = True
                    break
            if done:
                break
        if not done:
            ok[iy, ix] = False                         # nothing fits within 4 mm of it: the check will say how far it is
    log(f'ground stitching: {before} ground vias and plated ground holes before; {row} added along the antenna keep-out, '
        f'{grid} on the {STITCH_GRID:g} mm grid, {fill} more where the board was further than {STITCH_REACH:g} mm from one')
    return row, grid


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--board', type=Path, default=BOARD)
    ap.add_argument('--out', type=Path, default=None)
    ap.add_argument('--in-place', action='store_true', help='rewrite the board itself')
    ap.add_argument('--stitch', action='store_true', help='the pass after the router: ground stitching vias')
    ap.add_argument('--loads', action='store_true', help='the second pass before the router: every supply net\'s loads joined at class width')
    a = ap.parse_args()
    src = a.board.resolve()
    out = src if a.in_place else (a.out.resolve() if a.out else src.with_name(src.stem + '.power.kicad_pcb'))
    try:
        need(src.exists(), f'{src} does not exist')
        if a.stitch:
            L = Lay(src, 0.0)
            log(f'{src.name}: fields built')
            stitch(L)
        elif a.loads:
            L = Lay(src, 0.0)
            log(f'{src.name}: fields built')
            supply_loads(L)
        else:
            L = Lay(src, max(SPINE_WIDTHS) / 2 + 0.06)
            log(f'{src.name}: fields built')
            reg = regulator(L)
            supply(L, reg)
            analog_supply(L)
    except Stop as e:
        print(f'route_p4_power: STOPPED, nothing written.\n  {e}', file=sys.stderr)
        return 2
    tracks, vias = L.write(out)
    log(f'{tracks} track segments and {vias} vias added, all locked; written: {out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
