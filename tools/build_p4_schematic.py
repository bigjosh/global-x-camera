"""Build the ESP32-P4 beta board's KiCad schematic from the circuit files.

The circuit lives in hardware/beta/p4/circuit/<block>.json (format: hardware/beta/p4/README.md). This script
draws it: a root sheet gxb.kicad_sch with one sub-sheet gxb-<block>.kicad_sch per block, every part as one
symbol, every connection as a short stub ending in a global label that carries the net name. Nothing is
decided here: a part, value, pin or net that is wrong in the drawing is wrong in the circuit file, and that is
where to change it. tools/check_p4_schematic.py exports KiCad's own netlist from the result and proves it
says what the circuit files say.

What it writes (all generated; do not edit by hand, rerun instead):
  gxb.kicad_sch              root sheet: one box per block, a list of the nets that cross blocks, the ground flag
  gxb-<block>.kicad_sch      one A3 page per block (a larger page only if the block does not fit, and it says so)
  GXB.kicad_sym              the generated symbols, also embedded in each sheet so the sheets stand alone
  sym-lib-table              GXB -> ${KIPRJMOD}/GXB.kicad_sym
  fp-lib-table               GXB -> ${KIPRJMOD}/../GXB.pretty
It never writes gxb.kicad_pro; tools/build_p4_board.py owns the project file.

How parts are drawn:
  R, C, L, LK with pads 1 and 2, and TP with pad 1, get small conventional symbols, drawn upright with the
  supply end up and the ground end down (the symbol is mirrored, not the wiring, when pad 2 is the upper end).
  Every other part gets a rectangle built from its pin list: supplies and inputs on the left, ground in a
  group at the bottom left, sources and outputs on the right, pins that are never connected at the bottom
  right, pad-number order inside each group. Two-way and passive pins go on the right; on a part too tall for
  that (the 88-pad module) they are shared between the two sides in pad order, so the symbol reads round the
  part the way its pads run.
  A part with "fit": false carries KiCad's DNP flag (KiCad crosses it out) and the words "not fitted".
  Each boxed part has a dashed frame with its value and description as the caption. A part whose "near" names
  a part on the same sheet is drawn inside that part's frame, in the order of the pads it sits beside; a boxed
  part that has passives of its own keeps its own frame and says "near REF.pad" instead. Passives that belong
  beside a part on another sheet, or have no "near", are gathered in one frame, each saying where it belongs.

Power flags. KiCad's rule check wants a power_out pin on every net that has a power_in pin. Flags are added
in two places only, and each is written on the sheet beside the flag and printed when the script runs:
  GND: ground has no source pin by design (README), so the root sheet carries one flag for it.
  A net that is not one of the README's named supplies, has power_in pins and no power_out pin, and is fed
  from a net that has a source (or from a named supply) through two-pad passive parts that are not capacitors
  (a link, a ferrite, a sense resistor): one flag on the sheet of its first supply pin.
  Nothing else is flagged. A named supply with no source, or supply pins on a net that nothing feeds, is a
  fault in the circuit files (or a block that is not written yet) and the rule check must say so.

Assumptions made here, because nobody could be asked:
  Datasheet field = the part's "source" text. Fields MPN, Manufacturer and Description are always present
  (empty when the file has none); "notes" becomes a hidden field Notes when there is one.
  A pin with no "name" is named by its pad. Text has line breaks and tabs turned into spaces.
  Sheet order is the README's block order; blocks it does not list follow in name order.
  Ids are derived from the block and reference, so running again changes nothing but what the files changed.

Run:  python3 tools/build_p4_schematic.py [--circuit DIR] [--out DIR] [--date YYYY-MM-DD]
Exits 1, writing nothing, if a circuit file cannot be drawn as the README's format describes.
"""
import argparse
import datetime
import json
import math
import re
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CIRCUIT = ROOT / 'hardware/beta/p4/circuit'
OUT = ROOT / 'hardware/beta/p4'
PROJECT = 'gxb'                            # root file name; KiCad uses it as the project name in instance paths
LIB = 'GXB'                                # symbol and footprint library nickname
TITLE = 'Global X beta, ESP32-P4'
GENERATOR = 'build_p4_schematic'
SCH_VERSION = 20260306                     # what KiCad 10.0.8 writes in .kicad_sch
SYM_VERSION = 20251024                     # what KiCad 10.0.8 writes in .kicad_sym
NS = uuid.UUID('6f1f6a0e-3d5b-4c0e-9a57-0b1d7c2e4a10')
BLOCK_ORDER = ['power', 'module', 'camera', 'sd', 'controls', 'sensors', 'antenna']
TYPES = {'power_in', 'power_out', 'input', 'output', 'bidirectional', 'passive', 'open_collector', 'no_connect'}
SUPPLIES = {'GND', 'VCELL', 'VLATCH', '3V3', 'VO4', 'VSD', 'CAM_2V8', 'CAM_1V8', 'CAM_1V2'}
GROUND = 'GND'
PAPERS = [('A3', 420.0, 297.0), ('A2', 594.0, 420.0), ('A1', 841.0, 594.0), ('A0', 1189.0, 841.0)]

G = 2.54                                   # layout grid; every pin end and wire end lands on it or on half of it
TEXT = 1.27
SMALL = 1.0                                # the notes
STUB = 2.54
# Advance width of each character of KiCad's stroke font, in units of the text height (measured with pcbnew
# 10.0.8: PCB_TEXT bounding boxes of repeated characters). Used to keep labels and text from overlapping.
ADVANCE = dict(zip(
    '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ!"#$%&\'()*+,-./:;<=>?@[\\]^_`{|}~ ',
    [0.952] * 10 + [0.905, 0.905, 0.857, 0.905, 0.857, 0.571, 0.905, 0.905, 0.476, 0.476, 0.81, 0.524, 1.333, 0.905,
                    0.905, 0.905, 0.905, 0.619, 0.81, 0.571, 0.905, 0.762, 1.048, 0.81, 0.762, 0.81,
                    0.857, 1.0, 1.0, 1.0, 0.905, 0.857, 1.0, 1.048, 0.476, 0.762, 1.0, 0.81, 1.143, 1.048, 1.048, 1.0,
                    1.048, 1.0, 0.952, 0.762, 1.048, 0.857, 1.143, 0.952, 0.857, 0.952,
                    0.476, 0.762, 1.0, 0.952, 1.143, 1.238, 0.476, 0.667, 0.667, 0.762, 1.238, 0.476, 1.238, 0.476,
                    1.048, 0.476, 0.476, 1.238, 1.238, 1.238, 0.857, 1.286, 0.667, 0.667, 0.667, 0.571, 0.762, 0.381,
                    0.667, 0.952, 0.667, 0.714, 0.762]))


# ---------------------------------------------------------------------------------------------- small helpers

class Sym(str):
    """A bare s-expression word (a keyword or yes/no); plain str values are written quoted."""


def S(head, *items):
    return [Sym(head), *items]


def uid(*parts):
    return str(uuid.uuid5(NS, '/'.join(str(p) for p in parts)))


def symbol_path(block, ref):
    """The schematic path of a part's symbol, "/sheet id/symbol id": what a board footprint's (path ...) must hold
    for KiCad to tie the footprint to the symbol. tools/build_p4_board.py can import this."""
    return f'/{uid("sheet", block)}/{uid(block, "symbol", ref)}'


def natural(text):
    return [(0, int(t), '') if t.isdigit() else (1, 0, t) for t in re.split(r'(\d+)', str(text)) if t != '']


def clean(text):
    """One line of text as it goes into a KiCad field or note: no line breaks or tabs, no outer blanks, and a
    blank put into "${" and "@{", which KiCad would otherwise try to expand as a variable or an expression."""
    return re.sub(r'\s+', ' ', str(text if text is not None else '')).strip().replace('${', '$ {').replace('@{', '@ {')


def text_width(text, size=TEXT):
    return sum(ADVANCE.get(c, 1.2) for c in text) * size


def label_width(net):
    return text_width(net) + 2.0           # the label's box is a little longer than its text


def up(value, step=G):
    return math.ceil(round(value / step, 6)) * step


def num(value):
    if isinstance(value, int):
        return str(value)
    text = f'{value:.4f}'.rstrip('0').rstrip('.')
    return '0' if text in ('-0', '') else text


def wrap(text, width, size=TEXT, hang=''):
    """Break text into lines no wider than width mm; continuation lines start with hang."""
    lines, line = [], ''
    for word in text.split(' '):
        trial = word if not line else f'{line} {word}'
        if line and line != hang.rstrip(' ') and text_width(trial, size) > width:
            lines.append(line)
            line = hang + word
        else:
            line = trial
    lines.append(line)
    return lines


def dump(node, depth=0):
    """Write a nested list the way KiCad 10 lays its files out: tabs, one child list per line, points together."""
    pad = '\t' * depth
    words = []
    for item in node:
        if isinstance(item, list):
            break
        words.append(atom(item))
    lists = node[len(words):]
    if not lists:
        return f'{pad}({" ".join(words)})'
    if node[0] == 'pts':
        return f'{pad}({" ".join(words)}\n{pad}\t' + ' '.join(dump(p).strip() for p in lists) + f'\n{pad})'
    return f'{pad}({" ".join(words)}\n' + '\n'.join(dump(p, depth + 1) for p in lists) + f'\n{pad})'


def atom(item):
    if isinstance(item, Sym):
        return str(item)
    if isinstance(item, str):
        return '"' + item.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n') + '"'
    return num(item)


def font(size=TEXT, justify=None):
    effects = S('effects', S('font', S('size', size, size)))
    if justify:
        effects.append(S('justify', *[Sym(j) for j in justify.split()]))
    return effects


# ---------------------------------------------------------------------------------------- reading the circuit

def load_circuit(folder):
    """Read every block file. Returns (blocks in sheet order, problems); a problem means it cannot be drawn."""
    problems, blocks, seen = [], [], {}
    paths = sorted(Path(folder).glob('*.json'))
    if not paths:
        problems.append(f'{folder}: no circuit files (*.json)')
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as error:
            problems.append(f'{path.name}: cannot be read as JSON ({error})')
            continue

        def bad(message):
            problems.append(f'{path.name}: {message}')

        if not isinstance(data, dict) or not isinstance(data.get('block'), str) or not isinstance(data.get('parts'), list):
            bad('needs "block" (a name) and "parts" (a list)')
            continue
        block = data['block']
        if not re.fullmatch(r'[a-z0-9_]+', block):
            bad(f'block name {block!r} is not lower-case letters, digits and underscores')
            continue
        if any(b['block'] == block for b in blocks):
            bad(f'block {block!r} is also in another file')
            continue
        parts = []
        for index, raw in enumerate(data['parts']):
            ref = raw.get('ref') if isinstance(raw, dict) else None
            if not isinstance(ref, str) or not re.fullmatch(r'[A-Z]+\d+', ref):
                bad(f'part {index + 1}: "ref" {ref!r} is not letters then digits')
                continue
            if ref in seen:
                bad(f'{ref}: also used in {seen[ref]}')
                continue
            for key in ('value', 'footprint'):
                if not isinstance(raw.get(key), str) or not raw[key].strip():
                    bad(f'{ref}: no "{key}"')
            if isinstance(raw.get('footprint'), str) and not re.fullmatch(r'[^:\s]+:[^:]+', raw['footprint'].strip()):
                bad(f'{ref}: footprint {raw["footprint"]!r} is not Library:Name')
            if not isinstance(raw.get('fit', True), bool):
                bad(f'{ref}: "fit" is not true or false')
            if not isinstance(raw.get('pins'), list):
                bad(f'{ref}: no "pins" list')
                continue
            pins, pads = [], set()
            for pin in raw['pins']:
                pad = pin.get('pad') if isinstance(pin, dict) else None
                if not isinstance(pad, (str, int)) or isinstance(pad, bool) or str(pad).strip() == '':
                    bad(f'{ref}: a pin has no "pad"')
                    continue
                pad = str(pad)
                if pad in pads:
                    bad(f'{ref}: pad {pad} is listed more than once')
                    continue
                pads.add(pad)
                if pin.get('type') not in TYPES:
                    bad(f'{ref}.{pad}: type {pin.get("type")!r} is not one of {sorted(TYPES)}')
                    continue
                if 'net' not in pin or not (pin['net'] is None or (isinstance(pin['net'], str) and pin['net'].strip())):
                    bad(f'{ref}.{pad}: "net" must be a net name or null')
                    continue
                if isinstance(pin['net'], str) and re.search(r'[\s"{}]', pin['net']):
                    bad(f'{ref}.{pad}: net name {pin["net"]!r} has characters a label cannot carry')
                    continue
                # KiCad turns blanks in a pin name into underscores when it saves; do it here so a save changes nothing
                pins.append({'pad': pad, 'name': clean(pin.get('name')).replace(' ', '_') or pad, 'net': pin['net'], 'type': pin['type']})
            near = raw.get('near')
            if near is not None and not (isinstance(near, str) and re.fullmatch(r'[A-Z]+\d+\.[^.\s]+', near)):
                bad(f'{ref}: "near" should be REF.pad, not {near!r}')
                near = None
            seen[ref] = path.name
            parts.append({
                'ref': ref, 'block': block, 'value': clean(raw.get('value')), 'footprint': clean(raw.get('footprint')),
                'mpn': clean(raw.get('mpn')), 'manufacturer': clean(raw.get('manufacturer')),
                'description': clean(raw.get('description')), 'source': clean(raw.get('source')),
                'notes': clean(raw.get('notes')), 'fit': raw.get('fit', True) is not False, 'near': near, 'pins': pins})
        nets = {}
        for net in data.get('nets') or []:
            if isinstance(net, dict) and isinstance(net.get('name'), str):
                nets[net['name']] = net
        notes = {}
        for key in ('assumptions', 'open'):
            value = data.get(key) or []
            if not isinstance(value, list):
                bad(f'"{key}" is not a list')
                value = []
            notes[key] = [clean(v) for v in value if clean(v)]
        blocks.append({'block': block, 'file': path.name, 'parts': parts, 'nets': nets, **notes})
    blocks.sort(key=lambda b: (BLOCK_ORDER.index(b['block']) if b['block'] in BLOCK_ORDER else len(BLOCK_ORDER), b['block']))
    return blocks, problems


def nets_of(blocks):
    """net name -> list of (part, pin), over every block, in file order."""
    nets = {}
    for block in blocks:
        for part in block['parts']:
            for pin in part['pins']:
                if pin['net'] is not None:
                    nets.setdefault(pin['net'], []).append((part, pin))
    return nets


def power_flags(blocks):
    """Where a power flag goes: list of (net, block or None for the root sheet, reason). See the module docstring."""
    nets = nets_of(blocks)
    sourced = lambda net: any(pin['type'] == 'power_out' for _, pin in nets.get(net, []))
    fed = {net: None for net in nets if net != GROUND and (sourced(net) or net in SUPPLIES)}
    series = [part for block in blocks for part in block['parts']       # two-pad passives that can carry supply current
              if not part['ref'].startswith('C') and sorted(pin['pad'] for pin in part['pins']) == ['1', '2']
              and all(pin['type'] == 'passive' and pin['net'] not in (None, GROUND) for pin in part['pins'])]
    grew = True
    while grew:                            # follow links, ferrites and resistors outward from the real supplies
        grew = False
        for part in series:
            one, two = (pin['net'] for pin in part['pins'])
            for here, there in ((one, two), (two, one)):
                if here in fed and there not in fed:
                    fed[there] = f'{part["ref"]} from {here}'
                    grew = True
    flags = []
    for net, pins in nets.items():
        sinks = [f'{part["ref"]}.{pin["pad"]}' for part, pin in pins if pin['type'] == 'power_in']
        if not sinks or sourced(net):
            continue
        if net == GROUND:
            flags.append((net, None, 'ground has no source pin by design (README), so this flag tells the rule check it is driven'))
        elif fed.get(net):                 # not a named supply, and reached from one through a passive part
            block = next(part['block'] for part, pin in pins if pin['type'] == 'power_in')
            flags.append((net, block, f'supply pins {", ".join(sinks)} have no source pin on this net; it is fed through {fed[net]}'))
    return flags


# ---------------------------------------------------------------------------------------------------- symbols

def kind_of(part):
    """Which drawing a part gets: R, C, L, LK or TP when it has the pads that drawing needs, otherwise a box."""
    prefix = re.match(r'[A-Z]+', part['ref']).group(0)
    pads = sorted(pin['pad'] for pin in part['pins'])
    if prefix in ('R', 'C', 'L', 'LK') and pads == ['1', '2']:
        return prefix
    if prefix == 'TP' and pads == ['1']:
        return 'TP'
    return 'BOX'


def is_ground_pin(pin):
    return pin['type'] == 'power_in' and (pin['net'] == GROUND or re.search(r'GND|VSS', pin['name'].upper()) is not None)


def box_layout(part):
    """Pin positions of a rectangular symbol, y downward as on the sheet, origin on the grid inside the body."""
    ordered = sorted(part['pins'], key=lambda pin: natural(pin['pad']))
    group = {'supply': [], 'in': [], 'ground': [], 'source': [], 'out': [], 'flex': [], 'nc': []}
    for pin in ordered:
        if is_ground_pin(pin):
            group['ground'].append(pin)
        else:
            group[{'power_in': 'supply', 'input': 'in', 'power_out': 'source', 'output': 'out', 'open_collector': 'out',
                   'bidirectional': 'flex', 'passive': 'flex', 'no_connect': 'nc'}[pin['type']]].append(pin)

    def column(groups, tail):
        rows, slot = [], 0
        for pins in groups:
            if pins:
                slot += 1 if rows else 0   # one empty row between groups
                for pin in pins:
                    rows.append((slot, pin))
                    slot += 1
        return rows, slot + (len(tail) + (1 if rows else 0) if tail else 0)

    def sides(split):
        left = column([group['supply'], group['in'], group['flex'][:split]], group['ground'])
        right = column([group['source'], group['out'], group['flex'][split:]], group['nc'])
        return left, right

    split = 0
    (left, left_rows), (right, right_rows) = sides(0)
    if max(left_rows, right_rows) > 32:    # too tall with every two-way pin on the right: share them out
        split = min(range(len(group['flex']) + 1), key=lambda s: abs(sides(s)[0][1] - sides(s)[1][1]))
        (left, left_rows), (right, right_rows) = sides(split)
    rows = max(left_rows, right_rows, 1)
    left += [(rows - len(group['ground']) + i, pin) for i, pin in enumerate(group['ground'])]
    right += [(rows - len(group['nc']) + i, pin) for i, pin in enumerate(group['nc'])]
    names_left = max([text_width(pin['name']) for _, pin in left], default=0)
    names_right = max([text_width(pin['name']) for _, pin in right], default=0)
    half = max(up((names_left + names_right + 2 * 1.016 + 2.54) / 2), 2 * G)
    pin_length = 2 * G if any(text_width(pin['pad']) > 2.3 for pin in ordered) else G
    first = -(rows // 2) * G
    pins = {}
    for side, column_pins in (('L', left), ('R', right)):
        for slot, pin in column_pins:
            pins[pin['pad']] = (side, first + slot * G)
    return {'half': half, 'top': first - G, 'bottom': first + rows * G, 'pins': pins, 'pin_length': pin_length}


def pin_node(pin, x, y, angle, length):
    return S('pin', Sym(pin['type']), Sym('line'), S('at', x, y, angle), S('length', length),
             S('name', pin['name'], font()), S('number', pin['pad'], font()))


def lib_property(name, value, x=0, y=0, hide=False, justify=None):
    node = S('property', name, value, S('at', x, y, 0), S('show_name', Sym('no')), S('do_not_autoplace', Sym('no')))
    if hide:
        node.append(S('hide', Sym('yes')))
    node.append(font(justify=justify))
    return node


def stroke(width=0.0, kind='default'):
    return S('stroke', S('width', width), S('type', Sym(kind)))


def fill(kind='none'):
    return S('fill', S('type', Sym(kind)))


def line(points, width=0.0):
    return S('polyline', S('pts', *[S('xy', x, y) for x, y in points]), stroke(width), fill())


def arc(start, mid, end, width=0.0):
    return S('arc', S('start', *start), S('mid', *mid), S('end', *end), stroke(width), fill())


SMALL_ART = {                              # symbol-library coordinates: y upward
    'R': [S('rectangle', S('start', -1.016, -2.54), S('end', 1.016, 2.54), stroke(0.254), fill())],
    'C': [line([(-2.032, 0.762), (2.032, 0.762)], 0.508), line([(-2.032, -0.762), (2.032, -0.762)], 0.508)],
    'L': [arc((0, 2.54), (0.6323, 1.905), (0, 1.27)), arc((0, 1.27), (0.6323, 0.635), (0, 0)),
          arc((0, 0), (0.6323, -0.635), (0, -1.27)), arc((0, -1.27), (0.6323, -1.905), (0, -2.54))],
    'LK': [arc((0.508, 1.524), (1.524, 0), (0.508, -1.524), 0.254),
           S('circle', S('center', 0, 1.524), S('radius', 0.508), stroke(0.254), fill()),
           S('circle', S('center', 0, -1.524), S('radius', 0.508), stroke(0.254), fill())],
    'TP': [S('circle', S('center', 0, 3.302), S('radius', 0.762), stroke(0.254), fill())],
}
SMALL_PIN_LENGTH = {'R': 1.27, 'C': 2.794, 'L': 1.27, 'LK': 1.778, 'TP': 2.54}
SMALL_DESCRIPTION = {'R': 'resistor', 'C': 'capacitor', 'L': 'inductor or ferrite', 'LK': 'link', 'TP': 'test pad'}


class Symbols:
    """The generated symbol library: one symbol per distinct drawing, shared by the parts that match it."""

    def __init__(self):
        self.by_key, self.names = {}, {}

    def name_for(self, part):
        kind = kind_of(part)
        pins = tuple((pin['pad'], pin['name'] if kind == 'BOX' else '', pin['type'],
                      is_ground_pin(pin) if kind == 'BOX' else False)
                     for pin in sorted(part['pins'], key=lambda pin: natural(pin['pad'])))
        key = (kind, part['value'], part['footprint'], pins) if kind == 'BOX' else (kind, pins)
        if key in self.by_key:
            return self.by_key[key]
        name = re.sub(r'[^A-Za-z0-9_.+-]', '_', part['value']) or 'PART' if kind == 'BOX' else kind
        if kind == 'BOX' and name in SMALL_ART or name == 'PWR_FLAG':
            name += '_' + part['ref']
        if name in self.names:
            name += '_' + part['ref']
        self.by_key[key] = name
        self.names[name] = self.build(name, kind, part)
        return name

    def flag(self):
        if 'PWR_FLAG' not in self.names:
            self.names['PWR_FLAG'] = [
                S('pin_numbers', S('hide', Sym('yes'))), S('pin_names', S('offset', 0), S('hide', Sym('yes'))),
                *self.header(in_bom=False, on_board=False),
                lib_property('Reference', '#FLG', 0, 1.905, hide=True), lib_property('Value', 'PWR_FLAG', 0, 3.81),
                lib_property('Footprint', '', hide=True), lib_property('Datasheet', '', hide=True),
                lib_property('Description', 'tells the rule check that this net is driven', hide=True),
                S('symbol', 'PWR_FLAG_0_1', line([(0, 0), (0, 1.27), (-1.016, 1.905), (0, 2.54), (1.016, 1.905), (0, 1.27)])),
                S('symbol', 'PWR_FLAG_1_1', pin_node({'type': 'power_out', 'name': '', 'pad': '1'}, 0, 0, 90, 0)),
                S('embedded_fonts', Sym('no'))]
        return 'PWR_FLAG'

    @staticmethod
    def header(in_bom=True, on_board=True):
        return [S('exclude_from_sim', Sym('no')), S('in_bom', Sym('yes' if in_bom else 'no')),
                S('on_board', Sym('yes' if on_board else 'no')), S('in_pos_files', Sym('yes')),
                S('duplicate_pin_numbers_are_jumpers', Sym('no'))]

    def build(self, name, kind, part):
        prefix = re.match(r'[A-Z]+', part['ref']).group(0)
        if kind != 'BOX':
            length = SMALL_PIN_LENGTH[kind]
            by_pad = {pin['pad']: dict(pin, name='') for pin in part['pins']}
            if kind == 'TP':
                pins = [pin_node(by_pad['1'], 0, 0, 90, length)]
            else:
                pins = [pin_node(by_pad['1'], 0, 3.81, 270, length), pin_node(by_pad['2'], 0, -3.81, 90, length)]
            return [S('pin_numbers', S('hide', Sym('yes'))), S('pin_names', S('offset', 0), S('hide', Sym('yes'))),
                    *self.header(),
                    lib_property('Reference', prefix, 3.81, 1.905, justify='left'),
                    lib_property('Value', name, 3.81, 0, justify='left'),
                    lib_property('Footprint', '', hide=True), lib_property('Datasheet', '', hide=True),
                    lib_property('Description', SMALL_DESCRIPTION[kind], hide=True),
                    S('symbol', f'{name}_0_1', *SMALL_ART[kind]), S('symbol', f'{name}_1_1', *pins),
                    S('embedded_fonts', Sym('no'))]
        lay = box_layout(part)
        half, length = lay['half'], lay['pin_length']
        pins = []
        for pin in sorted(part['pins'], key=lambda pin: natural(pin['pad'])):
            side, y = lay['pins'][pin['pad']]
            pins.append(pin_node(pin, -half - length if side == 'L' else half + length, -y, 0 if side == 'L' else 180, length))
        body = S('rectangle', S('start', -half, -lay['top']), S('end', half, -lay['bottom']), stroke(0.254), fill('background'))
        return [S('pin_names', S('offset', 1.016)), *self.header(),
                lib_property('Reference', prefix, -half, -lay['top'] + 3.429, justify='left'),
                lib_property('Value', part['value'], -half, -lay['top'] + 1.524, justify='left'),
                lib_property('Footprint', part['footprint'], hide=True), lib_property('Datasheet', '', hide=True),
                lib_property('Description', part['description'], hide=True),
                S('symbol', f'{name}_0_1', body), *([S('symbol', f'{name}_1_1', *pins)] if pins else []),
                S('embedded_fonts', Sym('no'))]

    def embedded(self, used):
        return S('lib_symbols', *[S('symbol', f'{LIB}:{name}', *self.names[name]) for name in sorted(used)])

    def library(self):
        return S('kicad_symbol_lib', S('version', SYM_VERSION), S('generator', GENERATOR), S('generator_version', '10.0'),
                 *[S('symbol', name, *self.names[name]) for name in sorted(self.names)])


# ------------------------------------------------------------------------------------------------- one sheet

class Sheet:
    """Collects what is drawn on one page and writes it in the order KiCad writes it."""

    def __init__(self, key, root_uuid, sheet_uuid, symbols):
        self.key, self.symbols, self.used = key, symbols, set()
        self.path = f'/{root_uuid}' + (f'/{sheet_uuid}' if sheet_uuid else '')
        self.items = {kind: [] for kind in ('rectangle', 'text', 'no_connect', 'wire', 'global_label', 'symbol', 'sheet')}

    def uid(self, *parts):
        return uid(self.key, *parts)

    def text(self, key, text, x, y, size=TEXT, justify='left'):
        self.items['text'].append(S('text', text, S('exclude_from_sim', Sym('no')), S('at', x, y, 0),
                                    font(size, justify), S('uuid', self.uid('text', key))))

    def frame(self, key, x0, y0, x1, y1):
        self.items['rectangle'].append(S('rectangle', S('start', x0, y0), S('end', x1, y1), stroke(0, 'dash'), fill(),
                                         S('uuid', self.uid('frame', key))))

    def connect(self, key, net, x, y, dx, dy, leftward=False):
        """A pin end at (x, y): a no-connect flag if it has no net, else a stub of (dx, dy) and the net's label."""
        if net is None:
            self.items['no_connect'].append(S('no_connect', S('at', x, y), S('uuid', self.uid('nc', key))))
            return
        ex, ey = x + dx, y + dy
        self.items['wire'].append(S('wire', S('pts', S('xy', x, y), S('xy', ex, ey)), stroke(), S('uuid', self.uid('wire', key))))
        angle, justify = (180, 'right') if leftward else (0, 'left')
        refs = S('property', 'Intersheetrefs', '${INTERSHEET_REFS}', S('at', ex, ey, 0), S('hide', Sym('yes')),
                 S('show_name', Sym('no')), S('do_not_autoplace', Sym('no')), font(justify=justify))
        self.items['global_label'].append(S('global_label', net, S('shape', Sym('passive')), S('at', ex, ey, angle),
                                            font(justify=justify), S('uuid', self.uid('label', key)), refs))

    def place(self, name, ref, x, y, fields, pads, mirror=False, dnp=False, real=True):
        """One symbol instance. fields: list of (name, value, x, y or None when hidden)."""
        self.used.add(name)
        node = S('symbol', S('lib_id', f'{LIB}:{name}'), S('at', x, y, 0))
        if mirror:
            node.append(S('mirror', Sym('x')))
        node += [S('unit', 1), S('body_style', 1), S('exclude_from_sim', Sym('no')), S('in_bom', Sym('yes' if real else 'no')),
                 S('on_board', Sym('yes' if real else 'no')), S('in_pos_files', Sym('yes')), S('dnp', Sym('yes' if dnp else 'no')),
                 S('uuid', self.uid('symbol', ref))]
        for field, value, fx, fy in fields:
            prop = S('property', field, value, S('at', x if fx is None else fx, y if fy is None else fy, 0))
            if fx is None:
                prop.append(S('hide', Sym('yes')))
            prop += [S('show_name', Sym('no')), S('do_not_autoplace', Sym('no')), font(justify='left' if fx is not None else None)]
            node.append(prop)
        node += [S('pin', pad, S('uuid', self.uid('pin', ref, pad))) for pad in pads]
        node.append(S('instances', S('project', PROJECT, S('path', self.path, S('reference', ref), S('unit', 1)))))
        self.items['symbol'].append(node)

    def place_part(self, part, x, y, ref_at, value_at, mirror=False):
        fields = [('Reference', part['ref'], *ref_at), ('Value', part['value'], *value_at),
                  ('Footprint', part['footprint'], None, None), ('Datasheet', part['source'], None, None),
                  ('Description', part['description'], None, None), ('MPN', part['mpn'], None, None),
                  ('Manufacturer', part['manufacturer'], None, None)]
        if part['notes']:
            fields.append(('Notes', part['notes'], None, None))
        self.place(self.symbols.name_for(part), part['ref'], x, y, fields,
                   sorted((pin['pad'] for pin in part['pins']), key=natural), mirror=mirror, dnp=not part['fit'])

    def write(self, path, file_uuid, paper, title_block, tail=()):
        node = S('kicad_sch', S('version', SCH_VERSION), S('generator', GENERATOR), S('generator_version', '10.0'),
                 S('uuid', file_uuid), S('paper', paper), title_block, self.symbols.embedded(self.used))
        for kind in self.items:            # KiCad's own order: by kind as listed above, then by uuid
            node += sorted(self.items[kind], key=lambda item: next(n[1] for n in item if isinstance(n, list) and n[0] == 'uuid'))
        node += list(tail)
        path.write_text(dump(node) + '\n', encoding='utf-8')


def extra_lines(part, here):
    """The words under a part's value: where it belongs if that is not where it is drawn, and whether it is fitted."""
    lines = []
    if part['near'] and not here:
        lines.append(f'near {part["near"]}')
    if not part['fit']:
        lines.append('not fitted')
    return lines


class SmallBox:
    """A two-pad passive or a test pad with its labels: upright, labels to the right of each end."""

    def __init__(self, part, power_nets, here=True):
        self.part, self.kind = part, kind_of(part)
        pins = {pin['pad']: pin for pin in part['pins']}
        extra = ', '.join(extra_lines(part, here))
        self.lines = [part['ref'], part['value']] + ([extra] if extra else [])
        text = max(text_width(t) for t in self.lines)
        if self.kind == 'TP':
            self.ends, self.mirror, self.h = [pins['1']], False, 5 * G
        else:
            rank = [2 if p['net'] == GROUND else 0 if p['net'] in power_nets else 1 for p in (pins['1'], pins['2'])]
            self.mirror = rank[0] > rank[1]
            self.ends = [pins['2'], pins['1']] if self.mirror else [pins['1'], pins['2']]
            self.h = 6 * G
        labels = max([label_width(pin['net']) for pin in self.ends if pin['net'] is not None], default=0)
        self.w = up(G + max(labels, 3.81 + text) + 1.27)

    def draw(self, sheet, x, y):
        part, cx = self.part, x + G
        if self.kind == 'TP':
            cy = y + 3 * G
            sheet.place_part(part, cx, cy, (cx + 3.81, y + 3.0), (cx + 3.81, y + 4.905))
            sheet.connect(f'{part["ref"]}.1', self.ends[0]['net'], cx, cy, 0, 1.27)
            row = y + 6.81
        else:
            cy = y + 3 * G
            sheet.place_part(part, cx, cy, (cx + 3.81, cy - 1.905), (cx + 3.81, cy), mirror=self.mirror)
            for pin, sign in zip(self.ends, (-1, 1)):
                sheet.connect(f'{part["ref"]}.{pin["pad"]}', pin['net'], cx, cy + sign * 3.81, 0, sign * 1.27)
            row = cy + 1.905
        if len(self.lines) > 2:
            sheet.text(f'{part["ref"]}.extra', self.lines[2], cx + 3.81, row)


class PartBox:
    """A rectangular symbol with a stub and label on every connected pin, its reference and value above it."""

    def __init__(self, part, here=True):
        self.part, self.lay = part, box_layout(part)
        lay, reach = self.lay, {'L': 0.0, 'R': 0.0}
        for pin in part['pins']:
            side = lay['pins'][pin['pad']][0]
            reach[side] = max(reach[side], 1.27 if pin['net'] is None else STUB + label_width(pin['net']))
        self.lines = [part['ref'], part['value']] + extra_lines(part, here)
        pins_out = lay['half'] + (lay['pin_length'] if part['pins'] else 0)
        self.ox = up(pins_out + reach['L'] + 1.0)
        right = max(pins_out + reach['R'], -lay['half'] + max(text_width(t) for t in self.lines)) + 1.0
        self.w = self.ox + up(right)
        self.oy = up(-lay['top'] + 1.905 * len(self.lines) + 0.9)
        self.h = self.oy + up(lay['bottom'] + 1.0)

    def draw(self, sheet, x, y):
        part, lay = self.part, self.lay
        cx, cy = x + self.ox, y + self.oy
        left, top = cx - lay['half'], cy + lay['top']
        rows = [top - 1.524 - 1.905 * i for i in range(len(self.lines))][::-1]
        sheet.place_part(part, cx, cy, (left, rows[0]), (left, rows[1]))
        for i, extra in enumerate(self.lines[2:]):
            sheet.text(f'{part["ref"]}.extra{i}', extra, left, rows[2 + i])
        for pin in part['pins']:
            side, py = lay['pins'][pin['pad']]
            sign = -1 if side == 'L' else 1
            sheet.connect(f'{part["ref"]}.{pin["pad"]}', pin['net'], cx + sign * (lay['half'] + lay['pin_length']), cy + py,
                          sign * STUB, 0, leftward=side == 'L')


class FlagBox:
    """A power flag on a net, with the reason written beside it."""

    def __init__(self, number, net, reason):
        self.number, self.net = number, net
        self.lines = wrap(f'Power flag on {net}: {reason}.', 90)
        self.w = up(2 * G + max(label_width(net) + G, 0) + max(text_width(t) for t in self.lines) + 2.54)
        self.h = up(max(4 * G, 2.2 * len(self.lines) + 2.54))

    def draw(self, sheet, x, y):
        cx, cy = x + G, y + 2 * G
        ref = f'#FLG{self.number:02d}'
        sheet.place(sheet.symbols.flag(), ref, cx, cy, [('Reference', ref, None, None), ('Value', 'PWR_FLAG', None, None),
                    ('Footprint', '', None, None), ('Datasheet', '', None, None), ('Description', '', None, None)],
                    ['1'], real=False)
        sheet.connect(f'{ref}.1', self.net, cx, cy, 0, 1.27)
        tx = cx + G + label_width(self.net) + G
        for i, text in enumerate(self.lines):
            sheet.text(f'{ref}.why{i}', text, tx, y + 2.2 + 2.2 * i)


class NoteBox:
    """A heading and a list of sentences, wrapped, in the small text size."""
    PITCH = 1.8

    def __init__(self, key, heading, sentences, width=125.0):
        self.key, self.lines = key, [heading]
        for sentence in sentences:
            self.lines += wrap(f'- {sentence}', width - 2 * G, SMALL, hang='  ')
        self.w = up(width)
        self.h = up(self.PITCH * len(self.lines) + G)

    def draw(self, sheet, x, y):
        for i, text in enumerate(self.lines):
            sheet.text(f'{self.key}.{i}', text, x + 1.27, y + 1.9 + self.PITCH * i, SMALL)


class Cluster:
    """A part and the parts drawn near it, inside a dashed frame with a caption."""

    def __init__(self, key, caption, root, members, flow_height, page):
        self.key, self.root = key, root
        limit = max(root.h if root else 0, flow_height)
        while True:                        # the parts near the root run down in columns; taller columns if too wide
            width, height = self.flow(members, limit)
            if width + 2 * G <= page[0] - 15.0 - 6 * G or limit > page[1]:
                break
            limit += 6 * G
        self.caption = wrap(caption, max(width, 30 * G))
        self.top = up(2.2 * len(self.caption) + 1.27)
        self.w = up(max(width, max(text_width(t) for t in self.caption)) + 2 * G)
        self.h = self.top + up(height) + G

    def flow(self, members, limit):
        root, self.placed = self.root, []
        x, y, column_w, height = (root.w + G) if root else 0.0, 0.0, 0.0, root.h if root else 0.0
        for box in members:
            if y and y + box.h > limit:
                x, y, column_w = x + column_w + G, 0.0, 0.0
            self.placed.append((box, x, y))
            y += box.h
            column_w = max(column_w, box.w)
            height = max(height, y)
        return (x + column_w) if members else (root.w if root else 0.0), height

    def draw(self, sheet, x, y):
        sheet.frame(self.key, x, y, x + self.w, y + self.h)
        for i, text in enumerate(self.caption):
            sheet.text(f'{self.key}.caption{i}', text, x + G, y + 1.9 + 2.2 * i)
        if self.root:
            self.root.draw(sheet, x + G, y + self.top)
        for box, bx, by in self.placed:
            box.draw(sheet, x + G + bx, y + self.top + by)


def pack(boxes, width, height):
    """Shelves, left to right and top to bottom, short boxes stacked in a column; None if the page is too small.
    The title block's corner is kept clear."""
    x0, y0, x1, y1, gap = 6 * G, 6 * G, width - 15.0, height - 15.0, G
    block_x, block_y = width - 125.0, height - 50.0
    placed, y, i = [], y0, 0
    while i < len(boxes):
        for limit in (x1, block_x):
            columns, shelf, k = [], 0.0, i   # column: [x, width, used height, [(box, y offset)]]
            while k < len(boxes):
                box = boxes[k]
                last = columns[-1] if columns else None
                if last and last[2] + gap + box.h <= shelf and last[0] + max(last[1], box.w) <= limit:
                    last[3].append((box, last[2] + gap))
                    last[1], last[2] = max(last[1], box.w), last[2] + gap + box.h
                else:
                    x = last[0] + last[1] + gap if last else x0
                    if x + box.w > limit:
                        break
                    columns.append([x, box.w, box.h, [(box, 0.0)]])
                    shelf = max(shelf, box.h)
                k += 1
            if k > i and (limit == block_x or y + shelf <= block_y):
                break
        else:
            return None
        if y + shelf > y1:
            return None
        placed += [(box, x, y + dy) for x, _, _, column in columns for box, dy in column]
        y, i = y + shelf + gap, k
    return placed


def title_block(date, *comments):
    return S('title_block', S('title', TITLE), S('date', date), *[S('comment', i, text) for i, text in enumerate(comments, start=1)])


def block_boxes(block, flags, first_flag, page):
    """Everything on a block's sheet, as boxes in drawing order."""
    parts = {part['ref']: part for part in block['parts']}
    power_nets = SUPPLIES | {name for name, net in block['nets'].items() if net.get('class') == 'power'}

    above = {}
    for part in block['parts']:
        target = part['near'].split('.')[0] if part['near'] else None
        above[part['ref']] = target if target in parts and target != part['ref'] else None
    for ref in parts:                      # a ring of parts each "near" the next: cut it at its first part
        seen, at = {ref}, above[ref]
        while at is not None and at not in seen:
            seen.add(at)
            at = above[at]
        if at == ref:
            above[ref] = None
    followed = {ref for part in block['parts'] if kind_of(part) != 'BOX' for ref in [above[part['ref']]] if ref}

    def parent(part):
        return above[part['ref']]

    def is_head(part):
        """A boxed part that gets its own frame: one with nothing to sit beside, or with passives of its own."""
        return kind_of(part) == 'BOX' and (parent(part) is None or part['ref'] in followed)

    def root_of(part):
        while not is_head(part) and parent(part) is not None:
            part = parts[parent(part)]
        return part

    index = {ref: i for i, ref in enumerate(parts)}
    members, loose = {}, []
    for part in block['parts']:
        root = root_of(part)
        if root is part and is_head(part):
            members.setdefault(part['ref'], [])
        elif is_head(root):
            members.setdefault(root['ref'], []).append(part)
        else:
            loose.append(part)             # a passive with nothing on this sheet to sit beside, or a part near one

    def chain_key(root):
        pad_order = {pin['pad']: i for i, pin in enumerate(sorted(root['pins'], key=lambda pin: natural(pin['pad'])))}

        def key(part):
            trail = []
            while part is not root and parent(part) is not None and len(trail) < len(parts):
                trail.append(index[part['ref']])
                last, part = part, parts[parent(part)]
                if part is root:
                    return (pad_order.get(last['near'].split('.', 1)[1], len(pad_order)), *reversed(trail))
            return (len(pad_order), *reversed(trail))
        return key

    def box(part, here=True):
        return PartBox(part, here) if kind_of(part) == 'BOX' else SmallBox(part, power_nets, here)

    boxes = []
    for ref in sorted(members, key=index.get):
        root = parts[ref]
        caption = f'{ref}  {root["value"]}' + (f': {root["description"]}' if root['description'] else '')
        near_here = sorted(members[ref], key=chain_key(root))
        boxes.append(Cluster(ref, caption, box(root, here=False), [box(p) for p in near_here], 18 * G, page))
    if loose:
        # a loose part's own "near" is elsewhere (or absent); parts chained to it are shown as near it
        boxes.append(Cluster('loose', 'Parts that belong beside a part on another sheet, or have no "near"', None,
                             [box(part, here=parent(part) is not None) for part in loose], 24 * G, page))
    mine = [(net, reason) for net, where, reason in flags if where == block['block']]
    if mine:
        boxes.append(Cluster('flags', 'Power flags (see tools/build_p4_schematic.py)', None,
                             [FlagBox(first_flag + i, net, reason) for i, (net, reason) in enumerate(mine)], 40 * G, page))
    if block['assumptions']:
        boxes.append(NoteBox('assumptions', f'Assumptions ({block["file"]})', block['assumptions']))
    if block['open']:
        boxes.append(NoteBox('open', f'Open ({block["file"]})', block['open']))
    return boxes


def build(blocks, out, date):
    root_uuid = uid('root')
    symbols = Symbols()
    flags = power_flags(blocks)
    report, first_flag, pages, drawn = [], 2, [], []
    for page, block in enumerate(blocks, start=2):
        name = block['block']
        sheet_uuid = uid('sheet', name)
        for paper, width, height in PAPERS:
            sheet = Sheet(name, root_uuid, sheet_uuid, symbols)
            placed = pack(block_boxes(block, flags, first_flag, (width, height)), width, height)
            if placed is not None:
                break
        else:
            raise SystemExit(f'{block["file"]}: the block does not fit on an A0 page')
        if paper != PAPERS[0][0]:
            report.append(f'{block["file"]}: does not fit on A3, drawn on {paper}')
        first_flag += sum(1 for _, where, _ in flags if where == name)
        for box, x, y in placed:
            box.draw(sheet, x, y)
        drawn.append((sheet, name, paper, title_block(
            date, f'Block: {name}', f'Edit circuit/{block["file"]} and run the script again; do not edit this sheet',
            f'Generated by tools/{Path(__file__).name}')))
        pages.append((name, sheet_uuid, page, paper, len(block['parts'])))
    for sheet, name, paper, title in drawn:    # written only once every block has been laid out
        sheet.write(out / f'{PROJECT}-{name}.kicad_sch', uid('file', name), paper, title)

    # the root sheet: one box per block, the nets that cross blocks, the ground flag
    sheet = Sheet('root', root_uuid, None, symbols)
    sheet.text('head', f'{TITLE}: generated from hardware/beta/p4/circuit/*.json by tools/{Path(__file__).name}. '
               'Change the circuit files and run it again; do not edit these sheets.', 6 * G, 7 * G)
    sheet.text('how', 'Every connection is by net name: a pin\'s stub ends in a label, and every label with the same name is the same net on every sheet.',
               6 * G, 8 * G)
    for i, (name, sheet_uuid, page, paper, count) in enumerate(pages):
        x, y, w, h = 6 * G + (i % 4) * 30 * G, 12 * G + (i // 4) * 18 * G, 24 * G, 8 * G
        prop = lambda field, value, py, justify: S(
            'property', field, value, S('at', x, py, 0), S('show_name', Sym('no')), S('do_not_autoplace', Sym('no')), font(justify=justify))
        sheet.items['sheet'].append(S(
            'sheet', S('at', x, y), S('size', w, h), S('exclude_from_sim', Sym('no')), S('in_bom', Sym('yes')),
            S('on_board', Sym('yes')), S('dnp', Sym('no')), stroke(0.1524, 'solid'), S('fill', S('color', 0, 0, 0, 0.0)),
            S('uuid', sheet_uuid), prop('Sheetname', name, y - 0.7, 'left bottom'),
            prop('Sheetfile', f'{PROJECT}-{name}.kicad_sch', y + h + 0.7, 'left top'),
            S('instances', S('project', PROJECT, S('path', f'/{root_uuid}', S('page', str(page)))))))
        sheet.text(f'count.{name}', f'{count} parts, page {page}', x + G, y + h / 2)
    y = 12 * G + ((len(pages) + 3) // 4) * 18 * G + G
    for i, (net, _, reason) in enumerate(f for f in flags if f[1] is None):
        flag = FlagBox(1 + i, net, reason)
        flag.draw(sheet, 6 * G, up(y))
        y += flag.h + G
    crossing = []
    for net, pins in sorted(nets_of(blocks).items(), key=lambda item: natural(item[0])):
        where = [b['block'] for b in blocks if any(part['block'] == b['block'] for part, _ in pins)]
        if len(where) > 1:
            crossing.append(f'{net}: {", ".join(where)}')
    if crossing:
        sheet.text('crossing', 'Nets that cross blocks', 6 * G, up(y) + G)
        rows = max(1, int((297.0 - 60.0 - up(y) - 2 * G) // 2.2))
        columns = [crossing[i:i + rows] for i in range(0, len(crossing), rows)]
        x = 6 * G
        for c, column in enumerate(columns):
            for r, text in enumerate(column):
                sheet.text(f'crossing.{c}.{r}', text, x, up(y) + 2 * G + 2.2 * r)
            x += up(max(text_width(t) for t in column) + 2 * G)
    sheet.write(out / f'{PROJECT}.kicad_sch', root_uuid, PAPERS[0][0],
                title_block(date, 'Root sheet: one sub-sheet per block', 'Edit the circuit files and run the script again; do not edit this sheet',
                            f'Generated by tools/{Path(__file__).name}'),
                tail=[S('sheet_instances', S('path', '/', S('page', '1')))])

    (out / f'{LIB}.kicad_sym').write_text(dump(symbols.library()) + '\n', encoding='utf-8')
    table = lambda kind, uri, descr: (f'({kind}\n\t(version 7)\n\t(lib (name "{LIB}") (type "KiCad") (uri "{uri}") '
                                      f'(options "") (descr "{descr}"))\n)\n')
    (out / 'sym-lib-table').write_text(table('sym_lib_table', '${KIPRJMOD}/' + f'{LIB}.kicad_sym',
                                             'Global X beta symbols, generated by tools/build_p4_schematic.py'), encoding='utf-8')
    (out / 'fp-lib-table').write_text(table('fp_lib_table', '${KIPRJMOD}/../' + f'{LIB}.pretty', 'Global X beta custom footprints'),
                                      encoding='utf-8')
    for stale in sorted(out.glob(f'{PROJECT}-*.kicad_sch')):
        if stale.name not in {f'{PROJECT}-{name}.kicad_sch' for name, *_ in pages} and f'(generator "{GENERATOR}")' in stale.read_text(encoding='utf-8')[:400]:
            stale.unlink()
            report.append(f'{stale.name}: removed, its block file is gone')
    return pages, flags, report


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--circuit', type=Path, default=CIRCUIT, help='folder of <block>.json files')
    parser.add_argument('--out', type=Path, default=OUT, help='folder the KiCad files are written to')
    parser.add_argument('--date', default=datetime.date.today().isoformat(), help='date for the title blocks')
    args = parser.parse_args()
    blocks, problems = load_circuit(args.circuit)
    if problems:
        for problem in problems:
            print(problem)
        print(f'{len(problems)} problems in the circuit files; nothing written')
        sys.exit(1)
    args.out.mkdir(parents=True, exist_ok=True)
    pages, flags, report = build(blocks, args.out, args.date)
    for name, _, page, paper, count in pages:
        print(f'page {page}: {PROJECT}-{name}.kicad_sch, {paper}, {count} parts')
    for net, where, reason in flags:
        print(f'power flag on {net} ({"root sheet" if where is None else where}): {reason}')
    for line_ in report:
        print(line_)
    print(f'{len(pages) + 1} sheets, {sum(p[4] for p in pages)} parts, {len(nets_of(blocks))} nets written to {args.out}')


if __name__ == '__main__':
    main()
