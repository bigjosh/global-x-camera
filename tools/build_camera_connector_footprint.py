"""KiCad footprint for the camera connector: Hirose BM28B0.6-30DS/2-0.35V(51) receptacle.

The receptacle sits on the parts side of the beta board. The ST CAM-6G3-073CLR
camera module's flex carries the mating plug (BM28B0.6-30DP/2-0.35V) and comes
down onto it from above, contacts facing the board.

Where every dimension came from
-------------------------------
Land pattern: Hirose drawing EDC-363044-51-00 sheet 1, "Recommended PCB layout"
(datasheets/connectors/BM28B0.6-30DS_51_drawing.pdf p.1), read as an image and
checked against the series catalog p.7 and the guideline ETAD-H1016-00 p.5
(same figures, given there as formulas of the pin count).

- Signal pads: 15 per row, pitch 0.35, width 0.18, first to last centre 4.9.
  The rows are 1.8 over the outer ends (+0.05/0) and 1.18 between the inner
  ends (0/-0.05), so each pad is 0.31 long, centred 0.745 from the centre line.
- Power (hold-down) pads: four, 0.53 wide, 6.31 between the centres of the two
  ends; 1.9 over the outer ends (+0.05/0) and 1.24 between the inner ends
  (0/-0.05), so each is 0.33 long, centred 0.785 from the centre line.
- Metal mask: the same openings as the pads, for an 0.08 mm stencil (same
  sheet, "Recommended metal mask dimensions"). The paste openings here equal
  the pads; with a thicker stencil reduce them in proportion.
- Between the two rows, from one pair of power pads to the other, Hirose marks
  "no conductive trace"; the guideline p.5 allows routing there if it is under
  solder resist. The box is drawn on Cmts.User. No vias there if avoidable.
- Body: 7.85 x 1.7 mm, 0.6 mm stacking height (same sheet, top and side view).
- Solder mask opening equals the pad (margin 0): the gap between signal pads is
  0.17 mm and the board is matte black, which needs the widest dam it can get.

Pad numbers
-----------
Hirose does not number the contacts ("This connector has no polarity",
catalog p.6 and p.7; the drawing only says that cavity numbers are moulded
on). The numbers here are the plug pin each pad mates with, which is how ST's
own adapter board numbers this receptacle (STEVAL-CAM-M0I schematic sheet 2,
J2 BM28B0.6-30DS: pin N carries the signal of module pin N in DB5264 figure 1).

The position of each number was worked out twice.

Route 1, ST's printed numbers. DB5264 p.2 photographs the module from the
plug's contact side with the head at the top. ST prints "30" over "29" at the
left end of the plug and "02" over "01" at the right end. So, contacts toward
the viewer and head up: the row nearer the head is 30, 28 ... 2 from the left,
the row farther from the head is 29, 27 ... 1 from the left.

Route 2, the flex copper in the same photograph (image extracted at 170 px/mm),
without using the printed numbers. In the row nearer the head, counting contacts
0 to 14 from the left: contacts 3 and 4 leave as two parallel tracks, 6 and 7
each go to a via, 9 and 10 each go to a via, and contacts 2, 5, 8 and 11 run
into the ground copper (5, 8 and 11 into the hatched area around those vias).
Only one numbering puts the three CSI pairs of DB5264 on (3,4), (6,7), (9,10)
with grounds on 2, 5, 8 and 11: that row is 30, 28 ... 2 from the left (24/22
DATA2, 18/16 CLK, 12/10 DATA1; 26, 20, 14, 8 GND). In the other row the two
right-hand contacts carry wide tracks, and the inner one of the two runs into a
ground pour (3 GND, 1 VANA): the supply end is the "01" end. Same answer.

The second reader (November 30) repeated both routes on the extracted image and
got the same numbering. One correction to the first reading: in the row farther
from the head FIVE contacts end bare, with no track leaving them on the visible
side: 0, 4, 5, 10 and 12 from the left, which are pins 29 (GND), 21 and 19 (the
two NC pins), 9 (GPIO1) and 5 (VDDIO). VDDIO and a ground must be connected, so
a bare end shows only that the contact is joined out of sight (under the plug
body or on the other layer), not that it is unconnected. The bare ends are
therefore no evidence for the numbering, and they do not show whether GPIO1 is
wired on the module; camera.json keeps a link to GPIO0 for that reason.

Mating. The plug's contact face looks at the board, so from the parts side the
plug is seen from behind: left and right swap, the row nearer the head stays
nearer the head. This footprint is drawn (KiCad view: parts side, x right,
y down) with the camera head toward +y:

    odd row,  y = -0.745:  29 27 ... 3 1     (x from -2.45 to +2.45)
    even row, y = +0.745:  30 28 ... 4 2     (the row nearer the lens)

THE EVEN ROW MUST FACE THE LENS. Turned half a turn, pin 1 lands on pin 30 and
every signal is wrong (2.8 V on a ground pin). On the beta placement draft the
connector is above the lens in both views, so the footprint goes in at rotation
0. Check with a module on the first bare board before any part is soldered.

The four power pads are named "MP". On ST's sister module they are ground
(CAM-5G0-079CLR schematic, J1 pins 31 to 34); this board grounds them.

The flex is 8.0 mm wide at the plug and runs 1.6 mm past the connector centre
on the side away from the lens (measured on the photograph); it lies 0.6 mm
above the board. The courtyard covers it, so no part goes under the flex.

Run:  python tools/build_camera_connector_footprint.py
"""
from pathlib import Path

LIBRARY = Path(__file__).resolve().parents[1] / 'hardware/beta/GXB.pretty'
NAME = 'Hirose_BM28B0.6-30DS-2-0.35V_2x15_P0.35mm'

# Hirose land pattern, millimetres.
POSITIONS, PITCH = 30, 0.35
SPAN = 4.9                                    # first to last signal pad centre
SIGNAL_W = 0.18
SIGNAL_OUTER, SIGNAL_INNER = 1.8, 1.18        # over the outer ends, between the inner ends
POWER_W = 0.53
POWER_SPAN = 6.31                             # between the centres of the two ends
POWER_OUTER, POWER_INNER = 1.9, 1.24
BODY_L, BODY_W, HEIGHT = 7.85, 1.7, 0.6
STENCIL = 0.08

# Mated flex, measured on ST's photograph (DB5264 p.2) at 170 px/mm.
FLEX_HALF_W = 4.0                             # the flex is 8.0 mm wide at the plug
FLEX_TAIL = 1.6                               # flex beyond the connector centre, away from the lens
CLEAR = 0.25                                  # courtyard margin

# Route 1: ST's printed numbers. Plug seen from its contact side, head up, left to right.
PLUG_ROW_NEAR_HEAD = list(range(30, 0, -2))   # 30 28 ... 2
PLUG_ROW_FAR = list(range(29, 0, -2))         # 29 27 ... 1

# Route 2: read from the flex copper, same view. Contact index from the left in the row nearer the head.
COPPER_PAIRS, COPPER_GROUND_BETWEEN = [(3, 4), (6, 7), (9, 10)], 8
COPPER_GROUNDS_NEAR_ROW = (2, 5, 8, 11)       # contacts that run into the ground copper
# The other row, same view. Wide supply tracks leave the two right-hand contacts; 13 runs into a ground pour.
COPPER_WIDE_FAR_ROW = (13, 14)
# Contacts of the other row that end bare on the visible side. Not evidence: VDDIO and a ground are among them.
COPPER_BARE_ENDS_FAR_ROW = (0, 4, 5, 10, 12)
# Module pin functions, DB5264 figure 1 (the same on STEVAL-CAM-M0I J2 and on the sister module's J1).
FUNCTION = {1: 'VANA_2V8', 2: 'GND', 3: 'GND', 4: 'VCORE_1V15', 5: 'VDDIO_1V8', 6: 'XSHUTDOWN', 7: 'GPIO0', 8: 'GND',
            9: 'GPIO1', 10: 'DATA1P', 11: 'GPIO2', 12: 'DATA1N', 13: 'GPIO3', 14: 'GND', 15: 'GPIO4', 16: 'CLKP',
            17: 'GPIO5', 18: 'CLKN', 19: 'NC', 20: 'GND', 21: 'NC', 22: 'DATA2P', 23: 'GND', 24: 'DATA2N', 25: 'SCL',
            26: 'GND', 27: 'SDA', 28: 'CLKIN', 29: 'GND', 30: 'GND'}


def signal_pads():
    """(name, x, y, w, h) for the 30 signal pads. Head toward +y; the plug is seen from behind, so x is mirrored."""
    length = (SIGNAL_OUTER - SIGNAL_INNER) / 2
    y = (SIGNAL_OUTER + SIGNAL_INNER) / 4
    out = []
    for row, yy in ((PLUG_ROW_NEAR_HEAD, y), (PLUG_ROW_FAR, -y)):
        for i, pin in enumerate(row):
            # The rows above are listed as the photograph shows them: contacts toward the viewer, head up.
            # From the parts side the plug is seen from behind, which mirrors x. The footprint is drawn with
            # the head toward +y, a half turn from "head up", which mirrors x again and puts the near-head
            # row at +y. So the photograph's left-to-right order is the footprint's left-to-right order.
            x = -SPAN / 2 + i * PITCH + 0.0
            out.append((str(pin), round(x, 4) + 0.0, round(yy, 4), SIGNAL_W, round(length, 4)))
    return out


def power_pads():
    length = (POWER_OUTER - POWER_INNER) / 2
    y = (POWER_OUTER + POWER_INNER) / 4
    return [('MP', sx * POWER_SPAN / 2, sy * round(y, 4), POWER_W, round(length, 4)) for sx in (-1, 1) for sy in (-1, 1)]


def footprint():
    stroke = '(stroke (width {w}) (type solid))'
    font = '(effects (font (size {s} {s}) (thickness {t})))'
    o = [f'(footprint "{NAME}"',
         '\t(version 20260206)',
         '\t(generator "global-x-camera-tools")',
         '\t(layer "F.Cu")',
         '\t(descr "Hirose BM28B0.6-30DS/2-0.35V(51) board-to-FPC receptacle, 30 signal contacts at 0.35 mm pitch and four '
         'power (hold-down) pads, 0.6 mm stacking height. Land pattern from Hirose drawing EDC-363044-51-00; paste openings '
         f'equal the pads, for a {STENCIL} mm stencil. Pad N mates plug pin N of the ST CAM-6G3 camera module. '
         'The even row (2 to 30, at +y) must face the camera lens; pads MP are the hold-downs. '
         'Not yet checked against a part or a module.")',
         '\t(tags "Hirose BM28 FPC board-to-board 0.35mm camera connector receptacle")',
         f'\t(property "Reference" "REF**" (at 0 -2.6 0) (layer "F.Fab") {font.format(s=0.8, t=0.12)})',
         f'\t(property "Value" "{NAME}" (at 0 3.9 0) (layer "F.Fab") {font.format(s=0.5, t=0.08)})',
         '\t(attr smd)']
    # Fabrication layer: body, pin 1 corner, which side faces the lens.
    bx, by = BODY_L / 2, BODY_W / 2
    cx = max(FLEX_HALF_W, bx, POWER_SPAN / 2 + POWER_W / 2) + CLEAR      # courtyard half-length
    o.append(f'\t(fp_rect (start {-bx} {-by}) (end {bx} {by}) {stroke.format(w=0.1)} (fill no) (layer "F.Fab"))')
    one = next(p for p in signal_pads() if p[0] == '1')
    o.append(f'\t(fp_circle (center {one[1]} {round(-by + 0.25, 3)}) (end {round(one[1] + 0.1, 3)} {round(-by + 0.25, 3)}) '
             f'{stroke.format(w=0.1)} (fill yes) (layer "F.Fab"))')
    o.append(f'\t(fp_text user "LENS THIS SIDE (even row)" (at 0 2.0 0) (layer "F.Fab") {font.format(s=0.5, t=0.08)})')
    o.append(f'\t(fp_line (start -0.4 2.6) (end 0 3.0) {stroke.format(w=0.1)} (layer "F.Fab"))')
    o.append(f'\t(fp_line (start 0.4 2.6) (end 0 3.0) {stroke.format(w=0.1)} (layer "F.Fab"))')
    o.append(f'\t(fp_text user "1" (at {round(cx + 0.35, 3)} -0.745 0) (layer "F.Fab") {font.format(s=0.5, t=0.08)})')
    o.append(f'\t(fp_text user "2" (at {round(cx + 0.35, 3)} 0.745 0) (layer "F.Fab") {font.format(s=0.5, t=0.08)})')
    o.append(f'\t(fp_text user "29" (at {round(-cx - 0.45, 3)} -0.745 0) (layer "F.Fab") {font.format(s=0.5, t=0.08)})')
    o.append(f'\t(fp_text user "30" (at {round(-cx - 0.45, 3)} 0.745 0) (layer "F.Fab") {font.format(s=0.5, t=0.08)})')
    # Notes: the mated flex, and Hirose's no-trace box between the rows.
    o.append(f'\t(fp_rect (start {-FLEX_HALF_W} {-FLEX_TAIL}) (end {FLEX_HALF_W} {round(by + 0.1, 3)}) {stroke.format(w=0.05)} (fill no) (layer "Dwgs.User"))')
    o.append(f'\t(fp_text user "flex, {HEIGHT} mm above the board" (at 0 -1.3 0) (layer "Dwgs.User") {font.format(s=0.3, t=0.045)})')
    nx, ny = POWER_SPAN / 2 - POWER_W / 2, SIGNAL_INNER / 2
    o.append(f'\t(fp_rect (start {round(-nx, 4)} {-ny}) (end {round(nx, 4)} {ny}) {stroke.format(w=0.05)} (fill no) (layer "Cmts.User"))')
    o.append(f'\t(fp_text user "under solder mask only; no vias (Hirose)" (at 0 0 0) (layer "Cmts.User") {font.format(s=0.2, t=0.03)})')
    o.append(f'\t(fp_text user "pad N mates module plug pin N; even row toward the lens" (at 0 -3.4 0) (layer "Cmts.User") {font.format(s=0.4, t=0.06)})')
    # Silk: one dot at pin 1, outside the flex outline.
    o.append(f'\t(fp_circle (center {one[1]} {round(-FLEX_TAIL - CLEAR - 0.3, 3)}) (end {round(one[1] + 0.1, 3)} {round(-FLEX_TAIL - CLEAR - 0.3, 3)}) '
             f'{stroke.format(w=0.12)} (fill yes) (layer "F.SilkS"))')
    # Courtyard: the pads, the body and the flex that lies over the board on the far side.
    o.append(f'\t(fp_rect (start {-cx} {round(-FLEX_TAIL - CLEAR, 3)}) (end {cx} {round(POWER_OUTER / 2 + CLEAR, 3)}) '
             f'{stroke.format(w=0.05)} (fill no) (layer "F.CrtYd"))')
    # Pads. Mask and paste openings equal the copper.
    for name, x, y, w, h in signal_pads() + power_pads():
        o.append(f'\t(pad "{name}" smd rect (at {round(x, 4)} {round(y, 4)}) (size {w} {h}) (layers "F.Cu" "F.Mask" "F.Paste") '
                 '(solder_mask_margin 0) (solder_paste_margin 0))')
    o.append('\t(embedded_fonts no)')
    o.append(')')
    return '\n'.join(o) + '\n'


def checks():
    """What the land pattern and the numbering have to keep; raises if a constant is changed carelessly."""
    sig, pwr = signal_pads(), power_pads()
    at = {name: (x, y) for name, x, y, _, _ in sig}
    assert sorted(at, key=int) == [str(i) for i in range(1, POSITIONS + 1)] and len(sig) == POSITIONS
    xs = sorted({x for x, _ in at.values()})
    assert len(xs) == 15 and abs(xs[-1] - xs[0] - SPAN) < 1e-6 and all(abs(b - a - PITCH) < 1e-6 for a, b in zip(xs, xs[1:]))
    assert all(abs(h - 0.31) < 1e-6 and w == 0.18 for _, _, _, w, h in sig) and all(abs(abs(y) - 0.745) < 1e-6 for _, y in at.values())
    assert all(abs(h - 0.33) < 1e-6 and abs(abs(y) - 0.785) < 1e-6 and abs(abs(x) - 3.155) < 1e-6 for _, x, y, _, h in pwr)
    assert PITCH - SIGNAL_W >= 0.17 - 1e-6                                   # solder mask dam between signal pads
    assert POWER_SPAN / 2 - POWER_W / 2 - (SPAN / 2 + SIGNAL_W / 2) >= 0.35 - 1e-6   # power pad to the last signal pad
    # Each odd pin sits opposite the next even pin, and pin 1 and pin 2 are at the same end.
    assert all(at[str(n)][0] == at[str(n + 1)][0] for n in range(1, 30, 2))
    assert at['1'] == (2.45, -0.745) and at['2'] == (2.45, 0.745) and at['29'] == (-2.45, -0.745) and at['30'] == (-2.45, 0.745)
    # Route 2 against route 1: the copper's three pairs and the ground between them must be the CSI pairs and a ground.
    near, far = PLUG_ROW_NEAR_HEAD, PLUG_ROW_FAR
    pairs = [(FUNCTION[near[a]], FUNCTION[near[b]]) for a, b in COPPER_PAIRS]
    assert pairs == [('DATA2N', 'DATA2P'), ('CLKN', 'CLKP'), ('DATA1N', 'DATA1P')], pairs
    assert FUNCTION[near[COPPER_GROUND_BETWEEN]] == 'GND'
    assert all(FUNCTION[near[i]] == 'GND' for i in COPPER_GROUNDS_NEAR_ROW)
    assert [FUNCTION[far[i]] for i in COPPER_WIDE_FAR_ROW] == ['GND', 'VANA_2V8']
    # The bare ends prove nothing by themselves (see the docstring); recorded so the pins they are stay on file.
    assert [far[i] for i in COPPER_BARE_ENDS_FAR_ROW] == [29, 21, 19, 9, 5]
    # The other three ways of numbering the plug (other end first, rows exchanged, both) do not fit the copper.
    for row in (near[::-1], far, far[::-1]):
        assert [(FUNCTION[row[a]], FUNCTION[row[b]]) for a, b in COPPER_PAIRS] != pairs
        assert not all(FUNCTION[row[i]] == 'GND' for i in COPPER_GROUNDS_NEAR_ROW)
    # Seen from the parts side with the head toward +y: the even row is at +y and pin 2 is at +x.
    assert all(at[str(n)][1] > 0 for n in range(2, 31, 2)) and all(at[str(n)][1] < 0 for n in range(1, 30, 2))
    text = footprint()
    assert text.count('(pad ') == 34 and text.count('(pad "MP"') == 4
    assert 'thru_hole' not in text and text.count('(') == text.count(')')


def main():
    checks()
    LIBRARY.mkdir(parents=True, exist_ok=True)
    (LIBRARY / f'{NAME}.kicad_mod').write_text(footprint())
    at = {name: (x, y) for name, x, y, _, _ in signal_pads()}
    print('pad  x      y      mates module pin')
    for n in range(1, POSITIONS + 1):
        x, y = at[str(n)]
        print(f'{n:3}  {x:5.2f}  {y:6.3f}  {n:2} {FUNCTION[n]}')
    for name, x, y, w, h in power_pads():
        print(f' {name}  {x:5.3f}  {y:6.3f}  hold-down, {w} x {h}')
    print('the even row (+y) faces the lens; rotation 0 on the beta placement draft (connector above the lens)')


if __name__ == '__main__':
    main()
