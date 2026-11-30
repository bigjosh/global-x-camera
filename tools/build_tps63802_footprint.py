"""KiCad footprint for TI's DLA0010A package (VSON-HR, 10 pins, 2 x 3 mm), the TPS63802DLAR buck-boost regulator.

KiCad 10.0.8 has no footprint for this package: the nearest standard ones (Texas_S-PVSON-N10, VSON-10-1EP 3 x 3 mm)
have a thermal pad and another body, and this "HotRod" package has neither a thermal pad nor equal pads.

Every dimension is from TI's own drawing 4223750/D 03/2019 in datasheets/power/TI_TPS63802_datasheet.pdf
(SLVSEU9D), read as page images:
  - package outline, PDF page 35: body 2.0 x 3.0 mm (1.9 to 2.1 by 2.9 to 3.1), 1.0 mm high at most, pin 1 at the
    top left in the top view, terminals 0.25 mm wide on a 0.5 mm pitch;
  - "Example board layout", PDF page 36: pads 1 to 5 are 0.6 x 0.25 mm centred 0.9 mm left of the package centre
    line; pads 10, 9, 7 and 6 are 0.9 x 0.25 mm centred 0.75 mm right of it; pad 8 (power ground) is 1.3 x 0.25 mm
    centred 0.55 mm right of it; rows are 0.5 mm apart, the outer rows 2.0 mm apart; corner radius 0.05 mm; solder
    mask not defined by the copper (TI's preferred form), 0.07 mm at most all round;
  - "Example stencil design", PDF page 37: paste equals the pad everywhere except pad 8, which gets two
    0.55 x 0.25 mm apertures centred 0.175 mm and 0.925 mm right of the centre line (83% coverage).
Pin numbers and names are from the same datasheet, Figure 7-1 and Table 7-1 on page 4 (top view): 1 EN, 2 MODE,
3 AGND, 4 FB, 5 PG down the left side; 10 VIN, 9 L1, 8 GND, 7 L2, 6 VOUT down the right side.

The footprint is drawn as KiCad wants it: looking at the parts side, x to the right, y down, pin 1 at the top left.
Chosen here, not TI's: the 0.05 mm mask expansion (inside TI's 0.07 mm limit; it leaves a 0.15 mm mask web between
pads, to be checked against the fabricator's figure for matte black), the 0.25 mm courtyard margin and the silk mark.

Run:  python3 tools/build_tps63802_footprint.py
"""
from pathlib import Path

LIBRARY = Path(__file__).resolve().parents[1] / 'hardware/beta/GXB.pretty'
NAME = 'TI_DLA0010A_VSON-HR-10_2x3mm_P0.5mm'

# TI drawing 4223750/D, millimetres.
BODY_W, BODY_H, HEIGHT = 2.0, 3.0, 1.0
PITCH = 0.5
PAD_H = 0.25
LEFT_X, LEFT_W = -0.9, 0.6                    # pads 1 to 5
RIGHT_X, RIGHT_W = 0.75, 0.9                  # pads 10, 9, 7, 6
GND_X, GND_W = 0.55, 1.3                      # pad 8
GND_PASTE = ((0.175, 0.55), (0.925, 0.55))    # (centre x, width) of the two paste apertures on pad 8
CORNER_R = 0.05
NAMES = {'1': 'EN', '2': 'MODE', '3': 'AGND', '4': 'FB', '5': 'PG', '6': 'VOUT', '7': 'L2', '8': 'GND', '9': 'L1', '10': 'VIN'}

# Chosen here.
MASK_MARGIN = 0.05
COURTYARD = 0.25


def pads():
    """(number, x, y, width, height) in KiCad's view: pin 1 top left, y down."""
    out = []
    for i in range(5):                                        # 1 to 5 down the left side
        out.append((str(i + 1), LEFT_X, round(-1.0 + i * PITCH, 3), LEFT_W, PAD_H))
    for i in range(5):                                        # 10 down to 6 on the right side
        number = str(10 - i)
        x, w = (GND_X, GND_W) if number == '8' else (RIGHT_X, RIGHT_W)
        out.append((number, x, round(-1.0 + i * PITCH, 3), w, PAD_H))
    return out


def footprint():
    stroke = '(stroke (width {w}) (type solid))'
    font = '(effects (font (size {s} {s}) (thickness {t})))'
    ratio = round(CORNER_R / PAD_H, 3)
    order = ', '.join(f'{n} {NAMES[n]}' for n in sorted(NAMES, key=int))
    o = [f'(footprint "{NAME}"',
         '\t(version 20260206)',
         '\t(generator "global-x-camera-tools")',
         '\t(layer "F.Cu")',
         '\t(descr "TI DLA0010A, VSON-HR 10 pins, 2 x 3 x 1 mm, 0.5 mm pitch, no thermal pad (TPS63802DLAR). Land pattern and '
         f'stencil from TI drawing 4223750/D in the TPS63802 datasheet SLVSEU9D. Pads: {order}. Draft: not yet checked against a part.")',
         '\t(tags "TI VSON-HR HotRod DLA TPS63802 buck-boost")',
         f'\t(property "Reference" "REF**" (at 0 {-BODY_H / 2 - 1.0} 0) (layer "F.SilkS") {font.format(s=0.8, t=0.12)})',
         f'\t(property "Value" "{NAME}" (at 0 {BODY_H / 2 + 1.0} 0) (layer "F.Fab") {font.format(s=0.5, t=0.08)})',
         f'\t(solder_mask_margin {MASK_MARGIN})',
         '\t(attr smd)']
    # Fabrication layer: the body with the pin 1 corner cut.
    hw, hh, cut = BODY_W / 2, BODY_H / 2, 0.5
    outline = [(-hw + cut, -hh), (hw, -hh), (hw, hh), (-hw, hh), (-hw, -hh + cut)]
    pts = ' '.join(f'(xy {x} {y})' for x, y in outline)
    o.append(f'\t(fp_poly (pts {pts}) {stroke.format(w=0.1)} (fill no) (layer "F.Fab"))')
    o.append(f'\t(fp_text user "${{REFERENCE}}" (at 0 0 90) (layer "F.Fab") {font.format(s=0.5, t=0.08)})')
    # Silk: one short bar above pad 1, outside the pad and the body corner. Nothing else.
    bar_y = round(-1.0 - PAD_H / 2 - MASK_MARGIN - 0.2, 3)
    o.append(f'\t(fp_line (start {round(LEFT_X - LEFT_W / 2, 3)} {bar_y}) (end {round(LEFT_X + LEFT_W / 2, 3)} {bar_y}) {stroke.format(w=0.12)} (layer "F.SilkS"))')
    # Courtyard: the pads reach 1.2 mm from the centre, beyond the 1.0 mm body.
    cx = round(max(abs(x) + w / 2 for _, x, _, w, _ in pads()) + COURTYARD, 3)
    cy = round(BODY_H / 2 + COURTYARD, 3)
    o.append(f'\t(fp_rect (start {-cx} {-cy}) (end {cx} {cy}) {stroke.format(w=0.05)} (fill no) (layer "F.CrtYd"))')
    # Pads. Pad 8 carries no paste of its own: two paste-only apertures follow it.
    for number, x, y, w, h in pads():
        layers = '"F.Cu" "F.Mask"' if number == '8' else '"F.Cu" "F.Mask" "F.Paste"'
        o.append(f'\t(pad "{number}" smd roundrect (at {x} {y}) (size {w} {h}) (layers {layers}) (roundrect_rratio {ratio}))')
    for x, w in GND_PASTE:
        o.append(f'\t(pad "" smd roundrect (at {x} 0) (size {w} {PAD_H}) (layers "F.Paste") (roundrect_rratio {ratio}))')
    o.append('\t(embedded_fonts no)')
    o.append(')')
    return '\n'.join(o) + '\n'


def checks():
    """What TI's drawing fixes; raises if a constant is changed carelessly."""
    p = {n: (x, y, w, h) for n, x, y, w, h in pads()}
    assert sorted(p, key=int) == [str(i) for i in range(1, 11)]
    assert [p[str(i)][1] for i in range(1, 6)] == [-1.0, -0.5, 0.0, 0.5, 1.0], 'pads 1 to 5 run down the left side'
    assert [p[str(i)][1] for i in (10, 9, 8, 7, 6)] == [-1.0, -0.5, 0.0, 0.5, 1.0], 'pads 10 to 6 run down the right side'
    assert all(p[str(i)][0] < 0 for i in range(1, 6)) and all(p[str(i)][0] > 0 for i in range(6, 11))
    right_edge = {n: round(x + w / 2, 3) for n, (x, y, w, h) in p.items() if int(n) >= 6}
    assert set(right_edge.values()) == {1.2}, right_edge                 # pad 8 ends level with its neighbours
    assert abs((p['8'][0] - p['8'][2] / 2) - (-0.1)) < 1e-9              # and starts 0.1 mm left of the centre line
    gap_across = (p['8'][0] - p['8'][2] / 2) - (p['3'][0] + p['3'][2] / 2)
    assert abs(gap_across - 0.5) < 1e-9, gap_across                      # pad 3 to pad 8, the closest pair across the part
    assert abs(PITCH - PAD_H - 0.25) < 1e-9                              # copper gap between neighbours in a column
    assert PITCH - PAD_H - 2 * MASK_MARGIN >= 0.15 - 1e-9, 'mask web under 0.15 mm'
    assert MASK_MARGIN <= 0.07
    lo = min(x - w / 2 for x, w in GND_PASTE)
    hi = max(x + w / 2 for x, w in GND_PASTE)
    assert abs(lo - (-0.1)) < 1e-9 and abs(hi - 1.2) < 1e-9, 'paste apertures do not span pad 8'
    assert abs(sum(w for _, w in GND_PASTE) / GND_W - 0.846) < 0.02      # TI prints 83% with rounded corners
    text = footprint()
    assert 'thru_hole' not in text and text.count('(') == text.count(')')


def main():
    checks()
    LIBRARY.mkdir(parents=True, exist_ok=True)
    (LIBRARY / f'{NAME}.kicad_mod').write_text(footprint())
    for number, x, y, w, h in pads():
        print(f'{number:>2} {NAMES[number]:5} ({x:5.2f}, {y:5.2f})  {w:.2f} x {h:.2f}')
    print(f'body {BODY_W} x {BODY_H} x {HEIGHT} mm; pad 8 paste in two apertures; mask expansion {MASK_MARGIN} mm')


if __name__ == '__main__':
    main()
