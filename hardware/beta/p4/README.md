# ESP32-P4 beta board: how the board package is built

The board is generated, not drawn by hand. One description of the circuit feeds the schematic, the board and the checks, so they cannot drift apart. This file states the conventions every script and every circuit file follows. The design decisions themselves are in [p4-hardware-questions.md](../../../docs/custom-pcb/p4-hardware-questions.md) and the notes.

Status: a complete routed board with fabrication files, built on November 30 and December 2, rebuilt on December 3 with the camera slot's inside corners at R0.8 (a 1.6 mm cutter at PCBWay) and two fiducials, its silkscreen outlines widened to 0.15 mm on December 4 with no new routing, reviewed once, and its fabrication files checked independently on December 2 and 3. Nothing has been checked against parts in hand and nothing has been ordered. [p4-board-report.md](../../../docs/custom-pcb/p4-board-report.md) says what was decided, what was checked and what to look at with parts in hand.

## Tools

KiCad 10.0.8 (`kicad-cli`, and the `pcbnew` Python module with the system `python3`). File format versions are whatever KiCad 10.0.8 writes.

## Files

| Path | What it is |
|---|---|
| `hardware/beta/p4/circuit/<block>.json` | The circuit, one file per block. The source of truth for parts, values and connections. |
| `hardware/beta/p4/placement.json` | Where each part sits. |
| `hardware/beta/GXB.pretty/` | Custom footprints, each written by a `tools/build_*_footprint.py` script. |
| `hardware/beta/p4/gxb.kicad_pro`, `gxb.kicad_sch`, `gxb.kicad_pcb` | The KiCad project, generated. |
| `hardware/beta/p4/fab/` | Gerbers, drill files, position file, parts list, assembly drawings, order notes. |
| `hardware/beta/p4/fab-rules.json` | The fabricator's rules, the order form's options and note, the build order. |
| `tools/build_p4_all.py` | The whole chain in one command: checks, schematic, placement (`--place`), board, routing, rule check, fabrication files (`--fab`). With `--finish` it skips steps 1 to 8 except the silkscreen pass and checks the board in git as it stands, then writes its fabrication files with `--fab`: the router is not repeatable, so this is how a change that touches no copper reaches the fabrication files. |
| `tools/build_p4_schematic.py` | circuit files to schematic. |
| `tools/build_p4_board.py` | circuit files, placement and mechanical data to an unrouted board. |
| `tools/place_p4.py` | Places the parts the mechanical design does not fix. |
| `tools/route_p4_camera.py` | Routes the camera connector's fan-out and the CSI pairs by rule. |
| `tools/route_p4_power.py` | Lays the supply copper by rule before the router, locked: the regulator corner, the cell trunk, the 3.3 V spine and its branches, the module's 22 uF, CAM_2V8. A second run (`--loads`) joins the supply loads of every other supply net at class width, also before the router. After the router (`--stitch`) it adds the ground stitching vias: a row along the antenna keep-out with no gap over 2.8 mm where a via fits, none nearer than 1.0 mm to the feed's centre line, and one wherever the board is far from any. |
| `tools/route_p4_b.py` | Routes the rest of the board. This is the router the build uses. |
| `tools/mark_p4_id.py` | After the stitching vias: cuts the board's name into the front solder mask ("GLOBAL X CAMERA", "BETA P4-01", "(c) josh.com 2026", 1.3 mm letters) where the filled board has solid ground copper and nothing else, so it reads gold on black. Stops the build if there is no such place. |
| `tools/mark_p4_fiducials.py` | After the name: two or three global fiducials (KiCad's `Fiducial_1mm_Mask2mm`, board-only, out of the parts list and placement files) on the front ground pour, at least 4 mm from the edge and clear of the name, the two farthest apart and a third only if it makes a real triangle. Stops if fewer than two fit. Run by `build_p4_all.py`. |
| `tools/widen_p4_silk.py` | After the fiducials: widens the footprints' 0.12 mm stock silkscreen outlines to PCBWay's 0.15 mm, each line moving away from its nearer pad (or else the other way). A line stays as drawn if widening would bring any pad opening nearer than before and under 0.15 mm, or any other silkscreen nearer than before and under 0.127 mm: one line each at C303, C603 and R302, U602's four dots and one 0.3 mm line, and Y301's arc. Filled marks are left alone. Runs until nothing more can be widened, so a second run changes nothing. It also prints "x10" above TP104 (the latch FET's gate: a x10 probe only). |
| `tools/check_p4_routing.py` | Measures the supply copper on the filled board (resistances, pour widths, via counts, the antenna's ground edge, tracks on the back, supply loads behind a narrow branch or a stretch under class width, vias in the keep-outs of the back's artwork) and fails the build if a limit is missed. The figures go into `gxb.route-report.json`. |
| `tools/route_p4.py`, `tools/route_p4_freerouting.py` | An earlier router and a wrapper round Freerouting. Neither completes the board; kept for comparison, not used. |
| `tools/build_p4_fab.py` | Writes the fabrication files, the parts list, the assembly drawings and the order notes from the finished board and `fab-rules.json`. |
| `tools/build_contacts_footprint.py`, `tools/build_logo_footprint.py` | The contact row and the lettering on the back. |
| `tools/check_p4_circuit.py` | Checks the circuit files against these conventions. |
| `tools/check_p4_schematic.py` | Compares the schematic's netlist with the circuit files and runs ERC. |

## Blocks, reference designators

Each block owns a range of reference numbers, so files written separately cannot collide.

| Block file | Contents | References |
|---|---|---|
| `power.json` | cell pads, charge pads, latch (with the shutter switch), 3.3 V buck-boost, enable RC and bleed, cell sense | 100 to 199 |
| `module.json` | the ESP32-P4 module, its decoupling, radio hold-off, the contact row on the back with its fuse and series resistors, spare-pin pads | 200 to 299 |
| `camera.json` | camera connector, the three sensor regulators, 12 MHz oscillator, camera bus parts | 300 to 399 |
| `sd.json` | card socket, pull-ups, protection footprints | 400 to 499 |
| `controls.json` | two dials, RGB LED and its three resistors | 500 to 599 |
| `sensors.json` | RTC and its backup network, orientation sensor, the bus pull-up | 600 to 699 |
| `antenna.json` | matching network, printed antenna | 700 to 799 |

Prefixes: `R`, `C`, `L`, `F` (fuse), `U` (ICs and the module), `Q`, `D`, `J` (connectors, cell pads, pogo pads), `SW`, `RV` (dials), `Y` (oscillator), `TP` (test pads), `AE` (antenna), `LK` (links), `FID`, `G` (logo). A test pad in block 300 is `TP301`, and so on.

## Circuit file format

```json
{
  "block": "power",
  "parts": [
    {
      "ref": "U101",
      "value": "TPS63802",
      "mpn": "TPS63802DLAR",
      "manufacturer": "Texas Instruments",
      "description": "3.3 V buck-boost regulator",
      "footprint": "GXB:TI_DLA0010A_VSON-HR-10_2x3mm_P0.5mm",
      "fit": true,
      "pins": [
        {"pad": "1", "name": "EN", "net": "REG_EN", "type": "input"},
        {"pad": "5", "name": "PG", "net": null, "type": "no_connect"},
        {"pad": "10", "name": "VIN", "net": "VLATCH", "type": "power_in"}
      ],
      "near": "U201.85",
      "source": "datasheets/power/TI_TPS63802_datasheet.pdf p.4 (pin table)",
      "notes": "anything a reader must know"
    }
  ],
  "nets": [
    {"name": "VLATCH", "class": "power", "description": "the latched node: cell voltage after the latch FET"}
  ],
  "assumptions": ["each thing taken on trust, one per line"],
  "open": ["each thing that could not be settled"]
}
```

Rules:

- `footprint` is `Library:Name`. A standard KiCad name must exist under `/usr/share/kicad/footprints/<Library>.pretty/<Name>.kicad_mod`. A custom one is `GXB:<Name>` and must exist in `hardware/beta/GXB.pretty`.
- `pins` lists every pad of the footprint exactly once, by the pad's name in the footprint file. Pads that share a name (for example several ground pads all named `G`, or a thermal pad's paste segments) are listed once. A pad that connects to nothing has `"net": null` and type `no_connect`.
- `type` is one of `power_in`, `power_out`, `input`, `output`, `bidirectional`, `passive`, `open_collector`, `no_connect`. Exactly one pin on each supply net is `power_out` (the regulator output, or the cell pad for the raw cell); passives are `passive`.
- `fit: false` marks a footprint that is on the board but gets no part (an unfitted option). It is still wired.
- `near` says which pad the part should sit beside, as `REF.pad`; placement uses it. Give it for every passive.
- `source` names the page the pin numbers or the value came from. Pin numbers are never from memory: they are read from a stored datasheet or a fetched manufacturer document, and the page is cited.
- Two-pad parts use pads `1` and `2`.
- Net names are upper case with underscores. A net that stays inside one block may have any name that begins with the block's name or is plainly local (for example `REG_FB`, `LATCH_GATE`). Nets that cross blocks use exactly the names below.
- `class` is one of `power` (supply and ground), `signal`, `diff100` (the CSI pairs: the two nets of a pair end in `_P` and `_N`), `rf50` (the antenna feed). In the KiCad project these become the net classes `Power`, `Default`, `CSI` and `RF`.

## Net names that cross blocks

Supplies: `GND`, `VCELL` (the raw cell, ahead of the latch), `VLATCH` (the latched node), `3V3`, `VO4` (module pad 66, the 1.8 V camera pull-up supply), `CAM_2V8`, `CAM_1V8`, `CAM_1V2`.

Module pads (the module block wires the pad; the block that uses the signal wires the rest):

| Pad | Net | Used by |
|---|---|---|
| 41, 42 | `CSI_D0_N`, `CSI_D0_P` | camera |
| 43, 44 | `CSI_CK_P`, `CSI_CK_N` | camera |
| 45, 46 | `CSI_D1_N`, `CSI_D1_P` | camera |
| 73, 74 | `CAM_SCL`, `CAM_SDA` | camera (2.2 k pull-ups to `VO4`) |
| 75 | `CAM_XSHUT_M` | camera (1 k series to `CAM_XSHUT` at the connector) |
| 76 | `CAM_STROBE_M` | camera (1 k series to `CAM_STROBE`) |
| 66 | `VO4` | camera |
| 23 to 28 | `SD_D1`, `SD_D0`, `SD_CLK`, `SD_CMD`, `SD_D3`, `SD_D2` | sd (straight to the socket) |
| 22 | `SD_CD` | sd |
| 29 | `DIAL_EXP` | controls |
| 30 | `DIAL_ASA` | controls |
| 31 | `CELL_SENSE` | power |
| 32 | `ADC_SPARE` | module (test pad) |
| 19, 20 | `TP_GPIO4`, `TP_GPIO5` | module (test pads) |
| 55 | `HOLD` | power (straight to the HOLD FET's gate) |
| 56, 57, 58 | `LED_R`, `LED_G`, `LED_B` | controls (each pin sinks one LED colour through its resistor) |
| 17, 18 | `I2C_SCL`, `I2C_SDA` | sensors |
| 21 | none | must stay unconnected: GPIO6 is joined inside the module to the radio chip's GPIO2 (`tools/check_p4_circuit.py` refuses a net on it) |
| 82 | `RADIO_EN` | module |
| 64, 65 | `UART_TX_M`, `UART_RX_M` | module (each through 1 k to its contact, `UART_TX` and `UART_RX`) |
| 62 | `BOOT_M` | module (4.7 k pull-up; through 510 ohm to its contact `BOOT`) |
| 87 | `EN` | module pad; its 10 k pull-up and 100 nF are in power |
| 2 | `RF_OUT` | antenna |
| 84, 85, 86 | `3V3` | module |
| 1, 3, 15, 33, 40, 47, 52, 83 | `GND` | module |

The pad numbers above come from the pin table in the hardware document, which was read from Waveshare's schematic image; the module block checks them again.

Other shared nets: `CONTACT_BAT` (the charging contact, behind its fuse, in module). `SHUTTER` nets stay inside power.

## Board coordinates

- The board is 85.60 x 53.98 mm with 3.18 mm corner radii; the control-cluster script is the source (`tools/build_control_cluster_preview.py`).
- Board coordinates are the FRONT view (the parts side, the way KiCad shows the board): origin at the board's top-left corner seen from the front, x to the right, y down, in millimetres. Every part is on the front.
- The placement drawings and notes use the BACK view. Convert with `x_front = 85.60 - x_back`; y is the same.
- In the KiCad file the board's top-left corner is at (60.0, 50.0) mm on the page. `placement.json` and all reports use board coordinates, not page coordinates.
- Rotation is in degrees, counter-clockwise positive as seen from the front, as KiCad shows it.

`placement.json`: `{"U101": {"x": 12.3, "y": 4.5, "rot": 90, "locked": false}, ...}`. `locked` marks parts whose position is fixed by the mechanical design; the board script sets those from the mechanical scripts each time it runs. `"side": "back"` puts a footprint on the back, flipped left to right; the contact row (J201) and the logo (G1, not a circuit part) are there.

## Layers

Four layers, 1.6 mm, matte black mask, ENIG.

Silkscreen (white) on the front only: polarity marks and the references that fit. Nothing is printed on the back. Lettering is cut into the mask instead: the logo on the back (`tools/build_logo_footprint.py`) and the board's name on the front (`tools/mark_p4_id.py`), each over ground copper.

| Layer | Use |
|---|---|
| `F.Cu` | all parts, the camera pairs, about half of the signal track, ground fill in the gaps |
| `In1.Cu` | solid ground plane, no tracks |
| `In2.Cu` | 3.3 V pour with a 2.2 mm spine track from the regulator to the module's supply pads, the cell trunk's VCELL and VLATCH legs, and the other half of the signal track |
| `B.Cu` | one ground pour and no tracks (the build fails on one); the logo's keep-out has no via |

Design rules (PCBWay standard service, ordered as 5/5 mil): track and gap 0.15 mm, except at the camera connector J301. There tracks go down to 0.127 mm in the fan-out and on three short stubs up to 7 mm from J301 (CAM_CLK on the front and on `In2.Cu`, CAM_SCL on the front), and gaps between tracks and pads go down to 0.127 mm only within 3 mm of it. The pours keep 0.25 mm from other nets' copper, J301's pads and tracks included, and the front ground pour keeps 0.4 mm from the camera pairs' tracks. Signal tracks are 0.15 to 0.2 mm otherwise. Supply nets have a class width of 0.4 mm and wider trunks. Their narrower track is 0.2 or 0.3 mm: all of VO4 and of the charging contact's net, CAM_2V8's first leg, and the branches to some small parts (resistors, the LED, the fuse, the charge pads' diode D101, test pads, C102, C302, C306, C310). A supply or ground track that leaves a fine pad (J301, U101, U103, U402, U602) is 0.127 to 0.3 mm wide. Vias 0.3 mm drill, 0.6 mm pad. Copper to board edge 0.3 mm. In the antenna keep-out the front carries only the printed antenna and the other three layers carry no copper.
