"""Block diagram of the ESP32-P4 beta board, for reviewing the circuit before it is routed.

One sheet: every active and electromechanical part as a block, the connections between them with related
lines drawn as one bus, every passive that is not a decoupling capacitor drawn on the line it sits on, and
the supply rails as coloured lines from the cell to the parts that take them. Ground is not drawn, and
decoupling capacitors are only counted, in a note in the block they stand beside.

The circuit is not copied here. References, values, pin names, fitted state and which pin is on which net
are read from hardware/beta/p4/circuit/*.json each time the script runs, so the drawing cannot drift from
the circuit. This file holds only the layout: where each block sits, which nets form which bus, how the
lines run, and a word or two saying what each passive does.

The script checks itself and stops without writing if a check fails:
- every part that is not a decoupling capacitor, a test pad or a ground-only pad is drawn exactly once;
  every decoupling capacitor is counted in exactly one block's note; every test pad has exactly one tick;
- every connected pin of a drawn part (ground apart) is drawn, on the net the circuit gives it, so every
  net that joins two or more drawn parts is drawn or is a member of a drawn bus;
- the lines of each net really join its pins on the sheet; lines of different nets never touch except at a
  plain crossing; every drawn net has a label or belongs to a labelled bus; each label is nearer its own
  line than any other net's, and each test-pad tick stands on a line of the net it names;
- every two-pin part drawn carries a word or two saying what it does;
- nothing is drawn that is not in the circuit: every reference, net and pin put on the sheet is looked up
  first. The cell and the camera module are not board parts; they are the two declared exceptions, drawn
  dotted;
- no text overlaps other text, a line, a symbol or a block edge, no two pieces of text come closer than 3
  units, none leaves the sheet, and none is smaller than 9 px when the drawing is shown 1600 px wide. Text widths are worked out from Arial's metrics, which
  Helvetica and Liberation Sans share.

A change to the circuit that the layout does not expect (a new part, a pin moved to another net, a fitted
part made unfitted in the middle of a group) therefore stops the script with the part or net named, and the
layout below is then brought up to date by hand.

Run:  python tools/build_p4_block_diagram.py            (--draft writes the file even if a check fails)
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CIRCUIT = ROOT / 'hardware/beta/p4/circuit'
OUT = ROOT / 'docs/custom-pcb/p4-block-diagram.svg'

W, H = 3200, 3440
FS = 18                                   # smallest text: 9 px when the sheet is shown 1600 px wide
TEXT_GAP = 3                              # two pieces of text are at least this far apart, across or down
BG, INK, GREY, PAPER = '#f6f5f1', '#1d1f23', '#70747b', '#ffffff'

# Supply rails: colour and the legend's words. Ground is not drawn.
RAILS = {
    'VCELL': ('#b3261e', 'the raw cell'),
    'VLATCH': ('#e8710a', 'the latched node'),
    '3V3': ('#1e8e3e', '3.3 V'),
    'VSD': ('#7d8a00', 'the switched card rail'),
    'CAM_2V8': ('#d81b60', 'camera 2.8 V'),
    'CAM_1V8': ('#c79a00', 'camera 1.8 V'),
    'CAM_1V2': ('#6d4c41', 'camera 1.2 V'),
    'VO4': ('#0097a7', "the module's 1.8 V pull-up output"),
}
# Bus types.
BUS = {'csi': ('#1a56b0', 'differential pairs (CSI-2)'), 'i2c': ('#6f3fb5', 'I2C'),
       'sd': ('#0b6e63', 'card data'), 'ctl': ('#4a5a68', 'control and serial')}
ACTIVE = ('U', 'J', 'Y', 'Q', 'D', 'SW', 'RV', 'AE')      # prefixes of parts that are drawn as blocks
WIRE_W, RAIL_W, BUS_W = 2.4, 5.0, 8.0

# Advance widths of Arial and its metric twins, per 1000 units of font size.
_WIDTHS = {' ': 278, '!': 278, '"': 355, '#': 556, '%': 889, '&': 667, "'": 191, '(': 333, ')': 333, '*': 389, '+': 584,
           ',': 278, '-': 333, '.': 278, '/': 278, ':': 278, ';': 278, '<': 584, '=': 584, '>': 584, '?': 556, '_': 556,
           'A': 667, 'B': 667, 'C': 722, 'D': 722, 'E': 667, 'F': 611, 'G': 778, 'H': 722, 'I': 278, 'J': 500, 'K': 667,
           'L': 556, 'M': 833, 'N': 722, 'O': 778, 'P': 667, 'Q': 778, 'R': 722, 'S': 667, 'T': 611, 'U': 722, 'V': 667,
           'W': 944, 'X': 667, 'Y': 667, 'Z': 611, 'a': 556, 'b': 556, 'c': 500, 'd': 556, 'e': 556, 'f': 278, 'g': 556,
           'h': 556, 'i': 222, 'j': 222, 'k': 500, 'l': 222, 'm': 833, 'n': 556, 'o': 556, 'p': 556, 'q': 556, 'r': 333,
           's': 500, 't': 278, 'u': 556, 'v': 500, 'w': 722, 'x': 500, 'y': 500, 'z': 500, '×': 584, '–': 556,
           '·': 333, '−': 584}


def text_width(s, size, bold=False):
    return sum(_WIDTHS.get(ch, 556) for ch in s) / 1000 * size * (1.07 if bold else 1.0)


def n(v):
    return f'{v:.1f}'.rstrip('0').rstrip('.')


def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def ref_key(ref):
    m = re.match(r'([A-Z]+)(\d+)$', ref)
    return (m.group(1), int(m.group(2)))


def ref_list(refs):
    """'R407-R412' for a run of consecutive references, otherwise a comma list."""
    refs = sorted(refs, key=ref_key)
    keys = [ref_key(r) for r in refs]
    run = len(refs) > 2 and all(a[0] == b[0] and b[1] == a[1] + 1 for a, b in zip(keys, keys[1:]))
    return f'{refs[0]}–{refs[-1]}' if run else ', '.join(refs)


# ---------------------------------------------------------------------------------------------------------
# The circuit, as read.
# ---------------------------------------------------------------------------------------------------------
class Circuit:
    def __init__(self):
        self.parts, self.net_class = {}, {}
        for path in sorted(CIRCUIT.glob('*.json')):
            data = json.loads(path.read_text())
            for part in data['parts']:
                assert part['ref'] not in self.parts, f'{part["ref"]} appears in two circuit files'
                self.parts[part['ref']] = part
            for net in data['nets']:
                self.net_class[net['name']] = net['class']
        for rail in RAILS:
            assert self.net_class.get(rail) == 'power', f'{rail} is not a supply net in the circuit files'
        self.on_net = {}
        for ref, part in self.parts.items():
            for pin in part['pins']:
                if pin['net']:
                    assert pin['net'] in self.net_class, f'{ref} pad {pin["pad"]} is on an undeclared net {pin["net"]}'
                    self.on_net.setdefault(pin['net'], set()).add(ref)

    def nets(self, ref):
        return {pin['net'] for pin in self.parts[ref]['pins'] if pin['net']}

    def fitted(self, ref):
        return self.parts[ref].get('fit', True)

    def value(self, ref):
        """The value as written in the circuit file, without the fitted-state words the drawing adds itself."""
        v = self.parts[ref]['value'].replace(' (not fitted)', '').strip()
        return '' if v == 'DNF' else v

    def name(self, ref):
        return f'{ref} {self.value(ref)}'.strip()

    def is_test_pad(self, ref):
        return ref.startswith('TP')

    def is_decoupling(self, ref):
        """A capacitor from a supply rail to ground."""
        nets = self.nets(ref)
        return bool(re.match(r'C\d', ref)) and len(nets) == 2 and 'GND' in nets and bool(nets & set(RAILS))

    def is_ground_only(self, ref):
        return self.nets(ref) == {'GND'}

    def is_bare_pad(self, ref):
        """Copper with no part on it: a pad footprint the parts list has nothing for."""
        return not self.fitted(ref) and ref.startswith(('J', 'TP'))

    def owner(self, ref):
        """The block a part belongs to, following the circuit's 'near' field to an active part."""
        seen = set()
        while not ref.startswith(ACTIVE):
            assert ref not in seen and self.parts[ref].get('near'), f'cannot find the block {ref} belongs to'
            seen.add(ref)
            ref = self.parts[ref]['near'].split('.')[0]
        return ref

    def test_pads(self, net):
        return sorted((r for r in self.on_net.get(net, ()) if self.is_test_pad(r)), key=ref_key)

    def pads(self, ref, net):
        return [pin for pin in self.parts[ref]['pins'] if pin['net'] == net]

    def source(self, rail):
        """The part that makes a rail: the one whose pin on it is a supply output."""
        found = [r for r in self.on_net[rail] if any(p['type'] == 'power_out' for p in self.pads(r, rail))]
        assert len(found) == 1, f'expected one part to make {rail}, found {found}'
        return found[0]

    def between(self, a, b):
        """The one part whose pins are on exactly these two nets."""
        found = [r for r in self.on_net[a] if self.nets(r) == {a, b} and not self.is_test_pad(r)]
        assert len(found) == 1, f'expected one part between {a} and {b}, found {found}'
        return found[0]

    def having(self, prefix, *nets):
        """The one part with this reference prefix that has a pin on each of these nets."""
        found = [r for r in self.on_net[nets[0]] if r.startswith(prefix) and set(nets) <= self.nets(r)]
        assert len(found) == 1, f'expected one {prefix} part on {nets}, found {found}'
        return found[0]


# ---------------------------------------------------------------------------------------------------------
# The sheet: drawing primitives. Each one records what it drew so the checks can compare it with the circuit.
# ---------------------------------------------------------------------------------------------------------
LAYERS = ('back', 'rail', 'bus', 'wire', 'bar', 'dot', 'symbol', 'block', 'text')


class Block:
    def __init__(self, sheet, refs, x, y, w, h):
        self.s, self.refs, self.x, self.y, self.w, self.h = sheet, refs, x, y, w, h

    def pin(self, side, at, net, pads=None, ref=None, text=None, anchor=None):
        """A pin on one edge. Draws its label inside the block and returns the point on the edge.
        The pads are checked against the circuit: all of them must be on `net`."""
        s, ref = self.s, ref or self.refs[0]
        on_net = s.c.pads(ref, net)
        assert on_net, f'{ref} has no pad on {net}'
        if pads is None:
            pads = [p['pad'] for p in on_net]
        by_pad = {p['pad']: p for p in on_net}
        for pad in pads:
            assert pad in by_pad, f'{ref} pad {pad} is not on {net}'
        if text is None:
            names = []
            for pad in pads:
                name = by_pad[pad]['name']
                if names and names[-1][1] == name:
                    names[-1][0].append(pad)
                else:
                    names.append([[pad], name])
            text = ', '.join(('/'.join(p) + ('' if name in p else ' ' + name)) for p, name in names)
        fill = GREY if not s.c.fitted(ref) and not s.c.is_bare_pad(ref) else INK
        if side == 'l':
            point = (self.x, at)
            s.text(self.x + 9, at + 6, text, fill=fill)
        elif side == 'r':
            point = (self.x + self.w, at)
            s.text(self.x + self.w - 9, at + 6, text, anchor='end', fill=fill)
        elif side == 't':
            point = (at, self.y)
            s.text(at, self.y + 22, text, anchor=anchor or 'middle', fill=fill)
        else:
            point = (at, self.y + self.h)
            s.text(at, self.y + self.h - 9, text, anchor=anchor or 'middle', fill=fill)
        s.terminal(ref, net, point)
        return point


    def pins(self, side, at, nets, text):
        """Several nets entering the block at one point as a bus; every pad the part has on them is covered."""
        s, ref = self.s, self.refs[0]
        fill = GREY if not s.c.fitted(ref) and not s.c.is_bare_pad(ref) else INK
        point = {'l': (self.x, at), 'r': (self.x + self.w, at), 't': (at, self.y), 'b': (at, self.y + self.h)}[side]
        for net in nets:
            assert s.c.pads(ref, net), f'{ref} has no pad on {net}'
            s.terminal(ref, net, point)
        count = sum(len(s.c.pads(ref, net)) for net in nets)
        if side == 't':
            s.text(at, self.y + 22, text.format(pads=count), anchor='middle', fill=fill)
        else:
            s.text(self.x + 9, at + 6, text.format(pads=count), fill=fill)
        return point


class Sheet:
    def __init__(self, circuit):
        self.c = circuit
        self.layers = {k: [] for k in LAYERS}
        self.texts, self.segs, self.bodies, self.blocks = [], [], [], []
        self.terms = {}            # (ref, net) -> points where that pin is drawn
        self.marks = set()         # (ref, net): joined to a rail or to ground by a mark, not by a line
        self.drawn, self.ticks, self.counted = {}, {}, {}
        self.labelled = set()      # nets that carry a label, their own or a bus's
        self.tick_at, self.label_at = [], []   # (nets, point) of each test-pad tick; (nets, text box) of each line label
        self.offboard, self.block_list = [], []
        self.problems = []
        self.record = True         # False while the legend is drawn
        self.ground_colour = BG    # what a line's halo and a symbol's backing are painted in

    # -- text ---------------------------------------------------------------------------------------------
    def text(self, x, y, s, size=FS, anchor='start', bold=False, italic=False, fill=INK):
        w = text_width(s, size, bold)
        x0 = x if anchor == 'start' else x - w / 2 if anchor == 'middle' else x - w
        self.texts.append((x0, y - 0.74 * size, x0 + w, y + 0.2 * size, s, size))
        style = (' font-weight="bold"' if bold else '') + (' font-style="italic"' if italic else '')
        self.layers['text'].append(f'<text x="{n(x)}" y="{n(y)}" font-size="{n(size)}" text-anchor="{anchor}" fill="{fill}"{style}>{esc(s)}</text>')

    def lines(self, x, y, rows, size=FS, anchor='start', fill=INK, bold=False, italic=False, step=None):
        for i, row in enumerate(rows):
            self.text(x, y + i * (step or size + 3), row, size, anchor, bold, italic, fill)

    def nl(self, net, x, y, anchor='start'):
        """A net's name beside its line."""
        assert net in self.c.net_class, f'label for a net that is not in the circuit: {net}'
        self.labelled.add(net)
        self.text(x, y, net, anchor=anchor, bold=net in RAILS)
        self.label_at.append(([net], self.texts[-1]))

    def bl(self, nets, rows, x, y, anchor='start'):
        """A bus's name beside its line."""
        self.labelled.update(nets)
        first = len(self.texts)
        self.lines(x, y, rows, anchor=anchor)
        self.label_at.append((list(nets), self.texts[first]))

    # -- lines --------------------------------------------------------------------------------------------
    @staticmethod
    def trimmed(pts, by):
        """The path with `by` taken off each end, or None if nothing is left. A line's halo is drawn on this:
        the halo is there to open a gap in a line it crosses, and a crossing is never at a line's end, but a
        halo that reached the end would cut a nick in the line this one joins there."""
        pts = list(pts)
        for end in (0, -1):
            (x, y), (u, v) = pts[end], pts[1 if end == 0 else -2]
            length = abs(u - x) + abs(v - y)
            if length <= by + (by if len(pts) == 2 else 0):
                if len(pts) == 2:
                    return None
                del pts[end]
            else:
                pts[end] = (x + (u - x) / length * by, y + (v - y) / length * by)
        return pts if len(pts) >= 2 else None

    def stroke(self, pts, colour, width, layer, dash=None, halo=True):
        d = 'M' + ' L'.join(f'{n(x)} {n(y)}' for x, y in pts)
        inner = self.trimmed(pts, (width + 7) / 2 + 1) if halo else None
        if inner:
            h = 'M' + ' L'.join(f'{n(x)} {n(y)}' for x, y in inner)
            self.layers[layer].append(f'<path d="{h}" fill="none" stroke="{self.ground_colour}" stroke-width="{n(width + 7)}"/>')
        extra = f' stroke-dasharray="{dash}"' if dash else ''
        self.layers[layer].append(f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{n(width)}" stroke-linejoin="round"{extra}/>')

    def arrow(self, tip, tail, colour, size, layer='dot'):
        (x, y), (tx, ty) = tip, tail
        dx, dy = (0, 1 if ty > y else -1) if tx == x else (1 if tx > x else -1, 0)
        length, half = size, size * 0.45
        bx, by = x + dx * length, y + dy * length
        self.layers[layer].append(f'<path d="M{n(x)} {n(y)} L{n(bx - dy * half)} {n(by + dx * half)} L{n(bx + dy * half)} {n(by - dx * half)} Z" fill="{colour}"/>')

    def line(self, pts, nets, kind, colour, width, a0=False, a1=False):
        nets = frozenset(nets)
        for net in nets:
            assert net in self.c.net_class, f'line for a net that is not in the circuit: {net}'
        for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
            assert (xa == xb) != (ya == yb), f'line of {sorted(nets)} is not orthogonal at {(xa, ya)} to {(xb, yb)}'
            if self.record:
                self.segs.append({'a': (xa, ya), 'b': (xb, yb), 'w': width, 'nets': nets, 'kind': kind, 'colour': colour, 'id': len(self.segs)})
        self.stroke(pts, colour, width, {'rail': 'rail', 'bus': 'bus', 'bar': 'bar'}.get(kind, 'wire'), halo=kind != 'bar')
        size = {'rail': 15, 'bus': 20}.get(kind, 13)
        if a0:
            self.arrow(pts[0], pts[1], colour, size)
        if a1:
            self.arrow(pts[-1], pts[-2], colour, size)

    def wire(self, net, pts, a0=False, a1=False):
        self.line(pts, [net], 'rail' if net in RAILS else 'wire', RAILS[net][0] if net in RAILS else INK,
                  RAIL_W if net in RAILS else WIRE_W, a0, a1)

    def bus(self, nets, pts, family, a0=False, a1=False):
        self.line(pts, nets, 'bus', BUS[family][0], BUS_W, a0, a1)

    def rip(self, pins, at, family, axis='v'):
        """Thin lines from each (net, point) to a collector bar at x = at (axis 'v') or y = at (axis 'h').
        Returns the middle of the bar, where the bus leaves it."""
        ends = []
        for net, (x, y) in pins:
            end = (at, y) if axis == 'v' else (x, at)
            self.line([(x, y), end], [net], 'wire', INK, WIRE_W)
            ends.append(end)
        nets = [net for net, _ in pins]
        cap = 5                                # the bar runs a little past its end lines, to make clean corners
        first, last = ((at, ends[0][1] - cap), (at, ends[-1][1] + cap)) if axis == 'v' else ((ends[0][0] - cap, at), (ends[-1][0] + cap, at))
        self.line([first, last], nets, 'bar', BUS[family][0], BUS_W)
        return ((ends[0][0] + ends[-1][0]) / 2, (ends[0][1] + ends[-1][1]) / 2)

    # -- symbols ------------------------------------------------------------------------------------------
    def terminal(self, ref, net, point):
        if self.record:
            assert net in self.c.nets(ref), f'{ref} is drawn on {net}, which the circuit does not give it'
            self.terms.setdefault((ref, net), []).append(point)

    def part(self, ref):
        if self.record:
            assert ref in self.c.parts, f'{ref} is drawn but is not in the circuit'
            self.drawn[ref] = self.drawn.get(ref, 0) + 1

    def body(self, kind, x, y, vertical, fitted=True, big=False):
        """The body of a two-pin symbol centred on (x, y); its ends are 22 from the centre along its axis."""
        colour = INK if fitted else GREY
        dash = '' if fitted else ' stroke-dasharray="5 4"'
        out = self.layers['symbol']
        length, thick = (52, 30) if big else (44, 18)

        def box(a0, a1, t0, t1, extra=''):
            """A rectangle from a0 to a1 along the axis and t0 to t1 across it."""
            x0, y0, w, h = (x + t0, y + a0, t1 - t0, a1 - a0) if vertical else (x + a0, y + t0, a1 - a0, t1 - t0)
            out.append(f'<rect x="{n(x0)}" y="{n(y0)}" width="{n(w)}" height="{n(h)}" {extra}/>')

        def seg(a0, t0, a1, t1, width=WIRE_W, extra=''):
            p, q = ((x + t0, y + a0), (x + t1, y + a1)) if vertical else ((x + a0, y + t0), (x + a1, y + t1))
            out.append(f'<path d="M{n(p[0])} {n(p[1])} L{n(q[0])} {n(q[1])}" stroke="{colour}" stroke-width="{n(width)}" fill="none"{extra}/>')

        half = length / 2
        box(-half, half, -thick / 2 - 2, thick / 2 + 2, f'fill="{self.ground_colour}"')             # clears the line underneath
        if kind == 'R':
            box(-half, half, -thick / 2, thick / 2, f'fill="{PAPER}" stroke="{colour}" stroke-width="2.2"{dash}')
        elif kind == 'C':
            seg(-half, 0, -5, 0)
            seg(5, 0, half, 0)
            seg(-5, -13, -5, 13, 3.2, dash)
            seg(5, -13, 5, 13, 3.2, dash)
        elif kind == 'LK':
            seg(-half, 0, half, 0, 2.2, dash)
            for a in (-11, 11):
                cx, cy = (x, y + a) if vertical else (x + a, y)
                out.append(f'<circle cx="{n(cx)}" cy="{n(cy)}" r="6.5" fill="{PAPER if not fitted else colour}" stroke="{colour}" stroke-width="2.2"/>')
        elif kind == 'L':
            d, r = [], half / 3
            for i in range(3):
                a = -half + i * 2 * r
                p, q = ((x, y + a), (x, y + a + 2 * r)) if vertical else ((x + a, y), (x + a + 2 * r, y))
                d.append(f'M{n(p[0])} {n(p[1])} A{n(r)} {n(r)} 0 0 1 {n(q[0])} {n(q[1])}')
            out.append(f'<path d="{" ".join(d)}" fill="none" stroke="{colour}" stroke-width="2.6"{dash}/>')
        elif kind == 'D':
            seg(-half, 0, -9, 0)
            seg(9, 0, half, 0)
            p = [(-9, -11), (-9, 11), (9, 0)]
            pts = ' '.join(f'{n(x + t)} {n(y + a)}' if vertical else f'{n(x + a)} {n(y + t)}' for a, t in p)
            out.append(f'<polygon points="{pts}" fill="{PAPER}" stroke="{colour}" stroke-width="2.2"{dash}/>')
            seg(9, -11, 9, 11, 2.6, dash)
        t = {'C': 14, 'D': 12}.get(kind, thick / 2 + 1)
        rect = (x - t, y - half, x + t, y + half) if vertical else (x - half, y - t, x + half, y + t)
        self.bodies.append(rect)
        return half

    def kind(self, ref):
        return re.match(r'[A-Z]+', ref).group(0) if ref.startswith('LK') else ref[0]

    def label(self, x, y, vertical, side, rows, fitted=True, big=False):
        """The words beside a symbol centred on (x, y). side: 'l', 'r', 'a' (above) or 'b' (below)."""
        if not fitted:
            rows = rows + ['(not fitted)']
        fill = INK if fitted else GREY
        across = (15 if big else 9) + 8 if vertical else (26 if big else 22) + 8
        up = (26 if big else 22) if vertical else (15 if big else 9)
        step = FS + 3
        if side == 'r':
            self.lines(x + across, y + 6 - (len(rows) - 1) * step / 2, rows, fill=fill)
        elif side == 'l':
            self.lines(x - across, y + 6 - (len(rows) - 1) * step / 2, rows, anchor='end', fill=fill)
        elif side == 'a':
            self.lines(x, y - up - 9 - (len(rows) - 1) * step, rows, anchor='middle', fill=fill)
        else:
            self.lines(x, y + up + 20, rows, anchor='middle', fill=fill)

    def two(self, ref, x, y, net_a, net_b, role, side, vertical=False):
        """A two-pin part in a line: net_a on its left or upper end, net_b on the other."""
        assert self.c.nets(ref) == {net_a, net_b}, f'{ref} is on {sorted(self.c.nets(ref))}, not {net_a} and {net_b}'
        assert role, f'{ref} is drawn without a word saying what it does'
        fitted = self.c.fitted(ref)
        half = self.body(self.kind(ref), x, y, vertical, fitted)
        self.part(ref)
        self.terminal(ref, net_a, (x, y - half) if vertical else (x - half, y))
        self.terminal(ref, net_b, (x, y + half) if vertical else (x + half, y))
        self.label(x, y, vertical, side, [self.c.name(ref)] + role, fitted)

    def bridge(self, ref, x, y_top, y_bottom, net_top, net_bottom, role, side):
        """A two-pin part standing between two lines, with its leads."""
        mid = (y_top + y_bottom) / 2
        self.two(ref, x, mid, net_top, net_bottom, role, side, vertical=True)
        self.wire(net_top, [(x, y_top), (x, mid - 22)])
        self.wire(net_bottom, [(x, mid + 22), (x, y_bottom)])

    def ground(self, x, y):
        for i, half in enumerate((13, 8, 3)):
            self.layers['symbol'].append(f'<path d="M{n(x - half)} {n(y + i * 5)} H{n(x + half)}" stroke="{INK}" stroke-width="2.4"/>')
        self.bodies.append((x - 13, y - 2, x + 13, y + 13))

    def rail_mark(self, x, y, rail):
        self.layers['symbol'].append(f'<path d="M{n(x - 14)} {n(y)} H{n(x + 14)}" stroke="{RAILS[rail][0]}" stroke-width="6"/>')
        self.bodies.append((x - 14, y - 3, x + 14, y + 3))
        self.text(x, y - 9, rail, anchor='middle', bold=True)

    def end_mark(self, x, y, to, down):
        assert (to == 'GND') == down, 'pull-ups point up to a rail mark, pull-downs point down to a ground mark'
        if to == 'GND':
            self.ground(x, y)
        else:
            assert to in RAILS, f'{to} is not a rail'
            self.rail_mark(x, y, to)

    def pull(self, ref, x, y, net, to, role, side, lead=18):
        """A two-pin part hanging from the line of `net` at (x, y): down to a ground mark, or up to a rail mark."""
        assert self.c.nets(ref) == {net, to}, f'{ref} is on {sorted(self.c.nets(ref))}, not {net} and {to}'
        assert role, f'{ref} is drawn without a word saying what it does'
        d = 1 if to == 'GND' else -1
        fitted = self.c.fitted(ref)
        cy = y + d * (lead + 22)
        self.wire(net, [(x, y), (x, cy - d * 22)])
        self.body(self.kind(ref), x, cy, True, fitted)
        self.part(ref)
        self.terminal(ref, net, (x, cy - d * 22))
        self.terminal(ref, to, (x, cy + d * 22))
        self.marks.add((ref, to))
        self.layers['wire'].append(f'<path d="M{n(x)} {n(cy + d * 22)} V{n(cy + d * 36)}" stroke="{INK}" stroke-width="{WIRE_W}"/>')
        self.end_mark(x, cy + d * 36, to, d == 1)
        self.label(x, cy, True, side, [self.c.name(ref)] + role, fitted)
        return cy

    def group_name(self, refs):
        values = {self.c.value(r) for r in refs}
        assert len(values) == 1, f'{refs} are drawn as one symbol but have different values {sorted(values)}'
        fits = {self.c.fitted(r) for r in refs}
        assert len(fits) == 1, f'{refs} are drawn as one symbol but are not all fitted alike'
        return [ref_list(refs), f'{len(refs)} × {values.pop()}'], fits.pop()

    def bus_two(self, refs, x, y, nets_a, nets_b, role, side, vertical=False):
        """One symbol for identical parts in every line of a bus: refs[i] joins nets_a[i] to nets_b[i]."""
        assert role, f'{refs} are drawn without a word saying what they do'
        rows, fitted = self.group_name(refs)
        for ref, a, b in zip(refs, nets_a, nets_b):
            assert self.c.nets(ref) == {a, b}, f'{ref} is on {sorted(self.c.nets(ref))}, not {a} and {b}'
            self.part(ref)
            self.terminal(ref, a, (x, y - 26) if vertical else (x - 26, y))
            self.terminal(ref, b, (x, y + 26) if vertical else (x + 26, y))
        self.body('R', x, y, vertical, fitted, big=True)
        self.label(x, y, vertical, side, rows + role, fitted, big=True)

    def bus_pull(self, refs, x, y, nets, to, role, side, family, lead=20, mark=True):
        """One symbol for identical parts hanging from several lines of a bus: refs[i] joins nets[i] to `to`.
        With mark=False no rail mark is drawn: the caller brings the rail's own line to the returned point."""
        assert role, f'{refs} are drawn without a word saying what they do'
        rows, fitted = (self.group_name(refs) if len(refs) > 1 else ([self.c.name(refs[0])], self.c.fitted(refs[0])))
        d = 1 if to == 'GND' else -1
        cy = y + d * (lead + 22)
        self.line([(x, y), (x, cy - d * 22)], nets, 'wire', BUS[family][0], 4.0)
        kinds = {self.kind(r) for r in refs}
        self.body(kinds.pop(), x, cy, True, fitted)
        for ref, net in zip(refs, nets):
            assert self.c.nets(ref) == {net, to}, f'{ref} is on {sorted(self.c.nets(ref))}, not {net} and {to}'
            self.part(ref)
            self.terminal(ref, net, (x, cy - d * 22))
            self.terminal(ref, to, (x, cy + d * 22))
            if mark:
                self.marks.add((ref, to))
        if mark:
            self.layers['wire'].append(f'<path d="M{n(x)} {n(cy + d * 22)} V{n(cy + d * 36)}" stroke="{INK}" stroke-width="{WIRE_W}"/>')
            self.end_mark(x, cy + d * 36, to, d == 1)
        self.label(x, cy, True, side, rows + role, fitted)
        return (x, cy + d * 22)

    def tp(self, nets, x, y, d, short=None):
        """The tick for the test pad or pads on these nets, at (x, y) on the line, pointing up, down, left or right."""
        nets = [nets] if isinstance(nets, str) else nets
        self.tick_at.append((list(nets), (x, y)))
        rows = []
        for net in nets:
            pads = self.c.test_pads(net)
            assert pads, f'a test-pad tick is drawn on {net}, which has no test pad'
            for ref in pads:
                self.ticks[ref] = self.ticks.get(ref, 0) + 1
                rows.append(ref + (' ' + short[net] if short else ''))
        rows.sort()
        dx, dy = {'u': (0, -1), 'd': (0, 1), 'l': (-1, 0), 'r': (1, 0)}[d]
        ex, ey = x + dx * 15, y + dy * 15
        self.layers['dot'].append(f'<path d="M{n(x)} {n(y)} L{n(ex)} {n(ey)}" stroke="{INK}" stroke-width="2.2"/>')
        self.layers['dot'].append(f'<rect x="{n(ex - 5)}" y="{n(ey - 5)}" width="10" height="10" fill="{INK}"/>')
        self.bodies.append((ex - 5, ey - 5, ex + 5, ey + 5))
        step = FS + 2
        if d == 'u':
            self.lines(ex, ey - 10 - (len(rows) - 1) * step, rows, anchor='middle', step=step)
        elif d == 'd':
            self.lines(ex, ey + 22, rows, anchor='middle', step=step)
        elif d == 'r':
            self.lines(ex + 11, ey + 6 - (len(rows) - 1) * step / 2, rows, step=step)
        else:
            self.lines(ex - 11, ey + 6 - (len(rows) - 1) * step / 2, rows, anchor='end', step=step)

    # -- blocks -------------------------------------------------------------------------------------------
    def title(self, ref):
        """A block's heading: the reference and the value, as the circuit file has them."""
        return self.c.name(ref)

    def block(self, refs, x, y, w, h, rows, at=None, big=False):
        """A block for one or more parts. rows: (text, bold) lines, centred on at = (x, first baseline)."""
        fitted = any(self.c.fitted(r) or self.c.is_bare_pad(r) for r in refs)
        for ref in refs:
            self.part(ref)
        colour = INK if fitted else GREY
        dash = '' if fitted else ' stroke-dasharray="9 6"'
        self.layers['block'].append(f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" rx="7" fill="{PAPER}" stroke="{colour}" stroke-width="{3 if big else 2.4}"{dash}/>')
        self.blocks.append((x, y, x + w, y + h))
        cx, ty = at or (x + w / 2, y + 26)
        if not fitted:
            rows = rows + [('(not fitted)', False)]
        for row, bold in rows:
            size = (30 if big else 20) if bold else FS
            ty += 0 if row is rows[0][0] else size + (6 if big else 3)
            self.text(cx, ty, row, size, 'middle', bold, fill=colour)
        self.block_list.append(Block(self, refs, x, y, w, h))
        return self.block_list[-1]

    def off_board(self, x, y, w, h, rows):
        self.layers['block'].append(f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" rx="7" fill="none" stroke="{INK}" stroke-width="2.2" stroke-dasharray="2 5"/>')
        self.blocks.append((x, y, x + w, y + h))
        self.offboard.append(' '.join(rows))
        self.lines(x + w / 2, y + 25, rows, anchor='middle')

    def decoupling(self, refs, width):
        """The note that counts a block's decoupling capacitors, wrapped to `width`."""
        mine = sorted((r for r in self.c.parts if self.c.is_decoupling(r) and self.c.owner(r) in refs), key=ref_key)
        rows = []
        for fitted in (True, False):
            values = [self.c.value(r) for r in mine if self.c.fitted(r) == fitted]
            if not values:
                continue
            counts = ', '.join(f'{values.count(v)} × {v}' for v in dict.fromkeys(values))
            words = f'+ {counts} decoupling' + ('' if fitted else ' (not fitted)')
            row = ''
            for word in re.findall(r'\d+ × \S+|\(not fitted\)|\S+', words):
                if row and text_width(row + ' ' + word, FS) > width:
                    rows.append(row)
                    row = word
                else:
                    row = (row + ' ' + word).strip()
            rows.append(row)
        if self.record:
            for ref in mine:
                self.counted[ref] = self.counted.get(ref, 0) + 1
        return rows

    def svg(self):
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Helvetica, Arial, sans-serif">',
               f'<rect width="{W}" height="{H}" fill="{BG}"/>']
        for layer in LAYERS:
            out.extend(self.layers[layer])
        out.append('</svg>')
        return '\n'.join(out) + '\n'


# ---------------------------------------------------------------------------------------------------------
# The layout. Coordinates are sheet units; a function per region.
# ---------------------------------------------------------------------------------------------------------
X_VLATCH, X_VCELL, X_3V3 = 52, 82, 112        # the three rails that run down the left edge
Y_3V3, Y_VCELL, Y_VLATCH = 2992, 3026, 3060   # and along the bottom
TRUNK = 1040                                  # the 3.3 V rail under the power strip
PY = 340                                      # the power strip's main line: cell, latch, regulator, supervisor
X_SPARE = 3165                                # the enable net and the spare pad's line, down the right edge
MOD = (1400, 1150, 640, 1280)                 # the module block
# Where the lines between the power strip and the module's top edge run.
X_HOLD, X_SENSE, X_MOD33, X_EN = 1500, 1620, 1790, 1975


def draw_power(s):
    c = s.c
    # The cell and its pads; the charge pads.
    s.off_board(150, 176, 260, 64, ['Li-po cell pack (off-board),', 'wires soldered to the pads'])
    for x in (230, 330):
        s.stroke([(x, 240), (x, 268)], INK, 2.2, 'wire', dash='2 5', halo=False)
    cell = s.block(['J101', 'J102'], 150, 268, 260, 132, [(c.name('J101'), True), (c.name('J102') + ' (ground)', True), ('solder pads for the cell', False)])
    p_cell = cell.pin('r', PY + 36, 'VCELL', text=c.value('J101'))
    charge = s.block(['J103', 'J104'], 150, 440, 260, 132, [(c.name('J103'), True), (c.name('J104') + ' (ground)', True), ('bare pads for a charger', False)])
    p_charge = charge.pin('r', 548, 'VCELL', ref='J103', text=c.value('J103'))
    s.wire('VCELL', [p_cell, (450, PY + 36), (450, PY)])
    s.wire('VCELL', [(450, 548), p_charge])
    s.wire('VCELL', [(450, PY + 36), (450, 548)])
    s.pull('D101', 450, 548, 'VCELL', 'GND', ['ESD clamp'], 'r', lead=24)
    # Raw cell to the latch FET, and round the top to the left edge.
    q101 = s.block(['Q101'], 830, PY - 90, 220, 140, [(s.title('Q101'), True), ('latch P-FET', False)])
    p_s, p_d, p_g = q101.pin('l', PY, 'VCELL'), q101.pin('r', PY, 'VLATCH'), q101.pin('b', 940, 'LATCH_GATE')
    s.wire('VCELL', [(450, PY), p_s], a1=True)
    s.wire('VCELL', [(450, PY), (450, 150), (X_VCELL, 150), (X_VCELL, Y_VCELL)])
    s.nl('VCELL', 470, PY - 12)
    s.nl('VCELL', 130, 142)
    # The latch: gate network, shutter switch, HOLD FET.
    gy = PY + 150
    s.bridge('R101', 600, PY, gy, 'VCELL', 'LATCH_GATE', ['gate to source'], 'l')
    s.bridge('C101', 720, PY, gy, 'VCELL', 'LATCH_GATE', ['gate to source'], 'r')
    s.wire('LATCH_GATE', [(600, gy), (1150, gy)])
    s.wire('LATCH_GATE', [p_g, (940, gy)])
    s.nl('LATCH_GATE', 790, gy - 9)
    s.tp('LATCH_GATE', 880, gy, 'd')
    s.wire('VLATCH', [p_d, (1870, PY)], a1=True)
    s.bridge('C102', 1150, PY, gy, 'VLATCH', 'LATCH_GATE', ['gate to drain,', 'soft start'], 'r')
    s.wire('VLATCH', [(1090, PY), (1090, 122), (X_VLATCH, 122), (X_VLATCH, Y_VLATCH)])
    s.nl('VLATCH', 1210, PY - 12)
    s.nl('VLATCH', 130, 114)
    s.tp('VLATCH', 1320, PY, 'u')
    sw = s.block(['SW101'], 540, 640, 300, 130, [(s.title('SW101'), True), ('shutter switch (SPDT)', False)], at=(690, 694))
    p_no, p_com, p_nc = sw.pin('t', 660, 'SHUTTER_NO'), sw.pin('b', 620, 'SHUTTER_COM'), sw.pin('b', 760, 'SHUTTER_NC')
    s.two('R102', 660, gy + 50, 'LATCH_GATE', 'SHUTTER_NO', ['shutter to gate'], 'r', vertical=True)
    s.wire('LATCH_GATE', [(660, gy), (660, gy + 28)])
    s.wire('SHUTTER_NO', [(660, gy + 72), p_no])
    s.nl('SHUTTER_NO', 675, 622)
    s.wire('SHUTTER_COM', [p_com, (620, 800)])
    s.pull('C103', 620, 800, 'SHUTTER_COM', 'GND', ['trigger', 'capacitor'], 'l', lead=14)
    s.tp('SHUTTER_COM', 620, 786, 'r')
    s.nl('SHUTTER_COM', 608, 792, 'end')
    s.wire('SHUTTER_NC', [p_nc, (760, 800)])
    s.pull('R104', 760, 800, 'SHUTTER_NC', 'GND', ['resets the', 'capacitor'], 'r', lead=14)
    s.nl('SHUTTER_NC', 775, 794)
    q102 = s.block(['Q102'], 920, 640, 220, 130, [(s.title('Q102'), True), ('HOLD N-FET', False)], at=(1030, 694))
    p_fd, p_fg = q102.pin('t', 1020, 'FORCE_ON'), q102.pin('r', 745, 'HOLD')
    s.two('R103', 1020, gy + 50, 'LATCH_GATE', 'FORCE_ON', ['HOLD to gate'], 'r', vertical=True)
    s.wire('LATCH_GATE', [(1020, gy), (1020, gy + 28)])
    s.wire('FORCE_ON', [(1020, gy + 72), p_fd])
    s.nl('FORCE_ON', 1035, 622)
    s.tp('FORCE_ON', 1020, 600, 'l')
    s.wire('HOLD', [p_fg, (1348, 745)], a0=True)
    s.nl('HOLD', 1228, 737)
    s.tp('HOLD', 1170, 745, 'u')
    s.pull('R105', 1200, 745, 'HOLD', 'GND', ['pull-down'], 'r')
    s.two('R106', 1370, 745, 'HOLD', 'HOLD_M', ['series'], 'a')
    s.wire('HOLD_M', [(1392, 745), (X_HOLD, 745), (X_HOLD, MOD[1])])
    s.nl('HOLD_M', X_HOLD + 12, 900)
    # Cell sense.
    s.bridge('R113', X_SENSE, PY, 440, 'VLATCH', 'CELL_SENSE', ['cell-sense divider'], 'l')
    s.wire('CELL_SENSE', [(1380, 440), (X_SENSE, 440)])
    s.pull('C110', 1380, 440, 'CELL_SENSE', 'GND', ['filter'], 'l')
    s.pull('R114', 1510, 440, 'CELL_SENSE', 'GND', ['bottom'], 'l')
    s.wire('CELL_SENSE', [(X_SENSE, 440), (X_SENSE, MOD[1])], a1=True)
    s.nl('CELL_SENSE', X_SENSE + 12, 900)
    # The 3.3 V buck-boost.
    u101 = s.block(['U101'], 1870, PY - 110, 280, 250, [(s.title('U101'), True), ('3.3 V buck-boost', False)], at=(2010, PY - 48))
    s.lines(2010, PY + 46, s.decoupling(['U101'], 200), anchor='middle')
    u101.pin('l', PY, 'VLATCH')
    p_en, p_out, p_fb = u101.pin('l', PY + 104, 'REG_EN'), u101.pin('r', PY, '3V3'), u101.pin('r', PY + 90, 'REG_FB')
    p_l1, p_l2, p_pg = u101.pin('t', 1940, 'REG_L1'), u101.pin('t', 2080, 'REG_L2'), u101.pin('b', 2010, 'REG_PG')
    s.two('L101', 2010, 190, 'REG_L1', 'REG_L2', ['coil'], 'a')
    s.wire('REG_L1', [p_l1, (1940, 190), (1988, 190)])
    s.wire('REG_L2', [(2032, 190), (2080, 190), p_l2])
    s.nl('REG_L1', 1930, 216, 'end')
    s.nl('REG_L2', 2090, 216)
    s.bridge('R109', 1750, PY, PY + 104, 'VLATCH', 'REG_EN', ['top'], 'r')
    s.wire('REG_EN', [(1750, PY + 104), p_en], a1=True)
    s.nl('REG_EN', 1766, PY + 96)
    s.pull('R110', 1750, PY + 104, 'REG_EN', 'GND', ['bottom'], 'r')
    s.lines(1732, PY + 48, ['enable', 'divider'], anchor='end')
    s.wire('3V3', [p_out, (2610, PY)], a1=True)
    s.bridge('R107', 2280, PY, PY + 90, '3V3', 'REG_FB', ['feedback, top'], 'r')
    s.wire('REG_FB', [(2280, PY + 90), p_fb], a1=True)
    s.nl('REG_FB', 2160, PY + 82)
    s.pull('R108', 2280, PY + 90, 'REG_FB', 'GND', ['feedback, bottom'], 'r')
    s.nl('3V3', 2165, PY - 12)
    s.tp('3V3', 2400, PY, 'u')
    s.wire('3V3', [(2520, PY), (2520, TRUNK)])
    # The alternate regulator, not fitted.
    u103 = s.block(['U103'], 1870, 610, 280, 240, [(s.title('U103'), True), ('alternate 3.3 V buck', False)])
    s.lines(2010, 808, s.decoupling(['U103'], 250), anchor='middle', fill=GREY)
    p_vin, p_aen = u103.pin('l', 720, 'VLATCH', pads=['6']), u103.pin('l', 760, 'VLATCH', pads=['1'])
    p_sw, p_afb = u103.pin('r', 720, 'REG_ALT_SW'), u103.pin('r', 778, 'REG_ALT_FB')
    s.wire('VLATCH', [(1668, PY), (1668, 760), p_aen])
    s.wire('VLATCH', [(1668, 720), p_vin])
    s.two('L102', 2240, 720, 'REG_ALT_SW', '3V3', ['coil'], 'a')
    s.wire('REG_ALT_SW', [p_sw, (2218, 720)])
    s.wire('3V3', [(2262, 720), (2520, 720)])
    s.bridge('C114', 2330, 720, 870, '3V3', 'REG_ALT_FB', ['feed-forward'], 'l')
    s.bridge('R115', 2400, 720, 870, '3V3', 'REG_ALT_FB', ['feedback'], 'r')
    s.wire('REG_ALT_FB', [p_afb, (2190, 778), (2190, 870), (2400, 870)])
    s.pull('R116', 2400, 870, 'REG_ALT_FB', 'GND', ['feedback'], 'r')
    s.nl('REG_ALT_FB', 2160, 893)
    s.nl('REG_ALT_SW', 2160, 745)
    # The supervisor and the enable net.
    u102 = s.block(['U102'], 2610, PY - 80, 230, 140, [(s.title('U102'), True), ('reset supervisor', False)])
    s.lines(2725, PY + 44, s.decoupling(['U102'], 215), anchor='middle')
    u102.pin('l', PY, '3V3')
    p_rst = u102.pin('r', PY, 'EN')
    s.wire('EN', [p_rst, (X_SPARE, PY), (X_SPARE, 980), (X_EN, 980), (X_EN, MOD[1])], a1=True)
    s.nl('EN', 2850, PY - 9)
    s.pull('R112', 2895, PY, 'EN', '3V3', ['pull-up'], 'r')
    s.pull('C108', 2895, PY, 'EN', 'GND', ['enable delay'], 'r')
    s.pull('C109', 3050, PY, 'EN', 'GND', ['alternative'], 'r')
    s.tp('EN', 3110, PY, 'u')
    s.wire('REG_PG', [p_pg, (2010, 560), (2738, 560)])
    s.nl('REG_PG', 2026, 552)
    s.two('LK101', 2760, 560, 'REG_PG', 'EN', ['power-good to enable'], 'b')
    s.wire('EN', [(2782, 560), (X_SPARE, 560)])
    s.nl('EN', 2600, 971)
    # The 3.3 V rail under the strip, and its bleed position.
    s.wire('3V3', [(2520, TRUNK), (X_3V3, TRUNK), (X_3V3, Y_3V3)])
    s.nl('3V3', 130, TRUNK - 10)
    s.pull('R111', 900, TRUNK, '3V3', 'GND', ['bleed'], 'r')
    s.wire('3V3', [(X_MOD33, TRUNK), (X_MOD33, MOD[1])], a1=True)


def draw_module(s):
    """The module, its pads grouped by function. Returns the point of each pad's pin, by net."""
    c = s.c
    x, y, w, h = MOD
    u = s.block(['U201'], x, y, w, h, [('U201', True), (c.value('U201'), True), ('Waveshare: ESP32-P4 with', False), ('an ESP32-C6 radio', False)], at=(x + w / 2 + 20, y + 150), big=True)
    s.lines(x + w / 2 + 20, y + 270, s.decoupling(['U201'], 250), anchor='middle')
    pads = c.parts['U201']['pins']
    s.lines(x + w / 2 + 20, y + 400, [f'{len(pads)} pads: {sum(1 for q in pads if q["net"] == "GND")} are ground and',
                                      f'{sum(1 for q in pads if not q["net"])} are not connected;', 'the rest are shown'], anchor='middle', italic=True)
    pin = {}

    def rows(side, group, first, nets, step=32):
        s.text(x + 10 if side == 'l' else x + w - 10, first - 24, group, anchor='start' if side == 'l' else 'end', italic=True)
        for i, net in enumerate(nets):
            pin[net] = u.pin(side, first + i * step, net)

    pin['HOLD_M'] = u.pin('t', X_HOLD, 'HOLD_M')
    pin['CELL_SENSE'] = u.pin('t', X_SENSE, 'CELL_SENSE')
    pin['3V3'] = u.pin('t', X_MOD33, '3V3')
    pin['EN'] = u.pin('t', X_EN, 'EN')
    rows('l', 'camera control: the 1.8 V bank', 1250, ['VO4'])
    rows('l', '', 1330, ['CAM_SCL', 'CAM_SDA'])
    rows('l', '', 1450, ['CAM_XSHUT_M'])
    rows('l', '', 1570, ['CAM_STROBE_M'])
    rows('l', 'camera data: CSI-2', 1750, ['CSI_D0_P', 'CSI_D0_N', 'CSI_CK_P', 'CSI_CK_N', 'CSI_D1_P', 'CSI_D1_N'])
    rows('l', 'test outputs and spare input', 1990, ['TP_GPIO4', 'TP_GPIO5', 'ADC_SPARE'])
    rows('l', 'dials (ADC)', 2200, ['DIAL_ASA', 'DIAL_EXP'])
    rows('l', 'LED gates', 2300, ['LED_R_GATE', 'LED_G_GATE', 'LED_B_GATE'])
    rows('r', 'card', 1250, ['SD_PWR_EN'])
    rows('r', '', 1470, ['SD_CD'])
    rows('r', '', 1560, ['SD_D1_M', 'SD_D0_M', 'SD_CLK_M', 'SD_CMD_M', 'SD_D3_M', 'SD_D2_M'])
    rows('r', 'radio (ESP32-C6)', 1950, ['RF_OUT'])
    rows('r', '', 2100, ['RADIO_EN'])
    rows('r', "radio chip's own pins", 2210, ['MODULE_C6_U0RXD', 'MODULE_C6_U0TXD', 'MODULE_C6_IO9'])
    for at, net in ((1470, 'IMU_INT1'), (1570, 'I2C_SCL'), (1670, 'I2C_SDA'), (1770, 'UART_TX_M'), (1870, 'BOOT'), (1970, 'UART_RX_M')):
        pin[net] = u.pin('b', at, net)
    # Pads that go to a test pad and nowhere else.
    for net in ('TP_GPIO4', 'TP_GPIO5', 'ADC_SPARE'):
        px, py = pin[net]
        s.wire(net, [(px, py), (px - 45, py)])
        s.tp(net, px - 45, py, 'l')
        s.nl(net, px - 135, py + 6, 'end')
    for net in ('MODULE_C6_U0RXD', 'MODULE_C6_U0TXD', 'MODULE_C6_IO9'):
        px, py = pin[net]
        s.wire(net, [(px, py), (px + 45, py)])
        s.tp(net, px + 45, py, 'r')
        s.nl(net, px + 135, py + 6)
    # Radio enable: a pull-down and a test pad.
    px, py = pin['RADIO_EN']
    s.wire('RADIO_EN', [(px, py), (px + 230, py)])
    s.nl('RADIO_EN', px + 10, py - 9)
    s.pull('R201', px + 150, py, 'RADIO_EN', 'GND', ['pull-down:', 'radio off'], 'r')
    s.tp('RADIO_EN', px + 230, py, 'r')
    return pin


def draw_camera(s, pin):
    c = s.c
    # Regulators and oscillator, fed from the 3.3 V rail on the left edge.
    for ref, cy, rail in (('U301', 1250, 'CAM_2V8'), ('U303', 1400, 'CAM_1V2'), ('U302', 1550, 'CAM_1V8')):
        b = s.block([ref], 150, cy - 70, 250, 120, [(s.title(ref), True), (c.parts[ref]['description'].split(',')[0], False)], at=(275, cy - 46))
        s.lines(275, cy + 38, s.decoupling([ref], 230), anchor='middle')
        s.wire('3V3', [(X_3V3, cy), b.pin('l', cy, '3V3')], a1=True)
        s.wire(rail, [b.pin('r', cy, rail), (700, cy)], a1=True)
        s.nl(rail, 415, cy - 12)
        s.tp(rail, 600, cy, 'd')
    j = s.block(['J301'], 700, 1160, 300, 810, [(s.title('J301'), True), ('camera connector', False)], at=(850, 1186))
    s.lines(850, 1958, s.decoupling(['J301'], 290), anchor='middle')
    module = re.search(r'CAM-[\w-]+', c.parts['J301']['description'])
    s.off_board(700, 2000, 300, 68, [f'camera module {module.group(0) if module else ""}'.strip(), 'on its flex (off-board)'])
    for x in (780, 920):
        s.stroke([(x, 1970), (x, 2000)], INK, 2.2, 'wire', dash='2 5', halo=False)
    j.pin('l', 1250, 'CAM_2V8')
    j.pin('l', 1400, 'CAM_1V2')
    j.pin('l', 1550, 'CAM_1V8')
    y = s.block(['Y301'], 150, 1650, 250, 180, [(s.title('Y301'), True), ('sensor clock', False), ('oscillator', False)], at=(230, 1676))
    s.lines(275, 1818, s.decoupling(['Y301'], 230), anchor='middle')
    p_vdd, p_tri, p_out = y.pin('r', 1700, 'CAM_1V8', pads=['4']), y.pin('r', 1732, 'CAM_1V8', pads=['1']), y.pin('r', 1764, 'CAM_CLK_OSC')
    s.wire('CAM_1V8', [(470, 1550), (470, 1732), p_tri], a1=True)
    s.wire('CAM_1V8', [(470, 1700), p_vdd], a1=True)
    s.two('R301', 545, 1764, 'CAM_CLK_OSC', 'CAM_CLK', ['series'], 'a')
    s.wire('CAM_CLK_OSC', [p_out, (523, 1764)])
    s.nl('CAM_CLK_OSC', 406, 1791)
    s.wire('CAM_CLK', [(567, 1764), j.pin('l', 1764, 'CAM_CLK')], a1=True)
    s.nl('CAM_CLK', 598, 1755)
    s.tp('CAM_CLK', 640, 1764, 'd')
    # Camera I2C with its pull-ups to VO4.
    i2c = ['CAM_SCL', 'CAM_SDA']
    a = s.rip([(net, j.pin('r', pin[net][1], net)) for net in i2c], 1030, 'i2c')
    b = s.rip([(net, pin[net]) for net in i2c], 1370, 'i2c')
    s.bus(i2c, [a, b], 'i2c')
    s.bl(i2c, [f'camera I2C (1.8 V), {len(i2c)} lines: SCL, SDA'], 1045, 1374)
    top = s.bus_pull(['R302', 'R303'], 1205, a[1], i2c, 'VO4', ['pull-up'], 'r', 'i2c', lead=16, mark=False)
    s.wire('VO4', [pin['VO4'], (1205, 1250), top])
    s.nl('VO4', 1340, 1241)
    s.tp('VO4', 1290, 1250, 'u')
    s.tp(i2c, 1100, a[1], 'u', short={'CAM_SCL': 'SCL', 'CAM_SDA': 'SDA'})
    # XSHUTDOWN.
    y0 = pin['CAM_XSHUT_M'][1]
    s.wire('CAM_XSHUT', [(1278, y0), j.pin('r', y0, 'CAM_XSHUT')], a1=True)
    s.two('R304', 1300, y0, 'CAM_XSHUT', 'CAM_XSHUT_M', ['series'], 'a')
    s.wire('CAM_XSHUT_M', [(1322, y0), pin['CAM_XSHUT_M']])
    s.nl('CAM_XSHUT', 1012, y0 - 9)
    s.nl('CAM_XSHUT_M', 1396, y0 + 28, 'end')
    s.tp('CAM_XSHUT', 1165, y0, 'u')
    s.pull('R305', 1050, y0, 'CAM_XSHUT', 'GND', ['pull-down'], 'r')
    # Strobe, and the sensor's GPIO0 beside it.
    y1 = pin['CAM_STROBE_M'][1]
    s.wire('CAM_STROBE', [j.pin('r', y1, 'CAM_STROBE'), (1278, y1)])
    s.two('R306', 1300, y1, 'CAM_STROBE', 'CAM_STROBE_M', ['series'], 'a')
    s.wire('CAM_STROBE_M', [(1322, y1), pin['CAM_STROBE_M']], a1=True)
    s.nl('CAM_STROBE', 1012, y1 - 9)
    s.nl('CAM_STROBE_M', 1396, y1 + 28, 'end')
    s.tp('CAM_STROBE', 1172, y1, 'u')
    s.pull('R307', 1050, y1, 'CAM_STROBE', 'GND', ['pull-down'], 'r')
    y2 = y1 + 130
    s.wire('CAM_GPIO0', [j.pin('r', y2, 'CAM_GPIO0'), (1200, y2), (1200, y2 - 33)])
    s.two('LK301', 1200, y2 - 55, 'CAM_STROBE', 'CAM_GPIO0', ['GPIO0 to strobe'], 'r', vertical=True)
    s.wire('CAM_STROBE', [(1200, y1), (1200, y2 - 77)])
    s.nl('CAM_GPIO0', 1012, y2 - 9)
    s.tp('CAM_GPIO0', 1090, y2, 'd')
    # CSI.
    csi = ['CSI_D0_P', 'CSI_D0_N', 'CSI_CK_P', 'CSI_CK_N', 'CSI_D1_P', 'CSI_D1_N']
    a = s.rip([(net, j.pin('r', pin[net][1], net)) for net in csi], 1030, 'csi')
    b = s.rip([(net, pin[net]) for net in csi], 1370, 'csi')
    s.bus(csi, [a, b], 'csi')
    s.arrow((b[0] - 6, b[1]), a, BUS['csi'][0], 20)
    s.bl(csi, [f'CSI-2, {len(csi)} lines:', 'clock + 2 data pairs'], 1048, a[1] - 35)
    # A pair is "exchanged" when the connector pin named ...P carries the net named ..._N.
    swapped = sorted({net[4:6] for net in csi if c.pads('J301', net)[0]['name'][-1] != net[-1]})
    if swapped:
        s.lines(1048, a[1] + 28, [f'{" and ".join(swapped)} pair: polarity', 'exchanged at the connector'])


def draw_card(s, pin):
    c = s.c
    # The card's power switch.
    u401 = s.block(['U401'], 2320, 1130, 290, 210, [(s.title('U401'), True), ('card power switch', False)], at=(2465, 1180))
    s.lines(2465, 1224, s.decoupling(['U401'], 250), anchor='middle')
    p_vin, p_on, p_ct = u401.pin('t', 2400, '3V3'), u401.pin('l', 1250, 'SD_PWR_EN'), u401.pin('b', 2400, 'SD_CT')
    p_out, p_qod = u401.pin('r', 1250, 'VSD'), u401.pin('r', 1290, 'SD_QOD')
    s.wire('3V3', [(2400, TRUNK), p_vin], a1=True)
    s.two('LK402', 2620, 1085, '3V3', 'VSD', ['bypass'], 'a')
    s.wire('3V3', [(2400, 1085), (2598, 1085)])
    s.wire('VSD', [(2642, 1085), (2880, 1085), (2880, 1250)])
    j = s.block(['J401'], 2830, 1400, 280, 400, [(s.title('J401'), True)], at=(2970, 1448))
    s.lines(2970, 1756, ['microSD socket'] + s.decoupling(['J401'], 260), anchor='middle')
    s.wire('VSD', [p_out, (2980, 1250), j.pin('t', 2980, 'VSD')], a1=True)
    s.nl('VSD', 2622, 1238)
    s.tp('VSD', 2980, 1330, 'r')
    s.wire('SD_QOD', [p_qod, (2718, 1290)])
    s.nl('SD_QOD', 2618, 1281)
    s.two('LK401', 2740, 1290, 'SD_QOD', 'VSD', ['discharge'], 'b')
    s.wire('VSD', [(2762, 1290), (2810, 1290), (2810, 1250)])
    s.wire('SD_PWR_EN', [pin['SD_PWR_EN'], p_on], a1=True)
    s.nl('SD_PWR_EN', 2050, 1241)
    s.pull('R401', 2240, 1250, 'SD_PWR_EN', 'GND', ['pull-down:', 'card off'], 'l')
    s.wire('SD_CT', [p_ct, (2400, 1352)])
    s.pull('C402', 2400, 1352, 'SD_CT', 'GND', ['rise time'], 'r', lead=20)
    s.nl('SD_CT', 2388, 1362, 'end')
    # Card detect.
    y = pin['SD_CD'][1]
    s.wire('SD_CD', [j.pin('l', y, 'SD_CD'), pin['SD_CD']], a1=True)
    s.nl('SD_CD', 2050, y - 9)
    s.pull('R414', 2700, y, 'SD_CD', '3V3', ['pull-up'], 'r')
    # The card bus: series resistors at the module, pull-ups to the card rail, the unfitted parts.
    at_module = ['SD_D1_M', 'SD_D0_M', 'SD_CLK_M', 'SD_CMD_M', 'SD_D3_M', 'SD_D2_M']
    series = [next(r for r in c.on_net[net] if r.startswith('R')) for net in at_module]
    at_socket = [(c.nets(r) - {net}).pop() for r, net in zip(series, at_module)]
    a = s.rip([(net, pin[net]) for net in at_module], 2070, 'sd')
    b = s.rip([(net, j.pin('l', pin[net + '_M'][1], net)) for net in at_socket], 2800, 'sd')
    y = a[1]
    s.bus(at_module, [a, (2134, y)], 'sd')
    s.bus_two(series, 2160, y, at_module, at_socket, ['series'], 'b')
    s.bus(at_socket, [(2186, y), b], 'sd')
    short = {net: net[3:] for net in at_socket}

    def names(nets):
        """'CLK CMD D0-D3' for a set of card lines."""
        words = [w for w in ('CLK', 'CMD') if 'SD_' + w in nets]
        data = sorted(short[v] for v in nets if short[v][0] == 'D')
        return ' '.join(words + ([f'{data[0]}\u2013{data[-1]}'] if len(data) > 2 else data))

    s.bl(at_module + at_socket, [f'SD 4-bit, {len(at_socket)} lines:', names(at_socket)], 2470, y + 28)
    pulled = [net for net in at_socket if any(c.nets(r) == {net, 'VSD'} and c.fitted(r) for r in c.on_net[net])]
    s.bus_pull([c.between(net, 'VSD') for net in pulled], 2240, y, pulled, 'VSD', ['pull-up: ' + names(pulled)], 'r', 'sd')
    s.bus_pull([c.between('SD_CLK', 'VSD')], 2480, y, ['SD_CLK'], 'VSD', ['pull-up: CLK'], 'r', 'sd')
    s.tp([v for v in at_socket if c.test_pads(v)], 2670, y, 'u', short=short)
    s.bus_pull([c.between('SD_CLK', 'GND')], 2300, y, ['SD_CLK'], 'GND', ['CLK tuning'], 'r', 'sd')
    u402 = s.block(['U402'], 2290, 1772, 300, 110, [(s.title('U402'), True), ('ESD array', False)], at=(2440, 1824))
    s.bus(at_socket, [(2420, y), u402.pins('t', 2420, at_socket, 'the 6 card lines, {pads} pads')], 'sd')
    # The antenna.
    px, py = pin['RF_OUT']
    ae = s.block(['AE701'], 2700, py - 60, 320, 120, [('AE701', True), (c.value('AE701'), False), ('antenna', False)], at=(2890, py - 30))
    s.wire('RF_OUT', [(px, py), (2308, py)])
    s.nl('RF_OUT', px + 10, py - 9)
    s.pull('C701', 2150, py, 'RF_OUT', 'GND', ['matching shunt'], 'r')
    s.two('R701', 2330, py, 'RF_OUT', 'ANT_FEED', ['matching series'], 'a')
    s.wire('ANT_FEED', [(2352, py), ae.pin('l', py, 'ANT_FEED')])
    s.nl('ANT_FEED', 2362, py + 24)
    s.pull('C702', 2540, py, 'ANT_FEED', 'GND', ['matching shunt'], 'r')


def draw_controls(s, pin):
    c = s.c
    # The dials.
    for ref, net, y in (('RV501', 'DIAL_ASA', pin['DIAL_ASA'][1]), ('RV502', 'DIAL_EXP', 2385)):
        b = s.block([ref], 150, y - 76, 290, 130, [(s.title(ref), True), (c.parts[ref]['description'].split(':')[0], False)])
        s.wire('3V3', [(X_3V3, y), b.pin('l', y, '3V3')], a1=True)
        p = b.pin('r', y, net)
        if y == pin[net][1]:
            s.wire(net, [p, pin[net]], a1=True)
            s.nl(net, 700, y - 9)
        else:
            s.wire(net, [p, (640, y), (640, pin[net][1]), pin[net]], a1=True)
            s.nl(net, 700, pin[net][1] + 24)
        s.pull(c.between(net, 'GND'), 490, y, net, 'GND', ['wiper filter'], 'r')
    # The LED: three gates in, a FET, a resistor and a cathode each.
    gates = ['LED_R_GATE', 'LED_G_GATE', 'LED_B_GATE']
    led = s.block(['D501'], 250, 2490, 300, 300, [(s.title('D501'), True), ('RGB status LED, common anode', False)])
    stubs = []
    for gate, y, word in zip(gates, (2580, 2660, 2740), ('red', 'green', 'blue')):
        fet = c.having('Q', gate)
        drain = (c.nets(fet) - {gate, 'GND'}).pop()
        res = next(r for r in c.on_net[drain] if r != fet)
        cathode = (c.nets(res) - {drain}).pop()
        q = s.block([fet], 830, y - 40, 200, 66, [(s.title(fet), True)], at=(930, y - 18))
        s.text(930, y + 6, word, anchor='middle')
        s.wire(cathode, [led.pin('r', y, cathode), (678, y)])
        s.nl(cathode, 560, y - 9)
        s.two(res, 700, y, cathode, drain, ['current limit'], 'b')
        s.wire(drain, [(722, y), q.pin('l', y, drain)])
        s.nl(drain, 732, y - 9)
        stubs.append((gate, q.pin('r', y, gate)))
        s.nl(gate, 1040, y - 9)
    a = s.rip([(net, pin[net]) for net in gates], 1370, 'ctl')
    b = s.rip(stubs, 1180, 'ctl')
    s.bus(gates, [a, (1180, a[1]), (1180, stubs[0][1][1])], 'ctl', a1=True)
    s.bl(gates, [f'LED gates, {len(gates)} lines'], 1194, a[1] - 14)
    s.bus_pull([c.between(net, 'GND') for net in gates], 1240, a[1], gates, 'GND', ['pull-down'], 'r', 'ctl', lead=18)
    s.wire('VLATCH', [(X_VLATCH, Y_VLATCH), (400, Y_VLATCH), led.pin('b', 400, 'VLATCH')], a1=True)
    s.nl('VLATCH', 130, Y_VLATCH - 9)


def draw_sensors(s, pin):
    c = s.c
    i2c = ['I2C_SCL', 'I2C_SDA']
    below = MOD[1] + MOD[3]
    imu = s.block(['U602'], 1430, 2620, 320, 210, [(s.title('U602'), True), ('orientation sensor', False)], at=(1650, 2646))
    s.lines(1650, 2740, s.decoupling(['U602'], 200), anchor='middle')
    rtc = s.block(['U601'], 1880, 2620, 250, 210, [(s.title('U601'), True)], at=(2005, 2646))
    s.lines(2005, 2736, ['real-time clock'] + s.decoupling(['U601'], 230), anchor='middle')
    a = s.rip([(net, pin[net]) for net in i2c], below + 40, 'i2c', axis='h')
    s.rip([(net, imu.pin('l', y, net)) for net, y in zip(i2c, (2670, 2702))], 1390, 'i2c')
    s.rip([(net, rtc.pin('l', y, net)) for net, y in zip(i2c, (2670, 2702))], 1840, 'i2c')
    s.bus(i2c, [(1390, 2670), (1390, 2570), (1840, 2570), (1840, 2670)], 'i2c')
    s.bus(i2c, [a, (a[0], 2570)], 'i2c')
    s.bl(i2c, [f'I2C (3.3 V), {len(i2c)} lines: SCL, SDA'], 1402, 2597)
    s.bus_pull([c.between(net, '3V3') for net in i2c], 1730, 2570, i2c, '3V3', ['pull-up'], 'r', 'i2c', lead=14)
    s.wire('IMU_INT1', [imu.pin('l', 2760, 'IMU_INT1'), (1350, 2760), (1350, below + 70), (1470, below + 70), pin['IMU_INT1']], a1=True)
    s.nl('IMU_INT1', 1338, 2540, 'end')
    s.wire('3V3', [(1590, Y_3V3), imu.pin('b', 1590, '3V3')], a1=True)
    s.wire('3V3', [(1920, Y_3V3), rtc.pin('b', 1920, '3V3')], a1=True)
    p_bat = rtc.pin('b', 2070, 'RTC_VBAT')
    s.wire('RTC_VBAT', [p_bat, (2070, 2896)])
    s.two('R601', 2070, 2918, 'RTC_VBAT', 'VCELL', ['series'], 'l', vertical=True)
    s.wire('VCELL', [(2070, Y_VCELL), (2070, 2940)])
    s.wire('RTC_VBAT', [(2070, 2858), (2150, 2858)])
    s.pull('C602', 2150, 2858, 'RTC_VBAT', 'GND', ['backup pin'], 'r', lead=6)
    s.nl('RTC_VBAT', 2082, 2850)
    p_evi = rtc.pin('r', 2670, 'RTC_EVI')
    s.wire('RTC_EVI', [p_evi, (2200, 2670)])
    s.nl('RTC_EVI', 2138, 2661)
    s.pull('R602', 2200, 2670, 'RTC_EVI', 'GND', ['pull-down'], 'r')


def draw_logo_pads(s, pin):
    c = s.c
    below = MOD[1] + MOD[3]
    letters = [f'{p["name"].split("_")[0]} {p["net"]}' for p in c.parts['J201']['pins']]
    j = s.block(['J201'], 2550, 2580, 390, 300, [(s.title('J201'), True), ('contact pads under the logo', False)], at=(2760, 2606))
    s.lines(2745, 2800, [' \u00b7 '.join(letters[:3]) + ' \u00b7', ' \u00b7 '.join(letters[3:5]) + ' \u00b7', ' \u00b7 '.join(letters[5:])], anchor='middle')
    # Programming: UART and BOOT as one bus from the module, split at the pads.
    prog = ['UART_TX_M', 'BOOT', 'UART_RX_M']
    s.rip([(net, pin[net]) for net in prog], below + 40, 'ctl', axis='h')
    s.bus(prog, [(pin['UART_RX_M'][0], below + 40), (2330, below + 40), (2330, 2650)], 'ctl')
    s.bl(prog, [f'UART + BOOT, {len(prog)} lines: TX, BOOT, RX'], 1990, below + 67)
    s.rip([('UART_TX_M', (2378, 2650)), ('BOOT', j.pin('l', 2710, 'BOOT')), ('UART_RX_M', (2378, 2770))], 2330, 'ctl')
    s.two('R202', 2400, 2650, 'UART_TX_M', 'UART_TX', ['series'], 'b')
    s.wire('UART_TX', [(2422, 2650), j.pin('l', 2650, 'UART_TX')], a1=True)
    s.nl('UART_TX', 2434, 2641)
    s.two('R203', 2400, 2770, 'UART_RX_M', 'UART_RX', ['series'], 'b')
    s.wire('UART_RX', [(2422, 2770), j.pin('l', 2770, 'UART_RX')])
    s.nl('UART_RX', 2434, 2761)
    s.arrow((2336, 2770), (2378, 2770), INK, 13)
    s.arrow((2336, 2710), (2378, 2710), INK, 13)
    s.nl('BOOT', 2484, 2701)
    s.bus_pull(['R204'], 2150, below + 40, ['BOOT'], '3V3', ['pull-up on BOOT'], 'r', 'ctl', lead=6)
    # 3.3 V in from the fixture, the charging pad, the spare pad.
    s.wire('3V3', [(X_3V3, Y_3V3), (2640, Y_3V3), j.pin('b', 2640, '3V3')])
    s.nl('3V3', 130, Y_3V3 - 9)
    p_bat = j.pin('b', 2790, 'LOGO_BAT')
    s.wire('LOGO_BAT', [p_bat, (2790, 2932)])
    s.nl('LOGO_BAT', 2802, 2914)
    s.two('LK201', 2790, 2954, 'LOGO_BAT', 'VCELL', ['charging link'], 'r', vertical=True)
    s.wire('VCELL', [(X_VCELL, Y_VCELL), (2790, Y_VCELL), (2790, 2976)])
    s.nl('VCELL', 130, Y_VCELL - 9)
    s.two('LK202', X_SPARE, 1040, 'EN', 'LOGO_SPARE', ['reset to the', 'spare pad'], 'l', vertical=True)
    s.wire('EN', [(X_SPARE, 980), (X_SPARE, 1018)])
    s.wire('LOGO_SPARE', [(X_SPARE, 1062), (X_SPARE, 2710), j.pin('r', 2710, 'LOGO_SPARE')])
    s.nl('LOGO_SPARE', X_SPARE - 12, 2300, 'end')
    # The three rails on the left edge carry no name on the way down: say which is which.
    for y in (1105, 2090):
        s.text(X_3V3 + 14, y, 'left to right: VLATCH, VCELL, 3V3', italic=True)


def draw_legend(s):
    s.record, s.ground_colour = False, PAPER
    x0, y0 = 40, 3130
    s.layers['back'].append(f'<rect x="{x0}" y="{y0}" width="{W - 80}" height="{H - y0 - 30}" rx="8" fill="{PAPER}" stroke="{GREY}" stroke-width="1.5"/>')
    s.text(x0 + 20, y0 + 34, 'Legend', 22, bold=True)
    # Blocks.
    y = y0 + 70
    for i, (dash, words) in enumerate((('', 'part on the board'), ('9 6', 'footprint with no part (not fitted)'), ('2 5', 'not a board part (off-board)'))):
        s.layers['block'].append(f'<rect x="{x0 + 20}" y="{y + i * 44 - 16}" width="60" height="30" rx="6" fill="{PAPER if i < 2 else "none"}" stroke="{GREY if i == 1 else INK}" stroke-width="2.4"{f" stroke-dasharray={chr(34)}{dash}{chr(34)}" if dash else ""}/>')
        s.text(x0 + 94, y + i * 44 + 6, words)
    # Lines.
    x = x0 + 430
    s.stroke([(x, y), (x + 70, y)], INK, WIRE_W, 'wire')
    s.arrow((x + 70, y), (x, y), INK, 13)
    s.text(x + 84, y + 6, 'one signal; the arrow shows who drives whom')
    s.stroke([(x, y + 44), (x + 70, y + 44)], BUS['sd'][0], BUS_W, 'bus')
    s.text(x + 84, y + 50, 'bus: several related lines, named beside it')
    s.stroke([(x, y + 88), (x + 70, y + 88)], RAILS['3V3'][0], RAIL_W, 'rail')
    s.text(x + 84, y + 94, 'supply rail (ground is not drawn)')
    s.stroke([(x, y + 132), (x + 70, y + 132)], INK, WIRE_W, 'wire')
    s.stroke([(x + 35, y + 132), (x + 35, y + 150)], INK, WIRE_W, 'wire')
    s.layers['dot'].append(f'<circle cx="{x + 35}" cy="{y + 132}" r="5" fill="{INK}"/>')
    s.text(x + 84, y + 138, 'a dot joins lines; lines that cross without one do not touch')
    # Symbols.
    x = x0 + 1010
    for i, (kind, fitted, words) in enumerate((('R', True, 'resistor in the line, or as a stub to a rail mark (pull-up) or a ground mark (pull-down)'),
                                               ('C', True, 'capacitor (decoupling capacitors are not drawn: each block counts its own)'),
                                               ('LK', True, '0 ohm link'), ('L', True, 'coil'),
                                               ('R', False, 'dashed and grey: the footprint is there but the part is not fitted'))):
        s.stroke([(x, y + i * 40), (x + 70, y + i * 40)], INK if fitted else GREY, WIRE_W, 'wire')
        s.body(kind, x + 35, y + i * 40, False, fitted)
        s.text(x + 84, y + i * 40 + 6, words)
    x = x0 + 1840
    s.ground(x + 20, y - 6)
    s.text(x + 50, y + 6, 'ground')
    s.layers['symbol'].append(f'<path d="M{x + 6} {y + 40} H{x + 34}" stroke="{RAILS["3V3"][0]}" stroke-width="6"/>')
    s.text(x + 50, y + 46, 'a rail, by name')
    s.layers['dot'].append(f'<path d="M{x + 8} {y + 80} H{x + 23}" stroke="{INK}" stroke-width="2.2"/><rect x="{x + 18}" y="{y + 75}" width="10" height="10" fill="{INK}"/>')
    s.text(x + 50, y + 86, 'TPnnn: a test pad on this line')
    s.stroke([(x, y + 120), (x + 34, y + 120)], BUS['ctl'][0], BUS_W, 'bus')
    s.stroke([(x + 17, y + 120), (x + 17, y + 132)], BUS['ctl'][0], 4, 'wire')
    s.body('R', x + 17, y + 154, True)
    s.text(x + 50, y + 146, 'one symbol on a bus: the same')
    s.text(x + 50, y + 167, 'part on each line it names')
    # Colours.
    x = x0 + 2180
    s.text(x, y - 26, 'Supply rails, and the part that makes each', bold=True)
    for i, (rail, (colour, words)) in enumerate(RAILS.items()):
        cx, cy = x + (i // 4) * 390, y + (i % 4) * 26
        s.layers['rail'].append(f'<path d="M{cx} {cy} H{cx + 46}" stroke="{colour}" stroke-width="{RAIL_W}"/>')
        s.text(cx + 56, cy + 6, f'{rail}: {words} ({s.c.source(rail)})')
    s.text(x, y + 124, 'Buses', bold=True)
    for i, (colour, words) in enumerate(BUS.values()):
        cx, cy = x + (i // 2) * 390, y + 150 + (i % 2) * 26
        s.layers['bus'].append(f'<path d="M{cx} {cy} H{cx + 46}" stroke="{colour}" stroke-width="{BUS_W}"/>')
        s.text(cx + 56, cy + 6, words)
    s.record, s.ground_colour = True, BG


# ---------------------------------------------------------------------------------------------------------
# The checks.
# ---------------------------------------------------------------------------------------------------------
def on_segment(p, seg, tol=0.01):
    (ax, ay), (bx, by) = seg['a'], seg['b']
    return min(ax, bx) - tol <= p[0] <= max(ax, bx) + tol and min(ay, by) - tol <= p[1] <= max(ay, by) + tol


def is_end(p, seg):
    return p == seg['a'] or p == seg['b']


def meeting(s1, s2):
    """The point where two orthogonal segments meet, or None. Collinear overlaps return an end point."""
    v1, v2 = s1['a'][0] == s1['b'][0], s2['a'][0] == s2['b'][0]
    if v1 != v2:
        p = (s1['a'][0], s2['a'][1]) if v1 else (s2['a'][0], s1['a'][1])
        return p if on_segment(p, s1) and on_segment(p, s2) else None
    for p in (s1['a'], s1['b']):
        if on_segment(p, s2):
            return p
    for p in (s2['a'], s2['b']):
        if on_segment(p, s1):
            return p
    return None


def join_dots(s):
    """Draw a dot wherever three or more ends of one net meet, and report lines of different nets that touch.
    Returns the number of plain crossings."""
    meet, crossings = {}, 0                    # point -> the segments of one net that meet there
    segs = s.segs
    for i, a in enumerate(segs):
        for b in segs[i + 1:]:
            p = meeting(a, b)
            if p is None:
                continue
            if a['nets'] & b['nets']:
                if 'bar' not in (a['kind'], b['kind']):          # lines simply end on a collector bar
                    meet.setdefault(p, set()).update((a['id'], b['id']))
            elif is_end(p, a) or is_end(p, b) or (a['a'][0] == a['b'][0]) == (b['a'][0] == b['b'][0]):
                s.problems.append(f'lines of {sorted(a["nets"])} and {sorted(b["nets"])} touch at {p}')
            else:
                crossings += 1
    for p, ids in meet.items():
        arms = sum(1 if is_end(p, segs[i]) else 2 for i in ids)
        widest = max((segs[i] for i in ids), key=lambda g: g['w'])
        dot = 5 if widest['w'] <= WIRE_W else 6.5 if widest['w'] <= RAIL_W else 9
        r = dot if arms >= 3 else widest['w'] / 2              # a dot on a join; a patch on a plain corner
        s.layers['dot'].append(f'<circle cx="{n(p[0])}" cy="{n(p[1])}" r="{n(r)}" fill="{widest["colour"]}"/>')
    return crossings


def check(s):
    c, bad = s.c, s.problems
    # Parts: each one drawn, counted or ticked exactly once.
    for ref in sorted(c.parts, key=ref_key):
        drawn = s.drawn.get(ref, 0)
        if c.is_test_pad(ref):
            want = 0 if c.is_ground_only(ref) else 1
            if s.ticks.get(ref, 0) != want or drawn:
                bad.append(f'test pad {ref} has {s.ticks.get(ref, 0)} ticks, wanted {want}')
        elif c.is_decoupling(ref):
            if s.counted.get(ref, 0) != 1 or drawn:
                bad.append(f'decoupling capacitor {ref} is counted {s.counted.get(ref, 0)} times and drawn {drawn} times')
        elif c.is_ground_only(ref):
            if drawn > 1:
                bad.append(f'{ref} is drawn {drawn} times')
        elif drawn != 1:
            bad.append(f'{ref} ({c.parts[ref]["value"]}) is drawn {drawn} times, wanted once')
    # Pins: every connected pin of a drawn part is on the sheet, on its own net.
    for ref in s.drawn:
        for net in c.nets(ref):
            two_pin = len([p for p in c.parts[ref]['pins'] if p['net']]) == 2
            if (net != 'GND' or (two_pin and not c.is_ground_only(ref) and ref[0] != 'J' and not ref.startswith('AE'))) and (ref, net) not in s.terms:
                bad.append(f'{ref} has a pin on {net} that is not drawn')
    # Nets: the lines of each net join everything drawn on it, and each drawn net has a label.
    nets = {net for seg in s.segs for net in seg['nets']} | {net for _, net in s.terms}
    for net in sorted(nets - {'GND'}):
        segs = [g for g in s.segs if net in g['nets']]
        points = [(ref, p) for (ref, m), pts in s.terms.items() if m == net and (ref, m) not in s.marks for p in pts]
        nodes = [('seg', g) for g in segs] + [('pin', p) for p in points]
        group = list(range(len(nodes)))

        def find(i):
            while group[i] != i:
                group[i] = group[group[i]]
                i = group[i]
            return i

        for i, (ka, a) in enumerate(nodes):
            for k, (kb, b) in enumerate(nodes[i + 1:], i + 1):
                if ka == 'seg' and kb == 'seg':
                    joined = meeting(a, b) is not None
                elif ka == 'seg':
                    joined = on_segment(b[1], a)
                else:
                    joined = a[1] == b[1]
                if joined:
                    group[find(i)] = find(k)
        if len({find(i) for i in range(len(nodes))}) > 1:
            loose = [f'{b[0]} at {b[1]}' for i, (k, b) in enumerate(nodes) if k == 'pin' and find(i) != find(0)]
            bad.append(f'{net} is drawn in pieces that do not join' + (': ' + ', '.join(loose) if loose else ''))
        if segs and net not in s.labelled:
            bad.append(f'{net} is drawn without a label')
        on_sheet = {ref for ref in c.on_net[net] if ref in s.drawn}
        if len(on_sheet) >= 2 and not segs and len({p for _, p in points}) > 1:
            bad.append(f'{net} joins {sorted(on_sheet)} but no line is drawn for it')
    # Test-pad ticks: each one stands on a line of the net it names.
    for tick_nets, p in s.tick_at:
        for net in tick_nets:
            if not any(net in g['nets'] and on_segment(p, g) for g in s.segs):
                bad.append(f'the test-pad tick for {net} at {p} is not on a line of {net}')
    # Line labels: each name is nearer its own line than any other net's line, and close to it. A name set in
    # line with the end of its own line (as beside a test-pad tick) counts as beside it.
    def gap(box, g, own=False):
        x0, y0, x1, y1 = box[:4]
        (ax, ay), (bx, by) = g['a'], g['b']
        dx = max(x0 - max(ax, bx), min(ax, bx) - x1, 0)
        dy = max(y0 - max(ay, by), min(ay, by) - y1, 0)
        if own and ay == by and y0 <= ay <= y1:
            dx /= 4
        return (dx * dx + dy * dy) ** 0.5

    for label_nets, box in s.label_at:
        mine = min((gap(box, g, True) for g in s.segs if g['nets'] & set(label_nets)), default=None)
        where = f'"{box[4]}" at ({box[0]:.0f}, {box[3]:.0f})'
        if mine is None:
            bad.append(f'the label {where} names a net with no line')
            continue
        other = min(((gap(box, g), sorted(g['nets'])[0]) for g in s.segs if not g['nets'] & set(label_nets)), default=(1e9, ''))
        if other[0] < mine - 0.5:               # level is allowed: a name under a series part spans both its lines
            bad.append(f'the label {where} is {mine:.0f} from its own line but {other[0]:.0f} from the line of {other[1]}')
        elif mine > 30:
            bad.append(f'the label {where} is {mine:.0f} from its own line')
    # Text: nothing overlaps, nothing is too small, nothing leaves the sheet.
    for i, (x0, y0, x1, y1, words, size) in enumerate(s.texts):
        where = f'"{words}" at ({x0:.0f}, {y1:.0f})'
        if size < FS:
            bad.append(f'text {where} is smaller than {FS}')
        if x0 < 4 or y0 < 4 or x1 > W - 4 or y1 > H - 4:
            bad.append(f'text {where} leaves the sheet')
        for u0, v0, u1, v1, other, _ in s.texts[i + 1:]:
            if x0 < u1 - 1 and u0 < x1 - 1 and y0 < v1 - 1 and v0 < y1 - 1:
                bad.append(f'text {where} overlaps "{other}"')
            elif x0 < u1 + TEXT_GAP and u0 < x1 + TEXT_GAP and y0 < v1 + TEXT_GAP and v0 < y1 + TEXT_GAP:
                bad.append(f'text {where} is closer than {TEXT_GAP} to "{other}"')
        for g in s.segs:
            (ax, ay), (bx, by), half = g['a'], g['b'], g['w'] / 2
            if x0 < max(ax, bx) + half and min(ax, bx) - half < x1 and y0 + 1 < max(ay, by) + half and min(ay, by) - half < y1 - 1:
                bad.append(f'the line of {sorted(g["nets"])[0]} runs through text {where}')
        for u0, v0, u1, v1 in s.bodies:
            if x0 < u1 and u0 < x1 and y0 + 1 < v1 and v0 < y1 - 1:
                bad.append(f'text {where} overlaps a symbol at ({u0:.0f}, {v0:.0f})')
        for u0, v0, u1, v1 in s.blocks:
            inside = x0 >= u0 + 2 and x1 <= u1 - 2 and y0 >= v0 and y1 <= v1
            outside = x1 <= u0 - 1 or x0 >= u1 + 1 or y1 <= v0 - 1 or y0 >= v1 + 1
            if not inside and not outside:
                bad.append(f'text {where} lies across the edge of the block at ({u0}, {v0})')
    # Lines: none through a block or a symbol.
    for g in s.segs:
        (ax, ay), (bx, by) = g['a'], g['b']
        for kind, rects, m in (('block', s.blocks, 3), ('symbol', s.bodies, 3)):
            for u0, v0, u1, v1 in rects:
                if u1 - u0 <= 2 * m or v1 - v0 <= 2 * m:
                    continue
                if min(ax, bx) < u1 - m and u0 + m < max(ax, bx) + 0.01 and min(ay, by) < v1 - m and v0 + m < max(ay, by) + 0.01:
                    bad.append(f'the line of {sorted(g["nets"])[0]} from {g["a"]} to {g["b"]} runs through a {kind} at ({u0:.0f}, {v0:.0f})')


def draw(circuit):
    s = Sheet(circuit)
    s.text(40, 62, 'ESP32-P4 beta board: block diagram', 38, bold=True)
    s.text(40, 92, 'Read from hardware/beta/p4/circuit/*.json by tools/build_p4_block_diagram.py: every reference, value, fitted state and connection is the circuit file\'s.', 19, fill=GREY)
    draw_power(s)
    pin = draw_module(s)
    draw_camera(s, pin)
    draw_card(s, pin)
    draw_controls(s, pin)
    draw_sensors(s, pin)
    draw_logo_pads(s, pin)
    draw_legend(s)
    crossings = join_dots(s)
    check(s)
    return s, crossings


def main():
    circuit = Circuit()
    s, crossings = draw(circuit)
    blocks = sum(len(b.refs) for b in s.block_list)
    print(f'{len(s.drawn)} parts drawn ({blocks} of them in blocks), {len(s.counted)} decoupling capacitors counted, {len(s.ticks)} test pads ticked, '
          f'{len({net for g in s.segs for net in g["nets"]})} nets drawn, {crossings} crossings')
    print('drawn but not board parts: ' + '; '.join(s.offboard))
    if s.problems:
        print(f'{len(s.problems)} problems:')
        for problem in s.problems:
            print('  ' + problem)
        if '--draft' not in sys.argv:
            sys.exit('not written: the drawing does not pass its own checks')
    OUT.write_text(s.svg())
    print(f'wrote {OUT.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
