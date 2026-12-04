"""Build the unrouted ESP32-P4 beta board from the circuit files, the placement and the mechanical scripts.

The board is generated, not drawn (hardware/beta/p4/README.md). This script reads the circuit files
(hardware/beta/p4/circuit/<block>.json) and hardware/beta/p4/placement.json and writes, with KiCad's own
pcbnew module so that the files are exactly what KiCad 10 writes:

  hardware/beta/p4/gxb.kicad_pcb   outline, openings, stack-up, zones, rule areas, every footprint with its
                                   nets, silkscreen and dimensions. No tracks: tools/route_p4.py adds them.
  hardware/beta/p4/gxb.kicad_pro   net classes and their nets, board constraints. Anything another tool has
                                   put in the project (the schematic's settings) is kept.
  hardware/beta/p4/gxb.kicad_dru   the few rules a net class or a rule area cannot express.
  hardware/beta/p4/fp-lib-table    only if it is missing: tells KiCad where the GXB library is.
  hardware/beta/p4/placement.json  seeded with the parts whose place the mechanical design fixes.

Nothing mechanical is typed in here. The outline, the dials, the switch, the LED and the FET row come from
build_control_cluster_preview.py, build_shutter_fit_preview.py, build_shutter_footprint.py and
build_dial_footprint.py; the module, the cell, the camera slot, the card socket, the antenna patch, the
cell pads, the programming pads, the housing-radius strip and the logo come from the third placement draft,
build_p4_placement_preview.py. Those scripts work in the BACK view (the user's side). The board file is the
FRONT view (the parts side): x_front = width - x_back, y unchanged, and a rotation is counter-clockwise
positive as KiCad shows it.

Seeding never touches an unlocked entry of placement.json (another tool adds the passives there). Locked entries
are the mechanically fixed parts and follow the mechanical scripts when those change; --keep-locked stops that. A part with no placement is parked in a row below the
board and listed, so the board can always be built.

Zones are filled, and the design rules checked, by kicad-cli (pcb drc --refill-zones --save-board): the
zone filler reached from Python does not know the board-edge and hole clearances.

Run:  python3 tools/build_p4_board.py                       build, check, print a summary
      python3 tools/build_p4_board.py --placement-problems  build, then print only the placement problems as JSON
      python3 tools/build_p4_board.py --pictures DIR        also export front.svg/png and back.svg/png to DIR
      python3 tools/build_p4_board.py --circuit DIR --gxb DIR --out DIR --placement FILE    other inputs/outputs
"""
import argparse
import datetime
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_contacts_footprint as contacts          # the contact row on the back: name, pads, centre
import build_control_cluster_preview as cluster      # board size, corner radius, dial positions, LED hole
import build_dial_footprint as dial                  # the dial's lands and label hole
import build_logo_footprint as logo                  # the logo's name, size and keep-out
import build_p4_placement_preview as draft           # third placement draft, back view
import build_shutter_fit_preview as shutter_fit      # switch position, LED position, FET row
import build_shutter_footprint as shutter            # the switch's lands

ROOT = Path(__file__).resolve().parents[1]
P4 = ROOT / 'hardware/beta/p4'
CIRCUIT = P4 / 'circuit'
GXB = ROOT / 'hardware/beta/GXB.pretty'
STANDARD = Path('/usr/share/kicad/footprints')
NAME = 'gxb'
REVISION = 'beta-p4 r1'

ORIGIN = (60.0, 50.0)                    # the board's top-left corner on the KiCad page, mm (README)
W, H, CORNER_R = cluster.BOARD_W, cluster.BOARD_H, cluster.CORNER_R
SLOT_CORNER_R = 0.8                      # the camera slot's inside corners: a 1.6 mm ("special") cutter at PCBWay. Chosen December 3 for MacroFab, since dropped; kept, as the board is routed with it (docs/prototype/NOTES.md, 2026-12-04)
CU_LAYERS = (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu)

# Chosen here, not by a mechanical script. Each is a judgement; change it in one place.
MODULE_UNDERSIDE_POUR = False            # no front pour under the module: its bottom face is undocumented
# Mask-covered front tracks ARE allowed under the module (lead's decision, December 2): tented vias were always
# allowed there, a via's land is the same copper under the same mask, and without short tracks from the pads' inner
# ends to vias the module's top and cell-side rows cannot be routed at all.
MODULE_UNDERSIDE_TRACKS = True
MODULE_UNDERSIDE_MARGIN = 0.25           # the front keep-out under the module starts this far inside the pads' inner ends
ANTENNA_TIP_CLEAR = {'TI_AN043_IFA_2G4': 2.0}   # the footprint's own note: keep 2 mm beyond the open tip clear as well
REF_SIZE, REF_LINE = 0.8, 0.12           # reference designators on the front silkscreen
PARK_GAP_BELOW = 14.0                    # unplaced parts wait this far below the board's bottom edge
SEED_COPPER_GAP = 0.15                   # two locked parts whose lands come closer than this are in conflict

# Fabrication rules: used when hardware/beta/p4/fab-rules.json is missing or lacks a figure. A typical 1.6 mm
# four-layer stack (0.2 mm prepreg, 1.065 mm core, 35 um outer and 17.5 um inner copper), and PCBWay's standard
# service with margin as the README states it.
DEFAULT_RULES = {
    'stackup': {
        'outer_copper': 0.035, 'inner_copper': 0.0175, 'prepreg': 0.2, 'core': 1.065, 'mask': 0.01,
        'prepreg_er': 4.4, 'core_er': 4.6, 'loss_tangent': 0.02, 'material': 'FR4',
        'mask_color': 'Black', 'silk_color': 'White', 'finish': 'ENIG',
    },
    'clearance_min': 0.127, 'track_min': 0.127,          # the floor, only where a part's pads force it
    'clearance': 0.15, 'signal_track': 0.2,              # what signals use
    'power_track': 0.4, 'power_clearance': 0.15,         # wider, not further apart: 0.35 mm pitch pads carry supplies too
    'via_diameter': 0.6, 'via_drill': 0.3, 'via_min_diameter': 0.5, 'drill_min': 0.3, 'annular_min': 0.13,
    'edge_clearance': 0.3, 'hole_clearance': 0.25, 'hole_to_hole': 0.25,
    'diff100_width': 0.2, 'diff100_gap': 0.15,           # about 100 ohm over 0.2 mm of prepreg; the fabricator trims it
    'diff100_to_others': 0.3,                            # other tracks keep this far from a CSI pair
    'rf50_width': 0.3, 'rf50_clearance': 0.2, 'rf50_to_pour': 0.4,    # antenna.json's own choice: 0.30 mm track, pour 0.40 mm away
    'zone_clearance': 0.2, 'zone_min_width': 0.2, 'thermal_gap': 0.25, 'thermal_spoke': 0.3,
    'skew_within_pair': 0.25, 'uncoupled_max': 3.0,
    'solder_mask_expansion': 0.0, 'silk_line': REF_LINE, 'silk_text_height_min': REF_SIZE,
}
# Circuit-file class to KiCad net class. Plain names: the board also goes to Freerouting through a DSN export.
NETCLASS_OF = {'signal': 'Default', 'power': 'Power', 'diff100': 'CSI', 'rf50': 'RF'}
CLASS_RANK = {'signal': 0, 'power': 1, 'diff100': 2, 'rf50': 3}

mm = pcbnew.FromMM
to_mm = pcbnew.ToMM


def log(*a):
    print(*a, file=sys.stderr)


# ---------------------------------------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------------------------------------

def fx(x_back, w=0.0):
    """Front-view x of a back-view x (of the left edge of something `w` wide)."""
    return W - x_back - w


def front_rect(r):
    """(x, y, w, h) in the back view to (x0, y0, x1, y1) in the front view."""
    x, y, w, h = r
    return fx(x, w), y, fx(x, w) + w, y + h


def turn(x, y, rot):
    """A footprint-local point after KiCad turns the footprint `rot` degrees counter-clockwise (y points down)."""
    a = math.radians(rot)
    c, s = math.cos(a), math.sin(a)
    return x * c + y * s, -x * s + y * c


def turn_box(box, rot):
    pts = [turn(x, y, rot) for x in (box[0], box[2]) for y in (box[1], box[3])]
    return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)


def move_box(box, dx, dy):
    return box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy


def grow(box, d):
    return box[0] - d, box[1] - d, box[2] + d, box[3] + d


def overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def gap(a, b):
    """Distance between two boxes; negative if they overlap."""
    dx, dy = max(b[0] - a[2], a[0] - b[2]), max(b[1] - a[3], a[1] - b[3])
    return max(dx, dy) if min(dx, dy) < 0 else math.hypot(dx, dy)


def on_board(x, y, margin=0.0):
    """Is a point inside the rounded outline, at least `margin` from it?"""
    if not (margin <= x <= W - margin and margin <= y <= H - margin):
        return False
    r = CORNER_R
    cx, cy = min(max(x, r), W - r), min(max(y, r), H - r)
    return (cx == x or cy == y) or math.hypot(x - cx, y - cy) <= r - margin


def r3(v):
    v = round(v, 3)
    return 0.0 if v == 0 else v


# ---------------------------------------------------------------------------------------------------------
# The mechanical design, converted once to the front view
# ---------------------------------------------------------------------------------------------------------

def mechanical():
    part = {p[0]: p[1:5] for p in draft.PARTS}
    kx, ky, kw, kh = draft.logo_box(logo.KEEPOUT)
    cell = (draft.CELL_X, draft.CELL_Y, draft.CELL_W, draft.CELL_H + draft.UNFOLD_ALLOWANCE)
    return dict(
        asa=(fx(cluster.ASA_X), cluster.DIAL_Y),
        exposure=(fx(cluster.EXPOSURE_X), cluster.DIAL_Y),
        switch=(fx(shutter_fit.SW_X), 0.0),
        led=(fx(shutter_fit.SW_X), shutter_fit.LED_Y),
        led_body=shutter_fit.LED_BODY,
        fet_slots=[(fx(x, w) + w / 2, y + h / 2, w, h) for x, y, w, h in shutter_fit.fets()],
        openings=[('ASA dial window', fx(cluster.ASA_X), cluster.DIAL_Y + cluster.WINDOW_R, cluster.WINDOW_D),
                  ('exposure dial window', fx(cluster.EXPOSURE_X), cluster.DIAL_Y + cluster.WINDOW_R, cluster.WINDOW_D),
                  ('LED hole', fx(shutter_fit.SW_X), shutter_fit.LED_Y, cluster.LED_HOLE_D)],
        slot=front_rect(draft.slot()),
        lens=(fx(draft.LENS[0]), draft.LENS[1]),
        module=(fx(draft.MOD_CENTRE[0]), draft.MOD_CENTRE[1]),
        module_pads={str(k): (fx(draft.pad_back(k)[0]), draft.pad_back(k)[1]) for k in range(1, 89)},
        rf_pad=(fx(draft.pad_back(draft.PADS['RF'][0])[0]), draft.pad_back(draft.PADS['RF'][0])[1]),
        camconn=front_rect(part['camconn']) if 'camconn' in part else None,       # a block the draft drops is simply not seeded
        sd=front_rect(part['sd']) if 'sd' in part else None,
        pogo=front_rect(part['pogo']) if 'pogo' in part else None,
        cell_plus=front_rect(part['bat+']) if 'bat+' in part else None,
        cell_minus=front_rect(part['bat-']) if 'bat-' in part else None,
        antenna=front_rect(draft.ANTENNA),
        cell=front_rect(cell),
        housing=(0.0, 0.0, draft.RIGHT_KEEPOUT, H),          # the back view's right edge is the front view's left edge
        logo=(fx(draft.LOGO_CENTRE[0]), draft.LOGO_CENTRE[1]),
        logo_keepout=front_rect((kx, ky, kw, kh)),
    )


# ---------------------------------------------------------------------------------------------------------
# Circuit files and footprints
# ---------------------------------------------------------------------------------------------------------

def load_circuit(folder):
    """All parts by reference, each net's class, and anything wrong with the files."""
    parts, nets, problems = {}, {}, []
    for path in sorted(Path(folder).glob('*.json')):
        try:
            data = json.loads(path.read_text())
        except ValueError as e:                                   # a file another tool is still writing
            problems.append(f'{path.name}: not valid JSON, skipped ({e})')
            continue
        for net in data.get('nets', []):
            name, cls = net.get('name'), net.get('class', 'signal')
            if cls not in NETCLASS_OF:
                problems.append(f'{path.name}: net {name}: unknown class {cls!r}, treated as signal')
                cls = 'signal'
            if name in nets and nets[name] != cls:
                problems.append(f'{path.name}: net {name} is {cls} here and {nets[name]} elsewhere; the stricter class is used')
                cls = max(cls, nets[name], key=CLASS_RANK.get)
            nets[name] = cls
        for part in data.get('parts', []):
            ref = part.get('ref')
            if not ref or ref in parts:
                problems.append(f'{path.name}: reference {ref!r} is missing or used twice; the second is skipped')
                continue
            parts[ref] = dict(part, block=data.get('block', path.stem))
    for part in parts.values():
        for pin in part.get('pins', []):
            if pin.get('net') and pin['net'] not in nets:
                problems.append(f'{part["ref"]}.{pin.get("pad")}: net {pin["net"]} is not declared in a "nets" list; treated as signal')
                nets[pin['net']] = 'signal'
    return parts, nets, problems


def block_texts(folder):
    """{block: its "open" and "assumptions" lines as one text}: where a block's author states a position in words."""
    out = {}
    for path in sorted(Path(folder).glob('*.json')):
        try:
            data = json.loads(path.read_text())
        except ValueError:
            continue
        out[data.get('block', path.stem)] = ' '.join(str(t) for key in ('open', 'assumptions') for t in data.get(key, []))
    return out


def stated_positions(text):
    """Positions a block file states in the form "Q501 (17.1, 13.1) rot 0" or "LED (22.4, 12.6) rot 180", front view."""
    found = {}
    for m in re.finditer(r'\b([A-Z]{1,3}\d{3}|LED|HOLD FET)\s*\(\s*([\d.]+)\s*,\s*([\d.]+)\s*\)\s*rot(?:ation)?\s*(\d+)', text):
        found.setdefault(m.group(1), (float(m.group(2)), float(m.group(3)), int(m.group(4))))
    return found


class Library:
    """Loads footprints the way tools/check_p4_circuit.py does, and measures them once."""

    def __init__(self, gxb):
        self.gxb = Path(gxb)
        self.shapes = {}

    def folder(self, lib):
        return self.gxb if lib == 'GXB' else STANDARD / f'{lib}.pretty'

    def load(self, spec):
        lib, _, name = spec.partition(':')
        if not (self.folder(lib) / f'{name}.kicad_mod').exists():
            return None
        fp = pcbnew.FootprintLoad(str(self.folder(lib)), name)
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        return fp

    def shape(self, spec):
        """The footprint's geometry in its own frame, millimetres: pads, holes, courtyard and body boxes."""
        if spec not in self.shapes:
            fp = self.load(spec)
            self.shapes[spec] = None if fp is None else measure(fp)
        return self.shapes[spec]


def box_of(item, ox=0.0, oy=0.0):
    b = item.GetBoundingBox()
    return to_mm(b.GetLeft()) - ox, to_mm(b.GetTop()) - oy, to_mm(b.GetRight()) - ox, to_mm(b.GetBottom()) - oy


def outline_box(shape):
    """A drawn shape's box without its line width."""
    return grow(box_of(shape), -to_mm(shape.GetWidth()) / 2)


def union(boxes):
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def measure(fp):
    """Geometry of a freshly loaded footprint (at the origin, not turned)."""
    pads = []
    for p in fp.Pads():
        npth = p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH
        pads.append(dict(name=p.GetNumber(), x=to_mm(p.GetPosition().x), y=to_mm(p.GetPosition().y), box=box_of(p),
                         npth=npth, drill=to_mm(p.GetDrillSizeX()),
                         copper=not npth and any(p.IsOnLayer(layer) for layer in CU_LAYERS)))
    fp.BuildCourtyardCaches()
    court = fp.GetCourtyard(pcbnew.F_CrtYd)
    court_box = None
    if court.OutlineCount():
        b = court.BBox()
        court_box = (to_mm(b.GetLeft()), to_mm(b.GetTop()), to_mm(b.GetRight()), to_mm(b.GetBottom()))
    fab, cuts, copper_art, rects = [], [], [], []
    for g in fp.GraphicalItems():
        if g.GetClass() != 'PCB_SHAPE':
            continue
        if g.GetLayer() == pcbnew.F_Fab:
            fab.append(outline_box(g))
            if g.GetShape() in (pcbnew.SHAPE_T_RECT, pcbnew.SHAPE_T_RECTANGLE):
                rects.append(outline_box(g))
        elif g.GetLayer() == pcbnew.Edge_Cuts:
            cuts.append(outline_box(g))
        elif g.GetLayer() in CU_LAYERS:
            copper_art.append(box_of(g))
    pad_box = union([p['box'] for p in pads if p['copper']])
    body = max(rects, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])) if rects else union(fab)      # the largest rectangle drawn on F.Fab
    return dict(pads=pads, court=court_box, fab=union(fab), body=body, cuts=cuts, pad_box=pad_box, descr=fp.GetLibDescription(),
                copper=union([pad_box] + copper_art), zones=len(list(fp.Zones())),
                extent=union([court_box, union(fab), pad_box] + copper_art))


def placed_boxes(shape, x, y, rot, what='copper'):
    """Boxes of a footprint's lands (or its holes) once placed, board coordinates."""
    out = []
    for p in shape['pads']:
        if (what == 'copper' and p['copper']) or (what == 'holes' and p['drill'] > 0):
            out.append((p['name'], move_box(turn_box(p['box'], rot), x, y)))
    return out


def solve_placement(shape, targets):
    """The quarter-turn and origin that put named pads on target points: (rot, x, y, worst error).

    `targets` is a list of (pad name, x, y) in board coordinates. Pads that share a name may land on any target
    of that name."""
    best = None
    name0, tx0, ty0 = targets[0]
    for rot in (0, 90, 180, 270):
        pts = [(p['name'],) + turn(p['x'], p['y'], rot) for p in shape['pads']]
        for cand in (q for q in pts if q[0] == name0):
            ox, oy = tx0 - cand[1], ty0 - cand[2]
            err = 0.0
            for name, tx, ty in targets:
                same = [math.hypot(q[1] + ox - tx, q[2] + oy - ty) for q in pts if q[0] == name]
                err = max(err, min(same) if same else 1e9)
            if best is None or err < best[3] - 1e-9:
                best = (rot, ox, oy, err)
    return best


# ---------------------------------------------------------------------------------------------------------
# Which part is which
# ---------------------------------------------------------------------------------------------------------

def pin_nets(part):
    return {str(pin.get('pad')): pin.get('net') for pin in part.get('pins', [])}


def fp_name(part):
    return part.get('footprint', '').partition(':')[2]


def words(part):
    return ' '.join(str(part.get(k, '')) for k in ('value', 'description', 'notes', 'mpn')).lower()


def find_roles(parts, lib):
    """Reference of each mechanically fixed part, found by footprint and net with the README's reference as a fallback."""
    roles, notes = {}, []

    def by(pred, fallback=None, what=''):
        hits = sorted(ref for ref, p in parts.items() if pred(p))
        if len(hits) == 1:
            return hits[0]
        if fallback in parts and (not hits or fallback in hits):
            notes.append(f'{what}: {len(hits)} candidates by footprint and net, so the README\'s reference {fallback} is used')
            return fallback
        if hits:
            notes.append(f'{what}: several candidates {hits}; the lowest reference is used')
            return hits[0]
        return None

    roles['switch'] = by(lambda p: fp_name(p) == shutter.NAME, 'SW101', 'shutter switch')
    dials = sorted(ref for ref, p in parts.items() if fp_name(p) == dial.NAME)
    for role, net, word, fallback in (('exposure', 'DIAL_EXP', 'exposure', 'RV501'), ('asa', 'DIAL_ASA', 'asa', 'RV502')):
        hit = [r for r in dials if net in pin_nets(parts[r]).values()] or [r for r in dials if word in words(parts[r])]
        if not hit and fallback in dials:
            notes.append(f'{role} dial: no dial carries net {net}; assumed to be {fallback}')
            hit = [fallback]
        roles[role] = hit[0] if hit else None
    if roles['exposure'] and roles['exposure'] == roles['asa']:
        roles['asa'] = None
    roles['led'] = by(lambda p: p['ref'].startswith('D') and p.get('block') == 'controls' and len(p.get('pins', [])) >= 4, 'D501', 'RGB LED')
    roles['module'] = by(lambda p: len(p.get('pins', [])) >= 80 or 'ESP32-P4' in fp_name(p), 'U201', 'module')
    roles['camconn'] = by(lambda p: p.get('block') == 'camera' and p['ref'].startswith('J') and len(p.get('pins', [])) >= 20, 'J301', 'camera connector')
    roles['sd'] = by(lambda p: p.get('block') == 'sd' and p['ref'].startswith('J'), 'J401', 'card socket')
    roles['pogo'] = by(lambda p: fp_name(p) == contacts.NAME, None, 'contact row')            # the programming and charging contacts, on the back
    roles['antenna'] = by(lambda p: p['ref'].startswith('AE') or re.search(r'(?i)antenna|_IFA_', fp_name(p)) is not None, None, 'antenna')
    roles['logo'] = by(lambda p: fp_name(p) == logo.NAME, None, 'logo')

    def cell_pad(net):
        def single(p):
            nets = [n for n in pin_nets(p).values() if n]
            return p['ref'].startswith('J') and p.get('block') == 'power' and nets == [net] and 'charge' not in words(p)
        return by(lambda p: single(p) and 'cell' in words(p), None, f'cell pad on {net}') or by(single, None, f'cell pad on {net}')
    roles['cell_plus'], roles['cell_minus'] = cell_pad('VCELL'), cell_pad('GND')

    # The low-side FETs of the row beside the LED: the three LED switches and the HOLD FET (hardware document, parts list).
    fets = []
    for ref in sorted(parts):
        p = parts[ref]
        nets = set(n for n in pin_nets(p).values() if n)
        if not ref.startswith('Q') or len(p.get('pins', [])) != 3:
            continue
        colour = next((c for c in 'RGB' if f'LED_{c}_GATE' in nets), None)
        if colour:
            fets.append((ref, 'LED ' + colour))
        elif 'HOLD' in nets:
            fets.append((ref, 'HOLD'))
    roles['fets'] = fets
    return roles, notes


# ---------------------------------------------------------------------------------------------------------
# Seeding placement.json
# ---------------------------------------------------------------------------------------------------------

def seed_placement(parts, lib, texts=None):
    """Placement of every part the mechanical design fixes: ({ref: entry}, derivations, problems, roles)."""
    M = mechanical()
    said = stated_positions((texts or {}).get('controls', ''))          # the controls block's own, checked, arrangement
    roles, notes = find_roles(parts, lib)
    seeds, why, problems = {}, [], list(notes)

    def shape_of(ref):
        return lib.shape(parts[ref]['footprint']) if ref and ref in parts else None

    def put(ref, x, y, rot, reason, side=None):
        seeds[ref] = dict(x=r3(x), y=r3(y), rot=int(rot) % 360 if float(rot).is_integer() else rot, locked=True)
        if side:
            seeds[ref]['side'] = side
        why.append(f'{ref}: ({r3(x)}, {r3(y)}) rot {int(rot) % 360}{" on the " + side if side else ""}. {reason}')

    def by_pads(role, label, targets, expect, tolerance, reason):
        """Place a part so its named pads land where a mechanical script puts them, and insist that they do."""
        ref = roles.get(role)
        shape = shape_of(ref)
        if shape is None:
            problems.append(f'{label}: {"no such part in the circuit files yet" if not ref else "footprint of " + ref + " not found"}; not seeded')
            return None
        rot, ox, oy, err = solve_placement(shape, targets)
        if err > tolerance or math.hypot(ox - expect[0], oy - expect[1]) > tolerance:
            problems.append(f'{label} {ref}: the footprint\'s pads do not land where the mechanical script puts them '
                            f'(best quarter-turn {rot}, worst pad {err:.3f} mm, origin off by {math.hypot(ox - expect[0], oy - expect[1]):.3f} mm); not seeded')
            return None
        put(ref, ox, oy, rot, reason + f' Checked pad by pad: {len(targets)} lands within {err:.3f} mm of the script\'s positions.')
        return ref

    # Dials. The dial script gives its lands in the knob-side view, which is the board's back view; so
    # board x = W - (x_back_of_knob + px), y = dial_y - py. The label hole is the footprint's own unplated hole.
    for role, label, (cx, cy) in (('asa', 'ASA dial', M['asa']), ('exposure', 'exposure dial', M['exposure'])):
        targets = [(name, cx - px, cy - py) for name, px, py, _, _ in dial.pads()]
        by_pads(role, label, targets, (cx, cy), 0.02,
                f'{label}: knob centre at back-view x {r3(W - cx)}, {cy} mm below the top edge (control cluster script); '
                'the footprint is already drawn mirrored for the parts side, so no turn is needed.')
    # Shutter switch: the footprint's origin goes on the board edge.
    sx, sy = M['switch']
    by_pads('switch', 'shutter switch', [(name, sx - px, sy - py) for name, px, py, _, _ in shutter.pads()], (sx, sy), 0.02,
            f'origin on the top edge at back-view x {r3(W - sx)} (shutter fit script); lever toward the edge, terminals away from it.')
    # Module: the draft's pad_back() for all 88 pads.
    ref = by_pads('module', 'module', [(k, x, y) for k, (x, y) in M['module_pads'].items()], M['module'], 0.05,
                  f'centre at back-view {draft.MOD_CENTRE}; the draft turns it a quarter turn counter-clockwise seen from the parts side, '
                  'which is KiCad +90 for a footprint drawn pad 1 top-left and numbered counter-clockwise.')
    if ref:
        check_module(lib.shape(parts[ref]['footprint']), seeds[ref], M)

    # LED: on the hole centre, long side along the edge as the fit drawing has its body.
    ref, shape = roles.get('led'), shape_of(roles.get('led'))
    if shape and 'LED' in said:
        x, y, rot = said['LED']
        put(ref, x, y, rot,
            f'controls.json states it ("LED ({x:g}, {y:g}) rot {rot}"), because this LED\'s footprint drills a {next((q["drill"] for q in shape["pads"] if q["npth"]), 0):g} mm '
            f'hole and at the control cluster script\'s centre ({r3(M["led"][0])}, {M["led"][1]}) that hole touches the switch\'s pad. '
            f'It is {math.hypot(x - M["led"][0], y - M["led"][1]):.2f} mm from the script\'s centre.')
    elif shape:
        body = shape['fab'] or shape['extent']
        wide = (body[2] - body[0]) >= (body[3] - body[1])
        rot = 0 if wide == (M['led_body'][0] >= M['led_body'][1]) else 90
        put(ref, M['led'][0], M['led'][1], rot,
            f'on the LED hole centre, back-view x {r3(W - M["led"][0])}, {M["led"][1]} mm below the top edge (control cluster script); '
            f'turned so its body lies {M["led_body"][0]} x {M["led_body"][1]} mm as the fit drawing has it.')
    else:
        problems.append('RGB LED: not in the circuit files yet or footprint not found; not seeded')

    # Cell pads, programming pads: centred on the draft's blocks.
    for role, label, key in (('cell_plus', 'cell + pad', 'cell_plus'), ('cell_minus', 'cell - pad', 'cell_minus')):
        ref, shape = roles.get(role), shape_of(roles.get(role))
        if not shape or M[key] is None or ref == roles.get('logo'):
            problems.append(f'{label}: ' + ('the placement draft has no block for it' if M[key] is None else
                                           'not in the circuit files (or not as a part of its own), or footprint not found') + '; not seeded')
            continue
        r = M[key]
        box = shape['pad_box'] if role != 'pogo' else (shape['court'] or shape['extent'])
        wide = (box[2] - box[0]) >= (box[3] - box[1]) - 1e-6
        rot = 0 if wide == ((r[2] - r[0]) >= (r[3] - r[1])) or abs((box[2] - box[0]) - (box[3] - box[1])) < 1e-6 else 90
        b = turn_box(box, rot)
        x, y = (r[0] + r[2]) / 2 - (b[0] + b[2]) / 2, (r[1] + r[3]) / 2 - (b[1] + b[3]) / 2
        put(ref, x, y, rot, f'centred on the placement draft\'s block (front x {r3(r[0])} to {r3(r[2])}, y {r3(r[1])} to {r3(r[3])}).')

    seed_antenna(parts, lib, roles, M, put, problems)
    seed_sd(parts, lib, roles, M, put, problems)
    seed_camera(parts, lib, roles, M, put, problems)

    # Logo: on the back. It is not a circuit part; the board script adds it as G1 unless a circuit file names it.
    logo_ref = roles.get('logo') or 'G1'
    put(logo_ref, M['logo'][0], M['logo'][1], 0,
        f'centre at back-view {tuple(round(v, 3) for v in draft.LOGO_CENTRE)} (placement draft); flipped left-to-right onto the back, '
        'not turned, so it reads from the back.', side='back')
    roles['logo'] = logo_ref

    # Contact row: on the back, behind the cell, where its own script puts it.
    if roles.get('pogo'):
        cx, cy = contacts.CENTRE_BACK
        put(roles['pogo'], fx(cx), cy, 0, f'centre at back-view {contacts.CENTRE_BACK} (tools/build_contacts_footprint.py); flipped left-to-right onto the back, '
            'not turned.', side='back')
    else:
        problems.append('contact row: not in the circuit files or footprint not found; not seeded')

    seed_fets(parts, lib, roles, M, seeds, put, problems, said)
    problems += seed_conflicts(parts, lib, seeds)
    return seeds, why, problems, roles


def check_module(shape, entry, M):
    """A few pads on each side of the module, against the draft's pad_back(): along the edge within 0.05 mm."""
    for k in (1, 2, 11, 22, 23, 33, 44, 45, 55, 66, 67, 77, 88):
        pad = next(p for p in shape['pads'] if p['name'] == str(k))
        px, py = turn(pad['x'], pad['y'], entry['rot'])
        px, py = px + entry['x'], py + entry['y']
        tx, ty = M['module_pads'][str(k)]
        assert abs(px - tx) < 0.05 and abs(py - ty) < 0.05, f'module pad {k} is at ({px:.2f}, {py:.2f}), the draft has it at ({tx:.2f}, {ty:.2f})'


def stated_direction(text, phrase):
    """A direction such as "(-y)" or "toward -y" stated after `phrase` in a description or a part's notes."""
    m = re.search(phrase + r'[^.;]{0,40}?([+-])\s*([xy])\b', text, re.I)
    if not m:
        return None
    sign = 1 if m.group(1) == '+' else -1
    return (sign, 0) if m.group(2) == 'x' else (0, sign)


def seed_sd(parts, lib, roles, M, put, problems):
    """Card socket: on the draft's block, its mouth flush with the board edge so the card goes in from outside."""
    ref = roles.get('sd')
    shape = lib.shape(parts[ref]['footprint']) if ref in parts else None
    if not shape or M['sd'] is None:
        problems.append('card socket: not in the circuit files yet, footprint not found, or no block in the placement draft; not seeded')
        return
    r = M['sd']                                               # front view: on the right edge
    body = shape['body'] or shape['court'] or shape['extent']
    # Which side the card enters: the footprint's description or the part's notes say so ("card entry toward -y").
    mouth = stated_direction(shape['descr'], 'card entry') or stated_direction(str(parts[ref].get('notes', '')), 'card entry')
    source = 'the footprint\'s description states the card-entry side'
    if mouth is None:
        sig = [q for q in shape['pads'] if q['copper'] and q['name'].isdigit() and int(q['name']) <= 8]
        if not sig:
            problems.append(f'card socket {ref}: nothing states the card-entry side and there are no numbered pads to guess from; not seeded')
            return
        sx, sy = sum(q['x'] for q in sig) / len(sig) - (body[0] + body[2]) / 2, sum(q['y'] for q in sig) / len(sig) - (body[1] + body[3]) / 2
        mouth = ((-1 if sx > 0 else 1), 0) if abs(sx) > abs(sy) else (0, (-1 if sy > 0 else 1))
        source = 'NOTHING STATES THE CARD-ENTRY SIDE: guessed to be opposite the signal pads; check it'
        problems.append(f'card socket {ref}: card-entry side guessed, not read; check the picture')
    rot = next(c for c in (0, 90, 180, 270) if all(abs(u - v) < 1e-6 for u, v in zip(turn(mouth[0], mouth[1], c), (1, 0))))
    b = turn_box(body, rot)
    x, y = W - b[2], (r[1] + r[3]) / 2 - (b[1] + b[3]) / 2
    depth, across = b[2] - b[0], b[3] - b[1]
    put(ref, x, y, rot,
        f'on the front view\'s right edge (the back view\'s left), body centred on y {r3((r[1] + r[3]) / 2)}, turned so the card-entry side '
        f'faces the edge ({source}) and the body\'s front is flush with it.')
    if abs(depth - (r[2] - r[0])) > 0.2 or abs(across - (r[3] - r[1])) > 0.2:
        problems.append(f'card socket {ref}: its body is {r3(depth)} mm deep from the edge and {r3(across)} mm along it; the placement draft drew '
                        f'{r3(r[2] - r[0])} x {r3(r[3] - r[1])} mm. It reaches front x {r3(W - depth)}, not {r3(r[0])}.')


def seed_camera(parts, lib, roles, M, put, problems):
    """Camera connector: on the draft's block, long side across the flex, the even row toward the lens."""
    ref = roles.get('camconn')
    shape = lib.shape(parts[ref]['footprint']) if ref in parts else None
    if not shape or M['camconn'] is None:
        problems.append('camera connector: not in the circuit files yet, footprint not found, or no block in the placement draft; not seeded')
        return
    r = M['camconn']
    body = shape['body'] or shape['pad_box']
    rot = 0 if (body[2] - body[0]) >= (body[3] - body[1]) else 90
    cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
    pads = {q['name']: q for q in shape['pads']}
    best = None
    for cand in (rot, rot + 180):
        b = turn_box(body, cand)
        x, y = cx - (b[0] + b[2]) / 2, cy - (b[1] + b[3]) / 2
        if '1' in pads and '2' in pads:
            x1, y1 = turn(pads['1']['x'], pads['1']['y'], cand)
            x2, y2 = turn(pads['2']['x'], pads['2']['y'], cand)
            toward_lens = (x2 - x1) * (M['lens'][0] - cx) + (y2 - y1) * (M['lens'][1] - cy)       # > 0: pad 2's row is the lens side
        else:
            toward_lens = 0
        if best is None or toward_lens > best[0]:
            best = (toward_lens, cand % 360, x, y)
    put(ref, best[2], best[3], best[1],
        f'centred on the draft\'s block (front x {r3(r[0])} to {r3(r[2])}, y {r3(r[1])} to {r3(r[3])}), long side across the flex; of the two '
        'half-turns, the one that puts the even row (pad 2) on the lens side, as camera.json requires (a half turn would put pin 1 on pin 30). '
        'To be confirmed with a module on a bare board before anything is soldered.')
    if best[0] <= 0:
        problems.append(f'camera connector {ref}: pads 1 and 2 do not tell which row faces the lens; the half-turn is a guess')


def seed_antenna(parts, lib, roles, M, put, problems):
    """Antenna: where its block file says its origin goes; checked against the draft's patch, feed toward the RF pad."""
    ref = roles.get('antenna')
    shape = lib.shape(parts[ref]['footprint']) if ref in parts else None
    if not shape:
        problems.append('antenna: not in the circuit files yet or footprint not found; not seeded')
        return
    a, derived = M['antenna'], None
    body = shape['body'] or shape['court'] or shape['extent']
    for rot in (0, 90, 180, 270):
        b = turn_box(body, rot)
        if abs((b[2] - b[0]) - (a[2] - a[0])) > 0.31 or abs((b[3] - b[1]) - (a[3] - a[1])) > 0.31:
            continue
        x, y = a[0] - b[0], a[1] - b[1]
        feed = next((q for q in shape['pads'] if q['name'] == '1'), shape['pads'][0])
        px, py = turn(feed['x'], feed['y'], rot)
        d = math.hypot(x + px - M['rf_pad'][0], y + py - M['rf_pad'][1])
        if derived is None or d < derived[0]:
            derived = (d, rot, x, y)
    stated = re.search(r'origin at front-view \(\s*([\d.]+)\s*,\s*([\d.]+)\s*\),\s*rotation\s*(-?\d+)', str(parts[ref].get('notes', '')))
    if stated:
        x, y, rot = float(stated.group(1)), float(stated.group(2)), int(stated.group(3))
        put(ref, x, y, rot, f'antenna.json states it: "{stated.group(0)}".'
            + (f' The draft\'s patch (front x {r3(a[0])} to {r3(a[2])}, y {r3(a[1])} to {r3(a[3])}) with the feed nearest the module\'s RF pad '
               f'gives ({r3(derived[2])}, {r3(derived[3])}) rot {derived[1]}: {"the same" if math.hypot(derived[2] - x, derived[3] - y) < 0.02 and derived[1] == rot % 360 else "DIFFERENT"}.'
               if derived else ' Its body does not match the draft\'s patch at any quarter-turn.'))
        if not derived or math.hypot(derived[2] - x, derived[3] - y) >= 0.02 or derived[1] != rot % 360:
            problems.append(f'antenna {ref}: antenna.json puts its origin at ({x}, {y}) rot {rot}; the placement draft\'s patch gives '
                            f'{"(" + str(r3(derived[2])) + ", " + str(r3(derived[3])) + ") rot " + str(derived[1]) if derived else "no fit"}. The block file is followed.')
    elif derived:
        put(ref, derived[2], derived[3], derived[1],
            f'its {r3(body[2] - body[0])} x {r3(body[3] - body[1])} mm patch laid on the draft\'s antenna patch (front x {r3(a[0])} to {r3(a[2])}, '
            f'y {r3(a[1])} to {r3(a[3])}); of the turns that fit, the one with the feed pad nearest the module\'s RF pad ({derived[0]:.2f} mm away). '
            'antenna.json states no position.')
    else:
        problems.append(f'antenna {ref}: no position in antenna.json and its body does not match the draft\'s patch; not seeded')


def seed_fets(parts, lib, roles, M, seeds, put, problems, said=None):
    """The FETs beside the LED: where the controls block states them, else the fit script's row, a slot being used
    only if a FET's lands there clear the LED's real land pattern."""
    led = roles.get('led')
    stated = [(ref, role) for ref, role in roles['fets'] if role.startswith('LED') and ref in (said or {})]
    if stated and len(stated) == sum(1 for _, role in roles['fets'] if role.startswith('LED')):
        for ref, role in stated:
            x, y, rot = said[ref]
            put(ref, x, y, rot, f'{role} FET: controls.json states it ("{ref} ({x:g}, {y:g}) rot {rot}"): two columns either side of the LED, '
                'because four in a row as tools/build_shutter_fit_preview.py fets() draws them do not clear the real lands.')
        for ref, role in roles['fets']:
            if not role.startswith('LED'):
                where = f' The controls block keeps {said["HOLD FET"][:2]} rot {said["HOLD FET"][2]} free for it.' if 'HOLD FET' in said else ''
                problems.append(f'{ref} ({role} FET) is not locked beside the LED: it belongs with the latch and is left for the placement tool.{where}')
        return
    if led not in seeds:
        if roles['fets']:
            problems.append('FET row: the LED is not placed, so the FETs beside it are not seeded')
        return
    led_shape = lib.shape(parts[led]['footprint'])
    led_copper = [b for _, b in placed_boxes(led_shape, seeds[led]['x'], seeds[led]['y'], seeds[led]['rot'])]
    led_pads = {p['name']: turn(p['x'], p['y'], seeds[led]['rot']) for p in led_shape['pads']}
    lx, ly = M['led']
    todo = list(roles['fets'])

    def side_of(ref):
        """+1 or -1 if the part's "near" pad is on that side of the LED, else 0."""
        near = str(parts[ref].get('near') or '')
        if near.partition('.')[0] == led and near.partition('.')[2] in led_pads:
            return 1 if led_pads[near.partition('.')[2]][0] > 0 else -1
        return 0

    for cx, cy, w, h in sorted(M['fet_slots'], key=lambda s: abs(s[0] - lx)):
        if not todo:
            break
        side = 1 if cx > lx else -1
        order = sorted(todo, key=lambda t: (0 if side_of(t[0]) == side else 1 if t[1].startswith('LED') and side_of(t[0]) == 0 else
                                            2 if t[1].startswith('LED') else 3, t[0]))
        ref, role = order[0]
        shape = lib.shape(parts[ref]['footprint'])
        if not shape:
            continue
        drain = next((str(pin.get('pad')) for pin in parts[ref]['pins'] if str(pin.get('name', '')).upper() in ('D', 'DRAIN')), '3')
        best = None
        outline = shape['fab'] or shape['pad_box']               # the part itself, lead tip to lead tip: the slot is drawn for that
        for rot in (0, 180, 90, 270):
            b = turn_box(outline, rot)
            if b[2] - b[0] > w + 0.1 or b[3] - b[1] > h + 0.1:
                continue
            pad = next((p for p in shape['pads'] if p['name'] == drain), shape['pads'][0])
            px, py = turn(pad['x'], pad['y'], rot)
            d = math.hypot(cx + px - lx, cy + py - ly)
            if best is None or d < best[0] - 1e-9:
                best = (d, rot)
        if best is None:
            problems.append(f'FET row: {ref} ({parts[ref]["footprint"]}) does not fit a {w} x {h} mm slot; not seeded')
            todo = [t for t in todo if t[0] != ref]
            continue
        mine = [b for _, b in placed_boxes(shape, cx, cy, best[1])]
        clear = min(gap(a, b) for a in mine for b in led_copper)
        if clear < SEED_COPPER_GAP:
            problems.append(f'FET row: the slot at front x {r3(cx)} (back-view x {r3(W - cx)}) is not used: a FET\'s lands there would be '
                            f'{clear:.2f} mm from the lands of {led} ({fp_name(parts[led])}). The fit drawing allowed the LED a '
                            f'{M["led_body"][0]} mm wide body; this LED\'s lands span {r3(max(b[2] for b in led_copper) - min(b[0] for b in led_copper))} mm.')
            continue
        put(ref, cx, cy, best[1],
            f'{role} FET in the row beside the LED, slot at back-view x {r3(W - cx)} (shutter fit script), standing on end; '
            f'turned so its drain pad faces the LED.')
        todo = [t for t in todo if t[0] != ref]
    for ref, role in todo:
        problems.append(f'FET row: {ref} ({role} FET) has no usable slot beside the LED and is left for the placement tool (not locked)')


def seed_conflicts(parts, lib, seeds):
    """Locked parts whose lands or holes touch each other: the mechanical sources disagree with the footprints."""
    out, placed = [], []
    for ref, e in seeds.items():
        spec = parts[ref]['footprint'] if ref in parts else f'GXB:{logo.NAME}'
        shape = lib.shape(spec)
        if shape and e.get('side') != 'back':
            placed.append((ref, placed_boxes(shape, e['x'], e['y'], e['rot']), placed_boxes(shape, e['x'], e['y'], e['rot'], 'holes')))
    for i, (ra, ca, ha) in enumerate(placed):
        for rb, cb, hb in placed[i + 1:]:
            for (na, a), (nb, b) in ((p, q) for p in ca for q in cb):
                if gap(a, b) < SEED_COPPER_GAP - 1e-6:
                    out.append(f'locked parts in conflict: {ra} pad {na} and {rb} pad {nb} are {gap(a, b):.2f} mm apart')
            for holes, copper, rh, rc in ((ha, cb, ra, rb), (hb, ca, rb, ra)):
                for (_, hbox), (nc, c) in ((p, q) for p in holes for q in copper):
                    cx, cy, r = (hbox[0] + hbox[2]) / 2, (hbox[1] + hbox[3]) / 2, (hbox[2] - hbox[0]) / 2
                    d = math.hypot(max(c[0] - cx, 0, cx - c[2]), max(c[1] - cy, 0, cy - c[3])) - r
                    if d < DEFAULT_RULES['hole_clearance'] - 1e-6:
                        out.append(f'locked parts in conflict: the {2 * r:g} mm hole of {rh} is {max(d, 0):.2f} mm from {rc} pad {nc} '
                                   f'(the board needs {DEFAULT_RULES["hole_clearance"]} mm)')
    return out


def update_placement(path, seeds, keep_locked=False):
    """Add the seeded parts to placement.json. An unlocked entry is never touched. A locked entry is a position the
    mechanical design fixes, so it follows the mechanical scripts when they change (--keep-locked leaves it)."""
    path = Path(path)
    current = json.loads(path.read_text()) if path.exists() else {}
    notes, changed = [], False
    for ref, entry in seeds.items():
        old = current.get(ref)
        if old is None:
            current[ref] = entry
            changed = True
        elif old != entry:
            same = all(abs(float(old.get(k, 0)) - float(entry[k])) < 1e-6 for k in ('x', 'y', 'rot')) and old.get('side') == entry.get('side')
            if not old.get('locked', False):
                if not same:
                    notes.append(f'{ref}: placement.json has an unlocked entry {old}; the mechanical design gives {entry}. Left as it is.')
            elif not same and not keep_locked:
                current[ref] = entry
                changed = True
                notes.append(f'{ref}: locked entry refreshed from the mechanical design (was {old})')
            elif not same:
                notes.append(f'{ref}: placement.json has {old}; the mechanical design now gives {entry}. Left as it is (--keep-locked).')
    if 'G1' in current and 'G1' not in seeds and current['G1'].get('locked') and current['G1'].get('side') == 'back':
        del current['G1']                               # the stand-in logo this script added before a circuit file named the logo
        changed = True
        notes.append('G1: removed; the logo is now a part in the circuit files')
    if changed or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [f'  {json.dumps(ref)}: {json.dumps(current[ref])}' for ref in current]
        tmp = path.with_suffix('.json.tmp')
        tmp.write_text('{\n' + ',\n'.join(lines) + '\n}\n')
        os.replace(tmp, path)
    return current, notes


# ---------------------------------------------------------------------------------------------------------
# Fabrication rules
# ---------------------------------------------------------------------------------------------------------

def find_number(data, *names):
    """First number stored under any of these key names, anywhere in a nested structure."""
    if isinstance(data, dict):
        for name in names:
            for key, value in data.items():
                if key.lower() == name and isinstance(value, (int, float)) and not isinstance(value, bool):
                    return float(value)
        for value in data.values():
            hit = find_number(value, *names)
            if hit is not None:
                return hit
    elif isinstance(data, list):
        for value in data:
            hit = find_number(value, *names)
            if hit is not None:
                return hit
    return None


def load_rules(path):
    """The design rules: defaults, overridden by whatever fab-rules.json states. Returns (rules, notes)."""
    rules = json.loads(json.dumps(DEFAULT_RULES))
    notes = []
    path = Path(path)
    if not path.exists():
        notes.append(f'{path.name} not found: the documented typical four-layer stack and the README\'s rules are used')
        return rules, notes
    try:
        data = json.loads(path.read_text())
    except ValueError as e:
        notes.append(f'{path.name} is not valid JSON ({e}): defaults used')
        return rules, notes
    notes.append(f'{path.name} read')
    apply_fab_rules(rules, data, notes)
    return rules, notes


def apply_fab_rules(rules, data, notes):
    """Take from fab-rules.json the figures this script knows how to use; say which were taken."""
    taken = []

    def take(key, section, *names, scale=1.0, into=None):
        src = data.get(section, data) if section else data
        value = find_number(src, *names)
        if value is not None:
            (into if into is not None else rules)[key] = value * scale
            taken.append(f'{key}={value * scale:g}')

    design = next((data[k] for k in ('design_rules', 'design', 'rules', 'board_rules') if isinstance(data.get(k), dict)), data)
    # The file's design_rules use this script's own names for most figures: take every one that matches.
    direct = set()
    for key, value in design.items():
        if key in DEFAULT_RULES and isinstance(value, (int, float)) and not isinstance(value, bool):
            rules[key] = float(value)
            direct.add(key)
            taken.append(f'{key}={value:g}')
    for cls, mine, theirs in (('diff100', 'diff100_to_others', 'to_other_tracks'), ('diff100', 'uncoupled_max', 'uncoupled_max'),
                              ('diff100', 'diff100_to_pour', 'to_pour')):
        value = design.get(cls, {}).get(theirs) if isinstance(design.get(cls), dict) else None
        if isinstance(value, (int, float)):
            rules[mine] = float(value)
            taken.append(f'{mine}={value:g}')
    if isinstance(design.get('kicad_dru'), str) and design['kicad_dru'].lstrip().startswith('(version 1)'):
        rules['kicad_dru'] = design['kicad_dru']
        taken.append('its kicad_dru rules')
    for key, names in (('clearance', ('clearance', 'clearance_mm', 'track_gap', 'gap', 'spacing')),
                       ('signal_track', ('signal_track', 'signal_width', 'track', 'track_width', 'track_mm')),
                       ('power_track', ('power_track', 'power_width', 'supply_track')),
                       ('via_diameter', ('via_diameter', 'via_pad', 'via_dia')), ('via_drill', ('via_drill',)),
                       ('edge_clearance', ('edge_clearance', 'copper_to_edge', 'copper_edge_clearance')),
                       ('hole_clearance', ('hole_clearance', 'hole_to_copper')), ('hole_to_hole', ('hole_to_hole',)),
                       ('annular_min', ('annular_min', 'min_annular_ring', 'annular_ring'))):
        value = None if key in direct else find_number(design, *names)
        if value is not None:
            rules[key] = value
            taken.append(f'{key}={value:g}')
    for cls, wkey, gkey in (('diff100', 'diff100_width', 'diff100_gap'), ('rf50', 'rf50_width', None)):
        block = find_block(data, cls)
        if block is not None:
            w = find_number(block, 'width', 'track_width', 'width_mm', 'track')
            g = find_number(block, 'gap', 'gap_mm', 'spacing', 'pair_gap')
            if w is not None:
                rules[wkey] = w
                taken.append(f'{wkey}={w:g}')
            if g is not None and gkey:
                rules[gkey] = g
                taken.append(f'{gkey}={g:g}')
            if cls == 'rf50':
                c = find_number(block, 'ground_gap', 'clearance', 'coplanar_gap', 'to_pour')
                if c is not None:
                    rules['rf50_to_pour'] = c
                    taken.append(f'rf50_to_pour={c:g}')
    stack = data.get('stackup')
    layers = stack.get('layers') if isinstance(stack, dict) else stack if isinstance(stack, list) else None
    if isinstance(layers, list) and layers:
        mask = next((l for l in layers if 'mask' in str(l.get('type', '')).lower()), None)
        if mask and isinstance(mask.get('thickness_mm', mask.get('thickness')), (int, float)):
            rules['stackup']['mask'] = mask.get('thickness_mm', mask.get('thickness'))
        rules['stackup_layers'] = layers
        taken.append(f'stackup of {len(layers)} layers')
    notes.append('taken from fab-rules.json: ' + (', '.join(taken) if taken else 'nothing recognised'))


def find_block(data, name):
    """The dict stored under a key that contains `name`, anywhere."""
    if isinstance(data, dict):
        for key, value in data.items():
            if name in key.lower() and isinstance(value, dict):
                return value
        for value in data.values():
            hit = find_block(value, name)
            if hit is not None:
                return hit
    elif isinstance(data, list):
        for value in data:
            if isinstance(value, dict) and name in str(value.get('name', value.get('class', ''))).lower():
                return value
            hit = find_block(value, name)
            if hit is not None:
                return hit
    return None


def stackup_text(rules):
    """The board file's (stackup ...) section. KiCad's Python module cannot edit the stack-up, so it is written
    into an empty board's text, which KiCad then loads and writes back in its own words."""
    s = rules['stackup']
    q = json.dumps
    rows = [f'(layer "F.SilkS" (type "Top Silk Screen") (color {q(s["silk_color"])}))',
            '(layer "F.Paste" (type "Top Solder Paste"))',
            f'(layer "F.Mask" (type "Top Solder Mask") (color {q(s["mask_color"])}) (thickness {s["mask"]}))']
    copper = ['F.Cu', 'In1.Cu', 'In2.Cu', 'B.Cu']
    custom = rules.get('stackup_layers')
    if custom:
        n = 0
        for layer in custom:
            kind = str(layer.get('type', '')).lower()
            t = layer.get('thickness', layer.get('thickness_mm'))
            if kind == 'copper' or str(layer.get('name', '')).endswith('.Cu'):
                rows.append(f'(layer {q(copper.pop(0))} (type "copper") (thickness {t}))')
            elif kind in ('prepreg', 'core'):
                n += 1
                er = layer.get('epsilon_r', layer.get('er', s['prepreg_er' if kind == 'prepreg' else 'core_er']))
                rows.append(f'(layer "dielectric {n}" (type {q(kind)}) (thickness {t}) (material {q(str(layer.get("material", s["material"])))}) '
                            f'(epsilon_r {er}) (loss_tangent {layer.get("loss_tangent", s["loss_tangent"])}))')
        assert not copper and n == 3, 'fab-rules.json stackup does not have four copper layers and three dielectrics'
    else:
        diel = (('prepreg', s['prepreg'], s['prepreg_er']), ('core', s['core'], s['core_er']), ('prepreg', s['prepreg'], s['prepreg_er']))
        for i, name in enumerate(copper):
            rows.append(f'(layer {q(name)} (type "copper") (thickness {s["outer_copper"] if i in (0, 3) else s["inner_copper"]}))')
            if i < 3:
                kind, t, er = diel[i]
                rows.append(f'(layer "dielectric {i + 1}" (type {q(kind)}) (thickness {t}) (material {q(s["material"])}) '
                            f'(epsilon_r {er}) (loss_tangent {s["loss_tangent"]}))')
    rows += [f'(layer "B.Mask" (type "Bottom Solder Mask") (color {q(s["mask_color"])}) (thickness {s["mask"]}))',
             '(layer "B.Paste" (type "Bottom Solder Paste"))',
             f'(layer "B.SilkS" (type "Bottom Silk Screen") (color {q(s["silk_color"])}))',
             f'(copper_finish {q(s["finish"])})', '(dielectric_constraints no)']      # no impedance control is ordered (fab-rules.json, order); the Gerber job file repeats this flag
    return '(stackup\n\t\t\t' + '\n\t\t\t'.join(rows) + '\n\t\t)\n\t\t'


# ---------------------------------------------------------------------------------------------------------
# Building the board
# ---------------------------------------------------------------------------------------------------------

def P(x, y):
    """Board coordinates (mm, front view) to a KiCad point on the page."""
    return pcbnew.VECTOR2I(mm(x + ORIGIN[0]), mm(y + ORIGIN[1]))


class Builder:
    def __init__(self, board, rules):
        self.b, self.rules = board, rules

    # drawing
    def line(self, a, b, layer=pcbnew.Edge_Cuts, width=0.05):
        s = pcbnew.PCB_SHAPE(self.b)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(P(*a))
        s.SetEnd(P(*b))
        s.SetLayer(layer)
        s.SetWidth(mm(width))
        self.b.Add(s)

    def arc(self, centre, r, a0, layer=pcbnew.Edge_Cuts, width=0.05):
        """A quarter circle from angle a0 to a0 + 90 degrees (0 = +x, 90 = +y, which is down)."""
        def pt(a):
            return P(centre[0] + r * math.cos(math.radians(a)), centre[1] + r * math.sin(math.radians(a)))
        s = pcbnew.PCB_SHAPE(self.b)
        s.SetShape(pcbnew.SHAPE_T_ARC)
        s.SetArcGeometry(pt(a0), pt(a0 + 45), pt(a0 + 90))
        s.SetLayer(layer)
        s.SetWidth(mm(width))
        self.b.Add(s)

    def rounded_rect(self, box, r, layer=pcbnew.Edge_Cuts, width=0.05):
        x0, y0, x1, y1 = box
        self.line((x0 + r, y0), (x1 - r, y0), layer, width)
        self.line((x1, y0 + r), (x1, y1 - r), layer, width)
        self.line((x1 - r, y1), (x0 + r, y1), layer, width)
        self.line((x0, y1 - r), (x0, y0 + r), layer, width)
        self.arc((x0 + r, y0 + r), r, 180, layer, width)
        self.arc((x1 - r, y0 + r), r, 270, layer, width)
        self.arc((x1 - r, y1 - r), r, 0, layer, width)
        self.arc((x0 + r, y1 - r), r, 90, layer, width)

    def circle(self, centre, d, layer=pcbnew.Edge_Cuts, width=0.05):
        s = pcbnew.PCB_SHAPE(self.b)
        s.SetShape(pcbnew.SHAPE_T_CIRCLE)
        s.SetCenter(P(*centre))
        s.SetEnd(P(centre[0] + d / 2, centre[1]))
        s.SetLayer(layer)
        s.SetWidth(mm(width))
        self.b.Add(s)

    def text(self, x, y, s, layer=pcbnew.Dwgs_User, size=1.0, line=0.15, angle=0, justify='centre'):
        t = pcbnew.PCB_TEXT(self.b)
        t.SetText(s)
        t.SetLayer(layer)
        t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
        t.SetTextThickness(mm(line))
        t.SetHorizJustify({'centre': pcbnew.GR_TEXT_H_ALIGN_CENTER, 'left': pcbnew.GR_TEXT_H_ALIGN_LEFT,
                           'right': pcbnew.GR_TEXT_H_ALIGN_RIGHT}[justify])
        t.SetPosition(P(x, y))
        t.SetTextAngleDegrees(angle)
        self.b.Add(t)
        return t

    def dimension(self, a, b, offset, layer=pcbnew.Dwgs_User):
        """An aligned dimension from a to b, its line `offset` mm to the side (positive is clockwise of a->b on screen)."""
        d = pcbnew.PCB_DIM_ALIGNED(self.b)
        d.SetLayer(layer)
        d.SetStart(P(*a))
        d.SetEnd(P(*b))
        d.SetHeight(mm(offset))
        d.SetUnitsMode(pcbnew.DIM_UNITS_MODE_MM)
        d.SetUnitsFormat(pcbnew.DIM_UNITS_FORMAT_NO_SUFFIX)
        d.SetPrecision(pcbnew.DIM_PRECISION_X_XX)
        d.SetSuppressZeroes(True)
        d.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
        d.SetTextThickness(mm(0.12))
        d.SetLineThickness(mm(0.1))
        d.SetArrowLength(mm(0.8))
        d.SetExtensionOffset(mm(0.3))
        self.b.Add(d)

    # zones
    def zone(self, name, box_or_points, layers, net=None, keepout=None, priority=0):
        z = pcbnew.ZONE(self.b)
        ls = pcbnew.LSET()
        for layer in layers:
            ls.AddLayer(layer)
        z.SetLayerSet(ls)
        z.SetZoneName(name)
        pts = box_or_points
        if len(pts) == 4 and not isinstance(pts[0], (tuple, list)):
            x0, y0, x1, y1 = pts
            pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        outline = z.Outline()
        outline.NewOutline()
        for x, y in pts:
            p = P(x, y)
            outline.Append(p.x, p.y)
        if keepout is not None:
            z.SetIsRuleArea(True)
            z.SetDoNotAllowZoneFills('pour' in keepout)
            z.SetDoNotAllowTracks('tracks' in keepout)
            z.SetDoNotAllowVias('vias' in keepout)
            z.SetDoNotAllowPads('pads' in keepout)
            z.SetDoNotAllowFootprints('footprints' in keepout)
        else:
            r = self.rules
            z.SetNet(net)
            z.SetAssignedPriority(priority)
            z.SetLocalClearance(mm(r['zone_clearance']))
            z.SetMinThickness(mm(r['zone_min_width']))
            z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)        # pads: reliefs an iron can heat; vias are always solid
            z.SetThermalReliefGap(mm(r['thermal_gap']))
            z.SetThermalReliefSpokeWidth(mm(r['thermal_spoke']))
            z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
            z.SetFillMode(pcbnew.ZONE_FILL_MODE_POLYGONS)
        z.SetBorderDisplayStyle(pcbnew.ZONE_BORDER_DISPLAY_STYLE_DIAGONAL_EDGE, mm(0.5), True)
        self.b.Add(z)
        return z


def empty_board(path, rules):
    """A four-layer board with the stack-up, loaded back from KiCad's own file."""
    b = pcbnew.NewBoard(str(path))
    b.SetCopperLayerCount(4)
    b.GetDesignSettings().SetBoardThickness(mm(1.6))
    pcbnew.SaveBoard(str(path), b)
    text = Path(path).read_text()
    assert '(setup\n\t\t' in text and '(stackup' not in text, 'KiCad no longer writes the setup section as expected'
    Path(path).write_text(text.replace('(setup\n\t\t', '(setup\n\t\t' + stackup_text(rules), 1))
    b = pcbnew.LoadBoard(str(path))
    assert b.GetDesignSettings().m_HasStackup, 'KiCad did not take the stack-up'
    return b


def settings(board, rules, nets):
    """Board constraints and net classes. They are stored in the project file when the board is saved."""
    ds = board.GetDesignSettings()
    ds.SetBoardThickness(mm(1.6))
    ds.SetAuxOrigin(P(0, 0))
    ds.SetGridOrigin(P(0, 0))
    ds.m_MinClearance = mm(rules['clearance_min'])
    ds.m_TrackMinWidth = mm(rules['track_min'])
    ds.m_ViasMinSize = mm(rules['via_min_diameter'])
    ds.m_MinThroughDrill = mm(rules['drill_min'])
    ds.m_ViasMinAnnularWidth = mm(rules['annular_min'])
    ds.m_CopperEdgeClearance = mm(rules['edge_clearance'])
    ds.m_HoleClearance = mm(rules['hole_clearance'])
    ds.m_HoleToHoleMin = mm(rules['hole_to_hole'])
    ds.m_MinResolvedSpokes = 1                   # a castellated pad between its neighbours and the bare patch under the module has room for one spoke
    ds.m_SolderMaskMinWidth = 0                  # must stay 0: a minimum web would reshape the logo's mask openings
    ds.m_SolderMaskExpansion = mm(rules['solder_mask_expansion'])    # pads only; a pad's own margin (J301, the logo) still wins
    ds.m_TentViasFront = True                    # ordinary covered vias (hardware document, question 5)
    ds.m_TentViasBack = True
    ns = ds.m_NetSettings
    classes = {
        'Default': dict(track=rules['signal_track'], clearance=rules['clearance'], desc='signals'),
        'Power': dict(track=rules['power_track'], clearance=rules['power_clearance'], desc='supplies and ground'),
        'CSI': dict(track=rules['diff100_width'], clearance=min(rules['clearance'], rules['diff100_gap']), desc='CSI pairs, 100 ohm differential',
                        dp_width=rules['diff100_width'], dp_gap=rules['diff100_gap']),
        'RF': dict(track=rules['rf50_width'], clearance=rules['rf50_clearance'], desc='antenna feed, 50 ohm'),
    }
    for name, c in classes.items():
        nc = ns.GetDefaultNetclass() if name == 'Default' else pcbnew.NETCLASS(name)
        nc.SetDescription(c['desc'])
        nc.SetClearance(mm(c['clearance']))
        nc.SetTrackWidth(mm(c['track']))
        nc.SetViaDiameter(mm(rules['via_diameter']))
        nc.SetViaDrill(mm(rules['via_drill']))
        nc.SetDiffPairWidth(mm(c.get('dp_width', c['track'])))
        nc.SetDiffPairGap(mm(c.get('dp_gap', max(c['clearance'], rules['clearance']))))
        nc.SetDiffPairViaGap(mm(max(c['clearance'], rules['clearance'])))
        if name != 'Default':
            ns.SetNetclass(name, nc)
    ns.ClearNetclassPatternAssignments()
    for net in sorted(nets):
        if NETCLASS_OF[nets[net]] != 'Default':
            ns.SetNetclassPatternAssignment(net, NETCLASS_OF[nets[net]])
    return classes


def schematic_nets(sch, tmp):
    """{(reference, pad): net name} from the schematic, by kicad-cli's netlist export; {} if there is no schematic.

    The board needs it for one thing the circuit files do not hold: the names KiCad gives the nets of unconnected
    pins ("unconnected-(U102-MR-Pad4)"). A pad without that name counts against schematic parity."""
    sch = Path(sch)
    if not sch.exists():
        return {}
    prl = sch.with_suffix('.kicad_prl')
    had_prl = prl.exists()
    out = Path(tmp) / 'schematic.net'
    r = run(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadsexpr', '-o', out, sch])
    if not had_prl and prl.exists():
        prl.unlink()
    if r.returncode != 0 or not out.exists():
        return {}
    text = out.read_text()
    text = text[text.find('(nets'):]
    found = {}
    heads = list(re.finditer(r'\(net\s*\(code "[^"]*"\)\s*\(name "((?:[^"\\]|\\.)*)"\)', text))
    for i, m in enumerate(heads):
        body = text[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        for node in re.finditer(r'\(node\s*\(ref "([^"]+)"\)\s*\(pin "([^"]+)"\)', body):
            found[(node.group(1), node.group(2))] = m.group(1).replace('\\"', '"')
    return found


def build_board(parts, nets, placement, rules, lib, roles, tmp_pcb, date, sch_nets=None):
    """Everything except the zone fill. Returns (board, report)."""
    sch_nets = sch_nets or {}
    try:
        from build_p4_schematic import symbol_path           # the schematic tool's own rule for sheet and symbol ids
    except Exception:
        symbol_path = None
    M = mechanical()
    report = dict(unplaced=[], missing_footprints=[], notes=[], openings=[], hidden_refs=[], placed=0, locked=0, pad_problems=[], sch_differs=[], no_paste=0, no_paste_refs=[])
    board = empty_board(tmp_pcb, rules)
    B = Builder(board, rules)
    settings(board, rules, nets)
    tb = board.GetTitleBlock()
    tb.SetTitle('Global X camera, ESP32-P4 beta board')
    tb.SetRevision(REVISION)
    tb.SetDate(date)
    tb.SetCompany('Global X')
    tb.SetComment(0, 'Generated by tools/build_p4_board.py from hardware/beta/p4/circuit and placement.json; do not edit by hand.')
    tb.SetComment(1, 'Front view = parts side. Four layers, 1.6 mm, matte black mask both sides, ENIG. No silkscreen on the back.')

    # Outline and openings.
    B.rounded_rect((0, 0, W, H), CORNER_R)
    B.rounded_rect(M['slot'], SLOT_CORNER_R)
    report['openings'].append(f'camera slot cut on Edge.Cuts: front x {r3(M["slot"][0])} to {r3(M["slot"][2])}, y {r3(M["slot"][1])} to {r3(M["slot"][3])}, corners R{SLOT_CORNER_R}')

    # Nets.
    net_items = {}
    for name in sorted(nets):
        net_items[name] = pcbnew.NETINFO_ITEM(board, name)
        board.Add(net_items[name])

    # Footprints.
    placed, parked = {}, []
    todo = dict(parts)
    logo_ref = roles.get('logo') or 'G1'
    if logo_ref not in todo:
        todo[logo_ref] = dict(ref=logo_ref, value='Global X logo', footprint=f'GXB:{logo.NAME}', fit=True, pins=[],
                              description='Logo: openings in the back solder mask over the ground pour', block='mechanical')
    for ref in sorted(todo, key=ref_key):
        part = todo[ref]
        fp = lib.load(part.get('footprint', ''))
        if fp is None:
            report['missing_footprints'].append(f'{ref}: {part.get("footprint")}')
            continue
        fp.SetReference(ref)
        fp.SetValue(str(part.get('value', '')))
        # The same fields the schematic's symbols carry (schematic parity compares them): the source goes in Datasheet.
        # Description, MPN and Manufacturer are always there, empty or not, and the text is cleaned the way the schematic
        # tool cleans it (one line, no "${").
        for field, key in (('Description', 'description'), ('MPN', 'mpn'), ('Manufacturer', 'manufacturer'), ('Datasheet', 'source'), ('Notes', 'notes')):
            if part.get(key) or field in ('Description', 'MPN', 'Manufacturer'):
                fp.SetField(field, field_text(part.get(key)))
        for f in fp.GetFields():
            if f.GetName() in ('Description', 'MPN', 'Manufacturer', 'Datasheet', 'Notes'):
                f.SetVisible(False)
                f.SetLayer(pcbnew.F_Fab)
        if symbol_path and part.get('block') != 'mechanical':
            try:
                fp.SetPath(pcbnew.KIID_PATH(symbol_path(part['block'], ref)))       # ties the footprint to its schematic symbol
            except Exception as e:
                if not report['notes'] or 'symbol path' not in report['notes'][-1]:
                    report['notes'].append(f'symbol path not set ({e}); parity still matches footprints by reference')
        if part.get('block') != 'mechanical':
            # Every part of the circuit files is in KiCad's parts list, as its schematic symbol is, whatever the library
            # footprint says (KiCad's test-pad footprints exclude themselves, but J101 is the cell that has to be bought).
            fp.SetExcludedFromBOM(False)
        if part.get('fit', True) is False:
            # Unfitted: do not populate, and out of the position file. It stays in KiCad's own parts list, marked DNP,
            # as the schematic has it (the parts list of tools/build_p4_fab.py puts unfitted footprints in their own section).
            fp.SetDNP(True)
            fp.SetExcludedFromPosFiles(True)
            # No solder paste on a footprint that gets no part. KiCad's plots have no "skip DNP" for paste, so the
            # footprint gets its own paste margin of minus half the pad each side, which leaves no opening. (Taking the
            # paste layer off the pads works too, but KiCad then reports the footprint as differing from its library.)
            stripped = sum(1 for pad in fp.Pads() if pad.GetLayerSet().Contains(pcbnew.F_Paste))
            if stripped:
                fp.SetLocalSolderPasteMarginRatio(-0.5)
                report['no_paste'] += stripped
                report['no_paste_refs'].append(ref)
        pins = pin_nets(part)
        seen = set()
        if part.get('block') == 'mechanical' and any(p.GetNumber() for p in fp.Pads()):
            report['pad_problems'].append(f'{ref}: the logo footprint has contact pads {sorted({p.GetNumber() for p in fp.Pads() if p.GetNumber()})} '
                                          'but no circuit file describes the logo, so they have no nets')
            pins = {p.GetNumber(): None for p in fp.Pads()}
        for pad in fp.Pads():
            name = pad.GetNumber()
            if name == '':
                continue
            seen.add(name)
            if name not in pins:
                msg = f'{ref}: footprint pad {name} is not in the pin list'
                if msg not in report['pad_problems']:
                    report['pad_problems'].append(msg)
            elif pins[name]:
                pad.SetNet(net_items[pins[name]])
                if sch_nets and sch_nets.get((ref, name), pins[name]) != pins[name]:
                    report['sch_differs'].append(f'{ref}.{name}: circuit file {pins[name]}, schematic {sch_nets[(ref, name)]}')
            elif sch_nets.get((ref, name), '').startswith('unconnected-'):
                nc = sch_nets[(ref, name)]                 # the schematic's name for this unconnected pin's net
                if nc not in net_items:
                    net_items[nc] = pcbnew.NETINFO_ITEM(board, nc)
                    board.Add(net_items[nc])
                pad.SetNet(net_items[nc])
            elif sch_nets and (ref, name) in sch_nets:
                report['sch_differs'].append(f'{ref}.{name}: no net in the circuit file, schematic {sch_nets[(ref, name)]}')
        for name in sorted(set(pins) - seen):
            report['pad_problems'].append(f'{ref}: the pin list names pad {name}, which the footprint does not have')
        entry = placement.get(ref)
        board.Add(fp)                                   # a footprint must be on the board before it can be flipped
        if entry is None:
            parked.append(fp)
            continue
        pos = P(float(entry['x']), float(entry['y']))
        rot = float(entry.get('rot', 0))
        fp.SetPosition(pos)
        if entry.get('side') == 'back':
            # KiCad flips a footprint top-to-bottom and, for a left-to-right flip, turns it half a turn as well: after
            # this call its orientation reads 180, and that is the footprint not turned. Setting the orientation to 0
            # here would stand it on its head. "rot" for a part on the back is a further turn, seen from the front.
            fp.Flip(pos, pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
            if rot:
                fp.Rotate(pos, pcbnew.EDA_ANGLE(rot, pcbnew.DEGREES_T))
        else:
            fp.SetOrientationDegrees(rot)
        fp.SetLocked(bool(entry.get('locked', False)))
        placed[ref] = fp
        report['placed'] += 1
        report['locked'] += bool(entry.get('locked', False))
    for ref in sorted(set(placement) - set(todo)):
        report['notes'].append(f'placement.json has {ref}, which no circuit file describes; ignored')

    # Parts with no placement wait in rows below the board.
    x, y, row_h = 0.0, H + PARK_GAP_BELOW, 0.0
    for fp in parked:
        shape = lib.shape(fp.GetFPIDAsString())
        box = (shape['court'] or shape['extent'] or (-1, -1, 1, 1)) if shape else (-1, -1, 1, 1)
        w, h = box[2] - box[0] + 1.0, box[3] - box[1] + 2.4
        if x + w > W + 30 and x > 0:
            x, y, row_h = 0.0, y + row_h, 0.0
        fp.SetPosition(P(x - box[0] + 0.5, y - box[1] + 1.9))
        x, row_h = x + w, max(row_h, h)
        report['unplaced'].append(fp.GetReference())
    if parked:
        B.text(0, H + PARK_GAP_BELOW - 2.5, f'{len(parked)} parts with no entry in placement.json wait here', pcbnew.Cmts_User, 1.5, 0.2, justify='left')

    # Openings the mechanical scripts define, unless a footprint already makes the hole.
    holes = []
    for ref, fp in placed.items():
        for pad in fp.Pads():
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH or pad.GetDrillSizeX() > 0:
                holes.append((ref, to_mm(pad.GetPosition().x) - ORIGIN[0], to_mm(pad.GetPosition().y) - ORIGIN[1], to_mm(pad.GetDrillSizeX())))
    for name, x, y, d in M['openings']:
        owner = next((h for h in holes if math.hypot(h[1] - x, h[2] - y) < max(d, h[3]) / 2), None)
        if owner:
            differs = '' if abs(owner[3] - d) < 0.01 else f'; NOTE: the footprint drills {owner[3]:g} mm, the mechanical script says {d:g} mm'
            report['openings'].append(f'{name} at ({r3(x)}, {r3(y)}): made by the unplated hole in {owner[0]}\'s footprint, not cut again{differs}')
        else:
            B.circle((x, y), d)
            report['openings'].append(f'{name} at ({r3(x)}, {r3(y)}): {d:g} mm circle cut on Edge.Cuts (no placed footprint makes this hole)')

    # Copper zones, one per layer (README, Layers).
    full = (0, 0, W, H)
    gnd, v33 = net_items.get('GND'), net_items.get('3V3')
    if gnd is None or v33 is None:
        report['notes'].append('GND or 3V3 is not in the circuit files yet: the zones for the missing net are left out')
    if gnd is not None:
        B.zone('GND front fill', full, [pcbnew.F_Cu], gnd)
        B.zone('GND plane', full, [pcbnew.In1_Cu], gnd)
        B.zone('GND back pour', full, [pcbnew.B_Cu], gnd)
    if v33 is not None:
        B.zone('3V3 pour', full, [pcbnew.In2_Cu], v33)

    # Rule areas, plainly named (DRC reports and the DSN export carry the names): antenna and antenna_tip (no pour,
    # track or via on any layer), logo (no via on any layer), logo_back (no track on B.Cu), housing and cell (no
    # parts), module (no front copper under the module).
    a = M['antenna']
    B.zone('antenna', (a[0], a[1], a[2], H), CU_LAYERS, keepout=('pour', 'tracks', 'vias'))
    ant, tip_box = placed.get(roles.get('antenna')), None
    if ant is not None:
        tip = ANTENNA_TIP_CLEAR.get(ant.GetFPIDAsString().partition(':')[2])
        if tip:
            feed = next((p for p in ant.Pads() if p.GetNumber() == '1'), None)
            fxp = to_mm(feed.GetPosition().x) - ORIGIN[0] if feed else a[0]
            box = tip_box = (a[2], a[1], a[2] + tip, H) if abs(fxp - a[0]) < abs(fxp - a[2]) else (a[0] - tip, a[1], a[0], H)
            B.zone('antenna_tip', box, CU_LAYERS, keepout=('pour', 'tracks', 'vias'))
            report['notes'].append(f'antenna: {tip:g} mm beyond the open tip kept free of copper as well (the footprint\'s note), front x {r3(box[0])} to {r3(box[2])}')
    k = M['logo_keepout']
    lg = placed.get(logo_ref)
    if lg is not None:                              # the footprint draws its keep-out as its courtyard; take whichever reaches further
        lg.BuildCourtyardCaches()
        court = lg.GetCourtyard(pcbnew.B_CrtYd if lg.IsFlipped() else pcbnew.F_CrtYd)
        if court.OutlineCount():
            cb = court.BBox()
            cbox = (to_mm(cb.GetLeft()) - ORIGIN[0], to_mm(cb.GetTop()) - ORIGIN[1], to_mm(cb.GetRight()) - ORIGIN[0], to_mm(cb.GetBottom()) - ORIGIN[1])
            if max(abs(u - v) for u, v in zip(cbox, k)) > 0.02:
                report['notes'].append(f'logo keep-out: the placement draft\'s box is front x {r3(k[0])} to {r3(k[2])}, y {r3(k[1])} to {r3(k[3])}; the logo footprint\'s own '
                                       f'box (its courtyard) is x {r3(cbox[0])} to {r3(cbox[2])}, y {r3(cbox[1])} to {r3(cbox[3])}. The rule areas cover both.')
            k = union([k, cbox])
    # How the antenna, the cell pads and the logo sit against each other, in numbers.
    keep = [('antenna patch', (a[0], a[1], a[2], H))] + ([('antenna tip clearance', tip_box)] if tip_box else [])
    for name, box in keep:
        d = gap(box, k)
        report['notes'].append(f'{name} to the logo keep-out (front x {r3(k[0])} to {r3(k[2])}, y {r3(k[1])} to {r3(k[3])}): '
                               + (f'{d:.2f} mm apart' if d >= 0 else f'OVERLAP by {-d:.2f} mm: the back pour is cut inside the logo\'s box'))
        for role in ('cell_plus', 'cell_minus'):
            fp = placed.get(roles.get(role))
            if fp is not None:
                d = min(gap(box, box_of(pad, *ORIGIN)) for pad in fp.Pads())
                report['notes'].append(f'{name} to {fp.GetReference()} ({role.replace("_", " ")} pad): '
                                       + (f'{d:.2f} mm apart' if d >= 0 else f'OVERLAP by {-d:.2f} mm: the pad is inside the copper-free area'))
    report['notes'].append(f'antenna patch to the cell\'s outline: {a[0] - M["cell"][2]:.2f} mm')
    B.zone('logo', k, CU_LAYERS, keepout=('vias',))
    B.zone('logo_back', k, [pcbnew.B_Cu], keepout=('tracks',))
    # The housing-radius strip: no parts. The draft excuses the exposure dial, so the strip starts below its courtyard.
    hx0, hy0, hx1, hy1 = M['housing']
    exp = placed.get(roles.get('exposure'))
    if exp is not None:
        exp.BuildCourtyardCaches()
        cb = exp.GetCourtyard(pcbnew.F_CrtYd).BBox()
        hy0 = to_mm(cb.GetBottom()) - ORIGIN[1] + 0.05
    else:
        hy0 = cluster.DIAL_Y - dial.PIN_PAD_Y[1] + 0.3
    B.zone('housing', (hx0, hy0, hx1, hy1), [pcbnew.F_Cu], keepout=('footprints',))
    B.zone('cell', M['cell'], [pcbnew.F_Cu], keepout=('footprints',))
    mod = placed.get(roles.get('module'))
    if mod is not None:
        mx, my = to_mm(mod.GetPosition().x) - ORIGIN[0], to_mm(mod.GetPosition().y) - ORIGIN[1]
        shape = lib.shape(mod.GetFPIDAsString())
        ring = [p for p in shape['pads'] if p['copper']]
        inner = min(max(abs(p['x']), abs(p['y'])) - max(p['box'][2] - p['box'][0], p['box'][3] - p['box'][1]) / 2 for p in ring)
        half = inner - MODULE_UNDERSIDE_MARGIN
        what = (() if MODULE_UNDERSIDE_TRACKS else ('tracks',)) + (() if MODULE_UNDERSIDE_POUR else ('pour',))
        B.zone('module', (mx - half, my - half, mx + half, my + half), [pcbnew.F_Cu], keepout=what)
        report['notes'].append(f'under the module: front copper kept out of a {2 * half:g} mm square (the pads\' inner ends are {2 * inner:g} mm apart); '
                               'vias are allowed there and every via on the board is tented')

    if report['no_paste']:
        report['notes'].append(f'unfitted footprints: {len(report["no_paste_refs"])} footprints ({report["no_paste"]} pads) carry a paste margin that leaves no '
                               'opening, so the stencil has none for a part that is not fitted')
    check_logo(placed.get(logo_ref), lib, placement.get(logo_ref), report)
    check_contacts(placed.get(roles.get('pogo')), report)
    silkscreen(board, B, placed, parked, M, report)
    dimensions(B, M, placed, roles)
    return board, report


def check_contacts(fp, report):
    """Each contact and each magnet hole of the contact row is where its script says, seen from the back."""
    if fp is None:
        report['notes'].append('the contact row has no placement')
        return
    assert fp.IsFlipped(), 'the contact row is not on the back'
    said = []
    for number, centre in contacts.pad_centres().items():
        (bx, by), (wx, wy) = contacts.on_board(centre)
        pads = [p for p in fp.Pads() if p.GetNumber() == number]
        assert len(pads) == 2, f'contact {number}: expected its dot and its through pad'
        for p in pads:
            px, py = to_mm(p.GetPosition().x) - ORIGIN[0], to_mm(p.GetPosition().y) - ORIGIN[1]
            assert abs(px - wx) < 0.01 and abs(py - wy) < 0.01, f'contact {number} is at front ({px:.3f}, {py:.3f}); its script has it at ({wx:.3f}, {wy:.3f})'
        said.append(f'{number} {"/".join(sorted({p.GetNetname() or "no net" for p in pads}))} at back ({r3(bx)}, {r3(by)})')
    holes = sorted(to_mm(p.GetPosition().x) - ORIGIN[0] for p in fp.Pads() if p.GetNumber() == '')
    want = sorted(contacts.on_board(m)[1][0] for _, m in contacts.magnet_centres())
    assert len(holes) == len(want) and all(abs(a - b) < 0.01 for a, b in zip(holes, want)), 'the magnet holes are not where the contact row\'s script has them'
    report['notes'].append(f'contact row ({fp.GetReference()}, on {fp.GetLayerName()}): ' + '; '.join(said) + f'; magnet holes at front x {", ".join(str(r3(h)) for h in holes)}')


def check_logo(fp, lib, entry, report):
    """The logo must read from the back: every letter mirrored left to right about the logo's centre, none upside down."""
    if fp is None:
        report['notes'].append('the logo has no placement: it is parked, not on the back')
        return
    plain = lib.load(fp.GetFPIDAsString())
    local = [box_of(g) for g in plain.GraphicalItems() if g.GetClass() == 'PCB_SHAPE' and g.GetLayer() == pcbnew.F_Mask]
    there = [box_of(g, *ORIGIN) for g in fp.GraphicalItems() if g.GetClass() == 'PCB_SHAPE' and g.GetLayer() == pcbnew.B_Mask]
    assert fp.IsFlipped() and local and len(local) == len(there), 'the logo is not on the back mask layer'
    if float(entry.get('rot', 0)) % 360 == 0:
        for a, b in zip(local, there):
            want = (entry['x'] - a[2], entry['y'] + a[1], entry['x'] - a[0], entry['y'] + a[3])       # x mirrored, y as drawn
            assert max(abs(u - v) for u, v in zip(want, b)) < 0.01, f'the logo does not read correctly from the back: a letter is at {b}, not {want}'
        report['notes'].append(f'logo: {len(there)} mask openings on B.Mask, each mirrored left to right about x {entry["x"]} and none turned: it reads from the back')
    # Its contact pads, against the placement draft's own list (back view), and their nets.
    if hasattr(draft, 'logo_pads'):
        said = []
        for i, (bx, by, function) in enumerate(draft.logo_pads()):
            pads = [p for p in fp.Pads() if p.GetNumber() == str(i + 1)]
            assert pads, f'the logo footprint has no pad {i + 1}'
            for p in pads:
                px, py = to_mm(p.GetPosition().x) - ORIGIN[0], to_mm(p.GetPosition().y) - ORIGIN[1]
                assert abs(px - fx(bx)) < 0.01 and abs(py - by) < 0.01, f'logo pad {i + 1} is at front ({px:.3f}, {py:.3f}); the draft has it at ({fx(bx):.3f}, {by:.3f})'
            nets = sorted({p.GetNetname() or 'no net' for p in pads})
            said.append(f'{i + 1} {"/".join(nets)} at back-view x {r3(bx)} (front {r3(fx(bx))}), y {r3(by)}')
        report['notes'].append(f'logo contact pads, each a square and a through pad on one centre, where the draft\'s logo_pads() puts them ({fp.GetReference()}, on {fp.GetLayerName()}): ' + '; '.join(said))
    for p in fp.Pads():
        if p.GetNetname() == 'GND':                     # the ground contact merges into the pour: it shows only as its mask opening
            p.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)


def field_text(text):
    """A field's text as tools/build_p4_schematic.py writes it (its clean()): one line, and no "${" or "@{" for KiCad to expand."""
    return re.sub(r'\s+', ' ', str(text if text is not None else '')).strip().replace('${', '$ {').replace('@{', '@ {')


def ref_key(ref):
    m = re.fullmatch(r'([A-Za-z]+)(\d+)', ref)
    return (int(m.group(2)) // 100, m.group(1), int(m.group(2))) if m else (99, ref, 0)


def widen_silk(board, line, spacing=0.127):      # run on the routed board by tools/widen_p4_silk.py
    """Bring the footprints' front silkscreen outlines up to `line` mm. KiCad's own footprints draw them 0.12 mm,
    under PCBWay's 0.15 mm least line, which prints faint or broken. A wider line is not centred on the old one:
    a straight line moves (line - old) / 2 away from its nearer pad and loses as much at each end, a circle grows or
    shrinks by as much, so the edge facing a pad stays put. If that side fails the checks below, the other side is
    tried. A line is left as it was if neither passes:
      - no pad opening within reach may come nearer the line than it was, unless it stays `line` or more away;
      - no other front silkscreen (other outlines, references, marks) may come nearer than it was, unless it stays
        `spacing` or more away (PCBWay: "keep legend elements 5 mil apart").
    Filled shapes keep their outline: their fill is the mark. Returns (count widened, references with a line left thin)."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    from shapely import STRtree

    def outline(item, layer):
        ps = pcbnew.SHAPE_POLY_SET()
        item.TransformShapeToPolygon(ps, layer, 0, mm(0.002), pcbnew.ERROR_INSIDE)
        rings = [[(to_mm(o.CPoint(j).x), to_mm(o.CPoint(j).y)) for j in range(o.PointCount())] for o in (ps.Outline(i) for i in range(ps.OutlineCount()))]
        return unary_union([Polygon(r) for r in rings if len(r) > 2])

    openings = [outline(p, pcbnew.F_Mask) for fp in board.GetFootprints() for p in fp.Pads() if p.IsOnLayer(pcbnew.F_Mask)]
    pad_tree = STRtree(openings)
    silk = []                                          # every front silkscreen item: footprint graphics and visible texts, board drawings
    for fp in board.GetFootprints():
        silk += [g for g in fp.GraphicalItems() if g.GetLayer() == pcbnew.F_SilkS]
        silk += [f for f in fp.GetFields() if f.GetLayer() == pcbnew.F_SilkS and f.IsVisible()]
    silk += [d for d in board.GetDrawings() if d.GetLayer() == pcbnew.F_SilkS]
    index = {item.m_Uuid.AsString(): k for k, item in enumerate(silk)}
    shapes = [outline(item, pcbnew.F_SilkS) for item in silk]
    silk_tree = STRtree(shapes)

    def distances(g, tree, polys, skip=None):
        """(index, distance) to everything in `tree` within reach of g's present shape."""
        mine = outline(g, pcbnew.F_SilkS)
        return mine, {k: mine.distance(polys[k]) for k in tree.query(mine.buffer(1.0)) if k != skip}

    def passes(g, k, pads_before, silk_before):
        mine, pads_now = distances(g, pad_tree, openings)
        silk_now = {j: mine.distance(shapes[j]) for j in silk_tree.query(mine.buffer(1.0)) if j != k}
        return (all(d >= min(pads_before.get(j, line), line) - 0.001 for j, d in pads_now.items())
                and all(d >= min(silk_before.get(j, spacing), spacing) - 0.001 for j, d in silk_now.items()))

    widened, progress = 0, True
    while progress:                                    # until nothing more can be widened: a line refused next to a thin neighbour
        progress, thin = False, set()                  # may pass once that neighbour is wide, and a second run then finds nothing
        for fp, g in [(fp, g) for fp in board.GetFootprints() for g in fp.GraphicalItems()]:
            if g.GetLayer() != pcbnew.F_SilkS or g.Type() != pcbnew.PCB_SHAPE_T or g.IsSolidFill() or not 0 < g.GetWidth() < mm(line):
                continue
            k = index[g.m_Uuid.AsString()]
            _, pads_before = distances(g, pad_tree, openings)
            _, silk_before = distances(g, silk_tree, shapes, skip=k)
            shape, d = g.GetShapeStr(), (line - to_mm(g.GetWidth())) / 2
            was = (g.GetWidth(), pcbnew.VECTOR2I(g.GetStart()), pcbnew.VECTOR2I(g.GetEnd()),   # copies: GetStart() is a live reference
                   g.GetRadius() if shape == 'Circle' else None)

            def restore():
                g.SetWidth(was[0]), g.SetStart(was[1]), g.SetEnd(was[2])
                if was[3] is not None:
                    g.SetRadius(was[3])
            tries = []                                 # the ways to widen it, the one keeping furthest from the pads first
            g.SetWidth(mm(line))
            a, b = pcbnew.VECTOR2I(g.GetStart()), pcbnew.VECTOR2I(g.GetEnd())
            length = math.hypot(b.x - a.x, b.y - a.y)
            if shape == 'Line' and length > 0:
                ux, uy = (b.x - a.x) / length, (b.y - a.y) / length
                if length > 2 * mm(d):
                    a = pcbnew.VECTOR2I(round(a.x + ux * mm(d)), round(a.y + uy * mm(d)))
                    b = pcbnew.VECTOR2I(round(b.x - ux * mm(d)), round(b.y - uy * mm(d)))
                for sgn in (1, -1):
                    v = pcbnew.VECTOR2I(round(-sgn * uy * mm(d)), round(sgn * ux * mm(d)))
                    tries.append(dict(start=a + v, end=b + v))
            elif shape == 'Circle':
                tries = [dict(radius=was[3] + mm(d)), dict(radius=was[3] - mm(d))]
            else:
                tries = [dict()]                       # an arc or a dot: widened in place
            for t in tries:
                if 'start' in t:
                    g.SetStart(t['start']), g.SetEnd(t['end'])
                if 'radius' in t:
                    g.SetRadius(t['radius'])
                t['gap'] = min(distances(g, pad_tree, openings)[1].values(), default=math.inf)
            tries.sort(key=lambda t: -t['gap'])
            for t in tries:
                if 'start' in t:
                    g.SetStart(t['start']), g.SetEnd(t['end'])
                if 'radius' in t:
                    g.SetRadius(t['radius'])
                if passes(g, k, pads_before, silk_before):
                    shapes[k] = outline(g, pcbnew.F_SilkS)    # the tree keeps the old box: 0.03 mm off, inside its 1 mm reach
                    widened += 1
                    progress = True
                    break
            else:
                restore()
                thin.add(fp.GetReference())
    return widened, sorted(thin)


def silkscreen(board, B, placed, parked, M, report):
    """Front: polarity marks at the cell and charge pads, small reference designators where there is room (hidden
    where there is not). Back: nothing at all. (The board's name is in the front mask: tools/mark_p4_id.py.)"""
    REF_SIZE, REF_LINE = B.rules['silk_text_height_min'], B.rules['silk_line']       # the fabricator's smallest legible text
    size = pcbnew.VECTOR2I(mm(REF_SIZE), mm(REF_SIZE))
    obstacles, own = [], {}
    for ref, fp in placed.items():
        fp.BuildCourtyardCaches()
        court = fp.GetCourtyard(pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd)
        cbox = None
        if court.OutlineCount():
            cb = court.BBox()
            cbox = (to_mm(cb.GetLeft()) - ORIGIN[0], to_mm(cb.GetTop()) - ORIGIN[1], to_mm(cb.GetRight()) - ORIGIN[0], to_mm(cb.GetBottom()) - ORIGIN[1])
        pads = [grow(box_of(p, *ORIGIN), 0.15) for p in fp.Pads()]
        if fp.IsFlipped():
            obstacles += [(ref, grow(box_of(p, *ORIGIN), 0.15)) for p in fp.Pads() if p.GetDrillSizeX() > 0]      # they come through to the front
            continue
        own[ref] = (cbox or union(pads), pads)
        obstacles += [(ref, b) for b in pads]
        if cbox:
            obstacles.append((ref, cbox))
    fixed = [M['slot'], M['antenna']]
    taken = []

    def free(box, ref):
        if not all(on_board(x, y, 0.4) for x in (box[0], box[2]) for y in (box[1], box[3])):
            return False
        if any(overlap(box, f) for f in fixed) or any(overlap(box, t) for t in taken):
            return False
        return not any(overlap(box, b) for r, b in obstacles if r != ref) and not any(overlap(box, b) for b in own[ref][1])

    def gap(box, c):                                    # between two boxes; 0 when they touch or overlap
        return math.hypot(max(c[0] - box[2], box[0] - c[2], 0), max(c[1] - box[3], box[1] - c[3], 0))

    # Polarity marks at the cell and charge pads, drawn before any reference so that they get the room: the pack's
    # wires are soldered by hand and nothing on the board survives a reversed cell. A mark is 1.2 mm if that fits,
    # else 1.0 or 0.8 mm; it stands as near its own pad as it can, clear of the pad's own outline, and at least
    # 1 mm nearer to its own pad than to any other of these pads, so that it cannot be read as the neighbour's.
    # A mark that finds no place stops the build: until December 2 it was only listed, and three of four were missing.
    MARK_SIZES, MARK_REACH, MARK_STEP, MARK_OWN = (1.2, 1.0, 0.8), 1.2, 0.05, 1.0
    marks = {ref: re.fullmatch(r'(CELL|CHARGE)([+-])', placed[ref].GetValue()) for ref in own}
    marks = {ref: m for ref, m in marks.items() if m}
    for ref in sorted(marks, key=ref_key):
        m, c = marks[ref], own[ref][0]
        cx, cy = (c[0] + c[2]) / 2, (c[1] + c[3]) / 2
        others = [own[r][0] for r in marks if r != ref]
        keep_out = grow(c, 0.15)                        # the pad's own silkscreen outline
        best = None
        for mark in MARK_SIZES:
            nx, ny = (int(round((b - a + 2 * (MARK_REACH + mark)) / MARK_STEP)) for a, b in ((c[0], c[2]), (c[1], c[3])))
            places = []
            for ix in range(nx + 1):
                x = c[0] - MARK_REACH - mark + ix * MARK_STEP
                for iy in range(ny + 1):
                    y = c[1] - MARK_REACH - mark + iy * MARK_STEP
                    box = (x - mark / 2, y - mark / 2, x + mark / 2, y + mark / 2)
                    d = gap(box, c)
                    if overlap(box, keep_out) or d > MARK_REACH or any(gap(box, o) < d + MARK_OWN for o in others):
                        continue
                    # nearest first; then the place most nearly opposite the middle of a side
                    places.append((round(d, 3), round(min(abs(x - cx), abs(y - cy)), 3), x, y, box))
            best = next(((x, y, mark, box) for _, _, x, y, box in sorted(places) if free(box, ref)), None)
            if best:
                break
        if not best:
            raise SystemExit(f'build_p4_board: {ref} ({placed[ref].GetValue()}): no room for its polarity mark on the silkscreen '
                             f'within {MARK_REACH} mm of the pad, down to {MARK_SIZES[-1]} mm. Nothing on the board survives a reversed cell: '
                             'make room in the placement, or change the mark rule on purpose.')
        x, y, mark, box = best
        B.line((x - mark / 2 + 0.1, y), (x + mark / 2 - 0.1, y), pcbnew.F_SilkS, 0.2)
        if m.group(2) == '+':
            B.line((x, y - mark / 2 + 0.1), (x, y + mark / 2 - 0.1), pcbnew.F_SilkS, 0.2)
        taken.append(grow(box, 0.15))
        report['notes'].append(f'polarity mark "{m.group(2)}" for {ref} ({placed[ref].GetValue()}), {mark} mm, at ({r3(x)}, {r3(y)})')

    # References. One is printed only where it is plainly its own part's: its middle at least 0.1 mm nearer to its
    # own part than to any other part. A reference that could be read as the neighbour's is worse than none; the
    # parts are placed from the assembly drawings, which carry every reference.
    courts = {r: own[r][0] for r in own}

    def plainly_own(x, y, ref):
        pt = (x, y, x, y)
        d = gap(pt, courts[ref])
        return all(gap(pt, c) >= d + 0.1 for r, c in courts.items() if r != ref)

    for ref in sorted(own, key=ref_key):
        fp = placed[ref]
        text = fp.Reference()
        text.SetTextSize(size)
        text.SetTextThickness(mm(REF_LINE))
        text.SetLayer(pcbnew.F_SilkS)
        text.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
        text.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
        text.SetKeepUpright(True)
        c = own[ref][0]
        w, h = 0.82 * REF_SIZE * len(ref) + 0.1, REF_SIZE + 0.25
        cx, cy = (c[0] + c[2]) / 2, (c[1] + c[3]) / 2
        options = [(cx, c[1] - h / 2 - 0.1, 0), (cx, c[3] + h / 2 + 0.1, 0), (c[2] + w / 2 + 0.1, cy, 0), (c[0] - w / 2 - 0.1, cy, 0),
                   (c[2] + h / 2 + 0.1, cy, 90), (c[0] - h / 2 - 0.1, cy, 90)]
        if not any(p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH for p in fp.Pads()):
            options.append((cx, cy, 0))                 # under the part's own body, if nothing turns or shines there
        for x, y, angle in options:
            box = (x - w / 2, y - h / 2, x + w / 2, y + h / 2) if angle == 0 else (x - h / 2, y - w / 2, x + h / 2, y + w / 2)
            if free(box, ref) and plainly_own(x, y, ref):
                text.SetPosition(P(x, y))
                text.SetTextAngleDegrees(angle)
                text.SetVisible(True)
                taken.append(grow(box, 0.15))           # 0.15 mm between two texts
                break
        else:
            text.SetVisible(False)
            report['hidden_refs'].append(ref)
    for fp in parked:                                   # off the board: keep the reference readable there
        fp.Reference().SetTextSize(size)
        fp.Reference().SetTextThickness(mm(REF_LINE))
    for fp in list(placed.values()):
        if fp.IsFlipped():                              # nothing is printed on the back
            fp.Reference().SetVisible(False)
            for g in list(fp.GraphicalItems()):
                if g.GetLayer() == pcbnew.B_SilkS:
                    fp.Remove(g)
    # The board's name is not printed: it is cut into the front solder mask after routing (tools/mark_p4_id.py),
    # where the copper under it is known.


def dimensions(B, M, placed, roles):
    """Outline and openings, dimensioned on User.Drawings."""
    B.dimension((0, H), (W, H), 5.0)                                    # width, below the board
    B.dimension((W, 0), (W, H), -5.0)                                   # height, to the right
    B.text(W + 1.5, -2.2, f'corners R{CORNER_R:g}', size=0.8, line=0.12, justify='left')
    s = M['slot']
    B.dimension((s[0], s[3]), (s[2], s[3]), 2.0)                        # slot width
    B.dimension((s[2], s[1]), (s[2], s[3]), -2.0)                       # slot height
    B.dimension((s[2], 0), (W, 0), -9.0)                                # slot to the right edge
    B.dimension((W, 0), (W, s[1]), 9.0)                                 # slot to the top edge
    B.text((s[0] + s[2]) / 2, s[1] - 1.0, f'camera slot, corners R{SLOT_CORNER_R:g}', size=0.6, line=0.09)
    seen = set()
    for i, (name, x, y, d) in enumerate(M['openings']):
        fp = placed.get(roles.get({'ASA dial window': 'asa', 'exposure dial window': 'exposure', 'LED hole': 'led'}[name]))
        hole = next((to_mm(p.GetDrillSizeX()) for p in fp.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH), d) if fp else d
        B.dimension((0, 0), (x, 0), 4.0 + 2.2 * i)                      # from the left edge, stacked above the board
        if round(y, 3) not in seen:
            B.dimension((0, 0), (0, y), -(4.0 + 2.2 * len(seen)))       # below the top edge, stacked left of the board
            seen.add(round(y, 3))
        B.text(x, y + hole / 2 + 0.8, f'{name} D{hole:g}', size=0.6, line=0.09)
    a = M['antenna']
    B.text((a[0] + a[2]) / 2, H + 1.2, 'antenna patch: no copper on any layer', size=0.6, line=0.09)


# ---------------------------------------------------------------------------------------------------------
# Project file, custom rules, library table
# ---------------------------------------------------------------------------------------------------------

def custom_rules(rules, roles):
    """gxb.kicad_dru: only what net classes, board constraints and rule areas cannot say."""
    r = rules
    structure = '''
# README, Layers: In1.Cu is a solid ground plane with no tracks.
(rule "ground plane carries no tracks"
  (layer In1.Cu)
  (constraint disallow track))

# Hardware document, question 5: no tracks on the back if possible. A warning, so that every one is counted.
(rule "track on the back"
  (layer B.Cu)
  (severity warning)
  (constraint disallow track))
'''
    if r.get('kicad_dru'):
        # fab-rules.json brings its own rules, tried by its author in KiCad 10.0.8; this script adds the two about layers.
        # Mind its warning: kicad-cli does not report a syntax error here, the rules just stop applying.
        return ('(version 1)\n# Generated by tools/build_p4_board.py: the rules of hardware/beta/p4/fab-rules.json (design_rules.kicad_dru), '
                'then two about the layers.\n' + r['kicad_dru'].lstrip()[len('(version 1)'):].strip('\n') + '\n' + structure)
    return f'''(version 1)
# Generated by tools/build_p4_board.py. Rules that a net class, the board constraints or a rule area cannot express.
{structure}
# CSI pairs: 100 ohm, coupled; on our board 0.25 mm within a pair (hardware document, question 5).
(rule "CSI pair geometry"
  (condition "A.NetClass == 'CSI'")
  (constraint diff_pair_gap (min {r['diff100_gap'] - 0.02:g}mm) (opt {r['diff100_gap']:g}mm) (max {r['diff100_gap'] + 0.05:g}mm))
  (constraint diff_pair_uncoupled (max {r['uncoupled_max']:g}mm))
  (constraint skew (max {r['skew_within_pair']:g}mm)))

# Other tracks keep their distance from a CSI pair (the pair's own two tracks are excepted).
(rule "CSI pair to other tracks"
  (condition "A.NetClass == 'CSI' && A.Type == 'Track' && B.Type == 'Track' && !AB.isCoupledDiffPair()")
  (constraint clearance (min {r['diff100_to_others']:g}mm)))

# The antenna feed is a microstrip over In1.Cu: the front pour stands back so it stays one.
(rule "antenna feed to pour"
  (condition "A.NetClass == 'RF' && B.Type == 'Zone'")
  (constraint clearance (min {r['rf50_to_pour']:g}mm)))
'''


def write_project(tmp_pro, dest_pro, rules):
    """Net classes and board constraints into the project; whatever else is already in it is kept."""
    new = json.loads(Path(tmp_pro).read_text())
    ds = new['board']['design_settings']
    ds['track_widths'] = [0.0] + sorted({rules['track_min'], rules['clearance'], rules['signal_track'], rules['power_track'], rules['rf50_width'], rules['diff100_width']})
    ds['via_dimensions'] = [{'diameter': 0.0, 'drill': 0.0}, {'diameter': rules['via_diameter'], 'drill': rules['via_drill']}]
    ds['diff_pair_dimensions'] = [{'gap': 0.0, 'via_gap': 0.0, 'width': 0.0},
                                  {'gap': rules['diff100_gap'], 'via_gap': rules['clearance'], 'width': rules['diff100_width']}]
    dest_pro = Path(dest_pro)
    out = new
    if dest_pro.exists():
        try:
            old = json.loads(dest_pro.read_text())
            old.setdefault('board', {})['design_settings'] = ds
            for key in ('3dviewports', 'ipc2581', 'layer_pairs', 'layer_presets', 'viewports'):
                old['board'].setdefault(key, new['board'].get(key, []))
            net = old.setdefault('net_settings', {})
            for key in ('classes', 'netclass_patterns', 'meta'):
                net[key] = new['net_settings'][key]
            for key in ('net_colors', 'netclass_assignments'):
                net.setdefault(key, new['net_settings'].get(key))
            for key, value in new.items():
                old.setdefault(key, value)
            out = old
        except ValueError:
            pass
    out.setdefault('meta', {})['filename'] = dest_pro.name
    tmp = dest_pro.with_suffix('.kicad_pro.tmp')
    tmp.write_text(json.dumps(out, indent=2) + '\n')
    os.replace(tmp, dest_pro)


def lib_table(gxb, relative_to=None):
    uri = str(gxb)
    if relative_to is not None:
        uri = '${KIPRJMOD}/' + os.path.relpath(gxb, relative_to)
    return ('(fp_lib_table\n\t(version 7)\n'
            f'\t(lib (name "GXB") (type "KiCad") (uri "{uri}") (options "") (descr "Global X camera beta board footprints"))\n)\n')


def kicad_env():
    """Environment for kicad-cli. On a machine where KiCad has never been opened there is no global footprint
    library table, and every footprint draws a warning; a scratch configuration with KiCad's stock table avoids that."""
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


def run(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, env=kicad_env(), **kw)


# ---------------------------------------------------------------------------------------------------------
# Design rule check
# ---------------------------------------------------------------------------------------------------------

def run_drc(pcb, report_path, refill=False):
    """kicad-cli's check, with schematic parity when the schematic is there. Returns the parsed report."""
    pcb = Path(pcb)
    cmd = ['kicad-cli', 'pcb', 'drc', '--format', 'json', '--severity-all', '--units', 'mm', '-o', report_path]
    parity = pcb.with_suffix('.kicad_sch').exists()
    if parity:
        cmd.append('--schematic-parity')
    if refill:
        cmd += ['--refill-zones', '--save-board']
    r = run(cmd + [pcb])
    if r.returncode != 0 or not Path(report_path).exists():
        raise RuntimeError(f'kicad-cli pcb drc failed ({r.returncode}): {r.stdout[-800:]} {r.stderr[-800:]}')
    data = json.loads(Path(report_path).read_text())
    data['parity_checked'] = parity
    return data


def owners(board):
    """uuid -> (reference, is the footprint locked) for every footprint and everything inside one."""
    out = {}
    for fp in board.GetFootprints():
        tag = (fp.GetReference(), fp.IsLocked())
        out[fp.m_Uuid.AsString()] = tag
        for item in list(fp.Pads()) + list(fp.GraphicalItems()) + list(fp.GetFields()) + list(fp.Zones()):
            out[item.m_Uuid.AsString()] = tag
    return out


def control_group(roles):
    """The switch, the dials, the LED and its FETs: their courtyards overlap by design (controls.json, "FET row";
    the fit scripts check the bodies and lands), so overlaps among them are waived."""
    refs = {roles.get(k) for k in ('switch', 'asa', 'exposure', 'led')} | {ref for ref, role in roles.get('fets', []) if role.startswith('LED')}
    # The LED's two upper resistors stand between its lands and the FET bodies, where no courtyard-clear place
    # exists; the placement tool keeps their lands and bodies clear of everything (tools/place_p4.py).
    refs |= {'R502', 'R503'}
    return {r for r in refs if r}


def summarise_drc(data, pcb, unplaced=(), group=()):
    """Counts by type, and the placement problems a placement tool can act on."""
    board = pcbnew.LoadBoard(str(pcb))
    own = owners(board)
    unplaced = set(unplaced)
    counts = {}
    problems = dict(courtyard_overlaps=[], off_board=[], in_keepout=[], unplaced=sorted(unplaced, key=ref_key), waived=[])
    other = []

    def where(v):
        pos = v.get('pos') or (v['items'][0]['pos'] if v.get('items') else {'x': ORIGIN[0], 'y': ORIGIN[1]})
        return r3(pos['x'] - ORIGIN[0]), r3(pos['y'] - ORIGIN[1])

    for kind, key in (('violations', 'violations'), ('unconnected', 'unconnected_items'), ('parity', 'schematic_parity')):
        for v in data.get(key, []):
            refs = [own.get(i.get('uuid'), (None, False)) for i in v.get('items', [])]
            names = [r[0] for r in refs if r[0]]
            parked = bool(names) and all(n in unplaced for n in names)
            waived = v['type'] == 'courtyards_overlap' and len(names) == 2 and all(n in group for n in names)
            label = v['type'] + (' (parked parts)' if parked and kind == 'violations' else ' (waived: inside the control group, by design)' if waived else '')
            counts[label] = counts.get(label, 0) + 1
            if kind != 'violations' or parked:
                continue
            x, y = where(v)
            if waived:
                problems['waived'].append(dict(type='courtyards_overlap', a=names[0], b=names[1], x=x, y=y,
                                               why='inside the control group; the lands and bodies clear (controls.json, fit scripts)'))
            elif v['type'] == 'courtyards_overlap':
                problems['courtyard_overlaps'].append(dict(a=names[0] if names else None, b=names[1] if len(names) > 1 else None, x=x, y=y,
                                                           both_locked=len(refs) > 1 and all(r[1] for r in refs)))
            elif v['type'] == 'items_not_allowed' and names and 'Footprint' in v['items'][0]['description']:
                area = re.search(r"'([^']*)'", v['description'])
                problems['in_keepout'].append(dict(ref=names[0], area=area.group(1) if area else v['description'], x=x, y=y,
                                                   locked=refs[0][1]))
            elif v['type'] not in ('silk_overlap', 'silk_over_copper', 'silk_edge_clearance', 'lib_footprint_issues', 'lib_footprint_mismatch'):
                other.append(dict(type=v['type'], severity=v['severity'], description=v['description'], refs=names, x=x, y=y,
                                  items=[i['description'] for i in v.get('items', [])]))
    # Lands off the board or over an opening: KiCad has no check for it by that name.
    M = mechanical()
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref in unplaced:
            continue
        for pad in fp.Pads():
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                continue
            b = box_of(pad, *ORIGIN)
            corners = [(x, y) for x in (b[0], b[2]) for y in (b[1], b[3])]
            if not all(on_board(x, y) for x, y in corners) or overlap(b, M['slot']):
                problems['off_board'].append(dict(ref=ref, pad=pad.GetNumber(), x=r3((b[0] + b[2]) / 2), y=r3((b[1] + b[3]) / 2), locked=fp.IsLocked()))
    return counts, problems, other


# ---------------------------------------------------------------------------------------------------------
# Pictures
# ---------------------------------------------------------------------------------------------------------

SVG_TO_PNG = r'''
const fs = require('fs');
let pw; try { pw = require('playwright'); } catch (e) { pw = require(require('child_process').execSync('npm root -g').toString().trim() + '/playwright'); }
(async () => {
  const [inp, out, width, bg] = process.argv.slice(2);
  const browser = await pw.chromium.launch();
  const page = await browser.newPage({ viewport: { width: parseInt(width), height: 1000 }, deviceScaleFactor: 1 });
  const svg = fs.readFileSync(inp, 'utf8').replace(/<\?xml[^>]*\?>/, '').replace(/<!DOCTYPE[^>]*>/, '');
  await page.setContent('<html><body style="margin:0;background:' + bg + '"><div id="w" style="display:inline-block;line-height:0">' + svg + '</div></body></html>');
  await page.evaluate((w) => { const s = document.querySelector('svg'); s.style.width = w + 'px'; s.style.height = 'auto'; }, parseInt(width));
  await (await page.$('#w')).screenshot({ path: out });
  await browser.close();
})().catch(e => { console.error(String(e)); process.exit(1); });
'''


def svg_to_png(svg, png, width=2400, background='#ffffff'):
    """Render an SVG with Playwright's Chromium; returns False if node or Playwright is not there."""
    node = shutil.which('node')
    if not node:
        return False
    with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False) as f:
        f.write(SVG_TO_PNG)
    try:
        r = subprocess.run([node, f.name, str(svg), str(png), str(width), background], capture_output=True, text=True, cwd=str(Path(svg).parent))
        return r.returncode == 0 and Path(png).exists()
    finally:
        os.unlink(f.name)


FRONT_LAYERS = 'F.Cu,F.Mask,F.SilkS,F.Fab,F.CrtYd,Dwgs.User,Cmts.User,Edge.Cuts'
BACK_LAYERS = 'B.Cu,B.Mask,B.SilkS,Edge.Cuts'     # only what is made: the back's fabrication-drawing labels would read as a legend


def export_svg(pcb, out, layers, mirror=False, black_and_white=False):
    cmd = ['kicad-cli', 'pcb', 'export', 'svg', '--mode-single', '--layers', layers, '--page-size-mode', '2', '--exclude-drawing-sheet', '-o', out]
    if mirror:
        cmd.append('--mirror')
    if black_and_white:
        cmd.append('--black-and-white')
    r = run(cmd + [pcb])
    if r.returncode != 0 or not Path(out).exists():
        raise RuntimeError(f'kicad-cli pcb export svg failed: {r.stdout[-400:]} {r.stderr[-400:]}')
    return out


def pictures(pcb, folder):
    """front.svg/png as KiCad shows the board; back.svg/png mirrored, as the user sees the back; and the back
    mask alone, mirrored, which is where the logo must read correctly."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    made = []
    for name, layers, mirror in (('front', FRONT_LAYERS, False), ('back', BACK_LAYERS, True), ('back-mask', 'B.Mask,Edge.Cuts', True),
                                 ('all-copper', 'F.Cu,In1.Cu,In2.Cu,B.Cu,Edge.Cuts', False)):
        svg = export_svg(pcb, folder / f'{name}.svg', layers, mirror)
        made.append(svg)
        if svg_to_png(svg, folder / f'{name}.png', background='#101418'):
            made.append(folder / f'{name}.png')
    return made


# ---------------------------------------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------------------------------------

def build(circuit=CIRCUIT, gxb=GXB, out=P4, placement_path=None, rules_path=None, date=None, keep_locked=False, name=NAME, drc_report=None):
    """Seed, build, fill, check. Returns a dict with everything the summary prints."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    placement_path = Path(placement_path or out / 'placement.json')
    date = date or datetime.date.today().isoformat()
    lib = Library(gxb)
    parts, nets, circuit_problems = load_circuit(circuit)
    rules, rule_notes = load_rules(rules_path or out / 'fab-rules.json')
    seeds, why, seed_problems, roles = seed_placement(parts, lib, block_texts(circuit))
    placement, placement_notes = update_placement(placement_path, seeds, keep_locked)

    tmp = Path(tempfile.mkdtemp(prefix='gxb-build-'))
    try:
        tmp_pcb = tmp / f'{name}.kicad_pcb'
        sch_nets = schematic_nets(out / f'{name}.kicad_sch', tmp)
        board, report = build_board(parts, nets, placement, rules, lib, roles, tmp_pcb, date, sch_nets)
        assert not any(item.GetLayer() == pcbnew.B_SilkS for item in board.GetDrawings()), 'something is on the back silkscreen'
        pcbnew.SaveBoard(str(tmp_pcb), board)
        (tmp / f'{name}.kicad_dru').write_text(custom_rules(rules, roles))
        (tmp / 'fp-lib-table').write_text(lib_table(Path(gxb).resolve()))
        run_drc(tmp_pcb, tmp / 'fill.json', refill=True)            # KiCad fills the zones and saves its own file
        # Hand over: board, project, rules; the library table only if there is none.
        dest_pcb = out / f'{name}.kicad_pcb'
        shutil.copy(tmp_pcb, str(dest_pcb) + '.tmp')
        os.replace(str(dest_pcb) + '.tmp', dest_pcb)
        write_project(tmp / f'{name}.kicad_pro', out / f'{name}.kicad_pro', rules)
        (out / f'{name}.kicad_dru').write_text(custom_rules(rules, roles))
        table = out / 'fp-lib-table'
        if not table.exists():
            table.write_text(lib_table(Path(gxb).resolve(), out.resolve()))
            report['notes'].append(f'{table.name} written: it tells KiCad where the GXB footprint library is')
        elif '"GXB"' not in table.read_text():
            report['notes'].append(f'{table.name} exists but does not list the GXB library: KiCad will warn about every GXB footprint')
        had_prl = (out / f'{name}.kicad_prl').exists()
        drc_report = Path(drc_report) if drc_report else tmp / 'drc.json'
        data = run_drc(dest_pcb, drc_report)
        if not had_prl and (out / f'{name}.kicad_prl').exists():
            (out / f'{name}.kicad_prl').unlink()                   # KiCad's per-user view state: not ours to leave behind
        counts, problems, other = summarise_drc(data, dest_pcb, report['unplaced'], control_group(roles))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return dict(parts=len(parts), nets=len(nets), circuit_problems=circuit_problems, rule_notes=rule_notes, seeds=seeds, why=why,
                seed_problems=seed_problems, placement_notes=placement_notes, report=report, counts=counts, problems=problems,
                other=other, parity=data['parity_checked'], pcb=dest_pcb, roles=roles, rules=rules)


def placement_problems(pcb=P4 / f'{NAME}.kicad_pcb', circuit=CIRCUIT, gxb=GXB):
    """The placement problems of a board that is already built: {courtyard_overlaps, off_board, in_keepout, unplaced},
    and under "waived" the control group's courtyard overlaps, which are by design."""
    pcb = Path(pcb)
    roles, _ = find_roles(load_circuit(circuit)[0], Library(gxb))
    board = pcbnew.LoadBoard(str(pcb))
    unplaced = [fp.GetReference() for fp in board.GetFootprints() if to_mm(fp.GetPosition().y) - ORIGIN[1] > H + PARK_GAP_BELOW - 1]
    tmp = Path(tempfile.mkdtemp(prefix='gxb-drc-'))
    try:
        had_prl = pcb.with_suffix('.kicad_prl').exists()
        data = run_drc(pcb, tmp / 'drc.json')
        if not had_prl and pcb.with_suffix('.kicad_prl').exists():
            pcb.with_suffix('.kicad_prl').unlink()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return summarise_drc(data, pcb, unplaced, control_group(roles))[1]


def print_summary(r, out=sys.stdout):
    p = lambda *a: print(*a, file=out)
    rep = r['report']
    p(f'{r["pcb"]}: {r["parts"]} parts in the circuit files, {r["nets"]} nets; {rep["placed"]} placed ({rep["locked"]} locked), '
      f'{len(rep["unplaced"])} parked below the board, {len(rep["missing_footprints"])} without a footprint file')
    for title, items in (('circuit files', r['circuit_problems']), ('fabrication rules', r['rule_notes']), ('seeded from the mechanical design', r['why']),
                         ('seeding problems', r['seed_problems']), ('placement.json', r['placement_notes']), ('openings', rep['openings']),
                         ('notes', rep['notes']), ('footprint files missing', rep['missing_footprints']), ('pads and pin lists disagree', rep['pad_problems']),
                         ('schematic and circuit files disagree on a pad\'s net', rep['sch_differs'])):
        if items:
            p(f'\n{title}:')
            for item in items:
                p(f'  {item}')
    if rep['unplaced']:
        p(f'\nparked below the board (no entry in placement.json): {" ".join(rep["unplaced"])}')
    if rep['hidden_refs']:
        p(f'\nreference hidden for want of room: {" ".join(rep["hidden_refs"])}')
    p(f'\nDRC ({"with" if r["parity"] else "WITHOUT"} schematic parity{"" if r["parity"] else ": no " + NAME + ".kicad_sch yet"}):')
    for kind, n in sorted(r['counts'].items(), key=lambda kv: (-kv[1], kv[0])):
        p(f'  {n:5d}  {kind}')
    pr = r['problems']
    p(f'\nplacement problems: {len(pr["courtyard_overlaps"])} courtyard overlaps '
      f'({sum(1 for c in pr["courtyard_overlaps"] if c["both_locked"])} between two locked parts), {len(pr["off_board"])} lands off the board, '
      f'{len(pr["in_keepout"])} parts in a keep-out, {len(pr["unplaced"])} unplaced')
    for c in pr['courtyard_overlaps']:
        p(f'  courtyards overlap: {c["a"]} and {c["b"]} at ({c["x"]}, {c["y"]}){" [both locked]" if c["both_locked"] else ""}')
    if pr['waived']:
        p(f'  waived, not problems: {len(pr["waived"])} courtyard overlaps inside the control group: ' + ', '.join(f'{c["a"]}/{c["b"]}' for c in pr['waived']))
    for c in pr['off_board']:
        p(f'  off the board: {c["ref"]} pad {c["pad"]} at ({c["x"]}, {c["y"]})')
    for c in pr['in_keepout']:
        p(f'  in a keep-out: {c["ref"]} in "{c["area"]}" at ({c["x"]}, {c["y"]})')
    shown = [o for o in r['other'] if o['type'] not in ('unconnected_items',)]
    if shown:
        p(f'\nother violations on placed parts ({len(shown)}):')
        for o in shown[:60]:
            p(f'  {o["severity"]:7} {o["type"]}: {o["description"]} at ({o["x"]}, {o["y"]}): {"; ".join(o["items"])}')
        if len(shown) > 60:
            p(f'  ... and {len(shown) - 60} more')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--circuit', default=CIRCUIT, help='folder of circuit files (default: hardware/beta/p4/circuit)')
    ap.add_argument('--gxb', default=GXB, help='the GXB footprint library (default: hardware/beta/GXB.pretty)')
    ap.add_argument('--out', default=P4, help='where the board, project and rules go (default: hardware/beta/p4)')
    ap.add_argument('--placement', help='placement file (default: <out>/placement.json)')
    ap.add_argument('--fab-rules', help='fabrication rules (default: <out>/fab-rules.json)')
    ap.add_argument('--date', help='date in the title block (default: today)')
    ap.add_argument('--keep-locked', action='store_true', help='do not refresh locked entries of placement.json when the mechanical design has changed')
    ap.add_argument('--seed-only', action='store_true', help='update placement.json and stop')
    ap.add_argument('--placement-problems', action='store_true', help='print only the placement problems, as JSON')
    ap.add_argument('--no-build', action='store_true', help='with --placement-problems: check the board as it is, do not rebuild')
    ap.add_argument('--pictures', help='folder for front/back SVG and PNG pictures')
    ap.add_argument('--drc-report', help='keep kicad-cli\'s JSON report here')
    a = ap.parse_args()
    out = Path(a.out)
    if a.seed_only:
        lib = Library(a.gxb)
        parts, _, problems = load_circuit(a.circuit)
        seeds, why, seed_problems, _ = seed_placement(parts, lib, block_texts(a.circuit))
        _, notes = update_placement(a.placement or out / 'placement.json', seeds, a.keep_locked)
        print('\n'.join(why + problems + seed_problems + notes))
        return
    if a.placement_problems and a.no_build:
        print(json.dumps(placement_problems(out / f'{NAME}.kicad_pcb', a.circuit, a.gxb), indent=1))
        return
    r = build(a.circuit, a.gxb, out, a.placement, a.fab_rules, a.date, a.keep_locked, drc_report=a.drc_report)
    if a.pictures:
        prl = out / f'{NAME}.kicad_prl'
        had_prl = prl.exists()
        made = pictures(r['pcb'], a.pictures)
        if not had_prl and prl.exists():
            prl.unlink()
        log('pictures: ' + ', '.join(str(m) for m in made))
    if a.placement_problems:
        print_summary(r, sys.stderr)
        print(json.dumps(r['problems'], indent=1))
    else:
        print_summary(r)


if __name__ == '__main__':
    main()
