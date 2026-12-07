"""Fabrication files for the ESP32-P4 beta board, from the finished board file.

Reads hardware/beta/p4/gxb.kicad_pcb (written by tools/build_p4_all.py), the circuit files and the "order" and
"assembly" sections of hardware/beta/p4/fab-rules.json, and writes hardware/beta/p4/fab/:

  gerbers/                 one Gerber X2 file per layer: four copper layers, both masks, both pastes, both
                           silkscreens, the board outline; and KiCad's job file
  drill/                   Excellon drill files, plated and non-plated holes separately, with a PDF drill map
  gxb-pos-front.csv        position file for the parts side (every part is on the front)
  gxb-bom.csv              parts list from the circuit files: one line per part number and footprint, with the
                           quantity for one board, for ten, and to order (with spares); fitted parts, unfitted
                           footprints and the things bought separately (magnets, camera modules, adapter parts) apart
  gxb-digikey-kit.csv/.txt the parts list as a DigiKey upload (quantity, part number, maker, reference), with the
                           unfitted footprints' parts as ALT lines; the .txt says what it leaves out
  gxb-assembly-refs.svg/.png, gxb-assembly-values.svg/.png
                           assembly drawings of the parts side: every part's outline with its reference, and the
                           same with its value; unfitted footprints dashed
  ASSEMBLY-NOTES.txt       the build order and the handling notes
  pdf/                     a PDF plot of each layer
  gxb-front.svg/.png, gxb-back.svg/.png, gxb-front-back.png     pictures; the back is mirrored, as it is seen
  gxb-3d-top.png, gxb-3d-bottom.png                             3D renders, if kicad-cli can render here
  ORDER-NOTES.txt          the order form's options, the note to paste, the stencil order
  gxb-beta-p4-r1-fab.zip   the Gerbers, the drill files and the notes, for upload

kicad-cli does every export it has a command for. The parts list and the assembly drawings are this script's own,
because the circuit files and not the board hold the part numbers and say which footprints get no part.

The script also checks what the order depends on, and fails rather than write a note that is not true: nothing on
the back silkscreen; the lettering's and the contact row's openings in the back mask exactly as their footprints
draw them; no mask opening on any via; the six contact holes open in both masks; and the hole counts, the slot's
size and the corner radius that the note states are taken from the files it describes.

Coordinates in the Gerber, drill and position files are measured from the board's top-left corner (the
auxiliary origin that build_p4_board.py sets), so they match hardware/beta/p4/README.md's board coordinates.

Run:  python3 tools/build_p4_fab.py [--board FILE] [--circuit DIR] [--out DIR] [--kit-only]
"""
import argparse
import json
import csv
import math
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
import mark_p4_id as mark_id                # the board name in the front mask

import pcbnew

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


def order_quantity(footprint, per_board, boards=BOARDS):
    """What to buy for so many boards: small passives are lost by the handful, the rest by ones."""
    total = per_board * boards
    if re.match(r'(R|C|L|Fuse)_(0402|0603)_', footprint.split(':')[-1]):
        return max(math.ceil(total * 1.3), total + 10)
    return total + 2


def parts_list(circuit, out, bought=()):
    """One line per part number and footprint (per value where a part has no number). Fitted parts first, unfitted
    footprints after, then the things that are bought but are not parts on the board."""
    parts, _, problems = board_tool.load_circuit(circuit)
    groups = {}
    for ref in sorted(parts, key=board_tool.ref_key):
        p = parts[ref]
        mpn = str(p.get('mpn') or '')
        key = (p.get('fit', True) is not False, mpn or 'value ' + str(p.get('value', '')), p.get('footprint', ''))
        g = groups.setdefault(key, dict(refs=[], values=[], mpn=mpn, manufacturer=str(p.get('manufacturer') or ''), description=str(p.get('description') or '')))
        g['refs'].append(ref)
        if str(p.get('value', '')) not in g['values']:
            g['values'].append(str(p.get('value', '')))
    path = out / 'gxb-bom.csv'
    counts = {}
    with path.open('w', newline='') as f:
        w = csv.writer(f)
        for fitted, title in ((True, 'FITTED PARTS'), (False, 'UNFITTED FOOTPRINTS (on the board, no part)')):
            w.writerow([title])
            w.writerow(['Qty per board', f'Qty for {BOARDS} boards', f'Order for {BOARDS} boards (with spares)' if fitted else '', 'References', 'Value', 'MPN',
                        'Manufacturer', 'Footprint', 'Description (of the first reference)'])
            rows = [(k, g) for k, g in groups.items() if k[0] == fitted]
            rows.sort(key=lambda kg: board_tool.ref_key(kg[1]['refs'][0]))
            for (_, _, footprint), g in rows:
                n = len(g['refs'])
                w.writerow([n, n * BOARDS, order_quantity(footprint, n) if fitted and g['mpn'] else '', ' '.join(g['refs']), ' / '.join(g['values']), g['mpn'],
                            g['manufacturer'], footprint, g['description']])
            counts[fitted] = (len(rows), sum(len(g['refs']) for _, g in rows))
            w.writerow([])
        w.writerow(['BOUGHT SEPARATELY (not parts on the board; quantities for the whole build)'])
        w.writerow(['Item', 'Quantity', 'Notes'])
        for item in bought:
            w.writerow([item.get('item', ''), item.get('quantity', ''), item.get('notes', '')])
    no_mpn = sorted((g['refs'][0] for k, g in groups.items() if k[0] and not g['mpn']), key=board_tool.ref_key)
    return path, counts, problems, no_mpn


def short_reference(head, refs, limit=48):
    """A customer reference that fits DigiKey's field: the head, then as many references as fit, then '+n'."""
    text = head
    for i, ref in enumerate(refs):
        more = f' +{len(refs) - i}'
        if len(text) + 1 + len(ref) + (len(more) if i < len(refs) - 1 else 0) > limit:
            return text + more
        text += ' ' + ref
    return text


def digikey_kit(circuit, out, kit):
    """gxb-digikey-kit.csv: one line per part number, in the columns a DigiKey cart or BOM Manager upload reads.
    Fitted parts at the parts list's order quantity; each unfitted footprint with a part number as an ALT line for
    kit['alternate_boards'] boards; then the kit's extra lines. Part numbers in kit['leave_out'] are not written.
    gxb-digikey-kit.txt says what was left out and why."""
    parts, _, _ = board_tool.load_circuit(circuit)
    alt_boards = int(kit.get('alternate_boards', 3))
    leave_out = kit.get('leave_out', {})
    groups = {}
    for ref in sorted(parts, key=board_tool.ref_key):
        p = parts[ref]
        mpn = str(p.get('mpn') or '')
        if not mpn:
            continue
        fitted = p.get('fit', True) is not False
        g = groups.setdefault((fitted, mpn), dict(refs=[], values=[], footprint=p.get('footprint', ''),
                                                  manufacturer=str(p.get('manufacturer') or '')))
        g['refs'].append(ref)
        value = re.sub(r'\s*\(not fitted\)', '', str(p.get('value', '')))
        if value not in g['values']:
            g['values'].append(value)
    rows, left = [], []
    for fitted in (True, False):
        for (f, mpn), g in sorted(((k, g) for k, g in groups.items() if k[0] == fitted), key=lambda kg: board_tool.ref_key(kg[1]['refs'][0])):
            n = len(g['refs'])
            if mpn in leave_out:
                left.append(f'{mpn} ({" ".join(g["refs"])}, {order_quantity(g["footprint"], n) if fitted else 0} to order for {BOARDS} boards with spares): {leave_out[mpn]}')
                continue
            if fitted:
                qty = order_quantity(g['footprint'], n)
                reference = short_reference(f'gxb {"/".join(g["values"])} {n}/bd', g['refs'])
            else:
                qty = order_quantity(g['footprint'], n, alt_boards)
                reference = short_reference(f'ALT {"/".join(g["values"])}', g['refs'])
            rows.append([qty, mpn, g['manufacturer'], reference])
    for e in kit.get('extra', []):
        rows.append([e['quantity'], e['mpn'], e['manufacturer'], e['reference'][:48]])
    path = out / 'gxb-digikey-kit.csv'
    with path.open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['Quantity', 'Manufacturer Part Number', 'Manufacturer', 'Customer Reference'])
        w.writerows(rows)
    alts = [r for r in rows if r[3].startswith('ALT')]
    note = out / 'gxb-digikey-kit.txt'
    note.write_text(
        f'gxb-digikey-kit.csv: {len(rows)} lines, {sum(int(r[0]) for r in rows)} pieces. Generated by tools/build_p4_fab.py '
        f'from the circuit files and hardware/beta/p4/fab-rules.json ("order", "digikey_kit"). Stock, prices and DigiKey\'s '
        f'own part numbers were not checked.\n\n'
        f'Upload: DigiKey cart, "Upload a file" (or BOM Manager), and map the four columns by their names. '
        f'Fitted lines are for {BOARDS} boards with spares (the parts list\'s last quantity column). '
        f'The {len(alts)} lines whose reference starts with ALT are alternates and unfitted footprints, for {alt_boards} boards: '
        f'delete them to buy only what is fitted.\n\n'
        + 'Left out:\n' + ''.join(f'  - {line}\n' for line in left)
        + '\n' + kit.get('not_in_kit', '') + '\n'
        + '\nWhy the extra ALT lines:\n' + ''.join(f'  - {e["mpn"]}: {e["why"]}\n' for e in kit.get('extra', []) if e.get('why')))
    return path, note, rows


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


def flashes(text):
    """Centres of every flash (D03) in a Gerber file, in millimetres."""
    m = re.search(r'%FSLAX(\d)(\d)Y\d\d\*%', text)
    scale = 10 ** int(m.group(2))
    x = y = 0
    out = []
    for line in text.splitlines():
        m = re.fullmatch(r'(?:X(-?\d+))?(?:Y(-?\d+))?D0([123])\*', line)
        if not m:
            continue
        x = int(m.group(1)) if m.group(1) is not None else x
        y = int(m.group(2)) if m.group(2) is not None else y
        if m.group(3) == '3':
            out.append((x / scale, y / scale))
    return out


def hole_counts(drill_files):
    """{'PTH': {diameter: count}, 'NPTH': {...}} from the Excellon files."""
    out = {}
    for f in drill_files:
        if f.suffix != '.drl':
            continue
        tools, current, counts = {}, None, {}
        for line in f.read_text().splitlines():
            m = re.fullmatch(r'T(\d+)C([\d.]+)', line)
            if m:
                tools[m.group(1)] = float(m.group(2))
                continue
            m = re.fullmatch(r'T(\d+)', line)
            if m:
                current = tools[m.group(1)]
            elif current is not None and re.match(r'X-?[\d.]+Y-?[\d.]+', line):
                counts[current] = counts.get(current, 0) + 1
        out['NPTH' if 'NPTH' in f.name else 'PTH'] = counts
    return out


NUMBER_WORDS = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten']


def checks(board_path, gerber_files, drill_files, circuit):
    """What the order depends on. Returns the notes and the facts the order note quotes."""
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
    scratch = pcbnew.LoadBoard(str(board_path))         # the silkscreen pass, again, on a copy in memory: it must find nothing
    line = json.loads((Path(board_path).parent / 'fab-rules.json').read_text())['design_rules']['silk_line']
    more, thin = board_tool.widen_silk(scratch, line)
    assert more == 0, f'{more} front silkscreen outlines could still be widened to {line:g} mm: run tools/widen_p4_silk.py'
    notes.append(f'front silkscreen: footprint outlines {line:g} mm, but for lines a wider one would bring nearer a pad or other silkscreen'
                 f' ({", ".join(thin)}) and filled marks; tools/widen_p4_silk.py finds nothing more to widen')
    back_mask = next(text for name, text in by.items() if 'B_Mask' in name)
    front_mask = next(text for name, text in by.items() if 'F_Mask' in name)
    regions, want = back_mask.count('G36*'), len(logo.polygons()) + len(contacts.artwork()[0])
    assert regions == want, f'the back mask has {regions} filled regions; the logo and the contact row draw {want}'
    notes.append(f'back mask Gerber: {regions} filled regions: the logo\'s letters and the contact row\'s outline and collar, and nothing else')

    # Vias are covered on both faces; the contact holes are open on both.
    board = pcbnew.LoadBoard(str(board_path))
    ox, oy = board_tool.ORIGIN
    at = lambda item: (round(pcbnew.ToMM(item.GetPosition().x) - ox, 3), round(-(pcbnew.ToMM(item.GetPosition().y) - oy), 3))
    vias = [at(t) for t in board.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    # The board's name: three lines cut into the front mask (tools/mark_p4_id.py), and nothing else drawn there.
    cut = [d for d in board.GetDrawings() if d.GetLayer() == pcbnew.F_Mask]
    assert [d.GetText() for d in cut if d.Type() == pcbnew.PCB_TEXT_T] == list(mark_id.LINES) and len(cut) == len(mark_id.LINES), \
        f'the front mask should carry the board name {mark_id.LINES} and nothing else: {[getattr(d, "GetText", lambda: "?")() for d in cut]}'
    opening = pcbnew.SHAPE_POLY_SET()                   # the openings themselves (a text's bounding box has padding round it)
    for d in cut:
        d.TransformShapeToPolygon(opening, pcbnew.F_Mask, 0, pcbnew.FromMM(0.005), pcbnew.ERROR_INSIDE)
    bb = opening.BBox()
    id_box = (pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight()))
    notes.append(f'front mask: the board name, {len(cut)} lines, {id_box[0]:.1f} x {id_box[1]:.1f} mm, cut over the ground pour')
    drills = {round(pcbnew.ToMM(t.GetDrillValue()), 3) for t in board.GetTracks() if t.Type() == pcbnew.PCB_VIA_T}
    row = next(fp for fp in board.GetFootprints() if fp.GetFPID().GetLibItemName().wx_str() == contacts.NAME)
    dots = sorted({at(p) for p in row.Pads() if p.GetNumber() and p.GetDrillSizeX() > 0})
    assert len(dots) == len(contacts.PADS), f'{len(dots)} plated contact holes on the board; the contact row has {len(contacts.PADS)} contacts'
    opened = {name: {(round(x, 3), round(y, 3)) for x, y in flashes(text)} for name, text in (('front', front_mask), ('back', back_mask))}
    for face, flashed in opened.items():
        bare = [v for v in vias if v in flashed]
        assert not bare, f'{len(bare)} vias have an opening in the {face} mask (first at {bare[0]}): every via must be covered'
        closed = [d for d in dots if d not in flashed]
        assert not closed, f'contact holes with no opening in the {face} mask: {closed}'
    notes.append(f'mask Gerbers: no opening on any of the {len(vias)} vias; the {len(dots)} contact holes are open on both faces')

    holes = hole_counts(drill_files)
    small = min(holes['PTH'])
    assert holes['PTH'].get(small, 0) >= len(vias) + len(dots) and drills <= {small}, f'vias are not all {small} mm: {sorted(drills)}'
    unplated = sorted(holes['NPTH'].items())
    total = sum(n for _, n in unplated)
    slot = board_tool.mechanical()['slot']
    facts = dict(unplated_holes=f'{NUMBER_WORDS[total] if total < len(NUMBER_WORDS) else total} non-plated holes: '
                                + ' and '.join(f'{n} x {d:g} mm' for d, n in unplated),
                 via_hole=f'{small:g}', contact_holes=NUMBER_WORDS[len(dots)].lower(), contact_pad=f'{contacts.PAD_GOLD:g}', contact_copper=f'{contacts.PAD_COPPER:g}',
                 id_box=f'{id_box[0]:.0f} x {id_box[1]:.0f}', slot=f'{slot[2] - slot[0]:.1f} x {slot[3] - slot[1]:.1f} mm', slot_corner=f'{board_tool.SLOT_CORNER_R:g}', slot_cutter=f'{2 * board_tool.SLOT_CORNER_R:g}', corner=f'{board_tool.CORNER_R:g}')
    notes.append(f'drill files: {sum(holes["PTH"].values())} plated holes, {facts["unplated_holes"][0].lower() + facts["unplated_holes"][1:]}')

    # Where the copper under 0.15 mm is: the order note tells the fabricator, so it is measured, not remembered.
    roles, _ = board_tool.find_roles(parts, board_tool.Library(board_tool.GXB))
    conn = next(fp for fp in board.GetFootprints() if fp.GetReference() == roles['camconn'])
    box = lambda item: (lambda b: (pcbnew.ToMM(b.GetLeft()), pcbnew.ToMM(b.GetTop()), pcbnew.ToMM(b.GetRight()), pcbnew.ToMM(b.GetBottom())))(item.GetBoundingBox())
    pads = [box(pad) for pad in conn.Pads()]
    gap = lambda a, b: math.hypot(max(b[0] - a[2], a[0] - b[2], 0), max(b[1] - a[3], a[1] - b[3], 0))
    thin = [t for t in board.GetTracks() if t.Type() != pcbnew.PCB_VIA_T and pcbnew.ToMM(t.GetWidth()) < 0.149]
    assert thin, 'no track under 0.15 mm on the board: the order note and the 5/5 mil option speak of some'
    narrowest = min(pcbnew.ToMM(t.GetWidth()) for t in thin)
    assert narrowest >= 0.1269, f'a track is {narrowest} mm wide, under the 5 mil the order asks for'
    stray = sorted({t.GetNetname() for t in thin if not re.match(r'(CAM_|CSI_|GND$)', t.GetNetname())})       # ground: the connector's ground pins
    assert not stray, f'tracks under 0.15 mm on nets that are neither the camera\'s nor ground: {stray}'
    ends = [(pcbnew.ToMM(q.x), pcbnew.ToMM(q.y)) for t in thin for q in (t.GetStart(), t.GetEnd())]
    reach = max(min(gap((x, y, x, y), pad) for pad in pads) for x, y in ends)     # the far end of the farthest track, from the connector's nearest pad
    assert reach <= 10, f'a track under 0.15 mm is {reach:.1f} mm from {roles["camconn"]}: the order note says they are near it'
    layer_no = {name: i + 1 for i, name in enumerate(('F.Cu', 'In1.Cu', 'In2.Cu', 'B.Cu'))}
    layers = sorted({layer_no[t.GetLayerName()] for t in thin})
    facts['thin_reach'] = str(math.ceil(reach))
    facts['thin_layers'] = ' and '.join(map(str, layers)) if len(layers) < 3 else ', '.join(map(str, layers[:-1])) + ' and ' + str(layers[-1])
    notes.append(f'tracks under 0.15 mm: {len(thin)}, all {narrowest:g} mm or wider, on the camera\'s nets and its ground pins, on layers {facts["thin_layers"]}, '
                 f'none further than {reach:.1f} mm from {roles["camconn"]}')
    # The antenna's keep-out, for item 8. That it holds no copper is KiCad's rule check: a breach is an error and stops the build.
    areas = [box(z) for z in board.Zones() if z.GetIsRuleArea() and z.GetZoneName().startswith('antenna')]
    assert areas, 'no rule area named "antenna..." on the board'
    x0, y0, x1 = min(a[0] for a in areas), min(a[1] for a in areas), max(a[2] for a in areas)
    facts['antenna_area'] = f'{round(x1 - x0)} x {round(oy + board_tool.H - y0)}'
    return notes, facts


def assembly(board_path, circuit, out):
    """Two drawings of the parts side for the bench: every footprint's outline with its reference, and with its value.
    Filled: the parts the circuit files fit."""
    board = pcbnew.LoadBoard(str(board_path))
    parts = board_tool.load_circuit(circuit)[0]
    ox, oy = board_tool.ORIGIN
    W, H, R = board_tool.W, board_tool.H, board_tool.CORNER_R
    mm = pcbnew.ToMM
    shapes, holes = [], []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        for pad in fp.Pads():
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                holes.append((mm(pad.GetPosition().x) - ox, mm(pad.GetPosition().y) - oy, mm(pad.GetDrillSizeX()) / 2))
        if fp.IsFlipped() or ref not in parts:
            continue
        fp.BuildCourtyardCaches()
        court = fp.GetCourtyard(pcbnew.F_CrtYd)
        pads = []
        for pad in fp.Pads():
            b = pad.GetBoundingBox()
            pads.append((mm(b.GetLeft()) - ox, mm(b.GetTop()) - oy, mm(b.GetWidth()), mm(b.GetHeight()), pad.GetNumber() in ('1', 'A1')))
        if court.OutlineCount():
            line = court.Outline(0)
            pts = [(mm(line.CPoint(i).x) - ox, mm(line.CPoint(i).y) - oy) for i in range(line.PointCount())]
        else:
            x0, y0 = min(p[0] for p in pads), min(p[1] for p in pads)
            x1, y1 = max(p[0] + p[2] for p in pads), max(p[1] + p[3] for p in pads)
            pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        shapes.append(dict(ref=ref, value=str(parts[ref].get('value', '')), pts=pts, pads=pads,
                           fitted=parts[ref].get('fit', True) is not False))
    slot = board_tool.mechanical()['slot']
    fitted = sum(1 for sh in shapes if sh['fitted'])
    made = []
    for kind, title in (('refs', 'references'), ('values', 'values')):
        o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-2 -4 {W + 4} {H + 13}" width="{(W + 4) * 4}mm" height="{(H + 13) * 4}mm" font-family="Helvetica, Arial, sans-serif">',
             f'<rect x="-2" y="-4" width="{W + 4}" height="{H + 13}" fill="#ffffff"/>',
             f'<text x="0" y="{H + 3}" font-size="1.7">Global X camera, {board_tool.REVISION}: assembly, parts side, {title}.</text>',
             f'<text x="0" y="{H + 5.4}" font-size="1.7">{fitted} fitted parts (filled), {len(shapes) - fitted} footprints on this side with no part (dashed; wire pads among them).</text>',
             f'<text x="0" y="{H + 7.8}" font-size="1.7">Dark pad: pad 1. Circles: holes.</text>',
             f'<rect x="0" y="0" width="{W}" height="{H}" rx="{R}" fill="#f4f4f4" stroke="#000" stroke-width="0.15"/>',
             f'<rect x="{slot[0]}" y="{slot[1]}" width="{slot[2] - slot[0]}" height="{slot[3] - slot[1]}" rx="{board_tool.SLOT_CORNER_R}" fill="#ffffff" stroke="#000" stroke-width="0.15"/>']
        rings = [f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{r:.3f}" fill="#ffffff" fill-opacity="0.6" stroke="#000" stroke-width="0.1"/>' for x, y, r in holes]
        labels = []                                      # drawn last, over the outlines and the holes
        for sh in sorted(shapes, key=lambda sh: -(max(p[0] for p in sh['pts']) - min(p[0] for p in sh['pts'])) * (max(p[1] for p in sh['pts']) - min(p[1] for p in sh['pts']))):
            xs, ys = [p[0] for p in sh['pts']], [p[1] for p in sh['pts']]
            x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
            pts = ' '.join(f'{x:.3f},{y:.3f}' for x, y in sh['pts'])
            if sh['fitted']:
                o.append(f'<polygon points="{pts}" fill="#fff3c4" stroke="#222" stroke-width="0.06"/>')
            else:
                o.append(f'<polygon points="{pts}" fill="none" stroke="#999" stroke-width="0.05" stroke-dasharray="0.25 0.2"/>')
            for px, py, pw, ph, first in sh['pads']:
                shade = ('#555' if first else '#d9c98a') if sh['fitted'] else ('#bbb' if first else '#e8e8e8')
                o.append(f'<rect x="{px:.3f}" y="{py:.3f}" width="{pw:.3f}" height="{ph:.3f}" fill="{shade}"/>')
            label = sh['ref'] if kind == 'refs' else (sh['value'] if sh['fitted'] or re.fullmatch(r'(CELL|CHARGE)[+-]', sh['value']) else '')      # the wire pads keep their polarity
            if not label:
                continue
            w, h = x1 - x0, y1 - y0
            turned = h > 1.25 * w
            long, short = (h, w) if turned else (w, h)
            size = min(0.8 * short, 0.95 * long / (0.6 * len(label)), 2.2)
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            turn = f' transform="rotate(-90 {cx:.3f} {cy:.3f})"' if turned else ''
            labels.append(f'<text x="{cx:.3f}" y="{cy:.3f}" font-size="{size:.3f}" text-anchor="middle" dominant-baseline="central" '
                          f'fill="{"#000" if sh["fitted"] else "#888"}" stroke="#ffffff" stroke-width="{size * 0.12:.3f}" paint-order="stroke"{turn}>'
                          f'{label.replace("&", "&amp;").replace("<", "&lt;")}</text>')
        o += rings + labels + ['</svg>']
        svg = out / f'gxb-assembly-{kind}.svg'
        svg.write_text('\n'.join(o) + '\n')
        made.append(svg)
        if board_tool.svg_to_png(svg, out / f'gxb-assembly-{kind}.png', width=6000):
            made.append(out / f'gxb-assembly-{kind}.png')
    return made


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--board', default=BOARD, help='the finished board (default: hardware/beta/p4/gxb.kicad_pcb)')
    ap.add_argument('--circuit', default=board_tool.CIRCUIT, help='folder of circuit files')
    ap.add_argument('--out', default=OUT, help='output folder (default: hardware/beta/p4/fab)')
    ap.add_argument('--no-render', action='store_true', help='skip the 3D renders')
    ap.add_argument('--kit-only', action='store_true', help='write only gxb-digikey-kit.csv and .txt (needs no board file)')
    a = ap.parse_args()
    board, out = Path(a.board), Path(a.out)
    if a.kit_only:
        out.mkdir(parents=True, exist_ok=True)
        kit_rules = json.loads((P4 / 'fab-rules.json').read_text())['order'].get('digikey_kit', {})
        path, note, rows = digikey_kit(a.circuit, out, kit_rules)
        print(f'{path}: {len(rows)} lines; {note.name}')
        return
    if not board.exists():
        sys.exit(f'{board} does not exist: run tools/build_p4_board.py first')
    out.mkdir(parents=True, exist_ok=True)
    prl = board.with_suffix('.kicad_prl')
    had_prl = prl.exists()

    fab_rules = json.loads((board.parent / 'fab-rules.json').read_text())
    order, build = fab_rules['order'], fab_rules.get('assembly', {})

    g = gerbers(board, out)
    d = drill(board, out)
    pos = positions(board, out)
    bom, counts, problems, no_mpn = parts_list(a.circuit, out, order.get('bought_separately', []))
    kit, _, kit_rows = digikey_kit(a.circuit, out, order.get('digikey_kit', {}))
    notes, facts = checks(board, g, d, a.circuit)
    plots = pdfs(board, out)
    pics = pictures(board, out) + assembly(board, a.circuit, out)
    r, render_notes = ([], ['3D renders skipped']) if a.no_render else renders(board, out)

    # The order: form options, the note to paste (its numbers filled in from the files above), the stencil.
    zipped = g + [p for p in d if p.suffix != '.pdf'] + [out / 'ORDER-NOTES.txt']
    stencil = order.get('stencil', {})
    notes_text = (f'Global X camera, ESP32-P4 beta board, revision {board_tool.REVISION}\n'
                  f'Generated by tools/build_p4_fab.py from hardware/beta/p4/fab-rules.json. Nothing here has been checked against parts in hand.\n\n'
                  f'Fabricator: {order.get("fabricator", "")}\n\nOrder form options:\n'
                  + ''.join(f'  {k}: {str(v).format(**facts) if "{" in str(v) else v}\n' for k, v in order.get('options', {}).items())
                  + '\nText for "Other special request":\n\n' + order['note_text'].format(**facts)
                  + '\n\nStencil (order it with the boards):\n' + ''.join(f'  {k}: {v}\n' for k, v in stencil.items() if k != 'why')
                  + f'\nFiles in {ZIP_NAME} (all in one folder):\n' + ''.join(f'  {p.name}\n' for p in zipped))
    (out / 'ORDER-NOTES.txt').write_text(notes_text)
    (out / 'ASSEMBLY-NOTES.txt').write_text(
        f'Global X camera, ESP32-P4 beta board, revision {board_tool.REVISION}: building a board\n'
        f'Generated by tools/build_p4_fab.py from hardware/beta/p4/fab-rules.json ("assembly"). Not yet tried on a board.\n'
        f'Drawings: gxb-assembly-refs.png (references), gxb-assembly-values.png (values); parts: gxb-bom.csv; places: gxb-pos-front.csv.\n\n'
        + 'Order of work:\n' + ''.join(f'  {i}. {step}\n' for i, step in enumerate(build.get('steps', []), 1))
        + '\nHandling:\n' + ''.join(f'  - {line}\n' for line in build.get('handling', [])))
    zip_path = out / ZIP_NAME
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in zipped:
            z.write(p, p.name)
    if not had_prl and prl.exists():
        prl.unlink()

    print(f'{out}:')
    print(f'  {len(g)} Gerber X2 files and the job file in gerbers/')
    print(f'  drill: {", ".join(p.name for p in d)}')
    print(f'  {pos.name}: {max(sum(1 for _ in pos.open()) - 1, 0)} fitted parts placed on the front')
    print(f'  {bom.name}: {counts[True][1]} fitted parts in {counts[True][0]} lines, {counts[False][1]} unfitted footprints in {counts[False][0]} lines')
    print(f'  {kit.name}: {len(kit_rows)} lines for a DigiKey upload; what it leaves out is in gxb-digikey-kit.txt')
    if no_mpn:
        print(f'  fitted parts with no part number in the circuit files (first reference of each line): {" ".join(no_mpn)}')
    print(f'  {len(plots)} PDF plots in pdf/; pictures: {", ".join(p.name for p in pics)}')
    for n in notes + render_notes + problems:
        print(f'  {n}')
    print(f'  {zip_path.name}: {len(zipfile.ZipFile(zip_path).namelist())} files for upload')


if __name__ == '__main__':
    main()
