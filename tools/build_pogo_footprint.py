"""KiCad footprint for the programming pads: five pogo-pin lands, one part.

The owner chose five pads on November 30, 2026 (docs/decisions/NOTES.md):
GND, 3.3 V in, UART TX, UART RX and BOOT. The fixture feeds 3.3 V straight
onto the rail and is made by the owner. The placement draft
(tools/build_p4_placement_preview.py) allows the cluster 9.0 x 5.0 mm.

Nothing here comes from a part's datasheet; every figure is chosen:

- Two rows on a 2.54 mm grid, three positions by two, the sixth left empty.
  Five pads in one row do not fit 9 mm at 2.0 or 2.54 mm pitch. The 2.54 mm
  grid is the pitch of perfboard and of the common 2 x 3 pogo clip, so a
  fixture can be built on either. The empty position keys the fixture: turned
  half a turn, its ground pin lands on bare mask.
- Pads are 1.5 x 1.0 mm ovals, long axis along the row. A 1.5 mm round pad
  leaves no room to print a name beside it inside 5 mm; the oval keeps the
  1.5 mm target across the row and gives 1.0 mm along it, the usual land for
  a 1.0 mm (P75) probe.
- Each pad's function is printed under it, 0.8 mm high, 0.12 mm line.
  TX is the module's output (GPIO37, where the ROM prints) and goes to the
  adapter's receive pin; RX is the module's input (GPIO38).
- Copper and mask opening only: no paste, so a stencil leaves the lands flat.
- The courtyard is a 7.2 x 5.0 mm box, inside the 9.0 x 5.0 mm allowed. The
  top row's copper is 0.15 mm inside it, the end pads 0.31 mm; everything
  printed is inside it too.

Pads: 1 GND, 2 3V3, 3 TX on the top row from the left; 4 RX, 5 BOOT on the
bottom row from the left; bottom right empty.

Run:  python tools/build_pogo_footprint.py
"""
from pathlib import Path

LIBRARY = Path(__file__).resolve().parents[1] / 'hardware/beta/GXB.pretty'
NAME = 'Pogo_2x3_5Pads_P2.54mm'

ALLOWED_W, ALLOWED_H = 9.0, 5.0                 # the placement draft's block
BOX_W, BOX_H = 7.2, 5.0                         # what the cluster takes: its courtyard
PITCH = 2.54
PAD_W, PAD_H = 1.5, 1.0
TOP_MARGIN = 0.15                             # top row's copper to the box edge
ROW_Y = (-BOX_H / 2 + TOP_MARGIN + PAD_H / 2, -BOX_H / 2 + TOP_MARGIN + PAD_H / 2 + PITCH)      # -1.85, 0.69
FUNCTIONS = ('GND', '3V3', 'TX', 'RX', 'BOOT')            # pads 1 to 5
POSITION = ((0, 0), (1, 0), (2, 0), (0, 1), (1, 1))       # (column, row) of pads 1 to 5; (2, 1) stays empty

# Lettering: KiCad's stroke font, 0.8 mm high, 0.6 mm wide, 0.12 mm line. Drawn sizes as measured with pcbnew
# 10.0.8 (PCB_TEXT.GetEffectiveTextShape): the line reaches 0.50 mm above and 0.42 mm below the text's anchor.
TEXT_H, TEXT_W, TEXT_T = 0.8, 0.6, 0.12
TEXT_ABOVE, TEXT_BELOW = 0.50, 0.42
DRAWN_W = {'GND': 1.72, '3V3': 1.58, 'TX': 1.01, 'RX': 1.06, 'BOOT': 2.23}
LABEL_GAP = 0.2                               # pad copper to the top of its name


def pads():
    """(name, function, x, y) for pads 1 to 5."""
    return [(str(i + 1), FUNCTIONS[i], (col - 1) * PITCH, ROW_Y[row]) for i, (col, row) in enumerate(POSITION)]


def labels():
    """(text, x, anchor y, top, bottom) of each printed name: under its pad."""
    out = []
    for _, function, x, y in pads():
        top = y + PAD_H / 2 + LABEL_GAP
        out.append((function, x, round(top + TEXT_ABOVE, 4), round(top, 4), round(top + TEXT_ABOVE + TEXT_BELOW, 4)))
    return out


def r(v):
    return round(v + 0.0, 4)


def footprint():
    stroke = '(stroke (width {w}) (type solid))'
    font = '(effects (font (size {h} {w}) (thickness {t})))'
    order = ', '.join(f'{name} {function}' for name, function, _, _ in pads())
    empty_x, empty_y = PITCH, ROW_Y[1]
    o = [f'(footprint "{NAME}"',
         '\t(version 20260206)',
         '\t(generator "global-x-camera-tools")',
         '\t(layer "F.Cu")',
         f'\t(descr "Programming pads for a pogo-pin fixture: five {PAD_W:g} x {PAD_H:g} mm lands on a {PITCH:g} mm grid, three by two with the '
         f'bottom right position empty, inside {BOX_W:g} x {BOX_H:g} mm. Pads {order}. TX is the module\'s output, RX its input. '
         'The fixture feeds 3.3 V into pad 2. No part is fitted.")',
         '\t(tags "pogo test pads programming UART")',
         f'\t(property "Reference" "REF**" (at {r(empty_x)} {r(empty_y)} 0) (layer "F.Fab") {font.format(h=0.5, w=0.5, t=0.08)})',
         f'\t(property "Value" "{NAME}" (at 0 {r(BOX_H / 2 + 1.0)} 0) (layer "F.Fab") {font.format(h=0.8, w=0.8, t=0.12)})',
         '\t(attr smd exclude_from_pos_files exclude_from_bom)']
    o.append(f'\t(fp_rect (start {r(-BOX_W / 2)} {r(-BOX_H / 2)}) (end {r(BOX_W / 2)} {r(BOX_H / 2)}) {stroke.format(w=0.1)} (fill no) (layer "F.Fab"))')
    o.append(f'\t(fp_rect (start {r(-BOX_W / 2)} {r(-BOX_H / 2)}) (end {r(BOX_W / 2)} {r(BOX_H / 2)}) {stroke.format(w=0.05)} (fill no) (layer "F.CrtYd"))')
    for text, x, y, _, _ in labels():
        o.append(f'\t(fp_text user "{text}" (at {r(x)} {r(y)} 0) (layer "F.SilkS") {font.format(h=TEXT_H, w=TEXT_W, t=TEXT_T)})')
    for name, _, x, y in pads():
        o.append(f'\t(pad "{name}" smd oval (at {r(x)} {r(y)}) (size {PAD_W} {PAD_H}) (layers "F.Cu" "F.Mask"))')
    o.append('\t(embedded_fonts no)')
    o.append(')')
    return '\n'.join(o) + '\n'


def checks():
    """What the cluster has to keep; raises if a constant is changed carelessly."""
    p = pads()
    assert BOX_W <= ALLOWED_W and BOX_H <= ALLOWED_H, 'the cluster is larger than the block the placement allows'
    assert [name for name, _, _, _ in p] == ['1', '2', '3', '4', '5']
    assert [function for _, function, _, _ in p] == ['GND', '3V3', 'TX', 'RX', 'BOOT']
    assert len({(x, y) for _, _, x, y in p}) == 5
    for _, _, x, y in p:
        assert abs(x) + PAD_W / 2 <= BOX_W / 2 - 0.25 and abs(y) + PAD_H / 2 <= BOX_H / 2 - TOP_MARGIN + 1e-9, 'pad outside the box'
        assert abs(x / PITCH - round(x / PITCH)) < 1e-9, 'pad off the grid'
    assert abs(ROW_Y[1] - ROW_Y[0] - PITCH) < 1e-9
    assert PITCH - PAD_W >= 1.0 and PITCH - PAD_H >= 1.0, 'pads closer than 1 mm'
    spans = []
    for text, x, _, top, bottom in labels():
        half = DRAWN_W[text] / 2
        assert abs(x) + half <= BOX_W / 2 - 0.15 and bottom <= BOX_H / 2 - 0.15, f'{text} is not inside the box'
        for _, _, px, py in p:                # clear of every pad's copper by 0.2 mm (0.15 mm of its mask opening)
            gap_x = abs(x - px) - half - PAD_W / 2
            gap_y = max(top - (py + PAD_H / 2), (py - PAD_H / 2) - bottom)
            assert max(gap_x, gap_y) >= 0.2 - 1e-9, f'{text} is within 0.2 mm of a pad'
        spans.append((x - half, x + half, top, bottom))
    for i, a in enumerate(spans):
        for b in spans[i + 1:]:
            apart = max(b[0] - a[1], a[0] - b[1], b[2] - a[3], a[2] - b[3])
            assert apart >= 0.3, 'two names closer than 0.3 mm'
    text = footprint()
    assert 'thru_hole' not in text and 'F.Paste' not in text
    assert text.count('(') == text.count(')')
    try:                                      # the measured lettering sizes, where pcbnew is at hand
        import pcbnew
    except ImportError:
        return
    board = pcbnew.BOARD()
    for word, width in DRAWN_W.items():
        t = pcbnew.PCB_TEXT(board)
        t.SetText(word)
        t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(TEXT_W), pcbnew.FromMM(TEXT_H)))
        t.SetTextThickness(pcbnew.FromMM(TEXT_T))
        box = t.GetEffectiveTextShape().BBox()
        assert abs(pcbnew.ToMM(box.GetWidth()) - width) < 0.03, f'{word} is drawn {pcbnew.ToMM(box.GetWidth()):.2f} mm wide'
        assert -pcbnew.ToMM(box.GetTop()) <= TEXT_ABOVE + 0.01 and pcbnew.ToMM(box.GetBottom()) <= TEXT_BELOW + 0.01, word


def main():
    checks()
    LIBRARY.mkdir(parents=True, exist_ok=True)
    (LIBRARY / f'{NAME}.kicad_mod').write_text(footprint())
    for name, function, x, y in pads():
        print(f'{name} {function:4}  ({x:5.2f}, {y:5.2f})  {PAD_W} x {PAD_H} oval')
    print(f'courtyard {BOX_W:g} x {BOX_H:g} mm, inside the {ALLOWED_W:g} x {ALLOWED_H:g} mm allowed; rows {PITCH} mm apart; the bottom right position is empty')


if __name__ == '__main__':
    main()
