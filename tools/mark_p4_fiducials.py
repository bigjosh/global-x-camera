#!/usr/bin/env python3
"""Global fiducials for the ESP32-P4 beta board's assembly, put where the routed board has room for them.

For a machine assembler: they ask for at least two fiducials per board, three preferred (MacroFab's blog,
"Fiducials are fun": 1 to 2 mm of bare copper, 2 to 3 mm of mask opening round it; without them the board is
"only centered by the mechanical stops on the conveyor"); the board has a 0.35 mm pitch connector and a 0.5 mm
pitch LGA. Added on December 3 for a MacroFab order, which was dropped; they stay, harmless for hand assembly. Each is
KiCad's stock Fiducial_1mm_Mask2mm (a 1 mm copper disc, a 2 mm mask opening, 0.6 mm of copper clearance, so no
pour shows in the opening), on the front, marked board-only (no schematic part), out of the parts list and the
placement files, its reference hidden.

Where: like the board's name (tools/mark_p4_id.py), on the front ground pour once the board is routed, so the
router never sees them: of every point on a STEP grid at least EDGE from the outline where a fiducial's courtyard fits inside the free part of
the ground fill (mark_p4_id.free_area: the fill less everything an opening must avoid, with its margin), the two
farthest apart, then the third that makes the largest triangle with them (ties: the lower, then the more left).
It runs after mark_p4_id and keeps clear of its lettering: the lettering needs the one large stretch of pour
there is, a fiducial fits in many places. The run stops if fewer than two fit; a
third is added only if its triangle reaches MIN_AREA (three nearly in a line tell a machine no more than two).

Run:  python3 tools/mark_p4_fiducials.py --in-place        (tools/build_p4_all.py does, after tools/mark_p4_id.py)
      python3 tools/mark_p4_fiducials.py --board X --out Y
"""
import argparse
import itertools
import sys
import tempfile
from pathlib import Path

import pcbnew
from shapely.geometry import MultiPoint, Point, box
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
P4 = ROOT / 'hardware/beta/p4'
sys.path.insert(0, str(ROOT / 'tools'))
import mark_p4_id as mark_id                            # filled_copy, free_area
import build_p4_board as board_tool
from build_p4_board import ORIGIN

LIB = board_tool.STANDARD / 'Fiducial.pretty'      # KiCad's own library, like the board's other stock footprints
NAME = 'Fiducial_1mm_Mask2mm'
COURTYARD_R = 1.25      # mm: the footprint's courtyard circle, which holds its 2 mm opening and 2.2 mm copper clearance
STEP = 0.5              # mm: search grid
EDGE = 4.0              # mm from the board's outline to a fiducial's centre: clear of conveyor clamps and panel tabs (est., no assembler's figure)
MIN_AREA = 100.0        # mm^2: the least triangle the three may make (a 20 mm base with 10 mm height)
PREFIX = 'FID'

mm, to = pcbnew.FromMM, pcbnew.ToMM


def candidates(free, inside):
    x0, y0, x1, y1 = free.bounds
    out = []
    nx, ny = int((x1 - x0) / STEP) + 1, int((y1 - y0) / STEP) + 1
    for i in range(nx):
        for j in range(ny):
            p = (round(x0 + i * STEP, 3), round(y0 + j * STEP, 3))
            if inside.contains(Point(p)) and free.contains(Point(p).buffer(COURTYARD_R, quad_segs=16)):
                out.append(p)
    return out


def choose(points):
    """The two points farthest apart (searched on their convex hull), then the third with the largest triangle."""
    hull = MultiPoint(points).convex_hull
    ring = list(hull.exterior.coords)[:-1] if hull.geom_type == 'Polygon' else list(getattr(hull, 'coords', points))
    on_hull = [p for p in points if (p[0], p[1]) in set(ring)] or points
    key = lambda pr: (-round((pr[0][0] - pr[1][0]) ** 2 + (pr[0][1] - pr[1][1]) ** 2, 6), -pr[0][1], pr[0][0], -pr[1][1], pr[1][0])
    a, b = min(itertools.combinations(sorted(on_hull), 2), key=key)
    area = lambda c: abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2
    c = min(points, key=lambda c: (-round(area(c), 6), -c[1], c[0]))
    return [a, b] + ([c] if area(c) >= MIN_AREA else []), area(c)


def place(board_path, out_path):
    board = pcbnew.LoadBoard(str(board_path))
    for fp in list(board.GetFootprints()):              # a run on a board that has them replaces them
        if fp.GetFPID().GetLibItemName().wx_str() == NAME:
            board.Delete(fp)
    with tempfile.TemporaryDirectory() as tmp:          # the search reads a filled copy; the board itself is written once, at the end
        tmp = Path(tmp)
        bare = tmp / 'src' / 'gxb.kicad_pcb'
        bare.parent.mkdir()
        for name in ('gxb.kicad_pro', 'gxb.kicad_dru'):
            if (Path(board_path).parent / name).exists():
                (bare.parent / name).write_bytes((Path(board_path).parent / name).read_bytes())
        board.Save(str(bare))
        filled = mark_id.filled_copy(bare, tmp, 'mark_p4_fiducials')
        name = [mark_id.bbox(d) for d in filled.GetDrawings() if d.GetLayer() == pcbnew.F_Mask and d.Type() == pcbnew.PCB_TEXT_T]
        free = mark_id.free_area(filled).difference(unary_union(name).buffer(mark_id.MARGIN)) if name else mark_id.free_area(filled)
        bb = filled.GetBoardEdgesBoundingBox()
        inside = box(to(bb.GetLeft()) + EDGE, to(bb.GetTop()) + EDGE, to(bb.GetRight()) - EDGE, to(bb.GetBottom()) - EDGE)
    pts = candidates(free, inside)
    if len(pts) < 2:
        sys.exit(f'mark_p4_fiducials: room for {len(pts)} fiducial(s) on the front ground pour; an assembler asks for at least two')
    chosen, area = choose(pts)
    ox, oy = ORIGIN
    for i, (x, y) in enumerate(chosen, 1):
        fp = pcbnew.FootprintLoad(str(LIB), NAME)
        fp.SetFPID(pcbnew.LIB_ID(LIB.stem, NAME))       # "Fiducial:...", as the board's other stock footprints carry their library
        fp.SetParent(board)
        fp.SetReference(f'{PREFIX}{i}')
        fp.Reference().SetVisible(False)
        fp.SetBoardOnly(True)
        fp.SetExcludedFromBOM(True)
        fp.SetExcludedFromPosFiles(True)
        fp.SetPosition(pcbnew.VECTOR2I(mm(x), mm(y)))
        fp.SetLocked(True)
        board.Add(fp)
    board.Save(str(out_path))
    where = ', '.join(f'{PREFIX}{i} ({x - ox:.2f}, {y - oy:.2f})' for i, (x, y) in enumerate(chosen, 1))
    note = '' if len(chosen) == 3 else f'; no third: the largest triangle would be {area:.0f} mm^2, under {MIN_AREA:.0f}'
    print(f'mark_p4_fiducials: {len(chosen)} fiducials ({NAME}) at {where} in front-view board coordinates, '
          f'from {len(pts)} places with room{note}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--board', type=Path, default=P4 / 'gxb.kicad_pcb')
    ap.add_argument('--out', type=Path)
    ap.add_argument('--in-place', action='store_true', help='write the board it read')
    a = ap.parse_args()
    if not a.in_place and not a.out:
        ap.error('give --out or --in-place')
    place(a.board, a.board if a.in_place else a.out)


if __name__ == '__main__':
    main()
