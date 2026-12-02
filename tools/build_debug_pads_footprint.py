"""KiCad footprint for the programming and charging contacts: six gold dots between two magnets, on the back.

The contacts are reached with spring pins on a small adapter that two magnets pull onto the board (owner,
December 2: "find a location for the debug pads where there would be room to flank them with a pair of
magnets ... the size of the cluster could be much smaller"). They replace the seven pads under the logo.
The six dots cover 6.6 x 4.0 mm, and 17.2 x 4.2 mm with the two magnets, against 28 x 2 mm of pads before.

The footprint is drawn as the user sees it, on the front layers, like the logo: add it to the board, then flip
it left to right onto the back. Left and right below are as the BACK is read.

    (N)   BOOT  TX   GND   (S)          5  3  1
          BAT+  3V3  RX                 6  2  4

The adapter's contact face is the mirror image of this (adapter_view() below, printed when this is run):

    (N)   GND   TX   BOOT  (S)          N, S here: the pole of the ADAPTER's magnet that faces the camera
          RX    3V3  BAT+

Where every figure came from. "Read" means read from the named source; "chosen" means chosen here.

Contacts
- PITCH 2.54: chosen. Two rows of three on 2.54 mm is the commonest spring-pin pattern: six Mill-Max 0906
  pins, or one Mill-Max 813-22-006-30-xxx101 double-row spring header, fit it. A 1 x 6 row would be 25 mm long
  with its magnets. 1.27 mm pitch (0.8 mm pads) needs the adapter held to +/-0.2 mm, which two magnets alone do
  not promise, and saves only 2.5 mm because the magnets set the width.
- PAD_GOLD 1.5, PAD_COPPER 1.7: chosen. The gold dot is the mask opening; the copper under it is 0.1 mm larger
  all round, so the dot is a clean circle whichever way the mask lands. A pin may stand 0.75 mm off centre and
  still touch; the estimate for magnets alone is 0.3 to 0.5 mm. The plunger of a 0906 pin is 1.07 mm across
  (read: Mill-Max catalogue page "Discrete spring-loaded contacts, through-hole mount", .042 DIA.), the mask
  between two dots is 1.04 mm, and the plunger's end is rounded, so one pin cannot join two dots. The copper
  discs are 0.84 mm apart, which leaves 0.34 mm of ground pour between them at the pours' 0.25 mm clearance
  (POUR_CLEARANCE and POUR_MIN_WIDTH, read from the board's zones with pcbnew): with larger discs the pour
  breaks up between the dots and bare laminate shows as a patch under the mask (seen on a trial board).
- HOLE_DRILL 0.3: read, the board's own via drill (hardware/beta/p4/README.md, design rules). HOLE_LAND 0.8:
  chosen by the second check; the first draft had the via's 0.6 mm. A footprint pad's hole goes to the drill
  file as a plated pad hole, not as a via, and for those fab-rules.json asks a 0.2 mm ring ("annular ring,
  plated pad hole", PCBWay's normal figure; its other table says 0.254 mm; "pth_annular_min": 0.2). 0.3 in 0.8
  is a 0.25 mm ring, the same as the logo's pads had (0.4 in 0.9). It shows nowhere: on the back the land is
  inside the dot, on the other layers it is under mask or inside the board. A plated hole in the centre of each
  dot carries the net through the board, as the owner asked for under the logo on November 30. It is kept
  because (1) the back copper then needs no track at all (README, Layers: no tracks on B.Cu if possible; the
  routers open B.Cu only to nets that have a back pad without a plated hole), (2) a via beside a dot does not
  fit between dots 1.04 mm apart and would spoil the pattern outside them, (3) a rounded plunger seats on the
  hole's rim. The land on the parts side is under mask (no mask layer there), because the cell lies on it.
- Order: chosen. BOOT is not beside ground, so a damp finger cannot select download mode (its pull-up is
  4.7 k for the same reason, module.json R204). The cell's positive terminal is in the corner farthest from
  ground.
  3V3 is in the middle of the bottom row and RX in the corner under ground (changed by the second check; the
  first draft had them the other way round, ground and 3V3 in one column). Reason: an adapter that is slid on
  from the side, or lands one pitch off, touches the wrong pads for a moment with its supply live. With ground
  and 3V3 in one column, one pitch to the left put the adapter's ground on TX and its 3.3 V on RX: the camera
  was then fed through two of the module's protection diodes. In this order no shift by whole pitches (columns,
  rows or both) puts the adapter's ground and its 3.3 V on two pads at once, except ground on TX with 3.3 V on
  the cell's pad, where the cell's own voltage (above about 2.7 V whenever its protection board lets it out)
  stands against the 3.3 V and nothing flows (misfit() and checks() below; all 720 orders were scored by rule
  in scratch, 16 pass this with BOOT not beside ground, and none of the 720 is safe turned half a turn).
  The price: RX now has ground beside it, so a wet finger can pull RX low; the firmware must turn on RX's
  pull-up and ignore noise there, as it already had to.
  Turned half a turn and pressed on against the magnets, the adapter's ground lands on the cell's pad, its
  3.3 V on TX and its charge pin on ground. That destroys things. Only the magnets (they push the adapter off
  that way round) and the adapter's lopsided outline prevent it.
  The adapter's BOOT button needs about 470 ohm in series (still 0.3 V on BOOT against 4.7 k): held down while
  the adapter goes on, a bare button joins whatever its pin touches to the adapter's ground, the cell's pad
  included (one row too low).
- The ground dot is NOT merged into the back pour (zone_connect 0 on its disc): all six dots then show the
  same ring. It reaches the ground plane and the front fill through its hole.

Magnets
- MAGNET_D 4.0, MAGNET_T 1.0, MAGNET_TOL 0.1: read, supermagnete data sheet S-04-01-N (disc 4 x 1 mm, N45,
  nickel, +/-0.1 mm, "strength approx. 250 g" on thick steel). One in each hole, flush with the BACK, glued.
  1.0 mm thick because the cell lies over the holes on the parts side and nothing may stand proud there: the
  board may be as thin as 1.45 mm (BOARD_T_MIN, read: fab-rules.json, PCBWay 1.61 mm +/-10 %), and a 1.5 mm
  magnet may be 1.6 mm.
- MAGNET_HOLE 4.2: chosen. Unplated holes come out +/-0.05 mm (read: fab-rules.json), the magnet +/-0.1 mm, so
  the smallest hole (4.15) still takes the largest magnet (4.10); the glue fills the rest.
- MAGNET_KEEPBACK 0.4: chosen, above the board's 0.3 mm (gxb.kicad_dru, npth_to_copper). A magnet is plated
  metal. Copper that reached the wall of its hole on two layers would be joined by it: 3.3 V on In2.Cu to
  ground on the others. 0.4 mm is twice the worst sum of hole position (0.075), hole size (0.025) and layer
  register (taken as 0.1).
- MAGNET_PITCH 13.0: chosen, for the look and nothing else. It is the distance between the shutter LED's axis
  and the exposure dial's window (EXPOSURE_X in tools/build_control_cluster_preview.py less SW_X in
  tools/build_shutter_fit_preview.py), so with the centre at CENTRE_BACK each magnet sits straight under one
  of those two holes. Anything from 12.9 mm leaves pour between a dot and a hole.
- Poles: north out at the left (under the LED), south out at the right, as the back is read. The adapter has
  the opposite pair, so it is pulled on one way and pushed off when turned round. Only "the two differ, and
  every board is the same" matters; set them with one finished adapter held behind the holes.
- Force, estimated (charge model fitted to supermagnete's own figures for ten discs, model x 0.72): each
  4 x 1 mm disc against a 4 x 4 mm disc on the adapter (S-04-04-N) holds 3.6 N in contact and 2.9 N at 0.1 mm,
  so 5.8 to 7.2 N for the pair, +/-30 %. Six 0906 pins pressed 0.3 mm push back 2.6 N (read: spring 76, 25 g
  at first touch, 60 g at 0.5 mm), 3.5 N at mid stroke. The second check recomputed the magnets with another
  model (current loops, Maxwell's coaxial-loop force) and got the same figures within 1 %; both rest on the
  same factor from the maker's steel-plate figures, so the +/-30 % stands. Sideways the pair centres the adapter
  with about 2 N at most (same kind of estimate), which is no more than the friction of pins and magnet faces:
  that the magnets alone seat it within the dots' 0.75 mm is NOT shown and wants a trial on a bare board.

Where it goes (CENTRE_BACK, chosen; the placement draft should own this figure once it is accepted)
- Back view (69.7, 20.0): behind the top of the cell, under the dials. Board coordinates, the parts side,
  (15.9, 20.0). The cell's area is empty on every copper layer and takes tracks and vias but no parts
  (tools/build_p4_board.py, rule area "cell"), and nothing of this footprint stands on that side. Measured on
  the board of December 2 with pcbnew: the keep-out box is inside the cell's area by 1.25 mm or more; a magnet
  hole's edge is 2.9 mm or more from every courtyard on the parts side (module 2.9, R501 2.95, exposure dial 3.0).
- y 20.0, not higher: 2.0 mm of the cell's area stays free above the left magnet's keep-back for the tracks
  that leave the module's top row (the LED's and these three).
- Module pads 62, 64 and 65 are 16.1, 16.6 and 18.6 mm away in a straight line (measured on a scratch board built
  by tools/build_p4_board.py). 3.3 V and ground are the planes under it.
- Magnet centre to the antenna's copper-free patch 28.5 mm (wanted: more than 20 mm, the antenna's reactive
  near field at 2.45 GHz, wavelength / 2 pi); to the coil L101 48 mm (wanted: more than 25 mm, where even the
  adapter's larger magnet adds under 1 mT to a core that works at some hundred mT); to the camera slot 34 mm;
  to the RTC and the orientation sensor 60 mm; to the card socket 49 mm.

Adapter (drawn on the fab layer as it lies on the board, seen through it)
- ADAPTER 22 x 12 mm, its top edge ADAPTER_ABOVE 4.0 mm above the centre: chosen. The top edge stops 1.8 mm
  short of the LED's 3.2 mm hole, so the LED stays in sight while the adapter is on. Only the outline is here.
- ADAPTER_MAGNET_T 4.0, ADAPTER_STANDOFF 3.2: read and chosen. Two 4 x 4 mm discs (supermagnete S-04-04-N,
  N45, "approx. 590 g") stand 3.2 mm out of the adapter's board; two 3.2 mm (or 1/8 inch) drill shanks on a
  steel plate are the setting gauge. A Mill-Max 0906-0 pin stands 3.48 mm above its board (read: .098 + .039
  in the catalogue drawing), so each is pressed 0.3 mm of its 0.99 mm stroke. That is the nominal figure only:
  the pins' length is +/-0.15 mm (read: the same page, "Tolerances on lengths +/-.006"), and the dots lie a
  mask's thickness below the face the magnets meet on, so a short pin can end up barely touching. Better to
  set the magnets from the pins themselves: stand the soldered pins on a 0.3 to 0.4 mm shim on the steel plate
  and let the magnets drop to the plate beside it.
- Fit the magnets after soldering: they lose strength above 80 C (read: the same data sheets).

Rule area: the footprint carries one, on its own copper side (the back once flipped), box KEEPOUT beyond the
gold and the holes: no track, no via. A via is on every layer, so this keeps every other via out of the box.
The courtyard is the same box, as in the logo footprint, so tools/build_p4_board.py can draw its own named
rule areas from it for the routers that read only the board's.

Run:  python3 tools/build_debug_pads_footprint.py
"""
import math
from pathlib import Path

LIBRARY = Path(__file__).resolve().parents[1] / 'hardware/beta/GXB.pretty'

PITCH = 2.54                                  # between dots, both ways
PAD_GOLD, PAD_COPPER = 1.5, 1.7               # the mask opening that shows; the copper disc under it
HOLE_DRILL, HOLE_LAND = 0.3, 0.8              # the plated hole at each dot's centre and its land on the other layers
PAD_HOLE_RING_MIN = 0.2                       # fab-rules.json, "pth_annular_min": the ring round a plated pad hole
# Pad number, name, net in the circuit files, column (-1 left, 0, +1 right) and row (-1 top, +1 bottom), as the back is read.
# The numbers stay with the nets of the first draft (1 GND, 2 3V3, 3 TX, 4 RX, 5 BOOT, 6 BAT+); they do not count round the pattern.
PADS = [('1', 'GND', 'GND', 1, -1), ('2', '3V3', '3V3', 0, 1),
        ('3', 'TX', 'UART_TX', 0, -1), ('4', 'RX', 'UART_RX', 1, 1),
        ('5', 'BOOT', 'BOOT', -1, -1), ('6', 'BAT+', 'LOGO_BAT', -1, 1)]
PLANE_NETS = ('GND', '3V3')                   # these two holes join their planes solidly
POUR_CLEARANCE, POUR_MIN_WIDTH = 0.25, 0.25   # the board's pours, every layer (tools/build_p4_board.py)

MAGNET_D, MAGNET_T, MAGNET_TOL = 4.0, 1.0, 0.1
MAGNET_HOLE, MAGNET_HOLE_TOL = 4.2, 0.05
MAGNET_PITCH = 13.0                           # centre to centre; the dots are midway
MAGNET_KEEPBACK = 0.4                         # copper on every layer stays this far from the hole
MAGNETS = [('N', -1), ('S', 1)]               # pole that faces out of the back, and the side it is on as the back is read
BOARD_T_MIN = 1.45                            # thinnest board the fabricator may send

KEEPOUT = 0.75                                # beyond the gold and the holes: no other via, no track on this side
ADAPTER_W, ADAPTER_H, ADAPTER_ABOVE, ADAPTER_R = 22.0, 12.0, 4.0, 1.5
ADAPTER_MAGNET_T, ADAPTER_STANDOFF = 4.0, 3.2  # the adapter's magnets, and how far their faces stand off its board

CENTRE_BACK = (69.7, 20.0)                    # proposed place of the footprint's origin, back view
BOARD_W = 85.60                               # hardware/beta/p4/README.md, Board coordinates
NAME = f'Debug_Pads_2x3_P{PITCH:g}mm_Magnets_D{MAGNET_D:g}mm'


def pad_centres():
    """Centre of each dot, in PADS order, with the footprint's origin as origin, as the back is read."""
    return [(col * PITCH, row * PITCH / 2) for _, _, _, col, row in PADS]


def magnet_centres():
    """Centre of each magnet hole, in MAGNETS order, as the back is read."""
    return [(side * MAGNET_PITCH / 2, 0.0) for _, side in MAGNETS]


def box(margin=0.0):
    """Extent of the gold and the holes about the origin, grown by `margin`: (x0, y0, x1, y1)."""
    half_x = MAGNET_PITCH / 2 + MAGNET_HOLE / 2
    half_y = max(MAGNET_HOLE / 2, PITCH / 2 + PAD_GOLD / 2)
    return -half_x - margin, -half_y - margin, half_x + margin, half_y + margin


def adapter_view():
    """The adapter's contact face, looking at its pins: [(name, x, y)] for the six pins and the two magnets.

    It is the back view mirrored left to right (x changes sign, y does not): the adapter lies face down on the
    back of the camera. A magnet's name here is the pole of the ADAPTER's magnet that faces the camera, the
    opposite of the camera's magnet it meets."""
    other = {'N': 'S', 'S': 'N'}
    pins = [(name, 0.0 - x, y) for (_, name, _, _, _), (x, y) in zip(PADS, pad_centres())]
    return pins + [(f'magnet {other[pole]} to the camera', 0.0 - x, y) for (pole, _), (x, y) in zip(MAGNETS, magnet_centres())]


def misfit(columns=0, rows=0, turned=False):
    """Which pad each adapter pin touches when the adapter sits `columns` pitches to the right and `rows` pitches
    down of its place (as the back is read), or turned half a turn: {pin name: pad name}; a pin on no pad is left out."""
    where = {(col, row): name for _, name, _, col, row in PADS}
    out = {}
    for _, name, _, col, row in PADS:
        c, r = (-col, -row) if turned else (col, row)
        pad = where.get((c + columns, r + 2 * rows))
        if pad:
            out[name] = pad
    return out


def on_board(point, centre=CENTRE_BACK):
    """A footprint point as (back view, parts-side view) board coordinates, once the footprint is flipped at `centre`."""
    bx, by = centre[0] + point[0], centre[1] + point[1]
    return (bx, by), (BOARD_W - bx, by)


def num(v):
    return f'{v:.4f}'.rstrip('0').rstrip('.') if abs(v) > 5e-5 else '0'


def rounded(x0, y0, x1, y1, r, layer, width):
    """A rectangle with rounded corners as four lines and four arcs."""
    stroke = f'(stroke (width {num(width)}) (type solid)) (layer "{layer}")'
    k = r * (1 - math.sqrt(0.5))
    o = [f'\t(fp_line (start {num(x0 + r)} {num(y0)}) (end {num(x1 - r)} {num(y0)}) {stroke})',
         f'\t(fp_line (start {num(x1)} {num(y0 + r)}) (end {num(x1)} {num(y1 - r)}) {stroke})',
         f'\t(fp_line (start {num(x1 - r)} {num(y1)}) (end {num(x0 + r)} {num(y1)}) {stroke})',
         f'\t(fp_line (start {num(x0)} {num(y1 - r)}) (end {num(x0)} {num(y0 + r)}) {stroke})']
    for (ax, ay), (mx, my), (bx, by) in (((x0, y0 + r), (x0 + k, y0 + k), (x0 + r, y0)), ((x1 - r, y0), (x1 - k, y0 + k), (x1, y0 + r)),
                                         ((x1, y1 - r), (x1 - k, y1 - k), (x1 - r, y1)), ((x0 + r, y1), (x0 + k, y1 - k), (x0, y1 - r))):
        o.append(f'\t(fp_arc (start {num(ax)} {num(ay)}) (mid {num(mx)} {num(my)}) (end {num(bx)} {num(by)}) {stroke})')
    return o


def footprint():
    x0, y0, x1, y1 = box(KEEPOUT)
    small = '(effects (font (size 0.5 0.5) (thickness 0.08)))'
    note = '(effects (font (size 0.6 0.6) (thickness 0.09)))'
    order = '; '.join(label + ' row ' + ', '.join(f'{name} ({n})' for n, name, _, col, row in sorted(PADS, key=lambda p: p[3]) if row == r)
                      for r, label in ((-1, 'top'), (1, 'bottom')))
    o = [f'(footprint "{NAME}"', '\t(version 20260206)', '\t(generator "global-x-camera-tools")', '\t(layer "F.Cu")',
         f'\t(descr "Programming and charging contacts for a magnetic spring-pin adapter: six {num(PAD_GOLD)} mm gold dots, two rows of '
         f'three on {num(PITCH)} mm, each with a plated {num(HOLE_DRILL)} mm hole at its centre, between two unplated {num(MAGNET_HOLE)} mm '
         f'holes {num(MAGNET_PITCH)} mm apart for {num(MAGNET_D)} x {num(MAGNET_T)} mm disc magnets set flush with this face. As it reads, left to right: {order}. '
         f'Drawn as it reads; flip to the back to place it. Left magnet north pole out, right magnet south pole out. No other via and no '
         f'track on this side inside the box drawn {num(KEEPOUT)} mm beyond it. tools/build_debug_pads_footprint.py.")',
         '\t(tags "pogo spring pin magnet programming charge pads")',
         f'\t(property "Reference" "REF**" (at 0 {num(y0 - 1.2)} 0) (layer "F.Fab") (hide yes) (effects (font (size 1 1) (thickness 0.15))))',
         f'\t(property "Value" "{NAME}" (at 0 {num(ADAPTER_H - ADAPTER_ABOVE + 1.2)} 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))',
         '\t(attr smd exclude_from_pos_files exclude_from_bom)']
    # Fabrication layer: the magnets with their poles, the dots' names, the adapter as it lies on the board.
    for (pole, side), (mx, my) in zip(MAGNETS, magnet_centres()):          # a ring just outside the hole, the pole letter beyond the box
        o.append(f'\t(fp_circle (center {num(mx)} {num(my)}) (end {num(mx + MAGNET_HOLE / 2 + 0.2)} {num(my)}) (stroke (width 0.1) (type solid)) (fill no) (layer "F.Fab"))')
        o.append(f'\t(fp_text user "{pole}" (at {num(side * (x1 + 0.8))} {num(my)} 0) (layer "F.Fab") (effects (font (size 0.9 0.9) (thickness 0.14))))')
    for (_, name, _, _, row), (px, py) in zip(PADS, pad_centres()):        # names outside the keep-out box, inside the adapter's outline
        o.append(f'\t(fp_text user "{name}" (at {num(px)} {num(row * (y1 + 0.5))} 0) (layer "F.Fab") {small})')
    o += rounded(-ADAPTER_W / 2, -ADAPTER_ABOVE, ADAPTER_W / 2, ADAPTER_H - ADAPTER_ABOVE, ADAPTER_R, 'F.Fab', 0.1)
    o.append(f'\t(fp_text user "adapter, {num(ADAPTER_W)} x {num(ADAPTER_H)} mm, seen through it" (at 0 {num(ADAPTER_H - ADAPTER_ABOVE - 1.0)} 0) (layer "F.Fab") {small})')
    # Notes for whoever opens the board.
    o.append(f'\t(fp_text user "magnets: {num(MAGNET_D)} x {num(MAGNET_T)} mm discs, flush with this face, glued; N = north pole out, S = south pole out" '
             f'(at 0 {num(ADAPTER_H - ADAPTER_ABOVE + 2.6)} 0) (layer "Cmts.User") {note})')
    o.append(f'\t(fp_text user "the cell lies over this on the parts side: nothing may stand proud there" '
             f'(at 0 {num(ADAPTER_H - ADAPTER_ABOVE + 3.6)} 0) (layer "Cmts.User") {note})')
    o.append(f'\t(fp_rect (start {num(x0)} {num(y0)}) (end {num(x1)} {num(y1)}) (stroke (width 0.1) (type dash)) (fill no) (layer "Dwgs.User"))')
    o.append(f'\t(fp_text user "contacts keep-out: no other via, no track on this side" (at 0 {num(ADAPTER_H - ADAPTER_ABOVE + 4.6)} 0) (layer "Dwgs.User") {note})')
    o.append(f'\t(fp_rect (start {num(x0)} {num(y0)}) (end {num(x1)} {num(y1)}) (stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd"))')
    # The dots: a copper disc with the mask opened inside its rim, and the plated hole that carries the net through.
    mask_margin = (PAD_GOLD - PAD_COPPER) / 2
    for (number, _, net, _, _), (px, py) in zip(PADS, pad_centres()):
        o.append(f'\t(pad "{number}" smd circle (at {num(px)} {num(py)}) (size {num(PAD_COPPER)} {num(PAD_COPPER)}) (layers "F.Cu" "F.Mask") '
                 f'(solder_mask_margin {num(mask_margin)}) (zone_connect 0))')
        o.append(f'\t(pad "{number}" thru_hole circle (at {num(px)} {num(py)}) (size {num(HOLE_LAND)} {num(HOLE_LAND)}) (drill {num(HOLE_DRILL)}) '
                 f'(layers "*.Cu" "F.Mask") (solder_mask_margin 0){" (zone_connect 2)" if net in PLANE_NETS else ""})')
    # The magnet holes: unplated, no copper, copper on every layer held back.
    for mx, my in magnet_centres():
        o.append(f'\t(pad "" np_thru_hole circle (at {num(mx)} {num(my)}) (size {num(MAGNET_HOLE)} {num(MAGNET_HOLE)}) (drill {num(MAGNET_HOLE)}) '
                 f'(layers "*.Cu" "*.Mask") (clearance {num(MAGNET_KEEPBACK)}))')
    # Rule area on this side: no track, no via; the pour and this footprint's own pads may be there.
    pts = ' '.join(f'(xy {num(x)} {num(y)})' for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))
    o += ['\t(zone', '\t\t(layer "F.Cu")', '\t\t(name "contacts")', '\t\t(hatch edge 0.5)', '\t\t(connect_pads (clearance 0))',
          '\t\t(min_thickness 0.25)',
          '\t\t(keepout (tracks not_allowed) (vias not_allowed) (pads allowed) (copperpour allowed) (footprints allowed))',
          '\t\t(placement (enabled no) (sheetname ""))',
          '\t\t(fill (thermal_gap 0.5) (thermal_bridge_width 0.5) (island_removal_mode 0))',
          f'\t\t(polygon (pts {pts}))', '\t)']
    o += ['\t(embedded_fonts no)', ')']
    return '\n'.join(o) + '\n'


def checks():
    """What the pattern has to keep; raises if a constant is changed carelessly."""
    at = {name: p for (_, name, _, _, _), p in zip(PADS, pad_centres())}
    dist = lambda a, b: math.hypot(at[a][0] - at[b][0], at[a][1] - at[b][1])
    assert len(set(at.values())) == len(PADS) == 6 and len({n for n, *_ in PADS}) == 6, 'six dots, six numbers, six places'
    assert dist('BOOT', 'GND') >= 2 * PITCH - 1e-9, 'BOOT is beside ground: a damp finger could select download mode'
    assert dist('BAT+', 'GND') == max(dist(a, 'GND') for a in at), 'the cell terminal is not the dot farthest from ground'
    assert all(misfit().get(name) == name for name in at), 'misfit() does not put each pin on its own pad when the adapter is in place'
    for columns in range(-2, 3):
        for rows in (-1, 0, 1):
            hit = misfit(columns, rows)
            if (columns or rows) and 'GND' in hit and '3V3' in hit:      # the adapter's ground and its 3.3 V both on pads
                assert hit['3V3'] == 'BAT+' and hit['GND'] != '3V3', (
                    f'{columns} columns, {rows} rows off: the adapter\'s ground lands on {hit["GND"]} and its 3.3 V on {hit["3V3"]}')
    turned = misfit(turned=True)
    assert turned['GND'] != 'GND', 'turned half a turn the pattern would still mate: the poles are then the only key'
    web = PITCH - PAD_GOLD
    assert web >= 0.9, f'only {web:.2f} mm of mask between two dots: a 1.07 mm plunger could reach both'
    assert PITCH - PAD_COPPER >= 2 * POUR_CLEARANCE + POUR_MIN_WIDTH + 0.05, 'the pour cannot pass between two dots: bare laminate would show there'
    assert PAD_COPPER > PAD_GOLD and HOLE_LAND - HOLE_DRILL >= 2 * PAD_HOLE_RING_MIN - 1e-9 and HOLE_LAND < PAD_GOLD
    gap = MAGNET_PITCH / 2 - MAGNET_HOLE / 2 - (PITCH + PAD_COPPER / 2)
    assert gap >= MAGNET_KEEPBACK + POUR_CLEARANCE + POUR_MIN_WIDTH + 0.05, f'a dot\'s copper is {gap:.2f} mm from a magnet hole: no pour between them'
    assert MAGNET_KEEPBACK >= POUR_CLEARANCE, 'the pours\' own clearance would decide the keep-back'
    assert MAGNET_HOLE - MAGNET_HOLE_TOL >= MAGNET_D + MAGNET_TOL, 'the smallest hole does not take the largest magnet'
    assert MAGNET_T + MAGNET_TOL <= BOARD_T_MIN - 0.2, 'the magnet could stand proud of a thin board, under the cell'
    assert {pole for pole, _ in MAGNETS} == {'N', 'S'}, 'the two magnets must face out with different poles'
    x0, y0, x1, y1 = box()
    assert -ADAPTER_W / 2 < x0 - 1.0 and x1 + 1.0 < ADAPTER_W / 2 and -ADAPTER_ABOVE < y0 - 1.0, 'the adapter outline does not cover the magnets with 1 mm to spare'
    text = footprint()
    assert text.count('(') == text.count(')') and text.count('np_thru_hole') == 2 and text.count(' smd circle') == 6 and text.count('thru_hole circle') == 8


def check_against_controls():
    """Each magnet under a hole of the control group, if those scripts are beside this one. Returns a line to print."""
    try:
        import build_control_cluster_preview as cluster
        import build_shutter_fit_preview as shutter
    except Exception as e:                                 # the footprint does not depend on them
        return f'control group not checked ({type(e).__name__})'
    (left, _), (right, _) = (on_board(m)[0] for m in magnet_centres())
    assert abs(left - shutter.SW_X) < 0.01 and abs(right - cluster.EXPOSURE_X) < 0.01, (left, right, shutter.SW_X, cluster.EXPOSURE_X)
    top = CENTRE_BACK[1] - ADAPTER_ABOVE
    led_bottom = shutter.LED_Y + 0.5 + 3.2 / 2            # the LED footprint's hole is 3.2 mm and sits 0.5 mm below the cluster script's centre
    assert top - led_bottom >= 1.0, f'the adapter covers the LED hole (its top edge at y {top}, the hole reaches {led_bottom})'
    return (f'magnets at back x {left:g} and {right:g}: on the shutter LED\'s axis ({shutter.SW_X:g}) and the exposure dial window\'s '
            f'({cluster.EXPOSURE_X:g}); the adapter\'s top edge is {top - led_bottom:.1f} mm below the LED hole')


def main():
    checks()
    LIBRARY.mkdir(parents=True, exist_ok=True)
    path = LIBRARY / f'{NAME}.kicad_mod'
    path.write_text(footprint())
    x0, y0, x1, y1 = box()
    k0, _, k1, _ = box(KEEPOUT)
    print(f'{path.name}: gold and holes {x1 - x0:.1f} x {y1 - y0:.1f} mm, keep-out and courtyard {k1 - k0:.1f} x {2 * box(KEEPOUT)[3]:.1f} mm')
    print(f'placed at back ({CENTRE_BACK[0]:g}, {CENTRE_BACK[1]:g}) = parts side ({BOARD_W - CENTRE_BACK[0]:g}, {CENTRE_BACK[1]:g}), flipped, not turned:')
    for (number, name, net, _, _), p in zip(PADS, pad_centres()):
        back, front = on_board(p)
        print(f'  pad {number} {name:4} {net:8} footprint ({p[0]:+.2f}, {p[1]:+.2f})  back ({back[0]:.2f}, {back[1]:.2f})  parts side ({front[0]:.2f}, {front[1]:.2f})')
    for (pole, _), p in zip(MAGNETS, magnet_centres()):
        back, front = on_board(p)
        print(f'  magnet {pole} out     footprint ({p[0]:+.2f}, {p[1]:+.2f})  back ({back[0]:.2f}, {back[1]:.2f})  parts side ({front[0]:.2f}, {front[1]:.2f})')
    print(check_against_controls())
    print('the adapter, looking at its contact face (the mirror image; x to the right, y down, mm from the middle of the pins):')
    for name, x, y in sorted(adapter_view(), key=lambda p: (p[2], p[1])):
        print(f'  {name:22} ({x + 0.0:+.2f}, {y + 0.0:+.2f})')
    print('where the adapter\'s pins land when it is off its place (pin>pad; "right" and "down" as the back is read):')
    for label, kw in (('one pitch right', dict(columns=1)), ('one pitch left', dict(columns=-1)), ('one row down', dict(rows=1)),
                      ('one row up', dict(rows=-1)), ('turned half a turn', dict(turned=True))):
        print(f'  {label:19}', '  '.join(f'{pin}>{pad}' for pin, pad in misfit(**kw).items()))


if __name__ == '__main__':
    main()
