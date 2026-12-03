#!/usr/bin/env python3
"""The ESP32-P4 beta board's identification, cut into the FRONT solder mask over solid ground copper.

Three lines (LINES), centred, in KiCad's stroke font. They are openings in the matte black mask, not silkscreen,
so they read as gold (ENIG) on black, like the logo on the back. An opening shows whatever copper lies under it,
so the text must stand on the front ground pour and on nothing else: no track, via or pad of any net, no part
or silkscreen over it, and not where a part is laid on the board without a footprint (rule areas that forbid
footprints: the cell, the housing's wall). Those are only known once the board is routed and filled, so this
runs after the stitching vias (tools/build_p4_all.py), on a copy filled by kicad-cli (the filler reached from
Python does not know the board-edge and hole clearances), and writes the text into the real board.

Size: the mask left between two letters must hold. PCBWay's advanced table gives 4.5 mil (0.114 mm) of mask
bridge for black; MIN_WEB is above that, and the run stops if the lettering leaves less (measured on the stroke
font's own segments). At 1.0 mm letters KiCad's spacing left 0.106 mm between capitals and 0.058 mm under the j's
dot; at 1.3 mm with a 0.18 mm stroke it leaves 0.19 mm and 0.130 mm. 1.4 mm letters (0.20 and 0.133 mm with a
0.2 mm stroke) found no place on the ground pour on the board of December 3.

Where: of every place on a 0.25 mm grid where the block fits with MARGIN to spare, the one farthest from
anything it must avoid (ties: the lower, then the more left). No place: the run stops, as for a missing polarity
mark; the build then fails rather than leave the board unnamed.

Run:  python3 tools/mark_p4_id.py --in-place          (tools/build_p4_all.py does, after --stitch)
      python3 tools/mark_p4_id.py --board X --out Y   on a copy
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pcbnew
from shapely.geometry import LineString, box
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
P4 = ROOT / 'hardware/beta/p4'
sys.path.insert(0, str(ROOT / 'tools'))
import route_p4_b as rb                                 # polyset_to_shapely
from build_p4_board import ORIGIN                       # page offset of the board's origin

LINES = ('GLOBAL X CAMERA', 'BETA P4-01', '(c) josh.com 2026')
SIZE, STROKE, PITCH = 1.3, 0.18, 1.7    # mm: character height, stroke (the mask opening's line), line to line
MIN_WEB = 0.12                          # mm of mask left between two openings (letters, the j and its dot, two lines)
MARGIN = 0.3                            # mm from the edge of the ground fill and from any other copper, part or legend
STEP = 0.25                             # mm: search grid
NET = 'GND'

mm, to = pcbnew.FromMM, pcbnew.ToMM


def bbox(item):
    bb = item.GetBoundingBox()
    return box(to(bb.GetLeft()), to(bb.GetTop()), to(bb.GetRight()), to(bb.GetBottom()))


def texts(board, cx, cy):
    """The three lines centred on (cx, cy), not yet added to the board."""
    out = []
    for i, s in enumerate(LINES):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(s)
        t.SetLayer(pcbnew.F_Mask)
        t.SetTextSize(pcbnew.VECTOR2I(mm(SIZE), mm(SIZE)))
        t.SetTextThickness(mm(STROKE))
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
        t.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
        t.SetPosition(pcbnew.VECTOR2I(mm(cx), mm(cy + (i - (len(LINES) - 1) / 2) * PITCH)))
        out.append(t)
    return out


def narrowest_web(scratch):
    """The least mask, in mm, between two separate openings of the lettering. The texts are added to `scratch`
    (KiCad lays out the glyphs only for a text on a board) and left there: use a board that is thrown away."""
    strokes = []
    for t in texts(scratch, 0, 0):
        scratch.Add(t)
        shape = t.GetEffectiveTextShape()               # held: the segments belong to it
        for seg in shape.GetSubshapes():
            g = seg.GetSeg()
            strokes.append(LineString([(to(g.A.x), to(g.A.y)), (to(g.B.x), to(g.B.y))]).buffer(STROKE / 2, quad_segs=8))
    u = unary_union(strokes)
    parts = list(getattr(u, 'geoms', [u]))
    return min(parts[i].distance(parts[j]) for i in range(len(parts)) for j in range(i + 1, len(parts)))


def free_area(filled):
    """Where an opening may go on the filled board: inside the front ground fill, clear of everything else."""
    fill = unary_union([g for z in filled.Zones() if not z.GetIsRuleArea() and z.IsOnLayer(pcbnew.F_Cu) and z.GetNetname() == NET
                        for g in [rb.polyset_to_shapely(z.GetFilledPolysList(pcbnew.F_Cu))] if g is not None])
    avoid = [bbox(t) for t in filled.GetTracks() if t.IsOnLayer(pcbnew.F_Cu) or t.Type() == pcbnew.PCB_VIA_T]
    for fp in filled.GetFootprints():
        avoid += [bbox(p) for p in fp.Pads()]
        avoid += [bbox(g) for g in fp.GraphicalItems() if g.GetLayer() in (pcbnew.F_CrtYd, pcbnew.F_SilkS, pcbnew.F_Mask)]
        avoid += [bbox(t) for t in (fp.Reference(), fp.Value()) if t.IsVisible() and t.GetLayer() == pcbnew.F_SilkS]
    avoid += [bbox(d) for d in filled.GetDrawings() if d.GetLayer() == pcbnew.F_SilkS
              or (d.GetLayer() == pcbnew.F_Mask and d.Type() != pcbnew.PCB_TEXT_T)]   # an earlier run's name is replaced, not avoided
    avoid += [bbox(z) for z in filled.Zones() if z.GetIsRuleArea() and z.GetDoNotAllowFootprints() and z.IsOnLayer(pcbnew.F_Cu)]
    return fill.buffer(-MARGIN).difference(unary_union(avoid).buffer(MARGIN))


def filled_copy(board_path, tmp, who='mark_p4_id'):
    """A copy of the board in the folder `tmp`, its zones filled by kicad-cli, loaded."""
    for name in ('gxb.kicad_pro', 'gxb.kicad_dru'):
        if (board_path.parent / name).exists():
            shutil.copy(board_path.parent / name, tmp / name)
    shutil.copy(board_path, tmp / 'gxb.kicad_pcb')
    r = subprocess.run(['kicad-cli', 'pcb', 'drc', '--refill-zones', '--save-board', '-o', str(tmp / 'drc.rpt'), str(tmp / 'gxb.kicad_pcb')],
                       capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f'{who}: kicad-cli could not fill a copy of the board: {r.stderr[-600:]}')
    return pcbnew.LoadBoard(str(tmp / 'gxb.kicad_pcb'))


def place(board_path, out_path):
    with tempfile.TemporaryDirectory() as tmp:
        filled = filled_copy(board_path, Path(tmp))
        free = free_area(filled)
        web = narrowest_web(filled)                     # after free_area: it leaves its texts on the copy
        if web < MIN_WEB:
            sys.exit(f'mark_p4_id: the lettering leaves {web:.3f} mm of mask between two openings, under {MIN_WEB} mm')
        block = unary_union([bbox(t) for t in texts(filled, 0, 0)])
        x0, y0, x1, y1 = block.bounds
        outline = filled.GetBoardEdgesBoundingBox()
        best = None
        nx = int((to(outline.GetWidth()) - (x1 - x0)) / STEP) + 1
        ny = int((to(outline.GetHeight()) - (y1 - y0)) / STEP) + 1
        for i in range(nx):
            for j in range(ny):
                cx = to(outline.GetLeft()) - x0 + i * STEP
                cy = to(outline.GetTop()) - y0 + j * STEP
                r_ = box(cx + x0, cy + y0, cx + x1, cy + y1)
                if not free.contains(r_):
                    continue
                key = (-round(free.boundary.distance(r_), 3), -round(cy, 3), round(cx, 3))
                if best is None or key < best[0]:
                    best = (key, cx, cy)
    if best is None:
        sys.exit(f'mark_p4_id: no place on the front ground pour takes the {x1 - x0:.1f} x {y1 - y0:.1f} mm identification '
                 f'with {MARGIN} mm to spare')
    (key, cx, cy) = best
    board = pcbnew.LoadBoard(str(board_path))
    for d in list(board.GetDrawings()):                 # a run on a board that already has it replaces it
        if d.GetLayer() == pcbnew.F_Mask and d.Type() == pcbnew.PCB_TEXT_T:
            board.Delete(d)
    for t in texts(board, cx, cy):
        board.Add(t)
    board.Save(str(out_path))
    ox, oy = ORIGIN
    print(f'mark_p4_id: {" / ".join(LINES)}: {x1 - x0:.2f} x {y1 - y0:.2f} mm, centred at ({cx - ox:.2f}, {cy - oy:.2f}) '
          f'in front-view board coordinates, {-key[0] + MARGIN:.2f} mm from the nearest other copper, part or legend; '
          f'narrowest mask web {web:.3f} mm')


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
