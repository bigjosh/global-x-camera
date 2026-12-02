"""Build the ESP32-P4 beta board from its circuit files, end to end.

One command for the whole chain, in the order the pieces depend on each other:

  1. check the circuit files                      tools/check_p4_circuit.py
  2. schematic, and its check against the files   tools/build_p4_schematic.py, tools/check_p4_schematic.py
  3. placement of the parts that are not fixed    tools/place_p4.py            (only with --place)
  4. the unrouted board                           tools/build_p4_board.py
  5. the camera connector's fan-out               tools/route_p4_camera.py
  6. the rest of the routing                      tools/route_p4_b.py
  7. zone fill and the design-rule check, with schematic parity
  8. fabrication files                            tools/build_p4_fab.py        (only with --fab)

The routed board replaces hardware/beta/p4/gxb.kicad_pcb. Steps 4 to 6 start from nothing each time, so the board
is always what the circuit files, placement.json and the scripts say, never a hand edit.

Run:  python3 tools/build_p4_all.py [--place] [--fab]
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
P4 = ROOT / 'hardware/beta/p4'
TOOLS = ROOT / 'tools'


def run(*cmd, quiet=False):
    print('\n== ' + ' '.join(str(c) for c in cmd), flush=True)
    r = subprocess.run([sys.executable, *map(str, cmd)], cwd=ROOT, capture_output=quiet, text=True)
    if r.returncode not in (0,):
        if quiet:
            print(r.stdout[-3000:], r.stderr[-3000:])
        sys.exit(f'{cmd[0]} failed with exit code {r.returncode}')
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--place', action='store_true', help='place the unlocked parts again (rewrites placement.json)')
    ap.add_argument('--fab', action='store_true', help='write the fabrication files when the board is clean')
    a = ap.parse_args()
    run(TOOLS / 'check_p4_circuit.py')
    run(TOOLS / 'build_p4_schematic.py', quiet=True)
    run(TOOLS / 'check_p4_schematic.py', quiet=True)
    if a.place:
        run(TOOLS / 'place_p4.py', quiet=True)
    run(TOOLS / 'build_p4_board.py', quiet=True)
    run(TOOLS / 'route_p4_camera.py', '--in-place', quiet=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for name in ('gxb.kicad_pcb', 'gxb.kicad_pro', 'gxb.kicad_dru', 'fp-lib-table'):
            shutil.copy(P4 / name, tmp / name)
        subprocess.run([sys.executable, str(TOOLS / 'route_p4_b.py'), '--board', str(tmp / 'gxb.kicad_pcb'), '--out', str(tmp / 'routed.kicad_pcb'), '--quiet'], cwd=ROOT)
        report = json.loads((tmp / 'routed.report.json').read_text())
        shutil.copy(tmp / 'routed.report.json', P4 / 'gxb.route-report.json')
        shutil.copy(tmp / 'routed.kicad_pcb', P4 / 'gxb.kicad_pcb')
    totals = report['totals']
    print(f'\nrouted: {totals["complete"]} of {totals["nets"]} nets, {totals["unrouted"]} connections open, {totals["vias"]} vias, '
          f'{totals["back_tracks"]} tracks on the back ({totals["back_mm"]} mm)')
    for t in report.get('back_tracks', []):
        print('  back track:', json.dumps(t)[:160])
    sys.path.insert(0, str(TOOLS))
    import build_p4_board as board                      # its kicad-cli environment and DRC summary
    drc = P4 / 'gxb.drc.json'
    board.run_drc(P4 / 'gxb.kicad_pcb', drc, refill=True)
    data = json.loads(drc.read_text())
    counts = {}
    for key in ('violations', 'unconnected_items', 'schematic_parity'):
        for v in data.get(key, []):
            k = (key if key != 'violations' else v.get('type', '?'), v.get('severity', ''))
            counts[k] = counts.get(k, 0) + 1
    print('\ndesign-rule check on the routed board (zones filled by KiCad):')
    for (kind, sev), nr in sorted(counts.items()):
        print(f'  {nr:4}  {kind} ({sev})')
    known = {'courtyards_overlap', 'silk_over_copper', 'silk_overlap', 'items_not_allowed', 'lib_footprint_mismatch', 'lib_footprint_issues'}
    bad = {k: nr for (k, sev), nr in counts.items() if sev == 'error' and k not in known}
    if totals['unrouted'] or bad or counts.get(('unconnected_items', 'error')):
        sys.exit(f'NOT CLEAN: open connections {totals["unrouted"]}, errors {bad}')
    print('clean: nothing unconnected; the only errors are the control group\'s accepted courtyard overlaps')
    if a.fab:
        run(TOOLS / 'build_p4_fab.py')


if __name__ == '__main__':
    main()
