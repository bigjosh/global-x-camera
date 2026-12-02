"""Route the ESP32-P4 beta board with the Freerouting autorouter and check the result with KiCad.

What it does, in order:

1. Copies the board (with its project file, which holds the net classes, its rule file and a library
   table) to a work directory and loads the copy with pcbnew. The input is never written. Tracks and
   vias already on the board (the camera fan-out of tools/route_p4_camera.py) are kept and locked, so
   Freerouting gets them as fixed wiring.
2. Routes what an autorouter should not decide, unless the board already has it. The differential
   pairs (class CSI, the README's diff100) are laid on F.Cu as coupled pairs with the class's pair
   width and gap, and the RF nets (class RF, rf50) on F.Cu with the class width by the shortest clear
   path. With --prerouted the tracks of those nets are copied from an already routed board instead. A
   pair that cannot be laid simply (one dogleg or one corner) is reported and left to Freerouting,
   held to F.Cu; a net that already has tracks is left alone.
3. Gives every ground pad a via to the In1.Cu plane and every 3.3 V pad a via to the In2.Cu pour, beside
   the pad and never in it (the board is soldered by hand), with a short track from the pad.
   The plane pads of a two-row fine-pitch connector are joined by a track between the rows with a via
   beyond each end, since no via may sit between or beside such pads.
4. Exports a Specctra DSN with pcbnew and rewrites it: the outline is drawn in so tracks keep the
   board's edge clearance, the front zone is removed (see below), the keep-outs are written again from
   the board's rule areas, vias are barred around fine-pitch pads, In1.Cu is declared a power layer, and
   every net class is limited to the layers it may use (F.Cu and In2.Cu; the pairs and the RF net F.Cu
   only; B.Cu closed). A spacing that gxb.kicad_dru asks of a class's tracks (the pairs' 0.36 mm) is
   given as that class's clearance once its nets are laid.
5. Runs Freerouting headless and offline, with a pass limit and a wall-clock limit, and keeps its log.
6. Imports the session file, removes dangling ends, and has kicad-cli refill the zones and run the DRC.
   Nets that break a rule are ripped up and routed again with more clearance; nets that could not be
   completed are tried again with B.Cu open to them (and reported, since the back should stay one
   unbroken ground pour). A JSON report is written next to the output board.

Why the planes are handled this way (found by experiment with KiCad 10.0.8 and Freerouting 2.1.0):
KiCad writes every zone, filled or not, as a Specctra "plane" covering the zone's outline. Freerouting
takes a pad that lies inside a plane of its own net on its own layer as connected. With the F.Cu ground
fill in the file it therefore routes no ground at all, and after KiCad refills the zones the ground pads
that the fill cannot reach are open. So the front zone is left out of the DSN and the tool places the
plane vias itself, where it can apply the rules Freerouting does not know (beside the pad, outside the
no-via areas, clear of the escape path of the neighbouring pins). The other planes stay in the DSN, so
Freerouting sees those vias as complete connections and adds a via for any pad the tool could not
serve. --plane-vias freerouting leaves all of them to Freerouting instead.

Other things learned that the code depends on:
- KiCad's exporter writes a rule area that only forbids footprints as a full keep-out, and writes
  "wire_keepout", which Freerouting ignores. Hence the keep-outs are rebuilt here.
- Freerouting knows no separate edge clearance; it uses the track clearance at the outline.
- Freerouting 2.1.0 ignores "-mp" in headless mode. The pass limit that works is the internal setting
  --router.stop_pass_no. Its own job timeout does not write a result, so the wall-clock limit is kept
  here: on a timeout the run is repeated up to the last pass that had finished.
- From its eighth pass on, Freerouting 2.1.0 may "restore an earlier board"; the session file it then
  writes is the board before the restore, not the final one (it reported 0 unrouted and wrote 18 open).
  So it is run seven passes at a time, each run starting from the board the last one left, with the
  pass numbers carried on (they set its rip-up cost and which passes use the thorough search).
- Freerouting joins a track to a pad, a via or another track only where an end of the track lies exactly
  on the centre or on the other track's end. KiCad's exporter prints six significant digits (0.5 um
  lost right of x = 100 mm on the page) and strings segments into paths, so a routed board read back by
  Freerouting showed 38 open connections where it had just reported 16. The wiring section is therefore
  written here (see dsn_wiring), and the tool's own tracks end on pad and via centres.
- Locked tracks are exported as "(type fix)", are left out of the session file by Freerouting and are
  kept by KiCad's import; unlocked ones are replaced by the session's.
- The zones are filled by "kicad-cli pcb drc --refill-zones --save-board", not from Python: pcbnew's
  filler does not honour the edge and hole clearances on this board (found by the board tool's author).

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
CLASSES_DIFF = ('diff100', 'CSI')            # the README's name and the one the board script gives the class
CLASSES_RF = ('rf50', 'RF')
FRONT, BACK = 'F.Cu', 'B.Cu'
NO_TRACK_LAYERS = ('In1.Cu',)               # README: solid ground plane, no tracks
PROXY_VARS = ('JAVA_TOOL_OPTIONS', 'HTTPS_PROXY', 'HTTP_PROXY', 'https_proxy', 'http_proxy', 'ALL_PROXY',
              'all_proxy', '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS')

VIA_GAP = 0.20 * MM          # bare board between a pad and the via placed beside it
FINE = 0.20 * MM             # a pad this narrow or narrower is fine pitch (the 0.35 mm camera connector)
FINE_GAP = 0.50 * MM         # fab-rules.json: nearest via edge 0.5 mm from such a pad, none between the rows
VIA_REACH = 2.5 * MM         # how far from its pad a plane via may sit
VIA_SHARE = 1.6 * MM         # a pad may use a neighbour's via up to this far away
LANE = 1.2 * MM              # length of the escape path kept clear in front of a signal pad
LEAD = 0.10 * MM             # straight lead out of a pad before a pair starts to converge
MARGIN = 0.006 * MM          # added to clearances in the tool's own tests and given to Freerouting
GRID = 0.10 * MM             # search grid of the RF path
# Passes per Freerouting process. From its 8th pass on, 2.1.0 may restore an earlier board, and after that
# the session it writes is stale (it shows the board before the restore, not the final one).
CHUNK = 7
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
        self.reach = 0                               # the largest spacing any stored item may ask for

    def _cells(self, box):
        for cx in range(int(box[0] // self.CELL), int(box[2] // self.CELL) + 1):
            for cy in range(int(box[1] // self.CELL), int(box[3] // self.CELL) + 1):
                yield cx, cy

    def add(self, shape, box, net, layer, track=False, gap=0):
        """layer None means every copper layer (vias, through-hole pads, holes). gap is a spacing this
        item asks of everything, whatever the clearance of the test."""
        item = (shape, box, net, layer, track, gap)
        self.reach = max(self.reach, gap)
        for cell in self._cells(box):
            self.grid[cell].append(item)

    def add_segment(self, a, b, width, net, layer):
        r = width / 2
        self.add(pcbnew.SHAPE_SEGMENT(V(*a), V(*b), int(width)),
                 (min(a[0], b[0]) - r, min(a[1], b[1]) - r, max(a[0], b[0]) + r, max(a[1], b[1]) + r), net, layer,
                 track=True)

    def add_circle(self, c, radius, net, layer=None):
        self.add(pcbnew.SHAPE_CIRCLE(V(*c), int(radius)),
                 (c[0] - radius, c[1] - radius, c[0] + radius, c[1] + radius), net, layer)

    def hit(self, shape, box, net, layer, clearance, track_gap=None, widest=0):
        """First item of another net closer than it may be, or None. track_gap(a, b), given when the
        shape is a track, is the spacing the rules ask between tracks of nets a and b (at most widest)."""
        far = max(clearance, self.reach, widest)
        box = (box[0] - far, box[1] - far, box[2] + far, box[3] + far)
        seen = set()
        for cell in self._cells(box):
            for item in self.grid.get(cell, ()):
                if id(item) in seen:
                    continue
                seen.add(id(item))
                other, obox, onet, olayer, otrack, ogap = item
                if onet == net and net != 0:
                    continue
                if layer is not None and olayer is not None and layer != olayer:
                    continue
                need = max(clearance, ogap, track_gap(net, onet) if track_gap and otrack else 0)
                if obox[0] > box[2] or obox[2] < box[0] or obox[1] > box[3] or obox[3] < box[1]:
                    continue
                if pcbnew.SHAPE.Collide(other, shape, int(need)):   # the subclasses hide this overload
                    return item
        return None


class Router:
    def __init__(self, args):
        self.args = args
        self.report = {'tool': 'tools/route_p4_freerouting.py', 'started': datetime.datetime.now().isoformat(
            timespec='seconds'), 'decisions': {}, 'prerouted': {}, 'freerouting': {'runs': []}, 'repairs': [],
            'notes': []}
        self.t0 = time.time()
        self.pass_no = 0                             # passes run so far; the numbering goes on across runs

    def note(self, text):
        print(text, flush=True)
        self.report['notes'].append(text)

    # ------------------------------------------------------------------ board
    def load(self):
        a = self.args
        self.work = Path(a.work) if a.work else (
            a.out.with_suffix('.fr-work') if a.keep else Path(tempfile.mkdtemp(prefix='route_p4_fr_')))
        self.work.mkdir(parents=True, exist_ok=True)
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
        # custom rules: a spacing a class's tracks keep from other tracks (the pairs' 0.36 mm)
        self.track_gap = {}                          # net code -> (spacing, codes of the nets excused)
        rules = a.board.with_suffix('.kicad_dru')
        class_gap = {}
        if rules.exists():
            for block in re.split(r'\n\(rule ', rules.read_text()):
                cls = re.search(r"A\.NetClass\s*==\s*'([^']+)'", block)
                gap = re.search(r'constraint\s+clearance\s+\(min\s+([\d.]+)\s*mm\)', block)
                if cls and gap and "B.Type == 'Zone'" not in block:
                    class_gap[cls.group(1)] = (float(gap.group(1)) * MM,
                                               re.findall(r"B\.NetName\s*!=\s*'([^']+)'", block))
        pairs, _ = self.special_nets()
        partner = {}
        for members in pairs.values():
            for n in members.values():
                partner[n] = [m for m in members.values() if m != n]
        for name, net in self.nets.items():
            for cls in classes_of(net) & set(class_gap):
                gap, excused = class_gap[cls]
                codes = {self.nets[n].GetNetCode() for n in excused + partner.get(name, []) if n in self.nets}
                self.track_gap[net.GetNetCode()] = (gap, codes)
        self.widest_gap = max((g for g, _ in self.track_gap.values()), default=0)
        # nets that have a pad on the back only, with no plated hole at the same spot, need B.Cu
        self.back_pad_nets = set()
        for name, pads in self.pads.items():
            holes = {(p.GetPosition().x, p.GetPosition().y) for p in pads if p.HasHole()}
            for p in pads:
                if not p.HasHole() and p.IsOnLayer(self.layer[BACK]) and not p.IsOnLayer(self.layer[FRONT]) \
                        and (p.GetPosition().x, p.GetPosition().y) not in holes and name not in self.plane:
                    self.back_pad_nets.add(name)
        self.report['input'] = str(a.board)
        self.report['output'] = str(a.out)
        self.report['board'] = {
            'origin_on_page_mm': [self.origin[0] / MM, self.origin[1] / MM],
            'size_mm': [box.GetWidth() / MM, box.GetHeight() / MM], 'copper_layers': self.layer_names,
            'nets': len(self.nets), 'pads_with_net': sum(len(p) for p in self.pads.values()),
            'footprints': len(list(b.GetFootprints())), 'planes': self.plane,
            'rule_areas': [{k: r[k] for k in ('name', 'layers', 'tracks', 'vias')} for r in self.rule_areas],
            'tracks_in_input': len(self.input_items),
            'track_spacing_from_custom_rules_mm': {c: [g / MM, x] for c, (g, x) in class_gap.items()},
            'nets_with_pads_on_the_back_only': sorted(self.back_pad_nets)}
        self.report['coordinates'] = ('board coordinates in mm: origin at the top-left corner of the outline, '
                                      'front view, x right, y down')
        self.index()

    def copy_board_files(self, src, dst, board=True):
        """Copy a board with what kicad-cli needs beside it: the project (net classes, severities), the
        custom rules, and a footprint library table that still finds the board's own library."""
        src, dst = Path(src), Path(dst)
        if board:
            shutil.copyfile(src, dst)
        for suffix in ('.kicad_pro', '.kicad_dru'):
            if src.with_suffix(suffix).exists() and src.with_suffix(suffix) != dst.with_suffix(suffix):
                shutil.copyfile(src.with_suffix(suffix), dst.with_suffix(suffix))
        table = self.args.board.parent / 'fp-lib-table'
        if table.exists() and not (dst.parent / 'fp-lib-table').exists():
            (dst.parent / 'fp-lib-table').write_text(
                table.read_text().replace('${KIPRJMOD}', str(self.args.board.parent)))

    def save(self, path):
        """Write the board as it stands. The zones are NOT filled here: pcbnew's filler ignores the edge
        and hole clearances on this board, so kicad-cli fills them (see drc)."""
        pcbnew.SaveBoard(str(path), self.board, True)    # True: leave the project file alone
        self.copy_board_files(self.path, path, board=False)

    @staticmethod
    def kicad_env():
        """Environment for kicad-cli: where KiCad has never been opened there is no global footprint
        library table, so point it at a scratch copy of the stock ones (as tools/build_p4_board.py does)."""
        env = dict(os.environ)
        home = Path(os.environ.get('KICAD_CONFIG_HOME') or Path.home() / '.config/kicad')
        if not list(home.glob('*/fp-lib-table')):
            scratch = Path(tempfile.gettempdir()) / 'gxb-kicad-config'
            (scratch / '10.0').mkdir(parents=True, exist_ok=True)
            for table in ('fp-lib-table', 'sym-lib-table'):
                template = Path('/usr/share/kicad/template') / table
                if template.exists() and not (scratch / '10.0' / table).exists():
                    shutil.copy(template, scratch / '10.0' / table)
            env['KICAD_CONFIG_HOME'] = str(scratch)
        return env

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
        self.fine = {}                               # reference -> its fine-pitch pads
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
                    fine = not through and min(bb.GetWidth(), bb.GetHeight()) <= FINE
                    self.solder.add(pad.GetEffectiveShape(layers[0]), box, 0, None,
                                    gap=(FINE_GAP if fine else VIA_GAP) - MARGIN)
                    if fine and layers == [front]:
                        self.fine.setdefault(fp.GetReference(), []).append(pad)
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

    def gap_between(self, a, b):
        """Spacing the custom rules ask between a track of net code a and one of net code b."""
        gap = 0
        for x, y in ((a, b), (b, a)):
            rule = self.track_gap.get(x)
            if rule and y not in rule[1]:
                gap = max(gap, rule[0])
        return gap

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
        if self.copper.hit(shape, box, net, self.layer[layer_name], clearance + MARGIN,
                           lambda p, q: self.gap_between(p, q) + MARGIN, self.widest_gap + MARGIN):
            return False
        return self.banned(shape, layer_name, False) is None

    def via_free(self, v, code, diameter, drill, clearance):
        """True if a via of net code `code` may sit at v."""
        r = diameter / 2
        shape = pcbnew.SHAPE_CIRCLE(V(*v), int(r))
        box = (v[0] - r, v[1] - r, v[0] + r, v[1] + r)
        if not self.inside(v, self.edge_clearance + r + MARGIN) or self.banned(shape, None, True):
            return False
        if self.copper.hit(shape, box, code, None, clearance + MARGIN):
            return False
        if self.solder.hit(shape, box, -1, None, 0):         # off every pad's solder, its own net's too
            return False
        return all(math.dist(other[0], v) >= other[1] + drill / 2 + self.hole_to_hole + MARGIN
                   for other in self.via_holes)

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
            if cls & set(CLASSES_DIFF):
                m = re.match(r'(.*?)(_P|_N|\+|-)$', name)
                if m:
                    pairs.setdefault(m.group(1), {})['P' if m.group(2) in ('_P', '+') else 'N'] = name
                else:
                    pairs.setdefault(name, {})['?'] = name
            elif cls & set(CLASSES_RF):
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
        self.laid = {n for base, st in rep['pairs'].items() if st['routed'] for n in pairs[base].values()} \
            | {n for n, st in rep['rf'].items() if st['routed']}

    def net_tracks(self, name):
        return [t for t in self.board.GetTracks() if t.GetNetname() == name]

    def route_pair(self, pname, nname):
        """Lay one differential pair on F.Cu: straight out of the pads, drawn together to the pair pitch,
        then one dogleg (ends facing) or one mitred corner (ends at right angles). Returns None, or the
        reason it was not done."""
        pp, nn = self.pads[pname], self.pads[nname]
        if len(pp) != 2 or len(nn) != 2:
            return 'each net of a pair must have exactly two pads'
        nc = self.netclass(pname)
        width = nc.GetDiffPairWidth() if nc.HasDiffPairWidth() else nc.GetTrackWidth()
        gap = nc.GetDiffPairGap() if nc.HasDiffPairGap() else nc.GetClearance()
        clearance = nc.GetClearance()
        pitch = width + gap
        pos = lambda pad: (pad.GetPosition().x, pad.GetPosition().y)
        dot = lambda a, b: a[0] * b[0] + a[1] * b[1]
        sub = lambda a, b: (a[0] - b[0], a[1] - b[1])
        along = lambda p, d, k: (p[0] + d[0] * k, p[1] + d[1] * k)
        left = lambda d: (-d[1], d[0])
        pa, pb = pp
        na = min(nn, key=lambda q: math.dist(pos(pa), pos(q)))
        nb = [q for q in nn if q is not na][0]
        mid = lambda a, b: ((pos(a)[0] + pos(b)[0]) / 2, (pos(a)[1] + pos(b)[1]) / 2)
        ma, mb = mid(pa, na), mid(pb, nb)

        def out_of(pad, here, there):
            """Direction a track leaves this pad in (along its long side, toward the other end), and
            the pad's half length that way."""
            bb = pad.GetBoundingBox()
            w, h = bb.GetWidth(), bb.GetHeight()
            d = sub(there, here)
            horizontal = w > 1.2 * h or (not h > 1.2 * w and abs(d[0]) >= abs(d[1]))
            return ((1 if d[0] > 0 else -1, 0), w / 2) if horizontal else ((0, 1 if d[1] > 0 else -1), h / 2)

        ua, ha = out_of(pa, ma, mb)
        ub, hb = out_of(pb, mb, ma)
        into = (-ub[0], -ub[1])                           # the direction of travel on arriving at end b
        if dot(ua, into) < 0:
            return 'the two ends point the same way'
        if abs(dot(sub(pos(pa), pos(na)), ua)) > 0.05 * MM or abs(dot(sub(pos(pb), pos(nb)), ub)) > 0.05 * MM:
            return 'the pads of one end are staggered'
        side = 1 if dot(sub(pos(pa), ma), left(ua)) > 0 else -1
        if (1 if dot(sub(pos(pb), mb), left(into)) > 0 else -1) != side:
            return 'the pair would have to cross itself'
        da = abs(dot(sub(pos(pa), pos(na)), left(ua)))
        db = abs(dot(sub(pos(pb), pos(nb)), left(ub)))
        fa = along(ma, ua, ha + LEAD + abs(da - pitch) / 2)       # where the pair is at its pitch
        fb = along(mb, ub, hb + LEAD + abs(db - pitch) / 2)
        delta = sub(fb, fa)
        centres = []
        if ua == into:                                    # facing: straight, or one dogleg
            du, dv = dot(delta, ua), dot(delta, left(ua))
            free = du - abs(dv)
            if free < 0.2 * MM:
                return 'the ends are too close, or too far apart sideways, for one dogleg'
            for frac in (0.5, 0.3, 0.7, 0.15, 0.85, 0.02, 0.98):
                p1 = along(fa, ua, free * frac)
                p2 = along(along(p1, ua, abs(dv)), left(ua), dv)
                centres.append([fa, p1, p2, fb])
        else:                                             # at right angles: one corner, cut at 45 degrees
            la, lb = dot(delta, ua), dot(delta, into)
            if la < 0.2 * MM or lb < 0.2 * MM:
                return 'the ends are not placed for one corner'
            for frac in (1.0, 0.85, 0.7, 0.55, 0.4, 0.25, 0.12):
                cut = min(la, lb) * frac
                p1 = along(fa, ua, la - cut)
                p2 = along(along(p1, ua, cut), into, cut)
                centres.append([fa, p1, p2, fb])

        def offset(line, off):
            normals = []
            for a, b in zip(line, line[1:]):
                length = math.dist(a, b)
                normals.append((-(b[1] - a[1]) / length, (b[0] - a[0]) / length))
            out = []
            for i, p in enumerate(line):
                n1, n2 = normals[max(i - 1, 0)], normals[min(i, len(normals) - 1)]
                k = off / (1 + dot(n1, n2))
                out.append((p[0] + (n1[0] + n2[0]) * k, p[1] + (n1[1] + n2[1]) * k))
            return out

        for centre in centres:
            centre = [p for i, p in enumerate(centre) if i == 0 or math.dist(p, centre[i - 1]) > 1000]
            lines = []
            for sgn, name, a, b in ((side, pname, pa, pb), (-side, nname, na, nb)):
                # the normal of a leg is to its left, so +pitch/2 is the left-hand track
                pts = [pos(a), along(pos(a), ua, ha + LEAD)] + offset(centre, sgn * pitch / 2) + \
                      [along(pos(b), ub, hb + LEAD), pos(b)]
                lines.append((name, pts))
            if all(self.segment_free(p, q, width, self.nets[name].GetNetCode(), FRONT, clearance)
                   for name, pts in lines for p, q in zip(pts, pts[1:]) if math.dist(p, q) > 1000):
                for name, pts in lines:
                    for p, q in zip(pts, pts[1:]):
                        self.add_track(p, q, width, self.nets[name], FRONT)
                return None
        return 'no clear path of that shape between the two ends'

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
    def comb(self, ref, pads):
        """Join the plane-net pads of a two-row fine-pitch part by a track between the rows with a via
        beyond each end. No via fits between or beside such pads, and the pads' outward side is needed
        by the signals. Returns what was done, for the report."""
        tall = sum(p.GetBoundingBox().GetHeight() > p.GetBoundingBox().GetWidth() for p in pads) * 2 > len(pads)
        ax, cx = (0, 1) if tall else (1, 0)          # ax: the axis the rows run along; cx: across them
        xy = lambda pad: (pad.GetPosition().x, pad.GetPosition().y)
        rows = collections.defaultdict(list)
        for pad in pads:
            rows[round(xy(pad)[cx] / 10000)].append(pad)
        if len(rows) != 2:
            return None
        k1, k2 = sorted(rows)
        middle = (k1 + k2) * 10000 / 2
        counts = collections.Counter(p.GetNetname() for p in pads if p.GetNetname() in self.plane)
        if not counts:
            return None
        name = counts.most_common(1)[0][0]
        net, nc = self.nets[name], self.netclass(name)
        code, clearance = net.GetNetCode(), nc.GetClearance()
        length = max((p.GetBoundingBox().GetHeight() if tall else p.GetBoundingBox().GetWidth()) for p in pads)
        room = abs(k2 - k1) * 10000 - length - 2 * (clearance + 2 * MARGIN)
        bus = min(nc.GetTrackWidth(), room)
        if bus < self.min_track:
            return None
        point = lambda t: (t, middle) if ax == 0 else (middle, t)
        joined_already = {(e.x, e.y) for t in self.board.GetTracks() if t.GetNetname() == name
                          and t.GetClass() != 'PCB_VIA' for e in (t.GetStart(), t.GetEnd())}
        stubs = {}
        for pad in pads:
            if pad.GetNetname() != name or xy(pad) in joined_already:
                continue                              # another net's pad, or one the input has joined
            bb = pad.GetBoundingBox()
            w = max(self.min_track, min(nc.GetTrackWidth(), bb.GetWidth(), bb.GetHeight()))
            if self.segment_free(xy(pad), point(xy(pad)[ax]), w, code, FRONT, clearance):
                stubs.setdefault(xy(pad)[ax], []).append((pad, w))
        if len(stubs) < 2:
            return None
        marks = set(stubs)
        # other pads of the same net that lie on the line (a connector's hold-downs): join them too
        for pad in pads[0].GetParentFootprint().Pads():
            if pad.GetNetname() == name and pad not in pads and abs(xy(pad)[cx] - middle) < 0.05 * MM \
                    and pad.IsOnLayer(self.layer[FRONT]):
                marks.add(xy(pad)[ax])
        marks = sorted(marks)
        # the longest run of marks that the bus can join
        runs, run = [], [marks[0]]
        for a, b in zip(marks, marks[1:]):
            if self.segment_free(point(a), point(b), bus, code, FRONT, clearance):
                run.append(b)
            else:
                runs.append(run)
                run = [b]
        runs.append(run)
        run = max(runs, key=len)
        if len(run) < 2:
            return None
        for a, b in zip(run, run[1:]):
            self.add_track(point(a), point(b), bus, net, FRONT)
        joined = 0
        for t in run:
            for pad, w in stubs.get(t, []):
                self.add_track(xy(pad), point(t), w, net, FRONT)
                joined += 1
        ends = 0
        dia, drill = nc.GetViaDiameter(), nc.GetViaDrill()
        for t, step in ((run[0], -1), (run[-1], 1)):
            for i in range(1, 16):
                v = point(t + step * i * 0.2 * MM)
                if self.via_free(v, code, dia, drill, clearance) \
                        and self.segment_free(point(t), v, bus, code, FRONT, clearance):
                    self.add_track(point(t), v, bus, net, FRONT)
                    self.add_via(v, net, dia, drill)
                    self.via_holes.append((v, drill / 2))
                    ends += 1
                    break
        return {'net': name, 'pads_joined': joined, 'vias': ends}

    def plane_vias(self):
        """Give each surface pad of a plane net a via beside it, or a track to one."""
        front = self.layer[FRONT]
        combs = {}
        for ref, pads in sorted(self.fine.items()):
            done = self.comb(ref, pads)
            if done:
                combs[ref] = done
                self.note(f'{ref}: {done["pads_joined"]} {done["net"]} pads joined by a track between the pad rows, '
                          f'{done["vias"]} vias beyond its ends')
        todo = []
        for name in self.plane:
            for pad in self.pads.get(name, []):
                if pad.HasHole() or not pad.IsOnLayer(front):
                    continue                              # a plated hole meets the plane itself
                bb = pad.GetBoundingBox()
                todo.append((min(bb.GetWidth(), bb.GetHeight()), pad.GetPosition().x, pad.GetPosition().y, name, pad))
        todo.sort(key=lambda e: e[:4])                    # the narrowest pads have the fewest places
        vias = collections.defaultdict(list)              # net name -> [[position, pads served]]
        attached = collections.defaultdict(set)
        for t in self.board.GetTracks():
            if t.GetNetname() not in self.plane:
                continue
            if t.GetClass() == 'PCB_VIA':
                vias[t.GetNetname()].append([(t.GetPosition().x, t.GetPosition().y), 1])
            else:
                attached[t.GetNetname()].update(((t.GetStart().x, t.GetStart().y), (t.GetEnd().x, t.GetEnd().y)))
        placed = shared = already = 0
        left = []
        dirs = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]
        for narrow, x, y, name, pad in todo:
            if (x, y) in attached[name]:
                already += 1                              # the input, or the step above, has a track here
                continue
            net = self.nets[name]
            code = net.GetNetCode()
            nc = self.netclass(name)
            dia, drill, clearance = nc.GetViaDiameter(), nc.GetViaDrill(), nc.GetClearance()
            bb = pad.GetBoundingBox()
            hw, hh = bb.GetWidth() / 2, bb.GetHeight() / 2
            stub = max(self.min_track, min(nc.GetTrackWidth(), 2 * min(hw, hh)))
            fpads = list(pad.GetParentFootprint().Pads())
            out = self.escape(pad, (sum(p.GetPosition().x for p in fpads) / len(fpads),
                                    sum(p.GetPosition().y for p in fpads) / len(fpads)))
            r = dia / 2
            away = FINE_GAP if narrow <= FINE else VIA_GAP
            # Freerouting joins a track to a pad or via only if the track ends exactly on its centre
            here = (x, y)

            def edge(v):                                  # length of the track outside the pad, roughly
                return math.dist(v, (min(max(v[0], x - hw), x + hw), min(max(v[1], y - hh), y + hh)))

            def stub_ok(v):
                return self.segment_free(here, v, stub, code, FRONT, clearance)

            def soft(v):                                  # blocks a neighbour's way out: allowed, not liked
                shape = pcbnew.SHAPE_CIRCLE(V(*v), int(r))
                seg = pcbnew.SHAPE_SEGMENT(V(*here), V(*v), int(stub))
                return bool(self.lanes.hit(shape, (v[0] - r, v[1] - r, v[0] + r, v[1] + r), code, front, clearance)
                            or self.lanes.hit(seg, (min(x, v[0]) - r, min(y, v[1]) - r, max(x, v[0]) + r,
                                                    max(y, v[1]) + r), code, front, clearance))

            best = None
            for entry in vias[name]:
                d = edge(entry[0])
                if d <= VIA_SHARE and entry[1] < 6 and stub_ok(entry[0]):
                    score = d - 0.3 * MM + (1.5 * MM if soft(entry[0]) else 0)
                    if best is None or score < best[0]:
                        best = (score, entry[0], entry)
            reach = 0.0
            while reach <= VIA_REACH and (best is None or best[0] > reach + r + away):
                for d in dirs:
                    k = (r + away + reach) / (math.hypot(*d) if d[0] and d[1] else 1)
                    v = (round((x + d[0] * (hw + k)) / 1000) * 1000 if d[0] else x,
                         round((y + d[1] * (hh + k)) / 1000) * 1000 if d[1] else y)
                    if not self.via_free(v, code, dia, drill, clearance) or not stub_ok(v):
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
        rep = {'pads': len(todo), 'pads_with_a_track_already': already, 'vias_placed': placed,
               'pads_sharing_a_via': shared, 'fine_pitch_parts': combs,
               'left_to_freerouting': [f'{p.GetParentFootprint().GetReference()}.{p.GetNumber()} [{p.GetNetname()}]'
                                       for p in left]}
        self.report['prerouted']['plane_vias'] = rep
        self.note(f'plane vias: {placed} placed for {len(todo)} pads ({shared} pads share one, {already} joined '
                  f'already); {len(left)} pads left to Freerouting')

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
        # no via between or beside fine-pitch pads (Freerouting would put its plane vias there)
        for ref, pads in sorted(self.fine.items()):
            boxes = [p.GetBoundingBox() for p in pads]
            x0, y0 = min(b.GetLeft() for b in boxes) - FINE_GAP, min(b.GetTop() for b in boxes) - FINE_GAP
            x1, y1 = max(b.GetRight() for b in boxes) + FINE_GAP, max(b.GetBottom() for b in boxes) + FINE_GAP
            pts = []
            for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)):
                pts += ['%.1f' % (x / 1000), '%.1f' % (-y / 1000)]
            keep += [['via_keepout', '""', ['polygon', name, '0'] + pts] for name in self.layer_names]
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
                if not self.args.keep_front_plane and layer == FRONT:
                    continue
                planes.append(f'{unq(x[1])} on {layer}')
            elif head in ('keepout', 'via_keepout', 'wire_keepout', 'place_keepout'):
                continue
            elif head == 'rule':
                for y in x:
                    if isinstance(y, list) and y[0] == 'clearance' and len(y) == 2:
                        y[1] = '%.1f' % (float(y[1]) + MARGIN / 1000)
                if self.args.pad_lead > 0:               # straight out of a pad this far before a bend
                    x.append(['clearance', '%.1f' % (self.args.pad_lead * 1000), ['type', 'smd_to_turn_gap']])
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
                # a class's spacing rule is given to Freerouting only once its nets are laid and fixed:
                # as a class clearance it would also apply at the nets' own pads
                spacing = self.track_gap.get(self.nets[name].GetNetCode(), (0,))[0] \
                    if name in self.nets and name in self.laid else 0
                key = (c[1], tuple(layers), bump.get(name, 0), spacing)
                groups.setdefault(key, (circuit, rule, []))[2].append(tok)
        network[:] = [x for x in network if not (isinstance(x, list) and x[0] == 'class')]
        used = collections.Counter()
        for (cname, layers, extra, spacing), (circuit, rule, nets) in groups.items():
            used[cname] += 1
            name = unq(cname) if used[cname] == 1 else f'{unq(cname)}__{used[cname]}'
            new_circuit = [y for y in circuit if not (isinstance(y, list) and y[0] == 'use_layer')]
            new_circuit.append(['use_layer'] + [q(l) for l in layers])
            new_rule = ['rule']
            for y in (rule or [])[1:]:
                if isinstance(y, list) and y[0] == 'clearance' and len(y) == 2:
                    y = ['clearance', '%.1f' % (max(float(y[1]) + extra / 1000, spacing / 1000) + MARGIN / 1000)]
                new_rule.append(y)
            network.append(['class', q(name)] + nets + [new_circuit, new_rule])
        welded = self.dsn_wiring(tree, q, unq)
        path.write_text(self.dsn_text(tree) + '\n')
        return {'planes_kept': planes, 'keepouts': len(keep), 'classes': len(groups),
                'track_widths_um': sorted(set(widths)), 'wiring': welded}

    def dsn_wiring(self, tree, q, unq):
        """Write the placement and the wiring again, exactly.

        Freerouting joins a track to a pad, a via or another track only where an END of the track lies
        exactly on the pad's or via's centre or on an end of the other track. KiCad's exporter prints
        six significant digits, so right of x = 100 mm on the page a coordinate loses its tenths of a
        micrometre and a track end misses a pad centre by up to 0.5 um; and it strings segments into
        long paths, whose inner corners are not ends. Either way Freerouting sees an open connection
        where KiCad sees none. So: positions are written to 0.1 um, every segment is its own wire, an
        end within 2 um of a pad or via centre of its net is put on it, an end elsewhere on a pad gets a
        link to the pad's centre (in the DSN only), and a segment is cut where another one of its net
        ends on it."""
        unit = lambda v: int(round(v / 100))                     # the DSN's resolution: 0.1 um
        text = lambda p: ['%.1f' % (p[0] / 10), '%.1f' % (-p[1] / 10)]
        fps = {fp.GetReference(): fp for fp in self.board.GetFootprints()}
        for comp in next(x for x in tree if isinstance(x, list) and x[0] == 'placement'):
            for place in comp if isinstance(comp, list) else []:
                if isinstance(place, list) and place[0] == 'place' and unq(place[1]) in fps:
                    at = fps[unq(place[1])].GetPosition()
                    place[2:4] = text((unit(at.x), unit(at.y)))
        wiring = next(x for x in tree if isinstance(x, list) and x[0] == 'wiring')
        stacks = {}                                              # (net, about where) -> KiCad's padstack name
        for x in wiring[1:]:
            if isinstance(x, list) and x[0] == 'via':
                net = next(unq(y[1]) for y in x if isinstance(y, list) and y[0] == 'net')
                stacks[(net, round(float(x[2]) / 5), round(float(x[3]) / 5))] = x[1]
        anchors = collections.defaultdict(list)
        for name, pads in self.pads.items():
            anchors[name] += [(unit(pad.GetPosition().x), unit(pad.GetPosition().y)) for pad in pads]
        vias, segs = [], []
        for t in self.board.GetTracks():
            kind = 'fix' if t.IsLocked() else 'route'
            if t.GetClass() == 'PCB_VIA':
                at = (unit(t.GetPosition().x), unit(t.GetPosition().y))
                anchors[t.GetNetname()].append(at)
                vias.append((t.GetNetname(), at, kind))
                continue
            pts = [t.GetStart(), t.GetMid(), t.GetEnd()] if t.GetClass() == 'PCB_ARC' else [t.GetStart(), t.GetEnd()]
            for a, b in zip(pts, pts[1:]):                       # an arc goes as its two chords
                segs.append([t.GetNetname(), self.board.GetLayerName(t.GetLayer()), t.GetWidth(),
                             (unit(a.x), unit(a.y)), (unit(b.x), unit(b.y)), kind])
        moved = cut = linked = 0
        boxes = collections.defaultdict(list)                    # net -> (pad box, centre, layers)
        for name, pads in self.pads.items():
            for pad in pads:
                bb = pad.GetBoundingBox()
                boxes[name].append((unit(bb.GetLeft()), unit(bb.GetTop()), unit(bb.GetRight()), unit(bb.GetBottom()),
                                    (unit(pad.GetPosition().x), unit(pad.GetPosition().y)),
                                    {n for n, l in self.layer.items() if pad.IsOnLayer(l)}))
        for seg in list(segs):
            for i in (3, 4):
                near = min(anchors[seg[0]], key=lambda c: math.dist(c, seg[i]), default=None)
                if near is not None and near != seg[i] and math.dist(near, seg[i]) <= 20:
                    seg[i] = near
                    moved += 1
                elif seg[i] not in anchors[seg[0]]:
                    # an end on a pad but off its centre (a hand-made fan-out): tell Freerouting it is joined,
                    # with a link that exists in the DSN only, or it would add one of its own
                    for x0, y0, x1, y1, centre, layers in boxes[seg[0]]:
                        if x0 <= seg[i][0] <= x1 and y0 <= seg[i][1] <= y1 and seg[1] in layers:
                            segs.append([seg[0], seg[1], seg[2], seg[i], centre, 'fix'])
                            linked += 1
                            break
        nets = collections.defaultdict(list)
        for seg in segs:
            nets[(seg[0], seg[1])].append(seg)
        for group in nets.values():
            ends = {seg[i] for seg in group for i in (3, 4)}
            for e in ends:
                for seg in list(group):
                    a, b = seg[3], seg[4]
                    if e in (a, b):
                        continue
                    length = math.dist(a, b)
                    if length == 0:
                        continue
                    along = ((e[0] - a[0]) * (b[0] - a[0]) + (e[1] - a[1]) * (b[1] - a[1])) / length
                    off = abs((e[0] - a[0]) * (b[1] - a[1]) - (e[1] - a[1]) * (b[0] - a[0])) / length
                    if 0 < along < length and off <= 10:         # e lies on this segment: cut it there
                        rest = list(seg)
                        seg[4], rest[3] = e, e
                        group.append(rest)
                        segs.append(rest)
                        cut += 1
        new = ['wiring']
        for net, layer, width, a, b, kind in segs:
            if a != b:
                new.append(['wire', ['path', q(layer), '%g' % (width / 1000)] + text(a) + text(b),
                            ['net', q(net)], ['type', kind]])
        for net, at, kind in vias:
            x, y = at[0] / 10, -at[1] / 10
            stack = next((stacks[k] for dx in (0, -1, 1) for dy in (0, -1, 1)
                          for k in [(net, round(x / 5) + dx, round(y / 5) + dy)] if k in stacks), None)
            if stack is None and stacks:
                stack = next(iter(stacks.values()))
            new.append(['via', stack] + text(at) + [['net', q(net)], ['type', kind]])
        wiring[:] = new
        return {'segments': len(new) - 1 - len(vias), 'vias': len(vias), 'ends_put_on_a_centre': moved,
                'ends_on_a_pad_linked_to_its_centre': linked, 'segments_cut_at_a_junction': cut}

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

    def freerouting(self, tag, dsn, ses, first, last, limit):
        """One Freerouting run of passes first..last. Returns its record; ses exists afterwards if it worked."""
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
            # -mp is the documented pass limit; 2.1.0 obeys only the internal first and last pass numbers
            '-mp', str(last - first + 1), f'--router.start_pass_no={first}', f'--router.stop_pass_no={last}',
            '-da', '--usage_and_diagnostic_data.disable_analytics=true', '--profile.allow_telemetry=false',
            '--profile.allow_contact=false', '--gui.enabled=false', '--api_server.enabled=false',
            '-l', 'en', '--router.max_threads=1', f'--router.scoring.via_costs={a.via_cost}',
            '--router.scoring.default_undesired_direction_trace_cost=1.3',
            f'--router.optimizer.enabled={"true" if a.optimize else "false"}', '-mt', '1']
        log = self.work / f'{tag}.log'
        rec = {'tag': tag, 'command': ' '.join(cmd), 'passes': [first, last], 'time_limit_s': limit,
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
            rec.update({'seconds': round(time.time() - start, 1), 'passes_run': len(done),
                        'timed_out': timed_out, 'exit_code': proc.returncode, 'log': str(log)})
            if not timed_out or attempt == 2 or not done:
                break
            # no result is written when the run is cut short: repeat with the passes that had finished
            last = max(done)
            cmd = [f'--router.stop_pass_no={last}' if c.startswith('--router.stop_pass_no=') else c for c in cmd]
            self.note(f'Freerouting passed the {limit} s limit after pass {last}; running up to that pass again')
            rec['repeated_up_to_pass'] = last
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
        rec['unrouted'] = rec['pass_scores'][-1]['unrouted'] if rec['pass_scores'] else None
        self.note(f'Freerouting {tag}: passes {first}-{first + rec["passes_run"] - 1} in {rec["seconds"]} s, '
                  + (f'{rec["unrouted"]} unrouted by its count' if rec['pass_scores'] else 'no pass completed')
                  + ('' if rec['session_written'] else '; NO session file'))
        return rec

    # ------------------------------------------------------------ check, repair
    def drc(self, path, tag):
        """Let kicad-cli refill the zones of the saved board, save it, and check it."""
        out = self.work / f'{tag}.drc.json'
        run = subprocess.run(['kicad-cli', 'pcb', 'drc', '--format', 'json', '--severity-all', '--units', 'mm',
                              '--refill-zones', '--save-board', '-o', str(out), str(path)],
                             capture_output=True, text=True, env=self.kicad_env())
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
        """Run Freerouting for up to `passes` passes, a few at a time. True if a result was imported."""
        ok = False
        done, best, stale, part = 0, None, 0, 0
        while done < passes:
            part += 1
            n = min(CHUNK, passes - done)
            dsn, ses = self.work / f'{tag}.{part}.dsn', self.work / f'{tag}.{part}.ses'
            # the input's tracks and the tool's own are fixed; Freerouting may move what it laid before
            for t in self.board.GetTracks():
                t.SetLocked(not self.is_auto(t))
            info = self.export_dsn(dsn, back_nets, bump)
            rec = self.freerouting(f'{tag}.{part}', dsn, ses, self.pass_no + 1, self.pass_no + n, self.args.timeout)
            rec['dsn'] = info
            if not rec['session_written']:
                break
            if not pcbnew.ImportSpecctraSES(self.board, str(ses)):
                self.note(f'KiCad could not import {ses}')
                break
            ok = True
            self.pass_no += n
            done += n
            if rec['unrouted'] == 0 or rec['passes_run'] < n:
                break                              # complete, or Freerouting saw nothing left to try
            stale = stale + 1 if best is not None and rec['unrouted'] >= best else 0
            best = rec['unrouted'] if best is None else min(best, rec['unrouted'])
            if stale >= 2:
                break                              # two parts without gain
        if ok:
            self.board.BuildConnectivity()
            removed = self.remove_dangling(self.work / f'{tag}.kicad_pcb', tag)
            self.report['freerouting']['runs'][-1]['dangling_removed'] = removed
        return ok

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
        self.report['decisions']['front_zone'] = (
            'kept in the DSN (--keep-front-plane)' if a.keep_front_plane else
            'the F.Cu zone is left out of the DSN: Freerouting would take every pad inside it as connected')
        self.report['decisions']['layers'] = {
            'signal and power classes': self.signal_layers, 'diff100 and rf50': [FRONT],
            'no tracks': list(NO_TRACK_LAYERS), BACK: 'closed; opened only for nets that cannot be completed '
                                                     'otherwise' if a.back == 'auto' else a.back}
        if own:
            self.plane_vias()
        self.save(self.work / 'prerouted.kicad_pcb')

        back_nets, bump = set(self.back_pad_nets), {}
        if a.back == 'open':
            back_nets = set(self.nets)
        ok = self.route_round('run1', a.passes, back_nets, bump)
        if not ok:
            self.note('Freerouting gave no result; the output holds only what the tool itself placed')
        final = self.work / 'check.kicad_pcb'
        for turn in range(2, a.rounds + 2):
            self.save(final)
            violations, unconnected = self.drc(final, f'check{turn - 1}')
            new = [v for v in violations if not baseline.get(self.signature(v))]
            items = self.tracks_by_uuid()
            wider = {}
            rip = set()
            for v in new:
                if v['type'] not in REROUTE or v['severity'] != 'error':
                    continue                       # warnings (a track on the back, by rule) are counted, not cured
                asked = re.search(r'clearance ([\d.]+) mm; actual', v['description'])
                for i in v['items']:
                    t = items.get(i.get('uuid'))
                    if t is not None and self.is_auto(t):
                        name = t.GetNetname()
                        rip.add(name)
                        # route it again with more room: a step, or what the broken rule asks for
                        more = bump.get(name, 0) + 0.04 * MM
                        if asked:
                            more = max(more, float(asked.group(1)) * MM - self.netclass(name).GetClearance())
                        wider[name] = max(wider.get(name, 0), more)
            open_nets = {self.net_of(i['description']) for u in unconnected for i in u['items']} - {None}
            if not ok or turn == a.rounds + 1 or not (rip or open_nets):
                break
            bump.update(wider)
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
            ok = self.route_round(f'run{turn}', max(a.passes // 2, 2 * CHUNK), back_nets, bump)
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
    ap.add_argument('--passes', type=int, default=42, help='autorouter passes allowed in the first run')
    ap.add_argument('--timeout', type=int, default=900,
                    help='wall-clock limit of one Freerouting process (seven passes), seconds')
    ap.add_argument('--rounds', type=int, default=3, help='repair runs allowed after the first run')
    ap.add_argument('--prerouted', type=Path, help='routed board to take the pairs and the RF net from')
    ap.add_argument('--prerouted-nets', default='', help='further nets or classes to copy from it, or "all"')
    ap.add_argument('--plane-vias', choices=('own', 'freerouting'), default='own',
                    help='who places the vias to the inner planes')
    ap.add_argument('--back', choices=('auto', 'closed', 'open'), default='auto',
                    help='B.Cu: closed, open to all, or opened only for nets that fail (default)')
    ap.add_argument('--via-cost', type=int, default=80, help="Freerouting's cost of a via (its default is 50)")
    ap.add_argument('--optimize', action='store_true', help="run Freerouting's optimizer after routing (slow)")
    ap.add_argument('--pad-lead', type=float, default=0.0, help='mm a track must run straight out of a pad '
                    'before it may bend (fab-rules.json asks 0.3 at the camera connector). Off by default: on '
                    'this board it left a third more connections unrouted')
    ap.add_argument('--keep-front-plane', action='store_true', help='leave the F.Cu zone in the DSN '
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
