#!/usr/bin/env python3
"""Check the supply copper of the routed ESP32-P4 beta board, from the board file with its zones filled.

Run:  python3 tools/check_p4_routing.py [--board hardware/beta/p4/gxb.kicad_pcb] [--report hardware/beta/p4/gxb.route-report.json]

tools/build_p4_all.py runs it after KiCad has filled the zones and fails the build if it exits 1. Each check is a
figure measured on the copper as it is in the file, against a limit; the figures go into the route report under
"supply_checks" whether they pass or not.

How the figures are measured.
- Resistance: the net's copper (tracks, pads, via lands and, for a poured net, the filled zone) is sampled on a
  square grid per layer; neighbouring copper cells are joined by the sheet resistance (SHEET_MOHM per square: 1 oz
  copper at 20 C), a via's barrel joins its layers (0.3 mm hole, 20 um plating), the two end pads are held at one
  potential each, and the network is solved for 1 A. It is direct-current resistance of the copper only, no parts.
- Vias in parallel: from the same solution, the share of the current in each via. A layer change is a group of
  vias (within VIA_GROUP of each other) that carries most of the current; no single via may carry more than
  VIA_SHARE_MAX of it.
- Width of the 3.3 V pour: the In2 copper of the net (filled zone and tracks) is sampled at 0.05 mm, and the widest
  disc that can be slid through it from the regulator's output vias to a load's via is found (distance transform,
  then connectivity at each width). That diameter is the narrowest width on the best path.
- Ground edge: every track and via against the whole band GROUND_EDGE wide round the antenna's keep-out, worked out
  here from the rule areas, on every layer. Only ground and the nets of the radio-frequency class may be in it (the
  router's own band has an opening for those nets on the front; this check has none). And the gaps between the
  ground vias along the keep-out's edge: every ground via or plated ground hole within GROUND_EDGE of the keep-out
  is put on a line ANTENNA_RING outside its edge, and the gaps are measured along that line, round the corners,
  from the point where the line comes onto the board to the point where it leaves (the line is closed; it is
  taken from a point off the board, so that no gap is cut in two).
- Light branches: for every supply net, the copper with its narrow tracks taken away. A narrow track is excused
  only where it ends on a pad that is a supply load, and only for the first NECK_REACH of its own length outside
  that pad, followed along the track (for a pad narrower than the class width, a fine-pitch connector's: the
  first FINE_REACH, as long as the track keeps the width it left the pad with: its escape). Narrow copper that
  merely lies near such a pad is not excused. Every pad that is not light (route_p4_b.light_ref: an IC pin, a
  connector, a bulk capacitor) must still reach the net's source pad (the pin of type power_out in the circuit
  files) through what is left. Done twice: with "narrow" meaning under the router's neck for a supply load (three
  quarters of the class width; anything under it is a light branch), and with "narrow" meaning under the class
  width. Both fail the build; the second excepts the nets named in UNDER_CLASS_WIDTH, each with its reason.
- Vias and the back's artwork: every via's land against the rule areas that forbid vias (on any layer: a through
  via has a land on all of them) and against the mask openings of the logo and the contact row on the back.
"""
import argparse
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import pcbnew
import shapely
from scipy import ndimage, sparse
from scipy.sparse import csgraph
from scipy.sparse.linalg import spsolve
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

sys.path.insert(0, str(Path(__file__).resolve().parent))
import route_p4_b as rb

ROOT = Path(__file__).resolve().parents[1]
P4 = ROOT / 'hardware/beta/p4'

SHEET_MOHM = 0.5              # 1 oz copper, 20 C
RHO = 1.72e-8                 # ohm metre, for the via barrels
VIA_PLATING = 20e-6           # hole copper (fab-rules.json, order: "Standard (20um)")
LAYER_Z = {'F.Cu': 0.0, 'In1.Cu': 0.22, 'In2.Cu': 1.29, 'B.Cu': 1.51}      # mm below the front copper (PCBWay's 1.6 mm structure)
VIA_GROUP = 2.5               # vias this close together are one layer change
VIA_SHARE_MAX = 0.85          # of the current of one layer change, in one via
LIMITS = dict(cell_path_mohm=30.0,           # 22.5 as laid; the trunk at 0.6 mm instead of 1.5 reads 36, so 40 would not catch it
              module_width=2.0, load_width=0.8, card_caps_mohm=10.0, reg_ground_vias=3, reg_vout_vias=3,
              camera_ground_vias=3, cell_minus_vias=3, ground_via_reach=9.0, back_tracks=0,
              antenna_gap=3.0,               # between neighbours of the ground row along the antenna keep-out (laid at 2.5)
              antenna_feed_gap=3.5,          # the one gap the feed passes through (2.0 with a via on each side of the feed, 3.1 with
                                             # the right one alone: the left one has a single place, between two pads)
              reg_pin_cap_mohm=1.5,          # U101 VIN and VOUT pin to the nearest capacitor (the straps give 0.66; the board of
                                             # December 2 morning, with 0.22 mm necks, had 2.51 and 1.03)
              cam_2v8_mohm=18.5,             # regulator to connector over front copper alone (17.0 as laid; 19.0 with every 0.4 mm
                                             # stretch at 0.3; 21.1 with the leg between its capacitors at 0.2; 46.8 with two vias before)
              module_bulk_mohm=3.5,          # C201's 3.3 V pad to module pad 85 (it stood behind 18.2 mOhm on December 2)
              mask_opening_gap=0.3)          # a via's land from any mask opening of the logo or the contact row on the back
CELL_PLUS, CELL_MINUS, FET, REG = 'J101', 'J102', 'Q101', 'U101'
REG_VIN, REG_VOUT, REG_GND = '10', '6', '8'
REG_GROUND_PADS = (('C104', '2'), ('C105', '2'), ('C106', '2'), ('C202', '2'), ('U101', '2'), ('U101', '3'), ('U101', '8'))
MODULE, MODULE_3V3 = 'U201', ('84', '85', '86')
SMALL_LOADS = (('J401', '4'), ('U301', '1'), ('U302', '1'), ('U303', '1'))
MODULE_BULK = ('C201', '1')
CARD_CAPS = (('C403', '1'), ('C404', '1'))
CARD_CAP_GROUNDS = (('C403', '2'), ('C404', '2'))
CAM = dict(reg=('U301', '5'), conn=('J301', '1'), caps=(('C307', '1'), ('C308', '1')), ground=('J301', '2'))
ANTENNA_ROW = rb.GROUND_EDGE  # a ground via within this of the keep-out's edge belongs to the antenna row
ANTENNA_RING = 0.55           # the row's gaps are measured along a line this far outside the keep-out's edge
NECK_REACH = 0.5              # a supply track that ends on a supply load's pad may be narrower than its class for this much of
                              # its length outside the pad (the router's neck at a pad lies inside the pad: on the board of
                              # December 2 evening nothing needed any of it),
FINE_REACH = 2.6              # or for this much if the pad is narrower than the class width and the track keeps the width it
                              # left the pad with (the camera connector's 0.18 mm pads: the fan-out of
                              # tools/route_p4_camera.py escapes them on 0.15 mm tracks up to 2.44 mm long)
UNDER_CLASS_WIDTH = {         # nets that may have a load behind a stretch under class width (never under the neck), with the reason
    'CAM_2V8': 'its first leg, U301.5 to C308.1, is 0.3 mm: C308 stands below C310 with 0.63 mm between their pads, where a 0.4 mm track '
               'needs 0.7, and the 0.4 mm way round is a third longer (tools/route_p4_power.py, analog_supply). LIMITS, cam_2v8_mohm '
               'bounds what that may cost',
}
BACK_ARTWORK = ('G1', 'J201')  # the logo and the contact row: their mask openings on the back are the product's face
CIRCUIT = P4 / 'circuit'

T0 = time.time()


def log(*a):
    print(f'[{time.time() - T0:5.1f}s]', *a, flush=True)


class Copper:
    """The board's copper as shapes, by net and layer. Coordinates are page millimetres, as in the file."""

    def __init__(self, path):
        self.board = b = pcbnew.LoadBoard(str(path))
        self.layers = [b.GetLayerName(l) for l in b.GetEnabledLayers().CuStack()]
        self.lid = {b.GetLayerName(l): l for l in b.GetEnabledLayers().CuStack()}
        ps = pcbnew.SHAPE_POLY_SET()
        b.GetBoardPolygonOutlines(ps, True)
        self.outline = rb.polyset_to_shapely(ps)
        self.ox, self.oy = self.outline.bounds[0], self.outline.bounds[1]
        self.tracks = defaultdict(list)       # (net, layer) -> shapes
        self.track_items = []                 # (net, layer, shape, width, length)
        self.track_ends = []                  # the same tracks' two ends, in the same order
        self.vias = defaultdict(list)         # net -> (x, y, land diameter, drill)
        self.pads = {}                        # (ref, pad) -> dict(net, x, y, shapes by layer, hole)
        self.zone = defaultdict(list)         # (net, layer) -> filled shapes
        for t in b.GetTracks():
            net = str(t.GetNetname())
            if t.Type() == pcbnew.PCB_VIA_T:
                self.vias[net].append((t.GetPosition().x / 1e6, t.GetPosition().y / 1e6, t.GetWidth(pcbnew.F_Cu) / 1e6, t.GetDrillValue() / 1e6))
                continue
            name = b.GetLayerName(t.GetLayer())
            a, e = (t.GetStart().x / 1e6, t.GetStart().y / 1e6), (t.GetEnd().x / 1e6, t.GetEnd().y / 1e6)
            g = (LineString([a, e]) if a != e else Point(a)).buffer(t.GetWidth() / 2e6, quad_segs=8)
            self.tracks[(net, name)].append(g)
            self.track_items.append((net, name, g, t.GetWidth() / 1e6, math.hypot(e[0] - a[0], e[1] - a[1])))
            self.track_ends.append((a, e))
        for fp in b.GetFootprints():
            ref = str(fp.GetReference())
            for pad in fp.Pads():
                if not pad.GetNumber():
                    continue
                shapes = {}
                for name, lid in self.lid.items():
                    if pad.IsOnLayer(lid):
                        ps = pcbnew.SHAPE_POLY_SET()
                        pad.TransformShapeToPolygon(ps, lid, 0, 5000, pcbnew.ERROR_INSIDE)
                        g = rb.polyset_to_shapely(ps)
                        if g is not None:
                            shapes[name] = g
                if not shapes:
                    continue
                key = (ref, str(pad.GetNumber()))
                rec = dict(net=str(pad.GetNetname()), x=pad.GetPosition().x / 1e6, y=pad.GetPosition().y / 1e6, shapes=shapes,
                           hole=pad.GetDrillSize().x / 1e6 if pad.HasHole() and pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH else 0.0)
                if key in self.pads:                                   # several pads of one name: one piece of copper for our purposes
                    for name, g in shapes.items():
                        self.pads[key]['shapes'][name] = unary_union([self.pads[key]['shapes'].get(name, g), g])
                    self.pads[key]['hole'] = max(self.pads[key]['hole'], rec['hole'])
                else:
                    self.pads[key] = rec
        for z in b.Zones():
            if z.GetIsRuleArea():
                continue
            for name, lid in self.lid.items():
                if z.IsOnLayer(lid):
                    g = rb.polyset_to_shapely(z.GetFilledPolysList(lid))
                    if g is not None:
                        self.zone[(str(z.GetNetname()), name)].append(g)
        self._front = {}

    def bxy(self, x, y):
        return [round(x - self.ox, 2), round(y - self.oy, 2)]

    def pad(self, ref, num):
        if (ref, num) not in self.pads:
            raise SystemExit(f'check_p4_routing: {ref} pad {num} is not on the board')
        return self.pads[(ref, num)]

    def layer_copper(self, net, name, pour=True):
        parts = list(self.tracks.get((net, name), []))
        parts += [Point(x, y).buffer(d / 2, quad_segs=8) for x, y, d, _ in self.vias.get(net, [])]
        parts += [p['shapes'][name] for p in self.pads.values() if p['net'] == net and name in p['shapes']]
        if pour:
            parts += self.zone.get((net, name), [])
        return unary_union(parts) if parts else None

    def front_pieces(self, net):
        """The net's front-layer copper without the pour, as separate pieces: tracks, pads and via lands."""
        if net not in self._front:
            g = self.layer_copper(net, 'F.Cu', pour=False)
            self._front[net] = [] if g is None else list(g.geoms) if hasattr(g, 'geoms') else [g]
        return self._front[net]

    def piece_of(self, ref, num):
        p = self.pad(ref, num)
        pt = Point(p['x'], p['y'])
        return next((g for g in self.front_pieces(p['net']) if g.buffer(1e-4).contains(pt)), None)

    def vias_on(self, piece, net):
        return [v for v in self.vias.get(net, []) if piece is not None and piece.buffer(1e-4).contains(Point(v[0], v[1]))]


def raster(geom, x0, y0, nx, ny, g):
    if geom is None:
        return np.zeros((ny, nx), bool)
    shapely.prepare(geom)
    X, Y = np.meshgrid(x0 + g * np.arange(nx), y0 + g * np.arange(ny))
    return shapely.contains_xy(geom, X, Y)


def solve(cu, net, src, dst, grid, pour=True, watch=(), only=None):
    """Resistance in milliohm between two pads (ref, number) over the net's copper, the share of the current in each
    via, and the current through each watched pad (as a fraction of the whole). only: a layer name; the copper of
    that layer alone, no via."""
    layers = [n for n in cu.layers if cu.layer_copper(net, n, pour) is not None and (cu.tracks.get((net, n)) or (pour and cu.zone.get((net, n)))
                                                                                    or n == 'F.Cu')]
    if only:
        layers = [n for n in layers if n == only]
    geoms = {n: cu.layer_copper(net, n, pour) for n in layers}
    b = unary_union([g.envelope for g in geoms.values()]).bounds
    x0, y0 = b[0] - 2 * grid, b[1] - 2 * grid
    nx, ny = int((b[2] - b[0]) / grid) + 5, int((b[3] - b[1]) / grid) + 5
    masks = {n: raster(geoms[n], x0, y0, nx, ny, grid) for n in layers}
    idx, count = {}, 0
    for n in layers:
        a = np.full((ny, nx), -1, np.int64)
        k = int(masks[n].sum())
        a[masks[n]] = count + np.arange(k)
        idx[n], count = a, count + k
    gs = 1.0 / (SHEET_MOHM * 1e-3)
    rows, cols, vals = [], [], []

    def link(i, j, g):
        rows.extend([i, j])
        cols.extend([j, i])
        vals.extend([g, g])
    for n in layers:
        a = idx[n]
        for u, v in ((a[:, :-1], a[:, 1:]), (a[:-1, :], a[1:, :])):
            m = (u >= 0) & (v >= 0)
            i, j = u[m], v[m]
            rows.extend(i.tolist() + j.tolist())
            cols.extend(j.tolist() + i.tolist())
            vals.extend([gs] * (2 * len(i)))
    extra = count
    barrels = []                                   # (via index, node a, node b, conductance)
    vias = cu.vias.get(net, []) + [(p['x'], p['y'], p['hole'] + 0.3, p['hole']) for p in cu.pads.values() if p['net'] == net and p['hole'] > 0]
    if only:
        vias = []
    for k, (vx, vy, land, drill) in enumerate(vias):
        ci, cj = int(round((vx - x0) / grid)), int(round((vy - y0) / grid))
        r = max(1, int(round((drill / 2 + grid) / grid)))
        nodes = []
        for n in layers:
            a = idx[n][max(0, cj - r):cj + r + 1, max(0, ci - r):ci + r + 1]
            cells = a[a >= 0]
            if len(cells) == 0:
                continue
            node = extra
            extra += 1
            for c in cells.tolist():
                link(node, c, gs * 20)
            nodes.append((LAYER_Z[n], node))
        nodes.sort()
        for (z1, n1), (z2, n2) in zip(nodes, nodes[1:]):
            g = math.pi * drill * 1e-3 * VIA_PLATING / (RHO * (z2 - z1) * 1e-3)
            link(n1, n2, g)
            barrels.append((k, n1, n2, g))
    ends = []
    for ref, num in (src, dst):
        p = cu.pad(ref, num)
        node = extra
        extra += 1
        got = 0
        for n in layers:
            if n in p['shapes']:
                m = raster(p['shapes'][n], x0, y0, nx, ny, grid) & masks[n]
                for c in idx[n][m].tolist():
                    link(node, c, gs * 20)
                    got += 1
        if not got:
            return dict(mohm=None, why=f'{ref}.{num} has no copper of {net} on the grid')
        ends.append(node)
    G = sparse.coo_matrix((vals, (rows, cols)), shape=(extra, extra)).tocsr()
    ncomp, lab = csgraph.connected_components(G, directed=False)
    if lab[ends[0]] != lab[ends[1]]:
        return dict(mohm=None, why=f'{src[0]}.{src[1]} and {dst[0]}.{dst[1]} are not joined by the copper of {net}')
    keep = np.nonzero(lab == lab[ends[0]])[0]
    remap = np.full(extra, -1, np.int64)
    remap[keep] = np.arange(len(keep))
    Gk = G[keep][:, keep]
    Lp = sparse.diags(np.asarray(Gk.sum(axis=1)).ravel()) - Gk
    s, t = remap[ends[0]], remap[ends[1]]
    free = np.array([i for i in range(len(keep)) if i != t])
    rhs = np.zeros(len(keep))
    rhs[s] = 1.0
    v = np.zeros(len(keep))
    v[free] = spsolve(Lp[free][:, free].tocsc(), rhs[free])
    out = dict(mohm=round(float(v[s]) * 1e3, 2), grid_mm=grid, layers=layers)
    share = defaultdict(float)
    for k, n1, n2, g in barrels:
        if remap[n1] >= 0 and remap[n2] >= 0:
            share[k] = max(share[k], abs(v[remap[n1]] - v[remap[n2]]) * g)
    out['vias'] = [dict(xy=cu.bxy(vias[k][0], vias[k][1]), share=round(float(i), 3)) for k, i in sorted(share.items()) if i > 0.02]
    for ref, num in watch:
        p = cu.pad(ref, num)
        through = 0.0
        for n in layers:
            if n not in p['shapes']:
                continue
            m = raster(p['shapes'][n], x0, y0, nx, ny, grid) & masks[n]
            a = idx[n]
            for (u, mu), (w, mw) in (((a[:, :-1], m[:, :-1]), (a[:, 1:], m[:, 1:])), ((a[:-1, :], m[:-1, :]), (a[1:, :], m[1:, :]))):
                e = (u >= 0) & (w >= 0) & (mu != mw)
                i, j = remap[u[e]], remap[w[e]]
                ok = (i >= 0) & (j >= 0)
                through += float(np.abs(v[i[ok]] - v[j[ok]]).sum()) * gs
        out.setdefault('through', {})[f'{ref}.{num}'] = round(through / 2, 3)
    return out


def layer_changes(res):
    """Groups of vias that carry the path's current, and the largest share of one via in each."""
    groups = []
    for v in sorted(res.get('vias', []), key=lambda v: -v['share']):
        g = next((g for g in groups if any(math.hypot(v['xy'][0] - w['xy'][0], v['xy'][1] - w['xy'][1]) <= VIA_GROUP for w in g)), None)
        if g is None:
            groups.append([v])
        else:
            g.append(v)
    out = []
    for g in groups:
        total = sum(v['share'] for v in g)
        if total < 0.5:                       # a side branch, not the path
            continue
        out.append(dict(at=g[0]['xy'], vias=len(g), current=round(total, 2), largest_share=round(max(v['share'] for v in g) / total, 2)))
    return out


def pour_widths(cu, net, layer, sources, loads, grid=0.05):
    """sources: [(x, y)] vias; loads: {name: [(x, y)]}. Returns {name: widest disc (mm) that passes from a source to the load}."""
    geom = cu.layer_copper(net, layer)
    b = cu.outline.bounds
    nx, ny = int((b[2] - b[0]) / grid) + 3, int((b[3] - b[1]) / grid) + 3
    mask = raster(geom, b[0], b[1], nx, ny, grid)
    edt = ndimage.distance_transform_edt(mask) * grid
    Y, X = np.mgrid[0:ny, 0:nx]

    def near(pts, r):
        m = np.zeros((ny, nx), bool)
        for x, y in pts:
            m |= (X * grid + b[0] - x) ** 2 + (Y * grid + b[1] - y) ** 2 <= r * r
        return m
    out = {}
    widths = np.arange(0.2, 8.01, 0.1)
    labels = {}
    for name, pts in loads.items():
        best = 0.0
        if pts and sources:
            lo, hi = 0, len(widths) - 1
            while lo <= hi:                   # connectivity only falls as the disc grows: bisect
                mid = (lo + hi) // 2
                w = float(widths[mid])
                if mid not in labels:
                    labels[mid] = ndimage.label(edt >= w / 2 - 1e-9, structure=np.ones((3, 3)))[0]
                lab = labels[mid]
                a = set(np.unique(lab[near(sources, w / 2 + 0.5) & (lab > 0)]).tolist())
                c = set(np.unique(lab[near(pts, w / 2 + 0.5) & (lab > 0)]).tolist())
                if a & c:
                    best, lo = w, mid + 1
                else:
                    hi = mid - 1
        out[name] = round(best, 2)
    return out


def sources():
    """{net: (ref, pad)}: the pin of type power_out on each net, from the circuit files."""
    out = {}
    for f in sorted(CIRCUIT.glob('*.json')):
        for part in json.loads(f.read_text()).get('parts', []):
            for pin in part.get('pins', []):
                if pin.get('type') == 'power_out' and pin.get('net'):
                    out.setdefault(pin['net'], (part['ref'], str(pin['pad'])))
    return out


def excused(cu, net, width, reach):
    """The narrow track of a net (narrower than `width`) that its supply loads' pads excuse. reach: {pad key:
    (millimetres of any narrow track, millimetres of track that keeps its first width)}. From each such pad, every
    narrow track that ends on it is followed along its own length, from segment to segment while exactly one narrow
    segment goes on from the end, and is excused up to that length outside the pad. Returns {index into
    cu.track_items: [shapes]}."""
    from shapely.ops import substring
    idx = [i for i, t in enumerate(cu.track_items) if t[0] == net and t[3] < width - 1e-6]
    at = defaultdict(list)                        # (layer, x, y) -> narrow segments that end there
    key = lambda name, p: (name, round(p[0], 3), round(p[1], 3))
    for i in idx:
        for p in cu.track_ends[i]:
            at[key(cu.track_items[i][1], p)].append(i)
    out = defaultdict(list)
    for pk, (any_mm, same_mm) in reach.items():
        p = cu.pads[pk]
        for name, shape in p['shapes'].items():
            pshape = shape.buffer(0.005)
            for first in idx:
                if cu.track_items[first][1] != name:
                    continue
                a, e = cu.track_ends[first]
                for start in {a, e}:
                    if not pshape.contains(Point(start)):
                        continue
                    i, here, pad, used, seen = first, start, pshape, 0.0, set()
                    w0 = cu.track_items[first][3]
                    while i not in seen:
                        seen.add(i)
                        _, _, g, w, length = cu.track_items[i]
                        a2, e2 = cu.track_ends[i]
                        far = e2 if key(name, a2) == key(name, here) else a2
                        limit = same_mm if abs(w - w0) < 1e-6 else any_mm
                        if here == far:
                            out[i].append(g)
                            break
                        line = LineString([here, far])
                        outside = line.difference(pad).length if pad is not None else line.length
                        if used + outside <= limit + 1e-6:
                            out[i].append(g)
                            used += outside
                            nxt = [j for j in at[key(name, far)] if j != i and j not in seen]
                            if len(nxt) != 1:
                                break                              # the track ends, joins wider copper, or branches
                            i, here, pad = nxt[0], far, None
                        else:
                            keep = line.length - outside + max(0.0, limit - used)
                            if keep > 1e-6:
                                out[i].append(substring(line, 0.0, keep).buffer(w / 2, quad_segs=8))
                            break
    return out


def full_width_reach(cu, net, width, source, reach):
    """The net's copper with its narrow tracks taken away (narrower than `width`, except what excused() allows at
    its loads' pads: reach as there): which pads still reach the source pad? Returns (set of pad keys that do, the
    narrow stretches as (layer, width, mm not excused, [x, y] in board coordinates))."""
    from shapely.strtree import STRtree
    items = []                                    # (layer, shape)
    parent = []

    def add(layer, g):
        items.append((layer, g))
        parent.append(len(parent))
        return len(parent) - 1

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def join(a, b):
        parent[find(a)] = find(b)
    polys = lambda g: [q for q in (g.geoms if hasattr(g, 'geoms') else [g]) if q.geom_type == 'Polygon' and not q.is_empty]
    pad_node = {}
    for key, p in cu.pads.items():
        if p['net'] != net:
            continue
        nodes = [add(name, g) for name, g in p['shapes'].items()]
        if p['hole'] > 0:
            for n in nodes[1:]:
                join(nodes[0], n)
        pad_node[key] = nodes[0]
    ok = excused(cu, net, width, reach)
    narrow = []
    for i, (tnet, name, g, w, length) in enumerate(cu.track_items):
        if tnet != net:
            continue
        if w >= width - 1e-6:
            add(name, g)
            continue
        keep = unary_union(ok[i]) if i in ok else None
        for q in polys(keep) if keep is not None else []:
            add(name, q)
        out = g.difference(keep) if keep is not None else g
        if not out.is_empty and out.area > 1e-4:
            c = out.centroid
            narrow.append((name, round(w, 3), round(out.area / w, 2), cu.bxy(c.x, c.y)))
    for x, y, d, _ in cu.vias.get(net, []):
        nodes = [add(name, Point(x, y).buffer(d / 2, quad_segs=8)) for name in cu.layers]
        for n in nodes[1:]:
            join(nodes[0], n)
    for name in cu.layers:
        for z in cu.zone.get((net, name), []):
            for q in polys(z):
                add(name, q)
    for name in cu.layers:
        idx = [i for i, (l, _) in enumerate(items) if l == name]
        if len(idx) < 2:
            continue
        geoms = [items[i][1] for i in idx]
        tree = STRtree(geoms)
        a, b = tree.query(geoms, predicate='intersects')
        for i, j in zip(a.tolist(), b.tolist()):
            if i < j:
                join(idx[i], idx[j])
    if source not in pad_node:
        return set(), narrow
    root = find(pad_node[source])
    return {k for k, n in pad_node.items() if find(n) == root}, narrow


def mask_openings(board, refs):
    """Shapes of everything these footprints open in the back's solder mask (drawings on B.Mask, and pads that are on it)."""
    out = []
    lid = pcbnew.B_Mask
    for fp in board.GetFootprints():
        if str(fp.GetReference()) not in refs:
            continue
        for g in fp.GraphicalItems():
            if g.GetLayer() == lid:
                ps = pcbnew.SHAPE_POLY_SET()
                try:
                    g.TransformShapeToPolygon(ps, lid, 0, 5000, pcbnew.ERROR_OUTSIDE)
                except Exception:
                    continue
                q = rb.polyset_to_shapely(ps)
                if q is not None:
                    out.append(q)
        for pad in fp.Pads():
            if pad.IsOnLayer(lid):
                ps = pcbnew.SHAPE_POLY_SET()
                pad.TransformShapeToPolygon(ps, pcbnew.B_Cu if pad.IsOnLayer(pcbnew.B_Cu) else pcbnew.F_Cu, 50000, 5000, pcbnew.ERROR_OUTSIDE)
                q = rb.polyset_to_shapely(ps)
                if q is not None:
                    out.append(q)
    return unary_union(out) if out else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--board', type=Path, default=P4 / 'gxb.kicad_pcb')
    ap.add_argument('--report', type=Path, default=P4 / 'gxb.route-report.json', help='the route report to add "supply_checks" to ("none": do not write)')
    ap.add_argument('--json', type=Path, default=None, help='also write the figures here')
    a = ap.parse_args()
    cu = Copper(a.board)
    checks = []

    def check(name, value, ok, limit, detail=None):
        checks.append(dict(check=name, value=value, limit=limit, ok=bool(ok), **({'detail': detail} if detail is not None else {})))
        log(f'{"ok  " if ok else "FAIL"} {name}: {value} (limit: {limit})')

    # ---- T1: the cell's path ---------------------------------------------------------------------------
    cell, vin = cu.pad(CELL_PLUS, '1'), cu.pad(REG, REG_VIN)
    fet = {p['net']: num for (ref, num), p in cu.pads.items() if ref == FET}
    r1 = solve(cu, cell['net'], (CELL_PLUS, '1'), (FET, fet.get(cell['net'], '?')), 0.05) if cell['net'] in fet else dict(mohm=None, why=f'{FET} has no pad on {cell["net"]}')
    r2 = solve(cu, vin['net'], (FET, fet.get(vin['net'], '?')), (REG, REG_VIN), 0.05) if vin['net'] in fet else dict(mohm=None, why=f'{FET} has no pad on {vin["net"]}')
    total = None if r1['mohm'] is None or r2['mohm'] is None else round(r1['mohm'] + r2['mohm'], 1)
    check('cell path resistance, J101 to U101 VIN (mOhm, tracks and vias; the FET itself is not counted)', total,
          total is not None and total < LIMITS['cell_path_mohm'], f'under {LIMITS["cell_path_mohm"]}',
          dict(vcell_mohm=r1['mohm'], vlatch_mohm=r2['mohm'], why=[r.get('why') for r in (r1, r2) if r.get('why')]))
    changes = [dict(net=n, **c) for n, r in ((cell['net'], r1), (vin['net'], r2)) for c in layer_changes(r)]
    worst = max([c['largest_share'] for c in changes], default=1.0)
    lone = [c for c in changes if c['vias'] < 2 or c['largest_share'] > VIA_SHARE_MAX]
    check('cell path: vias in parallel at each layer change (largest share of the current in one via)', worst if changes else None,
          not lone and total is not None, f'at least 2 vias, none over {VIA_SHARE_MAX}', changes)
    minus = cu.piece_of(CELL_MINUS, '1')
    mp = cu.pad(CELL_MINUS, '1')
    # Counted by connection, not by distance: a via beside the pad that reaches it only through the pour's spokes does not count.
    near = cu.vias_on(minus, mp['net'])
    check(f'ground vias joined to the cell - pad {CELL_MINUS} by its own tracks', len(near), len(near) >= LIMITS['cell_minus_vias'], f'at least {LIMITS["cell_minus_vias"]}')

    # ---- T2: the regulator corner --------------------------------------------------------------------------
    gp = cu.piece_of(REG, REG_GND)
    gnet = cu.pad(REG, REG_GND)['net']
    apart = [f'{r}.{n}' for r, n in REG_GROUND_PADS if gp is None or not gp.buffer(1e-4).contains(Point(cu.pad(r, n)['x'], cu.pad(r, n)['y']))]
    check('regulator: front ground in one piece (the capacitors\' ground pads and pins 2, 3, 8 joined by front tracks)', 'yes' if not apart else 'no: ' + ', '.join(apart),
          not apart, 'one piece')
    gv = cu.vias_on(gp, gnet)
    check('regulator: ground vias on that piece', len(gv), len(gv) >= LIMITS['reg_ground_vias'], f'at least {LIMITS["reg_ground_vias"]}')
    op = cu.piece_of(REG, REG_VOUT)
    n3 = cu.pad(REG, REG_VOUT)['net']
    ov = cu.vias_on(op, n3)
    check('regulator: vias from the VOUT copper into the In2 pour', len(ov), len(ov) >= LIMITS['reg_vout_vias'], f'at least {LIMITS["reg_vout_vias"]}')
    narrow = {}
    for name, pads in (('VIN', ((REG, REG_VIN), ('C104', '1'))), ('VOUT', ((REG, REG_VOUT), ('C106', '1')))):
        r = solve(cu, cu.pad(*pads[0])['net'], pads[0], pads[1], 0.025, pour=False)
        narrow[name] = r['mohm']
    check('regulator: pin to its nearest capacitor (mOhm of front copper)', narrow,
          all(v is not None and v < LIMITS['reg_pin_cap_mohm'] for v in narrow.values()), f'under {LIMITS["reg_pin_cap_mohm"]} each')

    # ---- T3: the 3.3 V pour ----------------------------------------------------------------------------------
    src = [(v[0], v[1]) for v in ov]
    loads = {}
    for num in MODULE_3V3:
        loads[f'{MODULE}.{num}'] = [(v[0], v[1]) for v in cu.vias_on(cu.piece_of(MODULE, num), n3)]
    for ref, num in SMALL_LOADS:
        loads[f'{ref}.{num}'] = [(v[0], v[1]) for v in cu.vias_on(cu.piece_of(ref, num), n3)]
    widths = pour_widths(cu, n3, 'In2.Cu', src, loads)
    mod = min(widths[f'{MODULE}.{n}'] for n in MODULE_3V3)
    check('3V3 on In2: narrowest width on the best path from the VOUT vias to module pads 84 to 86 (mm)', mod, mod >= LIMITS['module_width'],
          f'at least {LIMITS["module_width"]}', {k: v for k, v in widths.items() if k.startswith(MODULE)})
    small = {f'{r}.{n}': widths[f'{r}.{n}'] for r, n in SMALL_LOADS}
    check('3V3 on In2: the same to the card socket VDD and the camera regulators\' inputs (mm)', small, all(v >= LIMITS['load_width'] for v in small.values()),
          f'at least {LIMITS["load_width"]} each')
    r85 = solve(cu, n3, (REG, REG_VOUT), (MODULE, '85'), 0.1)
    check('3V3: resistance from U101 VOUT to module pad 85 (mOhm, pour, tracks and vias)', r85['mohm'], r85['mohm'] is not None, 'reported', r85.get('why'))

    bp = cu.piece_of(*MODULE_BULK)
    together = [num for num in MODULE_3V3 if bp is not None and bp.buffer(1e-4).contains(Point(cu.pad(MODULE, num)['x'], cu.pad(MODULE, num)['y']))]
    rb_ = solve(cu, n3, MODULE_BULK, (MODULE, '85'), 0.05)
    bv = cu.vias_on(bp, n3)
    check(f'module bulk capacitor {MODULE_BULK[0]}: resistance from its 3.3 V pad to module pad 85 (mOhm), and the module supply pads on its piece of '
          'front copper', f'{rb_["mohm"]} mOhm, pads {", ".join(together) or "none"}, {len(bv)} vias on the piece',
          rb_['mohm'] is not None and rb_['mohm'] < LIMITS['module_bulk_mohm'] and len(together) == len(MODULE_3V3),
          f'under {LIMITS["module_bulk_mohm"]} mOhm, and pads {", ".join(MODULE_3V3)} on the same front copper', rb_.get('why'))

    # ---- T4: the card socket's capacitors --------------------------------------------------------------------
    cp = cu.piece_of(*CARD_CAPS[0])
    same = cp is not None and cp.buffer(1e-4).contains(Point(cu.pad(*CARD_CAPS[1])['x'], cu.pad(*CARD_CAPS[1])['y']))
    cv = cu.vias_on(cp, n3)
    rc = solve(cu, n3, SMALL_LOADS[0], CARD_CAPS[0], 0.1)
    check('card socket: resistance from J401 VDD pad to C403 (mOhm)', rc['mohm'], rc['mohm'] is not None and rc['mohm'] < LIMITS['card_caps_mohm'],
          f'under {LIMITS["card_caps_mohm"]}')
    check('card socket: C403 and C404 on one piece of front copper, with their own vias to the pour', f'{"one piece" if same else "apart"}, {len(cv)} vias',
          same and len(cv) >= 1, 'one piece, at least 1 via')
    cg = sum(len(cu.vias_on(cu.piece_of(r, n), cu.pad(r, n)['net'])) for r, n in CARD_CAP_GROUNDS)
    check('card socket: ground vias at the capacitors\' ground pads', cg, cg >= 1, 'at least 1')

    # ---- T5: the antenna's ground edge, and ground stitching ---------------------------------------------------
    d = rb.Design(a.board)
    gname = d.nets[d.ground].name if d.ground is not None else 'GND'
    # The band is worked out here, whole, from the rule areas: not the router's own (which has an opening for the
    # radio-frequency nets, and on December 2 had it on every layer). Only ground and the rf class are excused.
    rf_nets = {n.name for n in d.nets.values() if n.kind == 'rf'}
    bare_all = []
    for z in list(cu.board.Zones()) + [z for fp in cu.board.GetFootprints() for z in fp.Zones()]:
        if z.GetIsRuleArea() and z.GetDoNotAllowTracks() and z.GetDoNotAllowVias() and z.GetDoNotAllowZoneFills() \
                and all(z.IsOnLayer(l) for l in cu.lid.values()):
            g = rb.polyset_to_shapely(z.Outline())
            if g is not None:
                bare_all.append(g)
    band = unary_union(bare_all).buffer(rb.GROUND_EDGE, quad_segs=8).intersection(cu.outline) if bare_all else None
    close = []
    if band is not None:
        keepout = unary_union(bare_all)
        inner = band.buffer(-0.02)
        for net, name, g, w, length in cu.track_items:
            if net != gname and net not in rf_nets and g.intersects(inner):
                c = g.intersection(inner).centroid
                close.append(f'{net} track on {name} near ({c.x - cu.ox:.1f}, {c.y - cu.oy:.1f}), {keepout.distance(g):.2f} mm from the keep-out')
        for net, vs in cu.vias.items():
            for x, y, land, _ in vs:
                if net != gname and net not in rf_nets and Point(x, y).buffer(land / 2).intersects(inner):
                    close.append(f'{net} via at ({x - cu.ox:.2f}, {y - cu.oy:.2f}), land {keepout.distance(Point(x, y)) - land / 2:.2f} mm from the keep-out')
    check(f'antenna: tracks and vias within {rb.GROUND_EDGE} mm of the keep-out on any layer, other than ground and the radio-frequency nets '
          f'({", ".join(sorted(rf_nets)) or "none"})', len(close), not close and band is not None, '0', close[:12])
    bare = [r['geom'] for r in d.rules if r['tracks'] and r['vias'] and r['pour'] and len(r['fls']) >= d.nfl]
    gvias = [(x, y) for x, y, _, _ in cu.vias.get(gname, [])] + [(p['x'], p['y']) for p in cu.pads.values() if p['net'] == gname and p['hole'] > 0]
    if bare:
        area = unary_union(bare)
        inside = cu.outline.buffer(-0.6)
        ring = area.buffer(ANTENNA_RING, join_style=2).exterior
        total = ring.length
        ss = np.arange(0.0, total, 0.05)
        onb = np.array([inside.contains(ring.interpolate(float(s_))) for s_ in ss])
        # The ring is closed and starts wherever shapely starts it (on December 2: at the keep-out's corner, where the
        # left edge meets the ground edge, and the gap round that corner was read as two short ones). Positions are
        # therefore counted from a point of the ring that is off the board; if the whole ring is on the board, the
        # gaps are taken all the way round.
        closed = bool(onb.all())
        s0 = 0.0 if closed else float(ss[int(np.argmin(onb))])
        t_of = lambda s_: (s_ - s0) % total
        at = lambda t_: ring.interpolate((t_ + s0) % total)
        row = sorted((t_of(ring.project(Point(x, y))), (x, y)) for x, y in gvias if area.distance(Point(x, y)) <= ANTENNA_ROW)
        ts = np.sort(np.array([t_of(float(s_)) for s_ in ss[onb]]))
        runs, start = [], None                  # the stretches of the ring that lie on the board, end to end
        for i, t_ in enumerate(ts):
            if start is None:
                start = float(t_)
            if i == len(ts) - 1 or ts[i + 1] - t_ > 0.08:
                runs.append((start, float(t_)))
                start = None
        # where the feed and the matching parts stand no ground via can: the gap the feed passes through has its own limit
        feed = [t_of(ring.project(Point(p.x, p.y))) for n in d.nets.values() if n.kind == 'rf' for p in n.pads if area.distance(Point(p.x, p.y)) <= ANTENNA_ROW]
        gaps = []                               # (length, from t, to t, the via at each end or None for the board's edge)
        if closed and row:
            for (u, pu), (v, pv) in zip(row, row[1:] + [(row[0][0] + total, row[0][1])]):
                gaps.append((v - u, u, v, pu, pv))
        else:
            for a0, a1 in runs:
                marks = [(a0, None)] + [m for m in row if a0 <= m[0] <= a1] + [(a1, None)]
                for (u, pu), (v, pv) in zip(marks, marks[1:]):
                    gaps.append((v - u, u, v, pu, pv))
        at_feed = [g for g in gaps if any(g[1] <= f <= g[2] or g[1] <= f + total <= g[2] for f in feed)]
        plain = [g for g in gaps if g not in at_feed]
        gap = max(plain, default=(0.0, 0.0, 0.0, None, None))
        fgap = max(at_feed, default=(0.0, 0.0, 0.0, None, None))
        ends = lambda g: [('the board\'s edge' if q is None else cu.bxy(*q)) for q in g[3:5]]
        straight = lambda g: None if g[3] is None or g[4] is None else round(math.dist(g[3], g[4]), 2)
        check(f'antenna: ground vias within {ANTENNA_ROW} mm of the keep-out\'s edge; the largest gap between neighbours along the edge, round '
              'the corners, and the gap the feed passes through (mm)',
              f'{len(row)} vias, gap {gap[0]:.2f}, at the feed {fgap[0]:.2f}', bool(row) and gap[0] <= LIMITS['antenna_gap'] and fgap[0] <= LIMITS['antenna_feed_gap'],
              f'gap at most {LIMITS["antenna_gap"]}, at the feed {LIMITS["antenna_feed_gap"]}',
              dict(largest_gap_between=ends(gap), straight_line_mm=straight(gap), feed_gap_between=ends(fgap), feed_gap_straight_line_mm=straight(fgap),
                   gaps_mm=[round(g[0], 2) for g in sorted(gaps, key=lambda g: g[1])],
                   row=[cu.bxy(*q) for _, q in row]))
    # how far any point of the board is from a ground via, where a via may stand at all
    b = cu.outline.bounds
    xs, ys = np.arange(b[0] + 1.0, b[2], 1.0), np.arange(b[1] + 1.0, b[3], 1.0)
    X, Y = np.meshgrid(xs, ys)
    okpt = shapely.contains_xy(cu.outline.buffer(-1.0), X, Y)
    novia = [r['geom'] for r in d.rules if r['vias']]
    if novia:
        okpt &= ~shapely.contains_xy(unary_union(novia).buffer(0.5), X, Y)
    G = np.array(gvias)
    dist = np.sqrt(((X[..., None] - G[:, 0]) ** 2 + (Y[..., None] - G[:, 1]) ** 2).min(axis=-1))
    far = float(dist[okpt].max())
    iy, ix = np.unravel_index(np.argmax(np.where(okpt, dist, -1)), dist.shape)
    left = sum(1 for x, y in gvias if x - cu.ox < 27.0)
    check('ground stitching: the farthest any place is from a ground via, where a via may stand (mm)', round(far, 1), far <= LIMITS['ground_via_reach'],
          f'at most {LIMITS["ground_via_reach"]}', dict(at=cu.bxy(X[iy, ix], Y[iy, ix]), ground_vias=len(gvias), ground_vias_left_of_x27=left))

    # ---- T6: the back -------------------------------------------------------------------------------------------
    back = [(net, round(length, 2)) for net, name, g, w, length in cu.track_items if name == 'B.Cu']
    check('tracks on the back', len(back), len(back) <= LIMITS['back_tracks'], str(LIMITS['back_tracks']), back[:10])

    # ---- T7: the camera -----------------------------------------------------------------------------------------
    cnet = cu.pad(*CAM['reg'])['net']
    rcam = solve(cu, cnet, CAM['reg'], CAM['conn'], 0.025, pour=False, watch=CAM['caps'], only='F.Cu')
    through = rcam.get('through', {})
    on_path = all(v >= 0.5 for v in through.values()) and bool(through)
    check('CAM_2V8: regulator to connector pad over front copper alone, no via (mOhm), and the share of that current that passes through '
          'each capacitor\'s pad', f'{rcam["mohm"]} mOhm, {through}',
          rcam['mohm'] is not None and rcam['mohm'] < LIMITS['cam_2v8_mohm'] and on_path,
          f'under {LIMITS["cam_2v8_mohm"]} mOhm on the front; each capacitor at least 0.5 (on the path, not on a spur)', rcam.get('why'))
    lens = defaultdict(float)
    for net, name, g, w, length in cu.track_items:
        if net == cnet:
            lens[(name, round(w, 3))] += length
    checks[-1]['detail'] = dict(track_mm_by_layer_and_width={f'{k[0]} {k[1]}': round(v, 2) for k, v in sorted(lens.items())}, vias=len(cu.vias.get(cnet, [])))
    jp = cu.piece_of(*CAM['ground'])
    jv = cu.vias_on(jp, cu.pad(*CAM['ground'])['net'])
    check('camera connector: ground vias on the piece that joins its lower-row ground pins and hold-downs', len(jv),
          len(jv) >= LIMITS['camera_ground_vias'], f'at least {LIMITS["camera_ground_vias"]}')

    # ---- light branches: no supply load behind a narrow track ----------------------------------------------------
    src_of = sources()
    looked = []
    result = {}
    for label, factor in (('light', rb.NECK), ('neck', 1.0)):
        behind, stretches = [], {}
        for n in sorted(d.nets.values(), key=lambda n: n.name):
            if n.kind not in ('power', 'plane') or n.code == d.ground or not n.pads:
                continue
            loads = sorted({(p.ref, p.num) for p in n.pads if not rb.light_ref(p.ref, p.short, p.long)})
            source = src_of.get(n.name)
            if source is None:
                if len(loads) > 1 and label == 'light':
                    looked.append(f'{n.name}: no power_out pin in the circuit files (a node between parts, not a supply); not looked at')
                continue
            reach = {(p.ref, p.num): (NECK_REACH, FINE_REACH if p.short < n.width - 1e-6 else NECK_REACH) for p in n.pads
                     if not rb.light_ref(p.ref, p.short, p.long)}
            got, narrow = full_width_reach(cu, n.name, max(d.min_track, factor * n.width), source, reach)
            if label == 'light':
                looked.append(f'{n.name} from {source[0]}.{source[1]}: {len(loads)} loads, class width {n.width} mm')
            cut = [f'{r}.{k}' for r, k in loads if (r, k) not in got]
            if cut:
                behind.append(f'{n.name}: {", ".join(cut)}')
                stretches[n.name] = [f'{name} {w} mm wide, {mm} mm long near ({xy[0]}, {xy[1]})' for name, w, mm, xy in narrow if mm >= 0.3][:8]
        result[label] = (behind, stretches)
    behind, stretches = result['light']
    check('light branches: supply loads (IC pins, connectors, bulk capacitors) that reach their net\'s source only over a track narrower than '
          f'the neck of their class ({rb.NECK:g} of its width; excepted: the first {NECK_REACH} mm of a track that ends on a load\'s pad, the '
          f'first {FINE_REACH} mm of a fine-pitch pad\'s own escape)',
          len(behind), not behind, '0', dict(behind=behind, narrow_tracks_on_those_nets=stretches, nets=looked))
    behind, stretches = result['neck']
    others = [t for t in behind if t.partition(':')[0] not in UNDER_CLASS_WIDTH]
    check('supply tracks at class width: nets with a load that reaches its source only over a track narrower than the class width (the '
          'same exceptions), other than ' + (', '.join(sorted(UNDER_CLASS_WIDTH)) or 'none'), len(others), not others, '0',
          dict(behind=behind, narrow_tracks_on_those_nets=stretches, excepted=UNDER_CLASS_WIDTH))

    # ---- vias and the back's artwork ---------------------------------------------------------------------------------
    novia_areas = []
    for z in list(cu.board.Zones()) + [z for fp in cu.board.GetFootprints() for z in fp.Zones()]:
        if z.GetIsRuleArea() and z.GetDoNotAllowVias():
            g = rb.polyset_to_shapely(z.Outline())
            if g is not None:
                novia_areas.append((str(z.GetZoneName()) or 'rule area', g))
    openings = mask_openings(cu.board, BACK_ARTWORK)
    inside, nearest = [], None
    for net, vs in sorted(cu.vias.items()):
        for x, y, land, _ in vs:
            disc = Point(x, y).buffer(land / 2, quad_segs=8)
            for name, g in novia_areas:
                if disc.intersects(g):
                    inside.append(f'{net} via at ({x - cu.ox:.2f}, {y - cu.oy:.2f}) in "{name}"')
            if openings is not None:
                gap = openings.distance(Point(x, y)) - land / 2
                if nearest is None or gap < nearest[0]:
                    nearest = (gap, f'{net} via at ({x - cu.ox:.2f}, {y - cu.oy:.2f})')
                if gap < LIMITS['mask_opening_gap']:
                    inside.append(f'{net} via at ({x - cu.ox:.2f}, {y - cu.oy:.2f}): land {gap:.2f} mm from a mask opening of {" or ".join(BACK_ARTWORK)}')
    check('vias in an area that forbids them (antenna, logo, contact row, on any layer), or with their land within '
          f'{LIMITS["mask_opening_gap"]} mm of a mask opening of the logo or the contact row', len(inside),
          not inside and bool(novia_areas) and openings is not None, '0',
          dict(found=inside[:12], areas=[name for name, _ in novia_areas],
               nearest_land_to_an_opening=None if nearest is None else f'{nearest[0]:.2f} mm, {nearest[1]}'))

    bad = [c for c in checks if not c['ok']]
    result = dict(tool='tools/check_p4_routing.py', board=str(a.board), sheet_mohm_per_square=SHEET_MOHM, passed=not bad,
                  failed=[c['check'] for c in bad], checks=checks)
    if a.json:
        a.json.write_text(json.dumps(result, indent=1))
    if str(a.report) != 'none' and a.report.exists():
        rep = json.loads(a.report.read_text())
        rep['supply_checks'] = result
        a.report.write_text(json.dumps(rep, indent=1))
    print(f'supply checks: {len(checks) - len(bad)} of {len(checks)} pass' + ('' if not bad else '; FAILED: ' + '; '.join(c['check'] for c in bad)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
