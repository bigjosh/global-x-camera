"""Route the ESP32-P4 beta board with the Freerouting autorouter and check the result with KiCad.

What it does, in order:

1. Copies the unrouted board (and its project file, which holds the net classes) to a work directory and
   loads the copy with pcbnew. The input is never written. Tracks and vias already on the board are
   locked, so Freerouting gets them as fixed wiring.
2. Routes what an autorouter should not decide. The differential pairs (class diff100) are laid on
   F.Cu as coupled pairs with the class's pair width and gap, and the RF net (class rf50) on F.Cu with
   the class width by the shortest clear path. With --prerouted the tracks of those nets are copied
   from an already routed board instead. A pair that cannot be laid simply is reported and left to
   Freerouting, held to F.Cu.
3. Gives every ground pad a via to the In1.Cu plane and every 3.3 V pad a via to the In2.Cu pour, beside
   the pad and never in it (the board is soldered by hand), with a short track from the pad.
4. Exports a Specctra DSN with pcbnew and rewrites it: the outline is drawn in so tracks keep the
   board's edge clearance, the zones of the outer layers are removed (see below), the keep-outs are
   written again from the board's rule areas, In1.Cu is declared a power layer, and every net class is
   limited to the layers it may use (F.Cu and In2.Cu; the pairs and the RF net F.Cu only; B.Cu closed).
5. Runs Freerouting headless and offline, with a pass limit and a wall-clock limit, and keeps its log.
6. Imports the session file, removes dangling ends, refills the zones and runs "kicad-cli pcb drc".
   Nets that break a rule are ripped up and routed again with more clearance; nets that could not be
   completed are tried again with B.Cu open to them (and reported, since the back should stay one
   unbroken ground pour). A JSON report is written next to the output board.

Why the planes are handled this way (found by experiment with KiCad 10.0.8 and Freerouting 2.1.0):
KiCad writes every zone, filled or not, as a Specctra "plane" covering the zone's outline. Freerouting
takes a pad that lies inside a plane of its own net on its own layer as connected. With the F.Cu ground
fill in the file it therefore routes no ground at all, and after KiCad refills the zones the ground pads
that the fill cannot reach are open. So the outer-layer zones are left out of the DSN and the tool
places the plane vias itself, where it can apply the rules Freerouting does not know (beside the pad,
outside the no-via areas, clear of the escape path of the neighbouring pins). The inner planes stay in
the DSN, so Freerouting sees those vias as complete connections and adds a via for any pad the tool
could not serve. --plane-vias freerouting leaves all of them to Freerouting instead.

Other things learned that the code depends on:
- KiCad's exporter writes a rule area that only forbids footprints as a full keep-out, and writes
  "wire_keepout", which Freerouting ignores. Hence the keep-outs are rebuilt here.
- Freerouting knows no separate edge clearance; it uses the track clearance at the outline.
- Freerouting 2.1.0 ignores "-mp" in headless mode. The pass limit that works is the internal setting
  --router.stop_pass_no. Its own job timeout does not write a result, so the wall-clock limit is kept
  here: on a timeout the run is repeated with the number of passes that had finished.
- Locked tracks are exported as "(type fix)", are left out of the session file by Freerouting and are
  kept by KiCad's import; unlocked ones are replaced by the session's.
- pcbnew's zone filler honours the board's clearances only on a board read with LoadBoard.

Privacy: Freerouting has usage analytics and a version check. Analytics are switched off by its
documented option (-da) and by its settings file, and the Java process is started with a minimal
environment (no JAVA_TOOL_OPTIONS and no proxy variables), with dead proxy addresses and, where the
system allows it, in a network namespace of its own with no interfaces. Its log is searched for any
sign of a transfer and the finding is put in the report.

The jar is not stored in this repository. It is Freerouting v2.1.0,
https://github.com/freerouting/freerouting/releases/download/v2.1.0/freerouting-2.1.0.jar
(Java 21). Give its path with --jar or in the environment variable GX_FREEROUTING_JAR.

Run:  python3 tools/route_p4_freerouting.py [--board in.kicad_pcb] [--out out.kicad_pcb] [--jar path]
          [--passes N] [--prerouted routed.kicad_pcb] [--keep]
Defaults: hardware/beta/p4/gxb.kicad_pcb in, hardware/beta/p4/gxb.routed-fr.kicad_pcb out; the report is
<out>.report.json. Exits 1 if connections stay open or DRC errors remain that the input did not have.
"""
import argparse
import collections
import datetime
import heapq
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / 'hardware/beta/p4/gxb.kicad_pcb'
OUT = ROOT / 'hardware/beta/p4/gxb.routed-fr.kicad_pcb'
JAR = ('/tmp/claude-0/-home-user-global-x-camera/07e75a8d-8d10-5de2-9000-72491e4a97cc/scratchpad/'
       'freerouting-2.1.0.jar')
JAR_URL = 'https://github.com/freerouting/freerouting/releases/download/v2.1.0/freerouting-2.1.0.jar'

MM = 1000000                                # pcbnew's unit is the nanometre
CLASS_DIFF, CLASS_RF = 'diff100', 'rf50'    # README: net classes
FRONT, BACK = 'F.Cu', 'B.Cu'
NO_TRACK_LAYERS = ('In1.Cu',)               # README: solid ground plane, no tracks
PROXY_VARS = ('JAVA_TOOL_OPTIONS', 'HTTPS_PROXY', 'HTTP_PROXY', 'https_proxy', 'http_proxy', 'ALL_PROXY',
              'all_proxy', '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS')

VIA_GAP = 0.20 * MM          # bare board between a pad and the via placed beside it
VIA_REACH = 2.5 * MM         # how far from its pad a plane via may sit
VIA_SHARE = 1.6 * MM         # a pad may use a neighbour's via up to this far away
LANE = 1.2 * MM              # length of the escape path kept clear in front of a signal pad
LEAD = 0.10 * MM             # straight lead out of a pad before a pair starts to converge
MARGIN = 0.012 * MM          # added to clearances in the tool's own tests and given to Freerouting
GRID = 0.10 * MM             # search grid of the RF path
# DRC findings that a different route can cure; the nets of the tracks involved are routed again
REROUTE = {'clearance', 'shorting_items', 'tracks_crossing', 'copper_edge_clearance', 'hole_clearance',
           'hole_to_hole', 'items_not_allowed', 'track_width', 'annular_width', 'via_diameter',
           'solder_mask_bridge', 'connection_width', 'creepage'}
DANGLING = {'track_dangling', 'via_dangling'}


def V(x, y):
    return pcbnew.VECTOR2I(int(round(x)), int(round(y)))


def uuid(item):
    return item.m_Uuid.AsString()


def classes_of(net):
    """Names of the net classes a net belongs to (KiCad joins several with commas)."""
    return {n.strip() for n in net.GetNetClassName().split(',')}


def via_width(via):
    try:
        return via.GetWidth(pcbnew.F_Cu)
    except TypeError:
        return via.GetWidth()


class Copper:
    """The copper already on the board, for the clearance tests of the tool's own tracks and vias."""
    CELL = 2 * MM

    def __init__(self):
        self.grid = collections.defaultdict(list)

    def _cells(self, box):
        for cx in range(int(box[0] // self.CELL), int(box[2] // self.CELL) + 1):
            for cy in range(int(box[1] // self.CELL), int(box[3] // self.CELL) + 1):
                yield cx, cy

    def add(self, shape, box, net, layer):
        """layer None means every copper layer (vias, through-hole pads, holes)."""
        item = (shape, box, net, layer)
        for cell in self._cells(box):
            self.grid[cell].append(item)

    def add_segment(self, a, b, width, net, layer):
        r = width / 2
        self.add(pcbnew.SHAPE_SEGMENT(V(*a), V(*b), int(width)),
                 (min(a[0], b[0]) - r, min(a[1], b[1]) - r, max(a[0], b[0]) + r, max(a[1], b[1]) + r), net, layer)

    def add_circle(self, c, radius, net, layer=None):
        self.add(pcbnew.SHAPE_CIRCLE(V(*c), int(radius)),
                 (c[0] - radius, c[1] - radius, c[0] + radius, c[1] + radius), net, layer)

    def hit(self, shape, box, net, layer, clearance):
        """First item of another net closer than clearance, or None."""
        box = (box[0] - clearance, box[1] - clearance, box[2] + clearance, box[3] + clearance)
        seen = set()
        for cell in self._cells(box):
            for item in self.grid.get(cell, ()):
                if id(item) in seen:
                    continue
                seen.add(id(item))
                other, obox, onet, olayer = item
                if onet == net and net != 0:
                    continue
                if layer is not None and olayer is not None and layer != olayer:
                    continue
                if obox[0] > box[2] or obox[2] < box[0] or obox[1] > box[3] or obox[3] < box[1]:
                    continue
                if pcbnew.SHAPE.Collide(other, shape, int(clearance)):     # the subclasses hide this overload
                    return item
        return None


class Router:
    def __init__(self, args):
        self.args = args
        self.report = {'tool': 'tools/route_p4_freerouting.py', 'started': datetime.datetime.now().isoformat(
            timespec='seconds'), 'decisions': {}, 'prerouted': {}, 'freerouting': {'runs': []}, 'repairs': [],
            'notes': []}
        self.t0 = time.time()

    def note(self, text):
        print(text, flush=True)
        self.report['notes'].append(text)

    # ------------------------------------------------------------------ board
    def load(self):
        a = self.args
        self.work = Path(a.work) if a.work else (
            a.out.with_suffix('.fr-work') if a.keep else Path(tempfile.mkdtemp(prefix='route_p4_fr_')))
        self.work.mkdir(parents=True, exist_ok=True)
        self.sidecars = [s for s in ('.kicad_pro', '.kicad_dru') if a.board.with_suffix(s).exists()]
        self.path = self.work / 'work.kicad_pcb'
        self.copy_board_files(a.board, self.path)
        self.board = pcbnew.LoadBoard(str(self.path))
        b = self.board
        self.layer = {b.GetLayerName(l): l for l in b.GetEnabledLayers().CuStack()}
        self.layer_names = list(self.layer)
        for name in (FRONT, BACK) + NO_TRACK_LAYERS:
            if name not in self.layer:
                raise SystemExit(f'{a.board}: no copper layer {name}')
        self.signal_layers = [n for n in self.layer_names if n != BACK and n not in NO_TRACK_LAYERS]
        self.outline = pcbnew.SHAPE_POLY_SET()
        if not b.GetBoardPolygonOutlines(self.outline, False) or self.outline.OutlineCount() == 0:
            raise SystemExit(f'{a.board}: the board outline on Edge.Cuts is not closed')
        box = self.outline.BBox()
        self.origin = (box.GetLeft(), box.GetTop())
        ds = b.GetDesignSettings()
        self.edge_clearance = ds.m_CopperEdgeClearance
        self.min_track = ds.m_TrackMinWidth
        self.hole_to_hole = ds.m_HoleToHoleMin
        self.inset = {}
        # what the input already holds: kept, locked for Freerouting, lock state restored at the end
        self.input_items = {uuid(t): t.IsLocked() for t in b.GetTracks()}
        self.own_items = set()                      # tracks and vias placed by this tool before Freerouting
        for t in b.GetTracks():
            t.SetLocked(True)
        self.nets = {n.GetNetname(): n for n in b.GetNetInfo().NetsByName().values() if n.GetNetCode() > 0}
        self.pads = collections.defaultdict(list)
        for fp in b.GetFootprints():
            for pad in fp.Pads():
                if pad.GetNetCode() > 0:
                    self.pads[pad.GetNetname()].append(pad)
        # the nets poured on the inner layers are the planes
        self.plane = {}                              # net name -> layer name
        self.rule_areas = []
        zones = [(z, None) for z in b.Zones()] + [(z, fp) for fp in b.GetFootprints() for z in fp.Zones()]
        for z, fp in zones:
            names = [n for n, l in self.layer.items() if z.IsOnLayer(l)]
            if z.GetIsRuleArea():
                if names and (z.GetDoNotAllowTracks() or z.GetDoNotAllowVias()):
                    self.rule_areas.append({'name': z.GetZoneName() or (fp.GetReference() if fp else ''),
                                            'outline': z.Outline(), 'layers': names,
                                            'tracks': z.GetDoNotAllowTracks(), 'vias': z.GetDoNotAllowVias()})
            elif z.GetNetCode() > 0:
                for n in names:
                    if n not in (FRONT, BACK):
                        self.plane.setdefault(z.GetNetname(), n)
        self.report['input'] = str(a.board)
        self.report['output'] = str(a.out)
        self.report['board'] = {
            'origin_on_page_mm': [self.origin[0] / MM, self.origin[1] / MM],
            'size_mm': [box.GetWidth() / MM, box.GetHeight() / MM], 'copper_layers': self.layer_names,
            'nets': len(self.nets), 'pads_with_net': sum(len(p) for p in self.pads.values()),
            'footprints': len(list(b.GetFootprints())), 'planes': self.plane,
            'rule_areas': [{k: r[k] for k in ('name', 'layers', 'tracks', 'vias')} for r in self.rule_areas],
            'tracks_in_input': len(self.input_items)}
        self.report['coordinates'] = ('board coordinates in mm: origin at the top-left corner of the outline, '
                                      'front view, x right, y down')
        self.index()

    def copy_board_files(self, src, dst):
        shutil.copyfile(src, dst)
        for suffix in ('.kicad_pro', '.kicad_dru'):
            if Path(src).with_suffix(suffix).exists():
                shutil.copyfile(Path(src).with_suffix(suffix), Path(dst).with_suffix(suffix))

    def save(self, path, fill=True):
        if fill:
            self.board.BuildConnectivity()
            pcbnew.ZONE_FILLER(self.board).Fill(self.board.Zones())
        pcbnew.SaveBoard(str(path), self.board, True)
        for suffix in self.sidecars:
            if Path(path).with_suffix(suffix) != self.path.with_suffix(suffix):
                shutil.copyfile(self.path.with_suffix(suffix), Path(path).with_suffix(suffix))

    def netclass(self, name):
        """The effective net class of a net (NETINFO_ITEM.GetNetClass is not usable from Python)."""
        return self.board.GetDesignSettings().m_NetSettings.GetEffectiveNetClass(name)

    def xy(self, p):
        """Board coordinates in mm for the report."""
        return [round((p[0] - self.origin[0]) / MM, 4), round((p[1] - self.origin[1]) / MM, 4)]

    def index(self):
        """Collect the copper on the board for the tool's own clearance tests."""
        self.copper = Copper()
        self.solder = Copper()                       # the pads alone: a via must not sit on anyone's solder
        self.lanes = Copper()
        front = self.layer[FRONT]
        for fp in self.board.GetFootprints():
            pads = list(fp.Pads())
            if not pads:
                continue
            cx = sum(p.GetPosition().x for p in pads) / len(pads)
            cy = sum(p.GetPosition().y for p in pads) / len(pads)
            for pad in pads:
                bb = pad.GetBoundingBox()
                box = (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom())
                through = pad.HasHole()
                layers = [l for l in self.layer.values() if pad.IsOnLayer(l)]
                if layers:
                    self.copper.add(pad.GetEffectiveShape(layers[0]), box, pad.GetNetCode(),
                                    None if through or len(layers) > 1 else layers[0])
                    self.solder.add(pad.GetEffectiveShape(layers[0]), box, 0, None)
                elif through:
                    self.copper.add(pad.GetEffectiveHoleShape(), box, 0, None)
                # the way out of a signal pad, which a plane via should not block
                if not through and layers == [front] and pad.GetNetCode() > 0 \
                        and pad.GetNetname() not in self.plane and len(self.pads[pad.GetNetname()]) > 1:
                    u = self.escape(pad, (cx, cy))
                    if u:
                        p = (pad.GetPosition().x, pad.GetPosition().y)
                        half = (bb.GetWidth() if u[0] else bb.GetHeight()) / 2
                        self.lanes.add_segment((p[0] + u[0] * half, p[1] + u[1] * half),
                                               (p[0] + u[0] * (half + LANE), p[1] + u[1] * (half + LANE)),
                                               0.15 * MM, pad.GetNetCode(), front)
        for t in self.board.GetTracks():
            self.index_track(t)

    def index_track(self, t):
        if t.GetClass() == 'PCB_VIA':
            p = t.GetPosition()
            self.copper.add_circle((p.x, p.y), via_width(t) / 2, t.GetNetCode())
        elif t.GetClass() == 'PCB_ARC':
            bb = t.GetBoundingBox()
            self.copper.add(t.GetEffectiveShape(), (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom()),
                            t.GetNetCode(), t.GetLayer())
        else:
            s, e = t.GetStart(), t.GetEnd()
            self.copper.add_segment((s.x, s.y), (e.x, e.y), t.GetWidth(), t.GetNetCode(), t.GetLayer())

    @staticmethod
    def escape(pad, centre):
        """Unit vector along a pad's long side pointing away from its footprint's centre, or None."""
        bb = pad.GetBoundingBox()
        w, h = bb.GetWidth(), bb.GetHeight()
        p = pad.GetPosition()
        if w > 1.2 * h:
            return (1 if p.x >= centre[0] else -1, 0)
        if h > 1.2 * w:
            return (0, 1 if p.y >= centre[1] else -1)
        return None

    def inside(self, p, margin):
        """True if point p keeps margin to the board edge and to every cut-out."""
        key = int(round(margin / 10000))
        if key not in self.inset:
            poly = pcbnew.SHAPE_POLY_SET(self.outline)
            poly.Inflate(-int(margin), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, 5000)
            self.inset[key] = poly
        return self.inset[key].Contains(V(*p))

    def banned(self, shape, layer_name, via):
        """Name of a rule area that forbids this track (on one layer) or via (on any), or None."""
        for area in self.rule_areas:
            if via:
                if not (area['vias'] or area['tracks']):
                    continue
            elif not (area['tracks'] and layer_name in area['layers']):
                continue
            if pcbnew.SHAPE.Collide(area['outline'], shape, int(MARGIN)):
                return area['name'] or 'rule area'
        return None

    def segment_free(self, a, b, width, net, layer_name, clearance):
        """True if a track from a to b breaks no rule against what is on the board now."""
        r = width / 2
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        steps = max(1, int(length / (0.25 * MM)))
        for i in range(steps + 1):
            p = (a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps)
            if not self.inside(p, self.edge_clearance + r + MARGIN):
                return False
        shape = pcbnew.SHAPE_SEGMENT(V(*a), V(*b), int(width))
        box = (min(a[0], b[0]) - r, min(a[1], b[1]) - r, max(a[0], b[0]) + r, max(a[1], b[1]) + r)
        if self.copper.hit(shape, box, net, self.layer[layer_name], clearance + MARGIN):
            return False
        return self.banned(shape, layer_name, False) is None

    def add_track(self, a, b, width, net, layer_name):
        a, b = (int(round(a[0])), int(round(a[1]))), (int(round(b[0])), int(round(b[1])))
        if a == b:
            return
        t = pcbnew.PCB_TRACK(self.board)
        t.SetStart(V(*a))
        t.SetEnd(V(*b))
        t.SetWidth(int(width))
        t.SetLayer(self.layer[layer_name])
        t.SetNet(net)
        t.SetLocked(True)
        self.board.Add(t)
        self.own_items.add(uuid(t))
        self.copper.add_segment(a, b, width, net.GetNetCode(), self.layer[layer_name])

    def add_via(self, p, net, diameter, drill):
        v = pcbnew.PCB_VIA(self.board)
        v.SetViaType(pcbnew.VIATYPE_THROUGH)
        v.SetPosition(V(*p))
        v.SetLayerPair(self.layer[FRONT], self.layer[BACK])
        try:
            v.SetWidth(pcbnew.F_Cu, int(diameter))
        except TypeError:
            v.SetWidth(int(diameter))
        v.SetDrill(int(drill))
        v.SetNet(net)
        v.SetLocked(True)
        self.board.Add(v)
        self.own_items.add(uuid(v))
        self.copper.add_circle(p, diameter / 2, net.GetNetCode())

    # ------------------------------------------------------- pairs and RF
    def special_nets(self):
        pairs, rf = {}, []
        for name, net in sorted(self.nets.items()):
            cls = classes_of(net)
            if CLASS_DIFF in cls:
                m = re.match(r'(.*?)(_P|_N|\+|-)$', name)
                if m:
                    pairs.setdefault(m.group(1), {})['P' if m.group(2) in ('_P', '+') else 'N'] = name
                else:
                    pairs.setdefault(name, {})['?'] = name
            elif CLASS_RF in cls:
                rf.append(name)
        return pairs, rf

    def copy_prerouted(self, names):
        """Copy the tracks and vias of the named nets from the board given with --prerouted."""
        src = pcbnew.LoadBoard(str(self.args.prerouted))
        spot = {}
        for fp in src.GetFootprints():
            for pad in fp.Pads():
                spot[(fp.GetReference(), pad.GetNumber(), pad.GetNetname())] = pad.GetPosition()
        copied = collections.Counter()
        refused = {}
        for name in names:
            for pad in self.pads.get(name, []):
                p = spot.get((pad.GetParentFootprint().GetReference(), pad.GetNumber(), name))
                q = pad.GetPosition()
                if p is None or abs(p.x - q.x) > 1000 or abs(p.y - q.y) > 1000:
                    refused[name] = (f'pad {pad.GetParentFootprint().GetReference()}.{pad.GetNumber()} is not '
                                     f'at the same place on the routed board')
        for t in src.GetTracks():
            name = t.GetNetname()
            if name not in names or name in refused:
                continue
            net = self.nets[name]
            if t.GetClass() == 'PCB_VIA':
                p = t.GetPosition()
                self.add_via((p.x, p.y), net, via_width(t), t.GetDrillValue())
            elif t.GetClass() == 'PCB_ARC':
                arc = pcbnew.PCB_ARC(self.board)
                arc.SetStart(t.GetStart())
                arc.SetMid(t.GetMid())
                arc.SetEnd(t.GetEnd())
                arc.SetWidth(t.GetWidth())
                arc.SetLayer(self.layer[src.GetLayerName(t.GetLayer())])
                arc.SetNet(net)
                arc.SetLocked(True)
                self.board.Add(arc)
                self.own_items.add(uuid(arc))
                self.index_track(arc)
            else:
                s, e = t.GetStart(), t.GetEnd()
                self.add_track((s.x, s.y), (e.x, e.y), t.GetWidth(), net, src.GetLayerName(t.GetLayer()))
            copied[name] += 1
        return copied, refused

    def preroute(self):
        pairs, rf = self.special_nets()
        rep = self.report['prerouted']
        rep['pairs'], rep['rf'] = {}, {}
        self.front_only = set(rf)
        for members in pairs.values():
            self.front_only.update(members.values())
        if self.args.prerouted:
            wanted = set(self.front_only)
            for extra in self.args.prerouted_nets.split(',') if self.args.prerouted_nets else []:
                wanted.update(n for n, net in self.nets.items() if extra in ('all', n) or extra in classes_of(net))
            copied, refused = self.copy_prerouted(wanted)
            rep['copied_from'] = str(self.args.prerouted)
            rep['copied'] = dict(copied)
            rep['refused'] = refused
            self.note(f'pre-routed board: copied {sum(copied.values())} tracks and vias of {len(copied)} nets'
                      + (f', refused {sorted(refused)}' if refused else ''))
            self.board.BuildConnectivity()
        for base, members in sorted(pairs.items()):
            if all(self.net_tracks(n) for n in members.values()):
                rep['pairs'][base] = {'routed': True, 'by': 'input or --prerouted'}
                continue
            if set(members) != {'P', 'N'}:
                rep['pairs'][base] = {'routed': False, 'why': 'no _P/_N partner found; left to Freerouting'}
                continue
            why = self.route_pair(members['P'], members['N'])
            rep['pairs'][base] = {'routed': why is None, 'by': 'this tool'} if why is None else \
                {'routed': False, 'why': why + '; left to Freerouting on F.Cu, uncoupled'}
            self.note(f'pair {base}: ' + ('laid on F.Cu' if why is None else 'NOT pre-routed, ' + why))
        for name in rf:
            if self.net_tracks(name):
                rep['rf'][name] = {'routed': True, 'by': 'input or --prerouted'}
                continue
            why = self.route_rf(name)
            rep['rf'][name] = {'routed': why is None, 'by': 'this tool'} if why is None else \
                {'routed': False, 'why': why + '; left to Freerouting on F.Cu'}
            self.note(f'RF net {name}: ' + ('laid on F.Cu' if why is None else 'NOT pre-routed, ' + why))

    def net_tracks(self, name):
        return [t for t in self.board.GetTracks() if t.GetNetname() == name]

    def route_pair(self, pname, nname):
        """Lay one differential pair on F.Cu. Returns None, or the reason it was not done."""
        pp, nn = self.pads[pname], self.pads[nname]
        if len(pp) != 2 or len(nn) != 2:
            return 'each net of a pair must have exactly two pads'
        nc = self.netclass(pname)
        width = nc.GetDiffPairWidth() if nc.HasDiffPairWidth() else nc.GetTrackWidth()
        gap = nc.GetDiffPairGap() if nc.HasDiffPairGap() else nc.GetClearance()
        clearance = nc.GetClearance()
        pitch = width + gap
        pos = lambda pad: (pad.GetPosition().x, pad.GetPosition().y)
        dist = lambda a, b: math.hypot(pos(a)[0] - pos(b)[0], pos(a)[1] - pos(b)[1])
        na = min(nn, key=lambda q: dist(pp[0], q))
        nb = [q for q in nn if q is not na][0]
        (pa, pb) = pp
        mid = lambda a, b: ((pos(a)[0] + pos(b)[0]) / 2, (pos(a)[1] + pos(b)[1]) / 2)
        ma, mb = mid(pa, na), mid(pb, nb)

        def facing(pad, here, there):
            bb = pad.GetBoundingBox()
            w, h = bb.GetWidth(), bb.GetHeight()
            d = (there[0] - here[0], there[1] - here[1])
            if w > 1.2 * h:
                horizontal = True
            elif h > 1.2 * w:
                horizontal = False
            else:
                horizontal = abs(d[0]) >= abs(d[1])
            u = (1 if d[0] > 0 else -1, 0) if horizontal else (0, 1 if d[1] > 0 else -1)
            return u, (w if horizontal else h) / 2

        ua, ha = facing(pa, ma, mb)
        ub, hb = facing(pb, mb, ma)
        if (ua[0] + ub[0], ua[1] + ub[1]) != (0, 0):
            return 'the two ends do not face each other'
        u, v = ua, (-ua[1], ua[0])
        dot = lambda a, b: a[0] * b[0] + a[1] * b[1]
        sub = lambda a, b: (a[0] - b[0], a[1] - b[1])
        if abs(dot(sub(pos(pa), pos(na)), u)) > 0.05 * MM or abs(dot(sub(pos(pb), pos(nb)), u)) > 0.05 * MM:
            return 'the pads of one end are staggered'
        side = 1 if dot(sub(pos(pa), ma), v) > 0 else -1
        if (1 if dot(sub(pos(pb), mb), v) > 0 else -1) != side:
            return 'the pair would have to cross itself'
        da, db = abs(dot(sub(pos(pa), pos(na)), v)), abs(dot(sub(pos(pb), pos(nb)), v))
        la, lb = ha + LEAD + abs(da - pitch) / 2, hb + LEAD + abs(db - pitch) / 2
        fa = (ma[0] + u[0] * la, ma[1] + u[1] * la)
        fb = (mb[0] - u[0] * lb, mb[1] - u[1] * lb)
        du, dv = dot(sub(fb, fa), u), dot(sub(fb, fa), v)
        free = du - abs(dv)
        if free < 0.2 * MM:
            return 'the ends are too close or too far apart sideways for one dogleg'

        def offset(line, off):
            out = []
            normals = []
            for a, b in zip(line, line[1:]):
                length = math.hypot(b[0] - a[0], b[1] - a[1])
                normals.append((-(b[1] - a[1]) / length, (b[0] - a[0]) / length))
            for i, p in enumerate(line):
                n1 = normals[max(i - 1, 0)]
                n2 = normals[min(i, len(normals) - 1)]
                k = off / (1 + n1[0] * n2[0] + n1[1] * n2[1])
                out.append((p[0] + (n1[0] + n2[0]) * k, p[1] + (n1[1] + n2[1]) * k))
            return out

        for frac in (0.5, 0.3, 0.7, 0.15, 0.85, 0.02, 0.98):
            t1 = free * frac
            centre = [fa]
            if abs(dv) > 1000:
                centre.append((fa[0] + u[0] * t1, fa[1] + u[1] * t1))
                centre.append((fa[0] + u[0] * (t1 + abs(dv)) + v[0] * dv, fa[1] + u[1] * (t1 + abs(dv)) + v[1] * dv))
            centre.append(fb)
            lines = []
            for sgn, name, a, b in ((side, pname, pa, pb), (-side, nname, na, nb)):
                # the normal of the centre line's first leg is v, so +pitch/2 lies on the side of v
                body = offset(centre, sgn * pitch / 2)
                pts = [pos(a), (pos(a)[0] + u[0] * (ha + LEAD), pos(a)[1] + u[1] * (ha + LEAD))] + body + \
                      [(pos(b)[0] - u[0] * (hb + LEAD), pos(b)[1] - u[1] * (hb + LEAD)), pos(b)]
                lines.append((name, pts))
            if all(self.segment_free(p, q, width, self.nets[name].GetNetCode(), FRONT, clearance)
                   for name, pts in lines for p, q in zip(pts, pts[1:]) if p != q):
                for name, pts in lines:
                    for p, q in zip(pts, pts[1:]):
                        self.add_track(p, q, width, self.nets[name], FRONT)
                return None
        return 'no clear dogleg between the two ends'

    def route_rf(self, name):
        """Lay the RF net on F.Cu, pad to pad, by the shortest clear path. Returns None or the reason."""
        net = self.nets[name]
        nc = self.netclass(name)
        width, clearance = nc.GetTrackWidth(), nc.GetClearance()
        pts = [(p.GetPosition().x, p.GetPosition().y) for p in self.pads[name] if p.IsOnLayer(self.layer[FRONT])]
        if len(pts) != len(self.pads[name]) or len(pts) < 2:
            return 'not every pad is on the front'
        done, todo, paths = [pts[0]], pts[1:], []
        while todo:                                  # shortest tree over the pads
            a, b = min(((a, b) for a in done for b in todo), key=lambda e: math.dist(e[0], e[1]))
            path = self.shortest(a, b, width, net.GetNetCode(), clearance)
            if path is None:
                return f'no clear path on F.Cu between pads at {self.xy(a)} and {self.xy(b)}'
            paths.append(path)
            done.append(b)
            todo.remove(b)
        for path in paths:
            for p, q in zip(path, path[1:]):
                self.add_track(p, q, width, net, FRONT)
        return None

    def shortest(self, a, b, width, netcode, clearance):
        """Points of a clear F.Cu path from a to b: the straight line, or an eight-direction search."""
        if self.segment_free(a, b, width, netcode, FRONT, clearance):
            return [a, b]
        goal = (int(round((b[0] - a[0]) / GRID)), int(round((b[1] - a[1]) / GRID)))
        reach = 6 * MM
        lo = (min(0, goal[0]) - int(reach / GRID), min(0, goal[1]) - int(reach / GRID))
        hi = (max(0, goal[0]) + int(reach / GRID), max(0, goal[1]) + int(reach / GRID))
        r = width / 2
        cache = {}

        def free(c):
            if c not in cache:
                ok = lo[0] <= c[0] <= hi[0] and lo[1] <= c[1] <= hi[1]
                if ok:
                    p = (a[0] + c[0] * GRID, a[1] + c[1] * GRID)
                    shape = pcbnew.SHAPE_CIRCLE(V(*p), int(r))
                    ok = self.inside(p, self.edge_clearance + r + MARGIN) \
                        and not self.copper.hit(shape, (p[0] - r, p[1] - r, p[0] + r, p[1] + r), netcode,
                                                self.layer[FRONT], clearance + 3 * MARGIN) \
                        and self.banned(shape, FRONT, False) is None
                cache[c] = ok
            return cache[c]

        steps = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]

        def rest(c):
            dx, dy = abs(goal[0] - c[0]), abs(goal[1] - c[1])
            return max(dx, dy) + 0.41421 * min(dx, dy)

        best = {((0, 0), None): 0.0}
        came = {}
        heap = [(rest((0, 0)), 0.0, (0, 0), None)]
        found = None
        while heap and len(best) < 400000:
            _, cost, c, d = heapq.heappop(heap)
            if cost > best.get((c, d), 1e18):
                continue
            if c == goal:
                found = (c, d)
                break
            for step in steps:
                n = (c[0] + step[0], c[1] + step[1])
                if not free(n):
                    continue
                ncost = cost + (1.41421 if step[0] and step[1] else 1.0) + (0.3 if d not in (None, step) else 0.0)
                if ncost < best.get((n, step), 1e18):
                    best[(n, step)] = ncost
                    came[(n, step)] = (c, d)
                    heapq.heappush(heap, (ncost + rest(n), ncost, n, step))
        if found is None:
            return None
        cells = []
        while found in came or found[0] == (0, 0):
            cells.append(found)
            if found[0] == (0, 0):
                break
            found = came[found]
        cells.reverse()
        pts = [a]
        for i in range(1, len(cells) - 1):
            if cells[i][1] != cells[i + 1][1]:           # a corner
                pts.append((a[0] + cells[i][0][0] * GRID, a[1] + cells[i][0][1] * GRID))
        pts.append(b)
        if all(self.segment_free(p, q, width, netcode, FRONT, clearance) for p, q in zip(pts, pts[1:])):
            return pts
        return None

    # ---------------------------------------------------------- plane vias
    def plane_vias(self):
        """Give each surface pad of a plane net a via beside it. Returns the pads left without one."""
        front = self.layer[FRONT]
        todo = []
        for name in self.plane:
            for pad in self.pads.get(name, []):
                if pad.HasHole() or not pad.IsOnLayer(front):
                    continue                              # a through-hole pad meets the plane itself
                bb = pad.GetBoundingBox()
                todo.append((min(bb.GetWidth(), bb.GetHeight()), pad.GetPosition().x, pad.GetPosition().y, name, pad))
        todo.sort(key=lambda e: e[:4])                    # the narrowest pads have the fewest places
        vias = collections.defaultdict(list)              # net name -> [(position, pads served)]
        for t in self.board.GetTracks():
            if t.GetClass() == 'PCB_VIA' and t.GetNetname() in self.plane:
                vias[t.GetNetname()].append([(t.GetPosition().x, t.GetPosition().y), 1])
        attached = set()
        for t in self.board.GetTracks():
            if t.GetClass() != 'PCB_VIA' and t.GetNetname() in self.plane:
                attached.update(((t.GetStart().x, t.GetStart().y), (t.GetEnd().x, t.GetEnd().y)))
        placed = shared = 0
        left = []
        dirs = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]
        for _, x, y, name, pad in todo:
            net = self.nets[name]
            code = net.GetNetCode()
            nc = self.netclass(name)
            dia, drill, clearance = nc.GetViaDiameter(), nc.GetViaDrill(), nc.GetClearance()
            bb = pad.GetBoundingBox()
            hw, hh = bb.GetWidth() / 2, bb.GetHeight() / 2
            if any(abs(p[0] - x) <= hw and abs(p[1] - y) <= hh for p in attached):
                continue                                  # the input already has a track on this pad
            stub = max(self.min_track, min(nc.GetTrackWidth(), 2 * min(hw, hh)))
            fp = pad.GetParentFootprint()
            fpads = list(fp.Pads())
            centre = (sum(p.GetPosition().x for p in fpads) / len(fpads),
                      sum(p.GetPosition().y for p in fpads) / len(fpads))
            out = self.escape(pad, centre)
            r = dia / 2

            # Freerouting joins a track to a pad or via only if the track ends exactly on its centre
            here = (x, y)

            def edge(v):                                  # length of the track outside the pad, roughly
                return math.dist(v, (min(max(v[0], x - hw), x + hw), min(max(v[1], y - hh), y + hh)))

            def stub_ok(v):
                return self.segment_free(here, v, stub, code, FRONT, clearance)

            def soft(v):                                  # blocks a neighbour's way out: allowed, not liked
                shape = pcbnew.SHAPE_CIRCLE(V(*v), int(r))
                s = here
                seg = pcbnew.SHAPE_SEGMENT(V(*s), V(*v), int(stub))
                return bool(self.lanes.hit(shape, (v[0] - r, v[1] - r, v[0] + r, v[1] + r), code, front, clearance)
                            or self.lanes.hit(seg, (min(s[0], v[0]) - r, min(s[1], v[1]) - r, max(s[0], v[0]) + r,
                                                    max(s[1], v[1]) + r), code, front, clearance))

            def via_ok(v):
                shape = pcbnew.SHAPE_CIRCLE(V(*v), int(r))
                box = (v[0] - r, v[1] - r, v[0] + r, v[1] + r)
                if not self.inside(v, self.edge_clearance + r + MARGIN) or self.banned(shape, None, True):
                    return False
                if self.copper.hit(shape, box, code, None, clearance + MARGIN):
                    return False
                # keep off the solder of every pad, its own net's too, and off other holes
                if self.solder.hit(shape, box, -1, None, VIA_GAP - MARGIN):
                    return False
                return all(math.dist(other[0], v) >= other[1] + drill / 2 + self.hole_to_hole + MARGIN
                           for other in self.via_holes)

            best = None
            for entry in vias[name]:
                d = edge(entry[0])
                if d <= VIA_SHARE and entry[1] < 6 and stub_ok(entry[0]):
                    score = d - 0.3 * MM + (1.5 * MM if soft(entry[0]) else 0)
                    if best is None or score < best[0]:
                        best = (score, entry[0], entry)
            reach = 0.0
            while reach <= VIA_REACH and (best is None or best[0] > reach + r + VIA_GAP):
                for d in dirs:
                    k = (r + VIA_GAP + reach) / (math.hypot(*d) if d[0] and d[1] else 1)
                    v = (round((x + d[0] * (hw + k)) / 1000) * 1000 if d[0] else x,
                         round((y + d[1] * (hh + k)) / 1000) * 1000 if d[1] else y)
                    if not via_ok(v) or not stub_ok(v):
                        continue
                    score = edge(v) + (1.5 * MM if soft(v) else 0) \
                        + (0 if out and d == out else 0.05 * MM) + (0.1 * MM if d[0] and d[1] else 0)
                    if best is None or score < best[0]:
                        best = (score, v, None)
                reach += 0.25 * MM
            if best is None:
                left.append(pad)
                continue
            _, v, entry = best
            if entry is None:
                self.add_via(v, net, dia, drill)
                self.via_holes.append((v, drill / 2))
                vias[name].append([v, 1])
                placed += 1
            else:
                entry[1] += 1
                shared += 1
            self.add_track(here, v, stub, net, FRONT)
        rep = {'pads': len(todo), 'vias_placed': placed, 'pads_sharing_a_via': shared,
               'left_to_freerouting': [f'{p.GetParentFootprint().GetReference()}.{p.GetNumber()} [{p.GetNetname()}]'
                                       for p in left]}
        self.report['prerouted']['plane_vias'] = rep
        self.note(f'plane vias: {placed} placed for {len(todo)} pads ({shared} pads share one); '
                  f'{len(left)} pads left to Freerouting')

    def collect_holes(self):
        self.via_holes = []
        for t in self.board.GetTracks():
            if t.GetClass() == 'PCB_VIA':
                self.via_holes.append(((t.GetPosition().x, t.GetPosition().y), t.GetDrillValue() / 2))
        for fp in self.board.GetFootprints():
            for pad in fp.Pads():
                if pad.HasHole():
                    self.via_holes.append(((pad.GetPosition().x, pad.GetPosition().y),
                                           max(pad.GetDrillSizeX(), pad.GetDrillSizeY()) / 2))

    # ------------------------------------------------------------------ DSN
    @staticmethod
    def dsn_parse(text):
        """Specctra text to nested lists. Atoms keep their quotes, so writing them back is exact."""
        root = []
        stack = [root]
        i, n = 0, len(text)
        while i < n:
            c = text[i]
            if c.isspace():
                i += 1
            elif c == '(':
                new = []
                stack[-1].append(new)
                stack.append(new)
                i += 1
            elif c == ')':
                stack.pop()
                i += 1
            elif c == '"' and stack[-1] == ['string_quote']:
                stack[-1].append('"')                     # (string_quote ") names the quote character
                i += 1
            else:
                j = i
                while j < n and not text[j].isspace() and text[j] not in '()':
                    j = text.index('"', j + 1) + 1 if text[j] == '"' else j + 1
                stack[-1].append(text[i:j])
                i = j
        return root[0]

    @staticmethod
    def dsn_text(node, depth=0):
        if not isinstance(node, list):
            return node
        if all(not isinstance(x, list) for x in node) or depth >= 3:
            flat = lambda x: '(' + ' '.join(flat(y) for y in x) + ')' if isinstance(x, list) else x
            return flat(node)
        pad = '\n' + '  ' * (depth + 1)
        out = '('
        for i, x in enumerate(node):
            out += (pad if isinstance(x, list) else ('' if i == 0 else ' ')) + Router.dsn_text(x, depth + 1)
        return out + '\n' + '  ' * depth + ')'

    @staticmethod
    def dsn_points(chain):
        out = []
        for k in range(chain.PointCount()):
            p = chain.CPoint(k)
            out += ['%.1f' % (p.x / 1000), '%.1f' % (-p.y / 1000)]
        return out + out[:2]

    def export_dsn(self, path, back_nets, bump):
        """Write the DSN Freerouting gets. back_nets may use B.Cu; bump maps net -> extra clearance (nm)."""
        raw = path.with_suffix('.kicad.dsn')
        if not pcbnew.ExportSpecctraDSN(self.board, str(raw)):
            raise SystemExit('pcbnew could not export a Specctra DSN from the board')
        tree = self.dsn_parse(raw.read_text())
        q = lambda name: name if re.fullmatch(r'[A-Za-z0-9_.+/\-]+', name) else '"' + name + '"'
        unq = lambda tok: tok[1:-1] if tok.startswith('"') and tok.endswith('"') else tok
        structure = next(x for x in tree if isinstance(x, list) and x[0] == 'structure')
        network = next(x for x in tree if isinstance(x, list) and x[0] == 'network')
        classes = [x for x in network if isinstance(x, list) and x[0] == 'class']
        rules = [next((y for y in c if isinstance(y, list) and y[0] == 'rule'), None) for c in classes]
        value = lambda rule, key: next((float(y[1]) for y in rule if isinstance(y, list) and y[0] == key
                                        and len(y) == 2), None) if rule else None
        widths = [w for w in (value(r, 'width') for r in rules) if w]
        clears = [c for c in (value(r, 'clearance') for r in rules) if c]
        min_clear = min(clears) * 1000 if clears else 0.15 * MM

        # the outline drawn in: Freerouting keeps only its track clearance to the edge
        inset = pcbnew.SHAPE_POLY_SET(self.outline)
        inset.Inflate(-int(max(0, self.edge_clearance - min_clear) + 2 * MARGIN),
                      pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, 5000)
        keep = []
        for o in range(inset.OutlineCount()):
            for h in range(inset.HoleCount(o)):
                keep.append(['keepout', '""', ['polygon', 'signal', '0'] + self.dsn_points(inset.Hole(o, h))])
        for area in self.rule_areas:
            poly = area['outline']
            for o in range(poly.OutlineCount()):
                pts = self.dsn_points(poly.Outline(o))
                for name in area['layers']:
                    # a through via has copper on every layer, so "no tracks" also bars vias
                    keep.append(['keepout' if area['tracks'] else 'via_keepout', '""', ['polygon', name, '0'] + pts])
        planes = []
        new = []
        for x in structure:
            head = x[0] if isinstance(x, list) else None
            if head == 'layer':
                kind = next(y for y in x if isinstance(y, list) and y[0] == 'type')
                kind[1] = 'power' if unq(x[1]) in NO_TRACK_LAYERS else 'signal'
            elif head == 'boundary':
                x = ['boundary', ['path', 'pcb', '0'] + self.dsn_points(inset.Outline(0))]
            elif head == 'plane':
                layer = unq(x[2][1])
                if not self.args.keep_outer_planes and layer in (FRONT, BACK):
                    continue
                planes.append(f'{unq(x[1])} on {layer}')
            elif head in ('keepout', 'via_keepout', 'wire_keepout', 'place_keepout'):
                continue
            elif head == 'rule':
                for y in x:
                    if isinstance(y, list) and y[0] == 'clearance' and len(y) == 2:
                        y[1] = '%.1f' % (float(y[1]) + MARGIN / 1000)
            new.append(x)
            if head == 'boundary':
                new += keep
        structure[:] = new

        # classes: one per (KiCad class, allowed layers, extra clearance)
        groups = collections.OrderedDict()
        for c in classes:
            nets = [t for t in c[2:] if not isinstance(t, list)]
            circuit = next((y for y in c if isinstance(y, list) and y[0] == 'circuit'), ['circuit'])
            rule = next((y for y in c if isinstance(y, list) and y[0] == 'rule'), None)
            for tok in nets:
                name = unq(tok)
                layers = [FRONT] if name in self.front_only else list(self.signal_layers)
                if name in back_nets:
                    layers.append(BACK)
                key = (c[1], tuple(layers), bump.get(name, 0))
                groups.setdefault(key, (circuit, rule, []))[2].append(tok)
        network[:] = [x for x in network if not (isinstance(x, list) and x[0] == 'class')]
        used = collections.Counter()
        for (cname, layers, extra), (circuit, rule, nets) in groups.items():
            used[cname] += 1
            name = unq(cname) if used[cname] == 1 else f'{unq(cname)}__{used[cname]}'
            new_circuit = [y for y in circuit if not (isinstance(y, list) and y[0] == 'use_layer')]
            new_circuit.append(['use_layer'] + [q(l) for l in layers])
            new_rule = ['rule']
            for y in (rule or [])[1:]:
                if isinstance(y, list) and y[0] == 'clearance' and len(y) == 2:
                    y = ['clearance', '%.1f' % (float(y[1]) + (MARGIN + extra) / 1000)]
                new_rule.append(y)
            network.append(['class', q(name)] + nets + [new_circuit, new_rule])
        path.write_text(self.dsn_text(tree) + '\n')
        return {'planes_kept': planes, 'keepouts': len(keep), 'classes': len(groups),
                'track_widths_um': sorted(set(widths))}

    # ----------------------------------------------------------- Freerouting
    def isolation(self):
        """A command prefix that gives the child no network interface at all, if the system allows one."""
        for prefix in (['unshare', '-n'], ['unshare', '-r', '-n']):
            try:
                if subprocess.run(prefix + ['true'], capture_output=True, timeout=10).returncode == 0:
                    return prefix
            except (OSError, subprocess.TimeoutExpired):
                pass
        return []

    def freerouting(self, tag, dsn, ses, passes, limit):
        """One Freerouting run. Returns its record for the report; ses exists afterwards if it worked."""
        a = self.args
        home = self.work / 'fr-home'
        tmp = self.work / 'fr-tmp'
        (tmp / 'freerouting').mkdir(parents=True, exist_ok=True)
        home.mkdir(exist_ok=True)
        # Freerouting keeps its settings in <java.io.tmpdir>/freerouting; start from ones that send nothing
        (tmp / 'freerouting' / 'freerouting.json').write_text(json.dumps({
            'profile': {'id': '00000000-0000-4000-8000-000000000000', 'email': '', 'allow_telemetry': False,
                        'allow_contact': False},
            'gui': {'enabled': False}, 'usage_and_diagnostic_data': {'disable_analytics': True},
            'api_server': {'enabled': False, 'http_allowed': False, 'endpoints': []}, 'version': '2.1.0'}))
        env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'HOME': str(home), 'LANG': 'C.UTF-8',
               'FREEROUTING__USAGE_AND_DIAGNOSTIC_DATA__DISABLE_ANALYTICS': 'true',
               'FREEROUTING__GUI__ENABLED': 'false'}
        if not hasattr(self, 'netns'):
            self.netns = self.isolation()
        cmd = self.netns + [
            'java', '-Djava.awt.headless=true', f'-Djava.io.tmpdir={tmp}', f'-Duser.home={home}',
            # no proxy is inherited; these send anything that still tries to a closed local port
            '-Dhttp.proxyHost=127.0.0.1', '-Dhttp.proxyPort=9', '-Dhttps.proxyHost=127.0.0.1',
            '-Dhttps.proxyPort=9', '-DsocksProxyHost=127.0.0.1', '-DsocksProxyPort=9',
            '-jar', str(a.jar), '-de', str(dsn), '-do', str(ses),
            '-mp', str(passes), f'--router.stop_pass_no={passes}',     # the second is the one 2.1.0 obeys
            '-da', '--usage_and_diagnostic_data.disable_analytics=true', '--profile.allow_telemetry=false',
            '--profile.allow_contact=false', '--gui.enabled=false', '--api_server.enabled=false',
            '-l', 'en', '--router.max_threads=1', f'--router.scoring.via_costs={a.via_cost}',
            '--router.scoring.default_undesired_direction_trace_cost=1.3',
            f'--router.optimizer.enabled={"true" if a.optimize else "false"}', '-mt', '1']
        log = self.work / f'{tag}.log'
        rec = {'tag': tag, 'command': ' '.join(cmd), 'passes_allowed': passes, 'time_limit_s': limit,
               'network_namespace': bool(self.netns)}
        for attempt in (1, 2):
            if ses.exists():
                ses.unlink()
            start = time.time()
            with open(log, 'w') as out:
                proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, env=env, cwd=str(self.work))
                timed_out = False
                while proc.poll() is None:
                    time.sleep(0.5)
                    if time.time() - start > limit:
                        timed_out = True
                        proc.kill()
                        proc.wait()
            text = log.read_text(errors='replace')
            done = [int(n) for n in re.findall(r'Auto-router pass #(\d+) .*? was completed', text)]
            rec.update({'seconds': round(time.time() - start, 1), 'passes_run': max(done, default=0),
                        'timed_out': timed_out, 'exit_code': proc.returncode, 'log': str(log)})
            if not timed_out or attempt == 2 or not done:
                break
            # no result is written when the run is cut short: repeat with the passes that had finished
            passes = max(done)
            cmd = [f'--router.stop_pass_no={passes}' if c.startswith('--router.stop_pass_no=') else c for c in cmd]
            self.note(f'Freerouting passed the {limit} s limit after {passes} passes; running those again')
            rec['repeated_with_passes'] = passes
        rec['pass_scores'] = [{'pass': int(n), 'seconds': float(s), 'unrouted': int(u)} for n, s, u in re.findall(
            r'Auto-router pass #(\d+) .*? was completed in ([\d.]+) seconds .*?\((\d+) unrouted', text)]
        start_json = text.rfind('\n{\n')
        if start_json >= 0:
            try:
                rec['statistics'] = json.JSONDecoder().raw_decode(text[start_json + 1:])[0]
            except ValueError:
                pass
        # what the log says about the network
        lines = text.splitlines()
        rec['network'] = {
            'environment_variables_removed': list(PROXY_VARS),
            'environment_given': sorted(env),
            'analytics_disabled_by': ['-da', 'settings file', 'environment variable'],
            'connection_attempts_that_failed': sorted({l.strip()[:160] for l in lines if re.search(
                r'ConnectException|UnknownHostException|Network is unreachable|Connection refused|'
                r'UnresolvedAddress|HttpConnectTimeout', l) and not l.lstrip().startswith('at ')}),
            'lines_suggesting_a_transfer': [l.strip()[:200] for l in lines if re.search(
                r'New version available|analytics|upload|bigquery|segment\.|api\.freerouting|track(ed|ing) event',
                l, re.I) and 'disable' not in l.lower()],
        }
        rec['network']['verdict'] = (
            'nothing was sent: no line of the log reports a transfer' + (
                '; the only network use was the start-up version check, which failed'
                if rec['network']['connection_attempts_that_failed'] else '')
            if not rec['network']['lines_suggesting_a_transfer'] else 'CHECK THE LOG: see lines_suggesting_a_transfer')
        rec['errors'] = [l.strip()[:200] for l in lines if re.search(r' (ERROR|FATAL) ', l)][:20]
        rec['session_written'] = ses.exists() and ses.stat().st_size > 0
        self.report['freerouting']['runs'].append(rec)
        self.note(f'Freerouting {tag}: {rec["passes_run"]} passes in {rec["seconds"]} s, '
                  + (f'{rec["pass_scores"][-1]["unrouted"]} unrouted by its count' if rec['pass_scores'] else
                     'no pass completed') + ('' if rec['session_written'] else '; NO session file'))
        return rec

    # ------------------------------------------------------------ check, repair
    def drc(self, path, tag):
        out = self.work / f'{tag}.drc.json'
        run = subprocess.run(['kicad-cli', 'pcb', 'drc', '--format', 'json', '--severity-all', '-o', str(out),
                              str(path)], capture_output=True, text=True)
        if not out.exists():
            raise SystemExit(f'kicad-cli pcb drc failed: {run.stdout}{run.stderr}')
        data = json.loads(out.read_text())
        return data.get('violations', []), data.get('unconnected_items', [])

    @staticmethod
    def signature(v):
        return (v['type'], tuple(sorted(i.get('uuid', '') for i in v['items'])))

    def net_of(self, description):
        m = re.search(r'\[([^\]]*)\]', description)
        return m.group(1) if m else None

    def tracks_by_uuid(self):
        return {uuid(t): t for t in self.board.GetTracks()}

    def is_auto(self, t):
        return uuid(t) not in self.input_items and uuid(t) not in self.own_items

    def remove_dangling(self, path, tag):
        """Delete autorouted tracks and vias that end nowhere, until KiCad finds none. Returns the count."""
        removed = 0
        for turn in range(6):
            self.save(path)
            violations, _ = self.drc(path, f'{tag}.dangling{turn}')
            items = self.tracks_by_uuid()
            victims = {}
            for v in violations:
                if v['type'] in DANGLING:
                    for i in v['items']:
                        t = items.get(i.get('uuid'))
                        if t is not None and self.is_auto(t):
                            victims[i['uuid']] = t
            if not victims:
                break
            for t in victims.values():
                self.board.Remove(t)
            removed += len(victims)
        return removed

    def route_round(self, tag, passes, back_nets, bump):
        dsn, ses = self.work / f'{tag}.dsn', self.work / f'{tag}.ses'
        # the input's tracks and the tool's own are fixed; Freerouting may move what it laid before
        for t in self.board.GetTracks():
            t.SetLocked(not self.is_auto(t))
        info = self.export_dsn(dsn, back_nets, bump)
        rec = self.freerouting(tag, dsn, ses, passes, self.args.timeout)
        rec['dsn'] = info
        if not rec['session_written']:
            return False
        if not pcbnew.ImportSpecctraSES(self.board, str(ses)):
            self.note(f'KiCad could not import {ses}')
            return False
        self.board.BuildConnectivity()
        rec['dangling_removed'] = self.remove_dangling(self.work / f'{tag}.kicad_pcb', tag)
        return True

    def run(self):
        a = self.args
        self.load()
        self.note(f'board: {self.report["board"]["footprints"]} footprints, {len(self.nets)} nets, layers '
                  f'{", ".join(self.layer_names)}, planes {self.plane}')
        base_path = self.work / 'input.kicad_pcb'
        self.save(base_path)
        base_v, base_u = self.drc(base_path, 'input')
        baseline = collections.Counter(self.signature(v) for v in base_v)
        self.report['input_drc'] = {'violations': dict(collections.Counter(v['type'] for v in base_v)),
                                    'unconnected': len(base_u)}
        self.preroute()
        self.collect_holes()
        own = a.plane_vias == 'own'
        self.report['decisions']['plane_vias'] = (
            'placed by this tool beside the pads; the inner planes stay in the DSN so Freerouting counts them '
            'as connected and serves the pads the tool could not' if own else
            'left to Freerouting (--plane-vias freerouting); the inner planes are in the DSN')
        self.report['decisions']['outer_zones'] = (
            'kept in the DSN (--keep-outer-planes)' if a.keep_outer_planes else
            'F.Cu and B.Cu zones left out of the DSN: Freerouting would take every pad inside them as connected')
        self.report['decisions']['layers'] = {
            'signal and power classes': self.signal_layers, 'diff100 and rf50': [FRONT],
            'no tracks': list(NO_TRACK_LAYERS), BACK: 'closed; opened only for nets that cannot be completed '
                                                     'otherwise' if a.back == 'auto' else a.back}
        if own:
            self.plane_vias()
        self.save(self.work / 'prerouted.kicad_pcb')

        back_nets, bump = set(), {}
        ok = self.route_round('run1', a.passes, back_nets if a.back != 'open' else set(self.nets), bump)
        if not ok:
            self.note('Freerouting gave no result; the output holds only what the tool itself placed')
        final = self.work / 'check.kicad_pcb'
        for turn in range(2, a.rounds + 2):
            self.save(final)
            violations, unconnected = self.drc(final, f'check{turn - 1}')
            new = [v for v in violations if not baseline.get(self.signature(v))]
            items = self.tracks_by_uuid()
            rip = set()
            for v in new:
                if v['type'] not in REROUTE:
                    continue
                for i in v['items']:
                    t = items.get(i.get('uuid'))
                    if t is not None and self.is_auto(t):
                        rip.add(t.GetNetname())
            open_nets = {self.net_of(i['description']) for u in unconnected for i in u['items']} - {None}
            if not ok or turn == a.rounds + 1 or not (rip or open_nets):
                break
            for name in rip:
                bump[name] = bump.get(name, 0) + 0.04 * MM
            victims = [t for t in self.board.GetTracks() if t.GetNetname() in rip and self.is_auto(t)]
            for t in victims:
                self.board.Remove(t)
            newly_back = set()
            if a.back == 'auto':
                newly_back = {n for n in open_nets if n not in self.front_only and n not in self.plane} - back_nets
                back_nets |= newly_back
            self.report['repairs'].append({
                'round': turn, 'nets_ripped_up_for_rule_violations': sorted(rip),
                'tracks_removed': len(victims), 'nets_still_open': sorted(open_nets),
                'nets_now_allowed_on_B.Cu': sorted(newly_back)})
            self.note(f'repair round {turn}: {len(rip)} nets ripped up for rule violations, {len(open_nets)} nets '
                      f'open' + (f', B.Cu opened for {sorted(newly_back)}' if newly_back else ''))
            ok = self.route_round(f'run{turn}', max(a.passes // 2, 10), back_nets, bump)
        # restore the lock state: what the input had locked stays locked, everything else is free
        for t in self.board.GetTracks():
            t.SetLocked(self.input_items.get(uuid(t), False))
        self.save(a.out)
        violations, unconnected = self.drc(a.out, 'final')
        self.summarise(violations, unconnected, baseline, back_nets)
        self.report['run_time_s'] = round(time.time() - self.t0, 1)
        report = a.out.with_suffix('.report.json')
        report.write_text(json.dumps(self.report, indent=1) + '\n')
        r = self.report['result']
        self.note(f'wrote {a.out} and {report}')
        print(f'RESULT: {r["nets_routed"]} of {r["nets_to_route"]} nets complete, {r["unconnected"]} open '
              f'connections, {r["vias"]} vias, {r["tracks_on_B.Cu"]} tracks on B.Cu, DRC {r["drc_errors_new"]} new '
              f'errors and {r["drc_warnings_new"]} new warnings, {self.report["run_time_s"]} s')
        if a.keep:
            print(f'work files (DSN, SES, logs, DRC reports) are in {self.work}')
        elif not a.work:
            shutil.rmtree(self.work, ignore_errors=True)
        return 0 if r['unconnected'] == 0 and r['drc_errors_new'] == 0 else 1

    def summarise(self, violations, unconnected, baseline, back_nets):
        b = self.board
        per_net = {}
        for name, net in sorted(self.nets.items()):
            if len(self.pads.get(name, [])) < 2:
                continue
            per_net[name] = {'class': net.GetNetClassName(), 'pads': len(self.pads[name]), 'length_mm': 0.0,
                             'vias': 0, 'layers': set(), 'complete': True}
        vias, back, inner_plane = [], [], []
        for t in b.GetTracks():
            name = t.GetNetname()
            who = 'input' if uuid(t) in self.input_items else 'tool' if uuid(t) in self.own_items else 'freerouting'
            rec = per_net.get(name)
            if t.GetClass() == 'PCB_VIA':
                p = t.GetPosition()
                vias.append({'net': name, 'at': self.xy((p.x, p.y)), 'placed_by': who})
                if rec:
                    rec['vias'] += 1
                continue
            layer = b.GetLayerName(t.GetLayer())
            if rec:
                rec['length_mm'] += t.GetLength() / MM
                rec['layers'].add(layer)
            if layer == BACK or layer in NO_TRACK_LAYERS:
                (back if layer == BACK else inner_plane).append({
                    'net': name, 'from': self.xy((t.GetStart().x, t.GetStart().y)),
                    'to': self.xy((t.GetEnd().x, t.GetEnd().y)), 'length_mm': round(t.GetLength() / MM, 3),
                    'placed_by': who})
        open_list = []
        for u in unconnected:
            nets = {self.net_of(i['description']) for i in u['items']} - {None}
            for n in nets:
                if n in per_net:
                    per_net[n]['complete'] = False
            open_list.append({'net': sorted(nets), 'between': [
                {'item': i['description'], 'at': self.xy((i['pos']['x'] * MM, i['pos']['y'] * MM))}
                for i in u['items']]})
        for rec in per_net.values():
            rec['length_mm'] = round(rec['length_mm'], 3)
            rec['layers'] = sorted(rec['layers'])
        by_type = {}
        for v in violations:
            e = by_type.setdefault(v['type'], {'severity': v['severity'], 'count': 0, 'new': 0, 'items': []})
            e['count'] += 1
            is_new = not baseline.get(self.signature(v))
            e['new'] += is_new
            if is_new or v['type'] in REROUTE:
                e['items'].append({'what': v['description'], 'new': is_new, 'items': [
                    {'item': i['description'], 'at': self.xy((i['pos']['x'] * MM, i['pos']['y'] * MM))}
                    for i in v['items']]})
        for e in by_type.values():
            if not e['items']:
                del e['items']                       # all of this type were in the input already
        pairs = {}
        for base, state in self.report['prerouted'].get('pairs', {}).items():
            members = [n for n in per_net if n in (base + '_P', base + '_N', base + '+', base + '-')]
            if len(members) == 2:
                lengths = [per_net[n]['length_mm'] for n in members]
                pairs[base] = {'lengths_mm': dict(zip(members, lengths)), 'skew_mm': round(abs(lengths[0] - lengths[1]), 3)}
        self.report['pairs'] = pairs
        self.report['nets'] = per_net
        self.report['open_connections'] = open_list
        self.report['vias'] = vias
        self.report['tracks_on_B.Cu'] = back
        self.report['tracks_on_plane_layers'] = inner_plane
        self.report['drc'] = by_type
        self.report['result'] = {
            'nets_to_route': len(per_net), 'nets_routed': sum(r['complete'] for r in per_net.values()),
            'nets_incomplete': sorted(n for n, r in per_net.items() if not r['complete']),
            'unconnected': len(unconnected), 'vias': len(vias),
            'vias_by': dict(collections.Counter(v['placed_by'] for v in vias)),
            'tracks_on_B.Cu': len(back), 'nets_on_B.Cu': sorted({t['net'] for t in back}),
            'nets_allowed_on_B.Cu': sorted(back_nets),
            'tracks_on_plane_layers': len(inner_plane),
            'track_length_mm': round(sum(r['length_mm'] for r in per_net.values()), 1),
            'drc_errors': sum(e['count'] for e in by_type.values() if e['severity'] == 'error'),
            'drc_warnings': sum(e['count'] for e in by_type.values() if e['severity'] == 'warning'),
            'drc_errors_new': sum(e['new'] for e in by_type.values() if e['severity'] == 'error'),
            'drc_warnings_new': sum(e['new'] for e in by_type.values() if e['severity'] == 'warning'),
            'drc_new_by_type': {t: e['new'] for t, e in sorted(by_type.items()) if e['new']}}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--board', type=Path, default=BOARD, help='unrouted board (never written)')
    ap.add_argument('--out', type=Path, default=OUT, help='routed board to write')
    ap.add_argument('--jar', type=Path, default=Path(os.environ.get('GX_FREEROUTING_JAR', JAR)),
                    help='freerouting-2.1.0.jar (default: $GX_FREEROUTING_JAR)')
    ap.add_argument('--passes', type=int, default=40, help='autorouter passes allowed in the first run')
    ap.add_argument('--timeout', type=int, default=900, help='wall-clock limit of one Freerouting run, seconds')
    ap.add_argument('--rounds', type=int, default=3, help='repair runs allowed after the first run')
    ap.add_argument('--prerouted', type=Path, help='routed board to take the pairs and the RF net from')
    ap.add_argument('--prerouted-nets', default='', help='further nets or classes to copy from it, or "all"')
    ap.add_argument('--plane-vias', choices=('own', 'freerouting'), default='own',
                    help='who places the vias to the inner planes')
    ap.add_argument('--back', choices=('auto', 'closed', 'open'), default='auto',
                    help='B.Cu: closed, open to all, or opened only for nets that fail (default)')
    ap.add_argument('--via-cost', type=int, default=80, help="Freerouting's cost of a via (its default is 50)")
    ap.add_argument('--optimize', action='store_true', help="run Freerouting's optimizer after routing (slow)")
    ap.add_argument('--keep-outer-planes', action='store_true', help='leave the F.Cu and B.Cu zones in the DSN '
                    '(for experiments; see the module text)')
    ap.add_argument('--keep', action='store_true', help='keep the DSN, SES, logs and DRC files in a work directory')
    ap.add_argument('--work', help='work directory (default: <out>.fr-work with --keep, else a temporary one)')
    a = ap.parse_args()
    a.board, a.out = a.board.resolve(), a.out.resolve()
    if not a.board.exists():
        raise SystemExit(f'{a.board} does not exist')
    if a.board == a.out or a.out.with_suffix('.kicad_pro') == a.board.with_suffix('.kicad_pro'):
        raise SystemExit('the output must not be the input board')
    if not a.jar.exists():
        raise SystemExit(f'{a.jar} not found. Download {JAR_URL} and name it with --jar or GX_FREEROUTING_JAR')
    a.out.parent.mkdir(parents=True, exist_ok=True)
    sys.exit(Router(a).run())


if __name__ == '__main__':
    main()
