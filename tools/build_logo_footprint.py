"""KiCad footprint for the "Global X" logo on the back of the board.

The logo is gold lettering on matte black: openings in the back solder mask over the plated ground pour. The
lettering is one of the candidate outlines in hardware/beta/logo/candidates (see candidates.json there), drawn
LOGO_WIDTH wide. The footprint carries the lettering as filled polygons on the mask layer and nothing else that
is manufactured: no copper, because copper of its own would make the pour stand off round each letter. The pour
under the logo must therefore be unbroken, and no via may come up inside it. That keep-out is drawn on a
drawing layer here as a reminder; the rule area itself is drawn in the board file.

The footprint is drawn as it reads, on the front mask layer. Flip it to the back when placing it, as with any
part that goes on the back; KiCad mirrors it, so it then reads correctly from the back.

KiCad polygons cannot have holes, so each letter with a counter (O, B, A) is written as one outline that runs
out to the counter and back along a zero-width slit, the way KiCad itself writes filled areas with holes.

Run:  python tools/build_logo_footprint.py
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / 'hardware/beta/logo/candidates'
LIBRARY = ROOT / 'hardware/beta/GXB.pretty'

LOGO_FILE = 'S1_ux1-square-bold_positive.svg'      # the lettering chosen (user, November 30: gold letters on black)
LOGO_WIDTH = 28.0                                  # overall width as made
KEEPOUT = 1.0                                      # beyond the logo's box: no via, no break in the back copper
NAME = f'GLOBAL_X_Logo_{LOGO_WIDTH:g}mm'
CHORD = 0.002                                      # largest gap allowed between a curve and its straight segments, mm
MIN_GOLD, MIN_WEB = 0.30, 0.35                     # thinnest stroke of gold and thinnest web of mask allowed, mm.
# PCBWay's figure for matte black could not be read on its own page (0.22 and 0.35 mm were both reported for
# the web), so the worse one is used. Sharp corner tips are exempt: they round off in manufacture.


def outline(name):
    """A candidate file as (path data, fill rule, width, height), in the file's own millimetres."""
    s = (CANDIDATES / name).read_text()
    box = [float(v) for v in re.search(r'viewBox="([^"]+)"', s).group(1).split()]
    assert abs(box[0]) < 1e-6 and abs(box[1]) < 1e-6, name
    rule = re.search(r'fill-rule="(\w+)"', s)
    return re.search(r'\sd="([^"]+)"', s).group(1), rule.group(1) if rule else 'nonzero', box[2], box[3]


def size(name=LOGO_FILE, width=LOGO_WIDTH):
    _, _, w, h = outline(name)
    return width, h * width / w


def rings(name=LOGO_FILE, width=LOGO_WIDTH):
    """The outline as closed rings of points, scaled to `width` and centred on the origin, curves flattened."""
    d, _, w, h = outline(name)
    k = width / w
    tokens = re.findall(r'[A-Za-z]|-?\d*\.?\d+(?:[eE][-+]?\d+)?', d)
    out, ring, i, cmd, pos = [], [], 0, None, (0.0, 0.0)

    def take(count):
        nonlocal i
        vals = [float(t) for t in tokens[i:i + count]]
        i += count
        return vals

    def curve(points):
        """Flatten a Bezier given by its control points (the first is the current point)."""
        span = sum(((points[j + 1][0] - points[j][0]) ** 2 + (points[j + 1][1] - points[j][1]) ** 2) ** 0.5 for j in range(len(points) - 1))
        steps = max(2, int((span * k / (8 * CHORD)) ** 0.5 * 2) + 1)       # chord error of a curve falls as 1/steps^2
        for s in range(1, steps + 1):
            t, pts = s / steps, list(points)
            while len(pts) > 1:
                pts = [((1 - t) * a[0] + t * b[0], (1 - t) * a[1] + t * b[1]) for a, b in zip(pts, pts[1:])]
            ring.append(pts[0])

    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            assert cmd in 'MLHVQCZ', f'path command {cmd} is not handled'
            if cmd == 'Z':
                out.append(ring)
                ring = []
            continue
        if cmd == 'M':
            assert not ring, 'an open ring'
            pos = tuple(take(2))
            ring.append(pos)
            cmd = 'L'
            continue
        if cmd == 'L':
            pos = tuple(take(2))
        elif cmd == 'H':
            pos = (take(1)[0], pos[1])
        elif cmd == 'V':
            pos = (pos[0], take(1)[0])
        else:
            v = take(4 if cmd == 'Q' else 6)
            curve([pos] + [(v[j], v[j + 1]) for j in range(0, len(v), 2)])
            pos = ring[-1]
            continue
        ring.append(pos)
    assert not ring, 'an open ring'
    scaled = []
    for r in out:
        pts = [((x - w / 2) * k, (y - h / 2) * k) for x, y in r]
        pts = [p for j, p in enumerate(pts) if j == 0 or abs(p[0] - pts[j - 1][0]) + abs(p[1] - pts[j - 1][1]) > 1e-7]
        if abs(pts[0][0] - pts[-1][0]) + abs(pts[0][1] - pts[-1][1]) < 1e-7:
            pts.pop()
        scaled.append(pts)
    return scaled


def area(ring):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1])) / 2


def inside(p, ring):
    hit = False
    for a, b in zip(ring, ring[1:] + ring[:1]):
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < a[0] + (p[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1]):
            hit = not hit
    return hit


def shapes(all_rings):
    """Group rings into (outer, holes). A ring inside an odd number of others is a hole of the smallest one round it."""
    depth = [sum(inside(r[0], other) for other in all_rings if other is not r) for r in all_rings]
    assert max(depth) <= 1, 'a shape inside a counter is not handled'
    out = [(r, []) for r, dep in zip(all_rings, depth) if dep == 0]
    for r, dep in zip(all_rings, depth):
        if dep == 1:
            owners = [s for s in out if inside(r[0], s[0])]
            assert len(owners) == 1
            owners[0][1].append(r)
    return out


def slit(outer, holes):
    """One outline without holes: each hole is joined to the ring to its right by a zero-width slit."""
    ring = outer if area(outer) > 0 else outer[::-1]
    for hole in sorted(holes, key=lambda h: -max(p[0] for p in h)):
        hole = hole if area(hole) < 0 else hole[::-1]
        j = max(range(len(hole)), key=lambda q: hole[q][0])
        m = hole[j]
        best = None
        for e, (a, b) in enumerate(zip(ring, ring[1:] + ring[:1])):
            if (a[1] > m[1]) != (b[1] > m[1]):
                x = a[0] + (m[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
                if x > m[0] and (best is None or x < best[0]):
                    best = (x, e)
        assert best, 'a counter with nothing to its right'
        p, e = (best[0], m[1]), best[1]
        a, b = ring[e], ring[(e + 1) % len(ring)]
        close = lambda u, v: abs(u[0] - v[0]) + abs(u[1] - v[1]) < 1e-6
        walk = [m] + hole[j + 1:] + hole[:j] + [m]
        if close(p, a):                       # the slit lands on an existing corner: reuse it, add no doubled point
            ring = ring[:e + 1] + walk + [a] + ring[e + 1:]
        elif close(p, b):
            ring = ring[:e + 1] + [b] + walk + ring[e + 1:]
        else:
            ring = ring[:e + 1] + [p] + walk + [p] + ring[e + 1:]
    return ring


def check_features(name=LOGO_FILE, width=LOGO_WIDTH):
    """Thin-feature check: shrinking the gold by half the minimum stroke must not break or lose a letter, and
    growing it by half the minimum web must not join two letters or close a counter or an aperture."""
    try:
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
    except ImportError:
        return 'thin features not checked (shapely is not installed)'
    gold = unary_union([Polygon(outer, holes) for outer, holes in shapes(rings(name, width))])
    parts = len(gold.geoms) if hasattr(gold, 'geoms') else 1
    counters = sum(len(g.interiors) for g in getattr(gold, 'geoms', [gold]))
    thin = gold.buffer(-MIN_GOLD / 2 + 1e-4)
    assert (len(thin.geoms) if hasattr(thin, 'geoms') else 1) == parts and not thin.is_empty, f'a gold stroke is thinner than {MIN_GOLD} mm'
    fat = gold.buffer(MIN_WEB / 2 - 1e-4)
    fat_parts = len(fat.geoms) if hasattr(fat, 'geoms') else 1
    fat_counters = sum(len(g.interiors) for g in getattr(fat, 'geoms', [fat]))
    assert fat_parts == parts, f'two letters are closer than {MIN_WEB} mm'
    assert fat_counters == counters, f'a counter or an aperture is narrower than {MIN_WEB} mm'
    return f'thin features: every gold stroke is at least {MIN_GOLD} mm and every mask web at least {MIN_WEB} mm (corner tips aside)'


def polygons(name=LOGO_FILE, width=LOGO_WIDTH):
    return [slit(outer, holes) for outer, holes in shapes(rings(name, width))]


def num(v):
    return f'{v:.4f}'.rstrip('0').rstrip('.') if abs(v) > 5e-5 else '0'


def footprint():
    w, h = size()
    kw, kh = w / 2 + KEEPOUT, h / 2 + KEEPOUT
    text = '(effects (font (size 0.6 0.6) (thickness 0.09)))'
    o = [f'(footprint "{NAME}"', '\t(version 20260206)', '\t(generator "global-x-camera-tools")', '\t(layer "F.Cu")',
         f'\t(descr "Global X logo, {num(w)} x {num(h)} mm: lettering opened in the solder mask over the ground pour, so it shows as plated '
         f'copper on matte black. Mask openings only, no copper of its own. Flip to the back to place it. Keep vias and any break in '
         f'the copper out of the box drawn {num(KEEPOUT)} mm beyond it. Lettering: {LOGO_FILE} in hardware/beta/logo/candidates.")',
         '\t(tags "logo mask artwork")',
         f'\t(property "Reference" "REF**" (at 0 {num(-kh - 1.2)} 0) (layer "F.Fab") (hide yes) (effects (font (size 1 1) (thickness 0.15))))',
         f'\t(property "Value" "{NAME}" (at 0 {num(kh + 1.2)} 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))',
         '\t(attr board_only exclude_from_pos_files exclude_from_bom)']
    for poly in polygons():
        text_pts = [(num(x), num(y)) for x, y in poly]
        text_pts = [q for j, q in enumerate(text_pts) if q != text_pts[j - 1]]      # no doubled points after rounding
        pts = ' '.join(f'(xy {x} {y})' for x, y in text_pts)
        o.append(f'\t(fp_poly (pts {pts}) (stroke (width 0) (type solid)) (fill yes) (layer "F.Mask"))')
    o.append(f'\t(fp_rect (start {num(-kw)} {num(-kh)}) (end {num(kw)} {num(kh)}) (stroke (width 0.1) (type dash)) (fill no) (layer "Dwgs.User"))')
    o.append(f'\t(fp_text user "logo keep-out: no via, unbroken pour on this side" (at 0 {num(kh + 2.6)} 0) (layer "Dwgs.User") {text})')
    o.append(f'\t(fp_rect (start {num(-kw)} {num(-kh)}) (end {num(kw)} {num(kh)}) (stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd"))')
    o += ['\t(embedded_fonts no)', ')']
    return '\n'.join(o) + '\n'


def main():
    polys = polygons()
    w, h = size()
    path = LIBRARY / f'{NAME}.kicad_mod'
    path.write_text(footprint())
    print(f'{path.name}: {len(polys)} polygons, {sum(len(p) for p in polys)} points, logo {w:.2f} x {h:.2f} mm, '
          f'keep-out {w + 2 * KEEPOUT:.2f} x {h + 2 * KEEPOUT:.2f} mm, gold area {sum(abs(area(p)) for p in polys):.1f} mm2')
    print(check_features())


if __name__ == '__main__':
    main()
