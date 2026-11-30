"""Candidate "Global X" wordmarks for the back of the board, and where one could go.

The logo is formed by openings in the matte black solder mask over the plated ground pour on the back, so it
reads gold on black. The candidates are outline paths in hardware/beta/logo/candidates (candidates.json lists
them and where their lettering came from). This script draws them on black, and draws a shortlist at true size
on the back of the third placement draft, with the keep-out each would need: no via inside it.

Run:  python tools/build_logo_candidates.py
"""
import json
import re
from pathlib import Path

import build_control_cluster_preview as cluster
import build_p4_placement_preview as p4
import build_shutter_fit_preview as shutter

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'hardware/beta/logo/candidates'
SHEET = ROOT / 'docs/custom-pcb/logo-candidates.svg'
PLACED = ROOT / 'docs/custom-pcb/logo-placement-draft.svg'
MASK, GOLD, INK, DIM = '#151617', '#d6b25c', '#e9e6dc', '#9a968a'
FULL = 32.0                      # width the candidates are drawn at on the sheet
KEEPOUT = 1.0                    # margin round the logo with no via and no break in the copper
W, H = p4.W, p4.H
n = p4.n


def manifest():
    return json.loads((SRC / 'candidates.json').read_text())['groups']


def outline(name):
    """A candidate file as (path data, fill rule, width, height)."""
    s = (SRC / name).read_text()
    box = [float(v) for v in re.search(r'viewBox="([^"]+)"', s).group(1).split()]
    assert abs(box[0]) < 1e-6 and abs(box[1]) < 1e-6, name
    rule = re.search(r'fill-rule="(\w+)"', s)
    return re.search(r'\sd="([^"]+)"', s).group(1), rule.group(1) if rule else 'nonzero', box[2], box[3]


def mark(name, x, y, width, colour=GOLD):
    """The candidate drawn `width` wide with its top-left corner at (x, y). Returns (svg, height)."""
    d, rule, w, h = outline(name)
    k = width / w
    return f'<path transform="translate({n(x)} {n(y)}) scale({k:.5f})" fill="{colour}" fill-rule="{rule}" d="{d}"/>', h * k


def sheet(groups, title):
    """All candidates of the given groups, positive beside plate, on the mask colour."""
    col, gap, left = FULL, 6.0, 5.0
    width = 2 * left + 2 * col + gap
    o, y = [], 9.0
    o.append(f'<text x="{left}" y="{n(y)}" font-size="3.0" font-weight="bold" fill="{INK}">{title}</text>')
    y += 4.2
    o.append(f'<text x="{left}" y="{n(y)}" font-size="1.75" fill="{DIM}">Gold is plated copper showing through an opening in the matte black mask.</text>')
    y += 2.6
    o.append(f'<text x="{left}" y="{n(y)}" font-size="1.75" fill="{DIM}">Left: letters opened. Right: a plate opened, letters left in mask. Drawn {n(FULL)} mm wide.</text>')
    y += 4.0
    for g in groups:
        o.append(f'<path d="M{left} {n(y)} H{n(width - left)}" stroke="#3a3b3d" stroke-width="0.15"/>')
        y += 5.0
        o.append(f'<text x="{left}" y="{n(y)}" font-size="2.3" font-weight="bold" fill="{INK}">{g["group"]}  {g["title"]}</text>')
        y += 4.5
        for c in g['candidates']:
            o.append(f'<text x="{left}" y="{n(y)}" font-size="2.0" font-weight="bold" fill="{GOLD}">{c["code"]}'
                     f'<tspan font-weight="normal" fill="{INK}">  {c["description"]}</tspan></text>')
            y += 2.5
            o.append(f'<text x="{left}" y="{n(y)}" font-size="1.6" fill="{DIM}">Thinnest feature when 20 mm wide: '
                     f'{c["thinnest_mm_at_20mm_wide"]:.2f} mm (designer\'s figure)</text>')
            y += 2.4
            hp, hq = outline(c['positive'])[3] * FULL / outline(c['positive'])[2], outline(c['plate'])[3] * FULL / outline(c['plate'])[2]
            row = max(hp, hq)
            wp = min(FULL, outline(c['positive'])[2])          # a few candidates are narrower than the rest
            o.append(mark(c['positive'], left, y + (row - hp * wp / FULL) / 2, wp)[0])
            o.append(mark(c['plate'], left + col + gap, y + (row - hq) / 2, FULL)[0])
            y += row + 6.0
        y += 1.0
    height = y + 2.0
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{n(width * 12)}" height="{n(height * 12)}" viewBox="0 0 {n(width)} {n(height)}" '
            f'font-family="Helvetica, Arial, sans-serif">\n<rect width="{n(width)}" height="{n(height)}" fill="{MASK}"/>\n')
    return head + '\n'.join(o) + '\n</svg>\n'


# Where a logo could go, in the back view of the placement draft: name, candidate file, width, centre.
BEHIND_CELL = (p4.CELL_X + p4.CELL_W / 2, p4.MID_Y)
LOWER_LEFT = (p4.LENS[0], 47.5)
MOCKUPS = [
    ('S1, letters opened, 20 mm wide, behind the cell on the centre line', 'S1_ux1-square-bold_positive.svg', 20.0, BEHIND_CELL),
    ('S1, plate opened, 20 mm wide, behind the cell on the centre line', 'S1_ux1-square-bold_plate.svg', 20.0, BEHIND_CELL),
    ('S1, letters opened, 28 mm wide, lower left under the camera opening', 'S1_ux1-square-bold_positive.svg', 28.0, LOWER_LEFT),
    ('N1, letters opened, 20 mm wide, behind the cell on the centre line', 'N1_prism-dot_positive.svg', 20.0, BEHIND_CELL),
]


def keepout(name, width, centre):
    """The logo's box and its keep-out as (x, y, w, h) each, in the back view."""
    _, _, w, h = outline(name)
    hh = h * width / w
    box = (centre[0] - width / 2, centre[1] - hh / 2, width, hh)
    return box, (box[0] - KEEPOUT, box[1] - KEEPOUT, width + 2 * KEEPOUT, hh + 2 * KEEPOUT)


def check(name, width, centre):
    """The keep-out stays on copper: on the board, clear of every hole, the antenna patch and the housing radius."""
    _, (x, y, w, h) = keepout(name, width, centre)
    assert x >= 1.0 and y >= 1.0 and x + w <= W - p4.RIGHT_KEEPOUT and y + h <= H - 1.0, f'{name} is off the copper'
    holes = [('camera slot', *p4.slot()), ('antenna keep-out', *p4.ANTENNA)]
    holes += [('dial window', cx - cluster.WINDOW_D / 2, cluster.DIAL_Y + cluster.WINDOW_R - cluster.WINDOW_D / 2, cluster.WINDOW_D, cluster.WINDOW_D)
              for cx in (cluster.ASA_X, cluster.EXPOSURE_X)]
    holes.append(('LED hole', shutter.SW_X - cluster.LED_HOLE_D / 2, shutter.LED_Y - cluster.LED_HOLE_D / 2, cluster.LED_HOLE_D, cluster.LED_HOLE_D))
    for hole, bx, by, bw, bh in holes:
        assert x + w <= bx or bx + bw <= x or y + h <= by or by + bh <= y, f'{name} keep-out meets the {hole}'
    # Parts on the other side whose pads would want vias: report the ones the keep-out lies behind.
    behind = [p[0] for p in p4.solid_rects() if not (x + w <= p[1] or p[1] + p[3] <= x or y + h <= p[2] or p[2] + p[4] <= y)]
    return behind


def back(ox, oy, caption, name, width, centre):
    """The back of the board in black mask with one logo placed at true size."""
    o = []
    add = o.append
    ghost = 'fill="none" stroke="#3b3c3e" stroke-width="0.12" stroke-dasharray="0.6 0.4"'
    for cx in (cluster.ASA_X, cluster.EXPOSURE_X):
        add(f'<circle cx="{n(ox + cx)}" cy="{n(oy + cluster.DIAL_Y)}" r="{cluster.KNOB_R}" fill="#2a2a2a"/>')
    add(f'<rect x="{n(ox)}" y="{n(oy)}" width="{n(W)}" height="{n(H)}" rx="{n(p4.R)}" fill="{MASK}" stroke="#000" stroke-width="0.15"/>')
    ax, ay, aw, ah = p4.ANTENNA
    add(f'<rect x="{n(ox + ax)}" y="{n(oy + ay)}" width="{n(aw)}" height="{n(ah)}" fill="#1d1e20" stroke="#3b3c3e" stroke-width="0.08" stroke-dasharray="0.4 0.3"/>')
    add(f'<text x="{n(ox + ax + aw / 2)}" y="{n(oy + ay + ah / 2 + 0.4)}" font-size="1.0" text-anchor="middle" fill="#55575a">antenna, no copper</text>')
    add(f'<rect x="{n(ox + p4.CELL_X)}" y="{n(oy + p4.CELL_Y)}" width="{n(p4.CELL_W)}" height="{n(p4.CELL_H)}" rx="0.4" {ghost}/>')
    add(f'<text x="{n(ox + p4.CELL_X + p4.CELL_W / 2)}" y="{n(oy + p4.CELL_Y + 2.2)}" font-size="1.0" text-anchor="middle" fill="#55575a">cell, on the other side</text>')
    mx, my = p4.MOD_CENTRE[0] - p4.MOD_BODY / 2, p4.MOD_CENTRE[1] - p4.MOD_BODY / 2
    add(f'<rect x="{n(ox + mx)}" y="{n(oy + my)}" width="{n(p4.MOD_BODY)}" height="{n(p4.MOD_BODY)}" rx="0.3" {ghost}/>')
    add(f'<text x="{n(ox + p4.MOD_CENTRE[0])}" y="{n(oy + my + 2.2)}" font-size="1.0" text-anchor="middle" fill="#55575a">module, on the other side</text>')
    for cx in (cluster.ASA_X, cluster.EXPOSURE_X):
        add(f'<circle cx="{n(ox + cx)}" cy="{n(oy + cluster.DIAL_Y + cluster.WINDOW_R)}" r="{n(cluster.WINDOW_D / 2)}" fill="#e3cb9b" stroke="#000" stroke-width="0.15"/>')
    add(f'<circle cx="{n(ox + shutter.SW_X)}" cy="{n(oy + shutter.LED_Y)}" r="{n(cluster.LED_HOLE_D / 2)}" fill="#fff6c9" stroke="#000" stroke-width="0.15"/>')
    sx, sy, sw, sh = p4.slot()
    add(f'<rect x="{n(ox + sx)}" y="{n(oy + sy)}" width="{n(sw)}" height="{n(sh)}" rx="0.5" fill="#c9c7c0" stroke="#000" stroke-width="0.15"/>')
    add(f'<rect x="{n(ox + p4.LENS[0] - p4.HEAD / 2)}" y="{n(oy + p4.LENS[1] - p4.HEAD / 2)}" width="{p4.HEAD}" height="{p4.HEAD}" fill="#0c0c0c"/>')
    add(f'<path d="M{n(ox)} {n(oy + p4.MID_Y - 5.6)} V{n(oy + p4.MID_Y + 5.6)}" stroke="#c9c7c0" stroke-width="0.5"/>')
    box, (kx, ky, kw, kh) = keepout(name, width, centre)
    add(f'<rect x="{n(ox + kx)}" y="{n(oy + ky)}" width="{n(kw)}" height="{n(kh)}" fill="none" stroke="#8a7438" stroke-width="0.1" stroke-dasharray="0.5 0.4"/>')
    add(mark(name, ox + box[0], oy + box[1], width)[0])
    add(f'<text x="{n(ox)}" y="{n(oy + H + 3.6)}" font-size="2.0" fill="#222">{caption}</text>')
    add(f'<text x="{n(ox)}" y="{n(oy + H + 6.4)}" font-size="1.6" fill="#555">Logo {n(box[2])} x {n(box[3])} mm; keep-out {n(kw)} x {n(kh)} mm (dashed).</text>')
    return '\n'.join(o)


def placed():
    pad, pitch = 6.0, H + 16.0
    width, height = W + 2 * pad, 12.0 + len(MOCKUPS) * pitch
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{n(width * 10)}" height="{n(height * 10)}" viewBox="0 0 {n(width)} {n(height)}" '
         f'font-family="Helvetica, Arial, sans-serif">', f'<rect width="{n(width)}" height="{n(height)}" fill="#dedbd3"/>',
         f'<text x="{pad}" y="6.5" font-size="2.6" font-weight="bold" fill="#222">Back of the board, matte black mask: logo at true size</text>']
    for i, m in enumerate(MOCKUPS):
        o.append(back(pad, 14.0 + i * pitch, *m))
    return '\n'.join(o) + '\n</svg>\n'


def main():
    groups = manifest()
    SHEET.write_text(sheet(groups, 'Global X: logo candidates'))
    PLACED.write_text(placed())
    for caption, name, width, centre in MOCKUPS:
        box, ko = keepout(name, width, centre)
        behind = check(name, width, centre)
        print(f'{caption}: logo {box[2]:.1f} x {box[3]:.2f} mm at x {box[0]:.2f}-{box[0] + box[2]:.2f}, y {box[1]:.2f}-{box[1] + box[3]:.2f}; '
              f'parts behind the keep-out: {", ".join(behind) or "none"}')


if __name__ == '__main__':
    main()
