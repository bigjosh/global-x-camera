"""KiCad footprint for the "Global X" logo on the back of the board, with the contact pads under its letters.

The logo is gold lettering on matte black: openings in the back solder mask over the plated ground pour. The
lettering is the owner's own design (hardware/beta/logo/global-x-owner.svg, an outline traced from the bitmap
the owner supplied on November 30), drawn LOGO_WIDTH wide. The lettering is mask openings only, with no copper
of its own, because copper of its own would make the pour stand off round each letter.

Under each of the seven letters sits a square gold pad with a plated hole in its centre (the owner's request of
November 30). The seven pads are the board's programming and charging contacts, reached with spring pins from
the back: G ground, L 3.3 V in, O UART TX (the chip's output), B BOOT, A UART RX, the second L a spare, and X
the cell's positive terminal for charging. Each pad is a copper square on the logo's side with the mask opened
over it, plus a small plated through pad at its centre that carries the net to the other layers; the two share
a pad number. The ground pad merges into the pour and shows only as its mask opening.

No other via may come up inside the box drawn KEEPOUT beyond the logo and its pads, and the pour there is
unbroken apart from the clearance round six of the pads. The box is drawn on a drawing layer as a reminder;
the rule area is drawn in the board file.

The footprint is drawn as it reads, on the front layers. Flip it to the back when placing it (add it to the
board first, then flip left to right); KiCad mirrors it, so it then reads correctly from the back.

KiCad polygons cannot have holes, so each letter with a counter (O, B, A) is written as one outline that runs
out to the counter and back along a zero-width slit, the way KiCad itself writes filled areas with holes.

Run:  python tools/build_logo_footprint.py
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGO_DIR = ROOT / 'hardware/beta/logo'
CANDIDATES = LOGO_DIR / 'candidates'
LIBRARY = ROOT / 'hardware/beta/GXB.pretty'

LOGO_FILE = 'global-x-owner.svg'                   # the owner's lettering (November 30: gold letters on black)
LOGO_WIDTH = 30.0                                  # overall width as made
KEEPOUT = 1.0                                      # beyond the logo and its pads: no other via, no break in the back copper
# Contact pads, one under each letter, left to right as the logo reads: (pad number, letter, function).
PADS = [('1', 'G', 'GND'), ('2', 'L', '3V3'), ('3', 'O', 'TX'), ('4', 'B', 'BOOT'), ('5', 'A', 'RX'), ('6', 'L', 'spare'), ('7', 'X', 'BAT+')]
PAD_SIZE = 2.0                                     # side of each square pad
PAD_GAP = 0.9                                      # from the letters' feet to the top of the pads
HOLE_DRILL, HOLE_PAD = 0.4, 0.9                    # the plated hole at each pad's centre and its land on the other layers
NAME = f'GLOBAL_X_Logo_{LOGO_WIDTH:g}mm'
CHORD = 0.002                                      # largest gap allowed between a curve and its straight segments, mm
MIN_GOLD, MIN_WEB = 0.30, 0.35                     # thinnest stroke of gold and thinnest web of mask allowed, mm.
# PCBWay's figure for matte black could not be read on its own page (0.22 and 0.35 mm were both reported for
# the web), so the worse one is used. Sharp corner tips are exempt: they round off in manufacture.


def outline(name):
    """A candidate file as (path data, fill rule, width, height), in the file's own millimetres."""
    path = LOGO_DIR / name if (LOGO_DIR / name).exists() else CANDIDATES / name
    s = path.read_text()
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


def big_holes(shape):
    """Counters of a shape, ignoring specks (a notch whose mouth pinches shut is a corner rounding off)."""
    from shapely.geometry import Polygon
    return sum(1 for g in getattr(shape, 'geoms', [shape]) for i in g.interiors if Polygon(i).area > 0.02)


def letters(name=LOGO_FILE, width=LOGO_WIDTH, report=None):
    """The lettering as made: (outer, holes) per letter, left to right, with any slot thinner than MIN_WEB opened up.

    The owner's G has a slot between its upper arm and its bar that is thinner than the web of mask a fabricator
    will hold in matte black; if the web fails, the G reads as a closed shape. The slot is opened to MIN_WEB by
    trimming one of the two edges that face each other across it, whichever costs less gold (in the G, the end of
    the upper arm), which is how a type designer would do it. Nothing else is changed. Needs shapely."""
    from shapely.geometry import Polygon, box as rectangle
    from shapely.ops import unary_union
    gold = unary_union([Polygon(outer, holes) for outer, holes in shapes(rings(name, width))])
    x0, y0, x1, y1 = gold.bounds
    frame_all = rectangle(x0 - 2, y0 - 2, x1 + 2, y1 + 2)
    r = MIN_WEB / 2 - 1e-4
    out = []
    for g in sorted(getattr(gold, 'geoms', [gold]), key=lambda g: g.bounds[0]):
        if big_holes(g.buffer(r)) != len(g.interiors):                 # something closes when the mask web is tested
            mask = frame_all.difference(g)
            thin = mask.difference(mask.buffer(-r).buffer(r, join_style=2).buffer(1e-3))
            webs = [t for t in getattr(thin, 'geoms', [thin]) if not t.is_empty and t.area >= 0.03]
            assert len(webs) == 1, f'{len(webs)} thin webs in one letter; only one is handled'
            f = list(webs[0].minimum_rotated_rectangle.exterior.coords)
            e = [(f[j + 1][0] - f[j][0], f[j + 1][1] - f[j][1]) for j in range(2)]
            long_, short = sorted(e, key=lambda v: -(v[0] ** 2 + v[1] ** 2))
            half_len, half_thick = (long_[0] ** 2 + long_[1] ** 2) ** 0.5 / 2, (short[0] ** 2 + short[1] ** 2) ** 0.5 / 2
            u = (long_[0] / (2 * half_len), long_[1] / (2 * half_len))
            v = (-u[1], u[0])
            c = webs[0].minimum_rotated_rectangle.centroid
            best = None
            for side in (1, -1):
                for step in range(1, 80):
                    reach, far = half_thick + 0.004 * step, half_thick * 0.5
                    corners = [(c.x + u[0] * p + v[0] * q * side, c.y + u[1] * p + v[1] * q * side)
                               for p, q in ((-half_len - 0.5, -far), (half_len + 0.5, -far), (half_len + 0.5, reach), (-half_len - 0.5, reach))]
                    trial = g.difference(Polygon(corners))
                    if trial.geom_type == 'Polygon' and big_holes(trial.buffer(r)) == len(trial.interiors) == len(g.interiors):
                        if best is None or g.area - trial.area < best[0]:
                            best = (g.area - trial.area, trial, 0.004 * step)
                        break
            assert best, 'a mask web could not be opened to the minimum'
            if report is not None:
                report.append(f'slot at ({c.x:+.1f}, {c.y:+.1f}) was {2 * half_thick:.2f} mm; one edge trimmed by {best[2]:.3f} mm '
                              f'({best[0]:.3f} mm2 of gold) to open it to {MIN_WEB} mm')
            g = best[1]
        out.append((list(g.exterior.coords)[:-1], [list(i.coords)[:-1] for i in g.interiors]))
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
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    gold = unary_union([Polygon(outer, holes) for outer, holes in letters(name, width)])
    parts = len(gold.geoms) if hasattr(gold, 'geoms') else 1
    counters = sum(len(g.interiors) for g in getattr(gold, 'geoms', [gold]))
    thin = gold.buffer(-MIN_GOLD / 2 + 1e-4)
    assert (len(thin.geoms) if hasattr(thin, 'geoms') else 1) == parts and not thin.is_empty, f'a gold stroke is thinner than {MIN_GOLD} mm'
    fat = gold.buffer(MIN_WEB / 2 - 1e-4)
    assert (len(fat.geoms) if hasattr(fat, 'geoms') else 1) == parts, f'two letters are closer than {MIN_WEB} mm'
    assert big_holes(fat) == counters, f'a counter or an aperture is narrower than {MIN_WEB} mm'
    return f'thin features: every gold stroke is at least {MIN_GOLD} mm and every mask web at least {MIN_WEB} mm (corner tips aside)'


def polygons(name=LOGO_FILE, width=LOGO_WIDTH):
    return [slit(outer, holes) for outer, holes in letters(name, width)]


def pad_centres(name=LOGO_FILE, width=LOGO_WIDTH):
    """Centre of the pad under each letter, left to right, with the logo's centre as origin."""
    spans = sorted(([min(p[0] for p in outer), max(p[0] for p in outer)] for outer, _ in letters(name, width)))
    assert len(spans) == len(PADS), f'{len(spans)} letters for {len(PADS)} pads'
    y = size(name, width)[1] / 2 + PAD_GAP + PAD_SIZE / 2
    centres = [((a + b) / 2, y) for a, b in spans]
    for (xa, _), (xb, _) in zip(centres, centres[1:]):
        assert xb - xa >= PAD_SIZE + 1.0, 'two pads are closer than 1 mm'
    return centres


def box(margin=0.0, name=LOGO_FILE, width=LOGO_WIDTH):
    """Extent of the lettering and its pads about the origin, grown by `margin`: (x0, y0, x1, y1)."""
    w, h = size(name, width)
    return -w / 2 - margin, -h / 2 - margin, w / 2 + margin, h / 2 + PAD_GAP + PAD_SIZE + margin


def num(v):
    return f'{v:.4f}'.rstrip('0').rstrip('.') if abs(v) > 5e-5 else '0'


def footprint():
    w, h = size()
    x0, y0, x1, y1 = box(KEEPOUT)
    text = '(effects (font (size 0.6 0.6) (thickness 0.09)))'
    o = [f'(footprint "{NAME}"', '\t(version 20260206)', '\t(generator "global-x-camera-tools")', '\t(layer "F.Cu")',
         f'\t(descr "Global X logo, {num(w)} x {num(h)} mm, with seven contact pads under its letters. The lettering is opened in the '
         f'solder mask over the ground pour, so it shows as plated copper on matte black; it has no copper of its own. Pads, left to '
         f'right as the logo reads: {", ".join(f"{n} {fn}" for n, _, fn in PADS)}; each is a {num(PAD_SIZE)} mm square with a plated '
         f'{num(HOLE_DRILL)} mm hole at its centre. Flip to the back to place it. No other via and no break in the copper inside the '
         f'box drawn {num(KEEPOUT)} mm beyond it. Lettering: hardware/beta/logo/{LOGO_FILE}.")',
         '\t(tags "logo mask artwork pogo programming charge pads")',
         f'\t(property "Reference" "REF**" (at 0 {num(y0 - 1.2)} 0) (layer "F.Fab") (hide yes) (effects (font (size 1 1) (thickness 0.15))))',
         f'\t(property "Value" "{NAME}" (at 0 {num(y1 + 1.2)} 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))',
         '\t(attr smd exclude_from_pos_files exclude_from_bom)']
    for poly in polygons():
        text_pts = [(num(x), num(y)) for x, y in poly]
        text_pts = [q for j, q in enumerate(text_pts) if q != text_pts[j - 1]]      # no doubled points after rounding
        pts = ' '.join(f'(xy {x} {y})' for x, y in text_pts)
        o.append(f'\t(fp_poly (pts {pts}) (stroke (width 0) (type solid)) (fill yes) (layer "F.Mask"))')
    o.append(f'\t(fp_rect (start {num(x0)} {num(y0)}) (end {num(x1)} {num(y1)}) (stroke (width 0.1) (type dash)) (fill no) (layer "Dwgs.User"))')
    o.append(f'\t(fp_text user "logo keep-out: no other via, unbroken pour on this side" (at 0 {num(y1 + 2.6)} 0) (layer "Dwgs.User") {text})')
    o.append(f'\t(fp_rect (start {num(x0)} {num(y0)}) (end {num(x1)} {num(y1)}) (stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd"))')
    for (number, _, function), (px, py) in zip(PADS, pad_centres()):
        o.append(f'\t(fp_text user "{function}" (at {num(px)} {num(py + PAD_SIZE / 2 + 0.7)} 0) (layer "F.Fab") {text})')
        o.append(f'\t(pad "{number}" smd rect (at {num(px)} {num(py)}) (size {num(PAD_SIZE)} {num(PAD_SIZE)}) (layers "F.Cu" "F.Mask") '
                 f'(solder_mask_margin 0))')
        o.append(f'\t(pad "{number}" thru_hole circle (at {num(px)} {num(py)}) (size {num(HOLE_PAD)} {num(HOLE_PAD)}) (drill {num(HOLE_DRILL)}) '
                 f'(layers "*.Cu" "F.Mask") (solder_mask_margin 0))')
    o += ['\t(embedded_fonts no)', ')']
    return '\n'.join(o) + '\n'


def main():
    changes = []
    letters(report=changes)
    polys = polygons()
    w, h = size()
    path = LIBRARY / f'{NAME}.kicad_mod'
    path.write_text(footprint())
    x0, y0, x1, y1 = box(KEEPOUT)
    print(f'{path.name}: {len(polys)} polygons, {sum(len(p) for p in polys)} points, lettering {w:.2f} x {h:.2f} mm, '
          f'keep-out {x1 - x0:.2f} x {y1 - y0:.2f} mm, gold area {sum(abs(area(p)) for p in polys):.1f} mm2')
    for (number, letter, function), (px, py) in zip(PADS, pad_centres()):
        print(f'  pad {number} under {letter}: {function:5} at ({px:+.3f}, {py:+.3f}) from the lettering\'s centre')
    for line in changes:
        print('  ' + line)
    print(check_features())


if __name__ == '__main__':
    main()
