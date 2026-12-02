# ESP32-P4 board: hardware questions before layout

**Superseded in part, December 2, 2026.** This is the study the board started from. The board has since been built and cut down: the pin table, the programming contacts, the card's power switch and series resistors, the LED drive, the reset circuit and the test pads below are no longer all as built. The board as it stands is described by the [board report](p4-board-report.md), the pin table in the [build README](../../hardware/beta/p4/README.md) and the circuit files; the reasons are in the [decision notes](../decisions/NOTES.md) entries of December 2.

**Status: written November 29, 2026 from a study of the stored module schematic, Espressif's documents and public sources. On November 29 the owner chose to run the camera's control lines directly on the 1.8 V pin bank, set from an early boot hook, with the SD card on the second host; question 1, the pin table and the parts lists were rebuilt for that from two further paper checks and checked once. On November 29 the owner also answered the questions below. The chip revision, sharing the second SD host with the radio, and the latch timing were then researched and checked once, and this document was brought up to the design as it now stands. Nothing was built or measured. There is no ESP32-P4 hardware in hand. The STM32N6 design is frozen (see the [decision notes](../decisions/NOTES.md)). Figures marked as assumptions are assumptions.**

Five researchers each took one area and a reviewer checked them against each other and the stored documents. Where they disagreed, the reviewer's ruling is used and the other option is named as the alternative. Two further reports followed the owner's decision on question 1: one on the 1.8 V bank and the bootloader hook, one on the second SD host. A checker then read the rebuilt question 1 and pin table against the stored documents, and its corrections are applied. Three more reports followed the owner's answers of November 29: the chip revision, sharing the second SD host between the card and the radio, and the latch timing with the kept network. A checker read them against stored and fetched documents and ran its own latch model. Where it corrected a report, its correction is used.

References: "DS" is Espressif's datasheet v0.7. "HDG" is its hardware design guidelines, printed page numbers. "TRM" is the technical reference manual, a pre-release v0.1 copy. "DS12968" is the sensor datasheet. "Schematic" is Waveshare's module schematic V1.1. "ESP-IDF source" is Espressif's master branch as fetched on November 28 and 29, 2026 (commit 63cfb033). Its file paths have moved recently, so a pinned release may differ. "C6 DS" is Espressif's ESP32-C6 datasheet v1.6, fetched and not stored. "esp-hosted source" is Espressif's esp-hosted-mcu version 3.1.0 (commit a93becf4), fetched on November 29.

## What the module is

- Waveshare ESP32-P4-Module: an ESP32-P4NRW32X and an ESP32-C6 radio chip. Which chip revision ships is not stated (see Chip revision).
- 88 castellated pads, 22 per side, 1.0 mm pitch. None underneath, so it solders with an iron.
- Body 25.00 x 25.00 mm. Outer pad extent 26.50 x 26.50 mm.
- Pad 1 is at the top of the left edge. Numbering runs counter-clockwise.
- Height 3.30 mm, including its own 0.80 mm board (Waveshare's dimension image).
- Stack on the 1.6 mm board: 4.90 mm, plus a solder joint of about 0.05 to 0.1 mm (estimate).
- On the module: 16 MB flash, RAM in the chip package, both crystals, the core buck, the CSI reference resistor, and about 42 uF on the 3.3 V input.
- Not on the module: any protection on the 3.3 V input, any LED.
- Used up inside the module: GPIO14 to 19 (link to the radio chip, no pads), GPIO6, GPIO54 (radio enable), GPIO0 and GPIO1 (crystal).
- The radio link on GPIO14 to 19 reaches host slot 1 through the GPIO matrix. The card uses the same host on its own pins, so firmware gives the host to one of them at a time (question 7).
- GPIO39 to 48 are powered from the chip's own VO4 regulator, brought out on pad 66, with 11.1 uF on the module (C36 10 uF, C35 100 nF, C48 1 uF; schematic).
- They are SD slot 0's pins. This board sets the bank to 1.8 V and gives it to the camera's control lines.
- Every other usable bank is wired to 3.3 V.

The board must supply:

- **3.3 V on pads 85 and 86:** 3.0 to 3.6 V (DS p.88), at least 380 mA for the module alone (HDG p.7). A later version reportedly says 430 mA (search snippet).
- **VBAT on pad 84:** absolute maximum 3.6 V (DS p.88), and it must not float. Tie it to 3.3 V, never to the cell.
- **The enable network on pad 87:** the schematic shows no pull-up and no RC. Waveshare's wiki says "default pulled high"; the schematic was trusted.
- **The radio hold-off on pad 82:** without a pull-down the radio chip leaves reset by itself about 10 ms after power-up.

## Must settle before schematic capture and layout

Where the eight questions stand after the owner's answers of November 29:

- **1. Camera lines:** decided. Direct on the 1.8 V bank, no translator hedge.
- **2. Supply and cell:** decided. The 210 mAh cell stays; pulses of about 1 A are accepted; firmware staggers the loads.
- **3. Latch:** decided. The shutter-held network stays with its present values (47 k, 10 uF, 220 nF); the longer set is a bench change.
- **4. Sensor rails:** unchanged.
- **5. Layers:** decided. Four layers, the back kept free of tracks if possible, ordinary covered vias, placed in a tidy pattern where routing allows.
- **6. Programming:** decided. Five pogo pads (ground, 3.3 V in, UART TX, UART RX, BOOT), updates from the SD card, no USB connector. Open: what drives the module's enable pin when the fixture feeds 3.3 V.
- **7. Radio:** researched. Off by default but usable, taking turns with the card on the second SD host. A minimal antenna goes on the board for close-range use; its form and place are set with the placement draft.
- **8. Pin table:** rebuilt without the hedge. Still to be frozen by one person.

### 1. Camera control signals and the SD slot

The sensor's I2C, XSHUTDOWN and strobe are 1.8 V signals. Every usable bank is 3.3 V except GPIO39 to 48, which is also SD slot 0. Translate the camera lines, or give that bank to the camera?

**Decided by the owner on November 29:** give the bank to the camera. Our own code sets it to 1.8 V from a bootloader hook, the camera lines go straight to its pins with no translators, and the card moves to the second SD host (ESP-IDF's SDMMC_HOST_SLOT_1) on 3.3 V pins. This reverses the first answer of the same day, which chose translators and the card on slot 0. Two further reports then checked the plan on paper. It works on paper. Nothing was measured.

**Documents:**

- The bank's supply may be 1.65 to 3.6 V (DS p.88). VO4 regulates 0.5 to 2.7 V at up to 50 mA, or passes 3.3 V in bypass (DS pp.32-33, TRM p.858).
- The module puts 11.1 uF on VO4: C36 10 uF and C35 100 nF at the bank's supply pin, C48 1 uF at the output (schematic). At 50 mA that charges to 1.8 V in about 0.4 ms (arithmetic from TRM p.859).
- VO4's accuracy and start-up time are in no datasheet. ESP-IDF's documentation says "a deviation of approximately 50-100mV".
- Pad 66 before software: 0 V (HDG p.9; ESP-IDF headers for both chip revisions), 1.8 V (Waveshare's wiki; the TRM's reset rows, which match VO1's) or about 1.1 V (a forum report, search snippet; the value of an enabled but unset VO4).
- The chip's pin levels are tabulated at 3.3 V only: 0.75 and 0.25 x VDD, input at most VDD + 0.3 V (DS p.89). Scaled to 1.8 V they are 1.35 V and 0.45 V (assumption).
- The sensor reads 0.7 and 0.3 x VDDIO, accepts up to VDDIO + 0.3 V, and must never see more than 2.5 V (DS12968 pp.31, 33). Its rails and clock may rise in any order while XSHUTDOWN is low (p.26).
- The second-stage bootloader calls a user hook as its first statement, after only the mask ROM (ESP-IDF source, bootloader_start.c). The regulator's low-level header works there; the regulator driver and the I2C driver do not (ESP-IDF source).
- ESP-IDF's own start-up code never touches VO3 or VO4 (report's search of part of the source). Its SD example does: it defaults to regulator 4 and sets 3300 mV (ESP-IDF source).
- GPIO39 to 48 are high impedance with inputs off at reset, are not strapping pins, and carry no part on the module (TRM p.439, DS p.16, schematic).
- Slot 1 reaches any pin through the GPIO matrix: 3.3 V, 4-bit, 20 or 40 MHz. Slot 0 cannot leave GPIO39 to 48 (HDG p.17, ESP-IDF source). No timing is published for the matrix path.

**Default:**

- Camera: SCL GPIO45, SDA GPIO46, XSHUTDOWN GPIO47, strobe GPIO48 (pads 73 to 76). No translator.
- I2C pull-ups: 2.2 k from SCL and SDA to pad 66. Never to the sensor's 1.8 V rail and never to 3.3 V. On the sensor rail they would hold pins of an unpowered bank at 1.8 V, about 0.55 mA per line (arithmetic, clamp diode assumed).
- Pad 66 carries the two pull-ups, an optional 100 nF and a test pad. Nothing else.
- XSHUTDOWN: 1.0 k in series at the module pad and 22 k to ground at the connector. The sensor stays in reset before the hook and after any processor reset.
- Strobe: 1.0 k in series, and an unfitted 100 k pull-down footprint. It now costs one resistor, so it stays.
- Every line between the bank and the sensor is open-drain with its pull-up on pad 66, or has at least 1 k in series.
- Levels with VO4 at 1.7 to 1.9 V: bus high is at least 1.70 V against the 1.33 V the sensor needs, and at most 1.90 V against its 2.0 V limit (arithmetic).
- XSHUTDOWN high is 1.63 V if the pin drives to its rail, which a 74 uA load should allow (arithmetic, assumption). The datasheet guarantees only 0.8 x VDD, and only at 3.3 V (DS p.89); that would give 1.30 V against 1.19 to 1.33 V needed. Measure it on the first board.
- The hook, in order: HOLD high. For VO4: current limit on; bypass bit off; reference and multiplier for 1800 mV; mode control forced to software (FORCE_TIEH_SEL = 1, TIEH_SEL = 0); only then XPD = 1. Wait at least 1 ms, limit off, select the GPIO function on the four pins, XSHUTDOWN high. It uses local variables only: the bootloader clears its static memory afterwards (ESP-IDF source).
- The order matters. VO4's bypass select comes through a multiplexer whose selector is undefined until software forces it; two of its inputs are the SD hosts and one is a fixed bypass (TRM p.858, figure 13.4-4; ESP-IDF source, ldo_ll.h). Bypass is 3.3 V.
- The sensor answers about 14 ms after XSHUTDOWN (earlier study). Its register writes therefore fall in the application, with the normal I2C driver. In the hook only bit-banged I2C is possible.
- Firmware rule the hardware depends on: VO4 is only ever 1800 mV, regulated, with its mode control forced to software and TIEH_SEL left at 0. Never bypass, never 3300 mV, never TIEH_SEL 1, 2 or 3, and never handed to the SD power driver by any route. esp-hosted has an option that would do it (question 7). One slip puts 3.3 V on pins rated 2.5 V; the resistors hold the current to about 1 mA per line (arithmetic) but do not make it safe.
- SD: slot 1, 4-bit, on GPIO8 to 13 (pads 23 to 28) in the order D1, D0, CLK, CMD, D3, D2, or its mirror. Card detect on GPIO7 (pad 22). Power enable stays on GPIO50 (pad 78).
- SD pull-ups: 10 k on CMD and D0 to D3, to the switched card rail. Series-resistor footprints on all six lines, the CLK one close to pad 25. Unfitted pull-up and capacitor footprints on CLK.
- Firmware names slot 1, width 4 and all six pins itself. ESP-IDF's default pin set is GPIO39 to 48 (ESP-IDF source), which are now the camera's bank.
- Start at 20 MHz. 40 MHz is a bench option after a sampling-phase sweep.
- Nothing needed before the hook runs, or needed if it never runs, may sit on pads 66 to 76. HOLD stays on GPIO28.
- No translator hedge. The owner dropped it on November 29 ("No translate needed"). The board carries no translator footprints, no selector links and no series links at pads 73 and 74.
- GPIO49 and GPIO51 to 53 (pads 77, 79 to 81), which the hedge had reserved, are spare again.
- The alternative was the first answer: translators on 3.3 V pins and the card on slot 0. The board keeps no provision for it, so a change back means a new layout.

**Risk:** medium - pad 66 before software, VO4's accuracy and the chip's thresholds at 1.8 V are in no document, and one firmware slip puts 3.3 V on the sensor's pins. With the hedge gone, the board has no fallback if the direct connection fails. A boot that skips the hook (download mode, a bootloader built without it) leaves the camera unreachable, which is safe.

**Needs the owner:** no. Decided on November 29: the camera lines run on the 1.8 V bank and the board carries no translator hedge. The radio's link keeps a host after all, in turn with the card (question 7).

### 2. Main 3.3 V supply, the enable pin and the cell

What makes 3.3 V from a 3.0 to 4.2 V cell, what releases the enable pin, and can the 210 mAh cell supply it?

**Decided by the owner on November 29:** the 210 mAh cell stays. Pulses of about 1 A for about 1 s are accepted. Firmware staggers the loads so that the peak is lower.

**Documents:** the cell is rated 1C, 210 mA, continuous (Grepow p.7). Its protection board allows 1 A and trips at 3 to 8 A (p.8). Espressif's 10 k and 1 uF on the enable pin takes 13.9 ms; for frequent power cycling it asks for a reset chip near 3.0 V (HDG pp.10-11). Estimated peak (assumption): 0.75 A on 3.3 V, about 1.0 A from a 3.0 V cell.

**Default:**

- TI TPS63802DLAR buck-boost at 3.30 V: feedback 560 k over 100 k, the kit's 0.47 uH coil, two 10 uF in, two 22 uF out beside pads 85 and 86.
- Enable divider 1 M over 750 k from the latched node: on at about 2.57 V, off at about 2.33 V.
- Its power-good drives pad 87, with 10 k to 3.3 V and 100 nF: about 1.4 ms.
- Unfitted footprints: 1 uF on pad 87, a SOT-23 open-drain supervisor (about 2.9 to 3.0 V, under 2 ms), and a bleed resistor on 3.3 V (about 330 ohm to 1 k).
- VBAT joins 3.3 V at the module.
- Read on November 30 (datasheet stored in `datasheets/power`): power-good is open drain, sinks 1 mA, is low whenever enable is low, and is undefined with the output under 1.8 V and the input under lockout; it falls about 14 us after the output drops below 90%. See question 6 for what that means on the programming fixture.
- The 210 mAh cell stays. Firmware refuses a photo below about 3.3 V resting.
- Firmware staggers the loads. The heavy ones (card, sensor streaming, LEDs) start only after HOLD, so the latch's start window sees only the boot load (question 3).
- The card and the radio are never on together (question 7). The radio's transmit peak, about 354 mA at 3.3 V (C6 DS p.66), therefore never adds to a card write.
- No further staggering order has been worked out. It is firmware work and waits for measured currents.
- At 1 A the regulator's enable divider is the tightest limit at a low cell: about 2.71 V at the latched node from a 3.0 V cell, with the pack at 230 milliohm, against the 2.33 V off threshold (arithmetic; Grepow p.7). Recheck it once the pack's DC resistance is known.
- The supervisor and bleed footprints also cover the brown-out difference between chip families: 2.4 V on v3, 2.7 V reported before v3.
- The alternative, an LDO with a low-cell lock-out, is ruled out by the 3.0 V floor and the 1 A peaks.

**Risk:** medium - the cell is asked for peaks of about 4.7C, and the regulator's power-good and discharge behaviour at shutdown is unread.

**Needs the owner:** no. Decided on November 29: the cell stays, the pulses are accepted, and firmware staggers the loads.

### 3. Latch strategy

The November 27 latch holds only while the shutter is pressed. The press must outlast the time until firmware drives HOLD. How long is that, and do the present values cover it?

**Decided by the owner on November 29:** keep the existing shutter-held start network, with no self-timed hold added. Only component values may change, if the time it holds has to be longer. A study then worked the timing out on paper and a checker ran its own model against it. Nothing was measured.

**Documents:**

- The network (frozen parts list): P-FET SI2333DDS in the cell line and N-FET SI2312CDS for HOLD. An SPDT shutter with the trigger capacitor, 10 uF, on its common. 1 k on the NC contact to reset the capacitor. 10 k from the NO contact to the gate. 10 k from the HOLD FET's drain to the gate, with the force-on pad on that drain. Gate to source: 47 k and 220 nF. Gate to drain: 22 nF.
- "Full drive" below means more than 1.8 V between gate and source. That row guarantees 63 milliohm at 1 A. The 1.5 V row is specified at 0.5 A only (SI2333DDS datasheet p.2).
- Every GPIO floats at reset except GPIO35, the boot strap (DS Table 2-1). No pin holds the latch by default.
- HOLD is the first thing our bootloader hook sets. The hook is the bootloader's first statement, after only the mask ROM (ESP-IDF source, bootloader_start.c). The time from reset to the hook is not documented for this chip.
- On a normal boot HOLD arrives about 6 to 20 ms after the press (estimate, boot-time section).
- If the first boot attempt fails and a watchdog forces a second, HOLD arrives at about 0.67 s: 650 ms of watchdog and a normal boot (paper figure, see Chip revision).
- The timings below are hand arithmetic and two small circuit models, the study's and the checker's. Neither is SPICE. Both assume a load of 0.5 W before HOLD (assumption). The study takes the pack at its 230 milliohm limit (Grepow p.7).

**What the present values give** (47 k, 10 uF, 220 nF):

- Shutter held, no HOLD: full drive for about 0.17 s at a 3.0 V cell and 0.36 s at 4.2 V.
- The latched node then collapses between 0.27 and 0.71 s. The last figure is for a typical FET at a full cell (study's model).
- Shutter released without HOLD: the board drops about 7 to 18 ms later (the two models together).
- A HOLD pin that floats across a chip reset is tolerated for about 7 to 15 ms once the shutter is released (study's model).
- With HOLD from the hook at 6 to 12 ms, a press of 1 to 6 ms latches. A quick tap cannot fail.
- With HOLD at 45 to 100 ms, the press must last 30 to 95 ms. A quick tap can fail.
- At 1 A with HOLD on, a 3.0 V cell leaves 2.28 V of gate drive, which is still full drive. The load takes drive away only through the cell's sag (arithmetic).

**Why they do not cover a failed first boot attempt:**

- The second attempt sets HOLD at about 0.67 s. Full drive has ended at 0.17 to 0.36 s.
- The checker's ruling: the present values fail this case at any cell voltage.
- The result is a dead press. The board turns off cleanly, because HOLD was never set or is lost.
- A failed first attempt is the v3.0 chip's erratum, but double boots from other causes are reported on other revisions too (see Chip revision).

**Proposed starting fit: three value changes on the existing footprints.**

- Gate to source resistor: 100 k in place of 47 k (0402).
- Trigger capacitor: 22 uF in place of 10 uF (0603).
- Gate to source capacitor: 470 nF in place of 220 nF (0402).
- The other parts stay: both 10 k, the 22 nF gate to drain, the 1 k reset.
- These three values are the study's proposal as corrected by the checker. They are a starting fit, not a decision. The owner may fit the present values instead.
- Shutter held, no HOLD: full drive for about 0.95 s at a 3.0 V cell and 1.8 s at 4.2 V.
- With the trigger capacitor 30% low: about 0.65 s at 3.0 V. The 30% is an allowance, not a datasheet figure.
- Against 0.67 s that is about 1.0 times in the low case. On full drive the margin is thin.
- The latched node itself stays up at least 1.1 s (study's model) or 1.3 to 1.5 s (checker's model, capacitor 30% low). That is about 1.7 times. It is enough, because the load before HOLD is small.
- A HOLD pin that floats across a reset is tolerated for about 35 to 75 ms once the shutter is released. While the shutter is held, the start window covers the gap. The gap only matters for a failed first boot after a short tap.
- At 1 A with HOLD on, a 3.0 V cell leaves 2.52 V of gate drive.

**What the proposed values cost:**

- Power-off takes about 45 to 80 ms after HOLD is released, in place of 10 to 18 ms.
- If the shutter is still held when HOLD is released, the board stays on for 2 to 3.5 s, in place of 0.4 to 0.7 s.
- Turn-on is 1 to 1.5 ms later: 2.4 to 3.4 ms at a 3.0 V cell.
- The trigger capacitor resets through the 1 k with a time constant of 22 ms, in place of 10 ms. After a normal shot a release of about 33 ms restores 95% of the window, and an immediate second press still has about 0.78 s. After a long press with no HOLD, release for about 85 ms.
- The leakage margin halves. The off FET turns itself on at 4 uA through 100 k, against 8.5 uA through 47 k. The guaranteed leakage at 25 C is at most 1.1 uA. At the 70 C limits either value fails on paper (SI2312CDS and SI2333DDS datasheets p.2).
- The start-up surge barely changes: 0.15 to 0.27 A into 20 uF on the latched node (assumed), against the pack's 3 A minimum trip (Grepow p.8).

**Other values the same pads take** (bench options, none proposed):

- 1 uF gate to source: a tolerated HOLD gap of about 70 to 130 ms. Power-off then takes about 70 to 135 ms and turn-on is a few ms later (checker's arithmetic). Measure the reset-to-hook time first.
- 47 k, 47 uF and 470 nF: keeps the leakage margin. Full drive 0.81 s, or 0.56 s with a low capacitor, which is short of 0.67 s. Only 13 to 29 ms of grace after release. Needs a new part.
- 68 k, 22 uF and 470 nF: full drive 0.60 s, short of 0.67 s.
- 470 ohm in the reset position: the two release times above fall to about 15 and 40 ms, with at most 8.9 mA through the contact.
- Never 100 k with 47 uF: with the shutter held, the capacitor's own leakage could bias the gate to about 0.36 V.
- If 47 nF is ever fitted gate to drain, fit 470 nF gate to source with it.

**Fault cases:**

- **Firmware never sets HOLD.** The board turns itself off. Shutter released: about 35 to 75 ms later with the proposed values, 7 to 18 ms with the present ones. Shutter held: after 1.1 to 3.2 s, or 0.27 to 0.71 s, then up to about 1 s of regulator restart attempts. It then stays off with no current path. The card is unpowered throughout.
- **First boot attempt fails, shutter still held.** The proposed values keep the board up until the second attempt sets HOLD, with the paper margin above. The present values give a dead press.
- **First boot attempt fails after a short tap.** It works only if HOLD was set before the fault and the pin then floats for less than the tolerated gap. Where the fault stops is in no document. Otherwise the board turns off.
- **The failed boot waits for the bootloader's 9 s watchdog** and not the 650 ms one. No capacitor value covers that.
- **Firmware hangs with HOLD set.** Nothing in this network turns the board off, with any values. It runs until the pack cuts out at 2.8 V (Grepow p.8). Only a firmware watchdog and a maximum-on timer help.
- **Shutter held for a long time.** One photo, then the 2 to 3.5 s tail, then off, with no drain while it stays held. If firmware idles at high current in the tail, a restart at its end can reach the hook and take a second photo.
- **Contact bounce.** It is filtered. Bounce cannot reset the trigger capacitor.
- **A 1 ms contact closure,** for example from a hard knock, can start a shot when HOLD comes from the hook. This is inherent in making quick taps work. 470 nF roughly halves the drive such a closure produces.

**Firmware rules the latch depends on:**

- HOLD is the first statement of the hook on every reset reason, watchdog resets included. The hook must be safe to run twice.
- After releasing HOLD, firmware never restarts. It drops at once to the lowest-current state, so the restart attempts at the end of a held-shutter tail cannot reach the hook.
- Still running about 150 ms after releasing HOLD means the shutter is still held. Firmware can use that to refuse another shot.
- After a watchdog reset that follows a started application, firmware releases HOLD and does not shoot again.
- Before releasing HOLD: sensor to standby, XSHUTDOWN low, card idle.
- The ROM boot print stays off and the enable network stays short. With the proposed values a tap is safe for HOLD up to about 40 ms.
- Pad hold could keep GPIO28 high through a watchdog reset on a v3 chip. Treat it as an extra until measured. The hardware does not depend on it.

**The schematic must carry:**

- Footprint sizes: trigger capacitor 0603 (takes 10, 22 or 47 uF). Gate to source and gate to drain capacitors 0402 (220 or 470 nF; 22 or 47 nF). All five resistors 0402 (gate to source 47, 68 or 100 k; reset 1 k or 470 ohm).
- The HOLD FET's gate keeps its 10 k pull-down, with a 0402 series position from GPIO28 (0 ohm or 1 k).
- Test pads: P-FET gate, HOLD at the HOLD FET's gate, force-on at the HOLD FET's drain, the top of the trigger capacitor at the switch common, the latched node, the raw cell at the charge + pad, 3.3 V, pad 87, and a ground pad beside them.
- The gate pad is marked "x10 probe only". A 1 megohm probe shifts the gate drive by 0.2 to 0.4 V and can turn the FET on. A 10 megohm probe adds 20 to 40 mV.
- Every latch part sits where an iron reaches it with the cell and the module fitted: not under the cell, its protection board or the module.
- The raw-cell rule of the frozen list: only the FET's source, the gate to source resistor and capacitor, the charge pads and the RTC's backup resistor sit ahead of the latch.
- The reserved, unfitted shutter-state pad stays. If it is ever used, it senses the trigger capacitor's node through at least 4.7 megohm, so a held shutter does not bias the gate in the off state.

**Given up:** by declining the self-timed hold the owner gives up independence from the length of the tap: the board cannot keep itself on after the shutter is released, so a boot that reaches HOLD late needs a held press, not a tap.

**Risk:** not rated by the latch study. It stays open until a module is timed: the 0.67 s is a paper figure, and the proposed values' margin over it is thin.

**Needs the owner:** no. Decided on November 29: fit the present 47 k, 10 uF and 220 nF ("Keep latch values, we can always swap passives if we need to extend time"). The proposed 100 k, 22 uF and 470 nF fit the same pads if a chip that fails its first boot attempt turns up. With the present values such a press is lost and the user presses again. With either set a 1 ms contact closure can take a photo.

### 4. Sensor rails

The old 1.8 V rail is gone. Where do 2.8 V, 1.8 V and 1.2 V come from, and what turns them on?

**Documents:** the sensor needs 1.7 to 1.9 V, 2.65 to 2.95 V and 1.08 to 1.26 V (DS12968 p.31). The rails and clock may rise in any order while XSHUTDOWN is low (p.26). At about 1 A the cell node can sag to about 2.8 V (arithmetic).

**Default:**

- 2.8 V: TLV70028DDCR, now fed from 3.3 V, not the cell node.
- 1.8 V: a new LDO from 3.3 V, TLV70018DDCR class, for the sensor I/O and the oscillator.
- The I2C pull-ups are not on this rail: they go to pad 66, so the lines stay at 0 V while the bank is off.
- The rail is never fed from pad 66, and pad 66 never from the rail.
- The rail and VO4 are separate regulators. With VO4 at 1.7 to 1.9 V and the rail at 1.76 to 1.84 V (2% assumed), every line stays inside the sensor's VDDIO + 0.3 V limit (arithmetic).
- 1.2 V: a new TLV70012DDCR from 3.3 V. The alternative is the kit's NCP115CMX120 fed from 1.8 V, if that LDO gives at least 200 mA.
- All three enables tied to their inputs, so the rails start with the latch. A 0 ohm option moves the enable to a 3.3 V GPIO, never to one on pads 67 to 76.
- The 12 MHz oscillator stays, on 1.8 V, with 33 ohm at its output.

**Risk:** medium - the 1.8 V part was picked from memory, and the oscillator's start-up time is unread.

**Needs the owner:** no, beyond confirming that the rails stay on for the whole shot.

### 5. Placement draft and stackup

Does the 26.5 mm footprint fit with the cell, camera, SD socket, dials and switch, and on how many layers? No placement check has been made.

**Decided by the owner on November 29:** four layers. No tracks on the back if possible. Where one is needed it is allowed, and such tracks are laid out artfully, for example all in the same direction.

**Documents:** CSI pads 41 to 44 end the bottom edge; 45 and 46 are round the corner (schematic). Pairs: 100 ohm +/-10%, 10 mil within a pair, 30 mil between pairs (HDG p.25). The chip documents no lane or polarity swap (TRM pp.1550-1551). The sensor can remap its data lanes (Linux driver). By the pad order on the schematic symbol and the earlier study's reading of the land pattern, the camera's control lines leave pads 73 to 76 on the top edge, with pad 66 at the top of the right edge. The card's bus leaves pads 23 to 28 at the left end of the bottom edge, with card detect on pad 22 round the corner.

**Default:** make a new placement draft before the schematic is frozen.

- The module turns so pads 41 to 46 face the camera connector.
- Pairs under about 30 mm, on the top layer over solid ground, with no vias and no series parts.
- The cell sits beside the module, not under it.
- The buck-boost and coil keep away from the CSI corner and from pad 2.
- Courtyard about 27.0 x 27.0 mm, clear of the dial terminals and the card's path.
- Under the module: solder mask and tented vias only. Its bottom face is undocumented.
- Four layers: signals, solid ground, signals with a 3.3 V pour, and the back as one ground pour. Order impedance control for the pairs.
- This replaces the six layers of November 27, which were for the STM32 BGA's escape tracks.
- The back carries no tracks if possible. A track that fits nowhere else may go there.
- All tracks on the back then run in the same direction. That is the owner's example of laying them out artfully.
- The latch parts stay reachable by an iron with the cell and the module fitted (question 3).
- Data lanes may swap order. No P/N swap on the clock; avoid one on data.
- Match lengths on our board only: 0.25 mm within a pair, 0.76 mm between pairs.
- The SD socket sits toward pads 22 to 28. Route its six lines on one layer over unbroken ground, CMD and data within 1.27 mm of the CLK length, under about 50 mm in all (HDG p.22).
- Keep the SD route away from the CSI pairs at pads 41 to 46 and from the camera control lines.
- The two I2C pull-ups sit beside pad 66.

**Risk:** medium - the fit has not been drawn.

**Needs the owner:** no. Decided on November 29: four layers; no tracks on the back if possible, and any that are needed run the same direction; ordinary covered vias, not plugged, for this revision. The owner would like the vias placed artfully if that does not constrain routing. Rule adopted: ground-stitching vias, which are free to place, go on a regular pattern; signal vias are aligned to it where that costs nothing; no fast signal gains a via and no decoupling via moves away from its capacitor for the sake of the pattern.

### 6. Programming and recovery access

There is no USB connector and no charger. A flash takes tens of seconds to minutes, and the board stays on only while HOLD or force-on is held. How is it powered meanwhile, where do the pads go, and how is a closed camera updated?

**Decided by the owner on November 29:** the default below stands. Programming is by pogo pads on the parts side, firmware updates come from the SD card, and there is no USB connector.

**Documents:** GPIO35 low at reset selects download over UART0 or the USB serial port on GPIO24 and 25 (DS pp.36-39). GPIO36 has its pull-up on the module (schematic).

**Default:**

- One pogo cluster of five pads on the parts side: GND, 3.3 V in, UART TX, UART RX, BOOT (GPIO35). Decided by the owner on November 30. It replaces the eight-pad cluster of the first study (which also had force-on, EN and the USB pair).
- The fixture powers the board by feeding 3.3 V straight onto the 3.3 V rail, with the cell's latch off. Download mode is entered by switching that supply off and on with BOOT held low. The console is UART TX, the same pad.
- This reverses the first study's rule that the fixture never drives 3.3 V. Two things follow, both open:
  - **The module's enable pin.** With its input unpowered and 3.3 V on its output, the regulator's power-good is driven low or undefined, not released (TPS63802 datasheet, table 9-1: high impedance only with enable high and the input above lockout). Power-good wired to pad 87 would therefore hold the chip in reset on the fixture. Proposed: fit the supervisor footprint that is already there (open drain, about 2.9 to 3.0 V, watching the 3.3 V rail) with the 10 k pull-up, and leave power-good off pad 87 behind an unfitted 0 ohm link.
  - **Feeding the regulator's output.** The datasheet gives the leakage into the output in shutdown only with the input at 3.6 V (0.5 uA typical). It says nothing for 3.3 V on the output with the input at 0 V. Check on the first board before the module is soldered: feed 3.3 V into the rail with no cell, and measure the current and the voltage that appears on the latched node.
- The adapter's 3.3 V output must supply the module: allow 500 mA. The 3.3 V pin of a bare FTDI cable gives about 50 mA and is not enough.
- Between power cycles the rail must fall below the reset threshold. Fit the bleed resistor on 3.3 V if it falls too slowly.
- Force-on, pad 87 and the USB pair keep ordinary test pads or none; they are not in the cluster.
- Footprints: about 1 k in series on the UART pads, 22 ohm on the USB pads, a 10 k pull-up on GPIO35 with no capacitor.
- No USB connector: it adds about 3.2 mm and breaks the 5 mm stack.
- A bootloader that updates from a file on the SD card is planned. It must drive slot 1 on GPIO8 to 13. No update over the air is planned: the radio is off by default (question 7).
- The updater checks the chip revision against the image's minimum and maximum before it writes a bootloader. The ROM does not check, and a bootloader of the wrong chip family leaves a board that only the fixture can recover (see Chip revision).
- The fixture's esptool is at least v4.12.dev2 or v5.3.dev3. Older versions cannot power the flash in download mode on v3.1 and later chips (esptool source; Espressif advisory AR2026-004).
- UART0 TX stays on the cluster. The ROM's banner there shows the reset reason and the ROM build, which is how a double boot and the chip revision are seen on a finished board.
- Download mode and any bootloader built without our hook leave VO4 off and HOLD low. That is safe, but the camera is unreachable and only the fixture's force-on keeps the board up.
- The hook lives in the bootloader image, so a bootloader update is the one flash that can lose it.

**Risk:** low for the pads and straps. The fixture power and the closed-camera update were added by the reviewer and carry no rating.

**Needs the owner:** no for the method, decided on November 29. Where the cluster sits and whether the case exposes it are still open. They wait for the placement draft.

### 7. Radio

The card now has the second SD host. Can the radio still be used, and what does it need on the carrier?

**Answered on November 29:** the owner asked whether the card and the radio could share the host, with their enable pins making sure only one is on at a time. On paper they can. Each keeps its own pins, and firmware moves host slot 1 from one to the other. It costs no part and no track. The radio stays held off by default. Nothing was built or run.

**Documents:**

- Pad 82 is GPIO54 and the radio chip's enable, with 10 k to 3.3 V and 1 uF on the module (schematic). GPIO54 floats at reset (DS p.16).
- The radio chip's reset input reads low below 0.25 x VDD, which is 0.825 V (C6 DS p.65).
- The radio's link is on GPIO14 to 19: D0 to D3 on GPIO14 to 17, CLK on GPIO18, CMD on GPIO19. They reach no pad, and each has 51 k to 3.3 V (schematic).
- esp-hosted's defaults for the ESP32-P4 are slot 1, those six pins and reset on GPIO54 (esp-hosted source).
- The card and the radio are on separate wires. Only the host controller inside the chip is shared, so there is no bus contention.
- ESP-IDF can remove slot 1 and add it again on other pins at run time. Removing the last slot deletes the controller, and the next start resets it (ESP-IDF source). This is a reading of the code: no report of anyone alternating two pin sets was found.
- Both pin sets cannot be attached at once. An output signal can drive several pins, but each input signal reads exactly one (TRM pp.415, 419, 468).
- Slot 0 cannot help: it cannot leave GPIO39 to 48, now the camera's bank. Espressif's own example for a card with the radio puts the card there (esp-hosted source).
- esp-hosted starts and stops at run time and releases only its own slot. Espressif ships an example that holds the radio in reset between uses (esp-hosted source).
- esp-hosted does not take the host at boot. The first Wi-Fi or esp-hosted call starts it by itself (esp-hosted source).
- A second claim on slot 1 gets an error from the ESP-IDF driver. esp-hosted 3.1.0 does not handle that error: it asserts (esp-hosted source, the checker's reading).
- esp-hosted drives the enable push-pull and parks it high, so a fixed pull-down on pad 82 is compatible (esp-hosted source).
- While it is held in reset, the radio chip's six link pins are weakly pulled up to its own 3.3 V (C6 DS p.18). That the table's "at reset" covers an enable held low is the report's reading.
- RF path: the radio's antenna pin goes through L5 and C115, both 0 ohm, then through R99, 0 ohm and fitted, to pad 2. The connector footprint J5 is empty and its link R75 is not fitted (schematic). Pad 2 is therefore the live RF output on the plain module.
- Waveshare lists "-U" variants with the connector fitted. Its product page showed both as not purchasable on November 29 (fetched page).
- The shield carries an FCC ID (2BNXN-P4M), a CMIIT ID and the CE mark (product photo). The grant was not read.

**Default:**

- The radio is off unless firmware turns it on. 1.5 k from pad 82 to ground: 0.43 V at the radio's enable against the 0.825 V limit, 0.29 mA, no firmware involved.
- When firmware drives GPIO54 high to run the radio, the pull-down costs 2.2 mA.
- 2.2 k (0.60 V, 1.5 mA) and 1 k (0.30 V, 3.3 mA) fit the same footprint.
- The sharing needs no new part and no new track. GPIO14 to 19 never leave the module, and the card stays on GPIO8 to 13.
- The card's pull-ups stay on the switched card rail and the load switch's discharge link stays fitted, as already planned.
- The radio's six lines need nothing on the carrier.
- Order the plain module: 16 MB, no antenna connector.
- No series resistors on the CSI pairs.

**Antenna:**

- Whatever is chosen, pad 2 gets an isolated solder land only, and pads 1 and 3 go to ground.
- The cheapest provision that keeps the radio usable later has no RF track and no keep-out. It is the report's proposal in the next two lines; the owner decides (below).
- Clearance: keep the module's J5 corner, by pad 1, free of tall neighbours and case ribs. Leave a path for a thin coax and a non-metal spot in the case for a stick-on antenna, away from the cell and the dial bodies.
- Test pads: on module pads 4, 5 and 9 (the radio chip's UART and boot pin) and on pad 82, so the radio chip can be reflashed.
- If the radio is wanted later, with no new carrier: hand-fit a connector on the plain module's J5 lands and move the 0 ohm link from R99 to R75. The J5 lands were seen only in a product photo.
- The "-U" variant would need no carrier change either. Do not plan on buying it. Ask Waveshare about its availability first.
- The routed option: a short 50 ohm track on the top layer from pad 2 over unbroken layer-2 ground, a three-part matching footprint, then a chip antenna, a printed antenna or a connector at a board edge, with copper removed on all four layers under and around it.
- The routed option is the only one that costs board area and constrains placement. Whether pad 2 lands near a board edge is unknown: no placement exists.
- Approvals such as the module's cover only the antennas tested with it (the report's statement; the grant is unread). An antenna of our own would need its own testing.

**Firmware rules:**

- Slot 1 is one resource with two users. Our own code keeps one owner flag for it.
- Never call a Wi-Fi or esp-hosted function while the card is mounted. Unmount first.
- Treat such a call as a crash and a power cut, not a clean error. esp-hosted asserts, the chip resets, HOLD floats and power drops, possibly during a card write.
- Set ESP_HOSTED_HOST_TRANSPORT_RESTART_ON_FAILURE to n. Its default, y, calls abort() on a link failure at run time. The application handles the failure event itself.
- ESP_HOSTED_SD_PWR_CTRL_LDO_INTERNAL_IO stays off, which is its default. Its channel defaults to 4, which is VO4, the camera's 1.8 V bank. This is the rule "never hand VO4 to the SD power driver", reached through another menu.
- Card to radio: wait for the card's busy to end, unmount, turn the internal pull-ups off on GPIO8 to 13 or drive all six low, switch the card rail off, then start esp-hosted.
- Radio to card: stop Wi-Fi, stop esp-hosted, drive GPIO54 low, release GPIO8 to 13 to inputs, card rail on, wait at least 1 ms, mount.
- Never leave a card pin high, driven or pulled up, while the card rail is off. The driver leaves the internal pull-ups on when it removes the slot (ESP-IDF source).
- Leave GPIO14 to 19 untouched whenever the radio is off. Do not drive them low: about 0.14 mA per line through the pull-ups (arithmetic).
- A radio session lasts seconds: esp-hosted's default settle after reset is 1500 ms, and Wi-Fi association follows. HOLD and the maximum-on timer must cover it.
- A photo to be sent must be in RAM before the switch, because the card and the radio are never up together. A 1.9 MB frame fits in 32 MB.
- esp-hosted 3.1.0 needs ESP-IDF 5.5 or later.
- If taking turns proves awkward, two firmware-only ways run both at once: esp-hosted's SPI transport over the same six wires, which needs new firmware in the radio chip, or the card in SPI mode on a general SPI controller (recollection, not checked).

**Risk:** low for the hold-off, as first rated: it needs no firmware, and the threshold is now read from the radio chip's datasheet. The sharing carries no rating. It rests on a reading of source code, and a firmware slip cuts power.

**Needs the owner:** the antenna's form, once the placement draft shows the choices. Decided on November 29: the board carries a minimal antenna, good enough for a close-range link ("just good enough to do a close range connection"). That means a 50 ohm feed from pad 2, a three-part matching footprint, and either a small printed antenna or a chip antenna at a board edge, with no copper on any layer in its keep-out. The keep-out will show on the back as a bare patch in the ground pour. Still open from the first study: confirm a 4.90 to 5.00 mm stack.

### 8. One frozen pin table

The five reports put the same signals on different pads, and a double assignment is easy to miss.

**Documents:** the card-detect switch's polarity and pad are in Molex drawing SD-503398-003, which is still unread. Until that drawing is read, the order of the six SD lines on pads 23 to 28 (as drawn, or mirrored) stays open. It is a firmware table, so it costs nothing to change before layout. The table was rebuilt on November 29 for the decision in question 1.

**Default:** adopt the draft table below. One person freezes it before capture.

**Risk:** not rated by the study.

**Needs the owner:** name who freezes the table. Confirm the orientation sensor moves to 3.3 V and shares the RTC's bus.

## Also to carry into the schematic

These do not block layout. The reviewer added the first six.

- **ESD:** ground the dial and switch metal. The SD series resistors sit at the module end of each line, where the pin table puts them: they are there to tame the edges the chip drives, and the bus is short. Add unfitted footprints for an ESD array at the socket and a TVS on the charge pads.
- **Assembly order:** hot-plate everything except the module. Power from the bench and check 3.3 V, power-good and the sensor rails. Then iron-solder the module, with the pads tinned thinly so it sits flat.
- **Why that order:** an open feedback resistor would put about 5.7 V on a module rated 3.6 V. Waveshare also says the module should see reflow only once more.
- **Hang with HOLD high:** it drains the cell in well under an hour. No hardware change: firmware keeps a watchdog and a maximum-on timer. The timer must also cover a radio session of several seconds (question 7).
- **Card power loss during a write:** firmware waits for the card's busy signal before it releases HOLD. Keep at least 10 uF at the socket.
- **Orientation sensor:** read the LIS2DW12 datasheet before capture. Its 3.3 V range is a recollection.
- **RTC:** supply pin on 3.3 V, the cell on its backup pin through 1 k with 1 uF, as on the frozen design.
- **Cell sense:** 1 M over 560 k on the latched node with 10 nF, on the 0 to 1.9 V range (1.51 V at 4.2 V).
- **Dials:** top end on 3.3 V, 100 nF on each wiper, on the 0 to 3.3 V range.
- **Test pads:** latched node, 3.3 V, pad 87, HOLD, pad 66, XSHUTDOWN, the sensor clock, SCL and SDA, the strobe, sensor GPIO0, the three sensor rails, SD CLK, SD CMD, SD D0, the switched card rail, one ground. For the latch also the P-FET gate (marked "x10 probe only"), force-on, the top of the trigger capacitor and the raw cell (question 3). For the radio, if the owner takes the provision, pad 82 and module pads 4, 5 and 9 (question 7). Pad 66 is there so the first board can show its level before the hook, its rise time and its settled voltage.
- **VO4 in firmware:** only ever 1800 mV, regulated, with its mode control forced to software and TIEH_SEL left at 0. The application claims regulator channel 4 at 1800 mV at start, so a later conflicting request fails. The SD power-control driver is never given channel 4. esp-hosted's option ESP_HOSTED_SD_PWR_CTRL_LDO_INTERNAL_IO, which would give it that channel, stays off.
- **SD in firmware:** slot 1, width 4 and all six pins named explicitly. Card switch on, wait at least 1 ms, then start the slot. On any transfer error, power-cycle the card.
- **Slot 1 in firmware:** one owner at a time, the card or the radio, tracked by one flag in our own code. No Wi-Fi or esp-hosted call while the card is mounted. No card pin left high while the card rail is off (question 7).
- **Load staggering in firmware:** heavy loads start only after HOLD, and the card and the radio are never on together (question 2).
- **Chip family in firmware:** built for v3 with the minimum revision at v3.1, with a second build configuration kept for pre-v3 (see Chip revision).
- **Card power:** fit the load switch's discharge link, so an off card rail really reaches 0 V.
- **Power-off:** sensor to standby, XSHUTDOWN low, card idle, then release HOLD (DS12968 p.27). With the proposed latch values power falls about 45 to 80 ms after the release. Firmware never restarts after it (question 3).
- **The back of the board:** no tracks if possible; any that are needed run in the same direction (question 5).
- **Solder mask:** matte black on both sides (decided November 30). The "Global X" logo on the back is formed by openings in the mask over plated copper, so it reads gold on black. It is 28.00 x 3.04 mm, centred at (25.53, 47.5) mm in the back view, under the camera opening (footprint `GLOBAL_X_Logo_28mm`). No via and no break in the back pour inside the box 1 mm beyond it: x 10.53 to 40.53, y 44.98 to 50.02.

## Proposed pin table (draft)

**Draft. One owner must freeze it before schematic capture.** Rebuilt on November 29 for the owner's decision in question 1: the camera's control lines sit on the VO4 bank at 1.8 V, and the card sits on host slot 1 at 3.3 V. Every pad number was read again from the schematic image, and an independent checker read the table against the schematic once. The translator hedge's row was removed after the owner's answer of November 29; no other row moved. No GPIO and no pad appears twice.

| Signal | GPIO | Pad | Bank, voltage | Reset or boot behaviour | Board parts |
|---|---|---|---|---|---|
| CSI lane 0 N / P | dedicated | 41 / 42 | MIPI PHY | analog | 100 ohm pair |
| CSI clock P / N | dedicated | 43 / 44 | MIPI PHY | analog | 100 ohm pair |
| CSI lane 1 N / P | dedicated | 45 / 46 | MIPI PHY | analog | 100 ohm pair, turns the corner |
| Camera I2C SCL | GPIO45 | 73 | VDD_IO_5 on VO4, 1.8 V from the hook | high impedance, input off; bank dead until the hook | 2.2 k to pad 66 |
| Camera I2C SDA | GPIO46 | 74 | VDD_IO_5 on VO4, 1.8 V from the hook | high impedance, input off; bank dead until the hook | 2.2 k to pad 66 |
| Camera XSHUTDOWN | GPIO47 | 75 | VDD_IO_5 on VO4, 1.8 V from the hook | high impedance; the pull-down holds the sensor in reset | 1.0 k series at the pad, 22 k to ground at the connector |
| Camera strobe (input) | GPIO48 | 76 | VDD_IO_5 on VO4, 1.8 V from the hook | high impedance, input off; the sensor's pin is low in reset | 1.0 k series, unfitted 100 k pull-down |
| Camera pull-up supply | VO4 | 66 | regulator output, 1.8 V from the hook | 0 V until the hook (disputed, see question 1) | the two 2.2 k, optional 100 nF, test pad |
| SD D1 | GPIO8 | 23 | VDD_LP, 3.3 V | floats | 10 k to the card rail, series R |
| SD D0 | GPIO9 | 24 | VDD_LP, 3.3 V | floats | 10 k to the card rail, series R |
| SD CLK | GPIO10 | 25 | VDD_LP, 3.3 V | floats | series R close to the pad, unfitted pull-up, unfitted C |
| SD CMD | GPIO11 | 26 | VDD_LP, 3.3 V | floats | 10 k to the card rail, series R |
| SD D3 | GPIO12 | 27 | VDD_LP, 3.3 V | floats | 10 k to the card rail, series R |
| SD D2 | GPIO13 | 28 | VDD_LP, 3.3 V | floats | 10 k to the card rail, series R |
| SD card detect | GPIO7 | 22 | VDD_LP, 3.3 V | floats | about 100 k to the always-on 3.3 V |
| SD power enable | GPIO50 | 78 | VDD_IO_6, 3.3 V | floats | 10 k pull-down |
| Exposure dial | GPIO20 | 29 | VDD_IO_0, 3.3 V | floats | 100 nF |
| ASA dial | GPIO21 | 30 | VDD_IO_0, 3.3 V | floats | 100 nF |
| Cell sense | GPIO22 | 31 | VDD_IO_0, 3.3 V | floats | 1 M over 560 k, 10 nF |
| Spare analog | GPIO23 | 32 | VDD_IO_0, 3.3 V | floats | optional |
| Test pads (exposure mirror, phase) | GPIO5, GPIO4 | 20, 19 | VDD_LP, 3.3 V | GPIO5 floats; GPIO4 is an input after reset | pads only |
| HOLD | GPIO28 | 55 | VDD_IO_4, 3.3 V | floats, no pull | 10 k pull-down at the HOLD FET's gate, series position (0 ohm or 1 k) |
| LED red gate | GPIO29 | 56 | VDD_IO_4, 3.3 V | floats, no pull | 10 to 22 k pull-down |
| LED green gate | GPIO30 | 57 | VDD_IO_4, 3.3 V | floats, no pull | 10 to 22 k pull-down |
| LED blue gate | GPIO31 | 58 | VDD_IO_4, 3.3 V | floats, no pull | 10 to 22 k pull-down |
| RTC and orientation SCL | GPIO32 | 59 | VDD_IO_4, 3.3 V | input, no pull | 4.7 k to 3.3 V |
| RTC and orientation SDA | GPIO33 | 60 | VDD_IO_4, 3.3 V | input, no pull | 4.7 k to 3.3 V |
| Orientation INT1 | GPIO27 | 54 | VDD_IO_4, 3.3 V | floats; a USB default pin | none |
| Radio enable | GPIO54 | 82 | VDD_IO_6, 3.3 V | floats; module 10 k up, 1 uF | 1.5 k pull-down; firmware drives it high only to run the radio |
| UART0 TX | GPIO37 | 64 | VDD_IO_4, 3.3 V | input; the ROM prints here | pogo pad, 1 k series |
| UART0 RX | GPIO38 | 65 | VDD_IO_4, 3.3 V | input | pogo pad, 1 k series |
| BOOT | GPIO35 | 62 | VDD_IO_4, 3.3 V | input, weak pull-up | pogo pad, 10 k footprint |
| USB serial D- / D+ | GPIO24 / 25 | 50 / 51 | VDD_IO_4, 3.3 V | USB on; D+ pulled up | no pads in the cluster (owner, November 30); leave unconnected |
| EN | CHIP_PU | 87 | - | no RC on the module | power-good, 10 k, 100 nF |
| VBAT | - | 84 | - | must not float | tie to 3.3 V |
| 3.3 V | - | 85, 86 | - | - | 2 x 22 uF close by |
| Ground | - | 1, 3, 15, 33, 40, 47, 52, 83 | - | - | ground pour |

Notes on the table:

- **Camera lines.** GPIO45 to 48 are slot 0's D4 to D7, which a 4-bit card never uses. GPIO39 to 42 (pads 67 to 70) are electrically equal and sit next to pad 66; the layout may swap to them. The module puts no part on any of the ten nets (schematic). At reset they are high impedance with inputs off, and the hook must select the GPIO function, function 1, before it drives one (TRM p.439).
- **Pad 66** carries only the two pull-ups, an optional 100 nF and a test pad. It never powers the sensor, the oscillator or any other part, and no other regulator is tied to it. The module already has 11.1 uF on the net (schematic).
- **No 3.3 V signal and no SD signal** on pads 66 to 76. Nothing needed before the hook runs, or needed if it never runs, sits there.
- **SD order.** D1, D0, CLK, CMD, D3, D2 on pads 23 to 28 follows the microSD contact order (recollection). The mirror is equally valid. Slot 1 goes through the GPIO matrix, so the order is a firmware table until layout is frozen.
- **Why GPIO8 to 13:** the only run of six free 3.3 V pads on one edge that displaces nothing. GPIO28 to 33 would move HOLD, the LED gates and the RTC bus.
- **GPIO7 to 13** are on VDD_LP, which the module ties to 3.3 V (schematic). The datasheet's input-level footnote names the other banks only (DS p.90); treating VDD_LP the same is an assumption. No SD timing exists for these pads or for the matrix path.
- **SD pull-ups** return to the switched card rail, after the load switch. The pins float and the card is unpowered until firmware turns the switch on, so the bus rests at 0 V through boot.
- **Card detect** is read as a plain input, before the card is powered. Its pull-up goes to the always-on 3.3 V. The switch polarity waits for Molex drawing SD-503398-003.
- **Pads 29 to 31** are the ADC inputs next to SD D2 on pad 28. Keep their capacitors at the pins, and read the dials while the card is idle.
- **Test pads** move from GPIO8 and 9, which the card takes, to GPIO4 and 5. These are the pad-JTAG pins. With the eFuses as shipped, JTAG runs over USB on pads 50 and 51 and ignores them (DS p.39).
- **No SENSOR_EN pin:** the sensor regulators' enables are tied to their inputs.
- **HOLD and the LED gates** stay off GPIO26 and 27, which default to the USB function (DS p.17). An input such as INT1 is acceptable there.
- **GPIO37** is an input at reset (DS p.16). The ROM drives it once it starts printing.
- **GPIO14 to 19** have no pad. They are the radio's link. Firmware leaves them untouched while the radio is off, and pad 82 keeps the radio chip in reset until firmware drives GPIO54 high (question 7).
- **Sensor GPIO0** and a **shutter-state input** have no pin. Reserve a pad and an unfitted link for each. Sensor GPIO0 is a 1.8 V signal: it would take a spare pin of the VO4 bank through 1 k. The shutter-state input would take a spare 3.3 V pin.
- **Spare 3.3 V pins:** GPIO2 and 3 (pads 17 and 18, pad-JTAG pins; GPIO2 is an input with a pull-up after reset, DS p.14), GPIO26 (pad 53), and GPIO49 and GPIO51 to 53 (pads 77 and 79 to 81). The last four are spare again now that the hedge is gone, and they are ADC2 inputs (DS p.25, HDG p.17). With GPIO23 that makes five spare ADC inputs. SD power enable on GPIO50 uses the fifth ADC2 pad as a plain output. The card, card detect and the test pads use touch-only pins, so they cost no ADC input (DS p.24).
- **Spare pins at the VO4 level, 1.8 V:** GPIO39 to 44 (pads 67 to 72). These are slot 0's six card pins. ESP-IDF's default SD pin set is GPIO39 to 48 for either slot (ESP-IDF source), so firmware must name slot 1's pins itself.

Module pads to leave unconnected:

- 2: radio RF output, live on the plain module. An isolated solder land with no track (question 7).
- 4 to 14: radio chip UART, JTAG and strap pins. Pads 4, 5 and 9 get a test pad each if the owner takes the radio provision (question 7).
- 16 and 88: the 32.768 kHz crystal. Never select it as the slow clock.
- 21: GPIO6, wired to the radio chip.
- 34 to 39: DSI.
- 48 and 49: high-speed USB.
- 61 and 63: GPIO34 and GPIO36, boot straps.

With the table and the spare pins in the notes, this accounts for all 88 pads.

## Can wait for the bench

- The pull-down value on pad 82: 1 k, 1.5 k and 2.2 k fit one footprint.
- The capacitor on pad 87 (100 nF or 1 uF) and whether the supervisor is fitted. Set from the measured 3.3 V rise and fall.
- Chip revision. Buy one module, read it with esptool before soldering, then order the other nine. Ask Waveshare which revision ships, whether R1 is fitted on modules with the X chip, and whether the board was re-spun.
- Whether the module double-boots on a cold start with this board's fast 3.3 V ramp. Watch UART0 for rst:0x7 or rst:0x10 over at least 20 cold starts.
- The watchdog period after a failed first attempt: 650 ms by arithmetic, about 0.4 s in one report.
- Burning the eFuse that silences the ROM's boot print. It is one-time. Do it after bring-up.
- Measured press-to-HOLD and press-to-exposure times, and whether 50 to 70 ms is acceptable for the beta.
- RAW10 byte order, line alignment and the capture fallback order. All firmware.
- SD bus speed (20 MHz first; 40 MHz only after a sampling-phase sweep) and the fitted series-resistor and CLK-capacitor values.
- Camera I2C at 400 kHz or 1 MHz, the pull-up value (2.2 k or 1.8 k), and the count of register writes in the start sequence.
- Pad 66 before the hook (0, 1.1 or 1.8 V), VO4's rise time on 11.1 uF and its settled voltage.
- The XSHUTDOWN high level at the sensor, against the 1.19 to 1.33 V it needs (question 1).
- The time from reset to the bootloader hook, and from a watchdog reset to the hook. Whether GPIO28 floats across that reset, and whether pad hold keeps it high on a v3 chip.
- The latch values finally fitted, after timing a module (question 3). The module's current between power-up and HOLD; 0.5 W was assumed.
- The pack's DC resistance at low charge and low temperature. Only a 1 kHz figure is given.
- The order in which firmware staggers the loads, from measured currents.
- The brown-out threshold and the low-cell lock-out voltage (about 3.3 V resting).
- A scope check of HOLD and the LED gate pins for power-up glitches.
- Frame-start trigger wiring. The strobe now has its pin and resistor; a pad and an unfitted 0 ohm link are enough for the trigger.
- The optional shutter-state input divider. Reserve a pad; do not fit.
- Fitting the ESD array at the SD socket and the TVS on the charge pads. Footprints only for now.
- What firmware Waveshare loads on the radio chip, and whether it matches esp-hosted on the host. Only if the radio is used.
- Whether the card may stay powered during a short radio session. Its CLK pin then needs a defined level, because the board's CLK pull-up footprint is unfitted.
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
| Latch trigger network | 47 k, 10 k, 10 k, 10 uF, 1 k, 220 nF, 22 nF | KEEP WITH CHANGE | same network and footprints. Proposed starting fit: 100 k, 22 uF and 470 nF in place of 47 k, 10 uF and 220 nF. The owner chooses the set (question 3) |
| 22 nF gate-drain | GRM155R71H223KA12D | KEEP | |
| 220 nF gate-source | GRM155R71C224KA12D | KEEP | fitted only with the present latch values; 470 nF takes its pad in the proposed fit |
| Low-side FETs x4 | SI2312CDS-T1-GE3 | KEEP | gate drive is now 3.3 V |
| Internal SMPS coil | DFE201612P-1R0M=P2 | DROP | |
| MCU and SMPS decoupling set | AN5967 set | DROP | |
| 100 nF 0402 | GRM155R71C104KA88D | KEEP WITH CHANGE | about 10 to 12 per board |
| 22 uF 0603 | GRM188R60J226MEA0J | KEEP WITH CHANGE | TPS63802 output, 2 per board; a third as the trigger capacitor in the proposed latch fit |
| V08CAP 4.7 uF | GRM155R60J475ME47D | DROP | |
| 2.2 nF snubber | CC0402KRX7R9BB222 | DROP | |
| 10 nF 0402 | CC0402KRX7R9BB103 | KEEP WITH CHANGE | cell-sense filter only, 1 |
| Ferrite | LSMCA160808T180NGR | DROP | |
| 10 k 1% | RC0402FR-0710KL | KEEP WITH CHANGE | new places, see below; the SD pull-ups go to the switched card rail, not pad 66 |
| 47 k 1% | RC0402FR-0747KL | KEEP | latch gate to source with the present values; 100 k takes its pad in the proposed fit |
| 1.0 k 1% | RC0402FR-071KL | KEEP WITH CHANGE | more places: XSHUTDOWN series, strobe series, UART pads, and the optional HOLD series position |
| 510 ohm 1% | RC0402FR-07510RL | KEEP | |
| 2.2 k I2C pull-ups | RC0402FR-072K2L | KEEP | camera SCL and SDA to pad 66, 2 per board (corrected November 29) |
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
| Cell | Grepow GRP292434, 210 mAh | KEEP | the owner accepted pulses of about 1 A on November 29 |
| ST-LINK header | FTSH-107 pads | DROP | pogo pads replace it |
| Debug probe | STLINK-V3MINIE | DROP | a 3.3 V serial adapter instead |
| Pogo fixture | none | KEEP WITH CHANGE | new pad set |
| 100 k 1% | RC0402FR-07100KL | KEEP WITH CHANGE | TPS63802 feedback bottom; also the card-detect pull-up, an unfitted strobe pull-down, and the latch gate to source resistor in the proposed fit |
| Remaining pulls and series | not set | KEEP WITH CHANGE | now SD parts, see new parts |
| Pads with no part | charge, force-on and others | KEEP WITH CHANGE | keep charge and force-on; drop the rest; add the pogo cluster |

Counts and the fallback kit:

- The power researcher counted about 11 of the 10 uF, 5 of the 1 uF and 16 of the 10 k per board. Recount at capture: the reviewer's changes move several places.
- The 1.0 k line gains the XSHUTDOWN series part, the strobe series part and the UART pad footprints. The HOLD series position takes 0 ohm or 1 k.
- With the proposed latch fit the 22 uF line gains the trigger capacitor and the 100 k line the gate resistor. The 10 uF, 47 k and 220 nF lines each lose a place.
- The three parts of the self-timed hold (1 uF, 470 k and its 1 k) are not on the board.
- The 2.2 k line returns: 2 per board. The 100 k line gains the card-detect pull-up.
- The 100 nF line gains one optional place beside the pull-ups at pad 66.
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
- **TI TLV70018DDCR**, sensor 1.8 V LDO, for the sensor I/O and the oscillator only, 1. Picked from memory. Not looked up.
- **No new part for the camera bus:** the pull-ups are the frozen list's 2.2 k, and the series resistors are 1.0 k. 1.8 k pull-ups are equally acceptable (arithmetic: 76 ns rise at 50 pF, 1.06 mA).
- **22 k 1% 0402**, XSHUTDOWN pull-down at the camera connector, 1. New value, no part number chosen.
- The kit's 10 k works there only if the pin drives to its rail: 1.55 V against 1.33 V with VO4 100 mV low (arithmetic). On the guaranteed 0.8 x VDD it gives 1.24 V, so 22 k is the safer value.
- The sensor's 10 uA input leakage lifts a 22 k pull-down by at most 0.22 V, under the 0.51 V low threshold (DS12968 p.33, arithmetic).
- **1.5 k 1% 0402**, radio pull-down on pad 82, 1.
- **470 nF 0402**, latch gate to source in the proposed fit, 1. Not looked up. The fit's 100 k and 22 uF are parts already on the frozen list (RC0402FR-07100KL, GRM188R60J226MEA0J).
- **22 to 33 ohm 0402**, SD series resistors on CLK, CMD and data. For example Yageo RC0402FR-0722RL, not looked up.
- **33 ohm**, oscillator output series, 1.
- **No part number was chosen** for the lines above that give none.
- **Unfitted footprints, no parts chosen:** the supervisor on pad 87, the 3.3 V bleed resistor, the SD CLK capacitor and CLK pull-up, the ESD array, the charge-pad TVS, the strobe pull-down, 100 nF at pad 66.
- **Not on the board:** the two BSS138, the 1.8 k and 2.7 k pull-ups, the 1.2 k XSHUTDOWN resistor and the strobe buffer of the first answer. The owner dropped the unfitted hedge that would have kept footprints for them.
- **No part for the radio:** the sharing needs none. The antenna provision, if the owner takes it, is test pads and clearance only (question 7).
- **A 3.3 V USB serial adapter** replaces the ST-LINK probe. No part chosen.

## Boot time and the 50 ms rule

No ESP32-P4 timing was measured. No public boot-time measurement was found. All three estimates run from the press to firmware driving HOLD.

| Firmware | Press to HOLD | What sets it |
|---|---|---|
| Stock ESP-IDF, HOLD in the application | 0.3 s to several seconds | boot log at 115200 baud, application check, RAM test on 32 MB |
| Tuned ESP-IDF, HOLD in the application | about 15 to 45 ms | ROM, bootloader load, RAM set-up, RTOS start |
| HOLD from a bootloader hook (the path chosen on November 29) or a custom bootloader | about 6 to 20 ms | rail rise, enable delay, ROM, bootloader size |

- **Add 12.5 ms** if the enable pin uses Espressif's 10 k and 1 uF.
- **Add 10 to 20 ms** while the ROM's boot print is on. Only a one-time eFuse turns it off.
- **Add 0 to 14 ms** if the flash power-up-wait eFuse is set. Whether Waveshare set it is unknown.
- **Chip revision.** Expect a v3.x chip, which may be v3.0, v3.1 or v3.2 (see Chip revision below).
- **Double boot cost.** If the first boot attempt fails, a watchdog forces a second and HOLD lands at about 0.67 s: 650 ms from the watchdog's reset values, then a normal boot. A paper figure, unmeasured.
- **Which revision ships is stated nowhere.** The shield hides the marking. Read each module with esptool before soldering it.

Paper timeline, press to start of exposure:

- **Best case: about 25 to 55 ms.** The study's summary says 25 to 45; its own table says 25 to 55.
- **With Espressif's enable RC, the ROM print on and XSHUTDOWN released from the application: about 60 to 100 ms.** The summary says 55 to 90.
- **With a failed first boot attempt: about 0.7 s** (650 ms added to the best case; arithmetic).
- **Verdict: 50 ms is plausible but not assured.** The STM32N6 measured about 24 ms.

The best case needs the 100 nF enable network, sensor rails that start with the latch, the ROM print off, and the bootloader hook.

- The hook sets HOLD, enables VO4, waits at least 1 ms and then releases XSHUTDOWN, so XSHUTDOWN follows HOLD by about 1 ms.
- The hook is no longer optional: the camera's lines are dead until it has run.
- The RC footprint on XSHUTDOWN is dropped. It would hold a pin of the unpowered bank at 1.8 V, and the bus cannot be used before VO4 is on. This is the rebuild's ruling, not either report's.
- Espressif's hook example logs the hook at 24 ms and the end of bootloader set-up at 60 ms, with logging on, on an unnamed target (ESP-IDF source). It is not a figure for this chip.
- Enabling a regulator this early is untested by Espressif. The fallback is the hook after bootloader set-up, which costs that set-up time.
- The sensor answers about 14 ms after XSHUTDOWN (earlier study), so its register writes fall in the application.

### Chip revision

The owner believes the module carries the newer "X" chip and asked that the design accept either. Researched and checked once on November 29.

**What to expect:**

- An ESP32-P4NRW32X, chip revision v3.x. That is v3.0, v3.1 or v3.2 under one part number (DS Table 1-1; Espressif errata v1.5).
- Waveshare's product page and its kit documentation name the X chip. Neither states a revision.
- This is likely, not certain. Nobody states the revision of the bare module, and no buyer report for it was found.
- Old stock with a pre-v3 chip (ESP32-P4NRW32, v1.3) is also possible. Espressif's change notice of May 2026 retires v1.3 (PCN202600801).
- The stored module schematic V1.1 is drawn for the pre-v3 chip. No newer one was found.
- Waveshare boards with this chip are reported with v1.3, v3.1 and v3.2 (Waveshare FAQ; GitHub issues read as summaries). None of those reports is for the bare module.

**What differs between the two families, all of it inside the module:**

- Pin 54 is a supply pin (VDD_HP_1) on v3 and unconnected before it.
- The core regulator's feedback parts, two 499 k and 22 pF, are fitted for v3 and left off before it.
- The 1 M resistor on USB D+ is for pre-v3 only (HDG pp.5, 9, 20 for all three).
- None of this reaches a castellated pad.
- Supply range, minimum supply current, enable timing, strap pins, VO4's registers and reset values, the SD host and the CSI pins are the same in the documents that cover both families.
- The brown-out threshold differs: 2.4 V on v3 (DS p.55), 2.7 V reported before it.
- A v3 chip at 400 MHz draws somewhat more than a pre-v3 chip at 360 MHz. The 0.75 A peak is taken to cover it (assumption, no figure found).

**One carrier covers both:**

- No carrier part and no net changes with the revision. The pin table stands.
- The only carrier behaviour that depends on it is the latch after a failed first boot (question 3).
- Two things inside the module cannot be corrected from the carrier. Ask Waveshare about both.
- First: the V1.1 schematic marks R1, which feeds pin 54, as not fitted. Espressif says that without that feed USB, SDIO and GMAC "may be affected" on a v3 chip (PCN202600801).
- Second: the module's core regulator is an MP1605 with 200 k and 200 k. For v3 Espressif asks for a verified regulator with 499 k, 499 k and 22 pF.

**Firmware is built per family:**

- One image cannot serve both, and the bootloader links at a different address for each (Espressif's v3.x user guide; ESP-IDF source).
- Build for v3 with the minimum revision at v3.1, which is ESP-IDF master's default. esptool then refuses a v3.0 or pre-v3 chip at flash time, which screens modules.
- Keep a second build configuration for pre-v3 in its own build directory, in case a v1.3 module arrives. Bootloader and application are both rebuilt.
- The hook's source can be the same for both: VO4's registers, the GPIO registers and the pin-function registers have the same addresses and bits (ESP-IDF source). It is compiled into each family's bootloader.
- Keep the hook's rule of forcing VO4's mode control to software. The eFuse field that could otherwise select the mode for VO2 to VO4 exists only before v3.
- A bootloader of the wrong family is not expected to reach the hook. HOLD is then never set and the board turns off. Untested.
- ESP-IDF v5.5.3 or v6.0 at least for v3. v5.5.5 or v6.0.1 for a watchdog matter on v3.2 (Espressif advisory AR2026-004). If the fast boot skips image validation, use a release with the fix for advisory AR2026-009.
- Do not burn these eFuses: rom_download_xpd_on (a hang on v3.2), secure download mode (the flash cannot be powered on v3.1), DIS_WDT (it removes the watchdog that recovers a failed first boot).
- For identical behaviour on both families, cap the CPU at 360 MHz and the RAM at 200 MHz. 400 MHz and 250 MHz exist only on v3.

**The double boot:**

- Erratum MSPI-749 affects v3.0 only and is fixed in v3.1. A power-on boot can occasionally fail, and only a watchdog reset recovers it. The erratum gives no time (Espressif errata v1.5, section 3.3).
- The time, from the watchdog's reset values: 26,000,000 counts at the 40 MHz crystal clock is 650 ms (ESP-IDF source; TRM register text). With a normal boot after it, HOLD lands at about 0.67 s. Unmeasured.
- The earlier 325 ms came from the title of a GitHub issue and assumed an 80 MHz clock. That reporter saw about 0.4 s. The 340 to 400 ms this document gave before is withdrawn.
- Double boots are also reported on a v3.2 chip, traced by the reporter to a faulty power chip on another vendor's board, and on a v1.0 chip. Those issues were read only as summaries, and the checker could not reach them.
- Two ways to be safe: refuse v3.0 chips through the minimum revision, or size the latch for one failed first boot. The proposed latch values do the second (question 3).
- A v3.0 chip carries five more errata that v3.1 fixes. If one is used anyway: keep SD DMA buffers 4-byte aligned (MSPI-750), keep the RAM clock ratio inside the erratum's limits (MSPI-751), and do not enable secure boot (ROM-764).

**Reading the revision before soldering:**

- The shield hides the marking. esptool reads the revision from the eFuses: its chip-id command prints "ESP32-P4 (revision vM.N)" (esptool source).
- A small jig or six tack wires are enough: ground, 3.3 V on pads 85 and 86, pad 84 to 3.3 V, pad 87 pulled high, pad 62 (GPIO35) low, and UART0 on pads 64 and 65.
- Use esptool v4.12.dev2 or v5.3.dev3 at least (question 6).
- On a finished board the ROM's banner on UART0 names the ROM build and the reset reason.
- Buy one module, read it, then order the rest.

## Camera capture

**Expectation: full-speed capture should work.** Two lanes at 804 Mbit/s, RAW10 stored packed as received (1,916,420 bytes), the image processor bypassed, DMA straight into the module's RAM. This rests on precedent, not a demonstration.

- The receiver takes 2 lanes at 80 to 1500 Mbit/s each (TRM pp.1533-1534).
- The image processor stops at 1920 x 1080 (TRM p.1363). Our frame is 1364 lines tall, so it must be bypassed.
- Espressif's own drivers run a 2592 x 1944 sensor at 672 Mbit/s on two lanes. Our burst is about 20% above that.
- The MIPI receiver's supply pin is on the chip's VO3 regulator (schematic), which is also off until software sets it. The application sets regulator channel 3 to 2500 mV before capture, as Espressif's camera example does (ESP-IDF source).

If it fails, the fallback order is all firmware or sensor registers:

1. Crop to 1120 x 1364 and accept only the RAW10 data type.
2. Lower the lane rate to about 600, then 500, then 400 Mbit/s. Readout grows from about 11 ms to about 15, 18 and 22 ms.
3. RAW8, which loses 2 bits.

Excluded: capture in tiles to internal memory, and one lane.

**These are firmware matters. Capture needs no hardware hedge beyond routing both lanes correctly.** The owner is asked to accept that a fallback may lengthen readout by up to about 10 ms, after exposure starts, and at the last step cost 2 bits.

## Not verified

- **No hardware.** Boot time, peak and inrush current, capture, and behaviour under fast power cycling are unmeasured.
- **Pad 66 before software.** Espressif says 0 V (HDG p.9). The ESP-IDF register headers for both chip revisions agree: VO2, VO3 and VO4 reset with the enable bit 0, reference code 10 and multiplier code 0 (ESP-IDF source, pmu_reg.h, hw_ver1 and hw_ver3). The TRM's reset rows show enable 1, reference 0xb and multiplier 2 for all four regulators (TRM pp.915-922). Those are the headers' values for VO1 alone, so the rows for VO2 to VO4 look copied. Waveshare's wiki says 1.8 V. One forum report says about 1.1 V (search snippet; the page could not be fetched). 1.1 V is what reference code 10 with multiplier code 0 gives, so it fits a VO4 that was enabled but never set (arithmetic from ldo_ll.h). The wiring is safe in all three cases. The first board must record which is true.
- **VO4.** Its accuracy (ESP-IDF says about 50 to 100 mV), start-up time, eFuse calibration on these modules, and whether it survives a watchdog reset. At 100 mV low the bank is 50 mV above its 1.65 V minimum.
- **The chip at 1.8 V.** Thresholds, drive and leakage are tabulated at 3.3 V only. Its behaviour with a pin above an unpowered bank is undocumented.
- **The hook.** Enabling a regulator before bootloader set-up is untested by Espressif. The search for other ESP-IDF code touching VO4 covered part of the source tree.
- **The sensor's I2C pins.** SDA has a sink capability of 20 mA by default, reducible to 4 mA (DS12968 p.6), which reads as an open-drain driver. Whether SCL and SDA are clamped to VDDIO is not stated. Whether the strobe pin is driven or only pulled low in reset is not stated. The register manual is not stored.
- **The camera module's own schematic** is not stored. Whether it carries pull-ups on SCL, SDA or XSHUTDOWN to its 1.8 V pin is unchecked. The stored schematic of the sibling CAM-5G0-079CLR shows capacitors only. A pull-up on the module would hold pins of the unpowered bank at 1.8 V.
- **Slot 1.** No timing exists for the GPIO matrix path or for the VDD_LP pads. 40 MHz is unproven. The microSD contact order and the card's output delay are recollection.
- **Download mode and the SD pins.** Joint download mode includes an SPI-slave method (TRM p.644). No stored document names its pins. The SPI2 dedicated pins are GPIO6 to 11 (DS p.20), which here are card detect and four SD lines. The card is unpowered in that mode.
- **The ROM and the card's pins.** That a normal boot leaves GPIO7 to 13 and GPIO50 alone is recollection.
- **The radio chip's link pins** are read as weakly pulled up to its own 3.3 V while it is held in reset (C6 DS p.18). That the table's "at reset" covers an enable held low is the report's reading.
- **The datasheet's power-up rule** asks for the bank supply to be stable before the enable pin rises (DS p.34). A software-enabled VO4 cannot meet it. Espressif's own SD reference circuit has the same property.
- **The physical edge of each pad.** The stored land-pattern drawing has no pad numbers. The edge positions come from the earlier study's reading.
- **Not read a second time:** the account of issue #19361, the search of the ESP-IDF tree and the sensor's 14 ms boot time.
- **The camera bus capacitance.** The 50 pF behind the pull-up values is an assumption.
- **The enable pin.** The schematic shows no pull-up; the wiki says there is one. A part on another page cannot be excluded.
- **Chip revision** of the bare module on sale: no Waveshare statement and no buyer report was found. Whether R1 on pin 54 is fitted on modules with the X chip, and whether the board was re-spun.
- **The pre-v3 chip.** No v1.x datasheet was read. That supply range, enable timing and straps are the same rests on documents that carry no revision split and on the register headers.
- **The module's core buck** is an MP1605, which is not on Espressif's verified list; its datasheet was not read. Whether its 200 k and 200 k feedback suits a v3 chip is open. Nothing changes on our board. Restart from deep sleep is untested.
- **The radio chip.** Its reset threshold was read from a fetched datasheet that is not stored. What firmware Waveshare loads on it is unknown.
- **Boot figures.** The 650 ms of a failed first boot is arithmetic from the watchdog's reset values. Whether the ROM changes the watchdog before a failed boot is unchecked. Where the v3.0 fault stops, before or after the hook, is in no document. Nor is the time from reset, or from a watchdog reset, to the hook on this chip.
- **Double boots on other revisions.** The GitHub issues (esp-idf #19323 and others) were read through a tool that summarises pages. The checker could not reach them.
- **The latch timings.** Hand arithmetic and two circuit models that are not SPICE: a square-law fit to the SI2333DDS curve, with no temperature effects. Assumed: 0.5 W before HOLD, 20 uF on the latched node, and the 22 uF capacitor 30% low at 0 to 2 V bias, which is an allowance and not a datasheet figure. The pack's DC resistance at low charge is not given. The regulator's restart attempts at the end of a start window depend on an assumed load ramp.
- **Sharing slot 1.** A reading of ESP-IDF master and esp-hosted 3.1.0. No test or report of alternating two pin sets on slot 1 was found. A pinned release of either may differ.
- **The antenna.** The FCC grant and its antenna list were not read. The J5 lands were seen only in a product photo. What is fitted on a "-U" module is inferred. The 50 ohm track width, the keep-out size and the connector plug's mated height are recollection.
- **The card rail's fall.** The load switch's discharge resistance and the rail's decay time were not read.
- **Peak current of a v3 chip** against a pre-v3 one: no figure found.
- **TPS63802.** Whether power-good falls when enable falls or the output sags. Whether the output is actively discharged. The kit coil's saturation against the 4 to 5.75 A limit.
- **Parts not looked up:** TLV70018DDCR, the 22 k part, the 470 nF 0402 part of the proposed latch fit and the 47 uF 0603 bench option.
- **LIS2DW12.** Its 3.3 V range is a recollection. Its land pattern is not stored.
- **RV-3032.** Checked only in a third-party copy, which gives no limit on how fast its supply may fall.
- **The 12 MHz oscillator's** start-up time and enable pin.
- **The SD socket drawing:** detect polarity and pad, and with them the order of the six SD lines (as drawn, or mirrored).
- **Lane swaps.** The sensor's remap comes from the Linux driver. A P/N swap in low-power states is unverified.
- **RAW10 byte order** in bypass, and whether 1405-byte lines are padded. Check both per chip family: v3 adds byte swapping and format conversion in front of the CSI receiver.
- **Brown-out default.** The datasheet says 2.4 V (p.55), the older TRM 2.7 V. Espressif's v3.x user guide says the threshold changed with v3, so each may be right for its family. The TRM page was not read again.
- **The module's bottom face**, its internal CSI lengths and its supply current. The 3D model was not opened.
- **GPIO power-up glitches.** No data was found. The pull-downs are the protection until a scope check.
- **Search snippets only:** the 430 mA figure, forum reports of an enable pin stuck near 1.2 V and of partial frames, the RAM bandwidth. esp32.com could not be reached.
- **ESP-IDF issue #19361** (open; read only as a summary with short quotes). It is on slot 0's dedicated pins of a Waveshare board with a v3.2 chip, not on slot 1. Multi-sector writes time out for some data patterns at every clock; lowering the pad drive cured it for the reporter; Espressif has not reproduced it. A failed write can block about 5.4 s, which bears on the HOLD timer.
- **Datasheet text extraction** lost minus signs. Read DS p.88 and p.90 as images before quoting them.
- **Stock** for every part.

Open points after the owner's answers and the research of November 29:

- **Latch values.** The owner says which set goes on the first boards, and whether the 2 to 3.5 s tail and a photo from a 1 ms contact closure are acceptable (question 3).
- **Antenna provision.** The owner says whether the carrier gets any (question 7).
- **The first module's revision.** Read it with esptool before ordering the rest. Say whether a v3.0 module would be kept or returned; with the minimum revision at v3.1 the tooling refuses it.
- **Questions for Waveshare:** which revision ships, whether R1 on pin 54 is fitted for X chips, whether the board was re-spun, and whether the "-U" variants can be bought.
- **Via dots on the back.** Whether they must be plugged and capped (question 5).
- **Test pads on GPIO4 and 5.** The SD report put them on GPIO51 and 52. The rebuild moved them to make room for the hedge, which is now gone. They stay on GPIO4 and 5 in this table, which keeps the ADC-capable pins spare. Say if they should go elsewhere.
- **Camera pins.** GPIO45 to 48 against GPIO39 to 42. No placement exists to decide it.
- **SD line order and card-detect polarity** wait on the Molex drawing.
- **XSHUTDOWN pull-down.** 22 k is a new value. The kit's 10 k would save a parts line, but only works if the pin drives to its rail (new parts).
- **I2C pull-up value.** 2.2 k was chosen because the part is on the frozen list. 1.8 k is equal on paper.
- **The RC on XSHUTDOWN** is dropped by the rebuild's own ruling. The sensor's boot then always starts from the hook, not from the rails.
