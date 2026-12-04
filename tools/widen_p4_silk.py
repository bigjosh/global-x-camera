#!/usr/bin/env python3
"""Widen the ESP32-P4 beta board's footprint silkscreen outlines to PCBWay's 0.15 mm, on the routed board.

KiCad's stock footprints draw their outlines 0.12 mm, under PCBWay's least line (fab-rules.json, "silk_line"); they
would print faint or broken. build_p4_board.widen_silk does the work: each line moves away from its nearer pad as
it widens, and a line that would come nearer a pad opening is left as drawn. It runs here, after routing, like
the board's name and fiducials (tools/mark_p4_id.py, tools/mark_p4_fiducials.py): silkscreen is not copper, so
the routing does not change, and the board in git can be brought up to the rule without a reroute (the router is
not repeatable between builds). A second run finds nothing to widen.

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
    board.Save(str(a.board if a.in_place else a.out))
    print(f'widen_p4_silk: {widened} footprint outlines widened to {line:g} mm, away from their pads'
          + (f'; left as drawn where a wider line would come nearer a pad or other silkscreen: {", ".join(thin)}' if thin else ''))


if __name__ == '__main__':
    main()
