#!/usr/bin/env python3
"""Fan-out of the camera connector J301 on the ESP32-P4 beta board, and the three CSI pairs to the module.

Run:  python3 tools/route_p4_camera.py [--board path] [--out path] [--in-place]

Without --in-place the result is written beside the board as <name>.camera.kicad_pcb, with a copy of the rule
file to which the three rules in RULES below are added; copy <board>.kicad_pro to <name>.camera.kicad_pro as well
before a DRC of that copy, or it runs without the net classes. With --in-place the board itself is rewritten and
gxb.kicad_dru is NOT touched: the three rules have to be put there by the tool that writes it.
Nothing is written if a check fails. Exit 0 done, 2 a condition does not hold, 3 the result would not clear its
surroundings, 4 written with --partial (CSI_D0 missing).

The solution, in words (front view, x right, y down; J301 at rotation 0: even row toward the camera slot)
----------------------------------------------------------------------------------------------------
Two ways lead out of the even row: the strip of board between the pads and the slot ("strip") and the
1.18 mm channel between the two pad rows ("channel"). Each is followed toward the module (-x) or away (+x).

  strip, toward the module, four tracks 0.127/0.127 mm, from the pads outward:
      pad 18 CLKN  -> U201 44 CSI_CK_N        pad 16 CLKP  -> U201 43 CSI_CK_P      (clock: true)
      pad 12 DATA1N -> U201 42 CSI_D0_P       pad 10 DATA1P -> U201 41 CSI_D0_N     (lane 0: P and N exchanged)
  channel, toward the module, four tracks 0.127/0.127 mm, from the odd row inward:
      pad 22 DATA2P -> U201 46 CSI_D1_P       pad 24 DATA2N -> U201 45 CSI_D1_N     (lane 1: true)
      pad 26 GND                              pad 28 CLKIN (CAM_CLK)
  pad 30 GND is joined to the hold-down pad beside it; that hold-down leaves as a fifth track beside CLKIN.
  The three (ground, CLKIN, ground) run north beside the module between the clock pair and the DATA2 pair,
  CLKIN ends in a via, the two grounds close round it into one ground via.
  channel, away from the module: one ground spine joining pads 20, 14, 8, 2 to odd pad 3 and both hold-downs.
  strip, away from the module: pad 4 VCORE (CAM_1V2) and pad 6 XSHUTDOWN (CAM_XSHUT); each runs on into a pad of
  its own net if one stands where the track comes out (a capacitor in line, the pull-down beyond the slot corner),
  else it ends in open board.
  odd row: straight north, into a pad of the same net if one stands there, else to the edge of the flex or as far
  as the parts allow; grounds 23 and 29 and the hold-downs to vias there.
  Two rule areas with one outline are drawn: "camera_neck" (forbids nothing; the rules name it) and
  "camera_no_fill" (no ground fill under and beside the connector).

Why it has this shape (every other arrangement was tried on paper and fails):
- On one layer the tracks reach the module in the order they leave the connector. Round the module's corner
  the pads read D1_P, D1_N, CK_N, CK_P, D0_P, D0_N. A pair that leaves through the channel arrives with the
  pad nearer pin 2 on the outside; a pair that leaves through the strip arrives the other way round. So the
  clock is only true through the strip, and the lane that sits beyond the clock on the module (pads 41, 42)
  has to come through the strip too, on the outside of the clock: FOUR tracks in the strip. The strip as
  drawn (slot edge 0.90 mm from the pads) holds two. No exchange of lanes or of data polarity changes that.
- Hence the one mechanical change this needs: SLOT_TOWARD_CONNECTOR 1.4 -> 0.90 mm in
  tools/build_p4_placement_preview.py (the slot's connector-side edge 0.5 mm further from the pads).
  This script measures the slot on the board and refuses to route (exit 2) while four tracks do not fit.
- The four strip tracks and the four channel tracks need 0.127 mm track and gap (PCBWay "5/5 mil").
- The DATA1 pair therefore reaches lane 0 with P and N exchanged: camera.json has pads 10 and 12 exchanged
  and firmware sets the sensor's lane-0 inversion (OIF_CTRL 0x030c = 0x00C2).

What is asserted rather than assumed: J301's 30 + 4 pads in Hirose's pattern at rotation 0 with the even
row toward the slot; U201 pads 41 to 44 in a column facing J301 and 45, 46 on the edge round the corner;
the nets on those pads; the slot's edge; and at the end every new track and via against every pad, track,
via, hole and board edge near it (the same figures the DRC uses). Any failure stops the run.
"""
import argparse
import json
import math
import shutil
import sys
from pathlib import Path

import pcbnew
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
P4 = ROOT / 'hardware/beta/p4'
BOARD = P4 / 'gxb.kicad_pcb'
CAMERA_JSON = P4 / 'circuit/camera.json'
FAB_RULES = P4 / 'fab-rules.json'

CONNECTOR, MODULE = 'J301', 'U201'
AREA_NAME = 'camera_neck'                 # the rule area this script draws; the three rules below name it
FILL_AREA_NAME = 'camera_no_fill'         # the same outline again, keeping the ground fill out

# ---- figures chosen here -------------------------------------------------------------------------------
NECK_W = 0.127            # track under and beside the connector: PCBWay's 5 mil tier (fab-rules.json: limit 0.10)
NECK_GAP = 0.128          # gap there: 0.127 mm (5 mil) and a micrometre, so that rounding never reads 0.126999
SIG_W = 0.15              # ordinary fine-pitch track at J301 (fab-rules.json, fine_pitch)
CLR = 0.15                # ordinary clearance
PAIR_W, PAIR_GAP = 0.17, 0.18     # the 100 ohm pair in open board; read from fab-rules.json when it is there
PAIR_SEP_MAX = 0.18       # the two pairs in the strip are spread to at most this (the slot decides)
TO_OTHERS = 0.36          # a pair to any track that is not ground, outside the neck area (fab-rules.json)
VIA_D, VIA_DRILL = 0.6, 0.3
VIA_TO_PAD = 0.5          # nearest via edge to a J301 pad (fab-rules.json, fine_pitch)
POWER_W = 0.4
SPINE_VIA_PITCH, SPINE_VIA_LINK = 0.9, 0.3      # the ground spine's second and third via: this far from the first, joined by this track
EDGE_MARGIN = 0.005       # kept on top of the board's copper-to-edge figure, so rounding cannot bite
IN_PAD = 0.25             # how far a track runs into a module pad
CHAMFER = 0.1
SKEW_MAX = 0.25           # within a pair (gxb.kicad_dru); the brief allows 0.3
EPS = 1e-6

# Which module pad each J301 pad's track ends on. The nets follow from the module (README, pads 41 to 46).
CSI_ROUTE = {'22': '46', '24': '45', '18': '44', '16': '43', '12': '42', '10': '41'}
PAIRS = {'CK': ('18', '16'), 'D0': ('12', '10'), 'D1': ('22', '24')}

RULES = '''
# Added for tools/route_p4_camera.py: under and beside the camera connector (rule area "camera_neck", drawn by that
# script) tracks and gaps go down to 0.127 mm and the pairs run closer to each other than 0.36 mm. Order "5/5mil".
# The pair-gap rule is for the whole pair, not for the area: KiCad 10.0.8 takes ONE gap range per pair (tried: with an
# area-only rule the necked half of CSI_D1 was counted as uncoupled). 0.127 mm is the neck; up to 0.36 mm where a pair
# leaves two pads at 0.35 mm pitch. Outside the area the 0.15 mm clearance and track-width rules still hold.
# The 0.127 mm is for tracks and pads only. A pour keeps its own clearance there too (0.25 mm; 0.4 mm from the pairs):
# until December 2 this rule had no item type and the ground pour stood 0.1275 mm from the connector's pads.
(rule "camera_neck_clearance"
	(condition "A.Type != 'Zone' && B.Type != 'Zone' && A.intersectsArea('camera_neck') && B.intersectsArea('camera_neck')")
	(constraint clearance (min 0.127mm)))
(rule "camera_neck_width"
	(condition "A.Type == 'Track' && A.intersectsArea('camera_neck')")
	(constraint track_width (min 0.127mm)))
(rule "camera_pair_gap"
	(condition "A.NetClass == 'CSI'")
	(constraint diff_pair_gap (min 0.127mm) (opt 0.18mm) (max 0.36mm)))
'''


class Stop(Exception):
    """A condition this fan-out depends on does not hold."""


def need(cond, msg):
    if not cond:
        raise Stop(msg)


def mm(v):
    return int(round(v * 1e6))


# ---- small geometry ------------------------------------------------------------------------------------
def left_normal(a, b):
    """Unit normal to the left of travel a -> b on a y-down drawing (heading west it points south)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)
    return dy / n, -dx / n


def offset_path(pts, d):
    """The path parallel to pts, d to the left of travel (negative: right), mitred at the corners."""
    out = []
    for i, p in enumerate(pts):
        n1 = left_normal(pts[i - 1], p) if i > 0 else None
        n2 = left_normal(p, pts[i + 1]) if i < len(pts) - 1 else None
        if n1 is None:
            out.append((p[0] + d * n2[0], p[1] + d * n2[1]))
        elif n2 is None:
            out.append((p[0] + d * n1[0], p[1] + d * n1[1]))
        else:
            k = 1 + n1[0] * n2[0] + n1[1] * n2[1]
            need(k > 0.2, 'offset_path: a corner sharper than 135 degrees')
            out.append((p[0] + d * (n1[0] + n2[0]) / k, p[1] + d * (n1[1] + n2[1]) / k))
    for (a, b), (c, e) in zip(zip(pts, pts[1:]), zip(out, out[1:])):
        need((b[0] - a[0]) * (e[0] - c[0]) + (b[1] - a[1]) * (e[1] - c[1]) > 0,
             f'offset_path: a segment near ({a[0]:.3f}, {a[1]:.3f}) is too short for an offset of {d:.3f} mm')
    return out


def clean(pts):
    """Drop repeated points and points in the middle of a straight run."""
    out = []
    for p in pts:
        if out and math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) < 1e-4:
            continue
        out.append((float(p[0]), float(p[1])))
    i = 1
    while i < len(out) - 1:
        a, b, c = out[i - 1], out[i], out[i + 1]
        if abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) < 1e-7 and \
                (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) > 0:
            del out[i]
        else:
            i += 1
    return out


def length(pts):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


def is_45(pts):
    """Every segment horizontal, vertical or at 45 degrees (within a micrometre)."""
    for a, b in zip(pts, pts[1:]):
        dx, dy = abs(b[0] - a[0]), abs(b[1] - a[1])
        if min(dx, dy, abs(dx - dy)) > 1.5e-3:
            return False
    return True


# ---- the board as found ----------------------------------------------------------------------------------
class Found:
    """What the script reads from the board. Coordinates are the README's front-view board coordinates."""

    def __init__(self, board):
        self.board = board
        ds = board.GetDesignSettings()
        self.edge_clear = ds.m_CopperEdgeClearance / 1e6
        self.hole_clear = ds.m_HoleClearance / 1e6
        self.hole_to_hole = ds.m_HoleToHoleMin / 1e6
        self.board_min_clear = ds.m_MinClearance / 1e6
        self.board_min_track = ds.m_TrackMinWidth / 1e6
        self.edges = self._edges()
        need(self.edges, 'no Edge.Cuts outline on the board')
        allx = [x for g in self.edges for x, _ in g.coords]
        ally = [y for g in self.edges for _, y in g.coords]
        self.ox, self.oy = min(allx), min(ally)          # the board's top-left corner on the page
        self.edges = [LineString([(x - self.ox, y - self.oy) for x, y in g.coords]) for g in self.edges]
        self.edge_geom = unary_union(self.edges)
        self.w, self.h = max(allx) - self.ox, max(ally) - self.oy
        self.j = self._footprint(CONNECTOR)
        self.u = self._footprint(MODULE)
        self._connector()
        self._module()
        self._slot()
        self.others = []          # pads of every other part: what the escapes must avoid or may end on
        for fp in board.GetFootprints():
            if fp.GetReference() in (CONNECTOR, MODULE):
                continue
            for pad in fp.Pads():
                if pad.IsOnLayer(pcbnew.F_Cu) or pad.GetDrillSize().x > 0:
                    net = pad.GetNetname()
                    self.others.append(dict(ref=f'{fp.GetReference()}.{pad.GetNumber()}', box=self.pad_box(pad),
                                            net=None if net.startswith('unconnected-') else net))

    def xy(self, v):
        return v.x / 1e6 - self.ox, v.y / 1e6 - self.oy

    def _edges(self):
        out = []
        shapes = [d for d in self.board.GetDrawings() if d.GetClass() == 'PCB_SHAPE' and d.GetLayer() == pcbnew.Edge_Cuts]
        for fp in self.board.GetFootprints():
            shapes += [g for g in fp.GraphicalItems() if g.GetClass() == 'PCB_SHAPE' and g.GetLayer() == pcbnew.Edge_Cuts]
        for s in shapes:
            t = s.GetShape()
            a, b = s.GetStart(), s.GetEnd()
            if t == pcbnew.SHAPE_T_SEGMENT:
                out.append(LineString([(a.x / 1e6, a.y / 1e6), (b.x / 1e6, b.y / 1e6)]))
            elif t == pcbnew.SHAPE_T_ARC:
                c = s.GetCenter()
                r = math.hypot(a.x - c.x, a.y - c.y) / 1e6
                a0 = math.atan2(a.y - c.y, a.x - c.x)
                sweep = s.GetArcAngle().AsRadians()
                n = max(8, int(abs(sweep) / math.radians(3)))
                out.append(LineString([(c.x / 1e6 + r * math.cos(a0 + sweep * i / n), c.y / 1e6 + r * math.sin(a0 + sweep * i / n))
                                       for i in range(n + 1)]))
            elif t == pcbnew.SHAPE_T_CIRCLE:
                c = s.GetCenter()
                r = math.hypot(b.x - c.x, b.y - c.y) / 1e6
                out.append(LineString([(c.x / 1e6 + r * math.cos(2 * math.pi * i / 72), c.y / 1e6 + r * math.sin(2 * math.pi * i / 72))
                                       for i in range(73)]))
            elif t == pcbnew.SHAPE_T_RECT:
                out.append(LineString([(a.x / 1e6, a.y / 1e6), (b.x / 1e6, a.y / 1e6), (b.x / 1e6, b.y / 1e6), (a.x / 1e6, b.y / 1e6), (a.x / 1e6, a.y / 1e6)]))
            elif t == pcbnew.SHAPE_T_POLY:
                poly = s.GetPolyShape().Outline(0)
                pts = [(poly.CPoint(i).x / 1e6, poly.CPoint(i).y / 1e6) for i in range(poly.PointCount())]
                out.append(LineString(pts + pts[:1]))
        return out

    def _footprint(self, ref):
        fp = self.board.FindFootprintByReference(ref)
        need(fp is not None, f'{ref} is not on the board')
        return fp

    def pad_box(self, pad):
        b = pad.GetBoundingBox()
        x0, y0 = b.GetLeft() / 1e6 - self.ox, b.GetTop() / 1e6 - self.oy
        return x0, y0, x0 + b.GetWidth() / 1e6, y0 + b.GetHeight() / 1e6

    def _connector(self):
        """J301: 15 + 15 signal pads and four hold-downs, rotation 0, even row at +y with pad 2 at +x."""
        need(self.j.GetLayer() == pcbnew.F_Cu, f'{CONNECTOR} is not on the front')
        sig, mp = {}, []
        for p in self.j.Pads():
            c = self.xy(p.GetPosition())
            if p.GetNumber().isdigit():
                need(p.GetNumber() not in sig, f'{CONNECTOR} has two pads {p.GetNumber()}')
                sig[p.GetNumber()] = dict(c=c, box=self.pad_box(p), net=p.GetNetname(), pad=p)
            else:
                mp.append(dict(c=c, box=self.pad_box(p), net=p.GetNetname(), pad=p))
        need(sorted(sig, key=int) == [str(i) for i in range(1, 31)] and len(mp) == 4,
             f'{CONNECTOR}: expected pads 1 to 30 and four hold-downs, found {len(sig)} and {len(mp)}')
        self.sig, self.mp = sig, mp
        ev = [sig[str(n)] for n in range(2, 31, 2)]
        od = [sig[str(n)] for n in range(1, 30, 2)]
        self.y_even, self.y_odd = ev[0]['c'][1], od[0]['c'][1]
        need(all(abs(p['c'][1] - self.y_even) < 1e-3 for p in ev) and all(abs(p['c'][1] - self.y_odd) < 1e-3 for p in od),
             f'{CONNECTOR}: the pad rows are not horizontal; this fan-out is written for rotation 0')
        need(self.y_even > self.y_odd, f'{CONNECTOR}: the even row is not at +y; this fan-out is written for rotation 0')
        self.pitch = sig['2']['c'][0] - sig['4']['c'][0]
        need(abs(self.pitch - 0.35) < 1e-3, f'{CONNECTOR}: pad 2 is not at +x of pad 4 at 0.35 mm pitch (found {self.pitch:.3f})')
        for n in range(2, 31, 2):
            need(abs(sig[str(n)]['c'][0] - (sig['2']['c'][0] - (n - 2) / 2 * self.pitch)) < 1e-3, f'{CONNECTOR}: pad {n} is off the 0.35 mm grid')
            need(abs(sig[str(n - 1)]['c'][0] - sig[str(n)]['c'][0]) < 1e-3, f'{CONNECTOR}: pad {n - 1} is not opposite pad {n}')
        self.pad_w = ev[0]['box'][2] - ev[0]['box'][0]
        self.even_out = ev[0]['box'][3]          # the even pads' ends toward the slot
        self.even_in = ev[0]['box'][1]           # their ends toward the channel
        self.odd_in = od[0]['box'][3]
        self.odd_out = od[0]['box'][1]
        need(0.9 < self.even_in - self.odd_in < 1.4, f'{CONNECTOR}: channel between the rows is {self.even_in - self.odd_in:.3f} mm, expected 1.18')
        cx = (sig['30']['c'][0] + sig['2']['c'][0]) / 2
        cy = (self.y_even + self.y_odd) / 2
        self.yc = cy
        pick = lambda sx, sy: next((m for m in mp if (m['c'][0] - cx) * sx > 0 and (m['c'][1] - cy) * sy > 0), None)
        self.mp_lt, self.mp_lb, self.mp_rt, self.mp_rb = pick(-1, -1), pick(-1, 1), pick(1, -1), pick(1, 1)
        need(all((self.mp_lt, self.mp_lb, self.mp_rt, self.mp_rb)), f'{CONNECTOR}: the four hold-downs are not one at each corner')
        need(self.mp_lb['box'][2] < sig['30']['box'][0] and self.mp_rb['box'][0] > sig['2']['box'][2], f'{CONNECTOR}: hold-downs are not outside the pad rows')
        need(all(m['net'] == 'GND' for m in mp), f'{CONNECTOR}: a hold-down pad is not on GND')
        cy_box = self.j.GetCourtyard(pcbnew.F_CrtYd).BBox()
        self.court = (cy_box.GetLeft() / 1e6 - self.ox, cy_box.GetTop() / 1e6 - self.oy, cy_box.GetRight() / 1e6 - self.ox, cy_box.GetBottom() / 1e6 - self.oy)

    def _module(self):
        """U201: pads 41 to 44 in a column whose outer ends face J301, pads 45 and 46 on the edge above them."""
        pads = {}
        for p in self.u.Pads():
            if p.GetNumber() in ('40', '41', '42', '43', '44', '45', '46', '47'):
                pads[p.GetNumber()] = dict(c=self.xy(p.GetPosition()), box=self.pad_box(p), net=p.GetNetname(), pad=p)
        need(all(str(n) in pads for n in range(41, 47)), f'{MODULE}: pads 41 to 46 not all found')
        self.m = pads
        col = [pads[str(n)] for n in (41, 42, 43, 44)]
        need(all(abs(p['c'][0] - col[0]['c'][0]) < 1e-3 for p in col), f'{MODULE}: pads 41 to 44 are not in one column')
        need(col[0]['c'][1] > col[1]['c'][1] > col[2]['c'][1] > col[3]['c'][1], f'{MODULE}: pads 41 to 44 do not run toward -y')
        self.mx = col[0]['box'][2]               # the column's outer ends, toward J301
        need(self.mx < self.mp_lb['box'][0] - 1.8, f'{MODULE}: pads 41 to 44 end {self.mp_lb["box"][0] - self.mx:.2f} mm from {CONNECTOR}; at least 1.8 mm is needed for the turn')
        need(abs(pads['45']['c'][1] - pads['46']['c'][1]) < 1e-3 and pads['46']['c'][0] < pads['45']['c'][0] < col[0]['c'][0],
             f'{MODULE}: pads 45 and 46 are not on the edge round the corner from pad 44')
        self.my = pads['45']['box'][1]           # pads 45 and 46: their outer ends, toward -y
        self.u_edge = pads['45']['c'][1]         # the module's edge crosses these pads at about their centres (castellations)
        need(self.my < pads['44']['box'][1] - 1.0, f'{MODULE}: pads 45 and 46 do not end above pad 44')
        need(pads['41']['c'][1] > self.y_even and pads['44']['c'][1] < self.y_odd,
             f'{MODULE}: pads 41 to 44 no longer straddle {CONNECTOR} in y; the turn was drawn for that')

    def _slot(self):
        """The camera slot's edge under the even row, and its corner on the module side."""
        x0, x1 = self.sig['30']['c'][0], self.sig['2']['c'][0]
        ys = []
        for g in self.edges:
            c = list(g.coords)
            for a, b in zip(c, c[1:]):
                if abs(a[1] - b[1]) < 1e-6 and min(a[0], b[0]) <= x1 and max(a[0], b[0]) >= x0 and self.even_out < a[1] < self.even_out + 4:
                    ys.append((a[1], min(a[0], b[0]), max(a[0], b[0])))
        need(ys, f'no horizontal board edge within 4 mm beyond the even row of {CONNECTOR}: where is the camera slot?')
        self.slot_y, sx0, sx1 = min(ys)
        # the slot's two sides: the vertical edges that start just below that edge
        xs = []
        for g in self.edges:
            c = list(g.coords)
            for a, b in zip(c, c[1:]):
                if abs(a[0] - b[0]) < 1e-6 and min(a[1], b[1]) < self.slot_y + 1.5 and max(a[1], b[1]) > self.slot_y + 1.5:
                    xs.append(a[0])
        left = [x for x in xs if x < sx0 + 1e-6]
        right = [x for x in xs if x > sx1 - 1e-6]
        need(left and right, 'the camera slot has no vertical sides below its connector-side edge')
        self.slot_x0, self.slot_x1 = max(left), min(right)
        self.slot_r = sx0 - self.slot_x0         # corner radius, 0 for a square corner
        need(0 <= self.slot_r < 1.6, f'camera slot: corner radius reads {self.slot_r:.3f} mm')
        need(self.slot_x0 > self.mx + 1.5, 'camera slot: its module-side edge is under the module pads')


# ---- the plan ----------------------------------------------------------------------------------------------
class Plan:
    """Tracks, vias and the rule area, computed from Found. Nothing here touches the board."""

    def __init__(self, f, nets_wanted, allow_partial=False):
        self.f = f
        self.tracks = []          # dict(net, pts, w, tag)
        self.vias = []            # dict(net, at, tag)
        self.notes = []
        self.joined = {}          # net -> the pad of another part an escape already ends on
        self.partial = False
        self.beside = None
        self.wanted = nets_wanted
        self.allow_partial = allow_partial
        self.build()

    def add(self, net, pts, w, tag):
        pts = clean(pts)
        need(len(pts) >= 2, f'{tag}: empty track')
        need(is_45(pts), f'{tag}: a segment is not at a multiple of 45 degrees: {[(round(x, 4), round(y, 4)) for x, y in pts]}')
        self.tracks.append(dict(net=net, pts=pts, w=w, tag=tag))
        return pts

    def via(self, net, at, tag):
        self.vias.append(dict(net=net, at=(float(at[0]), float(at[1])), tag=tag))

    def free(self, pts, w, net):
        """True if a track along pts keeps the ordinary clearance from every other part's pads and from the board edge."""
        g = copper(pts, w)
        if g.distance(self.f.edge_geom) < self.f.edge_clear + EDGE_MARGIN:
            return False
        return all(o['net'] == net or g.distance(box(*o['box'])) >= CLR + 0.01 for o in self.f.others)

    def north(self, n, net, y_esc):
        """An odd-row pad's escape: straight up, into a pad of its own net if one stands there, else as far as is free."""
        f = self.f
        x, y0 = f.sig[str(n)]['c']
        reach = SIG_W / 2 + CLR + 0.02
        ahead = [o for o in f.others if o['box'][0] - reach < x < o['box'][2] + reach and o['box'][3] < y0 and o['box'][3] > y_esc - 1.5]
        ahead.sort(key=lambda o: -o['box'][3])                      # nearest first
        y_end, joined = y_esc, None
        for o in ahead:
            if o['net'] == net and o['box'][0] + SIG_W / 2 <= x <= o['box'][2] - SIG_W / 2 and o['box'][3] > y_esc - 0.8:
                y_end, joined = max(o['box'][3] - 0.2, (o['box'][1] + o['box'][3]) / 2), o['ref']
            elif o['net'] != net:
                y_end = max(y_end, o['box'][3] + reach)
            break
        need(y0 - y_end >= 0.45, f'{CONNECTOR} pad {n}: no room to leave the pad northward')
        self.add(net, [(x, y0), (x, y_end)], SIG_W, f'{CONNECTOR}.{n} escape' + (f' into {joined}' if joined else ''))
        if not joined:
            self.escapes[net] = (x, y_end)
        else:
            self.joined[net] = joined

    def build(self):
        f = self.f
        S = f.sig
        p = NECK_W + NECK_GAP                    # pitch of necked tracks
        x = lambda n: S[str(n)]['c'][0]
        net = lambda n: self.wanted[str(n)]
        gnd = 'GND'

        # ---- lanes in the channel: four at 0.127/0.127, centred between the pad rows -----------------
        room = f.even_in - f.odd_in
        need(room >= 4 * NECK_W + 5 * NECK_GAP - EPS, f'channel is {room:.3f} mm: four tracks at {NECK_W}/{NECK_GAP} need {4 * NECK_W + 5 * NECK_GAP:.3f}')
        ya = f.yc - 1.5 * p
        lane_y = [ya + i * p for i in range(5)]                     # A, B, C, D and E (E: beside the hold-down)
        need(lane_y[4] - NECK_W / 2 - (lane_y[3] + NECK_W / 2) >= NECK_GAP - EPS, 'lane E too close to lane D')
        need(f.mp_lb['box'][1] - 0.02 <= lane_y[4] + NECK_W / 2 and lane_y[4] < f.mp_lb['c'][1] + 0.01, 'lane E does not run along the inner end of the hold-down pad')

        # ---- lanes in the strip, toward the module: under the hold-down pad -----------------------
        y1 = f.mp_lb['box'][3] + NECK_GAP + 0.003 + NECK_W / 2
        need(y1 - NECK_W / 2 - f.even_out >= NECK_GAP - EPS, 'strip lane 1 too close to the even pads')
        limit = f.slot_y - f.edge_clear - EDGE_MARGIN                # copper may reach this y
        slack = limit - (y1 + 3 * p + NECK_W / 2)                    # with the two pairs only NECK_GAP apart
        self.slot_shift_needed = max(0.0, -slack)
        if slack < -EPS:
            two = limit - (y1 + p + NECK_W / 2)
            msg = (f'THE STRIP IS TOO NARROW. Between the hold-down pad of {CONNECTOR} (y {f.mp_lb["box"][3]:.3f}) and the slot edge '
                   f'(y {f.slot_y:.3f}, copper kept {f.edge_clear:.2f} mm back) four {NECK_W} mm tracks need {4 * NECK_W + 4 * NECK_GAP:.3f} mm '
                   f'and there is {limit - f.mp_lb["box"][3]:.3f} mm. The slot edge must be at y >= {f.slot_y - slack:.3f}, '
                   f'{-slack:.3f} mm further from the pads. In tools/build_p4_placement_preview.py set '
                   f'SLOT_TOWARD_CONNECTOR, SLOT_AWAY = 0.9, 1.3 (now 1.4, 1.3): the edge moves 0.5 mm.')
            if not self.allow_partial:
                raise Stop(msg)
            need(two >= -EPS, 'not even the clock pair fits in the strip')
            self.partial = True
            self.notes.append(msg + ' --partial: CSI_D0_P and CSI_D0_N are NOT routed.')
            slack = 0.0
        sep = min(PAIR_SEP_MAX, NECK_GAP + slack)                    # gap between the clock pair and the D0 pair
        q = NECK_W + sep
        offs = [0.0, p] if self.partial else [0.0, p, p + q, 2 * p + q]
        self.pair_sep = sep

        # ---- the column in front of the module pads ---------------------------------------------------
        x3 = f.mx + 0.16 + NECK_W / 2                               # D0_P passes pad 41's end here
        xk1 = x3 + p + q                                            # CK_N (outermost)
        gke = NECK_GAP
        xe_min = xk1 + NECK_W / 2 + gke + NECK_W / 2
        spare = (f.mp_lt['box'][0] - CLR - NECK_W / 2) - (xe_min + 4 * p)
        widen = (PAIR_W + PAIR_GAP) - p + (PAIR_W - NECK_W) / 2 + PAIR_W / 2      # the widened pair's outer edge beyond the necked centre line
        for o in f.others:                                          # a part standing beside the pair north of the connector
            if o['box'][0] > xe_min + 4 * p and o['box'][0] < f.mp_lt['box'][2] and f.my < o['box'][3] and o['box'][1] < f.mp_lt['box'][1]:
                spare = min(spare, o['box'][0] - CLR - 0.02 - widen - (xe_min + 4 * p))
                self.beside = o
        need(spare >= -EPS, f'no room between the module pads and {CONNECTOR} for the seven tracks that pass there ({spare:.3f} mm short)')
        gke += min(0.123, spare)                                    # ground beside the clock pair: up to 0.25 mm away
        xe = xk1 + NECK_W / 2 + gke + NECK_W / 2
        xa = xe + 4 * p
        self.col = dict(x3=x3, xk1=xk1, xe=xe, xa=xa)

        # ---- strip bundle: clock (and D0) --------------------------------------------------------------
        d1 = CHAMFER
        ref = [(x(18), y1), (xk1 + d1, y1), (xk1, y1 - d1), (xk1, y1 - d1 - 1.0)]
        ends = {'18': '44', '16': '43', '12': '42', '10': '41'}
        order = ['18', '16'] if self.partial else ['18', '16', '12', '10']
        made = {}
        for i, n in enumerate(order):
            o = offs[i]
            lane = offset_path(ref, o)
            yl = y1 + o
            need(abs(lane[0][1] - yl) < 1e-6, 'strip lane offset is off')
            xn = x(int(n))
            pts = [(xn, f.y_even), (xn, yl - CHAMFER), (xn - CHAMFER, yl), lane[1]]
            tgt = f.m[ends[n]]
            ty = tgt['c'][1]
            run = IN_PAD / math.sqrt(2)
            if i == 0:                                              # CK_N: vertical, then one diagonal into the pad
                yv_end = ty + (xk1 - f.mx)
                need(lane[2][1] > yv_end + 0.05, f'pad {n}: no vertical run left in front of the module')
                pts += [lane[2], (xk1, yv_end), (f.mx, ty), (f.mx - run, ty - run)]
            elif i == 1:                                            # CK_P: vertical, then square into the pad; the height trims the pair
                xv = xk1 - o
                room = (tgt['box'][3] - tgt['box'][1]) / 2 - NECK_W / 2 - 0.1
                e = max(-room, min(room, length(made['18']) - length(pts + [lane[2], (xv, ty), (f.mx - IN_PAD, ty)])))
                # e > 0: CK_P is the shorter, so its vertical runs e further (toward -y) before it turns into the pad
                pts += [lane[2], (xv, ty - e), (f.mx - IN_PAD, ty - e)]
                need(lane[2][1] > ty - e + 0.05, f'pad {n}: no vertical run left in front of the module')
            elif i == 2:
                xv = xk1 - o
                yv_end = ty + (xv - f.mx)
                need(lane[2][1] > yv_end + 0.05, f'pad {n}: no vertical run left in front of the module')
                pts += [lane[2], (xv, yv_end), (f.mx, ty), (f.mx - IN_PAD, ty)]
            else:
                ye = lane[1][1] - (lane[1][0] - f.mx)              # where the diagonal meets the pad's end
                need(tgt['box'][1] + 0.1 < ye < tgt['box'][3] - 0.1, f'pad {n}: the diagonal meets pad {ends[n]} at y {ye:.3f}, outside it')
                pts += [(f.mx, ye), (f.mx - run, ye - run)]
            made[n] = self.add(net(n), pts, NECK_W, f'{CONNECTOR}.{n} to {MODULE}.{ends[n]}')
        self.strip_y = [y1 + o for o in offs]

        # ---- channel bundle: DATA2 pair, ground of pad 26, CLKIN, ground of the hold-down ---------------
        ka = CHAMFER
        yn = f.mp_lt['box'][1] - 0.25                               # the neck ends here, north of the hold-down
        refa = [(x(22), ya), (xa + ka, ya), (xa, ya - ka), (xa, yn)]
        lanes = [offset_path(refa, i * p) for i in range(5)]
        # the two vias at the head of the three-track group
        xv = xe - 0.01
        r_keep = VIA_D / 2 + CLR + NECK_W / 2 + 0.005               # a necked track's centre line from a via's centre
        ck_n_end = f.m['44']['c'][1] + (xk1 - f.mx)                 # CK_N's diagonal: x - y = const
        k_ck = xk1 - ck_n_end
        dxe = r_keep + 0.005                                        # how far E steps aside
        a_wrap = max(0.05, r_keep * math.sqrt(2) - dxe)
        x_e2 = xv - dxe
        yv_d = min(xv - k_ck - r_keep * math.sqrt(2),               # CLKIN via clear of CK_N's diagonal
                   x_e2 - a_wrap - k_ck - (NECK_W + CLR) * math.sqrt(2)) - 0.02       # E's detour clear of it too
        need(yv_d < yn + 0.2, 'the CLKIN via does not come north of the hold-down pad')
        yv_g = yv_d - (VIA_D + CLR + 0.05)
        self.v_clk, self.v_gnd = (xv, yv_d), (xv, yv_g)
        # A and B: DATA2 (the D1 lane)
        pw = PAIR_W + PAIR_GAP
        xb_w = lanes[1][3][0] + (PAIR_W - NECK_W) / 2               # B keeps its edge toward the ground track
        xa_w = xb_w + pw
        jog_a, jog_b = xa_w - xa, xb_w - lanes[1][3][0]
        xc_turn = lanes[2][3][0] - CHAMFER                           # where the ground track C turns in to its via
        y_t = min(yn - 0.4,
                  xa_w - pw * math.sqrt(2) - (xv - yv_g) - (VIA_D / 2 + CLR + PAIR_W / 2 + 0.01) * math.sqrt(2),     # B clear of the ground via
                  xa_w - pw * math.sqrt(2) - (xc_turn - yv_g) - (NECK_W / 2 + CLR + PAIR_W / 2 + 0.01) * math.sqrt(2))   # and of C's turn
        t46, t45 = f.m['46'], f.m['45']
        y_h = f.my - CLR - PAIR_W / 2 - 0.05                        # B's last run, above pad 46's end
        y_wb = y_h - 0.35
        y_wa = y_wb - pw
        self.d1_param = dict(xa_w=xa_w, y_t=y_t, y_wa=y_wa, y_h=y_h, yn=yn, jog_a=jog_a, jog_b=jog_b, lanes=lanes, pw=pw)
        self.d1_tune = self._tune_d1()
        self._d1(self.d1_tune[0], True, self.d1_tune[1])

        # C: ground of pad 26, to the ground via from the east
        c = lanes[2]
        xc = c[3][0]
        self.add(gnd, [(x(26), f.y_even), (x(26), c[0][1] + CHAMFER), (x(26) - CHAMFER, c[0][1]), c[1], c[2],
                       (xc, yv_g + CHAMFER), (xc - CHAMFER, yv_g), (xv, yv_g)], NECK_W, f'{CONNECTOR}.26 to the ground via')
        # D: CLKIN to its via
        d = lanes[3]
        xd = d[3][0]
        self.add(net(28), [(x(28), f.y_even), (x(28), d[0][1] + CHAMFER), (x(28) - CHAMFER, d[0][1]), d[1], d[2],
                           (xd, yv_d + (xd - xv)), (xv, yv_d)], NECK_W, f'{CONNECTOR}.28 to the CLKIN via')
        self.via(net(28), self.v_clk, 'CLKIN via')
        # pad 30 to the hold-down beside it
        mb = f.mp_lb
        yb = (max(S['30']['box'][1], mb['box'][1]) + min(S['30']['box'][3], mb['box'][3])) / 2
        self.add(gnd, [(x(30), yb), (mb['c'][0], yb)], SIG_W, f'{CONNECTOR}.30 to the hold-down')
        # E: from the hold-down, round the CLKIN via, to the ground via
        e = lanes[4]
        ye = e[0][1]
        xs = mb['box'][0] - 0.08
        self.add(gnd, [(mb['c'][0], mb['c'][1]), (xs, mb['c'][1]), (xs - (mb['c'][1] - ye), ye), e[1], e[2],
                       (xe, yv_d + a_wrap + (xe - x_e2)), (x_e2, yv_d + a_wrap), (x_e2, yv_d - a_wrap),
                       (xv, yv_d - a_wrap - (xv - x_e2)), (xv, yv_g)], NECK_W, 'hold-down to the ground via')
        self.via(gnd, self.v_gnd, 'ground via (pads 26, 30, hold-down)')

        # ---- channel, away from the module: the ground spine --------------------------------------------
        ysp = f.yc
        mr = f.mp_rb
        spine = [(x(20), ysp), (f.mp_rt['c'][0], ysp)]
        self.add(gnd, spine, SIG_W, 'ground spine in the channel')
        for n in (20, 14, 8, 2):
            self.add(gnd, [(x(n), f.y_even), (x(n), ysp)], SIG_W, f'{CONNECTOR}.{n} to the spine')
        self.add(gnd, [(x(3), f.y_odd), (x(3), ysp)], SIG_W, f'{CONNECTOR}.3 to the spine')
        self.add(gnd, [(f.mp_rt['c'][0], f.mp_rt['c'][1]), (f.mp_rt['c'][0], ysp), (mr['c'][0], mr['c'][1])], SIG_W, 'spine to the two hold-downs')

        # ---- strip, away from the module: VCORE and XSHUTDOWN ---------------------------------------------
        for w, g in ((SIG_W, CLR), (NECK_W, NECK_GAP)):
            r1 = mr['box'][3] + g + w / 2
            r2 = r1 + w + g
            if r2 + w / 2 <= limit + EPS:
                break
        else:
            raise Stop('strip, away from the module: two tracks do not fit under the hold-down pad')
        x_out = max(f.court[2], f.slot_x1 + f.edge_clear) + 0.25     # past the flex and past the slot's side
        xd0 = mr['box'][2] + 0.3                                    # clear of the hold-down: XSHUTDOWN steps away from VCORE here
        step, drop = 0.15, 0.45
        need(x_out > xd0 + drop + 0.2, 'pin 1 end: the escapes do not reach open board')
        self.add(net(4), [(x(4), f.y_even), (x(4), r1 - CHAMFER), (x(4) + CHAMFER, r1), (xd0 + step, r1)], w, f'{CONNECTOR}.4 escape (under the connector)')
        self.add(net(4), [(xd0 + step, r1), (xd0 + drop, r1)], SIG_W, f'{CONNECTOR}.4 escape')
        self.add(net(6), [(x(6), f.y_even), (x(6), r2 - CHAMFER), (x(6) + CHAMFER, r2), (xd0, r2), (xd0 + step, r2 + step)], w,
                 f'{CONNECTOR}.6 escape (under the connector)')
        self.escapes = {}
        # VCORE: straight on into a capacitor of its own net if one stands in line, else to open board
        tgt = [o for o in f.others if o['net'] == net(4) and o['box'][1] + 0.1 <= r1 <= o['box'][3] - 0.1 and xd0 + drop < o['box'][0] < xd0 + 4]
        tgt.sort(key=lambda o: o['box'][0])
        run = [(xd0 + drop, r1), (tgt[0]['box'][0] + 0.2, r1)] if tgt else None
        if run and self.free(run, POWER_W, net(4)):
            self.add(net(4), run, POWER_W, f'{CONNECTOR}.4 escape (supply width) into {tgt[0]["ref"]}')
            self.joined[net(4)] = tgt[0]['ref']
        else:
            run = [(xd0 + drop, r1), (x_out, r1)]
            if self.free(run, POWER_W, net(4)):
                self.add(net(4), run, POWER_W, f'{CONNECTOR}.4 escape (supply width)')
                self.escapes[net(4)] = run[-1]
            else:
                self.escapes[net(4)] = run[0]
        # XSHUTDOWN: down the board beside the slot to its pull-down if that stands beyond the slot corner, else to open board
        xs = f.slot_x1 + f.edge_clear + EDGE_MARGIN + SIG_W / 2 + 0.005
        tgt = [o for o in f.others if o['net'] == net(6) and o['box'][0] > xs + 0.15 and o['box'][0] < xs + 2.5 and f.slot_y < o['box'][1] < f.slot_y + 4]
        tgt.sort(key=lambda o: o['box'][1])
        run = None
        if tgt and xs > xd0 + step:
            tx, ty = tgt[0]['box'][0] + 0.15, (tgt[0]['box'][1] + tgt[0]['box'][3]) / 2
            run = [(xd0 + step, r2 + step), (xs, r2 + (xs - xd0)), (xs, ty - (tx - xs)), (tx, ty), (tx + 0.1, ty)]
            if ty - (tx - xs) < r2 + (xs - xd0) + 0.1 or not self.free(run, SIG_W, net(6)):
                run = None
        if run:
            self.add(net(6), run, SIG_W, f'{CONNECTOR}.6 escape into {tgt[0]["ref"]}')
            self.joined[net(6)] = tgt[0]['ref']
        else:
            run = [(xd0 + step, r2 + step), (xd0 + drop, r2 + drop), (x_out, r2 + drop)]
            if self.free(run, SIG_W, net(6)):
                self.add(net(6), run, SIG_W, f'{CONNECTOR}.6 escape')
                self.escapes[net(6)] = run[-1]
            else:
                self.escapes[net(6)] = (xd0 + step, r2 + step)

        # ---- odd row: straight north to the edge of the flex; grounds to vias ---------------------------
        y_esc = f.court[1] - 0.3
        for n in (1, 5, 7, 9, 25, 27):
            if self.wanted[str(n)]:
                self.north(n, self.wanted[str(n)], y_esc)
        y_gv = f.odd_out - VIA_TO_PAD - VIA_D / 2 - 0.01
        y_mv = f.mp_lt['box'][1] - VIA_TO_PAD - VIA_D / 2 - 0.01
        # pad 23: a via up and toward pin 1 (pads 21 to 11 beside it carry nothing)
        dx = max(0.3, VIA_D / 2 + SIG_W / 2 + CLR + 0.1 - f.pitch)     # so the via clears pad 25's track
        self.add(gnd, [(x(23), f.y_odd), (x(23), y_gv + dx), (x(23) + dx, y_gv)], SIG_W, f'{CONNECTOR}.23 to its via')
        self.via(gnd, (x(23) + dx, y_gv), 'ground via (pad 23)')
        # pad 29 and the hold-down beside it: one via between them
        vx = (x(29) + f.mp_lt['c'][0]) / 2
        vy = min(y_gv, y_mv)
        self.add(gnd, [(x(29), f.y_odd), (x(29), vy + (x(29) - vx)), (vx, vy)], SIG_W, f'{CONNECTOR}.29 to its via')
        self.add(gnd, [f.mp_lt['c'], (f.mp_lt['c'][0], vy + (vx - f.mp_lt['c'][0])), (vx, vy)], SIG_W, 'hold-down to the same via')
        self.via(gnd, (vx, vy), 'ground via (pad 29, hold-down)')
        # the spine's via: north of the pin 1 hold-down
        self.add(gnd, [f.mp_rt['c'], (f.mp_rt['c'][0], y_mv)], SIG_W, 'hold-down to the spine via')
        self.via(gnd, (f.mp_rt['c'][0], y_mv), 'ground via (spine: pads 2, 3, 8, 14, 20, hold-downs)')
        # That piece of ground (the lower row's ground pins and the pin 1 end's hold-downs) had this one via, 4.4 mm
        # from its farthest pin. Two more, so the piece has three: one further north, and one where the spine comes
        # out of the channel between the two hold-downs. (Beside the first one, toward the board's edge, a via
        # would close the only way CAM_2V8 has from its capacitors to pad 1.) tools/place_p4.py keeps both places
        # free (CAMERA_FANOUT).
        at = (f.mp_rt['c'][0], y_mv - SPINE_VIA_PITCH)
        self.add(gnd, [(f.mp_rt['c'][0], y_mv), at], SPINE_VIA_LINK, 'spine via to the one north of it')
        self.via(gnd, at, 'ground via (spine, north of the first)')
        at = (max(f.mp_rt['box'][2], mr['box'][2]) + VIA_TO_PAD + VIA_D / 2 + 0.01, ysp)
        self.add(gnd, [(f.mp_rt['c'][0], ysp), at], SIG_W, 'spine out of the channel to its third via')
        self.via(gnd, at, 'ground via (spine, beyond the channel\'s pin 1 end)')

        # ---- the rule area: under the connector, and from it to the module pads ------------------------
        y_top = min(yv_g - VIA_D / 2 - 0.15, y_t - 0.05)
        y_bot = max(self.strip_y[-1], r2) + NECK_W / 2 + 0.2
        xl = f.mx - IN_PAD - 0.1
        xm = f.mp_lt['box'][0] - 0.02
        xr = xd0 + step + 0.05
        y_row = f.y_odd - 0.05                                      # the odd pads' escapes start inside the area
        self.area = [(xl, y_top), (xm, y_top), (xm, y_row), (xr, y_row), (xr, y_bot), (xl, y_bot)]

    # ---- the D1 pair (DATA2), with its length made equal -------------------------------------------------
    def _d1(self, reach, commit, rise=0.0):
        """A (pad 22 to module pad 46) and B (pad 24 to 45). A is the outer track on the way round the module's corner
        and ends on the farther pad, so B is the shorter: B runs on past its pad and comes back into the pad's side.
        reach: how far past the pad (None: B drops straight into the pad's end); rise: B comes back that much nearer
        the pad's end. Returns (length A, length B)."""
        f, q = self.f, self.d1_param
        x = lambda n: f.sig[str(n)]['c'][0]
        la, lb = q['lanes'][0], q['lanes'][1]
        pw, xa_w, y_t, y_wa, y_h, yn = q['pw'], q['xa_w'], q['y_t'], q['y_wa'], q['y_h'], q['yn']
        t46, t45 = f.m['46'], f.m['45']
        xda = t46['c'][0]
        k = CHAMFER
        neck_a = [(x(22), f.y_even), (x(22), la[0][1] + CHAMFER), (x(22) - CHAMFER, la[0][1]), la[1], la[2], la[3]]
        neck_b = [(x(24), f.y_even), (x(24), lb[0][1] + CHAMFER), (x(24) - CHAMFER, lb[0][1]), lb[1], lb[2], lb[3]]
        # A steps out first, then both widen at y_wide: B must not widen while A is still beside it at the neck pitch
        y_wide = yn - abs(q['jog_a']) - 0.05
        step_a = [la[3], (xa_w, yn - abs(q['jog_a'])), (xa_w, y_wide)]
        step_b = [lb[3], (lb[3][0], y_wide + abs(q['jog_b'])), (xa_w - pw, y_wide)]
        need(y_t < y_wide - 0.3, 'CSI_D1: no straight run left after the pair widens')
        ka = 0.3                                                      # A's last turn: wide enough for B to turn inside it
        wa = [(xa_w, y_wide), (xa_w, y_t), (xa_w - (y_t - y_wa), y_wa), (xda + ka, y_wa), (xda, y_wa + ka), (xda, f.my + IN_PAD)]
        wb_ref = offset_path(wa, pw)                                  # B beside A, round A's last turn as well
        xdb, y_wb = wb_ref[4][0], wb_ref[3][1]
        wb = wb_ref[:5]
        need(y_h - k > wb_ref[4][1] + 0.02, 'CSI_D1_N: no room for its last turn above the module pads')
        if reach is None:                                             # along above pad 46, then down into pad 45's end
            xeb = t45['c'][0]
            wb += [(xdb, y_h - k), (xdb + k, y_h), (xeb - k, y_h), (xeb, y_h + k), (xeb, f.my + IN_PAD)]
        else:                                                         # on past pad 45, down, and back into its side
            ys = (f.my + f.u_edge) / 2 - rise                         # the part of the pad that shows beyond the module
            kc = (ys - y_h) / 2                                       # the turn-back is two diagonals, no run parallel to A's last one
            need(kc > 0.12, 'CSI_D1_N: no room to come back into the side of pad 45')
            xh = t45['box'][2] + 0.1 + kc + reach
            wb += [(xdb, y_h - k), (xdb + k, y_h), (xh - kc, y_h), (xh, y_h + kc), (xh - kc, ys), (t45['box'][2] - IN_PAD, ys)]
        la_len = length(clean(neck_a)) + length(clean(step_a)) + length(clean(wa))
        lb_len = length(clean(neck_b)) + length(clean(step_b)) + length(clean(wb))
        if commit:
            na, nb = self.wanted['22'], self.wanted['24']
            self.add(na, neck_a, NECK_W, f'{CONNECTOR}.22 to {MODULE}.46 (neck)')
            self.add(nb, neck_b, NECK_W, f'{CONNECTOR}.24 to {MODULE}.45 (neck)')
            self.add(na, step_a, NECK_W, f'{CONNECTOR}.22 to {MODULE}.46 (step)')
            self.add(nb, step_b, NECK_W, f'{CONNECTOR}.24 to {MODULE}.45 (step)')
            self.add(na, wa, PAIR_W, f'{CONNECTOR}.22 to {MODULE}.46')
            self.add(nb, wb, PAIR_W, f'{CONNECTOR}.24 to {MODULE}.45')
        return la_len, lb_len

    def _tune_d1(self):
        """(reach, rise) for B so that the two tracks are equal; (None, 0) if B is not the shorter."""
        f = self.f
        la, lb = self._d1(None, False)
        if la - lb <= 0.02:
            return None, 0.0
        la, lb = self._d1(0.0, False)
        if la - lb > 0:                                               # run further past the pad
            lo, hi = 0.0, 1.6
            for _ in range(40):
                m = (lo + hi) / 2
                a2, b2 = self._d1(m, False)
                lo, hi = (m, hi) if a2 - b2 > 0 else (lo, m)
            return hi, 0.0
        top = (f.u_edge - f.my) / 2 - PAIR_W / 2 - 0.05               # come back nearer the pad's end instead
        lo, hi = 0.0, top
        for _ in range(40):
            m = (lo + hi) / 2
            a2, b2 = self._d1(0.0, False, m)
            lo, hi = (lo, m) if a2 - b2 > 0 else (m, hi)
        return 0.0, lo


# ---- checking the plan against the board ---------------------------------------------------------------
def copper(pts, w):
    return LineString(pts).buffer(w / 2, quad_segs=16)


class Check:
    """Every new item against everything near it, with the figures the DRC uses."""

    def __init__(self, f, plan, removed):
        self.f, self.plan = f, plan
        self.area = Polygon(plan.area)
        self.items = []           # (shape, net, kind, tag, in_area, pair)
        self.problems = []
        self.worst = {}
        board = f.board
        pair_of = {}
        for name, (a, b) in PAIRS.items():
            pair_of[plan.wanted[a]] = pair_of[plan.wanted[b]] = name
        self.pair_of = pair_of
        new = []
        for t in plan.tracks:
            for a, b in zip(t['pts'], t['pts'][1:]):
                g = copper([a, b], t['w'])
                new.append((g, t['net'], 'track', t['tag'], g.intersects(self.area)))
        for v in plan.vias:
            g = Point(v['at']).buffer(VIA_D / 2, quad_segs=24)
            new.append((g, v['net'], 'via', v['tag'], g.intersects(self.area)))
        self.new = new
        old = []
        reach = unary_union([g for g, *_ in new]).buffer(1.5)
        for fp in board.GetFootprints():
            for pad in fp.Pads():
                b = f.pad_box(pad)
                g = box(*b)
                if not g.intersects(reach):
                    continue
                front = pad.IsOnLayer(pcbnew.F_Cu)
                through = pad.GetDrillSize().x > 0
                old.append((g, pad.GetNetname(), 'pad' if front or through else 'pad-other-layer', f'{fp.GetReference()}.{pad.GetNumber()}', g.intersects(self.area),
                            (pad.GetDrillSize().x / 1e6, f.xy(pad.GetPosition())) if through else None))
        for t in board.GetTracks():
            if t.m_Uuid.AsString() in removed:
                continue
            if t.GetClass() == 'PCB_VIA':
                c = f.xy(t.GetPosition())
                g = Point(c).buffer(t.GetWidth(pcbnew.F_Cu) / 2e6, quad_segs=24)
                if g.intersects(reach):
                    old.append((g, t.GetNetname(), 'via', 'existing via', g.intersects(self.area), (t.GetDrill() / 1e6, c)))
            elif t.GetLayer() == pcbnew.F_Cu:
                g = copper([f.xy(t.GetStart()), f.xy(t.GetEnd())], t.GetWidth() / 1e6)
                if g.intersects(reach):
                    old.append((g, t.GetNetname(), 'track', 'existing track', g.intersects(self.area), None))
        self.old = old
        self.run()

    def wanted(self, a, b):
        """Clearance between two copper items of different nets."""
        (ga, na, ka, ta, ia), (gb, nb, kb, tb, ib) = a[:5], b[:5]
        both_in = ia and ib
        base = NECK_GAP if both_in else CLR
        pa, pb = self.pair_of.get(na), self.pair_of.get(nb)
        if not both_in and ka == 'track' and kb == 'track' and (pa or pb) and 'GND' not in (na, nb):
            if pa != pb:
                return TO_OTHERS
            return min(PAIR_GAP, CLR)
        return base

    def note(self, key, d, what):
        if key not in self.worst or d < self.worst[key][0]:
            self.worst[key] = (d, what)

    def run(self):
        f = self.f
        new, old = self.new, self.old
        for i, a in enumerate(new):
            for b in new[i + 1:]:
                if a[1] == b[1]:
                    continue
                d = a[0].distance(b[0])
                w = self.wanted(a, b)
                self.note('new copper to new copper', d - w, f'{a[3]} / {b[3]}: {d:.3f} (needs {w:.3f})')
                if d < w - 2e-4:
                    self.problems.append(f'{a[3]} ({a[1]}) is {d:.3f} mm from {b[3]} ({b[1]}); {w:.3f} needed')
            for b in old:
                if b[2] == 'pad-other-layer' and a[2] != 'via':
                    continue
                if a[1] == b[1]:
                    continue
                d = a[0].distance(b[0])
                w = self.wanted(a, b)
                self.note('new copper to pads and old copper', d - w, f'{a[3]} / {b[3]}: {d:.3f} (needs {w:.3f})')
                if d < w - 2e-4:
                    self.problems.append(f'{a[3]} ({a[1]}) is {d:.3f} mm from {b[3]} ({b[1]}); {w:.3f} needed')
            d = a[0].distance(f.edge_geom)
            self.note('new copper to the board edge', d - f.edge_clear, f'{a[3]}: {d:.3f} (needs {f.edge_clear:.3f})')
            if d < f.edge_clear - 2e-4:
                self.problems.append(f'{a[3]} ({a[1]}) is {d:.3f} mm from the board edge; {f.edge_clear:.3f} needed')
        # same-net track on a foreign pad is caught above; a track must also END on something
        holes = [(Point(v['at']).buffer(VIA_DRILL / 2), v['net'], v['tag']) for v in self.plan.vias]
        for i, (h, n, tag) in enumerate(holes):
            for h2, n2, tag2 in holes[i + 1:]:
                d = h.distance(h2)
                if d < f.hole_to_hole - 2e-4:
                    self.problems.append(f'{tag}: hole {d:.3f} mm from the hole of {tag2}; {f.hole_to_hole:.3f} needed')
            for b in old:
                if b[5]:
                    d = h.distance(Point(b[5][1]).buffer(b[5][0] / 2))
                    if d < f.hole_to_hole - 2e-4:
                        self.problems.append(f'{tag}: hole {d:.3f} mm from the hole of {b[3]}; {f.hole_to_hole:.3f} needed')
            for a in self.new + old:
                if a[1] != n and a[2] != 'pad-other-layer':
                    d = h.distance(a[0])
                    if d < f.hole_clear - 2e-4:
                        self.problems.append(f'{tag}: hole {d:.3f} mm from {a[3]}; {f.hole_clear:.3f} needed')
        for v in self.plan.vias:
            for m in list(f.sig.values()) + f.mp:
                d = Point(v['at']).buffer(VIA_D / 2).distance(box(*m['box']))
                self.note('via to a connector pad', d - 0.3, f'{v["tag"]}: {d:.3f}')
                if d < 0.3:
                    self.problems.append(f'{v["tag"]}: only {d:.3f} mm from a pad of {CONNECTOR}')


# ---- writing the board ------------------------------------------------------------------------------------
def corner_box(f, plan):
    xs = [p[0] for t in plan.tracks for p in t['pts']] + [v['at'][0] for v in plan.vias]
    ys = [p[1] for t in plan.tracks for p in t['pts']] + [v['at'][1] for v in plan.vias]
    return min(xs) - 0.5, min(ys) - 0.5, max(xs) + 0.5, max(ys) + 0.5


def earlier(f, nets, cbox):
    """Tracks and vias already on the fan-out's nets inside the camera corner: they are replaced."""
    out = []
    g = box(*cbox)
    for t in f.board.GetTracks():
        if t.GetNetname() not in nets:
            continue
        if t.GetClass() == 'PCB_VIA':
            inside = g.contains(Point(f.xy(t.GetPosition())))
        else:
            inside = g.contains(Point(f.xy(t.GetStart()))) and g.contains(Point(f.xy(t.GetEnd())))
        if inside:
            out.append(t)
    return out


def split_at(pts, area):
    """A polyline cut where it crosses the rule area's outline, so that a piece is inside or outside, not both."""
    out, cur = [], [pts[0]]
    ring = area.exterior
    for a, b in zip(pts, pts[1:]):
        seg = LineString([a, b])
        hit = seg.intersection(ring)
        cuts = []
        if not hit.is_empty:
            for g in getattr(hit, 'geoms', [hit]):
                if g.geom_type == 'Point':
                    d = seg.project(g)
                    if 1e-4 < d < seg.length - 1e-4:
                        cuts.append(d)
        for d in sorted(cuts):
            c = seg.interpolate(d)
            c = (round(c.x, 6), round(c.y, 6))
            cur.append(c)
            out.append(cur)
            cur = [c]
        cur.append(b)
    out.append(cur)
    return out


def write(f, plan, removed):
    board = f.board
    P = lambda p: pcbnew.VECTOR2I(mm(p[0] + f.ox), mm(p[1] + f.oy))
    for t in removed:
        board.Remove(t)
    for z in list(board.Zones()):
        if z.GetIsRuleArea() and z.GetZoneName() in (AREA_NAME, FILL_AREA_NAME):
            board.Remove(z)
    area = Polygon(plan.area)
    count = 0
    for t in plan.tracks:
        code = board.FindNet(t['net'])
        need(code is not None, f'net {t["net"]} is not on the board')
        for piece in split_at(t['pts'], area):
            for a, b in zip(piece, piece[1:]):
                s = pcbnew.PCB_TRACK(board)
                s.SetStart(P(a))
                s.SetEnd(P(b))
                s.SetWidth(mm(t['w']))
                s.SetLayer(pcbnew.F_Cu)
                s.SetNet(code)
                s.SetLocked(True)
                board.Add(s)
                count += 1
    for v in plan.vias:
        code = board.FindNet(v['net'])
        need(code is not None, f'net {v["net"]} is not on the board')
        s = pcbnew.PCB_VIA(board)
        s.SetViaType(pcbnew.VIATYPE_THROUGH)
        s.SetPosition(P(v['at']))
        s.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        s.SetWidth(pcbnew.F_Cu, mm(VIA_D))
        s.SetDrill(mm(VIA_DRILL))
        s.SetNet(code)
        s.SetLocked(True)
        board.Add(s)
    # Two rule areas with one outline: "camera_neck" forbids nothing and only gives the three rules a place to apply;
    # "camera_no_fill" keeps the ground fill out from under and beside the connector (fab-rules.json, fine_pitch).
    # One area doing both drew a false "items not allowed" for the whole front fill from KiCad 10.0.8's DRC (tried).
    for name, no_fill in ((AREA_NAME, False), (FILL_AREA_NAME, True)):
        z = pcbnew.ZONE(board)
        ls = pcbnew.LSET()
        ls.AddLayer(pcbnew.F_Cu)
        z.SetLayerSet(ls)
        z.SetIsRuleArea(True)
        z.SetZoneName(name)
        z.SetDoNotAllowZoneFills(no_fill)
        z.SetDoNotAllowTracks(False)
        z.SetDoNotAllowVias(False)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowFootprints(False)
        for p in plan.area:
            z.AppendCorner(P(p), -1)
        board.Add(z)
    return count


def move_slot_edge(f, shift):
    """For trying the proposal on a copy: move the slot's connector-side edge away from the connector by shift mm."""
    board = f.board
    y_page = f.slot_y + f.oy
    moved = 0
    for d in board.GetDrawings():
        if d.GetClass() != 'PCB_SHAPE' or d.GetLayer() != pcbnew.Edge_Cuts:
            continue
        a, b = d.GetStart(), d.GetEnd()
        ax, ay, bx, by = a.x / 1e6, a.y / 1e6, b.x / 1e6, b.y / 1e6
        inx = lambda v: f.slot_x0 + f.ox - 1e-3 <= v <= f.slot_x1 + f.ox + 1e-3
        if not (inx(ax) and inx(bx)):
            continue
        t = d.GetShape()
        top = lambda v: abs(v - y_page) < 1e-3
        if t == pcbnew.SHAPE_T_SEGMENT and top(ay) and top(by):
            d.Move(pcbnew.VECTOR2I(0, mm(shift)))
            moved += 1
        elif t == pcbnew.SHAPE_T_ARC and min(ay, by) < y_page + f.slot_r + 1e-3 and (top(ay) or top(by)):
            d.Move(pcbnew.VECTOR2I(0, mm(shift)))
            moved += 1
        elif t == pcbnew.SHAPE_T_SEGMENT and abs(ax - bx) < 1e-6:
            if abs(ay - (y_page + f.slot_r)) < 1e-3:
                d.SetStart(pcbnew.VECTOR2I(a.x, a.y + mm(shift)))
                moved += 1
            elif abs(by - (y_page + f.slot_r)) < 1e-3:
                d.SetEnd(pcbnew.VECTOR2I(b.x, b.y + mm(shift)))
                moved += 1
    need(moved == (5 if f.slot_r > 1e-6 else 3), f'--try-slot-shift: expected to move 5 outline pieces of the slot, moved {moved}')


# ---- reading the circuit file ------------------------------------------------------------------------------
def circuit_nets(path):
    data = json.loads(Path(path).read_text())
    part = next(p for p in data['parts'] if p['ref'] == CONNECTOR)
    return {pin['pad']: pin['net'] for pin in part['pins']}


def wanted_nets(f, circuit, sync):
    """The net each J301 pad must carry: the circuit file's, checked against the module and against the board."""
    want = {}
    for n in range(1, 31):
        want[str(n)] = circuit.get(str(n)) if circuit else None
    if not circuit:
        want = {n: (p['net'] if p['net'] and not p['net'].startswith('unconnected-') else None) for n, p in f.sig.items()}
    for a, b in CSI_ROUTE.items():
        need(want[a] == f.m[b]['net'],
             f'{CONNECTOR} pad {a} carries {want[a]} in the circuit file but its track ends on {MODULE} pad {b}, which is {f.m[b]["net"]}. '
             f'This fan-out needs pad 10 = CSI_D0_N and pad 12 = CSI_D0_P (the DATA1 pair exchanged), the clock and DATA2 true.')
    for n in (2, 8, 14, 20, 26, 30, 3, 23, 29):
        need(want[str(n)] == 'GND', f'{CONNECTOR} pad {n} is not GND in the circuit file')
    need(all(want[str(n)] for n in (4, 6, 28)), f'{CONNECTOR} pads 4, 6 and 28 must carry nets')
    stale = []
    for n, p in f.sig.items():
        have = p['net'] if p['net'] and not p['net'].startswith('unconnected-') else None
        if have != want[n]:
            stale.append((n, have, want[n]))
    if stale:
        text = ', '.join(f'pad {n}: board {h}, circuit {w}' for n, h, w in stale)
        need(sync, f'the board is older than the circuit file ({text}). Rebuild the board (tools/build_p4_board.py), '
                   f'or pass --sync-j301-nets to set these pads on the output from the circuit file.')
        for n, h, w in stale:
            code = f.board.FindNet(w) if w else None
            need(w is None or code is not None, f'net {w} is not on the board')
            if code is not None:
                f.sig[n]['pad'].SetNet(code)
            f.sig[n]['net'] = w
    return want, stale


# ---- report ------------------------------------------------------------------------------------------------
def report(f, plan, chk, out=print):
    out(f'{CONNECTOR} at ({f.xy(f.j.GetPosition())[0]:.3f}, {f.xy(f.j.GetPosition())[1]:.3f}); {MODULE} pads 41-44 end at x {f.mx:.3f}, pads 45-46 at y {f.my:.3f}')
    out(f'camera slot: connector-side edge y {f.slot_y:.3f} ({f.slot_y - f.even_out:.3f} mm from the even pads), sides x {f.slot_x0:.3f} and {f.slot_x1:.3f}, corner R{f.slot_r:.2f}')
    out(f'strip lanes toward the module at y {", ".join(f"{y:.4f}" for y in plan.strip_y)}; the two pairs {plan.pair_sep:.3f} mm apart there; '
        f'copper to the slot edge {f.slot_y - (plan.strip_y[-1] + NECK_W / 2):.3f} mm')
    by_net = {}
    for t in plan.tracks:
        by_net.setdefault(t['net'], []).append(t)
    out('')
    out('ROUTES (front-view board coordinates, mm)')
    lengths = {}
    for netname in sorted(by_net, key=lambda n: (n == 'GND', n)):
        total = sum(length(t['pts']) for t in by_net[netname])
        lengths[netname] = total
        vias = [v for v in plan.vias if v['net'] == netname]
        out(f'  {netname}: {total:.3f} mm in {len(by_net[netname])} piece(s), {len(vias)} via(s)')
        for t in by_net[netname]:
            pts = ' '.join(f'({x:.3f},{y:.3f})' for x, y in t['pts'])
            out(f'      {t["tag"]}: w {t["w"]:.3f}, {length(t["pts"]):.3f} mm: {pts}')
        for v in vias:
            out(f'      via {VIA_D}/{VIA_DRILL} at ({v["at"][0]:.3f},{v["at"][1]:.3f}): {v["tag"]}')
    out('')
    out('PAIRS (length from the centre of the J301 pad to 0.25 mm inside the module pad)')
    skew = {}
    for name, (a, b) in PAIRS.items():
        na, nb = plan.wanted[a], plan.wanted[b]
        if na not in lengths or nb not in lengths:
            out(f'  {name}: NOT ROUTED')
            continue
        la, lb = lengths[na], lengths[nb]
        neck = sum(length(t['pts']) for t in by_net[na] if abs(t['w'] - NECK_W) < 1e-6)
        skew[name] = abs(la - lb)
        out(f'  {name}: {na} {la:.3f} mm, {nb} {lb:.3f} mm, difference {abs(la - lb):.3f} mm; necked ({NECK_W}/{NECK_GAP}) for {neck:.2f} mm of {na}')
    if len(skew) == 3:
        mean = {name: (lengths[plan.wanted[a]] + lengths[plan.wanted[b]]) / 2 for name, (a, b) in PAIRS.items()}
        out(f'  between pairs: CK {mean["CK"]:.2f}, D0 {mean["D0"]:.2f}, D1 {mean["D1"]:.2f} mm; D0 - CK {mean["D0"] - mean["CK"]:+.2f} mm, D1 - CK {mean["D1"] - mean["CK"]:+.2f} mm '
            f'(about 6 ps per mm)')
    out(f'  D1 length trim: {plan.wanted["24"]} ' + ('drops straight into pad 45' if plan.d1_tune[0] is None else
        f'runs {0.31 + plan.d1_tune[0]:.2f} mm past pad 45 and comes back into its side, {plan.d1_tune[1]:.3f} mm above the middle of the showing part') + '; CK trim: where CSI_CK_P turns into pad 43')
    out('')
    out('PICK-UP POINTS for the rest of the routing (track ends in open board, and the vias)')
    for netname, at in sorted(plan.escapes.items()):
        out(f'  {netname}: track end at ({at[0]:.3f}, {at[1]:.3f})')
    for netname, ref in sorted(plan.joined.items()):
        out(f'  {netname}: already on {ref}')
    if plan.beside:
        o = plan.beside
        out(f'  NOTE: {o["ref"]} ({o["net"]}) stands beside the D1 pair at x {o["box"][0]:.3f}; the group was drawn {CLR + 0.02:.2f} mm clear of it')
    for v in plan.vias:
        out(f'  {v["net"]}: via at ({v["at"][0]:.3f}, {v["at"][1]:.3f}) ({v["tag"]})')
    out('')
    out('KEEP CLEAR of parts (front view, x0 y0 x1 y1)')
    for name, r in keep_clear(f, plan):
        out(f'  {r[0]:.2f} {r[1]:.2f} {r[2]:.2f} {r[3]:.2f}   {name}')
    out('')
    out('TIGHTEST PLACES (margin over the required figure)')
    for key, (d, what) in sorted(chk.worst.items()):
        out(f'  {key}: {d:+.3f} mm at {what}')
    return lengths, skew


def keep_clear(f, plan):
    """Rectangles where no part may stand, with 0.5 mm round the copper (0.36 mm pair rule plus a pad's own clearance)."""
    def bb(sel, margin=0.5):
        xs, ys = [], []
        for t in plan.tracks:
            if sel(t):
                for a, b in zip(t['pts'], t['pts'][1:]):
                    g = copper([a, b], t['w']).bounds
                    xs += [g[0], g[2]]
                    ys += [g[1], g[3]]
        for v in plan.vias:
            if sel(v):
                xs += [v['at'][0] - VIA_D / 2, v['at'][0] + VIA_D / 2]
                ys += [v['at'][1] - VIA_D / 2, v['at'][1] + VIA_D / 2]
        return (min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin) if xs else None
    left = f.mp_lt['box'][0]
    out = []
    r = bb(lambda t: 'at' in t and t['at'][0] < left or 'pts' in t and max(p[0] for p in t['pts']) < f.sig['30']['c'][0] + 2.2 and min(p[0] for p in t['pts']) < left
           and min(p[1] for p in t['pts']) > f.my - 0.2)
    d1 = bb(lambda t: 'pts' in t and min(p[1] for p in t['pts']) < f.my)
    if d1 and r:
        split_x = f.mx + 0.3
        out.append(('CSI_D1 pair along the module edge to pads 45 and 46', (d1[0], d1[1], split_x, f.my + 0.1)))
        out.append(('between the module pads 41 to 44 and J301: the three pairs, CLKIN and ground vias', (split_x, d1[1], left + 0.1, max(r[3], f.slot_y))))
    elif r:
        out.append(('between the module pads 41 to 44 and J301', r))
    north = bb(lambda t: ('pts' in t and max(p[1] for p in t['pts']) <= f.y_odd + 1e-6 and min(p[0] for p in t['pts']) > left - 0.3)
               or ('at' in t and t['at'][1] < f.y_odd and t['at'][0] > left), 0.4)
    if north:
        out.append(('north of the odd row: escapes and ground vias (J301\'s own courtyard covers the flex)', (north[0], north[1], north[2], f.court[1])))
    east = bb(lambda t: 'pts' in t and max(p[0] for p in t['pts']) > f.mp_rb['box'][2] + 0.2 and min(p[1] for p in t['pts']) > f.y_even - 1e-6, 0.4)
    if east:
        out.append(('pin 1 end, beyond the slot corner: VCORE and XSHUTDOWN escapes', (f.mp_rb['box'][2], east[1], east[2], east[3])))
    return out


# ---- main ----------------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--board', type=Path, default=BOARD)
    ap.add_argument('--out', type=Path, default=None, help='where to write (default: <board>.camera.kicad_pcb beside the board)')
    ap.add_argument('--in-place', action='store_true', help='rewrite the board itself')
    ap.add_argument('--circuit', type=Path, default=CAMERA_JSON, help='camera.json, for the nets on J301 (use "none" to trust the board)')
    ap.add_argument('--sync-j301-nets', action='store_true', help='if the board is older than the circuit file, set J301\'s pad nets on the output from the circuit file')
    ap.add_argument('--try-slot-shift', type=float, default=0.0, metavar='MM',
                    help='ON A COPY ONLY: first move the slot\'s connector-side edge this far from the connector, to try the proposed mechanical change')
    ap.add_argument('--partial', action='store_true', help='if the strip cannot take four tracks, route everything except the CSI_D0 pair')
    ap.add_argument('--no-rule-file', action='store_true', help='do not write <out>.kicad_dru beside a copy')
    ap.add_argument('--json', type=Path, default=None, help='also write the routes, lengths and keep-clear rectangles here')
    a = ap.parse_args()

    global PAIR_W, PAIR_GAP
    if FAB_RULES.exists():
        try:
            d = json.loads(FAB_RULES.read_text())['design_rules']['diff100']
            PAIR_W, PAIR_GAP = float(d['width']), float(d['gap'])
        except (KeyError, ValueError, TypeError):
            pass
    board_path = a.board.resolve()
    need_out = board_path if a.in_place else (a.out.resolve() if a.out else board_path.with_name(board_path.stem + '.camera.kicad_pcb'))
    try:
        need(board_path.exists(), f'{board_path} does not exist')
        need(not (a.in_place and a.out), '--in-place and --out exclude each other')
        need(not (a.try_slot_shift and need_out == board_path), '--try-slot-shift changes the outline: it is for a copy, not for the board itself')
        board = pcbnew.LoadBoard(str(board_path))
        f = Found(board)
        if a.try_slot_shift:
            move_slot_edge(f, a.try_slot_shift)
            f = Found(board)
        circuit = None if str(a.circuit) == 'none' else circuit_nets(a.circuit)
        want, stale = wanted_nets(f, circuit, a.sync_j301_nets)
        plan = Plan(f, want, a.partial)
        plan.wanted = want
        nets = {t['net'] for t in plan.tracks} | {v['net'] for v in plan.vias}
        removed = earlier(f, nets, corner_box(f, plan))
        chk = Check(f, plan, {t.m_Uuid.AsString() for t in removed})
    except Stop as e:
        print(f'route_p4_camera: STOPPED, nothing written.\n  {e}', file=sys.stderr)
        return 2
    print(f'board {board_path}')
    if a.try_slot_shift:
        print(f'TRIAL: slot edge moved {a.try_slot_shift} mm from the connector on the output only')
    if stale:
        print('J301 pad nets set from the circuit file on the output: ' + ', '.join(f'pad {n}: {h} -> {w}' for n, h, w in stale))
    lengths, skew = report(f, plan, chk)
    for n in plan.notes:
        print('NOTE: ' + n)
    bad = list(chk.problems)
    bad += [f'pair {name}: the two tracks differ by {s:.3f} mm (limit {SKEW_MAX})' for name, s in skew.items() if s > SKEW_MAX + 1e-6]
    if bad:
        print('route_p4_camera: STOPPED, nothing written. The fan-out does not clear its surroundings:', file=sys.stderr)
        for b in bad:
            print('  ' + b, file=sys.stderr)
        return 3
    n = write(f, plan, removed)
    need_out.parent.mkdir(parents=True, exist_ok=True)
    pcbnew.SaveBoard(str(need_out), board)
    print('')
    print(f'{len(removed)} earlier tracks and vias removed; {n} track segments and {len(plan.vias)} vias added, all locked; rule areas "{AREA_NAME}" and "{FILL_AREA_NAME}" drawn')
    print(f'written: {need_out}')
    dru = board_path.with_suffix('.kicad_dru')
    if need_out != board_path and not a.no_rule_file:
        text = dru.read_text() if dru.exists() else '(version 1)\n'
        if 'camera_neck_clearance' not in text:
            text = text.rstrip('\n') + '\n' + RULES
        need_out.with_suffix('.kicad_dru').write_text(text)
        print(f'written: {need_out.with_suffix(".kicad_dru")} (the board\'s rules plus the three camera_neck rules)')
    have = dru.read_text() if dru.exists() else ''
    if 'camera_neck_clearance' not in have:
        print('')
        print(f'RULES: {dru.name} does not yet hold the three rules this fan-out needs. Until they are added the DRC reports the necked')
        print('tracks (width and clearance under 0.15 mm, pairs closer than 0.36 mm). They are:')
        print(RULES)
    if a.json:
        a.json.write_text(json.dumps(dict(
            board=str(board_path), out=str(need_out), slot_y=f.slot_y, partial=plan.partial,
            tracks=[dict(net=t['net'], width=t['w'], tag=t['tag'], length=round(length(t['pts']), 4), points=[[round(x, 4), round(y, 4)] for x, y in t['pts']]) for t in plan.tracks],
            vias=plan.vias, lengths={k: round(v, 4) for k, v in lengths.items()}, skew={k: round(v, 4) for k, v in skew.items()},
            keep_clear=[dict(name=name, rect=[round(v, 2) for v in r]) for name, r in keep_clear(f, plan)],
            pick_up={k: [round(v[0], 3), round(v[1], 3)] for k, v in plan.escapes.items()}, area=plan.area, rules=RULES), indent=1))
    return 4 if plan.partial else 0


if __name__ == '__main__':
    sys.exit(main())
