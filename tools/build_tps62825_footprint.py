"""KiCad footprint for TI's DMQ0006A package (VSON-HR, 6 pins, 1.5 x 1.5 mm), the TPS62825DMQR buck regulator.

On the ESP32-P4 beta board this is the unfitted alternate 3.3 V regulator. KiCad 10.0.8 has a generic
WSON-6_1.5x1.5mm_P0.5mm, but its pads are equal and turned a quarter turn against TI's; this package has three
short pads on one side and three long ones on the other.

Every dimension is from TI's own drawing 4222645/E 09/2023 in datasheets/power/TI_TPS6282x_TPS62825_datasheet.pdf
(SLVSEF9I), read as page images:
  - package outline, PDF page 32: body 1.5 x 1.5 mm (1.45 to 1.55), 1.0 mm high at most, 0.5 mm pitch;
  - "Example board layout", PDF page 33 (top view, pin 1 at the top left): pads 1 to 3 are 0.6 x 0.25 mm centred
    0.65 mm left of the package centre line; pads 6, 5 and 4 are 1.0 x 0.2 mm centred 0.45 mm right of it; rows
    0.5 mm apart; corner radius 0.05 mm;
  - "Example stencil design", PDF page 34: paste equals the pad.
Pin numbers and names are from the same datasheet, Figure 5-1 and Table 5-1 on page 3. That figure is a BOTTOM
view; the land pattern is the top view and is what is drawn here: 1 EN, 2 PG, 3 FB down the left side; 6 VIN,
5 SW, 4 GND down the right side.

TI prefers mask-defined pads for this package and also draws the ordinary form with at most 0.05 mm of mask
expansion; the ordinary form is used here with 0.05 mm, which leaves a 0.15 mm mask web between the left pads.
Chosen here, not TI's: that choice, the 0.25 mm courtyard margin and the silk mark.

Run:  python3 tools/build_tps62825_footprint.py
"""
from pathlib import Path

LIBRARY = Path(__file__).resolve().parents[1] / 'hardware/beta/GXB.pretty'
NAME = 'TI_DMQ0006A_VSON-HR-6_1.5x1.5mm_P0.5mm'

# TI drawing 4222645/E, millimetres.
BODY, HEIGHT = 1.5, 1.0
PITCH = 0.5
LEFT_X, LEFT_W, LEFT_H = -0.65, 0.6, 0.25     # pads 1 to 3
RIGHT_X, RIGHT_W, RIGHT_H = 0.45, 1.0, 0.2    # pads 6, 5, 4
CORNER_R = 0.05
NAMES = {'1': 'EN', '2': 'PG', '3': 'FB', '4': 'GND', '5': 'SW', '6': 'VIN'}

# Chosen here.
MASK_MARGIN = 0.05
COURTYARD = 0.25


def pads():
    """(number, x, y, width, height) in KiCad's view: pin 1 top left, y down."""
    out = [(str(i + 1), LEFT_X, round(-0.5 + i * PITCH, 3), LEFT_W, LEFT_H) for i in range(3)]
    out += [(str(6 - i), RIGHT_X, round(-0.5 + i * PITCH, 3), RIGHT_W, RIGHT_H) for i in range(3)]
    return out


def footprint():
    stroke = '(stroke (width {w}) (type solid))'
    font = '(effects (font (size {s} {s}) (thickness {t})))'
    order = ', '.join(f'{n} {NAMES[n]}' for n in sorted(NAMES, key=int))
    o = [f'(footprint "{NAME}"',
         '\t(version 20260206)',
         '\t(generator "global-x-camera-tools")',
         '\t(layer "F.Cu")',
         '\t(descr "TI DMQ0006A, VSON-HR 6 pins, 1.5 x 1.5 x 1 mm, 0.5 mm pitch, no thermal pad (TPS62825DMQR). Land pattern from '
         f'TI drawing 4222645/E in the TPS6282x datasheet SLVSEF9I. Pads: {order}. Draft: not yet checked against a part.")',
         '\t(tags "TI VSON-HR HotRod DMQ TPS62825 buck")',
         f'\t(property "Reference" "REF**" (at 0 {-BODY / 2 - 1.0} 0) (layer "F.SilkS") {font.format(s=0.8, t=0.12)})',
         f'\t(property "Value" "{NAME}" (at 0 {BODY / 2 + 1.0} 0) (layer "F.Fab") {font.format(s=0.5, t=0.08)})',
         f'\t(solder_mask_margin {MASK_MARGIN})',
         '\t(attr smd)']
    # Fabrication layer: the body with the pin 1 corner cut.
    half, cut = BODY / 2, 0.35
    outline = [(-half + cut, -half), (half, -half), (half, half), (-half, half), (-half, -half + cut)]
    pts = ' '.join(f'(xy {x} {y})' for x, y in outline)
    o.append(f'\t(fp_poly (pts {pts}) {stroke.format(w=0.1)} (fill no) (layer "F.Fab"))')
    o.append(f'\t(fp_text user "${{REFERENCE}}" (at 0 0 0) (layer "F.Fab") {font.format(s=0.35, t=0.05)})')
    # Silk: one short bar above pad 1. Nothing else.
    bar_y = round(-0.5 - LEFT_H / 2 - MASK_MARGIN - 0.2, 3)
    o.append(f'\t(fp_line (start {round(LEFT_X - LEFT_W / 2, 3)} {bar_y}) (end {round(LEFT_X + LEFT_W / 2, 3)} {bar_y}) {stroke.format(w=0.12)} (layer "F.SilkS"))')
    # Courtyard: the pads reach 0.95 mm from the centre on both sides, beyond the 0.75 mm body.
    cx = round(max(abs(x) + w / 2 for _, x, _, w, _ in pads()) + COURTYARD, 3)
    cy = round(BODY / 2 + COURTYARD, 3)
    o.append(f'\t(fp_rect (start {-cx} {-cy}) (end {cx} {cy}) {stroke.format(w=0.05)} (fill no) (layer "F.CrtYd"))')
    for number, x, y, w, h in pads():
        o.append(f'\t(pad "{number}" smd roundrect (at {x} {y}) (size {w} {h}) (layers "F.Cu" "F.Mask" "F.Paste") '
                 f'(roundrect_rratio {round(CORNER_R / h, 3)}))')
    o.append('\t(embedded_fonts no)')
    o.append(')')
    return '\n'.join(o) + '\n'


def checks():
    """What TI's drawing fixes; raises if a constant is changed carelessly."""
    p = {n: (x, y, w, h) for n, x, y, w, h in pads()}
    assert sorted(p) == ['1', '2', '3', '4', '5', '6']
    assert [p[n][1] for n in ('1', '2', '3')] == [-0.5, 0.0, 0.5], 'pads 1 to 3 run down the left side'
    assert [p[n][1] for n in ('6', '5', '4')] == [-0.5, 0.0, 0.5], 'pads 6 to 4 run down the right side'
    assert all(p[n][0] < 0 for n in '123') and all(p[n][0] > 0 for n in '456')
    assert all(p[n][2] > p['1'][2] for n in '456'), 'the long pads are VIN, SW and GND'
    gap_across = (p['6'][0] - p['6'][2] / 2) - (p['1'][0] + p['1'][2] / 2)
    assert abs(gap_across - 0.3) < 1e-9, gap_across
    assert abs((p['1'][0] - p['1'][2] / 2) + 0.95) < 1e-9 and abs((p['6'][0] + p['6'][2] / 2) - 0.95) < 1e-9
    assert PITCH - LEFT_H - 2 * MASK_MARGIN >= 0.15 - 1e-9, 'mask web under 0.15 mm'
    assert MASK_MARGIN <= 0.05
    text = footprint()
    assert 'thru_hole' not in text and text.count('(') == text.count(')')


def main():
    checks()
    LIBRARY.mkdir(parents=True, exist_ok=True)
    (LIBRARY / f'{NAME}.kicad_mod').write_text(footprint())
    for number, x, y, w, h in pads():
        print(f'{number} {NAMES[number]:3} ({x:5.2f}, {y:5.2f})  {w:.2f} x {h:.2f}')
    print(f'body {BODY} x {BODY} x {HEIGHT} mm; mask expansion {MASK_MARGIN} mm')


if __name__ == '__main__':
    main()
