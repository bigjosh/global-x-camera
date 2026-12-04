"""Build the ESP32-P4 beta board from its circuit files, end to end.

One command for the whole chain, in the order the pieces depend on each other:

  1. check the circuit files                      tools/check_p4_circuit.py
  2. schematic, and its check against the files   tools/build_p4_schematic.py, tools/check_p4_schematic.py
  3. placement of the parts that are not fixed    tools/place_p4.py            (only with --place)
  4. the unrouted board                           tools/build_p4_board.py
  5. the camera connector's fan-out               tools/route_p4_camera.py
  6. the supply copper, by rule and locked        tools/route_p4_power.py      (cell trunk, regulator corner, 3.3 V spine)
     and every supply net's loads joined          tools/route_p4_power.py --loads   (at class width, before any signal)
  7. the rest of the routing                      tools/route_p4_b.py
  8. ground stitching vias, where they block nothing   tools/route_p4_power.py --stitch
     and the board's name cut into the front mask     tools/mark_p4_id.py          (over solid ground, once the copper is known)
     and two or three fiducials for assembly          tools/mark_p4_fiducials.py   (on the ground pour, clear of the name)
  9. zone fill and the design-rule check, with schematic parity
 10. the supply checks on the filled board        tools/check_p4_routing.py    (resistances, widths, via counts, keep-outs; into the route report)
 11. fabrication files                            tools/build_p4_fab.py        (only with --fab)
     and the MacroFab package                     tools/build_p4_macrofab.py   (only with --fab)

The routed board replaces hardware/beta/p4/gxb.kicad_pcb. Steps 4 to 8 start from nothing each time, so the board
is always what the circuit files, placement.json and the scripts say, never a hand edit. The build is "clean" only
if nothing is unconnected, the design-rule check has no error but the accepted ones, and every supply check passes.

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
ROUTER_TRIES = (6.0, 4.0, 9.0)        # --short-span of each router run (6.0 is the router's own default)
ROUTER_ATTEMPTS = 8                   # fresh starts per run, each with the nets left over routed first (one to two minutes each)
ROUTER_SECONDS = 3600                 # a limit the router does not reach in that many attempts (see the comment in main)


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
    run(TOOLS / 'route_p4_power.py', '--in-place', quiet=True)
    run(TOOLS / 'route_p4_power.py', '--loads', '--in-place', quiet=True)
    # Which nets the router routes before the plane vias decides a good deal of what follows, and no one setting of
    # that (--short-span) is sure to complete the board: a run that leaves a connection open or a track on the back
    # is tried again with the next setting in ROUTER_TRIES. The first run with nothing open and nothing on the back
    # is taken; failing that, the best of them, and the build then ends "not clean". The router is given a number
    # of fresh attempts (ROUTER_ATTEMPTS) and a time limit it does not reach (ROUTER_SECONDS), so that its result
    # does not depend on the clock. Nor should it depend on KiCad's random identifiers: the router reads the board in
    # an order of its own, numbers the nets by name, and takes DRC's findings by kind and place. Until December 4 it
    # used KiCad's net codes. A KiCad 10 board file names its nets without numbering them, and the loader numbers
    # them in the order they first appear in the file. That order follows the footprints' random identifiers, so
    # every build of the board brought other codes, and codes break ties, order sets and seed the router's
    # shuffles. That is why two builds from the same files on December 3 routed differently (396 and 486 s, 220
    # and 231 vias; the nets that the first two fresh attempts started with were the same, the third's were not).
    # The fix is found by reading the router and the two boards; it has not yet been confirmed by routing one board
    # twice (docs/prototype/NOTES.md, December 4). How long the router takes is not stable under changes to the
    # rules or the placement: the same board took 88 s one morning.
    best = None
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for name in ('gxb.kicad_pcb', 'gxb.kicad_pro', 'gxb.kicad_dru', 'fp-lib-table'):
            shutil.copy(P4 / name, tmp / name)
        for k, span in enumerate(ROUTER_TRIES):
            out = tmp / f'routed{k}.kicad_pcb'
            subprocess.run([sys.executable, str(TOOLS / 'route_p4_b.py'), '--board', str(tmp / 'gxb.kicad_pcb'), '--out', str(out), '--quiet',
                            '--time-limit', str(ROUTER_SECONDS), '--attempts', str(ROUTER_ATTEMPTS), '--short-span', str(span)], cwd=ROOT)
            rep = json.loads(out.with_suffix('.report.json').read_text())
            t = rep['totals']
            open_ = t['unrouted'] + ((rep.get('drc') or {}).get('unconnected_count') or 0)
            print(f'router run {k + 1} (--short-span {span}): {t["complete"]} of {t["nets"]} nets, {t["unrouted"]} connections open, '
                  f'{t["back_tracks"]} tracks on the back, {rep["run_time_s"]} s', flush=True)
            score = (open_, t['back_tracks'])
            if best is None or score < best[0]:
                best = (score, out, rep, span)
            if score == (0, 0):
                break
        _, out, report, span = best
        report['router_runs'] = dict(tried=k + 1, taken=f'--short-span {span}', why='the first run with nothing open and nothing on the back, or the best of the runs')
        (P4 / 'gxb.route-report.json').write_text(json.dumps(report, indent=1))
        shutil.copy(out, P4 / 'gxb.kicad_pcb')
    totals = report['totals']
    print(f'\nrouted: {totals["complete"]} of {totals["nets"]} nets, {totals["unrouted"]} connections open, {totals["vias"]} vias, '
          f'{totals["back_tracks"]} tracks on the back ({totals["back_mm"]} mm)')
    for t in report.get('back_tracks', []):
        print('  back track:', json.dumps(t)[:160])
    run(TOOLS / 'route_p4_power.py', '--stitch', '--in-place', quiet=True)
    run(TOOLS / 'mark_p4_id.py', '--in-place')
    run(TOOLS / 'mark_p4_fiducials.py', '--in-place')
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
    # Errors that are accepted: the control group's courtyard overlaps and the footprint-library notices. "items_not_allowed" (copper in
    # a keep-out: the antenna, the logo, the contact row) was accepted wholesale until December 2 and is not any more: a via in the
    # logo's keep-out is such an error. (KiCad does not report a via in the contact row's keep-out, which is on the back layer only;
    # tools/check_p4_routing.py does.)
    known = {'courtyards_overlap', 'silk_over_copper', 'silk_overlap', 'lib_footprint_mismatch', 'lib_footprint_issues'}
    bad = {k: nr for (k, sev), nr in counts.items() if sev == 'error' and k not in known}
    # A courtyard overlap is accepted only between two parts of the control group (build_p4_board.control_group); any other one
    # is an error like the rest. Holes too close together are only a warning in the project file, and count here as an error:
    # it is the fabricator's figure.
    roles, _ = board.find_roles(board.load_circuit(board.CIRCUIT)[0], board.Library(board.GXB))
    stray = board.summarise_drc(data, P4 / 'gxb.kicad_pcb', (), board.control_group(roles))[1]['courtyard_overlaps']
    if stray:
        bad['courtyards_overlap outside the control group'] = [f'{c["a"]}/{c["b"]}' for c in stray]
    holes = sum(nr for (k, sev), nr in counts.items() if k == 'hole_to_hole')
    if holes:
        bad['hole_to_hole'] = holes
    print('\nsupply checks on the filled board (tools/check_p4_routing.py; figures in gxb.route-report.json, "supply_checks"):', flush=True)
    supply = subprocess.run([sys.executable, str(TOOLS / 'check_p4_routing.py')], cwd=ROOT, stderr=subprocess.DEVNULL)
    if totals['unrouted'] or bad or counts.get(('unconnected_items', 'error')):
        sys.exit(f'NOT CLEAN: open connections {totals["unrouted"]}, errors {bad}')
    if supply.returncode:
        sys.exit('NOT CLEAN: a supply check failed (see above)')
    print('clean: nothing unconnected; the only errors are the control group\'s accepted courtyard overlaps; every supply check passes')
    if a.fab:
        run(TOOLS / 'build_p4_fab.py')
        run(TOOLS / 'build_p4_macrofab.py')


if __name__ == '__main__':
    main()
