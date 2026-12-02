"""Fabrication files for the ESP32-P4 beta board, from the finished board file.

Reads hardware/beta/p4/gxb.kicad_pcb (written by tools/build_p4_board.py and routed by tools/route_p4.py) and
the circuit files, and writes hardware/beta/p4/fab/:

  gerbers/                 one Gerber X2 file per layer: four copper layers, both masks, both pastes, both
                           silkscreens, the board outline; and KiCad's job file
  drill/                   Excellon drill files, plated and non-plated holes separately, with a PDF drill map
  gxb-pos-front.csv        position file for the parts side (every part is on the front)
  gxb-bom.csv              parts list from the circuit files: grouped by value, part number and footprint, with
                           quantities for one board and for ten; fitted parts and unfitted footprints apart
  pdf/                     a PDF plot of each layer
  gxb-front.svg/.png, gxb-back.svg/.png, gxb-front-back.png     pictures; the back is mirrored, as it is seen
  gxb-3d-top.png, gxb-3d-bottom.png                             3D renders, if kicad-cli can render here
  ORDER-NOTES.txt          what to ask the fabricator for
  gxb-beta-p4-r1-fab.zip   the Gerbers, the drill files and the notes, for upload

kicad-cli does every export it has a command for. The parts list is this script's own, because the circuit
files and not the board hold the part numbers. The script also checks what the order depends on: nothing on the
back silkscreen, and the logo's openings in the back mask exactly as the logo footprint draws them (a mask
setting that reshaped them would change the count).

Coordinates in the Gerber, drill and position files are measured from the board's top-left corner (the
auxiliary origin that build_p4_board.py sets), so they match hardware/beta/p4/README.md's board coordinates.

Run:  python3 tools/build_p4_fab.py [--board FILE] [--circuit DIR] [--out DIR]
"""
import argparse
import json
import csv
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_contacts_footprint as contacts  # the contact row's gold artwork
import build_p4_board as board_tool          # the circuit loader, kicad-cli's environment, the SVG to PNG helper
import build_logo_footprint as logo

P4 = board_tool.P4
BOARD = P4 / f'{board_tool.NAME}.kicad_pcb'
OUT = P4 / 'fab'
ZIP_NAME = 'gxb-beta-p4-r1-fab.zip'
COPPER = ['F.Cu', 'In1.Cu', 'In2.Cu', 'B.Cu']
LAYERS = COPPER + ['F.Mask', 'B.Mask', 'F.Paste', 'B.Paste', 'F.SilkS', 'B.SilkS', 'Edge.Cuts']
BOARDS = 10                                  # the second quantity column of the parts list


def cli(*args):
    r = board_tool.run(['kicad-cli'] + list(args))
    if r.returncode != 0:
        raise RuntimeError(f'kicad-cli {" ".join(str(a) for a in args[:3])} failed ({r.returncode}): {r.stdout[-600:]} {r.stderr[-600:]}')
    return r


def fresh(folder):
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    return folder


def gerbers(board, out):
    folder = fresh(out / 'gerbers')
    # The mask is not subtracted from the silkscreen: that would draw the logo's openings into the back
    # silkscreen file as clearing regions, and the back silkscreen must be plainly empty.
    cli('pcb', 'export', 'gerbers', '--layers', ','.join(LAYERS), '--use-drill-file-origin', '--no-protel-ext',
        '-o', str(folder) + '/', board)
    files = sorted(folder.glob('*.gbr'))
    missing = [layer for layer in LAYERS if not any(layer.replace('.', '_').replace('SilkS', 'Silkscreen') in f.name for f in files)]
    assert not missing, f'no Gerber for {missing}'
    for f in files:
        assert '%TF.' in f.read_text()[:4000], f'{f.name} is not Gerber X2 (no file attributes)'
    return files


def drill(board, out):
    folder = fresh(out / 'drill')
    cli('pcb', 'export', 'drill', '--format', 'excellon', '--excellon-units', 'mm', '--excellon-separate-th',
        '--drill-origin', 'plot', '--generate-map', '--map-format', 'pdf', '-o', str(folder) + '/', board)
    return sorted(folder.iterdir())


def positions(board, out):
    path = out / 'gxb-pos-front.csv'
    cli('pcb', 'export', 'pos', '--format', 'csv', '--units', 'mm', '--side', 'front', '--use-drill-file-origin',
        '--exclude-dnp', '-o', path, board)
    return path


def parts_list(circuit, out):
    """Grouped by value, part number and footprint. Fitted parts first, unfitted footprints after."""
    parts, _, problems = board_tool.load_circuit(circuit)
    groups = {}
    for ref in sorted(parts, key=board_tool.ref_key):
        p = parts[ref]
        key = (p.get('fit', True) is not False, str(p.get('value', '')), str(p.get('mpn') or ''), p.get('footprint', ''))
        g = groups.setdefault(key, dict(refs=[], manufacturer=str(p.get('manufacturer') or ''), description=str(p.get('description') or '')))
        g['refs'].append(ref)
    path = out / 'gxb-bom.csv'
    counts = {}
    with path.open('w', newline='') as f:
        w = csv.writer(f)
        for fitted, title in ((True, 'FITTED PARTS'), (False, 'UNFITTED FOOTPRINTS (on the board, no part)')):
            w.writerow([title])
            w.writerow(['Qty per board', f'Qty for {BOARDS} boards', 'References', 'Value', 'MPN', 'Manufacturer', 'Footprint', 'Description'])
            rows = [(k, g) for k, g in groups.items() if k[0] == fitted]
            rows.sort(key=lambda kg: board_tool.ref_key(kg[1]['refs'][0]))
            for (_, value, mpn, footprint), g in rows:
                n = len(g['refs'])
                w.writerow([n, n * BOARDS, ' '.join(g['refs']), value, mpn, g['manufacturer'], footprint, g['description']])
            counts[fitted] = (len(rows), sum(len(g['refs']) for _, g in rows))
            w.writerow([])
    no_mpn = sorted((g['refs'][0] for k, g in groups.items() if k[0] and not k[2]), key=board_tool.ref_key)
    return path, counts, problems, no_mpn


def pdfs(board, out):
    folder = fresh(out / 'pdf')
    made = []
    for layer in LAYERS[:-1] + ['F.Fab', 'Dwgs.User']:
        path = folder / f'gxb-{layer.replace(".", "_")}.pdf'
        cli('pcb', 'export', 'pdf', '--mode-single', '--layers', f'{layer},Edge.Cuts', '--black-and-white',
            '--include-border-title', '-o', path, board)
        made.append(path)
    return made


def pictures(board, out):
    made = []
    for name, layers, mirror in (('front', board_tool.FRONT_LAYERS, False), ('back', board_tool.BACK_LAYERS, True)):
        svg = board_tool.export_svg(board, out / f'gxb-{name}.svg', layers, mirror)
        made.append(svg)
        if board_tool.svg_to_png(svg, out / f'gxb-{name}.png', background='#101418'):
            made.append(out / f'gxb-{name}.png')
    # Both faces in one picture: front on the left, back (mirrored, as the user sees it) on the right.
    both = out / 'gxb-front-back.svg'
    parts = []
    for i, name in enumerate(('front', 'back')):
        text = (out / f'gxb-{name}.svg').read_text()
        text = re.sub(r'<\?xml[^>]*\?>|<!DOCTYPE[^>]*>', '', text)
        box = re.search(r'viewBox="([^"]+)"', text).group(1).split()
        w, h = float(box[2]), float(box[3])
        inner = re.sub(r'<svg[^>]*>', f'<svg x="{i * (w + 6) + 3}" y="9" width="{w}" height="{h}" viewBox="{" ".join(box)}">', text, count=1)
        label = 'Front (parts side)' if name == 'front' else 'Back (user side), mirrored as it is seen'
        parts.append(f'<text x="{i * (w + 6) + 3}" y="6" font-size="3.5" fill="#e6e6e6" font-family="Helvetica, Arial, sans-serif">{label}</text>' + inner)
    both.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 {2 * w + 12} {h + 12}" '
                    f'width="{2 * w + 12}mm" height="{h + 12}mm"><rect width="100%" height="100%" fill="#101418"/>' + ''.join(parts) + '</svg>\n')
    made.append(both)
    if board_tool.svg_to_png(both, out / 'gxb-front-back.png', width=3600, background='#101418'):
        made.append(out / 'gxb-front-back.png')
    return made


def renders(board, out):
    """3D pictures of both faces. kicad-cli's renderer is tried as it is, then under a virtual display."""
    made, notes = [], []
    for side, name in (('top', 'gxb-3d-top.png'), ('bottom', 'gxb-3d-bottom.png')):
        path = out / name
        if path.exists():
            path.unlink()
        args = ['kicad-cli', 'pcb', 'render', '--side', side, '--width', '2400', '--height', '1600', '--quality', 'basic',
                '--background', 'opaque', '--use-board-stackup-colors', '-o', path, board]
        for how, cmd in (('directly', args), ('under xvfb-run', ['xvfb-run', '-a'] + args)):
            if how != 'directly' and not shutil.which('xvfb-run'):
                continue
            try:
                r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, env=board_tool.kicad_env(), timeout=600)
            except subprocess.TimeoutExpired:
                notes.append(f'{name}: render {how} timed out')
                continue
            if r.returncode == 0 and path.exists() and path.stat().st_size > 10000:
                made.append(path)
                notes.append(f'{name}: rendered {how}')
                break
            notes.append(f'{name}: render {how} failed ({(r.stderr or r.stdout).strip().splitlines()[-1][:160] if (r.stderr or r.stdout).strip() else r.returncode})')
    return made, notes


def checks(gerber_files, circuit):
    """What the order depends on."""
    notes = []
    by = {f.name: f.read_text() for f in gerber_files}
    parts = board_tool.load_circuit(circuit)[0]
    unfitted = {ref for ref, part in parts.items() if part.get('fit', True) is False}
    pasted = set(re.findall(r'%TO\.C,([^*]+)\*%', next(text for name, text in by.items() if 'F_Paste' in name)))
    assert not (pasted & unfitted), f'the paste Gerber has openings for unfitted footprints: {sorted(pasted & unfitted)}'
    notes.append(f'front paste Gerber: openings for {len(pasted)} fitted parts, none for the {len(unfitted)} unfitted footprints')
    back_silk = next(text for name, text in by.items() if 'B_Silk' in name)
    draws = len(re.findall(r'D0[123]\*', back_silk))
    assert draws == 0, f'the back silkscreen is not empty ({draws} draw or flash commands)'
    notes.append('back silkscreen Gerber: empty, as required')
    back_mask = next(text for name, text in by.items() if 'B_Mask' in name)
    regions, want = back_mask.count('G36*'), len(logo.polygons()) + len(contacts.artwork()[0])
    assert regions == want, f'the back mask has {regions} filled regions; the logo and the contact row draw {want}'
    notes.append(f'back mask Gerber: {regions} filled regions: the logo\'s letters and the contact row\'s outline and collar, and nothing else')
    return notes


ORDER_NOTES = '''Global X camera, ESP32-P4 beta board, revision beta-p4 r1
Generated by tools/build_p4_fab.py. Nothing here has been checked against parts in hand.

Board:            85.60 x 53.98 mm, corners R{r:g}, one board per piece
Layers:           4 (F.Cu, In1.Cu, In2.Cu, B.Cu), finished thickness 1.6 mm
Stack-up:         as in the board file's setup; outer copper 35 um, inner 17.5 um unless the fabricator's standard differs
Solder mask:      MATTE BLACK, both sides
Surface finish:   ENIG (the gold is the colour of the lettering on the back)
Silkscreen:       white, FRONT ONLY. The back has no silkscreen.
Stencil:          front only. The paste file has no openings for the unfitted (DNP) footprints.
Vias:             0.3 mm drill, 0.6 mm pad, tented both sides (covered, not plugged)
Minimum track/gap: see the board's design rules ({track:g} / {gap:g} mm used)
Internal cut-outs: one slot (camera), milled; inside corners R0.5
Unplated holes:   see the NPTH drill file (two dial windows, one LED window)
Impedance:        the CSI pairs are drawn for 100 ohm differential on F.Cu over In1.Cu; say so if impedance control is ordered

PLEASE DO NOT ADD ANY ORDER NUMBER, DATE CODE OR OTHER MARKING ON THE BACK (BOTTOM) SIDE.
The back is the visible face of the product. If a marking is required, place it on the FRONT (top) side,
or omit it ("remove order number" / "specify a location": front side only).

The lettering on the back is made by openings in the bottom solder mask over the copper pour. Do not
modify, thicken or remove these mask openings, and do not add mask web or "mask bridge" corrections there.

Files:
{files}
'''


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--board', default=BOARD, help='the finished board (default: hardware/beta/p4/gxb.kicad_pcb)')
    ap.add_argument('--circuit', default=board_tool.CIRCUIT, help='folder of circuit files')
    ap.add_argument('--out', default=OUT, help='output folder (default: hardware/beta/p4/fab)')
    ap.add_argument('--no-render', action='store_true', help='skip the 3D renders')
    a = ap.parse_args()
    board, out = Path(a.board), Path(a.out)
    if not board.exists():
        sys.exit(f'{board} does not exist: run tools/build_p4_board.py first')
    out.mkdir(parents=True, exist_ok=True)
    prl = board.with_suffix('.kicad_prl')
    had_prl = prl.exists()

    g = gerbers(board, out)
    d = drill(board, out)
    pos = positions(board, out)
    bom, counts, problems, no_mpn = parts_list(a.circuit, out)
    notes = checks(g, a.circuit)
    plots = pdfs(board, out)
    pics = pictures(board, out)
    r, render_notes = ([], ['3D renders skipped']) if a.no_render else renders(board, out)

    rules, _ = board_tool.load_rules(board.parent / 'fab-rules.json')
    listing = '\n'.join(f'  {p.relative_to(out)}' for p in g + d)
    notes_text = ORDER_NOTES.format(r=board_tool.CORNER_R, track=rules['signal_track'], gap=rules['clearance'], files=listing)
    fab_rules = board.parent / 'fab-rules.json'
    if fab_rules.exists():                                   # the researched order: form options and the note to paste
        order = json.loads(fab_rules.read_text()).get('order', {})
        notes_text = (f'Global X camera, ESP32-P4 beta board, revision beta-p4 r1\n'
                      f'Generated by tools/build_p4_fab.py from hardware/beta/p4/fab-rules.json. Nothing here has been checked against parts in hand.\n\n'
                      f'Fabricator: {order.get("fabricator", "")}\n\nOrder form options:\n'
                      + ''.join(f'  {k}: {v}\n' for k, v in order.get('options', {}).items())
                      + '\nText for "Other special request":\n\n' + order.get('note_text', '') + '\n\nFiles:\n' + listing + '\n')
    (out / 'ORDER-NOTES.txt').write_text(notes_text)
    zip_path = out / ZIP_NAME
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in g + [p for p in d if p.suffix != '.pdf'] + [out / 'ORDER-NOTES.txt']:
            z.write(p, p.name)
    if not had_prl and prl.exists():
        prl.unlink()

    print(f'{out}:')
    print(f'  {len(g)} Gerber X2 files and the job file in gerbers/')
    print(f'  drill: {", ".join(p.name for p in d)}')
    print(f'  {pos.name}: {max(sum(1 for _ in pos.open()) - 1, 0)} fitted parts placed on the front')
    print(f'  {bom.name}: {counts[True][1]} fitted parts in {counts[True][0]} lines, {counts[False][1]} unfitted footprints in {counts[False][0]} lines')
    if no_mpn:
        print(f'  fitted parts with no part number in the circuit files (first reference of each line): {" ".join(no_mpn)}')
    print(f'  {len(plots)} PDF plots in pdf/; pictures: {", ".join(p.name for p in pics)}')
    for n in notes + render_notes + problems:
        print(f'  {n}')
    print(f'  {zip_path.name}: {len(zipfile.ZipFile(zip_path).namelist())} files for upload')


if __name__ == '__main__':
    main()
