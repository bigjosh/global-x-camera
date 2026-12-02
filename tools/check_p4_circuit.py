"""Check the ESP32-P4 board's circuit files against the conventions in hardware/beta/p4/README.md.

Reads hardware/beta/p4/circuit/*.json (or the files named on the command line) and reports every breach:
unknown footprints, pads missing from or foreign to a part's pin list, references outside the block's range,
nets with one pin, supply nets without exactly one source, net names that do not follow the rules, and a net on a
pad that must stay unconnected.

Run:  python3 tools/check_p4_circuit.py [file.json ...]
Exits 1 if anything is wrong.
"""
import json
import re
import sys
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parents[1]
CIRCUIT = ROOT / 'hardware/beta/p4/circuit'
GXB = ROOT / 'hardware/beta/GXB.pretty'
STANDARD = Path('/usr/share/kicad/footprints')
RANGES = {'power': 100, 'module': 200, 'camera': 300, 'sd': 400, 'controls': 500, 'sensors': 600, 'antenna': 700}
TYPES = {'power_in', 'power_out', 'input', 'output', 'bidirectional', 'passive', 'open_collector', 'no_connect'}
CLASSES = {'power', 'signal', 'diff100', 'rf50'}
SUPPLIES = {'GND', 'VCELL', 'VLATCH', '3V3', 'VO4', 'CAM_2V8', 'CAM_1V8', 'CAM_1V2'}
NO_SOURCE_NEEDED = {'GND'}                 # ground has no source pin; the schematic adds a power flag
# Pads that must carry no net, with the reason. U201 pad 21 is GPIO6, which the Waveshare module joins to the
# radio chip's GPIO2 (schematic p.1); the orientation sensor's INT1 was once wired there by mistake.
MUST_STAY_OPEN = {('U201', '21'): "GPIO6 is joined inside the module to the radio chip's GPIO2"}


def footprint_pads(spec):
    """Pad names of a footprint given as Library:Name, or None if it does not exist."""
    lib, _, name = spec.partition(':')
    folder = GXB if lib == 'GXB' else STANDARD / f'{lib}.pretty'
    if not (folder / f'{name}.kicad_mod').exists():
        return None
    fp = pcbnew.FootprintLoad(str(folder), name)
    return {p.GetNumber() for p in fp.Pads() if p.GetNumber() != ''}


def load(paths):
    return [(p, json.loads(p.read_text())) for p in paths]


def check(files):
    errors, refs, pins_on = [], {}, {}

    def err(path, msg):
        errors.append(f'{path.name}: {msg}')

    for path, data in files:
        block = data.get('block')
        if block not in RANGES:
            err(path, f'unknown block {block!r}')
            continue
        if path.stem != block:
            err(path, f'file name does not match block {block!r}')
        declared = {}
        for net in data.get('nets', []):
            if net.get('class') not in CLASSES:
                err(path, f'net {net.get("name")}: class {net.get("class")!r} is not one of {sorted(CLASSES)}')
            declared[net.get('name')] = net
        for part in data.get('parts', []):
            ref = part.get('ref', '?')
            m = re.fullmatch(r'([A-Z]+)(\d+)', ref)
            if not m or not RANGES[block] <= int(m.group(2)) < RANGES[block] + 100:
                err(path, f'{ref}: reference is not in the block\'s range {RANGES[block]} to {RANGES[block] + 99}')
            if ref in refs:
                err(path, f'{ref}: also used in {refs[ref]}')
            refs[ref] = path.name
            for key in ('value', 'description', 'footprint', 'pins', 'source'):
                if key not in part:
                    err(path, f'{ref}: no "{key}"')
            if not isinstance(part.get('fit', True), bool):
                err(path, f'{ref}: "fit" is not true or false')
            pads = footprint_pads(part.get('footprint', ''))
            if pads is None:
                err(path, f'{ref}: footprint {part.get("footprint")!r} does not exist')
            listed = [str(p.get('pad')) for p in part.get('pins', [])]
            for pad in sorted(set(listed)):
                if listed.count(pad) > 1:
                    err(path, f'{ref}: pad {pad} is listed {listed.count(pad)} times')
            if pads is not None:
                for pad in sorted(pads - set(listed)):
                    err(path, f'{ref}: footprint pad {pad} is not in the pin list')
                for pad in sorted(set(listed) - pads):
                    err(path, f'{ref}: pin list names pad {pad}, which the footprint does not have')
            for pin in part.get('pins', []):
                if pin.get('type') not in TYPES:
                    err(path, f'{ref}.{pin.get("pad")}: type {pin.get("type")!r} is not one of {sorted(TYPES)}')
                net = pin.get('net')
                if net is not None and (ref, str(pin.get('pad'))) in MUST_STAY_OPEN:
                    err(path, f'{ref}.{pin.get("pad")}: on net {net}, but it must stay unconnected: '
                              f'{MUST_STAY_OPEN[(ref, str(pin.get("pad")))]}')
                if net is None:
                    if pin.get('type') != 'no_connect':
                        err(path, f'{ref}.{pin.get("pad")}: no net, so its type must be no_connect')
                    continue
                if pin.get('type') == 'no_connect':
                    err(path, f'{ref}.{pin.get("pad")}: type no_connect but it is on net {net}')
                if not re.fullmatch(r'[A-Z0-9][A-Z0-9_]*', net):
                    err(path, f'{ref}.{pin.get("pad")}: net name {net!r} is not upper case with underscores')
                if net not in declared:
                    err(path, f'{ref}.{pin.get("pad")}: net {net} is not in this file\'s "nets" list')
                pins_on.setdefault(net, []).append((f'{ref}.{pin.get("pad")}', pin.get('type'), path.name))
            near = part.get('near')
            if near is not None and not re.fullmatch(r'[A-Z]+\d+\.\w+', near):
                err(path, f'{ref}: "near" should be REF.pad, not {near!r}')
    for net, pins in sorted(pins_on.items()):
        where = Path(pins[0][2])
        if len(pins) < 2 and len(files) > 1:
            err(where, f'net {net} has one pin only ({pins[0][0]})')
        sources = [p for p in pins if p[1] == 'power_out']
        if net in SUPPLIES - NO_SOURCE_NEEDED and len(files) == len(RANGES) and len(sources) != 1:
            err(where, f'supply net {net} has {len(sources)} power_out pins ({", ".join(p[0] for p in sources) or "none"}); it needs exactly one')
        if net not in SUPPLIES and len(sources) > 1:
            err(where, f'net {net} has {len(sources)} power_out pins ({", ".join(p[0] for p in sources)})')
    for path, data in files:
        for part in data.get('parts', []):
            near = part.get('near')
            if near and near.split('.')[0] not in refs and len(files) == len(RANGES):
                err(path, f'{part.get("ref")}: "near" names {near}, which is not a part')
    return errors, refs, pins_on


def main():
    paths = [Path(a) for a in sys.argv[1:]] or sorted(CIRCUIT.glob('*.json'))
    errors, refs, pins_on = check(load(paths))
    for e in errors:
        print(e)
    print(f'{len(paths)} files, {len(refs)} parts, {len(pins_on)} nets, {len(errors)} problems')
    sys.exit(1 if errors else 0)


if __name__ == '__main__':
    main()
