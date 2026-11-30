"""Prove that the ESP32-P4 beta board's schematic says exactly what the circuit files say.

tools/build_p4_schematic.py draws hardware/beta/p4/gxb.kicad_sch from hardware/beta/p4/circuit/*.json. This
script does not trust that drawing: it asks KiCad itself for the netlist of the schematic as built and compares
it with the circuit files, then runs KiCad's electrical rule check, then exports the PDF for review.

1. Netlist ("kicad-cli sch export netlist --format kicadsexpr"). Every difference is printed:
   the set of references; for each part its value, footprint and fitted or not-fitted state (and the Datasheet,
   Description, MPN and Manufacturer fields); the set of nets; for each net its (reference, pad) nodes; for each
   part the set of pads (so no pin is missing or extra); and the pins the circuit leaves unconnected, which
   KiCad must list as unconnected too.
2. Rule check ("kicad-cli sch erc --format json --severity-all"). Errors and warnings are printed grouped by
   kind, each kind with a count and the reason it appears or what to do about it.
3. PDF ("kicad-cli sch export pdf") to gxb-schematic.pdf beside the schematic.

KiCad is run on a copy in a temporary folder, never on the output folder: with a project file present kicad-cli
writes a .kicad_prl beside it, and the project file belongs to tools/build_p4_board.py. The copy gets the
project's gxb.kicad_pro if there is one (its rule severities then apply) and an empty project file if not, since
without any project file KiCad does not read the folder's sym-lib-table and fp-lib-table. The copy also gets its
own KiCad settings folder holding KiCad's stock library tables, when those are installed under
/usr/share/kicad/template, so the result does not depend on whose account runs it (a build machine has no
global tables, and every standard footprint would be reported as unknown).

Run:  python3 tools/check_p4_schematic.py [--circuit DIR] [--out DIR]
Exits 1 on any netlist difference, any rule-check error, or a KiCad command that fails. Warnings do not fail it.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from build_p4_schematic import CIRCUIT, LIB, OUT, PROJECT, SUPPLIES, load_circuit, nets_of, power_flags

STOCK_TABLES = Path('/usr/share/kicad/template')
# Why each kind of rule-check message can appear here, or what it means when it does.
REASONS = {
    'isolated_pin_label': 'A net with one pin only: the label is the whole net. It is drawn as the circuit file has it '
                          '(tools/check_p4_circuit.py reports the same nets); a spare pin wants a test pad or "net": null.',
    'power_pin_not_driven': 'A supply pin on a net with no power_out pin. The schematic flags only GND and nets fed through '
                            'a passive part; a named supply without a source is a block not written yet or a fault in the circuit files.',
    'pin_not_driven': 'An input with nothing on its net that can drive it; the pin types come from the circuit files.',
    'pin_to_pin': 'Two pin types on one net that KiCad\'s table objects to (two outputs, an output on a supply source, '
                  'and so on). The types come from the circuit files: check which pin is mistyped there.',
    'pin_not_connected': 'A pin with neither a net nor a no-connect mark; the build marks every "net": null pin, so this is a build fault.',
    'no_connect_connected': 'A pin the circuit file types no_connect but gives a net.',
    'no_connect_dangling': 'A no-connect mark that is on no pin: a build fault.',
    'unconnected_wire_endpoint': 'A stub with nothing on its far end: a build fault.',
    'label_dangling': 'A label that is on no pin: a build fault.',
    'multiple_net_names': 'Two net names on one wire: a build fault, the netlist comparison above shows which nets merged.',
    'endpoint_off_grid': 'A pin or wire end off KiCad\'s 1.27 mm grid: a build fault, though the connection is still made.',
    'lib_symbol_issues': 'KiCad cannot find the GXB symbol library: sym-lib-table or GXB.kicad_sym is missing beside the schematic.',
    'lib_symbol_mismatch': 'A symbol in a sheet differs from GXB.kicad_sym: the two were not written by the same build.',
    'footprint_link_issues': 'A footprint library or footprint name KiCad cannot find through fp-lib-table or the stock tables: '
                             'check the part\'s "footprint" (tools/check_p4_circuit.py checks the same).',
    'unresolved_variable': 'Text that KiCad reads as a ${variable}: a build fault, the build is meant to break those up.',
    'duplicate_reference': 'One reference on two symbols: a build fault.',
    'unannotated': 'A symbol without a reference number: a build fault.',
    'ground_pin_not_ground': 'A pin whose name says ground sits on a net that is not GND; check the circuit file.',
    'undefined_netclass': 'The project file names a net class it does not define; the project file belongs to tools/build_p4_board.py.',
    'missing_power_pin': 'A supply pin of a part is not drawn: a build fault.',
    'similar_labels': 'Two net names that differ only in letter case; check the circuit files.',
    'same_local_global_label': 'A local and a global label share a name: a build fault, the build draws global labels only.',
}


def run(command, environment):
    done = subprocess.run(command, env=environment, capture_output=True, text=True)
    if done.returncode != 0:
        print(f'FAILED ({done.returncode}): {" ".join(str(c) for c in command)}')
        print((done.stdout + done.stderr).strip())
    return done.returncode == 0


def stage(out, work):
    """Copy the schematic and what it needs into work/p4; returns (path of the root sheet, environment)."""
    folder = work / 'p4'
    folder.mkdir()
    for path in [*out.glob(f'{PROJECT}*.kicad_sch'), out / f'{LIB}.kicad_sym', out / 'sym-lib-table', out / 'fp-lib-table']:
        if path.exists():
            shutil.copy2(path, folder / path.name)
    project = out / f'{PROJECT}.kicad_pro'
    if project.exists():
        shutil.copy2(project, folder / project.name)
        print(f'rule severities: from {project.name}')
    else:
        (folder / project.name).write_text('{}\n')
        print(f'rule severities: KiCad\'s defaults ({project.name} does not exist yet)')
    if (out.parent / f'{LIB}.pretty').is_dir():
        shutil.copytree(out.parent / f'{LIB}.pretty', work / f'{LIB}.pretty')
    environment = dict(os.environ)
    if (STOCK_TABLES / 'fp-lib-table').exists():
        version = subprocess.run(['kicad-cli', '--version'], capture_output=True, text=True).stdout.strip()
        settings = work / 'settings' / '.'.join(version.split('.')[:2])
        settings.mkdir(parents=True)
        for name in ('fp-lib-table', 'sym-lib-table'):
            if (STOCK_TABLES / name).exists():
                shutil.copy2(STOCK_TABLES / name, settings / name)
        environment['KICAD_CONFIG_HOME'] = str(work / 'settings')
    return folder / f'{PROJECT}.kicad_sch', environment


def parse(text):
    """KiCad's netlist as nested lists; quoted strings are unescaped, bare words kept as they are."""
    stack, root = [], None
    for token in re.findall(r'"(?:\\.|[^"\\])*"|[()]|[^\s()]+', text):
        if token == '(':
            node = []
            if stack:
                stack[-1].append(node)
            else:
                root = node
            stack.append(node)
        elif token == ')':
            stack.pop()
        elif token.startswith('"'):
            stack[-1].append(re.sub(r'\\(.)', lambda m: {'n': '\n', 't': '\t', 'r': '\r'}.get(m.group(1), m.group(1)), token[1:-1]))
        else:
            stack[-1].append(token)
    return root


def children(node, key):
    return [n for n in node if isinstance(n, list) and n and n[0] == key]


def child(node, key, default=None):
    return next(iter(children(node, key)), default)


def text_of(node, key):
    """The first string inside (key ...) of a netlist node, '' if there is none."""
    found = child(node, key)
    return found[1] if found and len(found) > 1 and isinstance(found[1], str) else ''


def read_netlist(path):
    """KiCad's netlist as (parts, nets, loose): parts[ref] = fields, nets[name] = {(ref, pad)}, loose = unconnected pins."""
    tree = parse(path.read_text(encoding='utf-8'))
    parts, nets, loose = {}, {}, set()
    for comp in children(child(tree, 'components', []), 'comp'):
        fields = {text_of(f, 'name'): next((v for v in f[1:] if isinstance(v, str)), '') for f in children(child(comp, 'fields', []), 'field')}
        properties = {text_of(p, 'name') for p in children(comp, 'property')}
        datasheet = text_of(comp, 'datasheet')
        parts[text_of(comp, 'ref')] = {
            'value': text_of(comp, 'value'), 'footprint': text_of(comp, 'footprint'), 'fit': 'dnp' not in properties,
            'source': '' if datasheet == '~' else datasheet, 'description': text_of(comp, 'description'),
            'mpn': fields.get('MPN', ''), 'manufacturer': fields.get('Manufacturer', '')}
    for net in children(child(tree, 'nets', []), 'net'):
        name = text_of(net, 'name')
        nodes = {(text_of(n, 'ref'), text_of(n, 'pin')) for n in children(net, 'node')}
        nodes = {n for n in nodes if not n[0].startswith('#')}        # power flags are not parts
        if name.startswith('unconnected-('):
            loose |= nodes
        elif nodes:
            nets.setdefault(name, set()).update(nodes)
    return parts, nets, loose


def compare(blocks, parts, nets, loose):
    """Every difference between the circuit files and KiCad's netlist, as lines of text."""
    differences = []
    wanted = {part['ref']: part for block in blocks for part in block['parts']}
    for ref in sorted(set(wanted) - set(parts)):
        differences.append(f'{ref}: in the circuit files ({wanted[ref]["block"]}), not in the schematic')
    for ref in sorted(set(parts) - set(wanted)):
        differences.append(f'{ref}: in the schematic, not in the circuit files')
    for ref in sorted(set(wanted) & set(parts)):
        for key, label in (('value', 'value'), ('footprint', 'footprint'), ('source', 'Datasheet'), ('description', 'Description'),
                           ('mpn', 'MPN'), ('manufacturer', 'Manufacturer')):
            if wanted[ref][key] != parts[ref][key]:
                differences.append(f'{ref}: {label} is {parts[ref][key]!r} in the schematic, {wanted[ref][key]!r} in the circuit files')
        if wanted[ref]['fit'] != parts[ref]['fit']:
            state = lambda fit: 'fitted' if fit else 'not fitted (DNP)'
            differences.append(f'{ref}: {state(parts[ref]["fit"])} in the schematic, {state(wanted[ref]["fit"])} in the circuit files')
    wanted_nets = {name: {(part['ref'], pin['pad']) for part, pin in pins} for name, pins in nets_of(blocks).items()}
    for name in sorted(set(wanted_nets) - set(nets)):
        differences.append(f'net {name}: in the circuit files, not in the schematic ({", ".join(".".join(n) for n in sorted(wanted_nets[name]))})')
    for name in sorted(set(nets) - set(wanted_nets)):
        differences.append(f'net {name}: in the schematic, not in the circuit files ({", ".join(".".join(n) for n in sorted(nets[name]))})')
    for name in sorted(set(nets) & set(wanted_nets)):
        for ref, pad in sorted(wanted_nets[name] - nets[name]):
            differences.append(f'net {name}: {ref}.{pad} is missing from it in the schematic')
        for ref, pad in sorted(nets[name] - wanted_nets[name]):
            differences.append(f'net {name}: {ref}.{pad} is on it in the schematic only')
    wanted_loose = {(part['ref'], pin['pad']) for part in wanted.values() for pin in part['pins'] if pin['net'] is None}
    for ref, pad in sorted(wanted_loose - loose):
        differences.append(f'{ref}.{pad}: unconnected in the circuit files, not listed as unconnected by KiCad')
    for ref, pad in sorted(loose - wanted_loose):
        differences.append(f'{ref}.{pad}: listed as unconnected by KiCad, but the circuit files give it a net')
    drawn = {}
    for nodes in [*nets.values(), loose]:
        for ref, pad in nodes:
            drawn.setdefault(ref, set()).add(pad)
    for ref in sorted(set(wanted) & set(parts)):
        listed = {pin['pad'] for pin in wanted[ref]['pins']}
        for pad in sorted(listed - drawn.get(ref, set())):
            differences.append(f'{ref}: pad {pad} is in the circuit files, but the schematic symbol has no such pin')
        for pad in sorted(drawn.get(ref, set()) - listed):
            differences.append(f'{ref}: the schematic symbol has a pin {pad} that the circuit files do not list')
    return differences


def report_rules(path, blocks, folder):
    """Print the rule check grouped by kind; returns (errors, warnings)."""
    data = json.loads(path.read_text(encoding='utf-8'))
    # kicad-cli 10.0.8 lists every message under the root sheet, so find each item's sheet by its uuid
    sheet_of = {}
    for file in sorted(folder.glob(f'{PROJECT}*.kicad_sch')):
        for found in re.findall(r'\(uuid "([0-9a-f-]+)"\)', file.read_text(encoding='utf-8')):
            sheet_of.setdefault(found, file.stem[len(PROJECT) + 1:] or 'root')
    groups = {}
    for sheet in data.get('sheets', []):
        for violation in sheet.get('violations', []):
            where = '; '.join(f'{item.get("description", "")} ({sheet_of.get(item.get("uuid"), sheet.get("path", "?"))} sheet, '
                              f'x {item.get("pos", {}).get("x", "?")} y {item.get("pos", {}).get("y", "?")})'
                              for item in violation.get('items', []))
            groups.setdefault((violation.get('severity'), violation.get('type')), []).append(
                f'{violation.get("description", "")}: {where}')
    counts = {'error': 0, 'warning': 0}
    for (severity, kind), lines in sorted(groups.items()):
        counts[severity] = counts.get(severity, 0) + len(lines)
        print(f'\n{severity} {kind}: {len(lines)}')
        print(f'  why: {REASONS.get(kind, "NO REASON RECORDED for this kind; read each one.")}')
        for text in lines:
            print(f'  {text}')
    missing = sorted(net for net in SUPPLIES & set(nets_of(blocks))
                     if net != 'GND' and not any(pin['type'] == 'power_out' for _, pin in nets_of(blocks)[net]))
    if missing:
        print(f'\nnote: no power_out pin in the circuit files present for {", ".join(missing)} '
              f'(blocks present: {", ".join(b["block"] for b in blocks)})')
    for net, where, reason in power_flags(blocks):
        print(f'note: power flag on {net} ({"root sheet" if where is None else where + " sheet"}): {reason}')
    return counts.get('error', 0), counts.get('warning', 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--circuit', type=Path, default=CIRCUIT, help='folder of <block>.json files')
    parser.add_argument('--out', type=Path, default=OUT, help='folder holding gxb.kicad_sch; the PDF is written there')
    args = parser.parse_args()
    blocks, problems = load_circuit(args.circuit)
    if problems:
        for problem in problems:
            print(problem)
        print(f'{len(problems)} problems in the circuit files; nothing checked')
        sys.exit(1)
    if not (args.out / f'{PROJECT}.kicad_sch').exists():
        print(f'{args.out / (PROJECT + ".kicad_sch")} does not exist; run tools/build_p4_schematic.py first')
        sys.exit(1)
    failed = False
    with tempfile.TemporaryDirectory(prefix='gxb-check-') as temporary:
        work = Path(temporary)
        root, environment = stage(args.out.resolve(), work)

        print('\n== netlist against the circuit files')
        differences = None
        if run(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadsexpr', '-o', work / 'gxb.net', root], environment):
            parts, nets, loose = read_netlist(work / 'gxb.net')
            differences = compare(blocks, parts, nets, loose)
            for difference in differences:
                print(difference)
            print(f'{len(parts)} parts, {len(nets)} nets, {sum(len(n) for n in nets.values())} connected pins, '
                  f'{len(loose)} unconnected pins in the schematic; {len(differences)} differences')
        failed |= differences is None or bool(differences)

        print('\n== electrical rule check')
        errors = warnings = None
        if run(['kicad-cli', 'sch', 'erc', '--format', 'json', '--severity-all', '-o', work / 'erc.json', root], environment):
            errors, warnings = report_rules(work / 'erc.json', blocks, root.parent)
            print(f'\n{errors} errors, {warnings} warnings')
        failed |= errors is None or bool(errors)

        print('\n== PDF')
        pdf = args.out / f'{PROJECT}-schematic.pdf'
        if run(['kicad-cli', 'sch', 'export', 'pdf', '-o', work / pdf.name, root], environment) and (work / pdf.name).exists():
            shutil.copyfile(work / pdf.name, pdf)
            print(f'written: {pdf}')
        else:
            failed = True
    print('\nFAILED' if failed else '\nschematic and circuit files agree; no rule-check errors')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
