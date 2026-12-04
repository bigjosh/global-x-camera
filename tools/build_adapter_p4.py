#!/usr/bin/env python3
"""The simplest programming adapter for the ESP32-P4 beta board: six spring fingers, a 1.27 mm header, two magnets.

A passive two-layer board, 1.0 mm thick, with no parts but these. It reaches the six gold contacts on the camera's
back (tools/build_contacts_footprint.py) and brings them to a 1 x 6 header for wires. Whatever is wired to the
header must keep the rules in that script's docstring: BOOT to ground only through about 470 ohm, series resistors
in both UART lines, 3.3 V limited to between 500 mA and 1 A, at most 210 mA into BAT+, and never a link between
BAT+ and 3V3. docs/custom-pcb/p4-adapter-study.md has the full study, with a USB adapter and sensing; this is not it.

Board coordinates are the top view, which is also how the camera's back reads with the adapter lying on it, so each
finger's contact point sits on its dot's position as the back reads (pad_centres()). Origin: midway between the
magnets, at ORIGIN on the page.

  Bottom (faces the camera): six Harwin S7231-45R spring fingers (SMT, 1.28 mm free, 0.98 mm working height,
      0.39 N minimum each), soldered on Harwin's recommended layout. A finger is 2.5 mm long and the dots are
      2.2 mm apart both ways, so they cannot lie along a row: each lies across the rows, pointing away from the
      other row, its contact point over its dot. Short bottom tracks to a via beside each finger.
  Magnets: 3 x 2 mm discs glued in unplated 3.2 mm holes at the camera's magnet positions, flush with the top face.
      In a 1.0 mm board they stand 1.0 mm proud of the bottom, which sets the gap between the boards to the fingers'
      working height. Poles: the camera has north out on the left and south out on the right (as the back reads),
      so the adapter takes south toward the camera on the left and north on the right; the silkscreen marks the
      pole that faces UP (away from the camera) at each hole.
  Top: a 1 x 6, 1.27 mm SMD pin header (KiCad's PinHeader_1x06_P1.27mm_Vertical_SMD_Pin1Left), on a part of the
      board that reaches toward and past the camera's bottom edge: over the fingers there is no room for its 6 mm
      of pads and the vias. Pin order GND, BAT+, TX, RX, BOOT, 3V3: BAT+ has ground beside it (a bridge there
      opens the camera's fuse), and 3V3 is at the far end from BAT+. TX and RX are the camera's.

Run:  python3 tools/build_adapter_p4.py          writes hardware/beta/adapter/
"""
import csv
import math
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import build_contacts_footprint as contacts       # the camera's dots and magnets

OUT = ROOT / 'hardware/beta/adapter'
NAME = 'gxa'                                       # file stem
LIB = OUT / 'adapter.pretty'
STANDARD = Path('/usr/share/kicad/footprints')
ORIGIN = (100.0, 100.0)                            # page position of the midpoint between the magnets
THICKNESS = 1.0                                    # mm: sets the gap with 3 x 2 mm magnets (see above)
TITLE = 'GLOBAL X CAMERA  P4 ADAPTER A1'

# Board outline, mm about the origin: the camera's adapter area across (contacts.ADAPTER), down past the camera's
# bottom edge (7.38 mm below the origin) far enough for the header; the overhang is a grip to lift it off.
OUTLINE = (contacts.ADAPTER[0], contacts.ADAPTER[1], contacts.ADAPTER[2], 9.5)
CORNER = 1.5

# Harwin S7231-45R, customer information sheet (drawing S7231-45R, issue 3): body 2.50 x 1.00 mm; recommended PCB
# layout a 0.40 x 1.00 pad at the stop end, 0.30 gap, a 1.20 x 1.00 pad with 0.30 x 0.20 tabs at both sides
# 0.45 from its start; the contact point is 0.60 from the stop end. Footprint frame: contact point at the origin,
# the body along +x from the stop end at x = -0.60.
FINGER = 'Harwin_S7231-45R_SpringContact'
STOP, APEX, LENGTH = 0.0, 0.60, 2.50
SMALL = (0.0, 0.40)                                # pad spans along the body, from the stop end
MAIN = (0.70, 1.90)
TAB_AT, TAB = 0.45, (0.30, 0.20)                   # from the main pad's start; tab size along, across
WIDTH = 1.00

HEADER = 'Connector_PinHeader_1.27mm:PinHeader_1x06_P1.27mm_Vertical_SMD_Pin1Left'
PIN_ORDER = ['GND', 'BAT+', 'CAM_TX', 'CAM_RX', 'BOOT', '3V3']
LABEL = {'GND': 'GND', 'BAT+': 'BAT+', 'CAM_TX': 'TX', 'CAM_RX': 'RX', 'BOOT': 'BOOT', '3V3': '3V3'}
NET_OF = {'GND': 'GND', 'BAT+': 'BAT+', 'TX': 'CAM_TX', 'RX': 'CAM_RX', 'BOOT': 'BOOT', '3V3': '3V3'}   # camera pad name -> net
HEADER_Y = 5.5                                     # header centre below the origin: its upper pads start 2.5 below it
JOG_Y = 2.05                                       # the row where tracks step across to their header pin
VIA_X, VIA_Y = -1.1, 1.2                           # a finger's via: this far across (in the gap left of it) and from the origin's row
VIA, DRILL = 0.6, 0.3
POWER = {'GND', 'BAT+', '3V3'}
TRACK, POWER_TRACK = 0.2, 0.3
CLEARANCE = 0.2
MAGNET_HOLE, MAGNET_KEEPBACK = contacts.MAGNET_HOLE, contacts.MAGNET_KEEPBACK

mm, to = pcbnew.FromMM, pcbnew.ToMM


def at(x, y):
    return pcbnew.VECTOR2I(mm(ORIGIN[0] + x), mm(ORIGIN[1] + y))


def finger_footprint():
    fp = pcbnew.FOOTPRINT(None)
    fp.SetFPID(pcbnew.LIB_ID('adapter', FINGER))
    fp.SetLibDescription('Harwin S7231-45R SMT spring contact, 1.28 mm free height, 0.98 mm working; origin at the contact point')
    fp.SetAttributes(pcbnew.FP_SMD)
    x0 = STOP - APEX

    def pad(cx, sx, sy):
        p = pcbnew.PAD(fp)
        p.SetNumber('1')
        p.SetShape(pcbnew.PAD_SHAPE_RECT)
        p.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
        p.SetLayerSet(p.SMDMask())
        p.SetSize(pcbnew.VECTOR2I(mm(sx), mm(sy)))
        p.SetPosition(pcbnew.VECTOR2I(mm(cx), 0))
        fp.Add(p)
    pad(x0 + sum(SMALL) / 2, SMALL[1] - SMALL[0], WIDTH)
    pad(x0 + sum(MAIN) / 2, MAIN[1] - MAIN[0], WIDTH)
    pad(x0 + MAIN[0] + TAB_AT + TAB[0] / 2, TAB[0], WIDTH + 2 * TAB[1])

    def rect(layer, x_a, y_a, x_b, y_b, w):
        for a, b in (((x_a, y_a), (x_b, y_a)), ((x_b, y_a), (x_b, y_b)), ((x_b, y_b), (x_a, y_b)), ((x_a, y_b), (x_a, y_a))):
            s = pcbnew.PCB_SHAPE(fp)
            s.SetShape(pcbnew.SHAPE_T_SEGMENT)
            s.SetLayer(layer)
            s.SetWidth(mm(w))
            s.SetStart(pcbnew.VECTOR2I(mm(a[0]), mm(a[1])))
            s.SetEnd(pcbnew.VECTOR2I(mm(b[0]), mm(b[1])))
            fp.Add(s)
    rect(pcbnew.F_Fab, x0, -WIDTH / 2, x0 + LENGTH, WIDTH / 2, 0.1)
    rect(pcbnew.F_CrtYd, x0 - 0.15, -WIDTH / 2 - TAB[1] - 0.15, x0 + LENGTH + 0.15, WIDTH / 2 + TAB[1] + 0.15, 0.05)
    fp.Reference().SetVisible(False)
    fp.Value().SetLayer(pcbnew.F_Fab)
    return fp


def outline(board):
    x0, y0, x1, y1 = OUTLINE
    r = CORNER

    def seg(a, b):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetWidth(mm(0.05))
        s.SetStart(at(*a))
        s.SetEnd(at(*b))
        board.Add(s)

    def arc(c, a0):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_ARC)
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetWidth(mm(0.05))
        s.SetCenter(at(*c))
        s.SetStart(at(c[0] + r * math.cos(math.radians(a0)), c[1] + r * math.sin(math.radians(a0))))
        s.SetArcAngleAndEnd(pcbnew.EDA_ANGLE(90, pcbnew.DEGREES_T))
        board.Add(s)
    seg((x0 + r, y0), (x1 - r, y0))
    seg((x1, y0 + r), (x1, y1 - r))
    seg((x1 - r, y1), (x0 + r, y1))
    seg((x0, y1 - r), (x0, y0 + r))
    arc((x1 - r, y0 + r), 270)
    arc((x1 - r, y1 - r), 0)
    arc((x0 + r, y1 - r), 90)
    arc((x0 + r, y0 + r), 180)


def text(board, s, x, y, layer=pcbnew.F_SilkS, size=0.8, line=0.15, angle=0):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(s)
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    t.SetTextThickness(mm(line))
    t.SetPosition(at(x, y))
    t.SetTextAngleDegrees(angle)
    if layer == pcbnew.B_SilkS:
        t.SetMirrored(True)
    board.Add(t)
    return t


def track(board, net, points, layer):
    for a, b in zip(points, points[1:]):
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(at(*a))
        t.SetEnd(at(*b))
        t.SetWidth(mm(POWER_TRACK if net.GetNetname() in POWER else TRACK))
        t.SetLayer(layer)
        t.SetNet(net)
        board.Add(t)


def build():
    board = pcbnew.BOARD()
    ds = board.GetDesignSettings()
    ds.SetCopperLayerCount(2)
    ds.SetBoardThickness(mm(THICKNESS))
    ds.m_MinClearance = mm(CLEARANCE)
    ds.m_TrackMinWidth = mm(TRACK)
    ds.m_ViasMinSize = mm(VIA)
    ds.m_MinThroughDrill = mm(DRILL)
    ds.m_CopperEdgeClearance = mm(0.3)
    ds.m_HoleClearance = mm(0.25)
    ds.m_SilkClearance = mm(0.15)
    ds.SetAuxOrigin(at(OUTLINE[0], OUTLINE[3]))           # drill and position files from the lower left corner
    nets = {}
    for name in PIN_ORDER:
        n = pcbnew.NETINFO_ITEM(board, name)
        board.Add(n)
        nets[name] = n
    outline(board)

    finger = finger_footprint()
    LIB.mkdir(parents=True, exist_ok=True)
    pcbnew.PCB_IO_KICAD_SEXPR().FootprintSave(str(LIB), finger)       # pcbnew.FootprintSave finds no plugin here
    vias = {}
    for num, pad_name, _, col, row in contacts.PADS:
        cx, cy = contacts.pad_centres()[num]
        fp = pcbnew.FootprintLoad(str(LIB), FINGER)
        fp.SetFPID(pcbnew.LIB_ID('adapter', FINGER))
        fp.SetReference(f'K{num}')
        fp.SetValue('S7231-45R')
        fp.SetPosition(at(cx, cy))
        fp.SetOrientationDegrees(90 if row < 0 else -90)   # top row's body runs up, the bottom row's down, away from each other
        board.Add(fp)
        fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        net = nets[NET_OF[pad_name]]
        for p in fp.Pads():
            p.SetNet(net)
        main = max(fp.Pads(), key=lambda p: p.GetSize().x * p.GetSize().y)
        mx, my = to(main.GetPosition().x) - ORIGIN[0], to(main.GetPosition().y) - ORIGIN[1]
        assert fp.IsFlipped() and abs(mx - cx) < 1e-3 and abs(abs(my - cy) - (sum(MAIN) / 2 - APEX)) < 1e-3 and abs(my) > abs(cy), \
            f'finger K{num} is not laid out as intended: main pad at ({mx:.3f}, {my:.3f}) for a dot at ({cx}, {cy})'
        v = (cx + VIA_X, VIA_Y * (1 if row > 0 else -1))
        via = pcbnew.PCB_VIA(board)
        via.SetPosition(at(*v))
        via.SetWidth(mm(VIA))
        via.SetDrill(mm(DRILL))
        via.SetNet(net)
        board.Add(via)
        track(board, net, [v, (mx, my)], pcbnew.B_Cu)
        small = min(fp.Pads(), key=lambda p: p.GetSize().x * p.GetSize().y)    # the stop end's pad: the finger joins it, KiCad needs copper
        track(board, net, [(to(small.GetPosition().x) - ORIGIN[0], to(small.GetPosition().y) - ORIGIN[1]), (mx, my)], pcbnew.B_Cu)
        vias[NET_OF[pad_name]] = v

    for pole, (x, y) in contacts.magnet_centres():
        fp = pcbnew.FOOTPRINT(board)
        fp.SetFPID(pcbnew.LIB_ID('adapter', 'MagnetHole_D3.2mm'))
        fp.SetReference(f'MAG{1 if x < 0 else 2}')
        fp.SetValue('magnet 3x2 mm')
        fp.Reference().SetVisible(False)
        fp.Value().SetLayer(pcbnew.F_Fab)
        p = pcbnew.PAD(fp)
        p.SetNumber('')
        p.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
        p.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
        p.SetSize(pcbnew.VECTOR2I(mm(MAGNET_HOLE), mm(MAGNET_HOLE)))
        p.SetDrillSize(pcbnew.VECTOR2I(mm(MAGNET_HOLE), mm(MAGNET_HOLE)))
        p.SetLayerSet(p.UnplatedHoleMask())
        fp.Add(p)
        fp.SetPosition(at(x, y))
        fp.SetBoardOnly(True)
        fp.SetExcludedFromBOM(True)
        fp.SetExcludedFromPosFiles(True)
        board.Add(fp)
        up = 'N' if pole == 'N' else 'S'                   # camera N out on the left: adapter S down, so N up; and the reverse
        text(board, f'{up} UP', x, MAGNET_HOLE / 2 + 0.9)

    lib, _, name = HEADER.partition(':')
    hdr = pcbnew.FootprintLoad(str(STANDARD / f'{lib}.pretty'), name)
    hdr.SetFPID(pcbnew.LIB_ID(lib, name))
    hdr.SetReference('J1')
    hdr.SetValue('1x6 1.27mm SMD')
    hdr.Reference().SetVisible(False)
    lane_of = {n: vias[n][0] + (0 if vias[n][1] > 0 else contacts.PITCH / 2) for n in PIN_ORDER}   # top row's tracks step right first
    lanes = [lane_of[n] for n in PIN_ORDER]
    assert lanes == sorted(lanes), 'the header order does not match the left-to-right order of the tracks: they would cross'
    hx = (lanes[0] + lanes[-1]) / 2
    hdr.SetPosition(at(hx, HEADER_Y))
    hdr.SetOrientationDegrees(90)
    board.Add(hdr)
    pads = sorted(hdr.Pads(), key=lambda p: int(p.GetNumber()))
    xs = [to(p.GetPosition().x) - ORIGIN[0] for p in pads]
    assert xs == sorted(xs), 'header pin 1 is not at the left'
    for pin, (p, net_name) in enumerate(zip(pads, PIN_ORDER), 1):
        net = nets[net_name]
        p.SetNet(net)
        px, py = to(p.GetPosition().x) - ORIGIN[0], to(p.GetPosition().y) - ORIGIN[1]
        vx, vy = vias[net_name]
        lane = lanes[pin - 1]
        route = [(vx, vy)] + ([(lane, vy)] if lane != vx else []) + [(lane, JOG_Y), (px, JOG_Y), (px, py)]
        track(board, net, route, pcbnew.F_Cu)
        legend = text(board, f'{pin} {LABEL[net_name]}', 3.4, 3.8 + (pin - 1) * 1.05)    # the header's pins, right of it
        legend.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)

    for i, s in enumerate(('GLOBAL X P4 ADAPTER A1', 'CAMERA SIDE')):                  # the top has no room for a name
        text(board, s, -1.1, 5.4 + i * 1.6, layer=pcbnew.B_SilkS)
    return board


def cli(*args):
    r = subprocess.run(['kicad-cli', *map(str, args)], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f'kicad-cli {" ".join(map(str, args[:3]))} failed: {r.stdout[-600:]} {r.stderr[-600:]}')
    return r


def fab(pcb):
    fabdir = OUT / 'fab'
    if fabdir.exists():
        shutil.rmtree(fabdir)
    (fabdir / 'gerbers').mkdir(parents=True)
    layers = ['F.Cu', 'B.Cu', 'F.Mask', 'B.Mask', 'F.Paste', 'B.Paste', 'F.SilkS', 'B.SilkS', 'Edge.Cuts']
    cli('pcb', 'export', 'gerbers', '--layers', ','.join(layers), '--use-drill-file-origin', '--no-protel-ext',
        '-o', str(fabdir / 'gerbers') + '/', pcb)
    cli('pcb', 'export', 'drill', '--format', 'excellon', '--excellon-units', 'mm', '--excellon-separate-th',
        '--drill-origin', 'plot', '-o', str(fabdir / 'gerbers') + '/', pcb)
    for side in ('front', 'back'):
        cli('pcb', 'export', 'pos', '--format', 'csv', '--units', 'mm', '--side', side, '--use-drill-file-origin',
            '-o', fabdir / f'{NAME}-pos-{side}.csv', pcb)
    with open(fabdir / f'{NAME}-bom.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['Refs', 'Qty', 'Part', 'Side', 'Note'])
        w.writerow(['K1-K6', 6, 'Harwin S7231-45R', 'bottom', 'SMT spring contact; recommended layout of drawing S7231-45R'])
        w.writerow(['J1', 1, '1x6 1.27 mm SMD pin header, alternating pads (KiCad PinHeader_1x06_P1.27mm_Vertical_SMD_Pin1Left)', 'top',
                    'any header matching that footprint; part number not chosen'])
        w.writerow(['MAG1, MAG2', 2, 'NdFeB disc 3 x 2 mm, axially magnetised (e.g. supermagnete S-03-02-N)', 'holes',
                    'glued flush with the top face; poles as marked: N UP at left, S UP at right (top view)'])
    zpath = fabdir / f'{NAME}-pcbway.zip'
    with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
        for g in sorted((fabdir / 'gerbers').iterdir()):
            z.write(g, g.name)
    for side in ('top', 'bottom'):
        subprocess.run(['kicad-cli', 'pcb', 'render', '--side', side, '--width', '1600', '--height', '1200', '--quality', 'basic',
                        '-o', str(fabdir / f'{NAME}-3d-{side}.png'), str(pcb)], capture_output=True, text=True)
    cli('pcb', 'export', 'svg', '--layers', 'F.Cu,F.SilkS,F.Mask,Edge.Cuts', '--mode-single', '--exclude-drawing-sheet', '--fit-page-to-board',
        '-o', fabdir / f'{NAME}-top.svg', pcb)
    cli('pcb', 'export', 'svg', '--layers', 'B.Cu,B.SilkS,B.Mask,Edge.Cuts', '--mode-single', '--exclude-drawing-sheet', '--fit-page-to-board',
        '--mirror', '-o', fabdir / f'{NAME}-bottom-mirrored.svg', pcb)
    return zpath


def drc(pcb):
    import json
    rpt = OUT / 'fab' / f'{NAME}-drc.json'
    cli('pcb', 'drc', '--format', 'json', '--severity-all', '-o', rpt, pcb)
    d = json.loads(rpt.read_text())
    bad = [v for v in d['violations'] if v['type'] not in ('lib_footprint_issues', 'lib_footprint_mismatch')]
    return bad, d.get('unconnected_items', [])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    board = build()
    pcb = OUT / f'{NAME}.kicad_pcb'
    board.Save(str(pcb))
    zpath = fab(pcb)
    bad, open_ = drc(pcb)
    for v in bad:
        print(f'  DRC {v["severity"]}: {v["type"]}: {v["description"]} ({"; ".join(i["description"] for i in v.get("items", []))})')
    x0, y0, x1, y1 = OUTLINE
    print(f'{pcb.relative_to(ROOT)}: {x1 - x0:.1f} x {y1 - y0:.1f} mm, {THICKNESS} mm, two layers; '
          f'{len(bad)} rule findings, {len(open_)} unconnected; {zpath.relative_to(ROOT)}')
    if bad or open_:
        sys.exit(1)


if __name__ == '__main__':
    main()
