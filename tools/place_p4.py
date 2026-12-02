"""Place every part of the ESP32-P4 beta board that the mechanical design does not fix.

tools/build_p4_board.py seeds hardware/beta/p4/placement.json with the parts whose place is mechanical (dials,
switch, LED, module, camera connector, card socket, cell pads, antenna, logo) and marks them "locked". This
script computes a position and a rotation for every other part and writes them into the same file. Locked
entries are fixed inputs: they are read, treated as obstacles and written back untouched. Unlocked entries
are replaced on every run. The result depends only on the circuit files, the locked entries and the tables
below: the search is exhaustive on a lattice and the one shuffled order uses a fixed seed.

Why a script and not a drawing: the circuit files still change, and each part's "near" field says where its
author wants it. The placer turns those fields into positions the same way every time.

How it works (board coordinates: front view, origin top-left, millimetres, README):

1. Geometry. Each footprint's courtyard, pads and body are read from its file with pcbnew, the way the board
   tool does. Obstacles are kept as counters on a 0.05 mm raster, painted conservatively, so a position that
   passes here passes KiCad's courtyard check; an exact check with the real polygons runs at the end.
2. Keep-outs (the rules below) are painted first, then the locked parts.
3. Parts with a special rule go next, from small tables: the antenna's matching parts where antenna.json
   worked them out; the LED's resistors in the pocket between the dials, at the positions controls.json
   states or the nearest place where lands and bodies really clear (only there may a courtyard overlap the
   control group's); rigid groups (TEMPLATES): the buck-boost regulator with its coil and capacitors after
   TI's layout example, the orientation sensor with its capacitors; the card bus's series resistors as one
   row, with the bus's way to the socket then kept open.
4. Every other part is placed in dependency order (a part follows the part its "near" names; small parts
   before ICs, decoupling first): the legal lattice position that brings its connecting pad closest to the
   "near" pad, turned by quarter turns only, with a small pull toward the rest of its nets. Where the "near"
   pad is walled in (the module's cell side, the pads under the ASA dial) NEAR_OVERRIDE names the pad at
   the other end of the net, and a part with no legal place within 12 mm follows another pad of that net.
5. Improvement: each two-pad part is lifted and placed again, now seeing all the others, with ratsnest
   crossings in the cost; repeated in a fixed shuffled order until nothing moves.
6. Test pads last, in rows by group (TP_GROUPS), each at least 1.0 mm pad edge from any other pad.
7. Check and report: exact courtyard overlaps, edge distance, keep-outs, the iron's room beside each IC, and
   a table of every part with its distance from its "near" pad (over 3 mm is flagged, with what stands in
   the way).

Run:  python3 tools/place_p4.py                        place, check, write placement.json, print the report
      python3 tools/place_p4.py --picture DIR          also draw placement.svg and placement.png in DIR
      python3 tools/place_p4.py --picture DIR --window pocket=13,5,31,17      and a close-up of that window
      python3 tools/place_p4.py --dry-run              place and report, write nothing
      python3 tools/place_p4.py --placement FILE --circuit DIR      other inputs
"""
import argparse
import json
import math
import os
import random
import sys
from pathlib import Path

import numpy as np
import pcbnew
from shapely.geometry import Polygon

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_p4_board as board                      # circuit loader, footprint loader, the mechanical design in the front view
import build_p4_placement_preview as draft          # the third placement draft: rough blocks for the regulators, latch, RTC

SEED = 20261130
W, H = board.W, board.H
RES = 0.05                                          # raster of the obstacle maps, mm
PLANE_NETS = ('GND', '3V3')                         # carried by planes: no ratsnest pull

# ---------------------------------------------------------------------------------------------------------
# Rules, in one place
# ---------------------------------------------------------------------------------------------------------

EDGE, EDGE_TP = 1.0, 0.5                 # parts (pads and body) and test pads from the board edge
GAP = 0.25                               # between courtyards of parts placed by search (hand work; they may touch, 0.5 preferred)
GAP_IC = 1.0                             # between the courtyards of two parts with more than two pads: room to work on either
MODULE_IRON = 0.8                        # nothing within this of the module's pad row
MODULE_LOW = 1.5                         # within this only parts no taller than an 0402
ANT_AROUND, ANT_TIP = 1.0, 3.7           # parts stay this far from the antenna patch, and beyond its open tip (2 mm asked; up to the logo's box)
ANT_PADS = 1.45                          # and their pads this far: within 1.5 mm of the antenna's keep-out the router lets nothing but ground
                                         # stand (tools/route_p4_b.py, GROUND_EDGE), so a pad inside that band could not be reached. The
                                         # matching parts, which antenna.json places, and the locked cell pads are not asked.
ANT_LOW = 2.0                            # above the ground edge only 0402-height parts within this (antenna.json, keep_out)
RF_SIDE = 2.0                            # beside the feed line: room for the ground vias antenna.json lists
LANE_ROW = 1.9                           # see keepouts(), "lane beside the cell pads": an upright 0402's courtyard is 1.82 mm
RF_SIDE_CELL = 1.45                      # the same on the cell's side of the feed: those vias stand 1.0 mm from the feed's centre line, so
                                         # their lands end at 1.3 mm, and a pad keeps 0.15 mm from a via (tools/route_p4_b.py, PAD_VIA_GAP).
                                         # Between the cell's keep-out and RF_SIDE (2.0) the pocket below the module's corner was 2.25 mm
                                         # wide: one 0402 short of holding the module's 22 uF beside its 100 nF (December 2).
KNOB_R = 7.3                             # no pad within this of a knob centre (controls.json, dial notes)
HOLE_CLEAR = 0.3                         # copper from an unplated hole
LOGO_LAND, LOGO_LAND_CLEAR = 0.8, 0.5    # the logo pads' plated holes come through as 0.8 mm lands; pads keep 0.5 mm away
TP_CLEAR = 1.0                           # test pad edge to any other pad
TP_PITCH = 2.2                           # test pads in a row
FLEX_SIDE = 0.4                          # beside the camera slot and the flex
BUS_CHANNEL = (2.3, 3.4)                 # the card bus's way from its series resistors to the socket: starts this far past the row, this wide
POCKET_COPPER = 0.15                    # between lands of different nets in the pocket round the LED (the board's own clearance)
IRON_SIDE = 1.5                          # free strip wanted on at least one side of every IC
# Where the camera connector's fan-out runs (tools/route_p4_camera.py reports these; rerun it with --json after any
# change to the connector, the module or the slot): no part may stand here. Front view, x0 y0 x1 y1.
CAMERA_FANOUT = [(49.87, 14.63, 54.50, 16.30), (54.50, 14.63, 56.75, 22.84), (56.44, 17.54, 63.92, 18.64), (63.49, 20.81, 65.68, 24.57),
                 (62.80, 17.55, 63.65, 18.64), (63.85, 20.10, 64.60, 21.00)]      # the ground spine's second and third via (December 2)
NEAR_FLAG = 3.0                          # a part further than this from its "near" pad is flagged in the report
WALLED_IN = 12.0                         # no legal place within this of the "near" pad: the part follows the rest of that net instead
W_NET, NET_CAP = 0.2, 12.0               # pull toward the rest of a part's nets, per millimetre, up to this distance
W_CROSS = 0.6                            # cost of one ratsnest crossing, in millimetres

# Where a "near" pad cannot be reached, the pad at the other end of the net, with the reason.
NEAR_OVERRIDE = {
    'C202': ('U101.6', 'no room for a second 0603 by pads 85/86 (cell on one side, antenna feed on the other): bulk at the regulator output'),
    'R601': ('J101.1', 'sensors.json: at the cell end of the VCELL track if the placement can'),
    'R302': ('J301.25', 'module pad 66 is under the ASA dial: the pull-up goes to the connector end of CAM_SCL'),
    'R303': ('J301.27', 'module pad 66 is under the ASA dial: the pull-up goes to the connector end of CAM_SDA'),
    'C314': ('R302.1', 'module pad 66 is under the ASA dial: VO4 is decoupled at its pull-ups'),
    'TP310': ('R302.1', 'module pad 66 is under the ASA dial: VO4 is probed at its pull-ups'),
    'R304': ('J301.6', 'module pad 75 faces the cell: the series resistor goes to the connector end of CAM_XSHUT'),
    'TP106': ('C103.1', 'no room for a probe pad by the switch: the trigger node is probed at its capacitor'),
    # The three camera regulators all name the connector's pin 1. Each then took the nearest free ground in turn, and after the
    # buck-boost was turned (December 2) the 1.8 V one stood south of the connector and the 1.2 V one north of it, each on the far
    # side from its own pin: two supplies crossing round the connector's pin 1 end, where its control lines have to get out.
    'U302': ('C311.1', 'CAM_1V8 reaches pin 5 through C311 and C312, north of the connector: its regulator goes to that side'),
    'U303': ('C309.1', 'CAM_1V2 reaches pin 4 past C309, south-east of the connector: its regulator goes to that side'),
}

# Parts with no usable "near": the block of the placement draft they stand for (back view, converted here),
# or a point, or an offset from another part.
HINTS = {
    'U101': ('draft', 'buckboost', 0.0, 0.5),
    'Q101': ('draft', 'latch', 0.0, 3.0),            # lower than drawn: the charge pads take the board edge above it
    'U601': ('draft', 'rtc', 0.0, 0.0),
    'U103': ('rel', 'U101', 7.6, 0.0),               # the unfitted alternate regulator: beside U101, beyond its coil, never between it and its capacitors
    'J103': ('rel', 'Q101', -2.5, -5.2),             # charge pads: by the board's top edge, beside the latch FET's source
}

# Parts placed before all others that go by their "near" pad (after the hinted ones), with the reason.
FIRST = {
    'C201': 'the module\'s 22 uF: the only ground near pads 84 to 86 is the pocket below the module\'s corner, between the cell and the '
            'antenna feed, and the 0402s that share it took it first (until December 2 this capacitor stood 16.7 mm from pad 85)',
}

# Where a part aims beside its "near" pad instead of at the pad's centre: (dx, dy) from that centre, with the reason.
AIM = {
    'C201': (-1.2, 1.0, 'the vias that end the 3.3 V spine stand on the outer side of pads 84 to 86, 1.25 mm left of the pads\' centres '
                        '(tools/route_p4_power.py), and the front track from them to this capacitor runs straight down from there; hard '
                        'against the cell\'s keep-out it also leaves the 100 nF C203 its place beside it. 1.2, not 1.25: the search '
                        'lattice is 0.1 mm at this distance, and from 1.25 it lands 0.05 mm further right, which costs C203 its place'),
}

# Parts taller than an 0402 that are held to the 0402-only strips by their body, not their courtyard, with the reason.
TALL_BY_BODY = {
    'C201': 'in the pocket below the module\'s corner its courtyard reaches 0.7 mm into the strip along the module\'s pad row (where the '
            'row has no pad: the nearest is 2.2 mm away) and 0.3 mm into the strip above the antenna\'s ground edge; its body is in neither',
}

# Rigid groups: an IC with the parts that must sit tight against it, in the IC's own frame at rotation 0.
# "rot" turns the whole group. A group whose anchor has a hint is placed first; the others when their turn comes.
TEMPLATES = [
    # The buck-boost regulator (pads 6 to 10 toward +x), after the layout example in
    # datasheets/power/TI_TPS63802_datasheet.pdf p.28: coil across L1/L2 on the power side, input capacitors at
    # the VIN end, output capacitors at the VOUT end, feedback and enable dividers on the control side away from
    # L1 and L2. Rotation 180 puts the output capacitors toward the board's top edge and the input toward the
    # latch FET's side of the module: the 3.3 V spine (tools/route_p4_power.py) leaves along the edge, the cell
    # trunk arrives from below it, and the two never have to cross on In2. (Rotation 0, output toward the module,
    # was tried on December 2: the spine then had to cross the board's middle and the router lost nets.)
    dict(anchor='U101', rot=180, why='regulator template (TI layout example)', members={   # ref: (x, y, rotation)
        'L101': (2.6, 0.0, 270),                      # pad 1 (L1) beside pad 9, pad 2 (L2) beside pad 7
        'C104': (0.45, -2.57, 180), 'C105': (0.45, -4.12, 180),      # VLATCH pad over pad 10
        'C106': (0.45, 2.57, 180), 'C202': (0.45, 4.12, 180),        # 3V3 pad over pad 6; C202 is the module's second 22 uF
        'R109': (-2.47, -1.9, 0), 'R110': (-2.47, -0.7, 180),        # enable divider at pad 1
        'R108': (-2.47, 0.5, 180), 'R107': (-2.47, 1.7, 0),          # feedback divider at pad 4, FB pads toward the IC
    }),
    # The orientation sensor (pads 7 to 10 on +x): its three capacitors in a row off the supply side, 3V3 ends
    # level with pads 9 and 10, ground ends level with pads 7 and 8 (sensors.json: C604 across pads 8 and 9,
    # C605 behind it). Rotation 0 keeps the sensor square and unturned, so firmware has one fixed axis map.
    dict(anchor='U602', rot=0, why='sensor template (capacitors at pads 8 to 10)', members={
        'C604': (1.8, 0.0, 270), 'C603': (2.81, 0.0, 270), 'C605': (4.09, 0.0, 270),
    }),
]

# Room for the via groups that tools/route_p4_power.py puts beside a supply part's pads: boxes in the part's own
# frame at rotation 0 (they turn with it) where no other part's courtyard may come. A group that does not fit stops
# that script, so the room is kept here, where the parts are placed.
VIA_ROOM = {
    'U101': {                                         # the regulator, with its capacitors as the template above puts them
        'VIN vias beside the input capacitors': (2.03, -4.9, 2.65, -2.0),
        'VIN vias beyond the input capacitors': (0.3, -5.6, 2.15, -4.95),
        'VOUT vias beside the output capacitors': (2.03, 2.0, 2.65, 4.9),
        'VOUT vias beyond the output capacitors': (0.3, 4.95, 2.15, 5.6),
        'ground vias at the input capacitors': (-1.43, -4.89, -1.13, -2.0),
        'ground vias at the output capacitors': (-1.43, 2.0, -1.13, 4.89),
    },
    'Q101': {                                         # the latch FET (SOT-23: gate and source on -x, drain on +x)
        'VCELL vias at the source': (-1.9, 1.8, 0.0, 2.3),
        'VLATCH vias at the drain': (2.04, -0.5, 2.65, 0.5),
    },
}

# Rows placed as one piece: equal pitch, one orientation, each member's connecting pad beside its own "near" pad.
ROWS = []       # card bus series resistors at the module end

# The pocket between the dials: positions for the arrangement of the locked LED and FETs that is found.
# Key: the LED's locked (x, y, rotation). Value: ref -> (x, y, rotation or None for "lying along x").
POCKET = {
    (22.4, 12.6, 180): {      # controls.json's own arrangement (notes of R501 to R503)
        'R501': (18.9, 14.95), 'R502': (17.9, 11.9), 'R503': (26.9, 11.9)},
}
POCKET_PARTS = ('R501', 'R502', 'R503')      # searched with the control group's courtyards waived (lands and bodies must still clear)

# Test pads that belong together stand in one row.
TP_GROUPS = [
    ('sensor rails', ['TP307', 'TP308', 'TP309']),
    ('camera control', ['TP301', 'TP305', 'TP306']),
    ('camera bus', ['TP302', 'TP303', 'TP304', 'TP310']),
    ('card', ['TP401', 'TP402', 'TP403', 'TP404']),
    ('latch node', ['TP101', 'TP107', 'TP104']),
    ('latch control', ['TP103', 'TP105', 'TP106']),
    ('radio chip', ['TP203', 'TP204', 'TP205']),
    ('spare pins', ['TP206', 'TP207']),
]

mm_turn = board.turn


def log(*a):
    print(*a, file=sys.stderr)


def r3(v):
    v = round(float(v), 3)
    return 0.0 if v == 0 else v


def grow(b, d):
    return b[0] - d, b[1] - d, b[2] + d, b[3] + d


def box_gap(a, b):
    """Distance between two boxes; negative when they overlap."""
    dx, dy = max(b[0] - a[2], a[0] - b[2]), max(b[1] - a[3], a[1] - b[3])
    return max(dx, dy) if min(dx, dy) < 0 else math.hypot(dx, dy)


def turn_box(b, rot):
    pts = [mm_turn(x, y, rot) for x in (b[0], b[2]) for y in (b[1], b[3])]
    return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)


def shift(b, x, y):
    return b[0] + x, b[1] + y, b[2] + x, b[3] + y


def union(boxes):
    boxes = [b for b in boxes if b]
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)) if boxes else None


# ---------------------------------------------------------------------------------------------------------
# Footprints
# ---------------------------------------------------------------------------------------------------------

class Shape:
    """One footprint in its own frame, and turned by quarter turns."""

    def __init__(self, spec, lib):
        self.spec = spec
        fp = lib.load(spec)
        if fp is None:
            raise SystemExit(f'footprint {spec} not found')
        m = lib.shape(spec)
        self.pads = [p for p in m['pads']]
        fp.BuildCourtyardCaches()
        court = fp.GetCourtyard(pcbnew.F_CrtYd)
        self.court = []
        for i in range(court.OutlineCount()):
            o = court.Outline(i)
            self.court.append([(pcbnew.ToMM(o.CPoint(j).x), pcbnew.ToMM(o.CPoint(j).y)) for j in range(o.PointCount())])
        self.has_court = bool(self.court)
        if not self.court:                                    # no courtyard drawn: its extent stands in, and the report says so
            b = m['extent']
            self.court = [[(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])]]
        copper = [p['box'] for p in self.pads if p['copper']]
        body, fab = m['body'], m['fab']
        if body and fab and (body[2] - body[0]) * (body[3] - body[1]) < 0.3 * (fab[2] - fab[0]) * (fab[3] - fab[1]):
            body = fab                                        # the largest rectangle drawn is a detail (the switch): take the whole drawing
        self.solid = union(copper + [body])                   # what is physically there: lands and body
        self.body = body or union(copper)
        name = spec.partition(':')[2]
        self.bare = spec.startswith('TestPoint:')             # a bare pad: no height
        self.tp = self.bare and 'D1.0mm' in name              # the 1.0 mm round probe pads
        self.low = '_0402_' in name or self.bare              # no taller than an 0402
        self._turned = {}

    def turned(self, rot):
        rot = int(rot) % 360
        if rot not in self._turned:
            court = [[mm_turn(x, y, rot) for x, y in poly] for poly in self.court]
            xs = [p[0] for poly in court for p in poly]
            ys = [p[1] for poly in court for p in poly]
            pads = [dict(name=p['name'], c=mm_turn(p['x'], p['y'], rot), box=turn_box(p['box'], rot), copper=p['copper'],
                         npth=p['npth'], drill=p['drill']) for p in self.pads]
            self._turned[rot] = dict(court=court, court_box=(min(xs), min(ys), max(xs), max(ys)), pads=pads,
                                     solid=turn_box(self.solid, rot), body=turn_box(self.body, rot))
        return self._turned[rot]


class Placed:
    """A footprint at a position: everything in board coordinates."""

    def __init__(self, ref, shape, x, y, rot, nets=None):
        t = shape.turned(rot)
        self.ref, self.shape, self.x, self.y, self.rot = ref, shape, x, y, int(rot) % 360
        self.court = [[(px + x, py + y) for px, py in poly] for poly in t['court']]
        self.court_box = shift(t['court_box'], x, y)
        self.solid = shift(t['solid'], x, y)
        self.body = shift(t['body'], x, y)
        nets = nets or {}
        self.pads = [dict(name=p['name'], c=(p['c'][0] + x, p['c'][1] + y), box=shift(p['box'], x, y), copper=p['copper'],
                          npth=p['npth'], drill=p['drill'], net=nets.get(p['name'])) for p in t['pads']]

    def pad(self, name, toward=None):
        hits = [p for p in self.pads if p['name'] == name]
        if not hits:
            return None
        if toward is None or len(hits) == 1:
            return hits[0]
        return min(hits, key=lambda p: math.hypot(p['c'][0] - toward[0], p['c'][1] - toward[1]))


# ---------------------------------------------------------------------------------------------------------
# Obstacle maps
# ---------------------------------------------------------------------------------------------------------

class Maps:
    """Counters on a raster. Painting covers every cell a shape touches, so a clear test is a safe one."""
    NAMES = ('zone', 'court', 'ic', 'box', 'tall', 'padko', 'pad')
    #  zone    the areas no part may enter (courtyards may touch their edge)
    #  court   courtyards of placed parts (a searched part keeps GAP from them)
    #  ic      courtyards of placed parts with more than two pads (another such part keeps GAP_IC from them)
    #  box     the logo's box: only parts that reach a logo pad on the front layer may stand in it
    #  tall    where only 0402-height parts may stand
    #  padko   where no pad may be: knob circles, holes, the logo pads' lands, the ring round each test pad
    #  pad     every placed pad

    def __init__(self):
        self.nx, self.ny = int(math.ceil(W / RES)) + 2, int(math.ceil(H / RES)) + 2
        self.m = {n: np.zeros((self.ny, self.nx), dtype=np.int16) for n in self.NAMES}
        self._sat = {}

    def sat(self, name):
        """Summed-area table of a map's occupied cells, rebuilt only after the map changed."""
        if name not in self._sat:
            t = np.zeros((self.ny + 1, self.nx + 1), dtype=np.int32)
            t[1:, 1:] = (self.m[name] > 0).cumsum(0, dtype=np.int32).cumsum(1, dtype=np.int32)
            self._sat[name] = t
        return self._sat[name]

    def hit_many(self, name, x0, y0, x1, y1):
        """For arrays of boxes: does each touch an occupied cell?"""
        t = self.sat(name)
        j0 = np.clip(np.floor(x0 / RES + 1e-6).astype(np.int64), 0, self.nx)
        i0 = np.clip(np.floor(y0 / RES + 1e-6).astype(np.int64), 0, self.ny)
        j1 = np.clip(np.ceil(x1 / RES - 1e-6).astype(np.int64), 0, self.nx)
        i1 = np.clip(np.ceil(y1 / RES - 1e-6).astype(np.int64), 0, self.ny)
        return (t[i1, j1] - t[i0, j1] - t[i1, j0] + t[i0, j0]) > 0

    def _idx(self, b):
        j0 = max(int(math.floor(b[0] / RES + 1e-6)), 0)
        i0 = max(int(math.floor(b[1] / RES + 1e-6)), 0)
        j1 = min(int(math.ceil(b[2] / RES - 1e-6)), self.nx)
        i1 = min(int(math.ceil(b[3] / RES - 1e-6)), self.ny)
        return i0, i1, j0, j1

    def rect(self, name, b, v=1):
        i0, i1, j0, j1 = self._idx(b)
        if i1 > i0 and j1 > j0:
            self.m[name][i0:i1, j0:j1] += v
            self._sat.pop(name, None)

    def poly(self, name, pts, v=1):
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        b = (min(xs), min(ys), max(xs), max(ys))
        if len(pts) == 4 and all(abs(p[0] - b[0]) < 1e-9 or abs(p[0] - b[2]) < 1e-9 for p in pts) \
                and all(abs(p[1] - b[1]) < 1e-9 or abs(p[1] - b[3]) < 1e-9 for p in pts):
            return self.rect(name, b, v)
        g = Polygon(pts).buffer(RES * 0.75, join_style=2)
        i0, i1, j0, j1 = self._idx(g.bounds)
        if i1 <= i0 or j1 <= j0:
            return
        cx = (np.arange(j0, j1) + 0.5) * RES
        cy = (np.arange(i0, i1) + 0.5) * RES
        X, Y = np.meshgrid(cx, cy)
        ring = np.array(g.exterior.coords)
        inside = np.zeros(X.shape, dtype=bool)
        x0, y0 = ring[:-1, 0], ring[:-1, 1]
        x1, y1 = ring[1:, 0], ring[1:, 1]
        for k in range(len(x0)):
            if y0[k] == y1[k]:
                continue
            cond = (y0[k] > Y) != (y1[k] > Y)
            xi = x0[k] + (Y - y0[k]) * (x1[k] - x0[k]) / (y1[k] - y0[k])
            inside ^= cond & (X < xi)
        self.m[name][i0:i1, j0:j1] += inside.astype(np.int16) * v
        self._sat.pop(name, None)

    def disc(self, name, c, r, v=1):
        i0, i1, j0, j1 = self._idx((c[0] - r - RES, c[1] - r - RES, c[0] + r + RES, c[1] + r + RES))
        cx = (np.arange(j0, j1) + 0.5) * RES
        cy = (np.arange(i0, i1) + 0.5) * RES
        X, Y = np.meshgrid(cx, cy)
        self.m[name][i0:i1, j0:j1] += (np.hypot(X - c[0], Y - c[1]) <= r + RES * 0.75).astype(np.int16) * v
        self._sat.pop(name, None)

    def hit(self, name, b):
        i0, i1, j0, j1 = self._idx(b)
        return i1 > i0 and j1 > j0 and bool(self.m[name][i0:i1, j0:j1].any())

    def hit_disc(self, name, c, r):
        i0, i1, j0, j1 = self._idx((c[0] - r, c[1] - r, c[0] + r, c[1] + r))
        cx = (np.arange(j0, j1) + 0.5) * RES
        cy = (np.arange(i0, i1) + 0.5) * RES
        X, Y = np.meshgrid(cx, cy)
        return bool((self.m[name][i0:i1, j0:j1] * (np.hypot(X - c[0], Y - c[1]) <= r)).any())


def box_on_board(b, margin):
    return all(board.on_board(x, y, margin) for x in (b[0], b[2]) for y in (b[1], b[3]))


# ---------------------------------------------------------------------------------------------------------
# The placer
# ---------------------------------------------------------------------------------------------------------

def lattice(r0, r1, step):
    """Offsets with r0 < radius <= r1 on a square lattice."""
    n = int(r1 / step)
    k = np.arange(-n, n + 1) * step
    X, Y = np.meshgrid(k, k)
    R = np.hypot(X, Y)
    keep = (R > r0) & (R <= r1)
    return X[keep], Y[keep]


RINGS = [(-1.0, 2.5, 0.05), (2.5, 7.0, 0.05), (7.0, 16.0, 0.1), (16.0, 40.0, 0.2), (40.0, 100.0, 0.4)]      # search rings: from, to, lattice step
_RING_CACHE = {}


def ring(i):
    if i not in _RING_CACHE:
        _RING_CACHE[i] = lattice(*RINGS[i])
    return _RING_CACHE[i]


class Placer:
    def __init__(self, circuit, placement_path):
        self.lib = board.Library(board.GXB)
        self.parts, self.net_class, problems = board.load_circuit(circuit)
        for p in problems:
            log('circuit:', p)
        self.M = board.mechanical()
        self.texts = board.block_texts(circuit) if hasattr(board, 'block_texts') else {}
        self.roles, _ = board.find_roles(self.parts, self.lib)
        self.group = set(board.control_group(self.roles)) if hasattr(board, 'control_group') else set()
        self.placement_path = Path(placement_path)
        self.notes, self.problems = [], []
        self.stored = json.loads(self.placement_path.read_text()) if self.placement_path.exists() else None
        if self.stored is None:                               # nothing seeded yet: the board tool's own seeding, in memory
            try:
                seeds = board.seed_placement(self.parts, self.lib, self.texts)[0]
            except TypeError:
                seeds = board.seed_placement(self.parts, self.lib)[0]
            self.stored = dict(seeds)
            self.notes.append('placement.json did not exist: locked parts taken from the board tool\'s seeding (provisional)')
        self.locked = {ref: e for ref, e in self.stored.items() if e.get('locked')}
        self.shapes = {}
        self.maps = Maps()
        self.at = {}                                          # ref -> Placed
        self.how = {}                                         # ref -> how it was placed
        self.target = {}                                      # ref -> (kind, target point, target label)
        self.painted = {}
        self.net_pads = {}                                    # net -> [(x, y, ref)]
        self.pin_net = {ref: {str(pin.get('pad')): pin.get('net') for pin in p.get('pins', [])} for ref, p in self.parts.items()}
        self.zones = []                                       # (name, box) for the picture and the final check
        self.roomed = set()                                   # parts whose VIA_ROOM boxes are painted
        self.rng = random.Random(SEED)

    # -- shapes ------------------------------------------------------------------------------------------

    def shape(self, ref):
        spec = self.parts[ref]['footprint']
        if spec not in self.shapes:
            self.shapes[spec] = Shape(spec, self.lib)
        return self.shapes[spec]

    def geom(self, ref, x, y, rot):
        return Placed(ref, self.shape(ref), x, y, rot, self.pin_net.get(ref))

    # -- painting ----------------------------------------------------------------------------------------

    def paint(self, g, v=1):
        """Put a placed part into the maps (v=-1 lifts it again)."""
        ref = g.ref
        many = self.many_pads(ref) and ref not in self.locked        # locked parts have their own keep-outs
        for poly in g.court:
            self.maps.poly('court', poly, v)
            if many:
                self.maps.poly('ic', poly, v)
        for p in g.pads:
            if p['npth']:
                self.maps.disc('padko', p['c'], p['drill'] / 2 + HOLE_CLEAR, v)
            elif p['copper']:
                self.maps.rect('pad', p['box'], v)
        if g.shape.tp:
            self.maps.disc('padko', (g.x, g.y), 0.5 + TP_CLEAR + RES, v)
        if v > 0:
            self.at[ref] = g
            for p in g.pads:
                if p['net']:
                    self.net_pads.setdefault(p['net'], []).append((p['c'][0], p['c'][1], ref))
        else:
            del self.at[ref]
            for net in set(p['net'] for p in g.pads if p['net']):
                self.net_pads[net] = [q for q in self.net_pads[net] if q[2] != ref]

    def keepouts(self):
        M, mp = self.M, self.maps
        mod = self.at[self.roles['module']]
        pads = union([p['box'] for p in mod.pads if p['copper']])
        self.module_pads = pads
        a = M['antenna']
        ant = self.at.get(self.roles.get('antenna'))
        feed = ant.pad('1')['c'] if ant else (a[0] + 3.05, a[1] - 0.25)
        rf = mod.pad('2')['c']
        tip_right = abs(feed[0] - a[0]) < abs(feed[0] - a[2])            # the open tip is at the end away from the feed
        ant_zone = (a[0] - (ANT_AROUND if tip_right else ANT_TIP), a[1] - ANT_AROUND, a[2] + (ANT_TIP if tip_right else ANT_AROUND), H)
        ant_low = (ant_zone[0] + ANT_AROUND, a[1] - ANT_LOW, ant_zone[2], a[1])
        self.rf_zone = (min(feed[0], rf[0]) - RF_SIDE_CELL, pads[3], max(feed[0], rf[0]) + RF_SIDE - 0.45, a[1])
        # Between the cell pads and the logo's box, the ground below the module is the way out of the module's south
        # side for EN, the fuse's branch of VCELL and CONTACT_BAT, and the router's ground-edge band takes the lower
        # 1.5 mm of it. One row of 0402s fits against the module's iron strip (LANE_ROW); the rest stays free of
        # parts. Until December 2 the module's 22 uF stood there and kept it free by its size; when it left, R201 and
        # R601 took its place in a second row and the router no longer converged.
        cell_pads = [self.at[r].court_box for r in self.locked if r in self.at and r.startswith('J') and self.at[r].court_box[3] > a[1] - 2 * ANT_LOW
                     and self.at[r].court_box[2] < M['logo_keepout'][0] and self.at[r].court_box[0] > a[0]]
        lane_x0 = max((b[2] for b in cell_pads), default=ant_zone[2])
        self.edge_lane = (lane_x0, pads[3] + MODULE_IRON + LANE_ROW, max(lane_x0, M['logo_keepout'][0]), ant_zone[1])
        s = M['slot']
        conn = self.at[self.roles['camconn']]
        flex = (min(s[0], conn.court_box[0]) , conn.court_box[3], max(s[2], conn.court_box[2]), s[1])
        csi = [mod.pad(str(k))['c'] for k in range(41, 47)]
        corner = (max(c[0] for c in csi), min(c[1] for c in csi))                           # the module's CSI corner
        # The pairs leave the connector's lens-side row, turn round its module-side end and run to pads 41 to 46;
        # the last pair goes on round the module's corner to the top row. Both legs and the top row's exits stay open.
        csi_leg = (pads[2], pads[1] - MODULE_LOW, conn.court_box[0] + 0.25, s[1] + 0.7)
        top_exit = (self.at[self.roles['asa']].court_box[2], pads[1] - MODULE_LOW, pads[2], pads[1])
        self.zones = [
            ('cell and its protection board', M['cell'], 'zone'),
            ('housing radius', (M['housing'][0], 0.0, M['housing'][2], H), 'zone'),
            ('module pad row + iron', grow(pads, MODULE_IRON), 'zone'),
            ('module pad row: 0402 only', grow(pads, MODULE_LOW), 'tall'),
            ('antenna', ant_zone, 'zone'),
            ('antenna ground edge: 0402 only', ant_low, 'tall'),
            ('antenna feed', self.rf_zone, 'zone'),
            ('lane beside the cell pads', self.edge_lane, 'zone'),
            ('camera slot', grow(s, FLEX_SIDE), 'zone'),
            ('camera flex', flex, 'zone'),
            ('CSI pairs', csi_leg, 'zone'),
            ('top row exits (LED bus, CSI D1)', top_exit, 'zone'),
            ('logo box (no vias)', M['logo_keepout'], 'box'),
        ] + [(f'camera fan-out {i + 1}', b, 'zone') for i, b in enumerate(CAMERA_FANOUT)]
        for name, b, layer in self.zones:
            mp.rect(layer, b)
        mp.rect('padko', (a[0] - ANT_PADS, a[1] - ANT_PADS, a[2] + max(ANT_PADS, 2.0 + ANT_PADS if tip_right else ANT_PADS), H))
        for key in ('asa', 'exposure'):
            mp.disc('padko', M[key], KNOB_R)
        self.knobs = [M['asa'], M['exposure']]
        self.logo_lands = []
        logo = self.roles.get('logo')
        if logo in self.locked and logo in self.parts:
            e = self.locked[logo]
            for p in self.shape(logo).pads:
                if p['drill'] > 0:
                    px, py = mm_turn(-p['x'] if e.get('side') == 'back' else p['x'], p['y'], e.get('rot', 0))
                    self.logo_lands.append((p['name'], e['x'] + px, e['y'] + py))
        elif hasattr(draft, 'logo_pads'):
            self.logo_lands = [(str(i + 1), W - x, y) for i, (x, y, _) in enumerate(draft.logo_pads())]
        for _, x, y in self.logo_lands:
            mp.disc('padko', (x, y), LOGO_LAND / 2 + LOGO_LAND_CLEAR)

    # -- legality ----------------------------------------------------------------------------------------

    def many_pads(self, ref):
        return len(self.parts[ref].get('pins', [])) > 2

    def in_box_allowed(self, ref):
        """Only a part whose own "near" is a logo pad may stand in the logo's box: it reaches that pad on the front layer."""
        near = self.parts[ref].get('near')
        return bool(near) and near.partition('.')[0] == self.roles.get('logo')

    def legal(self, ref, x, y, rot, gap=GAP, pocket=False):
        sh = self.shape(ref)
        t = sh.turned(rot)
        mp = self.maps
        solid = shift(t['solid'], x, y)
        if not box_on_board(solid, EDGE_TP if sh.tp else EDGE):
            return False
        court = shift(t['court_box'], x, y)
        if not box_on_board(court, 0.0):
            return False
        if mp.hit('zone', court):
            return False
        if pocket:
            if self._court_overlaps(ref, x, y, rot, skip=self.group) or not self._pocket_clear(ref, x, y, rot):
                return False
        elif mp.hit('court', grow(court, gap)) or (gap >= GAP and self.many_pads(ref) and mp.hit('ic', grow(court, GAP_IC))):
            return False
        if mp.hit('box', court) and not self.in_box_allowed(ref):
            return False
        if not sh.low and mp.hit('tall', shift(t['body'], x, y) if ref in TALL_BY_BODY else court):
            return False
        if sh.tp and mp.hit('tall', grow((x, y, x, y), 0.5)):
            return False
        for p in t['pads']:
            if p['copper'] and mp.hit('padko', shift(p['box'], x, y)):
                return False
        if sh.tp and mp.hit_disc('pad', (x, y), 0.5 + TP_CLEAR + RES):
            return False
        return True

    def _court_overlaps(self, ref, x, y, rot, skip=()):
        g = self.geom(ref, x, y, rot)
        mine = [Polygon(p) for p in g.court]
        for other, o in self.at.items():
            if other == ref or other in skip or box_gap(g.court_box, o.court_box) > 0:
                continue
            if any(a.intersection(Polygon(b)).area > 1e-6 for a in mine for b in o.court):
                return True
        return False

    def group_overlaps(self, ref, x, y, rot):
        """The control-group parts whose courtyard the part would overlap there."""
        g = self.geom(ref, x, y, rot)
        mine = [Polygon(p) for p in g.court]
        return [o for o in sorted(self.group) if o in self.at and o != ref and box_gap(g.court_box, self.at[o].court_box) < 0
                and any(a.intersection(Polygon(b)).area > 1e-6 for a in mine for b in self.at[o].court)]

    def _pocket_clear(self, ref, x, y, rot):
        """Inside the control group's courtyards: lands of different nets apart, bodies apart, nothing under a knob."""
        g = self.geom(ref, x, y, rot)
        for other, o in self.at.items():
            if box_gap(g.court_box, o.court_box) > 1.5:
                continue
            for p in g.pads:
                for q in o.pads:
                    if q['npth'] or not q['copper'] or not p['copper']:
                        continue
                    need = 0.0 if p['net'] and p['net'] == q['net'] else TP_CLEAR if g.shape.tp else POCKET_COPPER
                    if box_gap(p['box'], q['box']) < need - 1e-6:
                        return False
            if box_gap(g.body, o.body) < 0.2 - 1e-6:
                return False
        for kx, ky in self.knobs:                             # the knob lies face down on the board: nothing under it
            if any(math.hypot(cx - kx, cy - ky) < KNOB_R for cx in (g.solid[0], g.solid[2]) for cy in (g.solid[1], g.solid[3])):
                return False
        return True

    # -- targets -----------------------------------------------------------------------------------------

    def near_of(self, ref):
        """(the "near" in force, why it differs from the circuit file or None)."""
        if ref in NEAR_OVERRIDE:
            near, why = NEAR_OVERRIDE[ref]
            if near.partition('.')[0] in self.parts:
                return near, why
        return self.parts[ref].get('near'), None

    def pad_point(self, spec, toward=None):
        ref, _, pad = spec.partition('.')
        g = self.at.get(ref)
        if g is None:
            return None
        if ref == self.roles.get('logo') and self.logo_lands:                # the logo is on the back: its pads come through as lands
            hit = [l for l in self.logo_lands if l[0] == pad]
            return (hit[0][1], hit[0][2]) if hit else None
        p = g.pad(pad, toward)
        return p['c'] if p else (g.x, g.y)

    def resolve_point(self, ref, depth=0):
        """The point a part aims at; if its "near" names a part not yet placed, the point that part aims at."""
        near = self.near_of(ref)[0]
        if not near or depth > 5:
            return None
        nref = near.partition('.')[0]
        if nref in self.at:
            return self.pad_point(near)
        return self.resolve_point(nref, depth + 1) if nref in self.parts else None

    def hint_point(self, ref):
        h = HINTS.get(ref)
        if not h:
            return None
        if h[0] == 'draft':
            blocks = {p[0]: p[1:5] for p in draft.PARTS}
            if h[1] not in blocks:
                return None
            x, y, w, hh = blocks[h[1]]
            return W - (x + w / 2) + h[2], y + hh / 2 + h[3]
        if h[0] == 'rel':
            g = self.at.get(h[1])
            return (g.x + h[2], g.y + h[3]) if g else None
        return h[1], h[2]

    def conn_pads(self, ref, near):
        """Names of the part's pads that share a net with the "near" pad."""
        if not near:
            return []
        nref, _, npad = near.partition('.')
        net = self.pin_net.get(nref, {}).get(npad)
        return [pad for pad, n in self.pin_net[ref].items() if n and n == net]

    # -- cost and search ---------------------------------------------------------------------------------

    def cost_arrays(self, ref, tx, ty, X, Y, rot, conn, skip=()):
        """Cost of putting the part's origin at (X, Y), turned rot: connecting pad to target, plus the pull of its other nets."""
        t = self.shape(ref).turned(rot)
        pads = [p for p in t['pads'] if p['copper']]
        cp = [p for p in pads if p['name'] in conn]
        if cp:
            d = np.minimum.reduce([np.hypot(X + p['c'][0] - tx, Y + p['c'][1] - ty) for p in cp])
        else:
            d = np.hypot(X - tx, Y - ty)
        cost = d + (0.02 if rot in (180, 270) else 0.0)
        seen = set()
        for p in pads:
            net = self.pin_net[ref].get(p['name'])
            if not net or net in PLANE_NETS or (net, p['name']) in seen:
                continue
            seen.add((net, p['name']))
            others = [q for q in self.net_pads.get(net, []) if q[2] != ref and q[2] not in skip]
            if not others:
                continue
            dn = np.minimum.reduce([np.hypot(X + p['c'][0] - q[0], Y + p['c'][1] - q[1]) for q in others])
            cost = cost + W_NET * np.minimum(dn, NET_CAP)
        return cost

    def search(self, ref, target, conn, rots=(0, 90, 180, 270), gap=GAP, pocket=False, cross=False, max_ring=len(RINGS)):
        """The cheapest legal position: (cost, x, y, rot) or None."""
        tx, ty = target
        sx, sy = round(tx / RES) * RES, round(ty / RES) * RES      # positions on the 0.05 mm lattice
        best = None
        for i in range(max_ring):
            dx, dy = ring(i)
            X, Y = sx + dx, sy + dy
            keep = (X > 0.5) & (X < W - 0.5) & (Y > 0.5) & (Y < H - 0.5)
            X, Y = X[keep], Y[keep]
            if not len(X):
                continue
            costs = []
            for rot in rots:
                c = self.cost_arrays(ref, tx, ty, X, Y, rot, conn)
                cb = self.shape(ref).turned(rot)['court_box']             # the quick test, all positions at once
                bad = self.maps.hit_many('zone', X + cb[0], Y + cb[1], X + cb[2], Y + cb[3])
                if not pocket:
                    bad |= self.maps.hit_many('court', X + cb[0] - gap, Y + cb[1] - gap, X + cb[2] + gap, Y + cb[3] + gap)
                costs.append(np.where(bad, np.inf, c))
            allc = np.concatenate(costs)
            order = np.argsort(allc, kind='stable')
            n = len(X)
            found = []
            for k in order:
                c = float(allc[k])
                if not math.isfinite(c):
                    break
                if best is not None and c >= best[0] and not cross:
                    break
                if found and c > found[0][0] + (1.5 if cross else 0.6 if pocket else 0.0):
                    break
                rot = rots[k // n]
                x, y = float(X[k % n]), float(Y[k % n])
                if self.legal(ref, x, y, rot, gap, pocket):
                    found.append((c, round(x, 3), round(y, 3), rot))
                    if pocket and len(found) < 400 and c <= found[0][0] + 0.6:
                        continue                              # in the pocket: look a little further for fewer courtyards overlapped
                    if not cross or len(found) >= 10:
                        break
            if found and pocket:
                found = [min(found, key=lambda f: (len(self.group_overlaps(ref, f[1], f[2], f[3])), f[0]))]
            if found:
                if cross:
                    found = [(c + W_CROSS * self.crossings(ref, x, y, rot), x, y, rot) for c, x, y, rot in found]
                    found.sort()
                if best is None or found[0][0] < best[0]:
                    best = found[0]
            if best is not None and best[0] <= RINGS[i][1] - 2.5:        # nothing further out can be cheaper
                break
        return best

    def crossings(self, ref, x, y, rot):
        """Ratsnest crossings the part would cause there: its links to the nearest pad of each net against all other links."""
        g = self.geom(ref, x, y, rot)
        mine = []
        for p in g.pads:
            net = p['net']
            if not net or net in PLANE_NETS:
                continue
            others = [q for q in self.net_pads.get(net, []) if q[2] != ref]
            if others:
                q = min(others, key=lambda q: math.hypot(q[0] - p['c'][0], q[1] - p['c'][1]))
                mine.append((net, p['c'], (q[0], q[1])))
        n = 0
        for net, a, b in mine:
            for onet, c, d in self.links:
                if onet != net and ref not in (c[2:] + d[2:]) and segments_cross(a, b, c[:2], d[:2]):
                    n += 1
        return n

    # -- placing -----------------------------------------------------------------------------------------

    def put(self, ref, x, y, rot, how):
        g = self.geom(ref, r3(x), r3(y), rot)
        self.paint(g)
        self.how[ref] = how
        for name, b in VIA_ROOM.get(ref, {}).items() if ref not in self.roomed else ():
            zone = shift(turn_box(b, rot), g.x, g.y)
            self.zones.append((f'{ref}: {name}', zone, 'zone'))
            self.maps.rect('zone', zone)
        self.roomed.add(ref)
        return g

    def lift(self, ref):
        g = self.at[ref]
        self.paint(g, -1)
        return g

    def place_locked(self):
        for ref, e in self.locked.items():
            if ref not in self.parts:
                continue
            if e.get('side') == 'back':                       # the logo: nothing of it is on the front but its pads' lands
                self.at[ref] = self.geom(ref, e['x'], e['y'], e.get('rot', 0))
                self.how[ref] = 'locked (back)'
                continue
            self.put(ref, e['x'], e['y'], e.get('rot', 0), 'locked')

    def place_antenna_match(self):
        """The matching parts where antenna.json worked them out (its "board" section), if the antenna is where it assumed."""
        try:
            data = json.loads((Path(self.circuit_dir) / 'antenna.json').read_text()).get('board', {})
        except (OSError, ValueError):
            return
        ant = self.roles.get('antenna')
        want = data.get('antenna', {})
        if ant not in self.at or abs(self.at[ant].x - want.get('x', -1)) > 0.01 or abs(self.at[ant].y - want.get('y', -1)) > 0.01:
            self.notes.append('antenna matching parts: the antenna is not where antenna.json assumed, so they are placed by search')
            return
        for ref, e in data.get('suggested_positions', {}).items():
            if ref in self.parts and ref not in self.locked and isinstance(e, dict):
                self.put(ref, e['x'], e['y'], e['rot'], 'antenna.json, suggested_positions')

    def place_pocket(self):
        led = self.at.get(self.roles.get('led'))
        key = (r3(led.x), r3(led.y), led.rot) if led else None
        table = POCKET.get(key, {})
        if led and not table:
            self.notes.append(f'pocket round the LED: no table for the LED at {key}; its parts are placed by search')
        for ref in POCKET_PARTS:
            if ref not in self.parts or ref in self.at:
                continue
            near = self.near_of(ref)[0]
            conn = self.conn_pads(ref, near)
            if ref in table:
                x, y = table[ref]
                hit = self.search(ref, (x, y), [], pocket=True, max_ring=1)
                if hit:
                    off = math.hypot(hit[1] - x, hit[2] - y)
                    if off > 0.01:
                        fits = any(self.legal(ref, x, y, r, pocket=True) for r in (0, 180))
                        why = (f'it fits there but overlaps the courtyards of {", ".join(self.group_overlaps(ref, x, y, 0))}' if fits else
                               'lying along x there its lands or body do not clear its neighbours (body to body under 0.2 mm or land to land under '
                               f'{POCKET_COPPER} mm)')
                        self.notes.append(f'{ref}: controls.json puts it at ({x}, {y}); {why}, so it stands {off:.2f} mm away at '
                                          f'({hit[1]}, {hit[2]}) rot {hit[3]}, overlapping the courtyards of '
                                          f'{", ".join(self.group_overlaps(ref, hit[1], hit[2], hit[3])) or "nothing"}')
                    self.put(ref, hit[1], hit[2], hit[3], 'pocket table')
                    self.target[ref] = ('table', (x, y), near)
                    continue
                self.notes.append(f'{ref}: nothing legal within 3 mm of its pocket position ({x}, {y}); placed by search')
            tp = self.pad_point(near) if near else None
            if tp:
                hit = self.search(ref, tp, conn, pocket=True, max_ring=2)
                if hit:
                    self.put(ref, hit[1], hit[2], hit[3], 'pocket search')

    def place_group(self, members, cost_fn, target, gap=GAP):
        """Rigid group: members [(ref, dx, dy, rot)] move together; cost_fn(X, Y) gives the cost of each origin."""
        tx, ty = round(target[0] / RES) * RES, round(target[1] / RES) * RES
        for i in range(len(RINGS)):
            dx, dy = ring(i)
            X, Y = tx + dx, ty + dy
            c = cost_fn(X, Y)
            for ref, mx, my, rot in members:
                cb = self.shape(ref).turned(rot)['court_box']
                bad = self.maps.hit_many('zone', X + mx + cb[0], Y + my + cb[1], X + mx + cb[2], Y + my + cb[3])
                bad |= self.maps.hit_many('court', X + mx + cb[0] - gap, Y + my + cb[1] - gap, X + mx + cb[2] + gap, Y + my + cb[3] + gap)
                c = np.where(bad, np.inf, c)
            for k in np.argsort(c, kind='stable'):
                if not math.isfinite(c[k]):
                    break
                x, y = float(X[k]), float(Y[k])
                if all(self.legal(ref, x + mx, y + my, rot, gap) for ref, mx, my, rot in members):
                    return float(c[k]), round(x, 3), round(y, 3)
        return None

    def place_template(self, t):
        """An IC and the parts tight against it, as one rigid piece: at the anchor's hint, or beside its "near" pad."""
        anchor = t['anchor']
        if anchor not in self.parts or anchor in self.at:
            return False
        near = self.near_of(anchor)[0]
        point, kind = self.hint_point(anchor), 'hint'
        if point is None:
            point, kind = (self.pad_point(near) if near else None), 'near'
        if point is None:
            return False
        conn = self.conn_pads(anchor, near) if kind == 'near' else []
        members = [(anchor, 0.0, 0.0, t['rot'])]
        for ref, (x, y, rot) in t['members'].items():
            if ref in self.parts and ref not in self.at:
                mx, my = mm_turn(x, y, t['rot'])
                members.append((ref, mx, my, (rot + t['rot']) % 360))
        hit = self.place_group(members, lambda X, Y: self.cost_arrays(anchor, point[0], point[1], X, Y, t['rot'], conn), point, gap=GAP)
        if not hit:
            self.problems.append(f'{anchor} and its group: no legal place found')
            return False
        for ref, mx, my, rot in members:
            self.put(ref, hit[1] + mx, hit[2] + my, rot, t['why'])
        self.target[anchor] = (kind, point, near if kind == 'near' else str(HINTS.get(anchor)))
        return True

    def place_rows(self):
        for row in ROWS:
            refs = [r for r in row['refs'] if r in self.parts and r not in self.at]
            if len(refs) < 2:
                continue
            targets, conns = [], []
            for ref in refs:
                near = self.near_of(ref)[0]
                targets.append(self.pad_point(near))
                conns.append(self.conn_pads(ref, near))
            best = None
            for axis in ('y', 'x'):
                along = [t[1] if axis == 'y' else t[0] for t in targets]
                order = sorted(range(len(refs)), key=lambda i: along[i])
                span = (len(refs) - 1) * row['pitch']
                for rot in ((0, 180) if axis == 'y' else (90, 270)):
                    members = []
                    for n, i in enumerate(order):
                        off = n * row['pitch'] - span / 2
                        members.append((refs[i], 0.0 if axis == 'y' else off, off if axis == 'y' else 0.0, rot))

                    def cost(X, Y, members=members):
                        total = np.zeros(X.shape)
                        for ref, mx, my, r in members:
                            i = refs.index(ref)
                            total = total + self.cost_arrays(ref, targets[i][0], targets[i][1], X + mx, Y + my, r, conns[i])
                        return total
                    centre = (sum(t[0] for t in targets) / len(targets), sum(t[1] for t in targets) / len(targets))
                    hit = self.place_group(members, cost, centre, gap=GAP)
                    if hit and (best is None or hit[0] < best[0][0]):
                        best = (hit, members)
            if best:
                hit, members = best
                for ref, mx, my, rot in members:
                    self.put(ref, hit[1] + mx, hit[2] + my, rot, 'row')
                    self.target[ref] = ('near', targets[refs.index(ref)], self.near_of(ref)[0])
                if row.get('channel_to'):                     # keep the bus's way to its connector open
                    to = self.at.get(self.roles.get(row['channel_to']))
                    edge = max(self.at[m[0]].court_box[2] for m in members)
                    if to and to.court_box[0] > edge + BUS_CHANNEL[0]:
                        zone = (edge + BUS_CHANNEL[0], hit[2] - BUS_CHANNEL[1] / 2, to.court_box[0], hit[2] + BUS_CHANNEL[1] / 2)
                        self.zones.append((f'bus channel from {members[0][0]}..{members[-1][0]}', zone, 'zone'))
                        self.maps.rect('zone', zone)

    @staticmethod
    def rots(ref):
        return (0, 90, 180, 270)

    def rank(self, ref):
        p = self.parts[ref]
        name = p['footprint']
        nets = [n for n in self.pin_net[ref].values() if n]
        if ref in HINTS:
            r = 0
        elif ref in FIRST:
            r = 0.5
        elif len(p.get('pins', [])) > 2:
            r = 4.5 if ref.startswith('Y') else 5             # an IC with a "near" follows the small parts that share its neighbourhood; the clock first
        elif ref.startswith('C') and '_0402_' in name and any(self.net_class.get(n) == 'power' for n in nets if n != 'GND'):
            r = 1
        elif ref.startswith('C'):
            r = 2
        elif ref.startswith(('R', 'L', 'D')):
            r = 3
        else:
            r = 4
        return r + (0.4 if p.get('fit', True) is False else 0.0)

    def place_one(self, ref, cross=False):
        """Place a part by its "near" pad or its hint. Returns True when placed."""
        near, why = self.near_of(ref)
        point, kind = self.hint_point(ref), 'hint'            # a hint is this script's own table: it goes before the file's "near"
        if point is None:
            point, kind = (self.pad_point(near) if near else None), 'near'
            if point is not None and ref in AIM:
                point = (point[0] + AIM[ref][0], point[1] + AIM[ref][1])
        if point is None:
            return False
        conn = self.conn_pads(ref, near) if kind == 'near' else []
        hit = self.search(ref, point, conn, self.rots(ref), cross=cross)
        if hit is None:
            return False
        how = kind + (' (override)' if why else '')
        if kind == 'near' and conn and hit[0] > WALLED_IN:
            # The "near" pad is walled in. Any other pad of the same net is as good electrically: take the one with the nearest legal place.
            nref, _, npad = near.partition('.')
            net = self.pin_net.get(nref, {}).get(npad)
            best = None
            for q in sorted(set(self.net_pads.get(net, []))) if net not in PLANE_NETS else []:
                if q[2] in (nref, ref):
                    continue
                alt = self.search(ref, (q[0], q[1]), conn, self.rots(ref), cross=cross)
                if alt:                                       # of two such places, the one less far from the "near" pad itself
                    score = alt[0] + 0.5 * math.hypot(alt[1] - point[0], alt[2] - point[1])
                    if best is None or score < best[0]:
                        best = (score, alt, q)
            if best and best[1][0] < hit[0] - 2.0:
                hit, point = best[1], (best[2][0], best[2][1])
                how = f'near (walled in: follows {net} at {best[2][2]})'
        self.put(ref, hit[1], hit[2], hit[3], how)
        self.target[ref] = (kind, point, near if kind == 'near' else str(HINTS.get(ref)))
        return True

    def blockers(self, ref):
        """What stands where the part would sit right beside its "near" pad: names of keep-outs and parts, most frequent first."""
        near = self.parts[ref].get('near')
        if not near or near.partition('.')[0] not in self.at:
            return []
        tp = self.pad_point(near, (self.at[ref].x, self.at[ref].y))
        t = self.shape(ref).turned(0)
        reach = max(t['court_box'][2] - t['court_box'][0], t['court_box'][3] - t['court_box'][1]) / 2 + 0.6
        count = {}
        for dx, dy in ((reach, 0), (-reach, 0), (0, reach), (0, -reach)):
            for rot in (0, 90):
                cb = shift(self.shape(ref).turned(rot)['court_box'], tp[0] + dx, tp[1] + dy)
                names = [name for name, b, layer in self.zones if layer != 'tall' and box_gap(cb, b) < 0
                         and not (layer == 'box' and self.in_box_allowed(ref))]
                names += [o for o, g in self.at.items() if o != ref and o != near.partition('.')[0] and self.locked.get(o, {}).get('side') != 'back'
                          and box_gap(cb, g.court_box) < 0]
                if not box_on_board(cb, EDGE):
                    names.append('board edge')
                for n in set(names):
                    count[n] = count.get(n, 0) + 1
        return [n for n, _ in sorted(count.items(), key=lambda kv: (-kv[1], kv[0]))]

    def place_rest(self):
        todo = [r for r in self.parts if r not in self.at and not self.shape(r).tp]
        while todo:
            ready = []
            for ref in todo:
                near = self.near_of(ref)[0]
                if (near and near.partition('.')[0] in self.at) or self.hint_point(ref) is not None:
                    ready.append(ref)
            if not ready:
                # a ring of "near" fields, or a part with neither "near" nor hint: start from the board's middle
                ref = min(todo, key=board.ref_key)
                self.notes.append(f'{ref}: no "near" that is placed and no hint; placed where there is room')
                hit = self.search(ref, (W / 2, H / 2), [])
                if hit:
                    self.put(ref, hit[1], hit[2], hit[3], 'anywhere')
                    self.target[ref] = ('none', (W / 2, H / 2), None)
                else:
                    self.problems.append(f'{ref}: no legal place on the board')
                todo.remove(ref)
                continue
            ref = min(ready, key=lambda r: (self.rank(r), board.ref_key(r)))
            template = next((t for t in TEMPLATES if t['anchor'] == ref), None)
            if template and self.place_template(template):
                todo = [r for r in todo if r not in self.at]
                continue
            if not self.place_one(ref):
                self.problems.append(f'{ref}: no legal place on the board')
            todo.remove(ref)

    def all_links(self):
        """The ratsnest: for each net off the planes, a minimum spanning tree over its pads. [(net, (x, y, ref), (x, y, ref))]"""
        links = []
        for net, pads in sorted(self.net_pads.items()):
            if net in PLANE_NETS or len(pads) < 2:
                continue
            pts = sorted(set(pads))
            used, rest = [pts[0]], pts[1:]
            while rest:
                d, a, b = min((math.hypot(a[0] - b[0], a[1] - b[1]), a, b) for a in used for b in rest)
                if a[2] != b[2] or d > 1e-6:
                    links.append((net, a, b))
                used.append(b)
                rest.remove(b)
        return links

    def improve(self, passes=4):
        movable = [r for r, how in self.how.items() if how.startswith(('near', 'hint')) and len(self.parts[r].get('pins', [])) <= 2]
        for n in range(passes):
            order = sorted(movable, key=board.ref_key)
            self.rng.shuffle(order)
            moved = 0
            self.links = self.all_links()
            for ref in order:
                old = self.lift(ref)
                kind, point, label = self.target[ref]
                conn = self.conn_pads(ref, label) if kind == 'near' else []
                c_old = float(self.cost_arrays(ref, point[0], point[1], np.array([old.x]), np.array([old.y]), old.rot, conn)[0]) \
                    + W_CROSS * self.crossings(ref, old.x, old.y, old.rot)
                hit = self.search(ref, point, conn, self.rots(ref), cross=True)
                if hit and hit[0] < c_old - 0.05:
                    self.put(ref, hit[1], hit[2], hit[3], self.how[ref])
                    moved += 1
                else:
                    self.put(ref, old.x, old.y, old.rot, self.how[ref])
            log(f'improvement pass {n + 1}: {moved} parts moved, ratsnest {self.ratsnest()[0]:.1f} mm, {self.ratsnest()[1]} crossings')
            if not moved:
                break

    def ratsnest(self):
        links = self.all_links()
        length = sum(math.hypot(a[0] - b[0], a[1] - b[1]) for _, a, b in links)
        cross = sum(1 for i, (n1, a, b) in enumerate(links) for n2, c, d in links[i + 1:] if n1 != n2 and segments_cross(a[:2], b[:2], c[:2], d[:2]))
        return length, cross

    def place_test_pads(self):
        tps = [r for r in self.parts if r not in self.at and self.shape(r).tp]
        grouped = set()
        for name, refs in TP_GROUPS:
            refs = [r for r in refs if r in tps]
            if len(refs) < 2:
                continue
            targets = [self.resolve_point(ref) for ref in refs]
            if any(t is None for t in targets):
                continue
            best = None
            for axis in ('x', 'y'):
                along = [t[0] if axis == 'x' else t[1] for t in targets]
                order = sorted(range(len(refs)), key=lambda i: (along[i], refs[i]))
                span = (len(refs) - 1) * TP_PITCH
                members = []
                for n, i in enumerate(order):
                    off = n * TP_PITCH - span / 2
                    members.append((refs[i], off if axis == 'x' else 0.0, 0.0 if axis == 'x' else off, 0))

                def cost(X, Y, members=members):
                    total = np.zeros(X.shape)
                    for ref, mx, my, _ in members:
                        t = targets[refs.index(ref)]
                        total = total + np.hypot(X + mx - t[0], Y + my - t[1])
                    return total
                centre = (sum(t[0] for t in targets) / len(targets), sum(t[1] for t in targets) / len(targets))
                hit = self.place_group(members, cost, centre, gap=GAP)
                if hit and (best is None or hit[0] < best[0][0]):
                    best = (hit, members)
            if best:
                hit, members = best
                for ref, mx, my, rot in members:
                    self.put(ref, hit[1] + mx, hit[2] + my, rot, f'test pad row ({name})')
                    self.target[ref] = ('near', targets[refs.index(ref)], self.near_of(ref)[0])
                    grouped.add(ref)
        for ref in sorted((r for r in tps if r not in grouped), key=board.ref_key):
            if not self.place_one(ref):
                self.problems.append(f'{ref}: no legal place on the board')

    # -- checks ------------------------------------------------------------------------------------------

    def check(self):
        """Exact checks on the finished placement. Returns (errors, waived, notes)."""
        errors, waived, notes, pocket = [], [], [], []
        refs = sorted((r for r in self.at if self.locked.get(r, {}).get('side') != 'back'), key=board.ref_key)
        polys = {r: [Polygon(p) for p in self.at[r].court] for r in refs}
        for i, a in enumerate(refs):
            for b in refs[i + 1:]:
                if box_gap(self.at[a].court_box, self.at[b].court_box) > 0:
                    continue
                area = sum(p.intersection(q).area for p in polys[a] for q in polys[b])
                if area > 1e-6:
                    both_locked = a in self.locked and b in self.locked
                    item = f'{a}/{b} courtyards overlap by {area:.3f} mm2'
                    in_pocket = (a in POCKET_PARTS and b in self.group) or (b in POCKET_PARTS and a in self.group)
                    (waived if (a in self.group and b in self.group) or both_locked else pocket if in_pocket else errors).append(item)
        for r in refs:
            if r in self.locked:
                continue
            g = self.at[r]
            if not box_on_board(g.solid, (EDGE_TP if g.shape.tp else EDGE) - 1e-6):
                errors.append(f'{r}: closer than {EDGE_TP if g.shape.tp else EDGE} mm to the board edge')
            for name, b, layer in self.zones:
                if layer == 'zone' and box_gap(g.court_box, b) < -1e-6 and self.how.get(r, '').split(',')[0] != 'antenna.json':
                    errors.append(f'{r}: in the keep-out "{name}"')
                if layer == 'tall' and not g.shape.low and box_gap(g.body if r in TALL_BY_BODY else g.court_box, b) < -1e-6:
                    errors.append(f'{r}: taller than an 0402 inside "{name}"')
                if layer == 'box' and box_gap(g.court_box, b) < -1e-6 and not self.in_box_allowed(r):
                    errors.append(f'{r}: in the logo box without a logo pad to reach')
            for p in g.pads:
                if not p['copper']:
                    continue
                for kx, ky in self.knobs:
                    if math.hypot(max(p['box'][0] - kx, 0, kx - p['box'][2]), max(p['box'][1] - ky, 0, ky - p['box'][3])) < KNOB_R - 1e-6:
                        errors.append(f'{r} pad {p["name"]}: within {KNOB_R} mm of a knob centre')
                for name, lx, ly in self.logo_lands:
                    d = math.hypot(max(p['box'][0] - lx, 0, lx - p['box'][2]), max(p['box'][1] - ly, 0, ly - p['box'][3])) - LOGO_LAND / 2
                    if d < LOGO_LAND_CLEAR - 1e-6:
                        errors.append(f'{r} pad {p["name"]}: {d:.2f} mm from the land of logo pad {name}')
            if g.shape.tp:
                for o in refs:
                    if o == r:
                        continue
                    for q in self.at[o].pads:
                        if q['copper']:
                            d = math.hypot(max(q['box'][0] - g.x, 0, g.x - q['box'][2]), max(q['box'][1] - g.y, 0, g.y - q['box'][3])) - 0.5
                            if d < TP_CLEAR - 1e-6:
                                errors.append(f'{r}: {d:.2f} mm from {o} pad {q["name"]} (test pads want {TP_CLEAR} mm)')
        for r in refs:                                        # room for the iron beside each IC
            if not r.startswith('U') or r == self.roles.get('module') or r in self.locked:
                continue
            cb = self.at[r].court_box
            sides = {'left': (cb[0] - IRON_SIDE, cb[1], cb[0], cb[3]), 'right': (cb[2], cb[1], cb[2] + IRON_SIDE, cb[3]),
                     'top': (cb[0], cb[1] - IRON_SIDE, cb[2], cb[1]), 'bottom': (cb[0], cb[3], cb[2], cb[3] + IRON_SIDE)}
            free = [s for s, b in sides.items() if box_on_board(b, 0.0) and
                    not any(o != r and box_gap(self.at[o].court_box, b) < -0.05 and not self.at[o].shape.low for o in refs)]
            if not free:
                notes.append(f'{r}: no side has {IRON_SIDE} mm free of parts taller than an 0402')
        for r in sorted(self.parts):
            if r not in self.at:
                errors.append(f'{r}: not placed')
            elif not self.shape(r).has_court:
                notes.append(f'{r}: footprint {self.parts[r]["footprint"]} has no courtyard; its extent was used')
        return errors, waived, notes, pocket

    # -- output ------------------------------------------------------------------------------------------

    def table(self):
        rows = []
        for ref in sorted(self.parts, key=board.ref_key):
            g = self.at.get(ref)
            if g is None:
                rows.append((ref, None, None, None, self.parts[ref].get('near'), None, 'NOT PLACED'))
                continue
            near = self.parts[ref].get('near')
            dist, flag = None, ''
            if near and near.partition('.')[0] in self.at:
                conn = self.conn_pads(ref, near)
                tp = self.pad_point(near, (g.x, g.y))
                pts = [p['c'] for p in g.pads if p['name'] in conn] or [(g.x, g.y)]
                dist = min(math.hypot(px - tp[0], py - tp[1]) for px, py in pts)
                if dist > NEAR_FLAG and ref not in self.locked:
                    flag = 'FAR'
            how = self.how.get(ref, '')
            if ref in NEAR_OVERRIDE and 'override' in how:
                flag = (flag + ' ' if flag else '') + 'near -> ' + NEAR_OVERRIDE[ref][0]
            rows.append((ref, g.x, g.y, g.rot, near, dist, (how + ('; ' + flag if flag else '')).strip()))
        return rows

    def write(self):
        current = json.loads(self.placement_path.read_text()) if self.placement_path.exists() else dict(self.stored)
        out = {ref: e for ref, e in current.items() if e.get('locked')}          # locked entries exactly as they are now
        for ref in sorted(self.at, key=board.ref_key):
            if ref in out:
                continue
            g = self.at[ref]
            out[ref] = dict(x=r3(g.x), y=r3(g.y), rot=g.rot, locked=False)
        lines = [f'  {json.dumps(ref)}: {json.dumps(out[ref])}' for ref in out]
        tmp = self.placement_path.with_suffix('.json.place-tmp')
        tmp.write_text('{\n' + ',\n'.join(lines) + '\n}\n')
        os.replace(tmp, self.placement_path)
        return len(out)

    def run(self, circuit_dir):
        self.circuit_dir = circuit_dir
        self.place_locked()
        self.keepouts()
        self.place_antenna_match()
        self.place_pocket()
        for t in TEMPLATES:
            if t['anchor'] in HINTS:
                self.place_template(t)
        self.place_rows()
        self.place_rest()
        self.links = self.all_links()
        log(f'first placement: ratsnest {self.ratsnest()[0]:.1f} mm, {self.ratsnest()[1]} crossings')
        self.improve()
        self.place_test_pads()


def segments_cross(a, b, c, d):
    """Do two segments cross properly (not merely touch at an end)?"""
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    s1, s2, s3, s4 = side(a, b, c), side(a, b, d), side(c, d, a), side(c, d, b)
    return (s1 * s2 < -1e-9) and (s3 * s4 < -1e-9)


# ---------------------------------------------------------------------------------------------------------
# Picture
# ---------------------------------------------------------------------------------------------------------

BLOCK_COLOUR = {'power': '#e4572e', 'module': '#4d9de0', 'camera': '#7b61ff', 'sd': '#e1bc29', 'controls': '#3bb273',
                'sensors': '#d36ba6', 'antenna': '#ff8c42', 'mechanical': '#888888'}


def picture(pl, folder, scale=24, window=None, name='placement'):
    """The placement as an SVG (and a PNG if Chromium is there): courtyards, pads, keep-outs, each part's line to its "near" pad."""
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    x0, y0, x1, y1 = window or (-1.0, -3.5, W + 1.0, H + 1.0)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{(x1 - x0) * scale:.0f}" height="{(y1 - y0) * scale:.0f}" '
         f'viewBox="{x0} {y0} {x1 - x0} {y1 - y0}" font-family="Helvetica, Arial, sans-serif">',
         f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" fill="#101418"/>',
         f'<rect x="0" y="0" width="{W}" height="{H}" rx="{board.CORNER_R}" fill="#1d2a24" stroke="#9fd0b6" stroke-width="0.08"/>']
    s = pl.M['slot']
    o.append(f'<rect x="{s[0]:.3f}" y="{s[1]:.3f}" width="{s[2] - s[0]:.3f}" height="{s[3] - s[1]:.3f}" rx="0.5" fill="#101418" stroke="#9fd0b6" stroke-width="0.08"/>')
    for zname, b, layer in pl.zones:
        colour = {'zone': '#f2c14e', 'tall': '#5fa8d3', 'box': '#d36ba6'}[layer]
        o.append(f'<rect x="{b[0]:.3f}" y="{b[1]:.3f}" width="{b[2] - b[0]:.3f}" height="{b[3] - b[1]:.3f}" fill="{colour}" fill-opacity="0.10" '
                 f'stroke="{colour}" stroke-width="0.04" stroke-dasharray="0.3 0.2"><title>{zname}</title></rect>')
    for kx, ky in pl.knobs:
        o.append(f'<circle cx="{kx}" cy="{ky}" r="{KNOB_R}" fill="none" stroke="#f2c14e" stroke-width="0.05" stroke-dasharray="0.3 0.2"/>')
    for _, lx, ly in pl.logo_lands:
        o.append(f'<circle cx="{lx:.3f}" cy="{ly:.3f}" r="{LOGO_LAND / 2}" fill="#d9a441"/>')
        o.append(f'<circle cx="{lx:.3f}" cy="{ly:.3f}" r="{LOGO_LAND / 2 + LOGO_LAND_CLEAR}" fill="none" stroke="#d36ba6" stroke-width="0.04"/>')
    for ref in sorted(pl.at, key=board.ref_key):
        g = pl.at[ref]
        if pl.locked.get(ref, {}).get('side') == 'back':
            continue
        colour = BLOCK_COLOUR.get(pl.parts[ref].get('block'), '#888888')
        locked = ref in pl.locked
        for poly in g.court:
            pts = ' '.join(f'{x:.3f},{y:.3f}' for x, y in poly)
            o.append(f'<polygon points="{pts}" fill="{colour}" fill-opacity="{0.10 if locked else 0.22}" stroke="{colour}" stroke-width="0.05"'
                     + (' stroke-dasharray="0.4 0.2"' if locked else '') + '/>')
        for p in g.pads:
            b = p['box']
            if p['npth']:
                o.append(f'<circle cx="{p["c"][0]:.3f}" cy="{p["c"][1]:.3f}" r="{p["drill"] / 2:.3f}" fill="#101418" stroke="#9fd0b6" stroke-width="0.05"/>')
            elif p['copper']:
                rx = 0.5 if g.shape.tp else 0.04
                fill = '#d9a441' if pl.parts[ref].get('fit', True) is not False or g.shape.bare else '#8a7a55'
                o.append(f'<rect x="{b[0]:.3f}" y="{b[1]:.3f}" width="{b[2] - b[0]:.3f}" height="{b[3] - b[1]:.3f}" rx="{rx}" fill="{fill}"/>')
    for ref, (kind, point, label) in pl.target.items():
        g = pl.at.get(ref)
        if g is not None and kind == 'near':
            o.append(f'<path d="M{g.x:.3f} {g.y:.3f} L{point[0]:.3f} {point[1]:.3f}" stroke="#ffffff" stroke-opacity="0.35" stroke-width="0.04"/>')
    for ref in sorted(pl.at, key=board.ref_key):
        g = pl.at[ref]
        if pl.locked.get(ref, {}).get('side') == 'back':
            continue
        small = (g.court_box[2] - g.court_box[0]) < 2.4 and (g.court_box[3] - g.court_box[1]) < 2.4
        size = 0.42 if small else 0.7
        vertical = (g.court_box[3] - g.court_box[1]) > (g.court_box[2] - g.court_box[0]) * 1.3
        tr = f' transform="rotate(-90 {g.x:.3f} {g.y:.3f})"' if vertical else ''
        o.append(f'<text x="{g.x:.3f}" y="{g.y + size * 0.35:.3f}" font-size="{size}" text-anchor="middle" fill="#ffffff"{tr}>{ref}</text>')
    for gx in range(0, int(W) + 1, 5):
        o.append(f'<text x="{gx}" y="-0.6" font-size="0.9" text-anchor="middle" fill="#9fd0b6">{gx}</text>')
        o.append(f'<path d="M{gx} -0.4 V0" stroke="#9fd0b6" stroke-width="0.05"/>')
    for gy in range(0, int(H) + 1, 5):
        o.append(f'<text x="-0.3" y="{gy + 0.3}" font-size="0.9" text-anchor="end" fill="#9fd0b6">{gy}</text>')
    o.append('</svg>')
    svg = folder / f'{name}.svg'
    svg.write_text('\n'.join(o) + '\n')
    made = [svg]
    png = folder / f'{name}.png'
    if board.svg_to_png(svg, png, width=int((x1 - x0) * scale), background='#101418'):
        made.append(png)
    return made


# ---------------------------------------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--circuit', default=board.CIRCUIT, help='folder of circuit files')
    ap.add_argument('--placement', default=board.P4 / 'placement.json', help='placement file to read and write')
    ap.add_argument('--picture', help='folder for placement.svg and placement.png')
    ap.add_argument('--window', action='append', default=[], help='with --picture: also a close-up, NAME=x0,y0,x1,y1 (may be repeated)')
    ap.add_argument('--dry-run', action='store_true', help='write nothing')
    a = ap.parse_args()

    pl = Placer(a.circuit, a.placement)
    pl.run(a.circuit)
    errors, waived, notes, pocket = pl.check()
    rows = pl.table()

    print(f'{"ref":7}{"x":>8}{"y":>8}{"rot":>5}  {"near":10}{"dist":>6}  how')
    for ref, x, y, rot, near, dist, how in rows:
        if x is None:
            print(f'{ref:7}{"-":>8}{"-":>8}{"-":>5}  {str(near or "-"):10}{"-":>6}  {how}')
            continue
        print(f'{ref:7}{x:8.3f}{y:8.3f}{rot:5d}  {str(near or "-"):10}{("%.2f" % dist) if dist is not None else "-":>6}  {how}')
    length, cross = pl.ratsnest()
    print(f'\n{len(pl.at)} of {len(pl.parts)} parts placed ({len(pl.locked)} locked entries kept); ratsnest off the planes {length:.1f} mm, {cross} crossings')
    far = [r for r in rows if 'FAR' in r[6]]
    print(f'\n{len(far)} parts further than {NEAR_FLAG} mm from their "near" pad, and what stands beside that pad:')
    for r in far:
        why = NEAR_OVERRIDE[r[0]][1] if r[0] in NEAR_OVERRIDE and 'override' in r[6] else ''
        print(f'  {r[0]:6} {r[5]:5.1f} mm from {r[4]:9} {", ".join(pl.blockers(r[0])[:4]) or "open ground: later in the queue than its neighbours"}' + (f'  [{why}]' if why else ''))
    for t in TEMPLATES:
        if t['anchor'] in pl.at:
            g = pl.at[t['anchor']]
            print(f'\n{t["anchor"]}: rotation {g.rot} at ({g.x}, {g.y}) with ' + ', '.join(r for r in t['members'] if r in pl.at) + f': {t["why"]}')
    for title, items in (('notes', pl.notes + notes), ('waived (control group or both locked)', waived),
                         ('courtyard overlaps in the pocket round the LED (the board tool lists these; lands and bodies clear, see controls.json "FET row")', pocket),
                         ('PROBLEMS', pl.problems + errors)):
        if items:
            print(f'\n{title}:')
            for item in items:
                print(f'  {item}')
    if not pl.problems and not errors:
        print('\nno placement problems found by this script\'s own checks')
    if not a.dry_run:
        n = pl.write()
        print(f'\n{pl.placement_path}: {n} entries written')
    if a.picture:
        made = picture(pl, a.picture)
        for w in a.window:
            name, _, box = w.partition('=')
            made += picture(pl, a.picture, scale=60, window=tuple(float(v) for v in box.split(',')), name=name)
        print('picture: ' + ', '.join(str(m) for m in made))
    return 1 if pl.problems or errors else 0


if __name__ == '__main__':
    sys.exit(main())
