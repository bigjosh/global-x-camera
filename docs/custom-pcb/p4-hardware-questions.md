# ESP32-P4 board: hardware questions before layout

**Status: written November 29, 2026 from a study of the stored module schematic, Espressif's documents and public sources. Nothing was built or measured. There is no ESP32-P4 hardware in hand. The STM32N6 design is frozen (see the [decision notes](../decisions/NOTES.md)). Figures marked as assumptions are assumptions.**

Five researchers each took one area and a reviewer checked them against each other and the stored documents. Where they disagreed, the reviewer's ruling is used and the other option is named as the alternative.

References: "DS" is Espressif's datasheet v0.7. "HDG" is its hardware design guidelines, printed page numbers. "TRM" is the technical reference manual, a pre-release v0.1 copy. "DS12968" is the sensor datasheet. "Schematic" is Waveshare's module schematic V1.1.

## What the module is

- Waveshare ESP32-P4-Module: an ESP32-P4NRW32X and an ESP32-C6 radio chip.
- 88 castellated pads, 22 per side, 1.0 mm pitch. None underneath, so it solders with an iron.
- Body 25.00 x 25.00 mm. Outer pad extent 26.50 x 26.50 mm.
- Pad 1 is at the top of the left edge. Numbering runs counter-clockwise.
- Height 3.30 mm, including its own 0.80 mm board (Waveshare's dimension image).
- Stack on the 1.6 mm board: 4.90 mm, plus a solder joint of about 0.05 to 0.1 mm (estimate).
- On the module: 16 MB flash, RAM in the chip package, both crystals, the core buck, the CSI reference resistor, and about 42 uF on the 3.3 V input.
- Not on the module: any protection on the 3.3 V input, any LED.
- Used up inside the module: GPIO14 to 19 (link to the radio chip, no pads), GPIO6, GPIO54 (radio enable), GPIO0 and GPIO1 (crystal).
- GPIO39 to 48, the SD slot 0 bank, are powered from the chip's own VO4 regulator, brought out on pad 66. Every other usable bank is wired to 3.3 V.

The board must supply:

- **3.3 V on pads 85 and 86:** 3.0 to 3.6 V (DS p.88), at least 380 mA for the module alone (HDG p.7). A later version reportedly says 430 mA (search snippet).
- **VBAT on pad 84:** absolute maximum 3.6 V (DS p.88), and it must not float. Tie it to 3.3 V, never to the cell.
- **The enable network on pad 87:** the schematic shows no pull-up and no RC. Waveshare's wiki says "default pulled high"; the schematic was trusted.
- **The radio hold-off on pad 82:** without a pull-down the radio chip leaves reset by itself about 10 ms after power-up.

## Must settle before schematic capture and layout

### 1. Camera control signals and the SD slot

The sensor's I2C, XSHUTDOWN and strobe are 1.8 V signals. Every usable bank is 3.3 V except GPIO39 to 48, which is also SD slot 0. Translate the camera lines, or give that bank to the camera?

**Documents:** a 3.3 V pin needs 2.475 V to read high (DS p.89). VO4 gives 0 V until firmware sets it (HDG p.9); Waveshare's wiki says 1.8 V. Slot 0 wants its pull-ups on VO4 and the card on 3.3 V (HDG p.17). Neither slot gives UHS speeds at 3.3 V.

**Default:** keep SD on slot 0 and translate the camera lines.

- I2C: two BSS138, with 1.8 k to 1.8 V and 2.7 k to 3.3 V, at 400 kHz. This circuit ran on the prototype's ST adapter.
- XSHUTDOWN: 1.0 k in series and 1.2 k to ground at the connector. It reads low while the pin floats.
- Strobe: SN74LV1T34 on 3.3 V. Alternate 74LVC1T45 on a compatible footprint.
- SD: 10 k pull-ups on CMD and D0 to D3 to pad 66. A pull-up to a 3.3 V rail would back-feed the unpowered bank.
- Firmware sets VO4 to 3.3 V before it turns the card's power switch on.
- Nothing needed before firmware runs may depend on pad 66 or GPIO39 to 48.
- The alternative is the camera on the VO4 bank at 1.8 V and SD on the other host slot (ESP-IDF's SDMMC_HOST_SLOT_1). It puts a firmware step before the sensor's rail and clock.

**Risk:** medium - the SN74LV1T34 thresholds come from a garbled search snippet, and VO4 is unmeasured.

**Needs the owner:** confirm the translators. Say whether the strobe is still wanted.

### 2. Main 3.3 V supply, the enable pin and the cell

What makes 3.3 V from a 3.0 to 4.2 V cell, what releases the enable pin, and can the 210 mAh cell supply it?

**Documents:** the cell is rated 1C, 210 mA, continuous (Grepow p.7). Its protection board allows 1 A and trips at 3 to 8 A (p.8). Espressif's 10 k and 1 uF on the enable pin takes 13.9 ms; for frequent power cycling it asks for a reset chip near 3.0 V (HDG pp.10-11). Estimated peak (assumption): 0.75 A on 3.3 V, about 1.0 A from a 3.0 V cell.

**Default:**

- TI TPS63802DLAR buck-boost at 3.30 V: feedback 560 k over 100 k, the kit's 0.47 uH coil, two 10 uF in, two 22 uF out beside pads 85 and 86.
- Enable divider 1 M over 750 k from the latched node: on at about 2.57 V, off at about 2.33 V.
- Its power-good drives pad 87, with 10 k to 3.3 V and 100 nF: about 1.4 ms.
- Unfitted footprints: 1 uF on pad 87, a SOT-23 open-drain supervisor (about 2.9 to 3.0 V, under 2 ms), and a bleed resistor on 3.3 V (about 330 ohm to 1 k).
- VBAT joins 3.3 V at the module.
- Read the regulator's power-good and shutdown pages before the values are frozen.
- Keep the cell for the beta. Firmware refuses a photo below about 3.3 V resting.
- The alternative, an LDO with a low-cell lock-out, is ruled out by the 3.0 V floor and the 1 A peaks.

**Risk:** medium - the cell is asked for peaks of about 4.7C, and the regulator's power-good and discharge behaviour at shutdown is unread.

**Needs the owner:** accept pulses of 2 to 5C for about 1 s on a 1C cell, or choose a higher-rate cell now. A new cell may change the cell pocket.

### 3. Latch strategy

The November 27 latch holds only while the shutter is pressed, and drops 10 to 23 ms after release. The press must outlast the time until firmware drives HOLD, and that time is unknown on this chip.

**Documents:** with the shutter held, the gate drive lasts about 170 ms at a 3.0 V cell (frozen parts list). Every GPIO floats at reset except GPIO35, the boot strap (DS Table 2-1). No pin holds the latch by default.

**Default:** lay out footprints that allow both options, and fit the self-timed kick.

- Kick: 1 uF from 3.3 V to the HOLD FET gate, 1 k from the pin, 470 k to ground in place of 10 k.
- It holds the board on for 0.45 to 0.94 s after every power-up. Any press over about 3 ms then works (assumption: regulator soft start).
- If firmware never asserts HOLD, the board turns itself off.
- Recompute the latch and kick margins for a 3.0 V cell sagging 0.2 to 0.3 V under load before the values are frozen.
- The alternative is "press until firmware asserts HOLD" with the 10 k pull-down. It fails on a v3.0 chip's double boot.
- Rejected: a fixed pull-up on the HOLD gate. A firmware hang would hold the board on.

**Risk:** high until a module is timed - without the kick, a slow or double boot leaves a dead board.

**Needs the owner:** confirm the kick: three parts, and up to about 0.9 s of on-time if firmware fails. Also whether 470 nF replaces 220 nF from gate to source (same footprint).

### 4. Sensor rails

The old 1.8 V rail is gone. Where do 2.8 V, 1.8 V and 1.2 V come from, and what turns them on?

**Documents:** the sensor needs 1.7 to 1.9 V, 2.65 to 2.95 V and 1.08 to 1.26 V (DS12968 p.31). The rails and clock may rise in any order while XSHUTDOWN is low (p.26). At about 1 A the cell node can sag to about 2.8 V (arithmetic).

**Default:**

- 2.8 V: TLV70028DDCR, now fed from 3.3 V, not the cell node.
- 1.8 V: a new LDO from 3.3 V, TLV70018DDCR class, for the sensor I/O, the oscillator and the 1.8 V pull-ups. Never from pad 66.
- 1.2 V: a new TLV70012DDCR from 3.3 V. The alternative is the kit's NCP115CMX120 fed from 1.8 V, if that LDO gives at least 200 mA.
- All three enables tied to their inputs, so the rails start with the latch. A 0 ohm option moves the enable to a GPIO.
- The 12 MHz oscillator stays, on 1.8 V, with 33 ohm at its output.

**Risk:** medium - the 1.8 V part was picked from memory, and the oscillator's start-up time is unread.

**Needs the owner:** no, beyond confirming that the rails stay on for the whole shot.

### 5. Placement draft and stackup

Does the 26.5 mm footprint fit with the cell, camera, SD socket, dials and switch, and on how many layers? No placement check has been made.

**Documents:** CSI pads 41 to 44 end the bottom edge; 45 and 46 are round the corner (schematic). Pairs: 100 ohm +/-10%, 10 mil within a pair, 30 mil between pairs (HDG p.25). The chip documents no lane or polarity swap (TRM pp.1550-1551). The sensor can remap its data lanes (Linux driver).

**Default:** make a new placement draft before the schematic is frozen.

- The module turns so pads 41 to 46 face the camera connector.
- Pairs under about 30 mm, on the top layer over solid ground, with no vias and no series parts.
- The cell sits beside the module, not under it.
- The buck-boost and coil keep away from the CSI corner and from pad 2.
- Courtyard about 27.0 x 27.0 mm, clear of the dial terminals and the card's path.
- Under the module: solder mask and tented vias only. Its bottom face is undocumented.
- Four layers: signals, solid ground, signals with a 3.3 V pour, and the back as one ground pour. Order impedance control for the pairs.
- Data lanes may swap order. No P/N swap on the clock; avoid one on data.
- Match lengths on our board only: 0.25 mm within a pair, 0.76 mm between pairs.

**Risk:** medium - the fit has not been drawn.

**Needs the owner:** confirm four layers in place of six. Say whether via dots on the back must be plugged and capped (extra cost).

### 6. Programming and recovery access

There is no USB connector and no charger. A flash takes tens of seconds to minutes, and the board stays on only while HOLD or force-on is held. How is it powered meanwhile, where do the pads go, and how is a closed camera updated?

**Documents:** GPIO35 low at reset selects download over UART0 or the USB serial port on GPIO24 and 25 (DS pp.36-39). GPIO36 has its pull-up on the module (schematic).

**Default:**

- One pogo cluster on the parts side: GND, force-on, EN, BOOT (GPIO35), UART TX and RX, USB D- and D+.
- The fixture holds force-on and feeds the latched node, or the cell pads, from a bench supply at about 3.7 to 4.0 V. It never drives 3.3 V.
- Footprints: about 1 k in series on the UART pads, 22 ohm on the USB pads, a 10 k pull-up on GPIO35 with no capacitor.
- The serial adapter runs at 3.3 V from the board's own 3.3 V test pad, so it cannot feed an unpowered board.
- No USB connector: it adds about 3.2 mm and breaks the 5 mm stack.
- Plan a bootloader that updates from a file on the SD card. The radio is held off, so there is no update over the air.

**Risk:** low for the pads and straps. The fixture power and the closed-camera update were added by the reviewer and carry no rating.

**Needs the owner:** where the cluster sits and whether the case exposes it. Whether an SD-card update is planned.

### 7. Radio

Is the radio never used on this revision? A yes keeps the layout simple.

**Documents:** pad 82 is GPIO54 and the radio chip's enable, with 10 k to 3.3 V and 1 uF on the module (schematic). GPIO54 floats at reset (DS p.16). The radio's RF output is on pad 2.

**Default:**

- 1.5 k from pad 82 to ground: 0.43 V at the radio's enable, 0.29 mA, no firmware involved.
- Pad 2 unconnected. No antenna keep-out. No series resistors on the CSI pairs.
- Order the plain module: 16 MB, no antenna connector.
- The alternative is to reserve a 50 ohm feed and an antenna keep-out at a board edge now. Adding them later moves parts.

**Risk:** low - the radio chip's reset threshold is assumed (about 0.25 x VDD); its datasheet is not stored.

**Needs the owner:** confirm the radio is never used on this revision. Confirm the module variant and a 4.90 to 5.00 mm stack.

### 8. One frozen pin table

The five reports put the same signals on different pads, and a double assignment is easy to miss.

**Documents:** the card-detect switch's polarity and pad are in Molex drawing SD-503398-003, which is still unread.

**Default:** adopt the draft table below. One person freezes it before capture.

**Risk:** not rated by the study.

**Needs the owner:** name who freezes the table. Confirm the orientation sensor moves to 3.3 V and shares the RTC's bus.

## Also to carry into the schematic

These do not block layout. The reviewer added the first six.

- **ESD:** ground the dial and switch metal. Put the SD series resistors beside the socket. Add unfitted footprints for an ESD array at the socket and a TVS on the charge pads.
- **Assembly order:** hot-plate everything except the module. Power from the bench and check 3.3 V, power-good and the sensor rails. Then iron-solder the module, with the pads tinned thinly so it sits flat.
- **Why that order:** an open feedback resistor would put about 5.7 V on a module rated 3.6 V. Waveshare also says the module should see reflow only once more.
- **Hang with HOLD high:** it drains the cell in well under an hour. No hardware change: firmware keeps a watchdog and a maximum-on timer.
- **Card power loss during a write:** firmware waits for the card's busy signal before it releases HOLD. Keep at least 10 uF at the socket.
- **Orientation sensor:** read the LIS2DW12 datasheet before capture. Its 3.3 V range is a recollection.
- **RTC:** supply pin on 3.3 V, the cell on its backup pin through 1 k with 1 uF, as on the frozen design.
- **Cell sense:** 1 M over 560 k on the latched node with 10 nF, on the 0 to 1.9 V range (1.51 V at 4.2 V).
- **Dials:** top end on 3.3 V, 100 nF on each wiper, on the 0 to 3.3 V range.
- **Test pads:** latched node, 3.3 V, pad 87, HOLD, XSHUTDOWN, the sensor clock, sensor-side SCL and SDA, the strobe, sensor GPIO0, the three sensor rails, one ground.

## Proposed pin table (draft)

**Draft. One owner must freeze it before schematic capture.** It starts from the module-pins researcher's table and applies the reviewer's changes.

| Signal | GPIO | Pad | Bank, voltage | Reset or boot behaviour | Board parts |
|---|---|---|---|---|---|
| CSI lane 0 N / P | dedicated | 41 / 42 | MIPI PHY | analog | 100 ohm pair |
| CSI clock P / N | dedicated | 43 / 44 | MIPI PHY | analog | 100 ohm pair |
| CSI lane 1 N / P | dedicated | 45 / 46 | MIPI PHY | analog | 100 ohm pair, turns the corner |
| Camera I2C SCL | GPIO10 | 25 | VDD_LP, 3.3 V | floats | BSS138, 1.8 k and 2.7 k |
| Camera I2C SDA | GPIO11 | 26 | VDD_LP, 3.3 V | floats | BSS138, 1.8 k and 2.7 k |
| Camera XSHUTDOWN | GPIO12 | 27 | VDD_LP, 3.3 V | floats | 1.0 k series, 1.2 k to ground |
| Camera strobe (input) | GPIO13 | 28 | VDD_LP, 3.3 V | floats | SN74LV1T34 |
| Test pads (exposure mirror, phase) | GPIO9, GPIO8 | 24, 23 | VDD_LP, 3.3 V | floats | pads only |
| Exposure dial | GPIO20 | 29 | VDD_IO_0, 3.3 V | floats | 100 nF |
| ASA dial | GPIO21 | 30 | VDD_IO_0, 3.3 V | floats | 100 nF |
| Cell sense | GPIO22 | 31 | VDD_IO_0, 3.3 V | floats | 1 M over 560 k, 10 nF |
| Spare analog | GPIO23 | 32 | VDD_IO_0, 3.3 V | floats | optional |
| SD D0 to D3 | GPIO39 to 42 | 67 to 70 | VO4 | bank unpowered until firmware | 10 k to pad 66, series R |
| SD CLK | GPIO43 | 71 | VO4 | bank unpowered until firmware | series R, unfitted C |
| SD CMD | GPIO44 | 72 | VO4 | bank unpowered until firmware | 10 k to pad 66, series R |
| SD pull-up supply | VO4 | 66 | - | 0 V until firmware sets it | pull-ups only |
| SD power enable | GPIO50 | 78 | VDD_IO_6, 3.3 V | floats | 10 k pull-down |
| SD card detect | not assigned | - | any 3.3 V bank | - | pull-up to 3.3 V |
| HOLD | GPIO28 | 55 | VDD_IO_4, 3.3 V | floats, no pull | kick network |
| LED red gate | GPIO29 | 56 | VDD_IO_4, 3.3 V | floats, no pull | 10 to 22 k pull-down |
| LED green gate | GPIO30 | 57 | VDD_IO_4, 3.3 V | floats, no pull | 10 to 22 k pull-down |
| LED blue gate | GPIO31 | 58 | VDD_IO_4, 3.3 V | floats, no pull | 10 to 22 k pull-down |
| RTC and orientation SCL | GPIO32 | 59 | VDD_IO_4, 3.3 V | input, no pull | 4.7 k to 3.3 V |
| RTC and orientation SDA | GPIO33 | 60 | VDD_IO_4, 3.3 V | input, no pull | 4.7 k to 3.3 V |
| Orientation INT1 | GPIO27 | 54 | VDD_IO_4, 3.3 V | floats; a USB default pin | none |
| Radio enable | GPIO54 | 82 | VDD_IO_6, 3.3 V | floats; module 10 k up, 1 uF | 1.5 k pull-down |
| UART0 TX | GPIO37 | 64 | VDD_IO_4, 3.3 V | input; the ROM prints here | pogo pad, 1 k series |
| UART0 RX | GPIO38 | 65 | VDD_IO_4, 3.3 V | input | pogo pad, 1 k series |
| BOOT | GPIO35 | 62 | VDD_IO_4, 3.3 V | input, weak pull-up | pogo pad, 10 k footprint |
| USB serial D- / D+ | GPIO24 / 25 | 50 / 51 | VDD_IO_4, 3.3 V | USB on; D+ pulled up | pogo pads, 22 ohm |
| EN | CHIP_PU | 87 | - | no RC on the module | power-good, 10 k, 100 nF |
| VBAT | - | 84 | - | must not float | tie to 3.3 V |
| 3.3 V | - | 85, 86 | - | - | 2 x 22 uF close by |
| Ground | - | 1, 3, 15, 33, 40, 47, 52, 83 | - | - | ground pour |

Notes on the table:

- **Card detect** has no pad yet. It goes on a 3.3 V pin outside GPIO39 to 48, so it reads before VO4 is on.
- **No SENSOR_EN pin:** the sensor regulators' enables are tied to their inputs.
- **HOLD and the LED gates** stay off GPIO26 and 27, which default to the USB function (DS p.17). An input such as INT1 is acceptable there.
- **GPIO37** is an input at reset (DS p.16). The ROM drives it once it starts printing.
- **GPIO10 to 13** are on VDD_LP. The datasheet's input-level footnote names the other banks only; treating VDD_LP the same is an assumption.
- **Sensor GPIO0** and a **shutter-state input** have no pin. Reserve a pad and an unfitted link for each.
- **Spare 3.3 V pins:** GPIO2 to 5 (pads 17 to 20, the JTAG pins), GPIO7 (22), GPIO26 (53), GPIO49 (77), GPIO51 to 53 (79 to 81).
- **Spare pins at the VO4 level:** GPIO45 to 48 (pads 73 to 76).

Module pads to leave unconnected:

- 2: radio RF output.
- 4 to 14: radio chip UART, JTAG and strap pins.
- 16 and 88: the 32.768 kHz crystal. Never select it as the slow clock.
- 21: GPIO6, wired to the radio chip.
- 34 to 39: DSI.
- 48 and 49: high-speed USB.
- 61 and 63: GPIO34 and GPIO36, boot straps.

## Can wait for the bench

- The pull-down value on pad 82: 1 k, 1.5 k and 2.2 k fit one footprint.
- The capacitor on pad 87 (100 nF or 1 uF) and whether the supervisor is fitted. Set from the measured 3.3 V rise and fall.
- Chip revision. Buy one module, read it with esptool, then order the other nine. Ask Waveshare whether R1 is fitted on v3 modules.
- Burning the eFuse that silences the ROM's boot print. It is one-time. Do it after bring-up.
- Measured press-to-HOLD and press-to-exposure times, and whether 50 to 70 ms is acceptable for the beta.
- RAW10 byte order, line alignment and the capture fallback order. All firmware.
- SD bus speed (20 or 40 MHz) and the fitted series-resistor and CLK-capacitor values.
- Camera I2C at 400 kHz or 1 MHz, and the count of register writes in the start sequence.
- The brown-out threshold and the low-cell lock-out voltage (about 3.3 V resting).
- A scope check of HOLD and the LED gate pins for power-up glitches.
- Strobe and frame-start trigger wiring. A pad and an unfitted 0 ohm link are enough for now.
- The optional shutter-state input divider. Reserve a pad; do not fit.
- Fitting the ESD array at the SD socket and the TVS on the charge pads. Footprints only for now.
- Radio chip test pads for reflashing it. Only if the radio is ever used.
- The bleed resistor on 3.3 V. Fit it if the bench shows partial resets on a fast second press.

## Parts: what carries over from the STM32 list

**Stock was not checked on a live page for any part.** The study's stock figures are regional pages or search snippets.

The verdicts are the power researcher's, for every row of the frozen [parts list](beta-parts-list.md). "Corrected" marks a row changed to follow the reviewer's rulings.

| Old row | Part | Verdict | Note |
|---|---|---|---|
| MCU | STM32N657X0H3Q | DROP | the module replaces it |
| Boot flash | W25Q128JWPIQ | DROP | flash is on the module |
| Main 1.8 V buck | TPS6282518DMQR | DROP | |
| Main buck coil | DFE201610E-R47M=P2 | KEEP WITH CHANGE | becomes the TPS63802 coil |
| 10 uF 0603 | GRM188R61A106KE69J | KEEP WITH CHANGE | new places, see below |
| Auxiliary load switch | TPS22918DBVR | KEEP WITH CHANGE | becomes the SD card switch |
| CT 470 pF | GRM1555C1H471JA01D | KEEP | about 850 us rise at 3.3 V |
| 1 uF 0402 | GRM155R61E105KA12D | KEEP WITH CHANGE | fewer places, see below |
| QOD link, 0 ohm | RC0402JR-070RL | KEEP | on the SD switch |
| Bypass link site | PMR03EZPJ000 | KEEP WITH CHANGE | SD-switch bypass only (corrected) |
| 3.3 V LDO for SD | NCP115CMX330TCG | DROP | |
| Sensor 2.8 V LDO | TLV70028DDCR | KEEP WITH CHANGE | fed from 3.3 V; enable tied to input (corrected) |
| Sensor 1.2 V LDO | NCP115CMX120TCG | KEEP WITH CHANGE | spare or alternate only |
| Latch P-FET | SI2333DDS-T1-GE3 | KEEP | peak about 1 A |
| Latch trigger network | 47 k, 10 k, 10 k, 10 uF, 1 k, 220 nF, 22 nF | KEEP | recompute margins under load |
| 22 nF gate-drain | GRM155R71H223KA12D | KEEP | |
| 220 nF gate-source | GRM155R71C224KA12D | KEEP | |
| Low-side FETs x4 | SI2312CDS-T1-GE3 | KEEP | gate drive is now 3.3 V |
| Internal SMPS coil | DFE201612P-1R0M=P2 | DROP | |
| MCU and SMPS decoupling set | AN5967 set | DROP | |
| 100 nF 0402 | GRM155R71C104KA88D | KEEP WITH CHANGE | about 10 to 12 per board |
| 22 uF 0603 | GRM188R60J226MEA0J | KEEP WITH CHANGE | TPS63802 output, 2 per board |
| V08CAP 4.7 uF | GRM155R60J475ME47D | DROP | |
| 2.2 nF snubber | CC0402KRX7R9BB222 | DROP | |
| 10 nF 0402 | CC0402KRX7R9BB103 | KEEP WITH CHANGE | cell-sense filter only, 1 |
| Ferrite | LSMCA160808T180NGR | DROP | |
| 10 k 1% | RC0402FR-0710KL | KEEP WITH CHANGE | new places, see below |
| 47 k 1% | RC0402FR-0747KL | KEEP | latch pull-up; second piece spare |
| 1.0 k 1% | RC0402FR-071KL | KEEP WITH CHANGE | more places, see below |
| 510 ohm 1% | RC0402FR-07510RL | KEEP | |
| 2.2 k I2C pull-ups | RC0402FR-072K2L | DROP | camera bus uses 1.8 k and 2.7 k (corrected) |
| 4.7 k RTC bus | RC0402FR-074K7L | KEEP | bus shared with the orientation sensor |
| RTC backup series 1 k | RC0402FR-071KL | KEEP | |
| 200 ohm and 2 ohm | RC0402FR-07200RL, RC0402FR-072RL | DROP | the CSI resistor is on the module |
| Cell divider | RC0402FR-071ML, RC0402FR-07560KL | KEEP | 2 of each: also regulator EN top and FB top |
| External core regulator kit | fallback table | DROP as a kit | see below |
| 32.768 kHz crystal | none | KEEP (no part) | the module has its own |
| 12 MHz oscillator | ECS-2520MVLC-120-CN-TR | KEEP | on the new 1.8 V rail |
| RTC | RV-3032-C7 | KEEP | supply on 3.3 V |
| Orientation sensor | LIS2DW12TR | KEEP | 3.3 V, on the RTC bus |
| Camera module | CAM-6G3-073CLR | KEEP | |
| Camera connector | BM28B0.6-30DS/2-0.35V(51) | KEEP | |
| SD socket | Molex 503398-1892 | KEEP | drawing still unread |
| RGB LED | XZMDKCBDDG45S-9 | KEEP | |
| LED resistors | 1.0 k, 510, 510 | KEEP | |
| Dials | RK10J11E0034 | KEEP | |
| Shutter switch | D2MQ-4L-105-1 | KEEP | |
| Cell | Grepow GRP292434, 210 mAh | KEEP | owner accepts pulses above 1C |
| ST-LINK header | FTSH-107 pads | DROP | pogo pads replace it |
| Debug probe | STLINK-V3MINIE | DROP | a 3.3 V serial adapter instead |
| Pogo fixture | none | KEEP WITH CHANGE | new pad set |
| 100 k 1% | RC0402FR-07100KL | KEEP WITH CHANGE | TPS63802 feedback bottom (corrected) |
| Remaining pulls and series | not set | KEEP WITH CHANGE | now SD parts, see new parts |
| Pads with no part | charge, force-on and others | KEEP WITH CHANGE | keep charge and force-on; drop the rest; add the pogo cluster |

Counts and the fallback kit:

- The power researcher counted about 11 of the 10 uF, 5 of the 1 uF and 16 of the 10 k per board. Recount at capture: the reviewer's changes move several places.
- The 1.0 k line gains the XSHUTDOWN series part, the kick series part and the UART pad footprints.
- TPS62825DMQR: not fitted. It is the alternate 3.3 V regulator, on its own footprint, good down to about a 3.2 V cell.
- The kit's second coil, its 10 uF and 22 uF capacitors, its links and its 10 k: keep, pooled into the lines above.
- The kit's 34.8 k, ERA-3AEB104V and 120 pF: drop.

### New parts

Each line says how sure the study is.

- **Waveshare ESP32-P4-Module**, plain 16 MB variant, 1 per board. The owner's choice of November 28. Buy one first.
- **TI TPS63802DLAR**, 3.3 V buck-boost, 1. Datasheet read, except its shutdown, compensation and layout pages. DigiKey product page 10715525.
- **Murata DFE201612E-R47M=P2**, optional coil, 0 or 1. It is on TI's list. 1.2 mm high.
- **750 k 1% 0402**, regulator enable divider bottom, 1. For example Yageo RC0402FR-07750KL: the number was formed from Yageo's code, not looked up.
- **TI TLV70012DDCR**, sensor 1.2 V LDO, 1. Same footprint as the 2.8 V part. DigiKey product page 2353660.
- **TI TLV70018DDCR**, sensor 1.8 V LDO, 1. Picked from memory. Not looked up.
- **BSS138 x2**, camera I2C translator. Nexperia BSS138BK or onsemi BSS138. The variants were not looked up.
- **1.8 k and 2.7 k 1% 0402**, camera I2C pull-ups, 2 each. Values from ST's adapter schematic.
- **1.2 k 1% 0402**, XSHUTDOWN divider bottom, 1.
- **TI SN74LV1T34DBVR**, strobe buffer, 1, only if the strobe is kept. Thresholds come from a garbled snippet: read its datasheet. Alternate SN74LVC1T45DBVR, as on ST's adapter.
- **1.5 k 1% 0402**, radio pull-down on pad 82, 1.
- **1 uF X7R 16 V 0603 and 470 k**, the HOLD kick, 1 each.
- **22 to 33 ohm 0402**, SD series resistors on CLK, CMD and data. For example Yageo RC0402FR-0722RL, not looked up.
- **33 ohm**, oscillator output series, 1.
- **No part number was chosen** for the lines above that give none.
- **Unfitted footprints, no parts chosen:** the supervisor on pad 87, the 3.3 V bleed resistor, the SD CLK capacitor, the ESD array, the charge-pad TVS, a PCA9306.
- **A 3.3 V USB serial adapter** replaces the ST-LINK probe. No part chosen.

## Boot time and the 50 ms rule

No ESP32-P4 timing was measured. No public boot-time measurement was found. All three estimates run from the press to firmware driving HOLD.

| Firmware | Press to HOLD | What sets it |
|---|---|---|
| Stock ESP-IDF, HOLD in the application | 0.3 s to several seconds | boot log at 115200 baud, application check, RAM test on 32 MB |
| Tuned ESP-IDF, HOLD in the application | about 15 to 45 ms | ROM, bootloader load, RAM set-up, RTOS start |
| HOLD from a bootloader hook or a custom bootloader | about 6 to 20 ms | rail rise, enable delay, ROM, bootloader size |

- **Add 12.5 ms** if the enable pin uses Espressif's 10 k and 1 uF.
- **Add 10 to 20 ms** while the ROM's boot print is on. Only a one-time eFuse turns it off.
- **Add 0 to 14 ms** if the flash power-up-wait eFuse is set. Whether Waveshare set it is unknown.
- **Chip revision.** The part number means revision v3.x (DS Table 1-1). On v3.0 only, a power-on boot can fail and a watchdog forces a second boot (erratum MSPI-749, fixed in v3.1).
- **Double boot cost.** HOLD would land at about 340 to 400 ms. That rests on a 325 ms watchdog figure that was not found in any document.
- **Which revision ships is unknown.** The shield hides the marking. Read each module with esptool before soldering it.

Paper timeline, press to start of exposure:

- **Best case: about 25 to 55 ms.** The study's summary says 25 to 45; its own table says 25 to 55.
- **With Espressif's enable RC, the ROM print on and XSHUTDOWN released from the application: about 60 to 100 ms.** The summary says 55 to 90.
- **With a v3.0 double boot: about 375 to 445 ms.**
- **Verdict: 50 ms is plausible but not assured.** The STM32N6 measured about 24 ms.

The best case needs the 100 nF enable network, sensor rails that start with the latch, the ROM print off, and XSHUTDOWN released from a bootloader hook. An unfitted RC footprint on XSHUTDOWN is the hardware alternative to the hook.

## Camera capture

**Expectation: full-speed capture should work.** Two lanes at 804 Mbit/s, RAW10 stored packed as received (1,916,420 bytes), the image processor bypassed, DMA straight into the module's RAM. This rests on precedent, not a demonstration.

- The receiver takes 2 lanes at 80 to 1500 Mbit/s each (TRM pp.1533-1534).
- The image processor stops at 1920 x 1080 (TRM p.1363). Our frame is 1364 lines tall, so it must be bypassed.
- Espressif's own drivers run a 2592 x 1944 sensor at 672 Mbit/s on two lanes. Our burst is about 20% above that.

If it fails, the fallback order is all firmware or sensor registers:

1. Crop to 1120 x 1364 and accept only the RAW10 data type.
2. Lower the lane rate to about 600, then 500, then 400 Mbit/s. Readout grows from about 11 ms to about 15, 18 and 22 ms.
3. RAW8, which loses 2 bits.

Excluded: capture in tiles to internal memory, and one lane.

**These are firmware matters. Capture needs no hardware hedge beyond routing both lanes correctly.** The owner is asked to accept that a fallback may lengthen readout by up to about 10 ms, after exposure starts, and at the last step cost 2 bits.

## Not verified

- **No hardware.** Boot time, peak and inrush current, capture, and behaviour under fast power cycling are unmeasured.
- **VO4's default.** Espressif says 0 V, Waveshare's wiki says 1.8 V, and the TRM shows it enabled at reset. The design assumes 0 V or unknown.
- **The enable pin.** The schematic shows no pull-up; the wiki says there is one. A part on another page cannot be excluded.
- **Chip revision** of the modules on sale, and whether resistor R1 is fitted on v3 modules.
- **The module's core buck** is not on Espressif's verified list. Nothing changes on our board. Restart from deep sleep is untested.
- **The radio chip's reset threshold** and its factory firmware. Its datasheet is not stored.
- **Boot figures.** The 325 ms watchdog figure was not found. The bootloader-hook mechanism is from recollection.
- **TPS63802.** Whether power-good falls when enable falls or the output sags. Whether the output is actively discharged. The kit coil's saturation against the 4 to 5.75 A limit.
- **Parts not looked up:** SN74LV1T34 thresholds, PCA9306, TLV70018DDCR, the BSS138 variants.
- **LIS2DW12.** Its 3.3 V range is a recollection. Its land pattern is not stored.
- **RV-3032.** Checked only in a third-party copy, which gives no limit on how fast its supply may fall.
- **The 12 MHz oscillator's** start-up time and enable pin.
- **The SD socket drawing:** detect polarity and pad.
- **Lane swaps.** The sensor's remap comes from the Linux driver. A P/N swap in low-power states is unverified.
- **RAW10 byte order** in bypass, and whether 1405-byte lines are padded.
- **Brown-out default.** The datasheet says 2.4 V (p.55), the older TRM 2.7 V.
- **The module's bottom face**, its internal CSI lengths and its supply current. The 3D model was not opened.
- **GPIO power-up glitches.** No data was found. The pull-downs are the protection until a scope check.
- **Search snippets only:** the 430 mA figure, forum reports of an enable pin stuck near 1.2 V and of partial frames, the RAM bandwidth. esp32.com could not be reached.
- **An open ESP-IDF issue** (#19361, title only) reports SD multi-sector timeouts on v3.2 chips.
- **Datasheet text extraction** lost minus signs. Read DS p.88 and p.90 as images before quoting them.
- **Stock** for every part.
