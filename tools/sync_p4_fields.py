"""Bring the routed board's part fields up to the circuit files, touching no copper.

A change of part number, maker, value, description or note in hardware/beta/p4/circuit/*.json normally reaches the
board through tools/build_p4_all.py, which routes the board again, and the router is not repeatable. When the
footprint and the nets are unchanged (a second source for a resistor, another maker's switch on the same pads), this
script writes the new text into the footprints of the board as it stands: Value, Description, MPN, Manufacturer,
Datasheet and Notes, exactly as tools/build_p4_board.py sets them, so that the schematic parity check still holds.
It refuses if a part's footprint or a pad's net differs from the circuit files: that is a change for the full build.

Then:  python3 tools/build_p4_schematic.py && python3 tools/check_p4_schematic.py
       python3 tools/build_p4_all.py --finish --fab

Run:  python3 tools/sync_p4_fields.py --in-place [--board FILE]
"""
import argparse
import sys
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_p4_board as board_tool

P4 = Path(__file__).resolve().parents[1] / 'hardware/beta/p4'
FIELDS = (('Description', 'description'), ('MPN', 'mpn'), ('Manufacturer', 'manufacturer'), ('Datasheet', 'source'), ('Notes', 'notes'))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--board', type=Path, default=P4 / 'gxb.kicad_pcb')
    ap.add_argument('--out', type=Path)
    ap.add_argument('--in-place', action='store_true', help='write the board it read')
    a = ap.parse_args()
    if not a.in_place and not a.out:
        ap.error('give --out or --in-place')
    parts, _, _ = board_tool.load_circuit(board_tool.CIRCUIT)
    board = pcbnew.LoadBoard(str(a.board))
    on_board = {fp.GetReference(): fp for fp in board.GetFootprints()}
    stale, changed = [], []
    for ref in sorted(parts, key=board_tool.ref_key):
        part, fp = parts[ref], on_board.get(ref)
        if fp is None:
            stale.append(f'{ref} is not on the board')
            continue
        if fp.GetFPIDAsString() != part.get('footprint', ''):
            stale.append(f'{ref}: footprint {fp.GetFPIDAsString()} on the board, {part.get("footprint")} in the circuit files')
        nets = {str(pin['pad']): pin.get('net') or '' for pin in part.get('pins', [])}
        for pad in fp.Pads():
            want = nets.get(pad.GetNumber())
            if want is not None and pad.GetNetname() != want and (want or pad.GetNetname()) and not pad.GetNetname().startswith('unconnected-'):
                stale.append(f'{ref} pad {pad.GetNumber()}: net {pad.GetNetname()!r} on the board, {want!r} in the circuit files')
        before = (fp.GetValue(), *(fp.GetFieldText(f) if fp.HasField(f) else None for f, _ in FIELDS))
        fp.SetValue(str(part.get('value', '')))
        for field, key in FIELDS:
            if part.get(key) or field in ('Description', 'MPN', 'Manufacturer'):
                new = not fp.HasField(field)
                fp.SetField(field, board_tool.field_text(part.get(key)))
                if new:  # a field the part did not have: hidden on the fab layer, at the part, as the builder leaves its own
                    for f in fp.GetFields():
                        if f.GetName() == field:
                            f.SetVisible(False)
                            f.SetLayer(pcbnew.F_Fab)
                            f.SetPosition(fp.GetPosition())
        after = (fp.GetValue(), *(fp.GetFieldText(f) if fp.HasField(f) else None for f, _ in FIELDS))
        if before != after:
            changed.append(ref + ': ' + ', '.join(name for name, b, c in zip(('Value',) + tuple(f for f, _ in FIELDS), before, after) if b != c))
    if stale:
        sys.exit('sync_p4_fields: the board differs from the circuit files in more than text; run the full build:\n  ' + '\n  '.join(stale))
    if changed:
        board.Save(str(a.board if a.in_place else a.out))
    print(f'sync_p4_fields: {len(changed)} footprints updated' + (':\n  ' + '\n  '.join(changed) if changed else ''))


if __name__ == '__main__':
    main()
