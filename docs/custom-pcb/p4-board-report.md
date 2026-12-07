# ESP32-P4 beta board: report on the generated board package

**Status, December 4, 2026: a complete routed board with fabrication files exists. Nothing has been ordered and nothing has been checked against a part, a module or a board. The package was built by scripts while the owner was away and then cut down with the owner on December 2; it has had one independent review (circuit, routing, fabrication), a routing pass checked in three rounds, and a last independent check of the fabrication files; their findings are acted on below. On December 3 the camera slot's inside corners went from R0.5 to R0.8, and two fiducials were added after routing. The rebuilt board's routing is the reviewed one of December 2 but for 14 of its 1727 tracks and vias, and its supply figures are the same. A MacroFab package was made the same day and dropped on December 4 (prototype notes). On December 4 the footprints' silkscreen outlines were widened to PCBWay's 0.15 mm on the routed board, with no new routing; copper, mask, paste and drill files are unchanged.**

This report states what the package is, what was decided without the owner, what was checked and how, and what must be looked at with parts in hand. The reasons for decisions are in the notes ([decisions](../decisions/NOTES.md), [prototype](../prototype/NOTES.md), [power](../power/NOTES.md)). The conventions of the build are in [hardware/beta/p4/README.md](../../hardware/beta/p4/README.md). The [hardware questions document](p4-hardware-questions.md) is the study the design started from; where the two differ, this report and the circuit files are the board.

## The package

| What | Where |
|---|---|
| Circuit, the source of truth: 131 footprints, 85 fitted parts, 68 nets | `hardware/beta/p4/circuit/*.json` (each file ends with its assumptions and open points) |
| Block diagram | [p4-block-diagram.svg](p4-block-diagram.svg) |
| Schematic, board, project | `hardware/beta/p4/gxb.kicad_sch`, `gxb.kicad_pcb`, `gxb.kicad_pro` (KiCad 10) |
| Fabrication files | `hardware/beta/p4/fab/`: Gerbers, drill files, `gxb-beta-p4-r1-fab.zip` for upload |
| Order form options, the note to paste, the stencil order | `hardware/beta/p4/fab/ORDER-NOTES.txt` |
| Parts list with spares and the things bought separately | `hardware/beta/p4/fab/gxb-bom.csv` |
| DigiKey upload: the parts list with spares, alternates as ALT lines, the camera module and the adapter's DigiKey parts; what it leaves out | `fab/gxb-digikey-kit.csv`, `fab/gxb-digikey-kit.txt` (`tools/build_p4_fab.py --kit-only`) |
| Assembly drawings and the build order | `fab/gxb-assembly-refs.png`, `fab/gxb-assembly-values.png`, `fab/ASSEMBLY-NOTES.txt` |
| Position file | `fab/gxb-pos-front.csv` |
| Routing and rule-check reports | `hardware/beta/p4/gxb.route-report.json`, `gxb.drc.json` |

Rebuild everything from the circuit files with `python3 tools/build_p4_all.py --place --fab`. The board is never edited by hand. Two builds from the same files give the same copper (the router no longer depends on the clock or on KiCad's random identifiers); the fabrication files in the repository are the ones made from the board file beside them. A build takes about eight minutes.

## The board in one paragraph

85.60 x 53.98 x 1.6 mm, four layers (parts and signals on the front, a solid ground plane, a 3.3 V pour with some signals, a ground pour on the back), matte black, gold finish. Every part is on the front. The back is the face the user sees: the owner's "GLOBAL X" lettering in gold at the lower left, and behind the cell a row of six gold contacts in a fine outline between two flush magnets, for a clip-on programming and charging adapter. A Waveshare ESP32-P4-Module is soldered by hand. The camera module sits in a slot and plugs into a 30-pin connector; a microSD socket is at the right edge; two dials, the shutter switch and an RGB LED are along the top; a printed 2.4 GHz antenna is on the bottom edge beside the cell.

## What the circuit is now, block by block

- **Power.** The cell feeds a P-FET latch started by the shutter switch and held by the module (HOLD, GPIO28). A TPS63802 buck-boost makes 3.3 V. The module's enable pin has Espressif's RC (10 k, 100 nF) and a 1 k bleed on 3.3 V; there is no reset supervisor (owner, December 2). The cell is read through 10 k over 4.7 k with no capacitor.
- **Module.** Camera pairs on pads 41 to 46, camera control on the 1.8 V bank (pads 73 to 76, pull-ups to pad 66), card on GPIO7 to 13, dials and cell sense on GPIO20 to 22, LED on GPIO29 to 31, sensor bus on GPIO2 and GPIO3, console on GPIO37 and 38, BOOT on GPIO35. The full table is in the build README.
- **Camera.** Three small regulators (2.8 V, 1.8 V, 1.2 V), a 12 MHz oscillator, the connector.
- **Card.** The socket is on 3.3 V directly, with 10 k pull-ups. No power switch and no series resistors (owner, December 2).
- **Controls.** Dial wipers go straight to the ADC pins. Each LED colour is sunk by a module pin through its resistor; the anode is on the latched cell voltage.
- **Sensors.** RV-3032 clock and LIS2DW12 orientation sensor on one bus with a pull-up on SDA only. Neither interrupt pin of the orientation sensor is connected.
- **Antenna.** A copy of TI's AN043 meandered inverted-F antenna with a three-position matching network (0 ohm fitted in series, two shunt positions empty). It is untuned.

## Decisions taken without the owner

Each of these is mine and can be reversed. The ones marked **(reverses a reply)** go against something the owner said and want a yes or no.

| Decision | Why | To reverse |
|---|---|---|
| Contact order: top BAT+, RX, 3V3; bottom GND, TX, BOOT | Ground beside the cell contact, so a short there opens the fuse; ground and 3.3 V at opposite corners, so a misplaced adapter never has both supply pins on contacts | `PADS` in `tools/build_contacts_footprint.py` |
| A resettable fuse (F201, 0.35 A hold) between the cell and its contact, where the owner asked for a direct connection | The cell's positive terminal is bare gold on a face that lives in a pocket, 0.8 mm from the ground contact and 0.5 mm from the bare ground outline | Fit a 0 ohm part on the same pads |
| 1 k back in the TX line and in the RX line, and 510 ohm in BOOT, on the board **(reverses a reply: the owner moved the UART resistors to the adapter)** | The review found that cell voltage on a bare TX contact (its diagonal neighbour, 1.7 mm away) feeds the whole 3.3 V rail through the pin's protection diode, and that a misplaced adapter can do the same through BOOT. A resistor on the adapter cannot protect a pin on the board | Fit 0 ohm parts |
| The orientation sensor's interrupt is not connected | It had been moved to module pad 21, which the module joins to the radio chip inside. The camera cannot be woken by the sensor anyway; firmware reads the orientation when it takes a picture | Wire INT1 to pad 19 (GPIO4) in `sensors.json` and `module.json` |
| The radio chip's three test pads are gone | Their tracks were 22 and 25 mm open-ended conductors along the antenna's ground edge; the radio chip can be updated through the main chip, and its pads on the module's edge can still be probed | Restore TP203 to TP205 in `module.json` |
| Front-layer tracks may run under the module | Without them its top and cell-side rows cannot be routed | `MODULE_UNDERSIDE_TRACKS` in `tools/build_p4_board.py` |
| Each contact's plated hole is open in the mask on both faces | Covered on one face it is a pocket that can hold plating chemistry and stain the gold dot | `tools/build_contacts_footprint.py` |
| No impedance control is ordered | Two of the three camera pairs are 0.127 / 0.127 mm all the way from the connector, so the old request did not match the files; both drawn geometries calculate to about 100 ohm and the pairs are under 15 mm long | `order.impedance_control` in `fab-rules.json` |
| Order options: PCBWay standard, 5/5 mil, ten boards, gold 2 micro-inch, product number removed, a 0.08 mm stencil with the module's 88 openings kept | See `fab-rules.json`; the gold is the lettering and is handled | Edit `fab-rules.json` |
| Cell divider 10 k over 4.7 k | With its capacitor removed the ADC needs a low source resistance; it draws 0.3 mA only while the camera is on | `power.json` |
| BOOT pull-up 4.7 k, not 10 k | BOOT is on the face the user holds; a firm pull-up keeps a damp finger from selecting download mode | `module.json` |
| One camera data pair has P and N exchanged at the connector | It lets all three pairs reach the module on one layer with no vias; the sensor undoes it with one register | See "Firmware must" below |
| Polarity marks printed on the front silkscreen at the cell and charge pads: + at J101 and J103, - at J102 and J104. The build stops if a mark finds no place | The cell is wired by hand and nothing survives a reversed cell | `silkscreen()` in `tools/build_p4_board.py` |

The slot's connector-side edge moved 0.5 mm (owner agreed, December 2). Its inside corners are R0.8 since December 3, chosen for a MacroFab order that was dropped; PCBWay's order note asks for a 1.6 mm cutter or smaller (a "special" cutter; PCBWay says milling in general needs no additional charge, but states no price for the special cutter). Two fiducials (1 mm copper in 2 mm mask openings) stand on the front ground pour, placed after routing by `tools/mark_p4_fiducials.py`, for a machine assembler; they do nothing for hand assembly and no harm. The contact row itself, its place and the magnets are the owner's choice (candidate B).

## What was checked, and how

- **Circuit files against their conventions** (`tools/check_p4_circuit.py`): every footprint exists, every pad is listed once, one source per supply net, and no net on module pad 21. 0 problems.
- **Schematic against the circuit files** (`tools/check_p4_schematic.py`): the schematic's netlist equals the circuit files, and KiCad's electrical rule check passes.
- **Board against the schematic and the fabricator's rules** (KiCad's design-rule check with zones filled, schematic parity on). See "Routing" for the result of the last build.
- **Fabrication files** (`tools/build_p4_fab.py`): nothing on the back silkscreen; the front silkscreen's footprint outlines are 0.15 mm (`tools/widen_p4_silk.py`; KiCad's stock 0.12 mm is under PCBWay's least line), except where a wider line would bring a pad opening nearer than before and under 0.15 mm, or other silkscreen nearer than before and under PCBWay's 0.127 mm (one line each at C303, C603 and R302, U602's four dots and one 0.3 mm line, Y301's arc), and nine filled marks; "x10" printed above TP104, the latch FET's gate pad, for a x10 probe only; the fab tool runs the pass again in memory and stops if it would widen anything; the front mask carries the board's name in three lines, cut over solid ground copper after routing (`tools/mark_p4_id.py`), and no other drawing; the back mask has only the lettering's and the contact row's openings and those of three other unplated holes (the LED's and the two dial windows); no via has a mask opening; the six contact holes are open on both faces; no paste on unfitted footprints; the numbers in the order note are taken from the drill files.
- **Pin-outs.** Each block's pin numbers were read from a stored or fetched datasheet page, cited in the circuit file, and checked by a second reader when the block was written.
- **Independent review, December 2.** Three reviewers (circuit, routing, fabrication) each followed by a challenger. It found one wiring error (the interrupt on pad 21), the unprotected TX and BOOT contacts, an order note that described an older board, and the routing weaknesses listed under "Routing". All are acted on. It confirmed on paper: the LED on the module's pins (under 3 mA a colour, never above 3.3 V plus a diode drop), the enable RC against Espressif's 50 microseconds, the bare ADC inputs, the fuse's part number, and that the Gerbers and drill files were sound.
- **Check of the fabrication files, December 2 and 3.** Three checkers read the regenerated package with their own Gerber and drill readers, and a second reader challenged each serious finding. The Gerbers and drill files are exact plots of the board (re-plotted and compared), with the right layers, holes, masks, paste and outline; every part number decodes to its value; quantities and the position file agree with the circuit files. Four things were wrong and are fixed: three of the four polarity marks were missing from the silkscreen (the tool listed the failure and went on; it now stops the build); the ground pour stood 0.1275 mm from the camera connector's pads (the fine clearance there is now for tracks and pads only: 0.25 mm); the order note said the 0.127 mm tracks were within 5 mm of J301 (they reach 7 mm; the note's figure is now measured) and that the antenna area had no copper on any layer (the front has the antenna); and several documents and circuit-file notes described parts that were removed. The second reader of the circuit-file corrections did not finish (the agents' spend limit was reached); those corrections were checked by machine to have changed text only.

## Routing

All 68 nets of the circuit are routed and nothing is unconnected (KiCad and the route report count 125, because every unconnected pin gets a net of its own). KiCad's rule check on the filled board reports four errors, all courtyard overlaps inside the control group (the switch between the two dials, and the LED's resistors: by design), and 125 warnings: two silkscreen warnings and 123 "footprint differs from library" warnings, one per footprint whose silkscreen outlines were widened. No track runs on the back. The build's own supply checks, 23 of them, all pass; a failed one stops the build.

The review found the supply copper weak: the router treats every net alike, so the cell's current ran on 0.4 mm tracks through single vias, and the module's 3.3 V depended on whatever was left of the pour. The supply copper is now laid by rule before the router and locked (`tools/route_p4_power.py`), and measured afterwards on the filled board (`tools/check_p4_routing.py`).

| What | Reviewed board | Now | Limit the build enforces |
|---|---|---|---|
| Cell pad to regulator input, tracks and vias (the FET not counted) | 171 mOhm, single vias | 22.5 mOhm on a 1.5 mm trunk, two or three vias at each of six layer changes | under 30 mOhm; at least 2 vias, none carrying over 0.85 of the current |
| Regulator pins to their nearest capacitor | 2.5 and 1.0 mOhm, front ground in two pieces | 0.67 and 0.65 mOhm, ground in one piece with 4 vias, 4 output vias into the pour | under 1.5 mOhm each; one piece; at least 3 vias each |
| Regulator output to module pad 85 | 29.4 mOhm | 7.8 mOhm; narrowest 3.3 V copper on the way 2.6 mm | width at least 2.0 mm |
| Module's 22 uF (C201) to pad 85 | about 18 mOhm, 16.7 mm away | 2.8 mOhm, 7.4 mm away, on the supply pads' own front copper | under 3.5 mOhm |
| Card socket supply pad to its capacitors | not measured | 5.0 mOhm, capacitors on one piece with 2 vias | under 10 mOhm |
| CAM_2V8, regulator to connector | 46.8 mOhm through two vias | 17.0 mOhm on the front, no via, both capacitors on the path | under 18.5 mOhm |
| CAM_1V8, CAM_1V2 | 20.5, 15.0 mOhm | 16.6, 13.1 mOhm | supply loads never behind a narrow track |
| Ground vias along the antenna's keep-out | VCELL and EN tracks 0.03 mm from the keep-out | a row of 15, largest gap 2.5 mm, 2.0 mm at the feed; nothing but ground and the two radio nets within 1.5 mm, on any layer | gap at most 3.0 mm, 3.5 mm at the feed; 0 other nets |
| Ground vias on the whole board | 81; farthest point from one 22 mm | 125, and two plated ground holes in pads; farthest point 7.4 mm | at most 9 mm |
| Ground vias at the camera connector's ground spine | 1 | 3 | at least 3 |
| Tracks on the back | 2 | 0 | 0 |

**What moved to make it fit.** The regulator group is turned half a turn, so its output leaves along the top edge and the cell trunk arrives from below. The module's 22 uF stands below the module's lower left corner. The 1.8 V and 1.2 V camera regulators each stand on their own pin's side of the connector. The enable network (R112, C108) stands right of the cell pads. The camera pairs are unchanged.

**How it was checked.** Two independent checkers measured the rebuilt board with their own code in three rounds, and planted faults on copies of the board (a via removed, a track thinned, a track on the back, a via in the logo's keep-out) to see that each check fails when it should. They refuted three of the routing pass's claims on the way; each became a rule or a check, and the last round found nothing that must be fixed. Each rebuilt the board and got the same copper.

**Left as it is, knowingly:**

- **The router has little margin.** It takes about seven minutes and uses five of its eight fresh attempts. A change to the placement or the rules may leave a net open and need work on the router; the build then says "not clean".
- **CAM_2V8's first 4.1 mm** (regulator to C308) is 0.3 mm wide instead of the class's 0.4 mm, because C310 stands 0.63 mm from C308. It is the one net excused from the width check, by name.
- **C302, C306 and C310** hang on 0.2 mm spurs. C302, a 1 uF at the 2.8 V regulator's output, is on 6.4 mm of track through two vias (15 mOhm). The 100 nF and 10 uF on the same output are on the wide path. C306, the 1 uF at the 1.2 V regulator's output, is on 8.1 mm of front track. C310, the 100 nF on the same rail, is on 6.9 mm of track through two vias. The 10 uF on that rail (C309) is on the wide path.
- **The 3.3 V pour is in eight pieces.** The clock and the orientation sensor sit on an island fed by 0.4 mm tracks, about 47 mOhm from the regulator. They draw milliamps.
- **Beside the antenna feed** there are two ground vias 0.95 mm from its centre line and the two row vias; `antenna.json` asks for four at 1.0 mm. The ground via left of the feed has its land 0.08 mm from the keep-out's edge, the only place it fits.
- **Switch-node and trunk widths** are held by the rule that lays them, with no separate measurement.
- **Six covered vias stand under the dials**, inside the 7.3 mm round each knob centre that `hardware/beta/README.md` asks to keep free of vias, pads and silkscreen: five at RV501 (1.5 to 5.2 mm from its centre) and one at RV502 (2.8 mm). The placer keeps pads out of those discs; nothing keeps the router's or the stitching pass's vias out. A covered via is no higher than a track, so the knob should not catch on it, but the rule is broken. Keeping them out means a change to the router, which has little margin; it was not tried.

The figures, each with its limit, are in `hardware/beta/p4/gxb.route-report.json` under "supply_checks". The reasons, the layouts that were tried and failed, and the constraints learned are in [docs/prototype/NOTES.md](../prototype/NOTES.md), the three entries of December 2 on the supply copper.

## Known weak points that are accepted

- **A bridge from the BAT+ contact to the 3V3 contact** puts the cell on the 3.3 V rail, above the chip's 3.6 V limit, and the fuse does not open. No order of the six contacts avoids it under the other rules. The bare ground outline round the pocket makes it likely that anything long enough to bridge also touches ground. The adapter must never join those two pins and must pull BOOT low only through a resistor.
- **No reset supervisor.** After power-off the rail takes an estimated 0.1 to 0.15 s to fall far enough for a clean restart. A second press inside that time may not start the chip.
- **The antenna is a copy on a different board, untuned.** Its copper is 1.7 mm from the cell's area (its keep-out 1.2 mm) and 4.4 mm from the nearer magnet. It should give a close-range link; its resonance is unknown until measured.
- **The camera pairs.** The clock pair and lane 0 are 0.127 / 0.127 mm for their whole length, and lane 1 for about 4.6 mm at the connector. Lane 1 is 5.9 mm longer than the clock, and lane 0 runs 6.3 mm beside the clock pair at a 0.15 mm gap. All are small against the bit period at 804 Mbit/s over these lengths; none was simulated.
- **0.127 mm copper outside the pairs.** The camera connector's fan-out has 0.127 mm tracks, and the router left three short stubs at 0.127 mm up to 7 mm from J301: CAM_CLK on the front and on layer 3, CAM_SCL on the front. Gaps of 0.127 mm are only between tracks and pads within 3 mm of J301; the ground pour keeps 0.25 mm from them. The order is 5/5 mil, which covers both.
- **The card is powered in download mode** since its switch was removed. An idle card drives none of the lines the boot ROM could use, so this is probably harmless; flash the first board once with a card in to find out.
- **Between the six contact dots** the back pour cannot fit, so that small clover-shaped area is mask over bare laminate and may read as a slightly different black.
- **Stack height** is about 4.9 mm nominal against the 5 mm target, and the cell's protection-board end is thicker than its body.

## Firmware must

- Write the sensor's OIF_CTRL (0x030c) = 0x00C2 in software standby: two lanes, clock true, the DATA1 pair inverted. The prototype's value gives no image on this board. If lane errors appear, try 0x0282.
- Set the camera bank (VO4) to 1.8 V from the bootloader hook before touching GPIO45 to 48.
- Drive HOLD high early; never enable a pull-down on the LED pins; light a colour by driving its pin low.
- Average the dial readings (no capacitors) and read the cell with the 0 to 1900 mV attenuation setting while the load is idle (the tap is at most 1.34 V).
- Enable the pin pull-ups that replace removed parts: card detect (GPIO7) and UART RX (GPIO38). Drive SCL push-pull, or use its pin pull-up at 50 kHz or less.
- Lower the card pins' drive strength if the clock rings (no series resistors).
- Keep the radio's enable (GPIO54) low until the radio is wanted; leave GPIO6 alone (it is the radio chip's wire).
- After power-on wait 20 ms and soft-reset the orientation sensor before use.

## The adapter (the full one is not designed yet)

A simple passive adapter, A1, exists: [hardware/beta/adapter](../../hardware/beta/adapter/README.md), six Harwin S7231-45R spring fingers, a 1 x 6 1.27 mm header and two 3 x 2 mm magnets; the supply, resistors and serial converter are wired to its header by hand under the rules below. The full adapter: six spring pins with rounded or crown tips on a 2.2 mm grid and two 3 x 1 mm magnets 13 mm apart, opposite poles to the camera's. `python3 tools/build_contacts_footprint.py` prints the pin places as seen on the adapter's contact face. Rules it must keep: BOOT to ground only through about 470 ohm; series resistors in both UART lines; a 3.3 V supply limited to between 500 mA and 1 A; a charger set to 210 mA or less on BAT+; never a link between BAT+ and 3V3. To program: hold BOOT low, apply 3.3 V, release. A first study of contacts, magnets and electronics, with the problems still to settle (among them that the firmware's HOLD latch defeats a power-cycle reset), is in [p4-adapter-study.md](p4-adapter-study.md). The same study answers whether the adapter can test its contacts before powering anything: yes, if every pin is high-impedance in both polarities and the hardware has cut-offs. Note that the bare gold outline round the pocket and the magnet collars are ground, so they become contacts when the adapter slips; the one-pitch rules in `misfit()` leave the collars out.

## To check with parts in hand

Before ordering, if a camera module is to hand:

1. **J301's orientation.** A half turn would put every signal on the wrong pad. Two sources agree with the footprint (even row toward the lens opening). The first is ST's photograph of the module's contact side, read two ways. The second is the routing of ST's own adapter, STEVAL-CAM-M0I (PCB4280D). On that board the flex runs straight from J2 to the head, as it does here. The J2 row on the head side drops pad by pad to vias, and three via pairs then feed J1's CSI pins. The row on the J1 side carries a single-ended bus. This was read from ST's product photo, at about 6 px per pin, by three independent readers on December 4. The direct test is still to lay a module on a 1:1 print and check that pin 01 on the flex lands on pad 1.

On the first bare board:

2. The module's pad 1 corner against the silkscreen, and the module's fit on its lands.
3. The LED's lands against the part (the footprint is the datasheet's pattern seen from the back, turned half a turn, not mirrored).
4. Dial terminals' reach and the switch's joggled terminals.
5. Card socket against its lands and its setback from the edge.
6. Magnets in their holes; the adapter's hold with six spring pins (the study estimates about 2 N for one pair of 3 x 1 mm discs, 3.9 N for two; adapter A1's 3 x 2 mm magnets give about 4.8 N for both pairs against at least about 2.2 N from its six fingers: measure the pull-off).
7. The camera's flex climbing from the connector through the slot with 0.9 mm to spare. **Check this before ordering if the module is to hand.** A December 4 check expects the flex to come up short if the head is flush with the back face. ST's photographs and figures give about 2.4 mm of free flex (range 2.1 to 2.7) between the head and the rigid stiffener. The climb is about 2.05 mm. The stiffener edge stops 0.60 mm back from the slot edge. So the flex needs about 2.55 mm even creased, and about 2.7 mm with 0.5 mm bends, at the nominal 0.9 mm gap. Sliding the head toward J301 gains at most about 0.2 mm, and it presses the flex against the slot edge. If the flex is that short, the fix needs no change to the board: pot the head about 0.5 to 0.8 mm toward the parts side, leaving a shallow pocket on the back face. Measured free flex of about 2.9 mm or more would make a flush head work. Sliding the head away from J301 takes up slack for any flex up to about 3.8 mm. Across the slot the head fits: the slot is 7.10 mm (6.90 at PCBWay's -0.2 mm). The head is 6.5 mm, or 6.66 mm over two flex tabs in the photograph.

On the first built board, before the module:

8. Feed 3.3 V at the contacts with no cell and measure what the regulator's output does to the latched node.
9. The three camera rails and the oscillator.

With the module on:

10. Time from power-off until a new press starts the chip (the bleed is 1 k; 330 ohm fits the same pads).
11. Download mode through the adapter, with and without a card.
12. A picture: lane mapping and polarity (OIF_CTRL).
13. The antenna's resonance and the link at arm's length, in the case, with the cell fitted.
14. Card clock ringing at 20 MHz and at full speed.

## Still owed

- The owner's yes or no on the table of decisions above, most of all the fuse, the three series resistors and the contact order.
- Whether to keep the 25 test pads and the unfitted bench footprints (the alternate regulator U103 with its seven parts, the card's protection array U402, the charge pads' protection diode D101, R307, LK301, C314, R413, C405, the antenna's two shunt positions). They cost nothing to buy and a little room.
- The enable divider R109/R110, the oscillator's 33 ohm (R301) and the enable capacitor's value were offered for removal and not answered.
- The full USB adapter's design (the passive adapter A1 exists: hardware/beta/adapter).
- A choice of microSD card with a low idle current.
- Datasheets not yet stored: Murata DFE201610E (the coil) and the ECS-2520MV oscillator. The fuse, the protection diode and TI's antenna note were stored on December 2.
- Stock and price were not checked for any part. One listing calls the 10 uF capacitor (GRM188R61A106KE69D, 104 to buy) discontinued and another shows it active: check before buying; any 10 uF 10 V X5R 0603 will do.
- Whether PCBWay's stencil form offers 0.08 mm, and its current capability pages: the fabricator's site could not be reached from this session.
- The cell's name: the stored Grepow specification calls it GRP292434-1C-1S1P-3.7V-210mAh; the parts list uses the distributor's shorter name.
- The six vias under the dials (see "Routing").
