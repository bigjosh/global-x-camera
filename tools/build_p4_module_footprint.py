"""KiCad footprint for the Waveshare ESP32-P4-Module (88 castellated pads).

Every dimension is Waveshare's own. Three stored documents were read and agree:

Land pattern (datasheets/esp32-p4/Waveshare_ESP32-P4-Module_land_pattern.zip,
ESP32-P4_Module-PCB-Land-Pattern.dxf, a top view with dimensions): body
25.00 x 25.00 mm (layer Mechanical2); 88 pads of 1.50 x 0.70 mm, 22 a side at
1.00 mm pitch, the first 2.00 mm from each corner (21.00 mm from first to
last); each pad centred on the body edge, so it reaches 0.75 mm outside the
module and 0.75 mm under it, 26.50 mm over the outer ends. Paste openings
equal the pads; mask openings are 0.05 mm larger a side (1.6016 x 0.8016).
Legend: a short corner bracket 0.20 mm outside each body corner, the bracket
of one corner chamfered, a dot outside the pad next to that corner, and a
small triangle just inside the body pointing at the same pad. The drawing
carries no pad numbers.

Schematic (Waveshare_ESP32-P4-Module_V1.1_schematic.pdf). Page 1, symbol U1:
pins 1 to 22 down the left side, 23 to 44 along the bottom from the left,
45 to 66 up the right side, 67 to 88 along the top from the right. Page 2 is
the assembly drawing of the module's top side; its hidden text carries the
position of every pad of U1 (PAU101 to PAU1088) and shows the same order on
the real part: pad 1 at the top of the left edge, beside the antenna
connector J5 and at the drawing's pad-1 arrow, numbers running
counter-clockwise seen from above. That corner is the land pattern's
chamfered corner with the dot.

3D model (Waveshare_ESP32-P4-Module_3d_model.zip, esp32-p4-module_20250730.stp):
board 25.00 x 25.00 x 0.80 mm; 22 half-holes a side, 0.51 mm across, centred
2.00 to 23.00 mm from the corners at 1.00 mm pitch; the antenna connector
3.5 mm in from the pad-1 corner; shield 2.50 mm tall, 3.30 mm in all.

The footprint is drawn as KiCad wants it, looking at the parts side, which is
the land pattern's own view with y pointing down: origin at the body centre,
pad 1 at the top of the left edge, numbers running down the left edge, along
the bottom to the right, up the right edge and back along the top.

Chosen here, not Waveshare's:
- The pad is kept exactly as drawn. Its 0.75 mm beyond the module edge is
  enough for an iron (the board is built by hand).
- Courtyard 27.0 x 27.0 mm, 0.25 mm beyond the pads (hardware study,
  question 5).
- Legend: the four corner brackets and the pad-1 dot only, all outside the
  body. Waveshare's triangle lies under the body, so it goes on the
  fabrication layer with the body outline, whose pad-1 corner is cut.
  The brackets are 0.15 mm wide (Waveshare: 0.127 and 0.178).
- Nothing else is under the body: no copper, no keep-out. The module's
  bottom face is not documented, so the board keeps mask and tented vias
  only there (hardware study, question 5).

Run:  python tools/build_p4_module_footprint.py
"""
from pathlib import Path

LIBRARY = Path(__file__).resolve().parents[1] / 'hardware/beta/GXB.pretty'
NAME = 'Waveshare_ESP32-P4-Module'

# Waveshare's land pattern, millimetres.
BODY = 25.0
PADS_PER_SIDE, PITCH, FIRST_FROM_CORNER = 22, 1.0, 2.0
PAD_LONG, PAD_WIDE = 1.5, 0.7                 # long axis across the body edge
PAD_CENTRE = BODY / 2                         # pad centred on the body edge
MASK_MARGIN = 0.05                            # mask opening 1.6 x 0.8
BRACKET, BRACKET_FROM = 12.7, 11.712          # legend corner brackets: on this line, from here to the corner
CHAMFER = 12.367                              # the pad-1 bracket's cut corner runs between this and the line above
DOT_X, DOT_LEN, DOT_W = (13.82, 14.12), 0.3, 0.3    # pad-1 dot: a 0.3 mm stroke with round ends, outside pad 1
TRIANGLE = ((-11.0284, -10.0112), (-11.0284, -11.0216), (-11.6284, -10.5120))   # inside the body, points at pad 1

# Chosen here.
COURTYARD = 13.5
SILK_W = 0.15
FAB_CHAMFER = 1.0
HEIGHT = 3.3                                  # module height, for the description only


def pad(n):
    """(x, y, width, height) of pad n in KiCad's view: x right, y down, origin at the body centre."""
    first = BODY / 2 - FIRST_FROM_CORNER      # 10.5
    side, k = divmod(n - 1, PADS_PER_SIDE)
    along = -first + k * PITCH
    if side == 0:                             # left edge, top to bottom
        return -PAD_CENTRE, along, PAD_LONG, PAD_WIDE
    if side == 1:                             # bottom edge, left to right
        return along, PAD_CENTRE, PAD_WIDE, PAD_LONG
    if side == 2:                             # right edge, bottom to top
        return PAD_CENTRE, -along, PAD_LONG, PAD_WIDE
    return -along, -PAD_CENTRE, PAD_WIDE, PAD_LONG    # top edge, right to left


def pads():
    return [(str(n), *pad(n)) for n in range(1, 4 * PADS_PER_SIDE + 1)]


def r(v):
    return round(v + 0.0, 4)


def silk():
    """Legend segments (x1, y1, x2, y2, width): corner brackets and the pad-1 dot. All outside the body."""
    out = []
    for sx, sy in ((1, -1), (1, 1), (-1, 1)):             # the three square corners
        out.append((sx * BRACKET_FROM, sy * BRACKET, sx * BRACKET, sy * BRACKET, SILK_W))
        out.append((sx * BRACKET, sy * BRACKET_FROM, sx * BRACKET, sy * BRACKET, SILK_W))
    out.append((-BRACKET, -BRACKET_FROM, -BRACKET, -CHAMFER, SILK_W))     # the pad-1 corner, cut
    out.append((-BRACKET, -CHAMFER, -CHAMFER, -BRACKET, SILK_W))
    out.append((-CHAMFER, -BRACKET, -BRACKET_FROM, -BRACKET, SILK_W))
    y1 = pad(1)[1]
    out.append((-DOT_X[0], y1, -DOT_X[1], y1, DOT_W))
    return out


def footprint():
    stroke = '(stroke (width {w}) (type solid))'
    font = '(effects (font (size {s} {s}) (thickness {t})))'
    half = BODY / 2
    o = [f'(footprint "{NAME}"',
         '\t(version 20260206)',
         '\t(generator "global-x-camera-tools")',
         '\t(layer "F.Cu")',
         f'\t(descr "Waveshare ESP32-P4-Module, {BODY:g} x {BODY:g} x {HEIGHT:g} mm, 88 castellated pads, 22 a side at {PITCH:g} mm pitch. '
         f'Pads {PAD_LONG:g} x {PAD_WIDE:g} mm centred on the module edge, as in Waveshare\'s land pattern drawing; they reach '
         f'{PAD_LONG / 2:g} mm beyond the module for hand soldering. Pad 1 is at the top of the left edge and the numbers run '
         'counter-clockwise seen from above (Waveshare schematic V1.1, symbol U1 and assembly drawing). '
         'Under the module the board keeps solder mask and tented vias only. Draft: not yet checked against a part.")',
         '\t(tags "ESP32-P4 ESP32-C6 Waveshare module castellated")',
         f'\t(property "Reference" "REF**" (at 0 -1.5 0) (layer "F.Fab") {font.format(s=1, t=0.15)})',
         f'\t(property "Value" "{NAME}" (at 0 1.5 0) (layer "F.Fab") {font.format(s=1, t=0.15)})',
         f'\t(solder_mask_margin {MASK_MARGIN})',
         '\t(attr smd)']
    # Fabrication layer: the body with its pad-1 corner cut, and Waveshare's triangle pointing at pad 1.
    outline = [(-half + FAB_CHAMFER, -half), (half, -half), (half, half), (-half, half), (-half, -half + FAB_CHAMFER)]
    pts = ' '.join(f'(xy {r(x)} {r(y)})' for x, y in outline)
    o.append(f'\t(fp_poly (pts {pts}) {stroke.format(w=0.1)} (fill no) (layer "F.Fab"))')
    pts = ' '.join(f'(xy {r(x)} {r(y)})' for x, y in TRIANGLE)
    o.append(f'\t(fp_poly (pts {pts}) {stroke.format(w=0.1)} (fill no) (layer "F.Fab"))')
    o.append(f'\t(fp_text user "1" (at -10.2 -10.5 0) (layer "F.Fab") {font.format(s=0.8, t=0.12)})')
    o.append(f'\t(fp_text user "under the module: solder mask and tented vias only" (at 0 4.0 0) (layer "Cmts.User") {font.format(s=0.6, t=0.09)})')
    # Legend.
    for x1, y1, x2, y2, w in silk():
        o.append(f'\t(fp_line (start {r(x1)} {r(y1)}) (end {r(x2)} {r(y2)}) {stroke.format(w=w)} (layer "F.SilkS"))')
    # Courtyard.
    o.append(f'\t(fp_rect (start {-COURTYARD} {-COURTYARD}) (end {COURTYARD} {COURTYARD}) {stroke.format(w=0.05)} (fill no) (layer "F.CrtYd"))')
    # Pads.
    for name, x, y, w, h in pads():
        o.append(f'\t(pad "{name}" smd rect (at {r(x)} {r(y)}) (size {r(w)} {r(h)}) (layers "F.Cu" "F.Mask" "F.Paste"))')
    o.append('\t(embedded_fonts no)')
    o.append(')')
    return '\n'.join(o) + '\n'


def checks():
    """What the land pattern has to keep; raises if a constant is changed carelessly."""
    p = {int(name): (x, y, w, h) for name, x, y, w, h in pads()}
    assert sorted(p) == list(range(1, 89)), 'pads are not 1 to 88'
    assert len({(x, y) for x, y, _, _ in p.values()}) == 88, 'two pads share a position'
    corners = {1: (-12.5, -10.5), 22: (-12.5, 10.5), 23: (-10.5, 12.5), 44: (10.5, 12.5),
               45: (12.5, 10.5), 66: (12.5, -10.5), 67: (10.5, -12.5), 88: (-10.5, -12.5)}
    for n, xy in corners.items():
        assert p[n][:2] == xy, f'pad {n} is at {p[n][:2]}, not {xy}'
    # Counter-clockwise seen from above. With y down, that is a negative shoelace sum.
    area = sum(p[n][0] * p[n % 88 + 1][1] - p[n % 88 + 1][0] * p[n][1] for n in range(1, 89))
    assert area < 0, 'numbering does not run counter-clockwise'
    for n in range(1, 89):
        if n % 22:
            (x0, y0, _, _), (x1, y1, _, _) = p[n], p[n + 1]
            assert abs(abs(x1 - x0) + abs(y1 - y0) - PITCH) < 1e-9, f'pitch between pads {n} and {n + 1}'
    reach = max(max(abs(x) + w / 2, abs(y) + h / 2) for x, y, w, h in p.values())
    assert abs(2 * reach - 26.5) < 1e-9, f'outer pad extent {2 * reach}'
    beyond = reach - BODY / 2
    assert 0.5 <= beyond <= 0.8, f'pads reach {beyond} mm beyond the module edge'
    assert abs(PITCH - PAD_WIDE - 0.3) < 1e-9, 'gap between pads is not 0.3 mm'
    assert PITCH - PAD_WIDE - 2 * MASK_MARGIN >= 0.2 - 1e-9, 'mask web between pads under 0.2 mm'
    assert COURTYARD - reach >= 0.25 - 1e-9, 'courtyard closer than 0.25 mm to the pads'
    for x1, y1, x2, y2, w in silk():
        for x, y in ((x1, y1), (x2, y2)):
            assert max(abs(x), abs(y)) - w / 2 > BODY / 2, 'legend under the body'
        for _, px, py, pw, ph in pads():
            gap_x = max(min(x1, x2) - (px + pw / 2), (px - pw / 2) - max(x1, x2))
            gap_y = max(min(y1, y2) - (py + ph / 2), (py - ph / 2) - max(y1, y2))
            assert max(gap_x, gap_y) - w / 2 - MASK_MARGIN >= 0.2, f'legend within 0.2 mm of a mask opening ({x1}, {y1})'
    text = footprint()
    assert 'thru_hole' not in text and 'drill' not in text and '(zone' not in text
    assert text.count('(pad ') == 88
    assert text.count('(') == text.count(')')


def main():
    checks()
    LIBRARY.mkdir(parents=True, exist_ok=True)
    (LIBRARY / f'{NAME}.kicad_mod').write_text(footprint())
    for n in (1, 2, 22, 23, 44, 45, 66, 67, 87, 88):
        x, y, w, h = pad(n)
        print(f'pad {n:2}  ({x:6.2f}, {y:6.2f})  {w:.1f} x {h:.1f}')
    print(f'88 pads, {PAD_LONG} x {PAD_WIDE} mm, {PAD_LONG / 2:.2f} mm beyond the module edge, 26.5 mm over the outer ends; '
          f'courtyard {2 * COURTYARD:g} mm square')
    print('pad 1 at the top of the left edge, numbers counter-clockwise seen from above')


if __name__ == '__main__':
    main()
