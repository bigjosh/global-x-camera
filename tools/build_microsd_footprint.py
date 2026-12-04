"""KiCad footprint for the Molex 503398-1892 microSD socket (push-push, 1.28 mm high).

KiCad 10.0.8 ships no footprint for this part (Connector_Card has the Molex
104031-0811 and 47219-2001 only), so this one is drawn from Molex's sales
drawing SD-503398-003 (PSD 001, sheets 1 to 3, EC 635207, released
2020/04/02). molex.com refused automated download on November 30, 2026; the
copy read is the one an earlier part search fetched from a public mirror on
November 26 (7 pages, SHA-256 84cc2baa...f928; its pages 1 to 3 are the
drawing, 4 and 5 an older issue of sheets 2 and 3, 6 and 7 the tape drawing).
It is stored as datasheets/connectors/Molex_503398-1892_drawing_SD-503398-003.pdf (see its .source.json and
hardware/beta/p4/circuit/sd.json).

Where each figure comes from.

- Sheet 2, "RECOMMENDED PCB PATTERN LAYOUT" (general tolerance +/-0.05). The
  pattern is 13.66 wide and 13.83 long. Every figure below was read from the
  dimension text and then checked against the drawing's own line work, which
  is vector and drawn at 10:1 (all agree within 0.01 mm):
  - eight terminal lands 0.7 x 1.1 on a 1.1 pitch, the first centre 4.45 from
    the left of the pattern and the last 7.7 further; they start 0.35 below
    the top of the pattern;
  - shell lands: top left 1.14 x 1.83, top right 0.86 x 2.8, bottom left and
    bottom right 0.7 x 3.33, each in its corner of the pattern;
  - "DETECT LEVER MOUNT AREA (Vss : GROUND)", flag 7: 0.9 wide, centre 2.66
    from the left, 0.93 long, on the bottom of the pattern;
  - "DETECT SWITCH MOUNT AREA": 1.05 wide, starting 6.4 from the left, 0.78
    long, on the bottom of the pattern;
  - the hatched "PATTERN PROHIBITION AREA", flag 3, in four pieces (the corner
    figures 2.8, 3.66, 7.8, 3.01, 10.4, 7.4, 11.65, 5.1, 2.4, 0.7, 1.595,
    2.145, 2.15, 13.25, 4.16, 0.55, 13.45 are all on the sheet).
- Sheet 1, notes and views:
  - note 4: detect switch CLOSED with a card in, OPEN with no card;
  - note 7: the detect lever land is the recommended ground land. So the
    switch land reads low with a card in when it is pulled up;
  - pin list: 1 DAT2, 2 CD/DAT3, 3 CMD, 4 VDD, 5 CLK, 6 VSS, 7 DAT0, 8 DAT1.
    The leaders go to the bottom view, where pin 1 is the terminal farthest
    from the near side wall. The bottom view is the top view mirrored left to
    right (the terminal row is 4.45 from one side and 1.51 from the other, and
    the two views show it on opposite sides), so in the top view and in the
    land pattern pin 1 is the LEFT terminal, the one 4.45 from the left, on
    the same side as the cam slider. Cross-check: Molex's drawing of its other
    microSD socket, SD-104031-001 sheet 1, shows the card's contact face with
    T1 on the notch side; the cam slider works in that notch;
  - body 13.1 (+0.4/-0.2) wide and 14.05 +/-0.3 long, 1.28 high. Sheet 2
    draws the body dashed over the pattern: its sides are (0.28) inside the
    pattern's sides and its front, the card-entry end, is (0.5) beyond the
    top of the pattern. The terminal tails are at the card-entry end;
  - the card is 11 wide with its centre 5.72 from the body's right side; its
    end stands (2.8) beyond the body front when locked, (1.9) when pushed in
    and (6.2) when ejected;
  - flag 9: a card put in upside down sticks out of the right side wall by
    0.5 or more over a 2.6 length starting 3.85 behind the body front. No
    part may stand there.

The footprint is drawn as KiCad wants it, looking at the parts side, x right,
y down, which is the drawing's own view of the pattern: card entry at the top
(-y), cam slider on the left. The origin is the centre of the 13.66 x 13.83
pattern. Pads 1 to 8 are the card contacts, 9 is the detect switch, 10 the
detect lever (ground), SH the four shell lands.

The prohibition area is carried as four rule areas on F.Cu that forbid tracks,
vias and copper fill. The drawing does not say what the area is for; it is
taken to mean no copper on the socket's side of the board, because the shell
floor, the detect parts and the cam slider sit on the board there. Pads are
not forbidden in the rule, only because three of the socket's own lands touch
the area's edge.

Draft: not yet checked against a part.

Run:  python3 tools/build_microsd_footprint.py
"""
from pathlib import Path

LIBRARY = Path(__file__).resolve().parents[1] / 'hardware/beta/GXB.pretty'
NAME = 'MOLEX_503398-1892_microSD'

# Sheet 2, millimetres, in the drawing's frame: origin at the top-left corner of the pattern, x right, y down.
PATTERN_W, PATTERN_L = 13.66, 13.83
TERMINAL_W, TERMINAL_L, TERMINAL_TOP = 0.7, 1.1, 0.35
TERMINAL_FIRST, TERMINAL_PITCH, TERMINAL_SPAN = 4.45, 1.1, 7.7
SIGNALS = ('DAT2', 'CD/DAT3', 'CMD', 'VDD', 'CLK', 'VSS', 'DAT0', 'DAT1')     # sheet 1, pins 1 to 8, left to right
SHELL_TL, SHELL_TR, SHELL_B = (1.14, 1.83), (0.86, 2.8), (0.7, 3.33)       # width, length
LEVER_W, LEVER_CENTRE, LEVER_L = 0.9, 2.66, 0.93                            # detect lever, ground
SWITCH_W, SWITCH_LEFT, SWITCH_L = 1.05, 6.4, 0.78                           # detect switch
# Pattern prohibition area, flag 3: corners in the drawing's frame.
PROHIBITED = [
    ('under the shell', [(3.66, 2.8), (PATTERN_W, 2.8), (PATTERN_W, PATTERN_L - 3.33), (PATTERN_W - 0.7, PATTERN_L - 3.33),
                         (PATTERN_W - 0.7, PATTERN_L - 0.78), (6.4, PATTERN_L - 0.78), (6.4, PATTERN_L), (5.1, PATTERN_L),
                         (5.1, 11.65), (7.4, 11.65), (7.4, 10.4), (3.01, 10.4), (3.01, 7.8), (3.66, 7.8)]),
    ('left wall', [(0.0, 7.8 - 2.4), (0.7, 7.8 - 2.4), (0.7, 7.8), (0.0, 7.8)]),
    ('cam slider', [(1.595, 13.25 - 2.15), (2.145, 13.25 - 2.15), (2.145, 13.25), (1.595, 13.25)]),
    ('beside the detect lever', [(4.16 - 0.55, PATTERN_L - 0.93), (4.16, PATTERN_L - 0.93), (4.16, 13.45), (4.16 - 0.55, 13.45)]),
]

# Sheet 1, millimetres.
BODY_W, BODY_L, BODY_H = 13.1, 14.05, 1.28
BODY_INSET, BODY_FRONT = 0.28, 0.5            # body side inside the pattern side; body front beyond the pattern top
CARD_W, CARD_CENTRE_FROM_RIGHT = 11.0, 5.72
CARD_LOCKED, CARD_PUSHED, CARD_EJECTED = 2.8, 1.9, 6.2      # card end beyond the body front
REVERSED_START, REVERSED_L, REVERSED_OUT = 3.85, 2.6, 0.5   # flag 9: where an upside-down card sticks out of the right wall

COURTYARD = 0.25
OX, OY = PATTERN_W / 2, PATTERN_L / 2         # footprint origin in the drawing's frame


def fx(x): return round(x - OX, 4)
def fy(y): return round(y - OY, 4)


def pads():
    """(name, function, x, y, width, length) with x, y the land's centre in the drawing's frame."""
    out = [(str(i + 1), SIGNALS[i], TERMINAL_FIRST + i * TERMINAL_PITCH, TERMINAL_TOP + TERMINAL_L / 2, TERMINAL_W, TERMINAL_L)
           for i in range(8)]
    out.append(('9', 'detect switch', SWITCH_LEFT + SWITCH_W / 2, PATTERN_L - SWITCH_L / 2, SWITCH_W, SWITCH_L))
    out.append(('10', 'detect lever, ground', LEVER_CENTRE, PATTERN_L - LEVER_L / 2, LEVER_W, LEVER_L))
    out.append(('SH', 'shell', SHELL_TL[0] / 2, SHELL_TL[1] / 2, *SHELL_TL))
    out.append(('SH', 'shell', PATTERN_W - SHELL_TR[0] / 2, SHELL_TR[1] / 2, *SHELL_TR))
    out.append(('SH', 'shell', SHELL_B[0] / 2, PATTERN_L - SHELL_B[1] / 2, *SHELL_B))
    out.append(('SH', 'shell', PATTERN_W - SHELL_B[0] / 2, PATTERN_L - SHELL_B[1] / 2, *SHELL_B))
    return out


def body():
    """Body rectangle in the drawing's frame: left, top, right, bottom."""
    return BODY_INSET, -BODY_FRONT, BODY_INSET + BODY_W, -BODY_FRONT + BODY_L


def card(beyond):
    """Card outline (left, top, right) in the drawing's frame with its end this far beyond the body front."""
    centre = body()[2] - CARD_CENTRE_FROM_RIGHT
    return centre - CARD_W / 2, -BODY_FRONT - beyond, centre + CARD_W / 2


def zone(name, corners):
    pts = ' '.join(f'(xy {fx(x)} {fy(y)})' for x, y in corners)
    return (f'\t(zone (layer "F.Cu") (name "{name}") (hatch edge 0.3) (connect_pads (clearance 0)) (min_thickness 0.25)\n'
            '\t\t(keepout (tracks not_allowed) (vias not_allowed) (pads allowed) (copperpour not_allowed) (footprints allowed))\n'
            '\t\t(placement (enabled no) (sheetname ""))\n'
            '\t\t(fill (thermal_gap 0.5) (thermal_bridge_width 0.5) (island_removal_mode 0))\n'
            f'\t\t(polygon (pts {pts}))\n'
            '\t)')


def footprint():
    stroke = '(stroke (width {w}) (type solid))'
    font = '(effects (font (size {s} {s}) (thickness {t})))'
    left, top, right, bottom = body()
    o = [f'(footprint "{NAME}"',
         '\t(version 20260206)',
         '\t(generator "global-x-camera-tools")',
         '\t(layer "F.Cu")',
         '\t(descr "Molex 503398-1892 microSD socket, push-push, 1.28 mm high, from sales drawing SD-503398-003 sheet 2 '
         '(recommended PCB pattern). Card entry is at the top (-y) and the terminal tails are at that end; origin at the centre '
         f'of the {PATTERN_W} x {PATTERN_L} mm pattern. Pads 1 DAT2, 2 CD/DAT3, 3 CMD, 4 VDD, 5 CLK, 6 VSS, 7 DAT0, 8 DAT1, '
         'with 1 on the left; 9 detect switch, closed to pad 10 with a card in; 10 detect lever, to ground; SH shell. '
         f'The card end stands {CARD_LOCKED} mm beyond the body front when locked and {CARD_EJECTED} mm when ejected. '
         'The four rule areas are the drawing\'s pattern prohibition area. Draft: not yet checked against a part.")',
         '\t(tags "microSD card socket push-push Molex 503398")',
         f'\t(property "Reference" "REF**" (at 0 {round(fy(PATTERN_L) + 1.2, 3)} 0) (layer "F.SilkS") {font.format(s=1, t=0.15)})',
         f'\t(property "Value" "{NAME}" (at 0 {round(fy(PATTERN_L) + 2.7, 3)} 0) (layer "F.Fab") {font.format(s=1, t=0.15)})',
         '\t(attr smd)']
    # Fabrication layer: the body, the card at its locked position, a mark at pin 1.
    o.append(f'\t(fp_rect (start {fx(left)} {fy(top)}) (end {fx(right)} {fy(bottom)}) {stroke.format(w=0.1)} (fill no) (layer "F.Fab"))')
    cl, ct, cr = card(CARD_LOCKED)
    pts = ' '.join(f'(xy {fx(x)} {fy(y)})' for x, y in ((cl, top), (cl, ct), (cr, ct), (cr, top)))
    o.append(f'\t(fp_poly (pts {pts}) {stroke.format(w=0.1)} (fill no) (layer "F.Fab"))')
    p1 = TERMINAL_FIRST
    pts = ' '.join(f'(xy {fx(x)} {fy(y)})' for x, y in ((p1 - 0.5, 2.0), (p1, 2.7), (p1 + 0.5, 2.0)))
    o.append(f'\t(fp_poly (pts {pts}) {stroke.format(w=0.1)} (fill no) (layer "F.Fab"))')
    o.append(f'\t(fp_text user "${{REFERENCE}}" (at {fx((left + right) / 2)} {fy(6.5)} 0) (layer "F.Fab") {font.format(s=1, t=0.15)})')
    o.append(f'\t(fp_text user "card, locked" (at {fx((cl + cr) / 2)} {round(fy(ct) + 0.8, 3)} 0) (layer "F.Fab") {font.format(s=0.6, t=0.09)})')
    # Drawing layer: the card ejected, the prohibition area, the place a reversed card sticks out.
    el, et, er = card(CARD_EJECTED)
    pts = ' '.join(f'(xy {fx(x)} {fy(y)})' for x, y in ((el, ct), (el, et), (er, et), (er, ct)))
    o.append(f'\t(fp_poly (pts {pts}) {stroke.format(w=0.1)} (fill no) (layer "Dwgs.User"))')
    o.append(f'\t(fp_text user "card, ejected" (at {fx((el + er) / 2)} {round(fy(et) + 0.8, 3)} 0) '
             f'(layer "Dwgs.User") {font.format(s=0.6, t=0.09)})')
    for _, corners in PROHIBITED:
        pts = ' '.join(f'(xy {fx(x)} {fy(y)})' for x, y in corners)
        o.append(f'\t(fp_poly (pts {pts}) {stroke.format(w=0.05)} (fill no) (layer "Dwgs.User"))')
    o.append(f'\t(fp_text user "no copper on this side" (at {fx(8.6)} {fy(8.6)} 0) (layer "Dwgs.User") {font.format(s=0.5, t=0.08)})')
    rx0, ry0 = right, top + REVERSED_START
    o.append(f'\t(fp_rect (start {fx(rx0)} {fy(ry0)}) (end {fx(rx0 + REVERSED_OUT)} {fy(ry0 + REVERSED_L)}) {stroke.format(w=0.05)} (fill no) (layer "Dwgs.User"))')
    # Silk: one line along each side wall, between the shell lands.
    gap = 0.4
    o.append(f'\t(fp_line (start {fx(left - 0.12)} {fy(SHELL_TL[1] + gap)}) (end {fx(left - 0.12)} {fy(PATTERN_L - SHELL_B[1] - gap)}) {stroke.format(w=0.12)} (layer "F.SilkS"))')
    o.append(f'\t(fp_line (start {fx(right + 0.12)} {fy(SHELL_TR[1] + gap)}) (end {fx(right + 0.12)} {fy(PATTERN_L - SHELL_B[1] - gap)}) {stroke.format(w=0.12)} (layer "F.SilkS"))')
    # Courtyard: body and lands, with the bulge where a reversed card sticks out.
    c = COURTYARD
    x0, x1 = min(0.0, left) - c, max(PATTERN_W, right) + c
    y0, y1 = min(0.0, top) - c, max(PATTERN_L, bottom) + c
    bx = right + REVERSED_OUT + c
    outline = [(x0, y0), (x1, y0), (x1, ry0 - c), (bx, ry0 - c), (bx, ry0 + REVERSED_L + c), (x1, ry0 + REVERSED_L + c), (x1, y1), (x0, y1)]
    pts = ' '.join(f'(xy {fx(x)} {fy(y)})' for x, y in outline)
    o.append(f'\t(fp_poly (pts {pts}) {stroke.format(w=0.05)} (fill no) (layer "F.CrtYd"))')
    # Lands.
    for name, _, x, y, w, l in pads():
        o.append(f'\t(pad "{name}" smd rect (at {fx(x)} {fy(y)}) (size {round(w, 3)} {round(l, 3)}) (layers "F.Cu" "F.Mask" "F.Paste"))')
    # Pattern prohibition area.
    for name, corners in PROHIBITED:
        o.append(zone(f'503398 pattern prohibition area: {name}', corners))
    o.append('\t(embedded_fonts no)')
    o.append(')')
    return '\n'.join(o) + '\n'


def inside(point, corners):
    """True if the point is strictly inside the polygon."""
    x, y = point
    hit = False
    for (x1, y1), (x2, y2) in zip(corners, corners[1:] + corners[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def checks():
    """What the land pattern has to keep; raises if a constant is changed carelessly."""
    p = pads()
    terminals = p[:8]
    assert [t[0] for t in terminals] == [str(i) for i in range(1, 9)]
    assert abs(terminals[-1][2] - terminals[0][2] - TERMINAL_SPAN) < 1e-6, 'eight terminals do not span 7.7 mm'
    assert terminals[0][1] == 'DAT2' and terminals[3][1] == 'VDD' and terminals[5][1] == 'VSS' and terminals[7][1] == 'DAT1'
    assert abs(TERMINAL_PITCH - TERMINAL_W - 0.4) < 1e-6, 'gap between terminal lands is not 0.4 mm'
    for name, _, x, y, w, l in p:                        # every land inside the pattern
        assert -1e-6 <= x - w / 2 and x + w / 2 <= PATTERN_W + 1e-6 and -1e-6 <= y - l / 2 and y + l / 2 <= PATTERN_L + 1e-6, name
    for i, a in enumerate(p):                            # no two lands closer than 0.3 mm
        for b in p[i + 1:]:
            dx = abs(a[2] - b[2]) - (a[4] + b[4]) / 2
            dy = abs(a[3] - b[3]) - (a[5] + b[5]) / 2
            assert max(dx, dy) >= 0.3 - 1e-6, (a[0], b[0], dx, dy)
    for name, _, x, y, w, l in p:                        # no land inside the prohibition area
        for _, corners in PROHIBITED:
            for px, py in ((x, y), (x - w / 2 + 0.01, y - l / 2 + 0.01), (x + w / 2 - 0.01, y + l / 2 - 0.01),
                           (x - w / 2 + 0.01, y + l / 2 - 0.01), (x + w / 2 - 0.01, y - l / 2 + 0.01)):
                assert not inside((px, py), corners), f'land {name} is inside the prohibition area'
    left, top, right, bottom = body()
    assert abs(PATTERN_W - right - BODY_INSET) < 1e-6, 'body is not centred in the pattern width'
    assert abs(PATTERN_L - bottom - 0.28) < 1e-6, 'lands should end 0.28 mm beyond the back of the body'
    cl, _, cr = card(CARD_LOCKED)
    assert left < cl and cr < right, 'card is not inside the body width'
    assert abs((left + right) / 2 - (cl + cr) / 2 + 0.83) < 1e-6, 'card centre should be 0.83 mm right of the body centre (sheet 1)'
    # With these figures the middle of the terminal row is 0.64 mm right of the card's centre line. The card's own
    # contact positions were not read from a card drawing; this only catches a changed constant.
    assert abs((terminals[0][2] + terminals[-1][2]) / 2 - (cl + cr) / 2 - 0.64) < 1e-6
    text = footprint()
    assert 'thru_hole' not in text and text.count('(') == text.count(')')
    assert text.count('(pad ') == 14 and text.count('(zone ') == 4


def main():
    checks()
    LIBRARY.mkdir(parents=True, exist_ok=True)
    (LIBRARY / f'{NAME}.kicad_mod').write_text(footprint())
    for name, function, x, y, w, l in pads():
        print(f'{name:2} {function:22} drawing ({x:6.3f}, {y:6.3f})  KiCad ({fx(x):7.3f}, {fy(y):7.3f})  {w:.2f} x {l:.2f}')
    left, top, right, bottom = body()
    print(f'body x {fx(left):.2f} to {fx(right):.2f}, y {fy(top):.3f} (front, card entry) to {fy(bottom):.3f}; {BODY_H} mm high')
    cl, ct, cr = card(CARD_LOCKED)
    print(f'card x {fx(cl):.2f} to {fx(cr):.2f}; its end is at y {fy(ct):.3f} locked, {fy(card(CARD_PUSHED)[1]):.3f} pushed in, '
          f'{fy(card(CARD_EJECTED)[1]):.3f} ejected')
    print(f'for a locked card flush with the board edge the origin is {-fy(ct):.3f} mm inside that edge, with -y toward it')


if __name__ == '__main__':
    main()
