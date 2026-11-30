"""KiCad footprint for the beta board's printed 2.4 GHz antenna: Texas Instruments' AN043 meandered inverted-F.

The ESP32-P4 board carries a minimal antenna for a close-range link (owner, November 29). The placement
reserves a 15.2 x 5.7 mm patch with no copper on any layer at the bottom board edge, under the module's RF
corner (tools/build_p4_placement_preview.py: ANT_PRINTED, ANTENNA). That is the size of the antenna on TI's
CC2511 USB dongle, so the antenna is an exact copy of that one.

Where every dimension came from:

- Copper: TI application note AN043, "Small Size 2.4 GHz PCB antenna", SWRA117D, page 4: Figure 3 and
  Table 1 (L1 to L6, W1, W2, D1 to D6). Fetched from https://www.ti.com/lit/an/swra117d/swra117d.pdf on
  November 30, 2026; not stored in the repository. (TI's design note DN007, SWRU120D, is the larger
  25.7 x 7.5 mm inverted-F and does not fit the patch.)
- First check: TI's own Gerber of the antenna, IFA_USB.spl, from the CC2511 USB dongle reference design 1.3
  (swrc062c.zip, reached from https://www.ti.com/tool/download/SWRC062). Its twelve rectangles are copied
  into TI_GERBER below, in the file's own units of 0.0001 inch, and the copper drawn from Table 1 has to
  agree with them to 0.02 mm (the Gerber rounds the table: its arms are 5.39 mm long, not 5.40).
- Second check: KiCad's stock footprint RF_Antenna:Texas_SWRA117D_2.4GHz_Right, where it is installed. Its
  corners have to be the same as the ones drawn here. The stock footprint is not used because its ground pad
  is a 0.9 x 0.5 mm pad with a 0.3 mm hole, a 0.1 mm ring, which the board's via rule (0.3 mm hole, 0.6 mm
  pad) does not allow, and because this one carries the patch and its rule area.
- Reference board: the dongle's readme gives four layers, 0.25 + 0.50 + 0.25 mm of FR-4 (1.0 mm), 35 um
  copper, dielectric constant 4.5, and no copper under the antenna. The beta board is 1.6 mm. AN043 says
  a thicker board wants a slightly shorter antenna (page 4), and that its own antenna peaks at 2.54 GHz
  standing alone, about 100 MHz above the band centre (page 16). The two pull in opposite directions and
  nothing here can calculate by how much, so the copper is TI's, unchanged: the tip can be cut shorter on
  the bench but not made longer.
- Patch: 15.2 x 5.7 mm, from the placement script, which is imported and checked.
- Clearance beyond the open tip: TIP_CLEAR, 2.0 mm, added by the verifier on November 30. TI's board ended
  0.3 mm past the last leg (D3), with nothing beside it. Here the pours would otherwise fill up to the patch's
  side on every layer, 0.3 mm from the 4.4 mm leg that carries the antenna's highest voltage; a coplanar-gap
  estimate puts that at 0.1 to 0.2 pF of extra loading, enough to pull the resonance well below the band. The
  rule area therefore runs 2.0 mm past the patch on that side. 2.0 mm is what the placement leaves: the logo's
  no-via box on the back starts 2.17 mm from the patch (checked against the placement script). The patch
  itself, the courtyard and the origin are unchanged.

How it sits. TI's 5.7 mm is 0.3 mm of bare board at the edge (D2), the 0.5 mm top bar, 4.4 mm of arm above the
ground edge, and 0.5 mm of arm running into the ground (D4). Here the ground edge is the pour's edge along the
patch's side that faces the module, on every layer, so the arms' last 0.5 mm lie outside the patch, in the
ground, where they are pads 1 and 2; the top bar's outer edge is 4.9 mm into the patch, 0.8 mm short of the
patch's far side and 1.1 mm from the board edge (TI: 0.3 mm). The antenna's height above the ground edge,
which is what tunes it, is TI's exactly.

Footprint frame: drawn as KiCad wants it, looking at the parts side, x right, y down. The origin is the
patch's corner nearest the cell and the module seen from the front (its top-left corner); the patch is x 0 to
15.2, y 0 to 5.7; the ground edge is y = 0 and the board edge is at y = 6.0. The shorting arm is at the left
(the cell's side), the feed arm 1.4 mm to its right, and the meander runs right, to the open tip. This is
TI's Figure 3 turned upside down, a mirror image, which makes no electrical difference. On the board the
footprint goes at rotation 0 with its origin at front-view (27.70, 47.98).

Pads. 1 is the feed (net ANT_FEED): 0.5 x 0.5 mm on the end of the feed arm, just outside the patch. 2 is
ground: 0.9 x 0.5 mm on the end of the shorting arm, with a via (0.3 mm hole, 0.6 mm pad, all layers) in the
place of TI's "via to ground". Pads 1 and 2 are joined by the antenna's own copper, so the footprint
declares them a net tie. Nothing is soldered to it: no paste, no mask opening, no silkscreen, and it is left
out of the parts list and the position file. The patch, with the 2.0 mm beyond the open tip, is a rule area
on all four copper layers: no pour, no track, no via.

Run:  python3 tools/build_antenna_footprint.py
"""
import re
from pathlib import Path

LIBRARY = Path(__file__).resolve().parents[1] / 'hardware/beta/GXB.pretty'
NAME = 'TI_AN043_IFA_2G4'
STOCK = Path('/usr/share/kicad/footprints/RF_Antenna.pretty/Texas_SWRA117D_2.4GHz_Right.kicad_mod')

# AN043 Table 1, millimetres (SWRA117D page 4).
L1, L2, L3, L4, L5, L6 = 3.94, 2.70, 5.00, 2.64, 2.00, 4.90
W1, W2 = 0.90, 0.50
D1, D2, D3, D4, D5, D6 = 0.50, 0.30, 0.30, 0.50, 1.40, 1.70
TI_SIZE = (15.2, 5.7)                         # "no more than 15.2 x 5.7 mm of space" (page 1)
GERBER_TOLERANCE = 0.02                       # TI's Gerber is on a 0.0001 inch grid and rounds Table 1 by up to 0.01 mm an edge

# TI's Gerber IFA_USB.spl: (x0, y0, x1, y1) of its twelve filled rectangles, in 0.0001 inch, y up.
TI_GERBER = [
    (19290, 29951, 19645, 32073),             # shorting arm
    (20196, 29951, 20393, 32073),             # feed arm
    (19290, 31876, 21259, 32073),             # top bar 1
    (21062, 30837, 21259, 32073),             # leg 1
    (21062, 30837, 22243, 31034),             # link 1
    (22046, 30837, 22243, 32073),             # leg 2
    (22046, 31876, 23109, 32073),             # top bar 2
    (22912, 30837, 23109, 32073),             # leg 3
    (22912, 30837, 24093, 31034),             # link 2
    (23897, 30837, 24093, 32073),             # leg 4
    (23897, 31876, 24960, 32073),             # top bar 3
    (24763, 30325, 24960, 32073),             # last leg, to the open tip
]

# This board (hardware/beta/p4/README.md): vias are 0.3 mm holes in 0.6 mm pads.
VIA_DRILL, VIA_PAD = 0.3, 0.6
BOARD_EDGE_CLEAR = 0.3                        # the patch stops this far from the board edge (placement script)
COPPER_LAYERS = ('F.Cu', 'In1.Cu', 'In2.Cu', 'B.Cu')
TIP_CLEAR = 2.0                               # the rule area runs this far past the patch beside the open tip

# Derived, in the footprint's frame (origin at the patch corner, ground edge on y = 0).
ARM = L6 - D4                                 # 4.4: ground edge to the underside of the top bar
BAR_OUT = ARM + W2                            # 4.9: outer edge of the top bar
SHORT_X = (D1, D1 + W1)
FEED_X = (SHORT_X[1] + D5, SHORT_X[1] + D5 + W2)
LEG_Y = ARM - L4                              # 1.76: the meander's turn nearest the ground
TIP_Y = ARM - L1                              # 0.46: the open tip's distance from the ground edge


def r(v):
    return round(v + 0.0, 4)


def rectangles():
    """The antenna's copper as TI dimensions it: (x0, y0, x1, y1), in the order of TI_GERBER."""
    leg1 = FEED_X[1] + D6
    leg2 = leg1 + W2 + L5
    leg3 = leg2 + L2 - W2
    leg4 = leg3 + W2 + L5
    last = leg4 + L2 - W2
    out = [
        (SHORT_X[0], -D4, SHORT_X[1], BAR_OUT),
        (FEED_X[0], -D4, FEED_X[1], BAR_OUT),
        (SHORT_X[0], ARM, SHORT_X[0] + L3, BAR_OUT),
        (leg1, LEG_Y, leg1 + W2, BAR_OUT),
        (leg1, LEG_Y, leg2 + W2, LEG_Y + W2),
        (leg2, LEG_Y, leg2 + W2, BAR_OUT),
        (leg2, ARM, leg2 + L2, BAR_OUT),
        (leg3, LEG_Y, leg3 + W2, BAR_OUT),
        (leg3, LEG_Y, leg4 + W2, LEG_Y + W2),
        (leg4, LEG_Y, leg4 + W2, BAR_OUT),
        (leg4, ARM, leg4 + L2, BAR_OUT),
        (last, TIP_Y, last + W2, BAR_OUT),
    ]
    return [tuple(r(v) for v in rect) for rect in out]


def outline():
    """One closed outline round the same copper, clockwise on the screen from the shorting arm's ground end."""
    (s0, _, s1, _), (f0, _, f1, _), _, (a0, _, a1, _), _, (b0, _, b1, _), (_, _, bar2, _), (c0, _, c1, _), _, \
        (d0, _, d1, _), (_, _, bar3, _), (t0, _, t1, _) = rectangles()
    link = r(LEG_Y + W2)
    pts = [(s0, -D4), (s1, -D4), (s1, ARM), (f0, ARM), (f0, -D4), (f1, -D4), (f1, ARM), (a0, ARM), (a0, LEG_Y),
           (b1, LEG_Y), (b1, ARM), (c0, ARM), (c0, LEG_Y), (d1, LEG_Y), (d1, ARM), (t0, ARM), (t0, TIP_Y),
           (t1, TIP_Y), (t1, BAR_OUT), (d0, BAR_OUT), (d0, link), (c1, link), (c1, BAR_OUT), (b0, BAR_OUT),
           (b0, link), (a1, link), (a1, BAR_OUT), (s0, BAR_OUT)]
    assert bar2 == c1 and bar3 == t1
    return [(r(x), r(y)) for x, y in pts]


def pads():
    """(name, kind, x, y, width, height). Both lie in the ground, just outside the patch."""
    feed = (FEED_X[0] + FEED_X[1]) / 2
    short = (SHORT_X[0] + SHORT_X[1]) / 2
    return [('1', 'rect', r(feed), r(-D4 / 2), W2, D4),
            ('2', 'rect', r(short), r(-D4 / 2), W1, D4),
            ('2', 'via', r(short), r(-VIA_PAD / 2 - 0.05), VIA_PAD, VIA_PAD)]


def patch():
    """The placement's reserved patch, (x, y, w, h) in the board's front view."""
    import build_p4_placement_preview as placement
    x, y, w, h = placement.ANTENNA
    assert (round(w, 6), round(h, 6)) == TI_SIZE, 'the placement no longer reserves a 15.2 x 5.7 mm patch'
    assert abs(placement.H - (y + h) - BOARD_EDGE_CLEAR) < 1e-6, 'the patch is no longer 0.3 mm from the board edge'
    # The rule area's extra TIP_CLEAR lies on the back view's low-x side of the patch. Nothing placed may be in it.
    import build_logo_footprint as logo
    taken = [(name, bx, by, bw, bh) for name, bx, by, bw, bh in placement.solid_rects() if name != 'antenna keep-out']
    taken.append(('logo no-via box', *placement.logo_box(logo.KEEPOUT)))
    for name, bx, by, bw, bh in taken:
        clear = bx + bw <= x - TIP_CLEAR + 1e-6 or bx >= x - 1e-6 or by + bh <= y + 1e-6
        assert clear, f'the {TIP_CLEAR} mm beyond the antenna\'s open tip runs into the {name}'
    return r(placement.W - x - w), r(y), w, h


def inside(pts, x, y):
    """Even-odd test of a point against a closed outline."""
    hit = False
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            hit = not hit
    return hit


def footprint():
    stroke = '(stroke (width {w}) (type solid))'
    font = '(effects (font (size {s} {s}) (thickness {t})))'
    w, h = TI_SIZE
    edge = r(h + BOARD_EDGE_CLEAR)
    o = [f'(footprint "{NAME}"',
         '\t(version 20260206)',
         '\t(generator "global-x-camera-tools")',
         '\t(layer "F.Cu")',
         '\t(descr "Printed 2.4 GHz meandered inverted-F antenna, an exact copy of Texas Instruments AN043 (SWRA117D page 4, '
         f'Figure 3 and Table 1; CC2511 USB dongle). Origin: the corner of the {w:g} x {h:g} mm copper-free patch; ground edge on y = 0, '
         f'board edge at y = {edge:g}. Pad 1 feed, pad 2 ground with a via; the two are joined by the antenna (net tie). '
         f'No copper on any layer in the patch or in the {TIP_CLEAR:g} mm beyond the open tip (x to {r(w + TIP_CLEAR):g}). '
         'Draft: not measured; the reference board was 1.0 mm thick.")',
         '\t(tags "antenna 2.4GHz inverted-F IFA PCB TI AN043 SWRA117")',
         f'\t(property "Reference" "REF**" (at {r(w / 2)} {r(h + 1.2)} 0) (layer "F.Fab") {font.format(s=1, t=0.15)})',
         f'\t(property "Value" "{NAME}" (at {r(w / 2)} {r(h + 2.7)} 0) (layer "F.Fab") {font.format(s=1, t=0.15)})',
         '\t(attr exclude_from_pos_files exclude_from_bom)',
         '\t(net_tie_pad_groups "1,2")']
    # The antenna's copper, covered by solder mask.
    pts = ' '.join(f'(xy {x} {y})' for x, y in outline())
    o.append(f'\t(fp_poly (pts {pts}) {stroke.format(w=0)} (fill yes) (layer "F.Cu"))')
    # Fabrication layer: the patch. Courtyard: the same box, so no part is placed in it.
    o.append(f'\t(fp_rect (start 0 0) (end {w} {h}) {stroke.format(w=0.1)} (fill no) (layer "F.Fab"))')
    o.append(f'\t(fp_text user "${{REFERENCE}}" (at {r(w / 2)} 3.4 0) (layer "F.Fab") {font.format(s=0.8, t=0.12)})')
    o.append(f'\t(fp_rect (start 0 0) (end {w} {h}) {stroke.format(w=0.05)} (fill no) (layer "F.CrtYd"))')
    # Board edge and notes.
    o.append(f'\t(fp_line (start -1 {edge}) (end {r(w + 3)} {edge}) {stroke.format(w=0.1)} (layer "Dwgs.User"))')
    o.append(f'\t(fp_text user "board edge" (at {r(w + 1.6)} {r(edge + 0.6)} 0) (layer "Dwgs.User") {font.format(s=0.6, t=0.09)})')
    o.append(f'\t(fp_line (start -1 0) (end {r(w + 3)} 0) {stroke.format(w=0.1)} (layer "Dwgs.User"))')
    o.append(f'\t(fp_text user "ground edge, all layers" (at {r(w - 3.2)} -0.6 0) (layer "Dwgs.User") {font.format(s=0.6, t=0.09)})')
    o.append(f'\t(fp_rect (start {w} 0) (end {r(w + TIP_CLEAR)} {h}) {stroke.format(w=0.1)} (fill no) (layer "Dwgs.User"))')
    o.append(f'\t(fp_text user "no copper on any layer in the patch or in the {TIP_CLEAR:g} mm beyond the open tip" '
             f'(at {r(w / 2)} {r(h + 4.0)} 0) (layer "Cmts.User") {font.format(s=0.6, t=0.09)})')
    o.append(f'\t(fp_text user "1 feed, 2 ground (via). TI AN043 copper, unchanged; tune at the matching parts" '
             f'(at {r(w / 2)} {r(h + 5.0)} 0) (layer "Cmts.User") {font.format(s=0.6, t=0.09)})')
    # Pads: copper only.
    for name, kind, x, y, pw, ph in pads():
        if kind == 'via':
            o.append(f'\t(pad "{name}" thru_hole circle (at {x} {y}) (size {pw} {ph}) (drill {VIA_DRILL}) (layers "*.Cu") '
                     '(remove_unused_layers no) (zone_connect 2))')
        else:
            o.append(f'\t(pad "{name}" connect rect (at {x} {y}) (size {pw} {ph}) (layers "F.Cu") (zone_connect 2))')
    # The patch, and TIP_CLEAR beyond the open tip, as a rule area on every copper layer.
    kx = r(w + TIP_CLEAR)
    layers = ' '.join(f'"{name}"' for name in COPPER_LAYERS)
    o.append(f'\t(zone (layers {layers}) (name "antenna patch and tip clearance: no copper") (hatch edge 0.5) (connect_pads (clearance 0)) '
             '(min_thickness 0.25) '
             '(keepout (tracks not_allowed) (vias not_allowed) (pads allowed) (copperpour not_allowed) (footprints allowed)) '
             '(placement (enabled no) (sheetname "")) '
             '(fill (thermal_gap 0.5) (thermal_bridge_width 0.5) (island_removal_mode 0)) '
             f'(polygon (pts (xy 0 0) (xy {kx} 0) (xy {kx} {h}) (xy 0 {h}))))')
    o.append('\t(embedded_fonts no)')
    o.append(')')
    return '\n'.join(o) + '\n'


def stock_corners():
    """Corners of KiCad's stock AN043 footprint in this footprint's frame, or None if it is not installed."""
    if not STOCK.exists():
        return None
    poly = re.search(r'\(fp_poly\s*\(pts(.*?)\)\s*\(stroke', STOCK.read_text(), re.S).group(1)
    pts = [(float(x), float(y)) for x, y in re.findall(r'\(xy ([-\d.]+) ([-\d.]+)\)', poly)]
    # Its origin is the feed pad's centre, ground below. Its via cut-out is a ring of points off the 0.01 mm grid.
    feed_x, half = (FEED_X[0] + FEED_X[1]) / 2, D4 / 2
    on_grid = [(x, y) for x, y in pts if abs(x * 100 - round(x * 100)) < 1e-6 and abs(y * 100 - round(y * 100)) < 1e-6]
    return {(r(x + feed_x), r(-(y + half))) for x, y in on_grid}


def checks():
    """What the copper has to keep; raises if a constant is changed carelessly."""
    rects, pts = rectangles(), outline()
    w, h = TI_SIZE
    # TI's own sums: the antenna's box is the 15.2 x 5.7 mm of the note.
    assert abs(max(x1 for _, _, x1, _ in rects) + D3 - w) < 1e-6, 'width is not 15.2 mm'
    assert abs(D2 + W2 + L6 - h) < 1e-6, 'height is not 5.7 mm'
    assert abs(W1 + D5 + W2 + D6 + W2 - L3) < 1e-6, 'the first top bar does not span L3'
    assert min(x0 for x0, _, _, _ in rects) == D1
    # Against TI's Gerber: the same twelve rectangles, to GERBER_TOLERANCE.
    inch = 0.00254
    gx0, ground = TI_GERBER[0][0], TI_GERBER[0][1] + D4 / inch
    worst = 0.0
    for mine, (x0, y0, x1, y1) in zip(rects, TI_GERBER):
        theirs = ((x0 - gx0) * inch + D1, (y0 - ground) * inch, (x1 - gx0) * inch + D1, (y1 - ground) * inch)
        off = max(abs(a - b) for a, b in zip(mine, theirs))
        assert off <= GERBER_TOLERANCE, f'{mine} is {off:.3f} mm from TI\'s Gerber {tuple(round(v, 3) for v in theirs)}'
        worst = max(worst, off)
    # The outline covers exactly the rectangles: sampled every 0.05 mm, off the edges.
    for i in range(int(w / 0.05)):
        for j in range(-12, int(h / 0.05)):
            x, y = i * 0.05 + 0.025, j * 0.05 + 0.025
            in_rects = any(x0 < x < x1 and y0 < y < y1 for x0, y0, x1, y1 in rects)
            assert inside(pts, x, y) == in_rects, f'outline and rectangles disagree at ({x:.3f}, {y:.3f})'
    # Against KiCad's stock footprint, where installed.
    stock = stock_corners()
    assert stock is None or stock == set(pts), sorted(stock ^ set(pts))
    # The copper stays in the patch except for the two arm ends, which reach D4 into the ground.
    assert all(0 < x < w and y < h - BOARD_EDGE_CLEAR for x, y in pts)
    assert {y for _, y in pts if y < 0} == {-D4}
    for name, kind, x, y, pw, ph in pads():
        assert y + ph / 2 <= 1e-9, f'pad {name} reaches into the patch'
    assert abs(BAR_OUT - 4.9) < 1e-6 and abs(TIP_Y - 0.46) < 1e-6
    text = footprint()
    assert text.count('(') == text.count(')')
    assert 'F.Mask' not in text and 'F.Paste' not in text and 'F.SilkS' not in text
    return worst, stock is not None


def main():
    worst, stock = checks()
    LIBRARY.mkdir(parents=True, exist_ok=True)
    (LIBRARY / f'{NAME}.kicad_mod').write_text(footprint())
    px, py, w, h = patch()
    print(f'{NAME}: copper is within {worst:.3f} mm of TI\'s Gerber' + (' and has the corners of KiCad\'s stock footprint' if stock else
          '; KiCad\'s stock footprint is not installed, so that check was skipped'))
    print(f'origin: the patch\'s top-left corner in the front view, board ({px:.2f}, {py:.2f}), rotation 0')
    print(f'patch: x {px:.2f} to {px + w:.2f}, y {py:.2f} to {py + h:.2f}; ground edge y {py:.2f}; board edge y {py + h + BOARD_EDGE_CLEAR:.2f}')
    print(f'rule area (no pour, track or via, four layers): x {px:.2f} to {px + w + TIP_CLEAR:.2f}, y {py:.2f} to {py + h:.2f}')
    for name, kind, x, y, pw, ph in pads():
        what = f'via, {VIA_DRILL} mm hole' if kind == 'via' else 'copper only'
        print(f'pad {name} ({what}): footprint ({x:.2f}, {y:.2f}), board ({px + x:.2f}, {py + y:.2f}), {pw:g} x {ph:g}')
    print(f'top bar\'s outer edge {h + BOARD_EDGE_CLEAR - BAR_OUT:.1f} mm from the board edge (TI: {D2} mm); '
          f'open tip at board x {px + rectangles()[-1][2]:.2f}, {TIP_Y:.2f} mm from the ground edge')


if __name__ == '__main__':
    main()
