"""KiCad footprint for the contact row on the back of the board: six gold contacts between two magnets.

The owner chose this arrangement on December 2 from eight drawn on vintage-camera motifs
(hardware/beta/contacts/candidates, B): the row of parts on the bottom plate of a system SLR, reduced to three on
one centre line. From left to right as the back is read: a plain round button (a bare magnet), a pocket of gold
accessory contacts in a fine round-cornered outline, and a tripod bush (a magnet in a gold collar). It sits behind
the lower end of the cell, on the centre line of the "GLOBAL X" wordmark, with the plain magnet directly below the
LED window and the bush directly below the exposure dial's window.

The six contacts are the board's programming and charging contacts, reached by a small adapter with one spring pin
per contact and two magnets that pull it on. Each contact is a gold dot with a plated hole at its centre that
carries the net through the board, so nothing is routed on the back.

Order of the contacts, as the back is read (chosen by the lead on December 2; the designer's order differed):

    top row:     BAT+   RX    3V3
    bottom row:  GND    TX    BOOT

  - The cell's positive contact has ground beside it on purpose. The magnets collect steel, and a staple across two
    dots is likely sooner or later. Across BAT+ and ground it shorts the cell through the resettable fuse F201, which
    opens.
  - Every signal dot is behind a resistor on the board (PROTECTED below: RX 1 k, TX 1 k, BOOT 510 ohm), so cell
    voltage or an adapter pin landing on the wrong dot cannot push more than a few milliamps through a module pin.
    TX is BAT+'s diagonal neighbour, 1.7 mm gold to gold; RX is beside it.
  - NOT protected, and accepted: a bridge from BAT+ to 3V3 (the two ends of the top row, 3.0 mm gold to gold, RX
    between them) puts the cell on the 3.3 V rail, and the fuse does not open because the running board draws less
    than its hold current. No order avoids it: of the 720 orders none keeps 3V3 out of BAT+'s row and off its
    diagonal while meeting the rules here (final review, December 2). The pocket's bare ground outline 0.5 mm from
    every dot makes it likely that anything long enough to bridge also touches ground, and then the fuse opens.
  - Ground and 3.3 V are at opposite corners, so an adapter that lands a whole pitch off in any direction never has
    both its supply pins on contacts at once.
  - BOOT is not a nearest neighbour of the ground dot. The ground outline is 0.5 mm from it all the same; with the
    4.7 k pull-up a film of under about 1.6 k would be needed to select download mode.

Rules this places on the adapter: BOOT is pulled low only through about 470 ohm, never a hard link or a bare
switch (seated one row up, its ground pin is on BAT+ and its BOOT pin on 3V3); both UART lines carry series
resistors of their own; the 3.3 V supply is limited to between 500 mA and 1 A; spring pins have rounded or crown
tips, because each dot has a 0.3 mm hole at its centre.

Each dot's plated hole is open in the mask on BOTH faces. Covered on the parts side it would be a pocket closed at
one end, which can hold plating chemistry and stain the gold dot it opens in. The lands on the parts side are
0.8 mm, lie under the cell, and are covered with tape before the cell goes on.

The magnets are 3 x 1 mm discs glued into unplated holes, flush with the back, north pole out on the left and south
pole out on the right. The adapter carries the opposite pair, so turned half a turn it is pushed off. As a second
guard the pocket stands POCKET_OFFSET off the midpoint between the magnets: a reversed adapter's pins come down on
mask between the dots.

The footprint is drawn as the back reads, on the front layers, and is flipped left to right when placed, like the
logo. Gold artwork (the pocket's outline and the collar) is opened in the mask over the ground pour.

Run:  python3 tools/build_contacts_footprint.py
"""
import math
from pathlib import Path

import build_logo_footprint as logo            # slit() and num(): outlines with holes, number formatting

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / 'hardware/beta/GXB.pretty'
NAME = 'Contacts_Baseplate_Row_2x3_P2.2mm_Magnets_D3mm'

CENTRE_BACK = (69.7, 46.6)        # footprint origin on the back: midway between the magnets, on the wordmark's centre line
PITCH = 2.2                       # between contacts, both ways
POCKET_OFFSET = -0.55             # the pocket's middle column stands this far from the origin (toward the plain magnet)
PAD_GOLD = 1.4                    # the gold dot: the mask opening
PAD_COPPER = 1.6                  # the copper disc under it, larger than the opening so the dot stays round
HOLE_DRILL, HOLE_LAND = 0.3, 0.8  # plated hole at each dot's centre; its land on the other layers (0.25 mm ring)
MAGNET_X = 6.5                    # magnets at -MAGNET_X (north out) and +MAGNET_X (south out): 13 mm apart
MAGNET_D, MAGNET_HOLE, MAGNET_KEEPBACK = 3.0, 3.2, 0.3      # disc, its unplated hole, copper held back from the hole (the board's own rule for unplated holes)
FRAME_R, FRAME_LINE = 1.35, 0.3   # the pocket's outline: corner radius about the corner dots' centres; line width
COLLAR_IN, COLLAR_OUT = 2.05, 2.6 # the bush's gold collar round the right-hand magnet (radii)
KEEPOUT = 0.75                    # beyond the gold and the holes: no other via, no track on this side
ADAPTER = (-9.3, -3.9, 9.3, 3.9)  # the adapter where it lies on the back (corner radius 1.5)
CHORD = 0.002

# (pad number, name, net, column, row): columns -1, 0, 1 from the plain magnet toward the bush; rows -1 top, 1 bottom.
PADS = [('1', 'GND', 'GND', -1, 1), ('2', '3V3', '3V3', 1, -1), ('3', 'TX', 'UART_TX', 0, 1),
        ('4', 'RX', 'UART_RX', 0, -1), ('5', 'BOOT', 'BOOT', 1, 1), ('6', 'BAT+', 'CONTACT_BAT', -1, -1)]
MAGNETS = [('N', -MAGNET_X), ('S', MAGNET_X)]
# Signal contacts and the series resistor that stands between each dot and the module's pin (module.json).
PROTECTED = {'RX': 'R203, 1 k', 'TX': 'R202, 1 k', 'BOOT': 'R205, 510 ohm'}

num = logo.num


def pad_centres():
    """Each pad's centre in footprint coordinates (as the back reads, y down), by pad number."""
    return {n: (POCKET_OFFSET + col * PITCH, row * PITCH / 2) for n, _, _, col, row in PADS}


def magnet_centres():
    return [(pole, (x, 0.0)) for pole, x in MAGNETS]


def box(margin=0.0):
    """Extent of the gold and the holes about the origin, grown by `margin`: (x0, y0, x1, y1)."""
    return -MAGNET_X - MAGNET_HOLE / 2 - margin, -COLLAR_OUT - margin, MAGNET_X + COLLAR_OUT + margin, COLLAR_OUT + margin


def on_board(point, centre=CENTRE_BACK):
    """A footprint point as (back view, front view) board coordinates."""
    bx, by = centre[0] + point[0], centre[1] + point[1]
    return (bx, by), (85.60 - bx, by)


def circle(cx, cy, r):
    steps = max(24, int(math.pi / math.acos(1 - CHORD / r)) + 1)
    return [(cx + r * math.cos(2 * math.pi * k / steps), cy + r * math.sin(2 * math.pi * k / steps)) for k in range(steps)]


def rounded(x0, y0, x1, y1, r):
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        steps = max(8, int(math.pi / 2 / math.acos(1 - CHORD / r)) + 1)
        pts += [(cx + r * math.cos(math.radians(a0 + 90 * k / steps)), cy + r * math.sin(math.radians(a0 + 90 * k / steps))) for k in range(steps + 1)]
    return pts


def artwork():
    """The gold line-work as (outer ring, [hole]) pairs: the pocket's outline and the bush's collar."""
    c = pad_centres()
    xs, ys = [p[0] for p in c.values()], [p[1] for p in c.values()]
    half = FRAME_LINE / 2
    x0, x1, y0, y1 = min(xs) - FRAME_R, max(xs) + FRAME_R, min(ys) - FRAME_R, max(ys) + FRAME_R
    frame = (rounded(x0 - half, y0 - half, x1 + half, y1 + half, FRAME_R + half), [rounded(x0 + half, y0 + half, x1 - half, y1 - half, FRAME_R - half)])
    collar = (circle(MAGNET_X, 0, COLLAR_OUT), [circle(MAGNET_X, 0, COLLAR_IN)])
    return {'pocket': frame, 'collar': collar}, (x0, y0, x1, y1)


def misfit():
    """Where each adapter pin lands when the adapter is a pitch off or turned half a turn: {case: {pin: pad or None}}."""
    c = pad_centres()
    name = {n: nm for n, nm, *_ in PADS}
    out = {}
    cases = {'one pitch left': (-PITCH, 0, 1), 'one pitch right': (PITCH, 0, 1), 'one row up': (0, -PITCH, 1), 'one row down': (0, PITCH, 1), 'turned half a turn': (0, 0, -1)}
    for case, (dx, dy, s) in cases.items():
        lands = {}
        for n, (x, y) in c.items():
            px, py = s * x + dx, s * y + dy
            near = min(c, key=lambda m: math.hypot(c[m][0] - px, c[m][1] - py))
            d = math.hypot(c[near][0] - px, c[near][1] - py)
            lands[name[n]] = (name[near] if d < PAD_GOLD / 2 + 0.25 else None, d)
        out[case] = lands
    return out


def checks():
    c = pad_centres()
    by = {nm: c[n] for n, nm, *_ in PADS}
    dist = lambda a, b: math.hypot(by[a][0] - by[b][0], by[a][1] - by[b][1])
    notes = []
    least = min(dist(a, b) for a in by for b in by if a < b)
    assert least >= PITCH - 1e-9
    nearest_gnd = sorted((dist('GND', o), o) for o in by if o != 'GND')
    assert all(o != 'BOOT' for d, o in nearest_gnd if d <= nearest_gnd[0][0] + 1e-9), 'BOOT is a nearest neighbour of ground'
    neighbours = sorted(o for o in by if o != 'BAT+' and dist('BAT+', o) <= PITCH + 1e-9)
    assert neighbours == ['GND', 'RX'], f'BAT+ must have only ground and the protected RX beside it, not {neighbours}'
    bare = sorted(o for o in by if o not in ('GND', '3V3', 'BAT+') and o not in PROTECTED)
    assert not bare, f'signal contacts with no series resistor on the board: {bare}'
    diagonal = sorted(o for o in by if o != 'BAT+' and PITCH + 1e-9 < dist('BAT+', o) <= PITCH * math.sqrt(2) + 1e-9)
    assert all(o == 'GND' or o in PROTECTED for o in diagonal), f'BAT+ has an unprotected diagonal neighbour: {diagonal}'
    for case, lands in misfit().items():
        both = [pin for pin in ('GND', '3V3') if lands[pin][0]]
        if case == 'turned half a turn':
            assert not any(pad for pad, _ in lands.values()), 'a reversed adapter must come down on mask, not on contacts'
        else:
            assert len(both) < 2, f'{case}: the adapter\'s ground and 3.3 V pins both land on contacts'
    art, (x0, y0, x1, y1) = artwork()
    gap_pad = min(min(px - PAD_GOLD / 2 - (x0 + FRAME_LINE / 2), (x1 - FRAME_LINE / 2) - px - PAD_GOLD / 2, py - PAD_GOLD / 2 - (y0 + FRAME_LINE / 2), (y1 - FRAME_LINE / 2) - py - PAD_GOLD / 2) for px, py in c.values())
    assert gap_pad >= 0.5 - 1e-9, f'pocket outline {gap_pad:.2f} mm from a dot'
    assert COLLAR_IN - MAGNET_HOLE / 2 >= 0.4 and (MAGNET_X - COLLAR_OUT) - (x1 + FRAME_LINE / 2) >= 0.35
    assert (x0 - FRAME_LINE / 2) - (-MAGNET_X + MAGNET_HOLE / 2) >= 0.4
    assert (HOLE_LAND - HOLE_DRILL) / 2 >= 0.2 and PAD_COPPER > PAD_GOLD and PITCH - PAD_COPPER >= 0.5
    notes.append(f'least distance between contacts {least:.2f} mm; BOOT to ground {dist("BOOT", "GND"):.2f} mm; BAT+ has only {" and ".join(neighbours)} beside it '
                 f'and {" and ".join(diagonal)} on its diagonal; every signal contact has its resistor ({", ".join(f"{k}: {v}" for k, v in sorted(PROTECTED.items()))})')
    notes.append(f'pocket outline {gap_pad:.2f} mm from the dots; collar {COLLAR_IN - MAGNET_HOLE / 2:.2f} mm from its hole; magnets {2 * MAGNET_X:g} mm apart')
    return notes


def footprint():
    x0, y0, x1, y1 = box(KEEPOUT)
    text = '(effects (font (size 0.6 0.6) (thickness 0.09)))'
    order = '; '.join(f'{n} {nm}' for n, nm, *_ in PADS)
    o = [f'(footprint "{NAME}"', '\t(version 20260206)', '\t(generator "global-x-camera-tools")', '\t(layer "F.Cu")',
         f'\t(descr "Contact row for the back of the board: six gold contacts ({order}) in a pocket outline between two {num(MAGNET_D)} mm magnets set '
         f'flush in unplated {num(MAGNET_HOLE)} mm holes, the right one in a gold collar. Each contact is a {num(PAD_GOLD)} mm dot with a plated '
         f'{num(HOLE_DRILL)} mm hole. Drawn as the back reads; flip to the back to place it. No other via and no track on its side inside the box.")',
         '\t(tags "contacts pogo programming charge magnets")',
         f'\t(property "Reference" "REF**" (at 0 {num(y0 - 1.2)} 0) (layer "F.Fab") (hide yes) (effects (font (size 1 1) (thickness 0.15))))',
         f'\t(property "Value" "{NAME}" (at 0 {num(y1 + 1.2)} 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))',
         '\t(attr smd exclude_from_pos_files exclude_from_bom)']
    art, _ = artwork()
    for outer, holes in art.values():
        pts = [(num(x), num(y)) for x, y in logo.slit(outer, holes)]
        pts = [q for j, q in enumerate(pts) if q != pts[j - 1]]
        o.append(f'\t(fp_poly (pts {" ".join(f"(xy {x} {y})" for x, y in pts)}) (stroke (width 0) (type solid)) (fill yes) (layer "F.Mask"))')
    ax0, ay0, ax1, ay1 = ADAPTER
    o.append(f'\t(fp_rect (start {num(ax0)} {num(ay0)}) (end {num(ax1)} {num(ay1)}) (stroke (width 0.1) (type dash)) (fill no) (layer "F.Fab"))')
    o.append(f'\t(fp_text user "adapter" (at 0 {num(ay1 + 0.6)} 0) (layer "F.Fab") {text})')
    for pole, (mx, my) in magnet_centres():
        o.append(f'\t(fp_circle (center {num(mx)} {num(my)}) (end {num(mx + MAGNET_D / 2)} {num(my)}) (stroke (width 0.1) (type solid)) (fill no) (layer "F.Fab"))')
        o.append(f'\t(fp_text user "{pole} out" (at {num(mx)} {num(-COLLAR_OUT - 0.7)} 0) (layer "F.Fab") {text})')
        o.append(f'\t(pad "" np_thru_hole circle (at {num(mx)} {num(my)}) (size {num(MAGNET_HOLE)} {num(MAGNET_HOLE)}) (drill {num(MAGNET_HOLE)}) (layers "*.Cu" "*.Mask") (clearance {num(MAGNET_KEEPBACK)}))')
    c = pad_centres()
    for n, name, net, col, row in PADS:
        px, py = c[n]
        o.append(f'\t(fp_text user "{name}" (at {num(px)} {num(py + row * 1.75)} 0) (layer "F.Fab") {text})')
        o.append(f'\t(pad "{n}" smd circle (at {num(px)} {num(py)}) (size {num(PAD_COPPER)} {num(PAD_COPPER)}) (layers "F.Cu" "F.Mask") '
                 f'(solder_mask_margin {num((PAD_GOLD - PAD_COPPER) / 2)}) (zone_connect 0))')
        connect = ' (zone_connect 2)' if net in ('GND', '3V3') else ''
        o.append(f'\t(pad "{n}" thru_hole circle (at {num(px)} {num(py)}) (size {num(HOLE_LAND)} {num(HOLE_LAND)}) (drill {num(HOLE_DRILL)}) '
                 f'(layers "*.Cu" "*.Mask") (solder_mask_margin 0){connect})')       # open on both faces: see the docstring
    o.append(f'\t(fp_rect (start {num(x0)} {num(y0)}) (end {num(x1)} {num(y1)}) (stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd"))')
    o.append(f'\t(fp_rect (start {num(x0)} {num(y0)}) (end {num(x1)} {num(y1)}) (stroke (width 0.1) (type dash)) (fill no) (layer "Dwgs.User"))')
    o += ['\t(zone', '\t\t(layer "F.Cu")', '\t\t(name "contacts")', '\t\t(hatch edge 0.5)', '\t\t(connect_pads (clearance 0))', '\t\t(min_thickness 0.25)',
          '\t\t(keepout (tracks not_allowed) (vias not_allowed) (pads allowed) (copperpour allowed) (footprints allowed))',
          '\t\t(placement (enabled no) (sheetname ""))', '\t\t(fill (thermal_gap 0.5) (thermal_bridge_width 0.5) (island_removal_mode 0))',
          f'\t\t(polygon (pts (xy {num(x0)} {num(y0)}) (xy {num(x1)} {num(y0)}) (xy {num(x1)} {num(y1)}) (xy {num(x0)} {num(y1)})))', '\t)',
          '\t(embedded_fonts no)', ')']
    return '\n'.join(o) + '\n'


def main():
    notes = checks()
    path = LIBRARY / f'{NAME}.kicad_mod'
    path.write_text(footprint())
    x0, y0, x1, y1 = box()
    print(f'{path.name}: gold and holes {x1 - x0:.2f} x {y1 - y0:.2f} mm, centred on the back at {CENTRE_BACK}')
    for line in notes:
        print('  ' + line)
    c = pad_centres()
    for n, name, net, *_ in PADS:
        back, front = on_board(c[n])
        print(f'  pad {n} {name:5} {net:12} back ({back[0]:.2f}, {back[1]:.2f})  front ({front[0]:.2f}, {front[1]:.2f})')
    for pole, m in magnet_centres():
        back, front = on_board(m)
        print(f'  magnet, {pole} out      back ({back[0]:.2f}, {back[1]:.2f})  front ({front[0]:.2f}, {front[1]:.2f})')
    print('the adapter, looking at its contact face (the mirror image; mm from the midpoint between its magnets):')
    for n, name, *_ in PADS:
        print(f'  {name:5} ({-c[n][0]:+.2f}, {c[n][1]:+.2f})')
    print(f'  magnet with its south pole to the camera ({MAGNET_X:+.2f}, +0.00); north pole to the camera ({-MAGNET_X:+.2f}, +0.00)')
    print('where the adapter\'s pins land when it is off its place:')
    for case, lands in misfit().items():
        print(f'  {case:18} ' + '  '.join(f'{pin}>{pad}' for pin, (pad, _) in lands.items() if pad) or '  nothing touches')


if __name__ == '__main__':
    main()
