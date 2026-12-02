"""Draft placement of the ESP32-P4 board, drawn from both faces.

The back is the user's side (bare board); every part is on the front. Positions
are kept in the back view, the view the user describes the camera in: origin
at the top-left corner, x to the right, y down. The front view is the same
data mirrored left to right.

The control group is locked (docs/custom-pcb/control-cluster.json). The
processor is the Waveshare ESP32-P4-Module, a 25 mm square whose castellated
pads reach 26.5 mm. Its pad positions come from the land pattern as read in
the hardware study (docs/custom-pcb/p4-hardware-questions.md): pad 1 at the
top of the left edge seen from the module's top, numbered counter-clockwise,
22 pads a side at 1 mm pitch, the corner pads 2 mm from each corner.

Everything apart from the control group is a proposal to mark up. The script
checks that no two parts overlap and prints the tight clearances.

Run:  python tools/build_p4_placement_preview.py
"""
from pathlib import Path

import build_control_cluster_preview as cluster
import build_dial_footprint as dial
import build_contacts_footprint as contacts
import build_logo_footprint as logo
import build_shutter_fit_preview as shutter

OUT = Path(__file__).resolve().parents[1] / 'docs/custom-pcb/p4-placement-draft.svg'
W, H, R = cluster.BOARD_W, cluster.BOARD_H, cluster.CORNER_R
MID_Y = H / 2
RIGHT_KEEPOUT = W - (cluster.EXPOSURE_X + cluster.KNOB_R)      # housing radius; stops at the exposure dial's rim

# Camera module (ST data brief): 6.5 mm square head, 7.45 mm from optical centre to connector centre.
HEAD, CONNECTOR_OFFSET, CUTOUT_CLEAR = 6.5, 7.45, 0.3
CONNECTOR = (7.6, 2.0)                    # Hirose BM28 30-position receptacle, long side across the flex
# The flex leaves the head at the board's back face and has to climb the board's 1.6 mm plus the connector's
# 0.6 mm to reach the receptacle on the parts side, so it cannot lie flat. The opening is a slot: taller than the
# head, open toward the connector for the flex to come up through, with room the other way to slide the head and
# take up the slack before it is fixed (user, November 29). The receptacle sits nearer the lens than the flat 7.45.
FLEX_RISE = 1.6 + 0.6
CONNECTOR_ON_BOARD = 6.45                 # receptacle centre from the lens centre, with the head mid-slot (estimate)
# The slot's connector-side edge stands 0.9 mm from the head, not the first 1.4 mm: the connector's lens-side row
# carries the clock pair and a data pair out through the strip between its pads and this edge, and four tracks need
# that half millimetre (tools/route_p4_camera.py; the hard limit is 0.92). The half millimetre is given back on the
# far side, so the head has the same total travel to take up slack.
SLOT_TOWARD_CONNECTOR, SLOT_AWAY = 0.9, 1.8   # slot beyond the head's edges; 1.25 mm of board is left to the receptacle
LENS_SHIFT = -3.0                         # lens moved this far from one third of the width, toward the card slot
LENS = (W / 3 + LENS_SHIFT, MID_Y)

# Waveshare ESP32-P4-Module.
MOD_BODY, MOD_PADS, MOD_PITCH, MOD_CORNER = 25.0, 26.5, 1.0, 2.0
MOD_CENTRE = (44.65, 29.45)               # back view
PADS = {'RF': (2,), 'CSI': (41, 42, 43, 44, 45, 46), 'camera control': (73, 74, 75, 76), 'SD': (23, 24, 25, 26, 27, 28),
        'dials and cell sense': (29, 30, 31), 'HOLD and LEDs': (55, 56, 57, 58), 'UART and boot': (62, 64, 65),
        '3.3 V and enable': (84, 85, 86, 87)}

# Cell: Grepow pack, upright, against the housing-radius keep-out. The pack's 36.5 mm length includes its
# protection board, which is welded to the tabs across one end (pack drawing, specification p.9) and cannot be
# moved. Folded as delivered that end is 3.8 mm thick; laid flat it may add length, so room is left below it.
CELL_W, CELL_H = 24.1, 36.5
CELL_X, CELL_Y = W - RIGHT_KEEPOUT - CELL_W, 15.5
PCM_END = 3.0                             # depth of the protection-board end of the pack, as drawn (pack minus cell)
UNFOLD_ALLOWANCE = H - 0.3 - (CELL_Y + CELL_H)      # spare length below the pack for the board laid flat

SD = (0.0, MID_Y - 14.05 / 2, 13.1, 14.05)       # Molex 503398-1892, centred on the left edge
ANT_PRINTED, ANT_CHIP = (15.2, 5.7), (8.0, 4.0)  # keep-out of a small printed antenna; of a chip antenna

# Proposed blocks: name, x, y, w, h (back view), style, label.
PARTS = [
    ('sd', *SD, 'conn', 'microSD'),
    ('cell', CELL_X, CELL_Y, CELL_W, CELL_H, 'cell', 'LiPo 210 mAh'),
    ('camconn', LENS[0] - CONNECTOR[0] / 2, LENS[1] - CONNECTOR_ON_BOARD - CONNECTOR[1] / 2, *CONNECTOR, 'conn', ''),
    ('buckboost', 14.0, 3.0, 8.0, 6.0, 'pwr', '3.3 V'),
    ('ldo28', 3.0, 11.0, 3.6, 3.4, 'pwr', ''),
    ('ldo18', 7.4, 11.0, 3.6, 3.4, 'pwr', ''),
    ('ldo12', 11.8, 11.0, 3.6, 3.4, 'pwr', ''),
    ('osc', 16.6, 11.6, 2.5, 2.0, 'ic', ''),
    ('latch', 33.0, 3.0, 6.0, 5.0, 'pwr', 'latch'),
    ('sdsw', 3.0, 36.6, 3.0, 2.6, 'pwr', ''),
    ('rtc', 3.0, 40.7, 3.2, 1.5, 'ic', ''),
    ('imu', 8.0, 40.4, 2.0, 2.0, 'ic', ''),
    ('bat+', 44.0, 43.6, 3.0, 3.6, 'pad', '+'),
    ('bat-', 48.0, 43.6, 3.0, 3.6, 'pad', '−'),
]
# Logo on the back: the owner's lettering opened in the mask over the ground pour (user, November 30: gold letters
# on black, lower left). No block is drawn behind it and no via comes up inside its box. It needs copper under it,
# so it stays off the antenna patch, and it stops short of the room the antenna's open tip wants.
# The contact row (user, December 2: candidate B) is behind the lower end of the cell, on the logo's centre line:
# six gold contacts between two magnets, the left magnet under the LED window and the right under the dial window.
LOGO_CENTRE = (23.03, 46.6)                # centre of the lettering
CONTACTS_CENTRE = contacts.CENTRE_BACK     # midpoint between the two magnets

ANT_X = MOD_CENTRE[0] + MOD_PADS / 2 - ANT_PRINTED[0]      # under the module's RF corner, on the bottom edge
ANTENNA = (ANT_X, H - ANT_PRINTED[1] - 0.3, *ANT_PRINTED)

STYLE = {
    'ic': ('#22262b', '#0d0f11', '#e6e6e6'), 'conn': ('#c9c2a8', '#6f6a55', '#2a2a2a'),
    'cell': ('#b9bec6', '#6d727a', '#22262b'), 'pcm': ('#3d7f4f', '#1f4a2b', '#ffffff'),
    'pwr': ('#33383f', '#0d0f11', '#e6e6e6'), 'pad': ('#d9a441', '#7a5a14', '#2a2a2a'),
    'pads': ('#2f6b4f', '#d9a441', '#f3deb0'),
}
GROUP_COLOUR = {'RF': '#ff7a59', 'CSI': '#6fb7ff', 'camera control': '#b08cff', 'SD': '#f2c14e',
                'dials and cell sense': '#7ad67a', 'HOLD and LEDs': '#ff9ecf', 'UART and boot': '#ffffff',
                '3.3 V and enable': '#ff4d4d'}
SCALE, PAD = 9.0, 7.0


def n(v):
    return f'{v:.2f}'.rstrip('0').rstrip('.')


def pad_local(k):
    """Pad centre in the module's own top view: origin at its centre, x right, y down."""
    half, first = MOD_BODY / 2, MOD_BODY / 2 - MOD_CORNER
    if k <= 22:
        return -half, -first + (k - 1) * MOD_PITCH
    if k <= 44:
        return -first + (k - 23) * MOD_PITCH, half
    if k <= 66:
        return half, first - (k - 45) * MOD_PITCH
    return first - (k - 67) * MOD_PITCH, -half


def pad_back(k):
    """Pad centre in the board's back view. The module is turned a quarter turn counter-clockwise as seen
    from the parts side, so its CSI corner faces the camera connector; the back view mirrors x."""
    u, v = pad_local(k)
    xf, yf = v, -u                                   # quarter turn counter-clockwise, parts-side view
    return MOD_CENTRE[0] - xf, MOD_CENTRE[1] + yf    # mirror x for the back view


def slot():
    """The opening for the camera head and its flex, as (x, y, w, h) in the back view."""
    c = HEAD / 2 + CUTOUT_CLEAR
    top = LENS[1] - HEAD / 2 - SLOT_TOWARD_CONNECTOR
    return LENS[0] - c, top, 2 * c, LENS[1] + HEAD / 2 + SLOT_AWAY - top


def logo_box(margin=0.0):
    """The logo's box in the back view, grown by `margin`, as (x, y, w, h)."""
    x0, y0, x1, y1 = logo.box(margin)
    return LOGO_CENTRE[0] + x0, LOGO_CENTRE[1] + y0, x1 - x0, y1 - y0


def logo_pads():
    """Centres of the logo's contact pads in the back view, with their functions."""
    return [(LOGO_CENTRE[0] + x, LOGO_CENTRE[1] + y, function) for (x, y), (_, _, function) in zip(logo.pad_centres(), logo.PADS)]


def contacts_box(margin=0.0):
    """The contact row's gold and holes in the back view, grown by `margin`, as (x, y, w, h)."""
    x0, y0, x1, y1 = contacts.box(margin)
    return CONTACTS_CENTRE[0] + x0, CONTACTS_CENTRE[1] + y0, x1 - x0, y1 - y0


def solid_rects():
    """Everything that occupies the parts side, as (name, x, y, w, h) in the back view."""
    out = [(p[0], p[1], p[2], p[3], p[4]) for p in PARTS]
    out.append(('module', MOD_CENTRE[0] - MOD_PADS / 2, MOD_CENTRE[1] - MOD_PADS / 2, MOD_PADS, MOD_PADS))
    out.append(('camera slot', *slot()))
    out.append(('antenna keep-out', *ANTENNA))
    out.append(('room for the unfolded protection board', CELL_X, CELL_Y + CELL_H, CELL_W, UNFOLD_ALLOWANCE))
    # Control group: dial bodies and pads, switch and its pads, the LED and FET row.
    for name, cx in (('ASA dial', cluster.ASA_X), ('exposure dial', cluster.EXPOSURE_X)):
        out.append((name, cx - dial.TAB_PAD_X[1], 0.0, 2 * dial.TAB_PAD_X[1], cluster.DIAL_Y - dial.PIN_PAD_Y[1]))
    f = shutter.fets()
    out.append(('switch, LED and FETs', f[0][0], 0.0, f[-1][0] + f[-1][2] - f[0][0], max(shutter.PAD_Y[1], f[0][1] + f[0][3])))
    return out


def checks():
    """No overlaps, everything on the board and out of the housing-radius keep-out; returns the tight gaps."""
    rects = solid_rects()
    tight = []
    for name, x, y, w, h in rects:
        assert x >= -1e-6 and y >= -1e-6 and x + w <= W + 1e-6 and y + h <= H + 1e-6, f'{name} is off the board'
        if name != 'exposure dial':
            assert x + w <= W - RIGHT_KEEPOUT + 1e-6, f'{name} is in the housing-radius keep-out'
    locked = {'ASA dial', 'exposure dial', 'switch, LED and FETs'}      # the control group is checked by its own scripts
    for i, (na, ax, ay, aw, ah) in enumerate(rects):
        for nb, bx, by, bw, bh in rects[i + 1:]:
            if na in locked and nb in locked:
                continue
            dx = max(bx - (ax + aw), ax - (bx + bw))
            dy = max(by - (ay + ah), ay - (by + bh))
            assert dx > -1e-6 or dy > -1e-6, f'{na} overlaps {nb} by {-max(dx, dy):.2f} mm'
            gap = max(dx, dy) if min(dx, dy) < 0 else (dx * dx + dy * dy) ** 0.5
            if gap < 1.5:
                tight.append((gap, na, nb))
    # The contact row lies wholly behind the cell, where nothing else stands, and clear of the antenna patch.
    cx, cy, cw, ch = contacts_box(contacts.KEEPOUT)
    assert CELL_X <= cx and cx + cw <= CELL_X + CELL_W and CELL_Y <= cy and cy + ch <= CELL_Y + CELL_H + UNFOLD_ALLOWANCE, 'the contact row is not wholly behind the cell'
    assert abs(CONTACTS_CENTRE[0] - contacts.MAGNET_X - shutter.SW_X) < 0.01 and abs(CONTACTS_CENTRE[0] + contacts.MAGNET_X - cluster.EXPOSURE_X) < 0.01, 'the magnets are not under the LED and dial windows'
    assert abs(CONTACTS_CENTRE[1] - LOGO_CENTRE[1]) < 0.01, 'the contact row is not on the logo\'s centre line'
    # The logo's keep-out lies on copper: clear of the openings and the antenna patch, and behind no part's pads.
    kx, ky, kw, kh = logo_box(logo.KEEPOUT)
    assert kx >= 1.0 and ky >= 1.0 and kx + kw <= W - RIGHT_KEEPOUT and ky + kh <= H - 1.0, 'the logo keep-out is off the copper'
    for name, x, y, w, h in rects:
        dx, dy = max(x - (kx + kw), kx - (x + w)), max(y - (ky + kh), ky - (y + h))
        assert dx > -1e-6 or dy > -1e-6, f'the logo keep-out lies behind {name}'
        gap = max(dx, dy) if min(dx, dy) < 0 else (dx * dx + dy * dy) ** 0.5
        if gap < 1.5:
            tight.append((gap, 'logo keep-out', name))
    return sorted(tight)


def view(front, ox, oy, title):
    """One face of the board at offset (ox, oy). front=True mirrors x."""
    def X(x, w=0.0):
        return ox + (W - x - w if front else x)
    o = []
    add = o.append

    def text(x, y, s, size=1.4, fill='#222', anchor='middle', weight='normal'):
        add(f'<text x="{n(ox + (W - x if front else x))}" y="{n(oy + y)}" font-size="{size}" text-anchor="{anchor}" fill="{fill}" font-weight="{weight}">{s}</text>')

    def rect(x, y, w, h, style, extra=''):
        add(f'<rect x="{n(X(x, w))}" y="{n(oy + y)}" width="{n(w)}" height="{n(h)}" {style} {extra}/>')

    add(f'<text x="{n(ox + W / 2)}" y="{n(oy - 3.4)}" font-size="2.2" text-anchor="middle" font-weight="bold" fill="#222">{title}</text>')
    for cx in (cluster.ASA_X, cluster.EXPOSURE_X):
        add(f'<circle cx="{n(X(cx))}" cy="{n(oy + cluster.DIAL_Y)}" r="{cluster.KNOB_R}" fill="#1c1c1c"/>')
    add(f'<rect x="{n(ox)}" y="{n(oy)}" width="{n(W)}" height="{n(H)}" rx="{n(R)}" fill="#2f6b4f" stroke="#17382a" stroke-width="0.2"/>')
    hatch = 'fill="#f2c14e" fill-opacity="0.28" stroke="#f2c14e" stroke-width="0.12" stroke-dasharray="0.7 0.5"'
    rect(W - RIGHT_KEEPOUT, 0, RIGHT_KEEPOUT, H, hatch)
    axis = 'stroke="#9fd0b6" stroke-width="0.08" stroke-dasharray="1.2 0.8" opacity="0.7"'
    add(f'<path d="M{n(ox + 1)} {n(oy + MID_Y)} H{n(ox + W - 1)}" {axis}/>')
    ghost = 'fill="none" stroke="#bfe3d0" stroke-width="0.12" stroke-dasharray="0.6 0.4"'

    # Control group, as locked.
    for cx in (cluster.ASA_X, cluster.EXPOSURE_X):
        if front:
            add(f'<circle cx="{n(X(cx))}" cy="{n(oy + cluster.DIAL_Y)}" r="{cluster.KNOB_R}" fill="#1c1c1c" stroke="#555" stroke-width="0.1"/>')
            rect(cx - dial.BODY_HALF_W, cluster.DIAL_Y - dial.BODY_TOP, 2 * dial.BODY_HALF_W, dial.BODY_TOP - dial.BODY_BOTTOM,
                 'fill="#c9cdd3" stroke="#555" stroke-width="0.1"')
        else:
            add(f'<circle cx="{n(X(cx))}" cy="{n(oy + cluster.DIAL_Y)}" r="{cluster.KNOB_R}" {ghost}/>')
        for _, px, py, pw, ph in dial.pads():
            rect(cx + px - pw / 2, cluster.DIAL_Y - py - ph / 2, pw, ph, 'fill="#d9a441"' if front else ghost)
        add(f'<circle cx="{n(X(cx))}" cy="{n(oy + cluster.DIAL_Y + cluster.WINDOW_R)}" r="{n(cluster.WINDOW_D / 2)}" fill="#e3cb9b" stroke="#0f2a1e" stroke-width="0.15"/>')
    shutter.switch_svg(add, front, lambda x: X(x), oy, ghost=not front)
    add(f'<circle cx="{n(X(shutter.SW_X))}" cy="{n(oy + shutter.LED_Y)}" r="{n(cluster.LED_HOLE_D / 2)}" fill="#fff6c9" stroke="#0f2a1e" stroke-width="0.15"/>')
    for fx, fy, fw, fh in shutter.fets():
        rect(fx, fy, fw, fh, 'fill="#22262b" stroke="#0d0f11" stroke-width="0.08"' if front else ghost)

    # Antenna keep-out: no copper on any layer, so it shows on both faces.
    ax, ay, aw, ah = ANTENNA
    rect(ax, ay, aw, ah, 'fill="#3f7d60" stroke="#e8f3ec" stroke-width="0.1" stroke-dasharray="0.5 0.4"')
    cw, ch = ANT_CHIP
    rect(ax + aw - cw, ay + ah - ch, cw, ch, 'fill="none" stroke="#e8f3ec" stroke-width="0.08" stroke-dasharray="0.25 0.25"')
    text(ax + aw / 2, ay + 2.6, 'antenna', 1.1, '#e8f3ec')
    text(ax + aw / 2, ay + 4.2, 'no copper', 0.9, '#e8f3ec')

    # Logo: lettering on the back, and its keep-out on both faces.
    kx, ky, kw, kh = logo_box(logo.KEEPOUT)
    rect(kx, ky, kw, kh, 'fill="none" stroke="#f3deb0" stroke-width="0.1" stroke-dasharray="0.5 0.4"')
    if front:
        text(kx + kw / 2, ky + kh / 2 + 0.4, 'logo on the back: no vias', 1.0, '#f3deb0')
    else:
        d, rule, lw, _ = logo.outline(logo.LOGO_FILE)
        w, h = logo.size()
        add(f'<path transform="translate({n(ox + LOGO_CENTRE[0] - w / 2)} {n(oy + LOGO_CENTRE[1] - h / 2)}) scale({logo.LOGO_WIDTH / lw:.5f})" fill="#e0b84e" fill-rule="{rule}" d="{d}"/>')
    for px, py, function in logo_pads():
        if not front:
            rect(px - logo.PAD_SIZE / 2, py - logo.PAD_SIZE / 2, logo.PAD_SIZE, logo.PAD_SIZE, 'fill="#e0b84e"')
            text(px, py + logo.PAD_SIZE / 2 + 1.0, function, 0.8, '#f3deb0')
        add(f'<circle cx="{n(X(px))}" cy="{n(oy + py)}" r="{n(logo.HOLE_DRILL / 2)}" fill="#17382a" stroke="#f3deb0" stroke-width="0.08"/>')

    # Contact row: dots, pocket outline and collar on the back; the magnets' holes and the dots' plated holes on both faces.
    bx, by = CONTACTS_CENTRE
    for pole, (mx, my) in contacts.magnet_centres():
        add(f'<circle cx="{n(X(bx + mx))}" cy="{n(oy + by + my)}" r="{n(contacts.MAGNET_D / 2)}" fill="#b9bcc2" stroke="#0f2a1e" stroke-width="0.12"/>')
    if not front:
        art, (fx0, fy0, fx1, fy1) = contacts.artwork()
        rect(bx + fx0, by + fy0, fx1 - fx0, fy1 - fy0, f'fill="none" stroke="#e0b84e" stroke-width="{contacts.FRAME_LINE}"', f'rx="{contacts.FRAME_R}"')
        ring = (contacts.COLLAR_IN + contacts.COLLAR_OUT) / 2
        add(f'<circle cx="{n(ox + bx + contacts.MAGNET_X)}" cy="{n(oy + by)}" r="{n(ring)}" fill="none" stroke="#e0b84e" stroke-width="{n(contacts.COLLAR_OUT - contacts.COLLAR_IN)}"/>')
    for num_, (px, py) in contacts.pad_centres().items():
        if not front:
            add(f'<circle cx="{n(ox + bx + px)}" cy="{n(oy + by + py)}" r="{n(contacts.PAD_GOLD / 2)}" fill="#e0b84e"/>')
        add(f'<circle cx="{n(X(bx + px))}" cy="{n(oy + by + py)}" r="{n(contacts.HOLE_DRILL / 2)}" fill="#17382a" stroke="#f3deb0" stroke-width="0.06"/>')
    if front:
        text(bx, by + 4.2, 'contacts and magnets (under the cell)', 0.9, '#22262b')

    # Parts.
    for name, x, y, w, h, kind, label in PARTS:
        fill, stroke, ink = STYLE[kind]
        rect(x, y, w, h, f'fill="{fill}" stroke="{stroke}" stroke-width="0.12"' if front else ghost, 'rx="0.4"')
        if label and front:
            text(x + w / 2, y + h / 2 + 0.5, label, 1.0 if w <= 10 or h <= 4 else 1.5, ink, weight='bold')

    # The pack's protection-board end, and the room left for the board laid flat.
    rect(CELL_X, CELL_Y + CELL_H - PCM_END, CELL_W, PCM_END, 'fill="#3d7f4f" stroke="#1f4a2b" stroke-width="0.1"' if front else ghost)
    rect(CELL_X, CELL_Y + CELL_H, CELL_W, UNFOLD_ALLOWANCE, 'fill="none" stroke="#e8f3ec" stroke-width="0.08" stroke-dasharray="0.3 0.3"')
    if front:
        text(CELL_X + CELL_W / 2, CELL_Y + CELL_H - PCM_END / 2 + 0.35, 'protection board (on the tabs)', 0.9, '#ffffff')
        text(46.0, 49.2 - 0.9, 'cell pads', 0.9, '#cfe9dc')

    # Module: body, shield, and the pad groups that fix its orientation.
    mx, my = MOD_CENTRE[0] - MOD_BODY / 2, MOD_CENTRE[1] - MOD_BODY / 2
    rect(mx, my, MOD_BODY, MOD_BODY, 'fill="#20242a" stroke="#0d0f11" stroke-width="0.15"' if front else ghost, 'rx="0.3"')
    if front:
        rect(mx + 2.2, my + 2.2, MOD_BODY - 4.4, MOD_BODY - 4.4, 'fill="#aeb4bd" stroke="#6d727a" stroke-width="0.1"', 'rx="0.6"')
        text(MOD_CENTRE[0], MOD_CENTRE[1] - 0.6, 'ESP32-P4 module', 1.5, '#22262b', weight='bold')
        text(MOD_CENTRE[0], MOD_CENTRE[1] + 1.6, '25 x 25 mm, 3.3 mm tall', 1.0, '#22262b')
    for k in range(1, 89):
        px, py = pad_back(k)
        group = next((g for g, ks in PADS.items() if k in ks), None)
        colour = GROUP_COLOUR.get(group, '#d9a441')
        vertical = abs(px - MOD_CENTRE[0]) > abs(py - MOD_CENTRE[1])
        w, h = (1.5, 0.7) if vertical else (0.7, 1.5)
        rect(px - w / 2, py - h / 2, w, h, (f'fill="{colour}"' if front else ghost) + (' fill-opacity="0.55"' if front and not group else ''))
    # Camera: a slot through the board, the head in it, the flex up through the slot to the connector.
    c = HEAD / 2 + CUTOUT_CLEAR
    sx, sy, sw, sh = slot()
    rect(sx, sy, sw, sh, 'fill="#f6f5f1" stroke="#0f2a1e" stroke-width="0.2"', 'rx="0.5"')
    rect(LENS[0] - 3.0, LENS[1] - CONNECTOR_ON_BOARD - 0.4, 6.0, CONNECTOR_ON_BOARD - HEAD / 2 + 0.4, 'fill="#c98a2b" fill-opacity="0.8" stroke="#7a4d0c" stroke-width="0.08"')
    rect(LENS[0] - HEAD / 2, LENS[1] - HEAD / 2, HEAD, HEAD, 'fill="#1c1c1c" stroke="#000" stroke-width="0.1"')
    if front:
        add(f'<circle cx="{n(X(LENS[0]))}" cy="{n(oy + LENS[1])}" r="2.4" fill="#3a4a66" stroke="#9db4d6" stroke-width="0.25"/>')
        add(f'<circle cx="{n(X(LENS[0]))}" cy="{n(oy + LENS[1])}" r="1.0" fill="#0b0f18"/>')
        text(LENS[0], LENS[1] + c + SLOT_AWAY + 1.6, 'lens', 1.2, '#ffffff')
        text(9.5, 16.2, 'sensor regulators', 0.95, '#cfe9dc')
    else:
        text(LENS[0], LENS[1] + c + SLOT_AWAY + 1.6, 'module back, flush', 1.1, '#ffffff')
        text(6.5, MID_Y + 0.5, 'SD', 1.5, '#ffffff', weight='bold')
        text(MOD_CENTRE[0], MOD_CENTRE[1] + 0.5, 'module', 1.2, '#bfe3d0')
        text(CELL_X + CELL_W / 2, CELL_Y + CELL_H / 2, 'cell', 1.2, '#bfe3d0')
    add(f'<path d="M{n(X(0))} {n(oy + MID_Y - 5.6)} V{n(oy + MID_Y + 5.6)}" stroke="#ffffff" stroke-width="0.5"/>')
    return '\n'.join(o)


def build():
    width, height = 2 * W + 3 * PAD, H + 2 * PAD + 26.4
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{n(width * SCALE)}" height="{n(height * SCALE)}" viewBox="0 0 {n(width)} {n(height)}" '
           f'font-family="Helvetica, Arial, sans-serif">',
           f'<rect width="{n(width)}" height="{n(height)}" fill="#f6f5f1"/>',
           view(False, PAD, PAD + 4, 'Back (user side)'),
           view(True, W + 2 * PAD, PAD + 4, 'Front (parts side, as seen through a clear case)')]
    # Legend for the module's pad groups, under the front view.
    lx, ly = W + 2 * PAD + 1.0, PAD + 4 + H + 2.3
    for group, colour in GROUP_COLOUR.items():
        out.append(f'<rect x="{n(lx)}" y="{n(ly - 1.0)}" width="1.5" height="1.1" fill="{colour}" stroke="#555" stroke-width="0.06"/>')
        out.append(f'<text x="{n(lx + 2.0)}" y="{n(ly)}" font-size="1.15" fill="#333">{group}</text>')
        lx += 3.4 + 0.62 * len(group)
    y = H + PAD + 11.5
    notes = ['Third draft around the ESP32-P4 module, for mark-up. Locked: the control group. From the user: SD slot, housing-radius keep-out, four layers, a minimal antenna, the lens position.',
             f'To make the module fit, the cell stands upright under the controls and the lens sits {n(-LENS_SHIFT)} mm nearer the card slot than one third of the width ({n(LENS[0])} mm from the left edge; accepted).',
             f'The cell\'s protection board stays on its tabs at the lower end of the pack. Laid flat it may lengthen the pack: {n(UNFOLD_ALLOWANCE)} mm is left below it (dotted). Its wires go to the two pads beside it.',
             f'The camera opening is a slot {n(SLOT_TOWARD_CONNECTOR + SLOT_AWAY)} mm taller than the head: the flex climbs through it to the connector, and the head slides in it to take up slack before it is fixed.',
             'Cell, module, lens and card slot share the horizontal centre line. The printed-antenna patch has no copper on any layer, so it shows on the back. Everything not locked is proposed.',
             f'The logo is the owner\'s lettering opened in the mask over the back copper, {n(logo.size()[0])} x {n(logo.size()[1])} mm; no via comes up inside the dashed box {n(logo.KEEPOUT)} mm beyond it.',
             'The contact row behind the cell: six gold contacts (top BAT+ RX 3V3, bottom GND TX BOOT) between two 3 mm magnets set flush in the board. The mask is matte black; these colours are only a diagram.']
    for i, s in enumerate(notes):
        out.append(f'<text x="{n(width / 2)}" y="{n(y + i * 2.6)}" font-size="1.45" text-anchor="middle" fill="#333">{s}</text>')
    out.append('</svg>')
    return '\n'.join(out) + '\n'


def main():
    tight = checks()
    OUT.write_text(build())
    mx0, mx1 = MOD_CENTRE[0] - MOD_PADS / 2, MOD_CENTRE[0] + MOD_PADS / 2
    print(f'lens at ({LENS[0]:.2f}, {LENS[1]:.2f}), {LENS[0] / W:.1%} of the width; module pads x {mx0:.2f}-{mx1:.2f}, '
          f'y {MOD_CENTRE[1] - MOD_PADS / 2:.2f}-{MOD_CENTRE[1] + MOD_PADS / 2:.2f}; cell x {CELL_X:.2f}-{CELL_X + CELL_W:.2f}, y {CELL_Y:.1f}-{CELL_Y + CELL_H:.1f}')
    for group in ('RF', 'CSI', 'camera control', 'SD', 'HOLD and LEDs', '3.3 V and enable'):
        pts = [pad_back(k) for k in PADS[group]]
        print(f'  {group:18} pads {PADS[group][0]}-{PADS[group][-1]}: back view x {min(p[0] for p in pts):.2f}-{max(p[0] for p in pts):.2f}, '
              f'y {min(p[1] for p in pts):.2f}-{max(p[1] for p in pts):.2f}')
    lx, ly, lw, lh = logo_box()
    print(f'logo {lw:.2f} x {lh:.2f} mm at x {lx:.2f}-{lx + lw:.2f}, y {ly:.2f}-{ly + lh:.2f} (back view); keep-out {logo.KEEPOUT} mm beyond it')
    cx, cy, cw, ch = contacts_box()
    print(f'contact row {cw:.2f} x {ch:.2f} mm at x {cx:.2f}-{cx + cw:.2f}, y {cy:.2f}-{cy + ch:.2f} (back view); '
          f'left magnet {cx - (ANTENNA[0] + ANTENNA[2]):.2f} mm from the antenna patch')
    print('gaps under 1.5 mm:')
    for gap, a, b in tight:
        print(f'  {gap:5.2f} mm  {a} / {b}')


if __name__ == '__main__':
    main()
