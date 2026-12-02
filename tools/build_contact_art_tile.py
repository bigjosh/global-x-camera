"""Render one contact-cluster design (a JSON file) as a tile: the back of the camera with the cluster in place,
and the cluster enlarged. Usage: python3 render.py design.json out.svg   (then shot.sh out.svg out.png)

JSON, all millimetres, y down, as the BACK of the camera is read:
{
 "name": "short name", "motif": "what vintage feature it refers to", "rationale": "one or two sentences",
 "centre_back": [x, y],                      where the design's origin sits on the back (board is 85.60 x 53.98)
 "pads":    [{"net": "GND", "x": 0, "y": 0, "d": 1.5}],            gold contact dots, relative to the origin
            (a pad may instead give "w" and "h" and optional "r" for a rounded rectangle, and "rot" in degrees)
 "magnets": [{"x": -6, "y": 0, "d": 3.0, "pole": "N"}],            discs flush in holes; pole = the pole facing out
 "gold":    [{"d": "M0 0 L1 0", "stroke": 0.3}, {"d": "M..Z", "fill": true}],   artwork opened in the mask (SVG path data)
 "text":    [{"s": "X", "x": 0, "y": 3, "h": 1.2, "anchor": "middle", "spacing": 0.1}],   gold lettering (drawn in a wide sans; outlined later)
 "adapter": {"d": "M..Z"}                    optional outline of the adapter where it lies on the back
}
"""
import json, sys
sys.path.insert(0, '/home/user/global-x-camera/tools')
import build_p4_placement_preview as p4
import build_control_cluster_preview as cluster
import build_shutter_fit_preview as shutter
import build_logo_footprint as logo
W, H = p4.W, p4.H
MASK, GOLD, STEEL = '#151617', '#d6b25c', '#b9bcc2'
def n(v): return f'{v:.3f}'.rstrip('0').rstrip('.')
def art(d, ox, oy, k, label=True):
    o = []
    for g in d.get('gold', []):
        if g.get('fill'):
            o.append(f'<path transform="translate({n(ox)} {n(oy)}) scale({k})" d="{g["d"]}" fill="{GOLD}" fill-rule="evenodd"/>')
        else:
            o.append(f'<path transform="translate({n(ox)} {n(oy)}) scale({k})" d="{g["d"]}" fill="none" stroke="{GOLD}" stroke-width="{g.get("stroke", 0.3)}" stroke-linecap="{g.get("cap", "butt")}" stroke-linejoin="round"/>')
    for t in d.get('text', []):
        o.append(f'<text x="{n(ox + t["x"] * k)}" y="{n(oy + t["y"] * k)}" font-size="{n(t["h"] * k / 0.72)}" text-anchor="{t.get("anchor", "middle")}" letter-spacing="{n(t.get("spacing", 0.05) * k)}" font-family="Michroma, Eurostile, \'Arial Black\', Arial, sans-serif" font-weight="700" fill="{GOLD}" transform="rotate({t.get("rot", 0)} {n(ox + t["x"] * k)} {n(oy + t["y"] * k)})">{t["s"]}</text>')
    for m in d.get('magnets', []):
        o.append(f'<circle cx="{n(ox + m["x"] * k)}" cy="{n(oy + m["y"] * k)}" r="{n(m["d"] / 2 * k)}" fill="{STEEL}" stroke="#000" stroke-width="{n(0.1 * k)}"/>')
    for p in d.get('pads', []):
        x, y = ox + p['x'] * k, oy + p['y'] * k
        if 'w' in p:
            o.append(f'<rect x="{n(x - p["w"] * k / 2)}" y="{n(y - p["h"] * k / 2)}" width="{n(p["w"] * k)}" height="{n(p["h"] * k)}" rx="{n(p.get("r", 0) * k)}" fill="{GOLD}" transform="rotate({p.get("rot", 0)} {n(x)} {n(y)})"/>')
        else:
            o.append(f'<circle cx="{n(x)}" cy="{n(y)}" r="{n(p["d"] / 2 * k)}" fill="{GOLD}"/>')
        o.append(f'<circle cx="{n(x)}" cy="{n(y)}" r="{n(0.15 * k)}" fill="#000"/>')
    return '\n'.join(o)
def tile(d):
    cx, cy = d['centre_back']
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1400" height="840" viewBox="0 0 140 84" font-family="Helvetica, Arial, sans-serif">',
         '<rect width="140" height="84" fill="#2b2e35"/>',
         f'<text x="4" y="6" font-size="3.2" font-weight="bold" fill="#efe9da">{d["name"]}</text>',
         f'<text x="4" y="10" font-size="2" fill="#b9b6ab">{d["motif"]}</text>']
    ox, oy = 4, 14
    for kx in (cluster.ASA_X, cluster.EXPOSURE_X):
        o.append(f'<circle cx="{n(ox + kx)}" cy="{n(oy + cluster.DIAL_Y)}" r="{cluster.KNOB_R}" fill="#3a3a3a"/>')
    o.append(f'<rect x="{ox}" y="{oy}" width="{W}" height="{H}" rx="{n(p4.R)}" fill="{MASK}" stroke="#000" stroke-width="0.15"/>')
    for kx in (cluster.ASA_X, cluster.EXPOSURE_X):
        o.append(f'<circle cx="{n(ox + kx)}" cy="{n(oy + cluster.DIAL_Y + cluster.WINDOW_R)}" r="{n(cluster.WINDOW_D / 2)}" fill="#e3cb9b"/>')
    o.append(f'<circle cx="{n(ox + shutter.SW_X)}" cy="{n(oy + 12.6)}" r="1.6" fill="#fff6c9"/>')
    sx, sy, sw, sh = p4.slot()
    o.append(f'<rect x="{n(ox + sx)}" y="{n(oy + sy)}" width="{n(sw)}" height="{n(sh)}" rx="0.5" fill="#0a0a0a" stroke="#333" stroke-width="0.1"/>')
    o.append(f'<rect x="{n(ox + p4.CELL_X)}" y="{n(oy + p4.CELL_Y)}" width="{n(p4.CELL_W)}" height="{n(p4.CELL_H)}" fill="none" stroke="#3b3c3e" stroke-width="0.12" stroke-dasharray="0.6 0.4"/>')
    ax, ay, aw, ah = p4.ANTENNA
    o.append(f'<rect x="{n(ox + ax)}" y="{n(oy + ay)}" width="{n(aw + 2)}" height="{n(ah)}" fill="#1d1e20"/>')
    ld, rule, lw, lh = logo.outline(logo.LOGO_FILE); w, h = logo.size()
    o.append(f'<path transform="translate({n(ox + p4.LOGO_CENTRE[0] - w / 2)} {n(oy + p4.LOGO_CENTRE[1] - h / 2)}) scale({logo.LOGO_WIDTH / lw:.5f})" fill="{GOLD}" fill-rule="{rule}" d="{ld}"/>')
    if d.get('adapter'):
        o.append(f'<path transform="translate({n(ox + cx)} {n(oy + cy)})" d="{d["adapter"]["d"]}" fill="none" stroke="#5aa0e6" stroke-width="0.12" stroke-dasharray="0.6 0.4"/>')
    o.append(art(d, ox + cx, oy + cy, 1))
    o.append(f'<text x="{ox}" y="{n(oy + H + 3.5)}" font-size="1.8" fill="#b9b6ab">back of the camera, true proportions; dashed: the cell on the other side</text>')
    # enlarged
    k = 2.6
    ex, ey = 116 - 0, 38
    o.append(f'<rect x="92" y="14" width="46" height="46" fill="{MASK}"/>')
    o.append(art(d, 115, 37, k))
    o.append(f'<text x="92" y="63.5" font-size="1.8" fill="#b9b6ab">enlarged {k} x; grey discs are the magnets</text>')
    words = d.get('rationale', '').split(); lines, cur = [], ''
    for wd in words:
        if len(cur) + len(wd) > 118: lines.append(cur); cur = wd
        else: cur = (cur + ' ' + wd).strip()
    lines.append(cur)
    for i, ln in enumerate(lines[:3]):
        o.append(f'<text x="4" y="{n(76 + i * 2.5)}" font-size="1.8" fill="#efe9da">{ln}</text>')
    o.append('</svg>')
    return '\n'.join(o)
if __name__ == '__main__':
    d = json.load(open(sys.argv[1])); open(sys.argv[2], 'w').write(tile(d)); print('wrote', sys.argv[2])
