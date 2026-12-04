#!/usr/bin/env python3
"""Silkscreen work on the routed ESP32-P4 beta board: outlines widened to PCBWay's 0.15 mm, and the TP104 warning.

KiCad's stock footprints draw their outlines 0.12 mm, under PCBWay's least line (fab-rules.json, "silk_line"); they
would print faint or broken. build_p4_board.widen_silk does the work: each line moves away from its nearer pad as
it widens, and a line that would come nearer a pad opening is left as drawn. It runs here, after routing, like
the board's name and fiducials (tools/mark_p4_id.py, tools/mark_p4_fiducials.py): silkscreen is not copper, so
the routing does not change, and the board in git can be brought up to the rule without a reroute (the router is
not repeatable between builds). A second run finds nothing to widen.

It also prints "x10" centred PROBE_AT above TP104, the latch P-FET's gate pad: a 1 megohm probe there can turn the
FET on (power.json, TP104), so only a x10 probe may touch it; ASSEMBLY-NOTES says what the mark means. "x10" is
the longest text that fits there with TP104 clearly its nearest pad (TP101 is 2.2 mm away). The run stops if
the mark would come within MARK_GAP of a pad opening or other silkscreen, or nearer another pad than TP104. It
is added once: a second run finds it.

Run:  python3 tools/widen_p4_silk.py --in-place        (tools/build_p4_all.py does, after tools/mark_p4_fiducials.py)
      python3 tools/widen_p4_silk.py --board X --out Y
"""
import argparse
import json
import sys
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parents[1]
P4 = ROOT / 'hardware/beta/p4'
sys.path.insert(0, str(ROOT / 'tools'))
import build_p4_board as board_tool

PROBE_PAD, PROBE_TEXT, PROBE_AT = 'TP104', 'x10', (0.0, -1.5)   # mm from the pad's centre, front view
MARK_GAP = 0.2                                     # mm: least gap from the mark to a pad opening or other silkscreen


def probe_mark(board):
    """The "x10" warning above TP104. Returns a line for the log."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    mm, to = pcbnew.FromMM, pcbnew.ToMM
    for d in board.GetDrawings():
        if isinstance(d, pcbnew.PCB_TEXT) and d.GetLayer() == pcbnew.F_SilkS and d.GetText() == PROBE_TEXT:
            return f'"{PROBE_TEXT}" at {PROBE_PAD}: already there'

    def poly(item, layer):
        ps = pcbnew.SHAPE_POLY_SET()
        item.TransformShapeToPolygon(ps, layer, 0, mm(0.002), pcbnew.ERROR_INSIDE)
        return unary_union([Polygon([(to(o.CPoint(j).x), to(o.CPoint(j).y)) for j in range(o.PointCount())])
                            for o in (ps.Outline(i) for i in range(ps.OutlineCount())) if o.PointCount() > 2])
    pads = {(fp.GetReference(), p.GetNumber()): poly(p, pcbnew.F_Mask) for fp in board.GetFootprints() for p in fp.Pads() if p.IsOnLayer(pcbnew.F_Mask)}
    silk = [poly(g, pcbnew.F_SilkS) for fp in board.GetFootprints() for g in fp.GraphicalItems() if g.GetLayer() == pcbnew.F_SilkS]
    silk += [poly(f, pcbnew.F_SilkS) for fp in board.GetFootprints() for f in fp.GetFields() if f.GetLayer() == pcbnew.F_SilkS and f.IsVisible()]
    silk += [poly(d, pcbnew.F_SilkS) for d in board.GetDrawings() if d.GetLayer() == pcbnew.F_SilkS]
    masks = [poly(d, pcbnew.F_Mask) for d in board.GetDrawings() if d.GetLayer() == pcbnew.F_Mask]     # the board's name
    pad = board.FindFootprintByReference(PROBE_PAD).Pads()[0]
    t = pcbnew.PCB_TEXT(board)
    t.SetText(PROBE_TEXT)
    t.SetLayer(pcbnew.F_SilkS)
    t.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))        # PCBWay's least text (fab-rules.json)
    t.SetTextThickness(mm(0.15))
    t.SetPosition(pcbnew.VECTOR2I(pad.GetPosition().x + mm(PROBE_AT[0]), pad.GetPosition().y + mm(PROBE_AT[1])))
    ink = poly(t, pcbnew.F_SilkS)
    gap = min(ink.distance(g) for g in list(pads.values()) + silk + masks)
    own = ink.centroid.distance(pads[(PROBE_PAD, pad.GetNumber())])
    other = min(ink.centroid.distance(g) for k, g in pads.items() if k != (PROBE_PAD, pad.GetNumber()))
    if gap < MARK_GAP or other < own + 1.0:
        sys.exit(f'widen_p4_silk: "{PROBE_TEXT}" does not fit at {PROBE_PAD} any more ({gap:.2f} mm from a pad or silkscreen; '
                 f'{other - own:.2f} mm nearer {PROBE_PAD} than any other pad): place it again')
    board.Add(t)
    return f'"{PROBE_TEXT}" at {PROBE_PAD}: {gap:.2f} mm from the nearest opening or silkscreen'


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--board', type=Path, default=P4 / 'gxb.kicad_pcb')
    ap.add_argument('--out', type=Path)
    ap.add_argument('--in-place', action='store_true', help='write the board it read')
    a = ap.parse_args()
    if not a.in_place and not a.out:
        ap.error('give --out or --in-place')
    line = json.loads((P4 / 'fab-rules.json').read_text())['design_rules']['silk_line']
    board = pcbnew.LoadBoard(str(a.board))
    widened, thin = board_tool.widen_silk(board, line)
    mark = probe_mark(board)
    board.Save(str(a.board if a.in_place else a.out))
    print(f'widen_p4_silk: {widened} footprint outlines widened to {line:g} mm, away from their pads'
          + (f'; left as drawn where a wider line would come nearer a pad or other silkscreen: {", ".join(thin)}' if thin else '') + f'; {mark}')


if __name__ == '__main__':
    main()
