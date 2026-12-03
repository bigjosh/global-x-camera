"""MacroFab files for the ESP32-P4 beta board (fabrication and assembly in one order), from the finished board.

Reads hardware/beta/p4/gxb.kicad_pcb, the circuit files and the "macrofab" section of
hardware/beta/p4/fab-rules.json, and writes hardware/beta/p4/macrofab/:

  gxb.GTL gxb.G2L gxb.G3L gxb.GBL   copper, top to bottom, each with the board outline drawn on it
  gxb.GTS gxb.GBS                   solder masks          gxb.GTO gxb.GBO   silkscreens (the bottom one empty)
  gxb.GTP gxb.GBP                   paste (the bottom one empty)            gxb.BOR   outline and the camera cut-out
  gxb.XLN                           every hole, one Excellon file, metric; its tools are marked plated or non-plated
  gxb.XYRS                          placement and parts in one file, in MacroFab's format (below)
  gxb-macrofab-bom.csv              one line per part number, populated parts first, with who supplies each
  gxb-assembly-notes.pdf            the notes and the assembly drawings, for upload with the order
  MACROFAB-NOTES.txt                what to choose on the order, the notes to paste, what to ask first
  gxb-beta-p4-r1-macrofab.zip       the eleven layer files and gxb.XLN, for upload (the .XYRS goes up on its own)

The file names are MacroFab's own, from its Eagle CAM job (MF_4_Layer_V7.cam): the platform assigns a layer by its
extension. Gerbers are plain RS-274X (no X2 attributes), as that job writes them. The copper files carry the outline
because MacroFab asks for it on every copper layer; the masks and silkscreens do not, because an outline drawn on
the matte back's mask would be a line of bare gold round the edge and the slot.

gxb.XYRS follows MacroFab's placement exporter (MF_Eagle_Placement.ulp) and its example file: tab separated, a
header of '#' lines, one row per footprint of the circuit (the logo is not one), columns Designator, X-Loc,
Y-Loc, Rotation, Side, Type, X-Size, Y-Size, Value, Footprint, Populate, MPN. X and Y are the middle of the part's
pads, in mils from the lower-left corner of the outline; X-Size and Y-Size the extent of its pads as placed;
rotation in whole degrees counter-clockwise as KiCad has it (360 minus that on the bottom); Side 1 top, 2 bottom;
X-Size and Y-Size as placed, so swapped at 90 and 270 degrees, as in MacroFab's example file (its Eagle exporter
writes them in the library's frame, unrotated: which one the importer expects is asked first); non-plated holes
are not pads here (D501's lens hole);
Type 2 if the footprint has a plated through pad, else 1. Populate is 0 for footprints that get no part, for the
parts KiCad keeps out of placement files (the cell's pad, the printed antenna), and for the parts fitted by hand
after delivery ("hand_fitted" in fab-rules.json); a row with Populate 0 has no MPN, so nothing is bought for it.

Before writing, the script runs the PCBWay package's own checks (tools/build_p4_fab.py: empty back silkscreen,
the back mask's openings, no via opened, the contact holes open on both faces, the front mask's lettering) on an
X2 plot of the same board, and checks its own files: every layer present, the hole count of gxb.XLN against the
board, every populated part on the board and inside its outline, no paste for a part that is not populated.

Run:  python3 tools/build_p4_macrofab.py [--board FILE] [--circuit DIR] [--out DIR]
"""
import argparse
import csv
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_p4_board as board_tool          # circuit loader, kicad-cli environment, SVG to PNG
import build_p4_fab as fab                   # kicad-cli wrapper, the package checks, the assembly drawings
import mark_p4_fiducials as fiducials        # the fiducials' footprint name

import pcbnew

P4 = board_tool.P4
BOARD = P4 / f'{board_tool.NAME}.kicad_pcb'
OUT = P4 / 'macrofab'
STEM = 'gxb'
ZIP_NAME = 'gxb-beta-p4-r1-macrofab.zip'
MIL = 0.0254
PTH_GAP = 0.5                                # MacroFab's "PTH drill to drill" (mm); how it is measured is asked first


def plot_layers(board, folder, ext):
    """Plain RS-274X for every layer, copper with the outline on it, renamed to MacroFab's extensions."""
    tmp = fab.fresh(folder / 'plot')
    copper = [l for l in fab.COPPER]
    other = [l for l in fab.LAYERS if l not in copper]
    common = ['--no-x2', '--no-netlist', '--use-drill-file-origin', '--no-protel-ext']
    fab.cli('pcb', 'export', 'gerbers', '--layers', ','.join(copper), '--common-layers', 'Edge.Cuts', *common, '-o', str(tmp) + '/', board)
    fab.cli('pcb', 'export', 'gerbers', '--layers', ','.join(other), *common, '-o', str(tmp) + '/', board)
    made = {}
    for layer in fab.LAYERS:
        tag = layer.replace('.', '_').replace('SilkS', 'Silkscreen')
        src = [f for f in tmp.glob('*.gbr') if f.stem.endswith(tag)]
        assert len(src) == 1, f'{layer}: {len(src)} Gerbers'
        text = src[0].read_text()
        assert '%TF.' not in text, f'{src[0].name} still has X2 file attributes'
        made[layer] = folder / f'{STEM}.{ext[layer]}'
        shutil.copy(src[0], made[layer])
    shutil.rmtree(tmp)
    return made


def excellon(board, folder):
    """One Excellon file for every hole, as MacroFab's CAM job writes it; KiCad marks each tool plated or not."""
    tmp = fab.fresh(folder / 'drill')
    fab.cli('pcb', 'export', 'drill', '--format', 'excellon', '--excellon-units', 'mm', '--drill-origin', 'plot', '-o', str(tmp) + '/', board)
    src = list(tmp.glob('*.drl'))
    assert len(src) == 1, f'{len(src)} drill files: expected one with plated and non-plated tools together'
    text = src[0].read_text()
    assert 'TF.FileFunction,MixedPlating' in text, 'the drill file is not marked as holding both kinds of hole'
    path = folder / f'{STEM}.XLN'
    shutil.copy(src[0], path)
    shutil.rmtree(tmp)
    tools, kind, counts = {}, None, {}
    for line in text.splitlines():
        m = re.match(r'; #@! TA\.AperFunction,(Plated|NonPlated)', line)
        if m:
            kind = m.group(1)
        m = re.match(r'T(\d+)C([\d.]+)$', line)
        if m:
            tools[m.group(1)] = (kind, float(m.group(2)))
    tool = None
    for line in text.split('%', 1)[1].splitlines():
        m = re.match(r'T(\d+)$', line)
        if m:
            tool = m.group(1)
        elif line.startswith('X') and tool:
            counts[tools[tool]] = counts.get(tools[tool], 0) + 1
    return path, counts


def pads_box(fp):
    """Bounding box of the footprint's copper pads as placed, in board millimetres (x right, y down from the top-left).
    Non-plated holes are left out, as MacroFab's exporter counts only contacts (D501's lens hole would add 1 mm)."""
    ox, oy = board_tool.ORIGIN
    xs, ys = [], []
    for pad in fp.Pads():
        if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
            continue
        b = pad.GetBoundingBox()
        xs += [pcbnew.ToMM(b.GetLeft()) - ox, pcbnew.ToMM(b.GetRight()) - ox]
        ys += [pcbnew.ToMM(b.GetTop()) - oy, pcbnew.ToMM(b.GetBottom()) - oy]
    return min(xs), min(ys), max(xs), max(ys)


def xyrs(board_path, circuit, rules, path):
    """MacroFab's placement and parts file. Returns its rows as dicts."""
    board = pcbnew.LoadBoard(str(board_path))
    parts = board_tool.load_circuit(circuit)[0]
    W, H = board_tool.W, board_tool.H
    hand = rules.get('hand_fitted', {})
    rows = []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref not in parts:                             # the logo: artwork, not a part
            continue
        p = parts[ref]
        x0, y0, x1, y1 = pads_box(fp)
        bottom = fp.IsFlipped()
        angle = fp.GetOrientationDegrees() % 360
        assert abs(angle - round(angle)) < 0.01, f'{ref}: rotation {angle} is not a whole degree'
        rot = round((360 - angle) if bottom else angle) % 360
        plated = any(pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH for pad in fp.Pads())
        fitted = p.get('fit', True) is not False
        no_pos = bool(fp.GetAttributes() & pcbnew.FP_EXCLUDE_FROM_POS_FILES)
        populate = fitted and not no_pos and ref not in hand
        why = ('fitted by hand after delivery' if ref in hand else 'no part (kept out of placement files)' if fitted and no_pos
               else 'no part' if not fitted else '')
        rows.append(dict(ref=ref, x=(x0 + x1) / 2 / MIL, y=(H - (y0 + y1) / 2) / MIL, rot=rot, side=2 if bottom else 1, type=2 if plated else 1,
                         w=(x1 - x0) / MIL, h=(y1 - y0) / MIL, value=str(p.get('value', '')), footprint=fp.GetFPID().GetLibItemName().wx_str(),
                         populate=1 if populate else 0, mpn=str(p.get('mpn') or '') if populate else '', why=why,
                         manufacturer=str(p.get('manufacturer') or ''), description=str(p.get('description') or ''), full_mpn=str(p.get('mpn') or '')))
    rows.sort(key=lambda r: board_tool.ref_key(r['ref']))
    for r in rows:
        assert 0 <= r['x'] <= W / MIL and 0 <= r['y'] <= H / MIL or r['side'] == 2 or not r['populate'], f'{r["ref"]} lies outside the outline'
        assert not (r['populate'] and not r['mpn']), f'{r["ref"]} is populated but has no part number'
        for k in ('value', 'footprint', 'mpn'):
            assert '\t' not in r[k] and '\n' not in r[k], f'{r["ref"]}: a tab or line break in {k}'
    lines = [f'#MacroFab XYRS data for {STEM}: Global X camera, ESP32-P4 beta board, revision {board_tool.REVISION}.',
             f'#Board Size is {W / MIL:.2f} x {H / MIL:.2f}.',
             '#Generated by tools/build_p4_macrofab.py. Mils from the lower-left corner of the outline; X/Y the middle of the pads; rotation counter-clockwise.',
             '#Populate 0: no part, or fitted by hand after delivery (see MACROFAB-NOTES.txt).',
             '#',
             '#Placement Data:',
             '#Designator\tX-Loc\tY-Loc\tRotation\tSide\tType\tX-Size\tY-Size\tValue\tFootprint\tPopulate\tMPN']
    lines += [f'{r["ref"]}\t{r["x"]:.2f}\t{r["y"]:.2f}\t{r["rot"]}\t{r["side"]}\t{r["type"]}\t{r["w"]:.2f}\t{r["h"]:.2f}\t{r["value"]}\t{r["footprint"]}\t{r["populate"]}\t{r["mpn"]}'
              for r in rows]
    path.write_text('\n'.join(lines) + '\n')
    return rows


def bom(rows, rules, path):
    """One line per part number among the populated parts (who supplies it), then the footprints that get none."""
    consigned = rules.get('consigned', {})
    groups = {}
    for r in rows:
        if r['populate']:
            g = groups.setdefault((r['mpn'], r['footprint']), dict(refs=[], value=r['value'], manufacturer=r['manufacturer'], description=r['description']))
            g['refs'].append(r['ref'])
    with path.open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['Designators', 'Quantity', 'Manufacturer', 'MPN', 'Value', 'Footprint', 'Populate', 'Supplied by', 'Description'])
        for (mpn, footprint), g in sorted(groups.items(), key=lambda kg: board_tool.ref_key(kg[1]['refs'][0])):
            own = [ref for ref in g['refs'] if ref in consigned]
            assert not own or own == g['refs'], f'{mpn}: consigned in part only'
            w.writerow([' '.join(g['refs']), len(g['refs']), g['manufacturer'], mpn, g['value'], footprint, 1,
                        'Me (consigned): ' + consigned[own[0]] if own else 'MacroFab', g['description']])
        for r in rows:
            if not r['populate']:
                w.writerow([r['ref'], 0, r['manufacturer'], r['full_mpn'], r['value'], r['footprint'], 0, f'not placed: {r["why"]}', r['description']])
    return len(groups)


def close_plated_holes(board_path, gap=PTH_GAP):
    """Plated holes nearer than `gap` wall to wall: (wall, centre, same net) for each pair, closest first, and the
    number of pairs exactly `gap` apart. Measured in whole nanometres, as KiCad stores them: in floating point
    0.3 mm holes 0.8 mm apart come out a hair either side of 0.5 mm wall to wall."""
    board = pcbnew.LoadBoard(str(board_path))
    holes = [(v.GetPosition().x, v.GetPosition().y, v.GetDrillValue(), v.GetNetname()) for v in board.GetTracks() if v.Type() == pcbnew.PCB_VIA_T]
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                holes.append((pad.GetPosition().x, pad.GetPosition().y, pad.GetDrillSizeX(), pad.GetNetname()))
    g = round(gap * 1e6)
    close, at = [], 0
    for i, a in enumerate(holes):
        for b in holes[i + 1:]:
            d2 = (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2
            limit2 = (2 * g + a[2] + b[2]) ** 2                # (2 x (gap + r1 + r2))^2, in nm, kept whole
            if 4 * d2 < limit2:
                centre = math.sqrt(d2) / 1e6
                close.append((centre - (a[2] + b[2]) / 2e6, centre, a[3] == b[3]))
            elif 4 * d2 == limit2:
                at += 1
    close.sort()
    return close, at


HTML_TO_PDF = """
const { chromium } = require('playwright');
(async () => {
  const [page_file, pdf] = process.argv.slice(2);
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto('file://' + page_file, { waitUntil: 'networkidle' });
  await page.pdf({ path: pdf, format: 'A4', margin: { top: '12mm', bottom: '12mm', left: '12mm', right: '12mm' } });
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


def notes_pdf(text, drawings, path):
    """The notes and the assembly drawings in one PDF, rendered by the Chromium the pictures use (Node's Playwright)."""
    esc = lambda s: s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    imgs = ''.join(f'<div class="page"><img src="file://{p}"></div>' for p in drawings)
    html = (f'<html><head><meta charset="utf-8"><style>body{{font-family:Helvetica,Arial,sans-serif;font-size:9pt}}'
            f'pre{{white-space:pre-wrap;font-family:inherit}} .page{{page-break-before:always}} img{{width:100%}}</style></head>'
            f'<body><pre>{esc(text)}</pre>{imgs}</body></html>')
    page_file = path.with_suffix('.html')
    page_file.write_text(html)
    with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False) as f:
        f.write(HTML_TO_PDF)
    try:
        r = subprocess.run([shutil.which('node') or 'node', f.name, str(page_file), str(path)], capture_output=True, text=True)
    finally:
        Path(f.name).unlink()
        page_file.unlink()
    if r.returncode != 0 or not path.exists():
        raise RuntimeError(f'the notes PDF was not made: {r.stderr[-600:]}')
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--board', default=BOARD, help='the finished board (default: hardware/beta/p4/gxb.kicad_pcb)')
    ap.add_argument('--circuit', default=board_tool.CIRCUIT, help='folder of circuit files')
    ap.add_argument('--out', default=OUT, help='output folder (default: hardware/beta/p4/macrofab)')
    a = ap.parse_args()
    board, out = Path(a.board), Path(a.out)
    if not board.exists():
        sys.exit(f'{board} does not exist: run tools/build_p4_all.py first')
    out = fab.fresh(out)
    prl = board.with_suffix('.kicad_prl')
    had_prl = prl.exists()
    fab_rules = json.loads((board.parent / 'fab-rules.json').read_text())
    rules = fab_rules['macrofab']

    # The PCBWay package's checks, on an X2 plot of the same board (they read X2 attributes): their facts fill the notes.
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        checked, facts = fab.checks(board, fab.gerbers(board, tmp), [p for p in fab.drill(board, tmp) if p.suffix == '.drl'], a.circuit)

    layers = plot_layers(board, out, rules['layer_extensions'])
    xln, holes = excellon(board, out)
    rows = xyrs(board, a.circuit, rules, out / f'{STEM}.XYRS')
    lines = bom(rows, rules, out / 'gxb-macrofab-bom.csv')

    # Own checks: hole counts against the board, no paste where nothing is placed, every layer file named.
    pcb = pcbnew.LoadBoard(str(board))
    vias = sum(1 for t in pcb.GetTracks() if t.Type() == pcbnew.PCB_VIA_T)
    pth_pads = sum(1 for fp in pcb.GetFootprints() for p in fp.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH)
    npth = sum(1 for fp in pcb.GetFootprints() for p in fp.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH)
    plated_n = sum(n for (k, _), n in holes.items() if k == 'Plated')
    unplated_n = sum(n for (k, _), n in holes.items() if k == 'NonPlated')
    assert plated_n == vias + pth_pads and unplated_n == npth, f'gxb.XLN has {plated_n} plated and {unplated_n} non-plated holes; the board {vias + pth_pads} and {npth}'
    with tempfile.TemporaryDirectory() as tmp:          # the paste layer's component attributes need an X2 plot
        fab.cli('pcb', 'export', 'gerbers', '--layers', 'F.Paste', '--use-drill-file-origin', '--no-protel-ext', '-o', tmp + '/', board)
        pasted = set(re.findall(r'%TO\.C,([^*]+)\*%', next(Path(tmp).glob('*.gbr')).read_text()))
    unplaced = {r['ref'] for r in rows if not r['populate']}
    assert not (pasted & unplaced), f'paste on parts MacroFab does not place: {sorted(pasted & unplaced)}'
    populated = [r for r in rows if r['populate']]
    missing_paste = sorted({r['ref'] for r in populated} - pasted, key=board_tool.ref_key)
    close, at_limit = close_plated_holes(board)
    other = [c for c in close if not c[2]]
    facts['plated_close'] = (f'{len(close)} pairs of plated holes stand less than {PTH_GAP} mm apart wall to wall, {len(other)} of them on different nets '
                             f'(closest {close[0][0]:.2f} mm wall to wall, {close[0][1]:.2f} mm centre to centre'
                             + (f'; closest on different nets {other[0][0]:.2f} mm wall to wall, {other[0][1]:.2f} mm centre to centre' if other else '')
                             + f'){f", and {at_limit} more pairs at exactly {PTH_GAP} mm" if at_limit else ""}. None is nearer than {min(c[1] for c in close):.2f} mm '
                             f'centre to centre. Please tell us whether your 0.5 mm drill-to-drill figure is wall to wall or centre to centre before production.'
                             if close else f'No two plated holes stand closer than {PTH_GAP} mm wall to wall.')
    fids = sorted((fp for fp in pcb.GetFootprints() if fp.GetFPID().GetLibItemName().wx_str() == fiducials.NAME), key=lambda fp: board_tool.ref_key(fp.GetReference()))
    assert len(fids) >= 2, f'{len(fids)} fiducials on the board: MacroFab asks for at least two (tools/mark_p4_fiducials.py)'
    ox, oy = board_tool.ORIGIN
    fid_at = [((pcbnew.ToMM(fp.GetPosition().x) - ox) / MIL, (board_tool.H - (pcbnew.ToMM(fp.GetPosition().y) - oy)) / MIL) for fp in fids]
    facts['fiducials'] = (f'{fab.NUMBER_WORDS[len(fids)]} global fiducials on the top, 1 mm bare copper discs in 2 mm mask openings, at '
                          + ' and '.join(f'X {x:.2f}, Y {y:.2f} mil' for x, y in fid_at) + ' (as in gxb.XYRS: from the lower-left corner of the outline)')

    # Notes: the order's choices, the PCB note, the assembly instructions, the questions, and the PDF.
    hand = rules.get('hand_fitted', {})
    text = (f'Global X camera, ESP32-P4 beta board, revision {board_tool.REVISION}: MacroFab order\n'
            f'Generated by tools/build_p4_macrofab.py from hardware/beta/p4/fab-rules.json ("macrofab"). Nothing here has been checked against parts in hand,\n'
            f'and MacroFab\'s help centre could not be read when this was written: ask the questions at the end before ordering.\n\n'
            f'Upload: {ZIP_NAME} (the layer files and gxb.XLN), then gxb.XYRS (placement and parts), then gxb-assembly-notes.pdf with the notes.\n'
            f'Optional: gxb-macrofab-bom.csv, the same parts one line per part number, with who supplies each.\n\n'
            f'Order choices:\n' + ''.join(f'  {k}: {v}\n' for k, v in rules['options'].items())
            + '\nPCB notes (paste where the order takes fabrication notes):\n\n' + rules['pcb_notes'].format(**facts)
            + '\n\nAssembly notes:\n' + ''.join(f'  {i}. {s}\n' for i, s in enumerate(rules['assembly_notes'], 1))
            + f'\nPlaced by MacroFab: {len(populated)} parts on {lines} part numbers. Not placed: {len(rows) - len(populated)} footprints, among them, fitted by hand after delivery:\n'
            + ''.join(f'  {ref}: {why}\n' for ref, why in hand.items())
            + 'Consigned (we ship them):\n' + ''.join(f'  {ref}: {why}\n' for ref, why in rules.get('consigned', {}).items())
            + '\nTo ask MacroFab before ordering:\n' + ''.join(f'  - {q}\n' for q in rules['confirm_first'])
            + '\nTo do before ordering:\n' + ''.join(f'  - {q}\n' for q in rules['before_ordering'])
            + f'\nFiles in {ZIP_NAME} (all in one folder):\n' + ''.join(f'  {p.name}\n' for p in list(layers.values()) + [xln]))
    (out / 'MACROFAB-NOTES.txt').write_text(text)
    with tempfile.TemporaryDirectory() as tmp:
        drawings = [p for p in fab.assembly(board, a.circuit, Path(tmp), placed={r['ref'] for r in populated}, by='MacroFab') if p.suffix == '.png']
        notes_pdf(text, drawings, out / 'gxb-assembly-notes.pdf')
    zip_path = out / ZIP_NAME
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in list(layers.values()) + [xln]:
            z.write(p, p.name)
    if not had_prl and prl.exists():
        prl.unlink()

    print(f'{out}:')
    print(f'  {len(layers)} RS-274X layer files ({", ".join(p.name for p in layers.values())}), copper with the outline')
    print(f'  {xln.name}: ' + ', '.join(f'{n} x {d:g} mm {k.lower()}' for (k, d), n in sorted(holes.items())))
    print(f'  gxb.XYRS: {len(rows)} footprints, {len(populated)} to place on {lines} part numbers, {len(rows) - len(populated)} with Populate 0')
    if missing_paste:
        print(f'  populated with no paste opening (check): {" ".join(missing_paste)}')
    print(f'  plated holes under {PTH_GAP} mm wall to wall: {len(close)}' + (f' (closest {close[0][0]:.2f} wall, {close[0][1]:.2f} centre)' if close else ''))
    for n in checked:
        print(f'  {n}')
    print(f'  {zip_path.name}: {len(zipfile.ZipFile(zip_path).namelist())} files for upload')


if __name__ == '__main__':
    main()
