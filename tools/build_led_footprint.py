"""KiCad footprint for the SunLED XZMDKCBDDG45S-9 RGB LED, mounted lens-down over a hole.

On the beta board the LED sits on the parts side with its lens against the
board and shines through a 3.2 mm unplated hole to the back, the user's side.
The footprint owns that hole: the board script must not draw a second one.

Every dimension is SunLED's (datasheets/controls/SunLED_XZMDKCBDDG45S-9_datasheet.pdf,
XDSB4904 V12-Z of May 5, 2023; the copy on sunledusa.com on November 30, 2026
is byte for byte the stored file):

- p.4 "Recommended Soldering Pattern" (tolerance +/-0.1): four lands 1.4 long,
  5.2 between the land centres of the two columns, 2.25 over the outside of a
  column and 0.65 between its two lands, so each land is 0.8 wide on a 1.45
  pitch; a hole of 3.2 +/-0.1 on the centre. Land to hole: 0.3.
- p.1 "Package Schematics": body 3.2 x 2.8, 5.2 over the gull-wing leads, lead
  width 0.75 with 0.7 between the two leads of a side, lens 2.4 in diameter,
  1.9 +/-0.2 high. Pin 1 is at the corner with the polarity mark; seen as the
  drawing shows the part, 1 is top right, 2 top left, 3 bottom left, 4 bottom
  right. The circuit beside it: 2 is the common anode, 1 the red cathode,
  3 blue, 4 green.

Which face the drawings show. The lens circle and the polarity mark are drawn
dashed (hidden) in the p.1 plan, and the step of the body's back is drawn
solid; in the side view below it the reflector cup opens toward the lead
feet. The plan is therefore the part seen from its back, lens away from the
viewer, which is how it is seen on the board from the parts side. The p.4
land pattern shows the part's outline the same way round (mark top right) and
the tape drawing on p.4, seen from the cover tape, has the same handedness;
its section shows the part lens-down in the pocket, back toward the cover
tape, so that view is of the back. The p.4 mounting sketch settles it without
line styles: it shows the soldered part from above, and the small square mark
on the ledge of its back is at the far lead side, left end as drawn. Turned
so that side is to the right, the mark is at the top right, where the p.1
plan has it beside pin 1 (checked by the verifier, November 30).
So the footprint copies the land pattern as drawn, with no mirroring: it is
already KiCad's view (looking at the parts side, x right, y down). The frozen
parts list says the opposite ("pin numbers are drawn from the lens side");
that reading would mirror pads 1 and 2, and 4 and 3. Meter the first LED
before soldering: held lens down, leads left and right, marked corner at the
top right, the common anode must be the top-left lead.

Run:  python3 tools/build_led_footprint.py
"""
import math
from pathlib import Path

LIBRARY = Path(__file__).resolve().parents[1] / 'hardware/beta/GXB.pretty'
NAME = 'SUNLED_XZMDKCBDDG45S-9_LensDown'

# SunLED land pattern, p.4, millimetres, seen from the parts side: origin on the hole centre, +x right, +y down.
LAND_L = 1.4                                  # along the lead
COLUMN_PITCH = 5.2                            # between the land centres of the left and right columns
COLUMN_OUTSIDE, LAND_GAP = 2.25, 0.65         # over the two lands of a column; between them
LAND_W = (COLUMN_OUTSIDE - LAND_GAP) / 2      # 0.8
LAND_Y = LAND_GAP / 2 + LAND_W / 2            # 0.725 from the centre line
HOLE_D, HOLE_TOL = 3.2, 0.1                   # unplated, through every layer

# SunLED package, p.1.
BODY_W, BODY_H = 3.2, 2.8
LEAD_SPAN, LEAD_W, LEAD_GAP = 5.2, 0.75, 0.7  # over the lead tips; width of a lead; between the two leads of a side
LENS_D = 2.4
HEIGHT, HEIGHT_TOL = 1.9, 0.2
PINS = {'1': ('red cathode', +1, -1), '2': ('common anode', -1, -1),      # name, side of x, side of y (y down)
        '3': ('blue cathode', -1, +1), '4': ('green cathode', +1, +1)}

COURTYARD = 0.25


def pads():
    """(name, x, y, width, height), KiCad view."""
    return [(name, sx * COLUMN_PITCH / 2, sy * LAND_Y, LAND_L, LAND_W) for name, (_, sx, sy) in PINS.items()]


def r(v):
    return round(v + 0.0, 4)


def footprint():
    stroke = '(stroke (width {w}) (type solid))'
    font = '(effects (font (size {s} {s}) (thickness {t})))'
    order = ', '.join(f'{name} {PINS[name][0]}' for name in sorted(PINS))
    half_x = COLUMN_PITCH / 2 + LAND_L / 2 + COURTYARD
    half_y = HOLE_D / 2 + COURTYARD
    o = [f'(footprint "{NAME}"',
         '\t(version 20260206)',
         '\t(generator "global-x-camera-tools")',
         '\t(layer "F.Cu")',
         '\t(descr "SunLED XZMDKCBDDG45S-9 RGB LED, 3.2 x 2.8 mm gull-wing, mounted lens-down on the parts side over a '
         f'{HOLE_D} +/-{HOLE_TOL} mm unplated hole, which this footprint owns; it shines through the board to the back. '
         f'Land pattern and hole from the datasheet p.4, drawn as seen from the parts side. Pads {order}. '
         'Draft: not yet checked against a part.")',
         '\t(tags "LED RGB reverse mount SunLED PLCC4")',
         f'\t(property "Reference" "REF**" (at 0 {r(-half_y - 0.9)} 0) (layer "F.SilkS") {font.format(s=1, t=0.15)})',
         f'\t(property "Value" "{NAME}" (at 0 {r(half_y + 0.9)} 0) (layer "F.Fab") {font.format(s=1, t=0.15)})',
         '\t(attr smd)']
    # Fabrication layer: body, leads, the lens behind the body, the marked corner.
    bx, by = BODY_W / 2, BODY_H / 2
    o.append(f'\t(fp_rect (start {-bx} {-by}) (end {bx} {by}) {stroke.format(w=0.1)} (fill no) (layer "F.Fab"))')
    lead_y = LEAD_GAP / 2 + LEAD_W / 2
    for sx in (-1, 1):
        for sy in (-1, 1):
            o.append(f'\t(fp_rect (start {r(sx * bx)} {r(sy * lead_y - LEAD_W / 2)}) (end {r(sx * LEAD_SPAN / 2)} {r(sy * lead_y + LEAD_W / 2)}) '
                     f'{stroke.format(w=0.1)} (fill no) (layer "F.Fab"))')
    o.append(f'\t(fp_circle (center 0 0) (end {LENS_D / 2} 0) {stroke.format(w=0.1)} (fill no) (layer "F.Fab"))')
    o.append(f'\t(fp_line (start {r(bx - 0.6)} {-by}) (end {bx} {r(-by + 0.6)}) {stroke.format(w=0.1)} (layer "F.Fab"))')
    o.append(f'\t(fp_text user "${{REFERENCE}}" (at 0 {r(half_y + 2.2)} 0) (layer "F.Fab") {font.format(s=0.8, t=0.12)})')
    # Notes.
    o.append(f'\t(fp_text user "lens down, through the {HOLE_D} mm hole; the marked corner is pin 1, the mark is on the lens face" '
             f'(at 0 {r(half_y + 3.4)} 0) (layer "Cmts.User") {font.format(s=0.6, t=0.09)})')
    o.append(f'\t(fp_text user "{order}" (at 0 {r(half_y + 4.4)} 0) (layer "Cmts.User") {font.format(s=0.6, t=0.09)})')
    # Silk: one dot above pad 1, clear of the pads, the body and the hole.
    dx, dy = COLUMN_PITCH / 2, -(LAND_Y + LAND_W / 2 + 0.35)
    o.append(f'\t(fp_circle (center {r(dx)} {r(dy)}) (end {r(dx + 0.1)} {r(dy)}) {stroke.format(w=0.15)} (fill yes) (layer "F.SilkS"))')
    # Courtyard: over the lands and the hole.
    o.append(f'\t(fp_rect (start {r(-half_x)} {r(-half_y)}) (end {r(half_x)} {r(half_y)}) {stroke.format(w=0.05)} (fill no) (layer "F.CrtYd"))')
    # Pads, then the hole.
    for name, x, y, w, h in pads():
        o.append(f'\t(pad "{name}" smd rect (at {r(x)} {r(y)}) (size {r(w)} {r(h)}) (layers "F.Cu" "F.Mask" "F.Paste"))')
    o.append(f'\t(pad "" np_thru_hole circle (at 0 0) (size {HOLE_D} {HOLE_D}) (drill {HOLE_D}) (layers "*.Cu" "*.Mask"))')
    o.append('\t(embedded_fonts no)')
    o.append(')')
    return '\n'.join(o) + '\n'


def checks():
    """What the land pattern has to keep; raises if a constant is changed carelessly."""
    assert abs(LAND_W - 0.8) < 1e-9 and abs(LAND_Y - 0.725) < 1e-9, (LAND_W, LAND_Y)
    assert abs(LAND_Y - (LEAD_GAP / 2 + LEAD_W / 2)) < 1e-9, 'land centres are not on the lead centres'
    assert LAND_W >= LEAD_W, 'land narrower than the lead'
    assert abs(COLUMN_PITCH - LEAD_SPAN) < 1e-9, 'land centres are not under the lead tips'
    p = {name: (x, y) for name, x, y, _, _ in pads()}
    assert p['1'][0] > 0 > p['1'][1] and p['2'][0] < 0 and p['2'][1] < 0, 'pin 1 top right, pin 2 top left'
    assert p['3'][0] < 0 < p['3'][1] and p['4'][0] > 0 and p['4'][1] > 0, 'pin 3 bottom left, pin 4 bottom right'
    for name, x, y, w, h in pads():
        nearest = math.hypot(max(abs(x) - w / 2, 0), max(abs(y) - h / 2, 0))        # land to hole centre
        assert nearest - HOLE_D / 2 >= 0.3 - 1e-9, (name, round(nearest - HOLE_D / 2, 3))
    assert HOLE_D > BODY_H and HOLE_D <= BODY_W, 'the hole is wider than the body is tall and no wider than it is long'
    assert HOLE_D >= LENS_D + 0.6, 'hole too tight round the lens'
    text = footprint()
    assert text.count('(') == text.count(')') and text.count('np_thru_hole') == 1


def main():
    checks()
    LIBRARY.mkdir(parents=True, exist_ok=True)
    (LIBRARY / f'{NAME}.kicad_mod').write_text(footprint())
    for name, x, y, w, h in pads():
        print(f'{name} {PINS[name][0]:13}  KiCad ({x:5.2f}, {y:6.3f})  {w:.1f} x {h:.1f}')
    print(f'hole {HOLE_D} +/-{HOLE_TOL} mm unplated at (0, 0), owned by the footprint; lands start {COLUMN_PITCH / 2 - LAND_L / 2 - HOLE_D / 2:.1f} mm from its edge; '
          f'copper spans +/-{COLUMN_PITCH / 2 + LAND_L / 2:.1f} x +/-{LAND_Y + LAND_W / 2:.3f}; the hole reaches +/-{HOLE_D / 2:.1f} in y, {HOLE_D / 2 - BODY_H / 2:.1f} beyond the body')


if __name__ == '__main__':
    main()
