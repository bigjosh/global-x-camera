# Programming and charging adapter: first study

December 3, 2026. This is a study, not a design: nothing here is drawn, and no part has been bought or measured. It answers the owner's brief:

- a USB-C receptacle on the adapter's top side, with the cable leaving past the camera's bottom edge;
- a simple charger and its passives on the top side;
- low-profile compliant contacts on the bottom side, "a bit more than solder bumps";
- magnets glued on, or sunk in holes, depending on the gap.

It covers the camera board of December 3 (`hardware/beta/p4`). The camera side is fixed:

- six 1.4 mm gold dots on a 2.2 mm grid, each with a 0.3 mm open hole at its centre;
- two 3 x 1 mm magnets, 13 mm apart, flush with the back;
- the order and rules in `tools/build_contacts_footprint.py` and in the board report's "The adapter" section.

A passive first adapter (fingers, a header and magnets, no electronics) is drawn in [hardware/beta/adapter](../../hardware/beta/adapter/README.md).

Figures marked *est.* are estimates, not datasheet values. Every part figure without that mark was read from the maker's datasheet and checked a second time.

## What sets the gap

The adapter's magnets touching the camera's magnets are the hard stop. The gap between the two boards is therefore how far the adapter's magnets stand proud of its contact face. With the camera's magnets flush, nothing else changes it. The contacts must work at that gap, with enough travel to take up the tolerances:

- magnet thickness ±0.05–0.1 mm;
- glue line about 0.02–0.05 mm;
- camera magnet flushness ±0.05 mm *est.*

## Contacts: what is lowest with some compliance

| Kind | Example (checked) | Free / working / stop, mm | Force each at working height | Fits a 1 mm gap? |
|---|---|---|---|---|
| Stamped SMT spring finger | Harwin S7231-45R | 1.28 (+0.2) / 0.98 / 0.68 | 0.39 N minimum (no maximum given) | Yes: 1 mm magnet glued on the surface |
| Same, 1.00 mm working height | Harwin S7241-45R (range table only, its drawing not read) | 1.30 / 1.00 / 0.70 | 0.39 N minimum | Exactly |
| Flex pads on PORON foam | ENIG flex tongues on Rogers PORON 4701-30, 1.14 mm sheet | about 1.30 / 1.0 / — *est.* | 0.17–0.33 N for 2 x 2 mm foam; set by foam area | Yes; force is tunable |
| SMT pogo pin | Harwin P70-6000045R | 2.80 / 2.10 / 1.90 | 0.39 ± 0.09 N | No: needs about 2.1 mm |
| SMT pogo pin, wide stroke | Mill-Max 0900-0-57-20-76-14-11-0 (reel; -15- is loose) | 2.49 / 1.99 / 1.50 | 0.59 N at mid stroke | No: about 2.0–2.3 mm |

Rejected:

- **Elastomer sheets** (Shin-Etsu MT, Fujipoly W series):
  - they give only about 0.05–0.15 mm of usable compression;
  - their force has no published figure for a full 1.4 mm dot, and scaling from the one curve gives several newtons per dot *est.*;
  - Shin-Etsu warns of silicone residue on the mated face, which here is the visible back.
- **Zebra strips:** far too stiff.
- **Fuzz Buttons:** custom-quote only, and loose strands could catch in the 0.3 mm holes.
- **Ball contacts:** none under about 3 mm.

None of the tips can fall into the 0.3 mm hole:

- the finger heads are about 0.7 mm wide;
- the pogo domes are 0.6–1.07 mm.

**Answer to "lowest profile with a bit of compliance":** stamped spring fingers, at about 1.0 mm working height with 0.3 mm of travel to a positive stop. Pogo pins are twice as tall and no lighter.

## Force: the real constraint

No catalogue contact is as light as the budget below. The six together push at least 2.3 N with fingers or pogos.

The magnet pull was computed with a surface-charge model, cross-checked by a second method, and calibrated against supermagnete's measured figures (real pull is about 0.7 of the ideal model). Two pairs, seated:

| Camera / adapter magnets | Ideal per pair | Practical total (0.7 x ideal) |
|---|---|---|
| 3x1 / 3x1 N52 | 2.82 N | about 3.9 N |
| 3x1 / 3x2 N52 (or two 3x1 stacked) | 3.42 N | about 4.8 N |
| 3x1 / 4x1 or 5x2 | 1.69 / 1.66 N | less: a bigger disc pulls less at contact and hardly centres |

To stay on reliably, keep the springs to about a third of the pull: 1.2–1.6 N in all. With six fingers at 0.39 N minimum (2.3 N), 3x2 magnets leave about 2.5 N of clamp: a factor of about 2, not 3.

- **Choice A:** spring fingers (Harwin S7231-45R or S7241-45R) with 3x2 adapter magnets. It is a catalogue part, rated for 10,000 cycles, with a positive stop. The margin is thin, so measure one real pair of magnets first (board report check 6).
- **Choice B:** flex pads on foam, with the foam cut to about 1.6 x 1.6 mm per contact. That gives about 1 N in all, well inside the budget, and costs about as little as possible. It has no rated life, the ENIG gold is thin, and the force tolerance is about 2 to 1.

The owner's call is between the two. Choice A is the sounder first build, if the measured pull allows it.

## Magnets on the adapter: glued or in holes

Use 3 mm diameter magnets on the adapter, matching the camera's. Then pick the mount:

| Mount | Gap | Tolerance | When |
|---|---|---|---|
| 3x1 glued on the contact face | 1.03 mm | ±0.07 RSS, ±0.12 worst | Simplest. Suits fingers at 1.0 mm, at about 20% less pull than 3x2 |
| 3x2 in an unplated 3.15–3.2 mm through hole, glued face-down on a stepped fixture | set by the fixture | about ±0.03, plus the camera's ±0.05 | Recommended: the gap is independent of board and magnet thickness, and 3x2 pulls more |
| Blind milled pocket | — | ±0.1 or worse | Not recommended |

With fingers, the fixture step is about 1.0 mm. A 3x2 magnet in a 0.8–1.0 mm board then stands about 1 mm proud on the top side too, among the USB-C parts, which is harmless.

## Alignment: the magnets alone are marginal

Once the faces touch, friction (μ about 0.2–0.3) holds the adapter anywhere within about ±0.17–0.33 mm of the magnetic centre. Add the build errors:

- magnet float in its hole;
- hole position tolerance.

The likely worst case is then about 0.35–0.6 mm from a dot's centre. A contact may sit at most about 0.55 mm off centre and stay on gold. The Harwin pogo's tip may also be up to 0.175 mm off its own axis.

Two fixes:

1. **Nest the magnets (owner's call: it changes the visible back).** Glue the camera's magnets 0.25–0.35 mm below the back face instead of flush. The adapter's 3.0 mm magnets then sit in the 3.2 mm pockets:
   - location within about ±0.1–0.2 mm, with rotation fixed by the two pockets;
   - pull unchanged, since the faces still touch;
   - no Gerber change, only the assembly fixture.

   The cost is two shallow dimples on the back, which can collect dirt.
2. **A lip or printed shroud on the camera's bottom edge.** This also takes the cable's pull. Check it against the camera's case.

## Electronics, top side

Parts, all checked against their datasheets. If the owner adopts the sense-first scheme in "Sense before arming" below, these rows are replaced:
- the CH340K;
- the auto-program pair;
- the EN capacitor;
- the button wiring.

| Role | Part | Notes |
|---|---|---|
| USB-C, top mount | GCT USB4110-GF-A | SMT shell, nothing through the board. 3.26 mm tall. Put its mouth 1–2 mm past the camera's bottom edge: a plug overmold is up to 6.5 mm tall and would hit the camera's back. Lower option: mid-mount USB4500-03-0-A in a board cutout (0.9 mm lower) |
| CC | 5.1 k to GND on CC1 and CC2 | 5 V sink, default USB power |
| USB ESD | USBLC6-2SC6 (UMW, already a project part) | |
| USB to UART | WCH CH340K (ESSOP-10, no crystal, DTR and RTS) | Its weak-high TXD and blocking diodes do not hold up a camera that is switched off |
| 3.3 V for the adapter | TLV75733PDYDR | |
| 3V3 to the camera, current limited | TPS2553DBVR, RILIM 43.2 k: 544–673 mA | Meets the 500 mA–1 A rule. It is also the power switch for the reset cycle |
| Charger | MCP73831T-2ACI/OT, RPROG 10 k: 90–110 mA, 4.20 V | Alternative: BQ21040, which adds a safety timer and input overvoltage protection. Charge at room temperature only: the cell allows 10–45 °C, and nothing reads its NTC |
| Auto-program | MBT3904DW1T1G dual NPN, Espressif's two-transistor circuit | RTS alone turns 3V3 off; DTR alone pulls BOOT low through 470 Ω |
| Buttons | PWR (holds TPS2553 EN low) and BOOT (through the same 470 Ω) | |

Sequence, since the camera has no reset contact so a "reset" is a power cycle:

- **esptool settings:** `custom_reset_sequence = D0|R1|W0.6|D1|R0|W0.2|D0`, which needs esptool v4.12.dev2 / v5.3.dev3 or later for the P4's chip revision.
- **Off time:** 0.6 s, against an estimated, unmeasured 0.1–0.15 s rail decay through the camera's 1 k bleed.
- **EN delay:** 4.7–10 µF on the TPS2553's EN, with about 1 k from Q1. Power then cannot return before BOOT is low, whatever the order of the two USB writes.

Size: about 9 ICs and small parts, about 22 passives, LEDs and two buttons. That is about 20 x 13 mm *est.*, larger than the 18.6 x 7.8 mm contact outline, and it grows toward the camera's bottom edge.

## Problems the check found (to settle before drawing it)

1. **HOLD defeats the power-cycle reset (high).** The camera's bootloader hook latches the cell on (HOLD) at every reset. With a charged cell, cutting the adapter's 3V3 then resets nothing, so automatic download fails in the normal case. The manual buttons fail too. This needs a firmware rule, one of:
   - no HOLD when not started by the shutter;
   - a UART "restart into download" command;
   - drop HOLD after an idle time.

   Until then, "turn the camera off first". A camera with no firmware, or with a flat cell, can always be recovered.
2. **No ground-referenced ESD diode on BOOT (high).** If the adapter is seated one row up, such a diode joins the cell (BAT+ dot) to 3V3 (BOOT pin) around the 470 Ω. That is the bridge the rules forbid. Use a bidirectional TVS, for example TPD1E10B06, or put the clamp on the far side of the 470 Ω.
3. **Protect the TXD line, not RXD.** If the adapter is seated one pitch left, the adapter's TXD meets BAT+: 4.2 V through 470 Ω, above the CH340K's 3.8 V limit. Fix with about 1–2.2 k in series, or a BAT54-class Schottky diode to the adapter's 3.3 V.
4. **Current limit against running the camera.** 544–673 mA is enough for flashing, but below the camera's estimated 0.75 A peak. Running on the adapter alone may brown out. RILIM 28.7 k gives 825–989 mA, still inside the 1 A rule.
5. **USB budget.** The adapter draws about 0.35–0.4 A normally, and up to about 0.8 A while a pin shorts during slide-on. That is over a strict USB 2.0 port's 500 mA. Accept and document it.
6. **Sliding on.** The BAT+ pin can cross the camera's 3V3 dot, and the charger would then push the rail toward 4.2 V over about 30 ms *est.* Either test it on the bench, or enable the charger only once seated: the MCP73831 is off with PROG open, so a FET in the RPROG leg does it. "Sense before arming" below answers this, and shows that a slight turn makes it worse.
7. **Smaller items:**
   - add about 10 µF on the adapter's 3.3 V near the TPS2553;
   - check the total VBUS capacitance;
   - use a red or green LED rather than white;
   - keep a separate esptool configuration for Windows, since `U` works only on Unix.

## Sense before arming

The owner asked a follow-up question. Could every adapter pin idle high-impedance or grounded, with software testing the contacts and aborting before it powers anything?

**Yes, and it is worth doing.** In the model, if the adapter powered blindly, 27–37% of the wrong placements it can reach would do harm. Three things limit this answer:
- it is a paper result until the signatures are measured;
- it cannot stop a slip that happens after arming, only end it, and that needs cut-offs in hardware;
- HOLD (problem 1) remains.

Three runs worked on this independently, and two further runs checked them against the maker datasheets and the esptool sources. This section gives their results with the checks' corrections applied. Nothing is drawn.

### What was modelled

The model is a DC model of the camera's six-contact network:
- R111 1 k bleed on 3V3;
- R202 and R203 1 k on TX and RX;
- R205 510 Ω and R204 4.7 k on BOOT;
- F201 on BAT+;
- the module's ESD diodes.

The adapter's pins are placed on the geometry from `tools/build_contacts_footprint.py`. That geometry includes the dots, and also the bare-gold ground outline and the magnet collars.

Each run swept the placements differently:
- **Fingerprint run** ([adapter-fingerprint/](adapter-fingerprint/README.md), scripts and output kept):
  - 4,532 electrically distinct placements, from ±5 mm offsets, both orientations and lift-offs;
  - x 14 camera states, x 4 tolerance corners, x 23 stimulus patterns;
  - tip radius 0.35 mm.
- **Hardware run:** 12,322 positions, ±5 mm across and ±3 mm vertically, both orientations, three camera states.
- **Firmware run:** 0.1 mm steps over ±5 x ±3.5 mm, plus a half turn. This gives 146 contact patterns.

In all three runs, no placement reads as correct unless every pin is on its own dot, apart from the harmless cases below. That includes every one-pitch, two-pitch, diagonal and half-turn misplacement.

### The test

Each sensed pin has a 47 k stimulus resistor, switched to 3.3 V, to ground or to off, and a 100 k-series ADC input. The adapter's GND pin is the reference. The test takes two DC steps and reads eight values:

- **S1:** all five pins high-Z. Read TX, BOOT and BAT+.
- **S2:** 3V3 pulled down, the other four pulled up. Read all five.

With the camera off, the accept bands are as follows. With the camera on, 3V3, TX, RX and BOOT read 3.11–3.40 V in S2, and BAT+ follows the cell:

| Reading | S1, V | S2, V |
|---|---|---|
| 3V3 | about 0 | 0.12–0.20 (0.08–0.25 widened for ESD-diode spread) |
| TX | about 0 | 0.57–0.90 (0.45–1.05) |
| RX | — | 0.57–0.90 |
| BOOT | about 0 | 0.42–0.52 (0.36–0.58) |
| BAT+ | follows the cell; about 0 if the cell is open or the pack has tripped | the cell, or 3.11–3.36 if open |

These bands are for this network only. The adapter circuit below uses a different one. Re-derive the bands with `adapter-fingerprint/run.py` on the network actually drawn, before any band goes into firmware.

Some placements pass without being seated. All of them are harmless:
- **BAT+ pin lifted.** The charger feeds an open pin. Report "BAT+ open: cell unknown", not "no cell". The other five pins reading seated does not prove BAT+ is on its dot.
- **RX pin lifted with the camera on.** DC cannot see it. esptool's sync fails, which catches it.
- **The GND pin on the BAT+ dot with a 0 V cell.** This passes only under policy A below.

Counts by policy:
- **Policy A** (accept a cell reading 0 V): 6 wrong placements pass, in 128 instances.
- **Policy B** (reject a hard-low BAT+): 3 wrong placements pass, in 60 instances.

The stimulus current reaches 197 µA per pin, when a misfit leaves the camera's ground 4.2 V below the adapter's. If 100 µA is a hard limit, use 82 k and re-derive the bands.

### What it depends on

1. **Every non-GND pin must be high-impedance in both polarities.**
   - The range is −4.3 to +7.5 V against adapter ground, at no more than about 1 µA, powered or not.
   - Without this, 36 reachable placements short the cell. For example, an upward slip of about 1.3 mm then shorts it at about 3.3 A with nothing switched on.
   - So no part with a junction to adapter ground may sit directly on BAT+, 3V3 or BOOT:
     - not a switched-off TPS2553 output;
     - not the MCP73831's VBAT;
     - not an open-drain GPIO;
     - not a ground-referenced ESD diode.
2. **The contact tip radius must be 0.25 mm or less** (an effective patch under 0.5 mm).
   - At 0.35 mm, a tip 0.85 mm off centre can bridge its dot to the ground outline. On BAT+ that is a cell short of 1.8–2.8 A, which no test can prevent.
   - At 0.25 mm there is no such bridge, and the pins stay seated up to 0.95 mm off centre.
   - The Harwin finger heads are about 0.7 mm wide, so measure the real contact patch.
3. **Test again just before each power step.** The test is a DC snapshot.
   - Re-run the full active test within a few milliseconds before each enable.
   - While waiting, repeat the active probes every 50–100 ms.
   - Let S2 settle (about 0.5 s *est.*, or until the readings stop moving).
   - If the camera is on, TX and BOOT may toggle. Average the readings, or require the camera to be off.
4. **The ground outline and the magnet collars become contacts once the adapter slips.** They are ground. The one-pitch rules in `misfit()` (`tools/build_contacts_footprint.py`) ignore the collars: one pitch right puts the 3V3 and BOOT tips on a collar. The model includes the collars; whether `misfit()` should too is open.

### Adapter circuit, as corrected

| Role | Part | Notes |
|---|---|---|
| USB bridge, sequencer, watchdog | STM32C071KBU6 (UFQFPN32, 5 x 5 mm) | USB without a crystal (HSIUSB48 with clock recovery); 5 V-tolerant pins; ADC analog watchdog can trigger TIM1 (DS14693 Rev 2). Replaces the CH340K and the auto-program pair. New firmware (TinyUSB). Considered: CH32X035, SAMD11/SAMD21. Rejected: RP2040 (4 ADC inputs, needs a crystal) |
| 3V3 to the camera | TPS2553DBVR-1 (latch-off), RILIM 43.2 k, EN 100 k to ground | **IN from the adapter's 3.3 V rail, not VBUS.** As first drawn it put 5 V on the camera's 3V3 contact (module absolute maximum 3.6 V). The rail must carry about 0.75 A *est.*; a TLV757P from 5 V would then dissipate about 1.3 W. Use a small buck or a separate regulator for the camera, with bulk capacitance so the MCU does not brown out at inrush |
| Charger | MCP73831T-2ACI/OT, RPROG 10 k in series with an SI2312CDS (gate 100 k to ground) | PROG open turns the charger off |
| Series switches, BAT+ and 3V3 | Back-to-back P-FET pair on each, gates 10 k to the common source | Off: blocks both polarities. On: the gates sit at adapter ground, so a pin dragged negative cannot pull the switch or charger output below about +\|VGS(th)\|, and the 673 mA and 100 mA limits really bound the fault. The project's SI2333DDS is rated 12 V; the check advises 20 V parts (not chosen) because the ESD clamp can exceed 12 V |
| BOOT | Back-to-back SI2312 pair, 100 k from gates to common source, driven by a P-FET from the adapter's 3.3 V, off by default | The gate drive must float with the pin. Driving the gates from an MCU pin through a 1N4148W (first drawn) still lets the pair turn itself on when BOOT goes negative. An open-drain GPIO through 470 Ω is a direct ground clamp. Alternative: one N-FET with a Schottky diode in series with its drain |
| Output current | INA2180A1, 0.2 Ω (3V3) and 1 Ω (BAT) | Detects the adapter leaving the camera. The first drawn threshold of 2 mA is inside the measurement error. Set it from the measured download-mode current, or zero the reading with the switches off at each arming |
| UART | SN74LVC2G125 (Ioff; output enable pulled to Hi-Z) with 2.2 k series | Replaces the "protect TXD" fix in problem 3 |
| ESD on the five pins | TPD1E10B06 bidirectional, ±6 V minimum breakdown | Replaces problem 2's ground diode |
| Sense and probe, each pin | 100 k + 100 k divider to the ADC; 10 k probe with 47 k to ground at the MCU pin | Keeps the ADC pin at or below 3.75 V for +7.5 V on the contact |
| Backstops with no CPU in the loop | Comparators on the 3V3 pin: above about 3.45 V, cut both outputs; below about 2.9 V while armed, cut 3V3 | See "What it cannot prevent" |
| Enables | Every enable pulled to its off level. One of each output's two enables fed through an AC-coupled keep-alive from a timer, so it drops within about 1 ms if the clock stops, the CPU hangs or the MCU resets | Use opposite polarities for the two enables. Read AN2606 and keep the enables off every pin the ROM bootloader drives |
| Kept from above | USB4110, 5.1 k CC, USBLC6-2SC6, TLV75733P for the adapter's own logic | |

Rejected: LM66100 as the charger's switch. When disabled, its body diode still conducts from input to output (SLVSEZ8A pp. 4–5).

**Size.** About 25 x 18 mm *est.*, against the first estimate of 20 x 13 mm. Ways to shrink it:
- 4 x 0402 resistor arrays;
- the INA2180 in WSON;
- SOD-323 diodes;
- dual-FET packages;
- or the low parts on the bottom side, outside the contact pocket.

**Pins.** The 32-pin package has no pin left for a button. Options:
- use PF2-NRST and give up external reset;
- read the button on an ADC channel;
- use the 48-pin package.

### Sequence

1. **Sense.**
   - All outputs off and every pin high-Z.
   - Run S1 and S2 repeatedly. Readings must agree three times over 0.3 s.
2. **Ready.** Repeat the active probes every 50–100 ms. Any change sends the adapter back to sense.
3. **3V3, only when the host asks.**
   - Re-run the full test.
   - Hold BOOT low.
   - Set both 3V3 enables.
   - Check the steady current and the contact drop.
   - The inrush test (40–220 µF *est.*) needs sampling at 50 kHz or more over the first 5 ms. Without that, drop it.
4. **Confirm download mode.** Read the ROM banner on UART0 at 115200: match `(DOWNLOAD(` or `waiting for download`, not the date. Alternatively, esptool's SYNC answer.
   - Only the ECO1 log was found; newer chips' wording is unverified.
   - If the camera burns the ROM print off, only SYNC remains.
5. **Charger last.**
   - Run a toggle test: BAT+ must respond.
   - Re-run the test, then turn on the PROG FET.
   - If BAT+ reads open, either only program, or stop unless charge current appears within about 50 ms.
6. **Monitor at 1 kHz or faster.** Cut both outputs on any of:
   - the output current dropping (the adapter has left);
   - BAT+ at 4.25 V or more (below the pack's own protection);
   - the 3V3 pin out of band.
7. **Fault.** Latch off until cleared (owner's choice, below).

**DTR and RTS.** As first written, the emulation loses the download request under esptool's real line sequences. The camera then boots its application, which sets HOLD. The firmware must emulate the old EN delay:
- Latch "boot requested" if DTR alone is seen at any time while EN is low.
- Act on EN's release only after about 20 ms *est.* of stable lines, and only once the rail has decayed.
- Test it against esptool's Classic and UnixTight sequences and the custom sequence above.

TinyUSB has the callbacks for this: `tud_cdc_line_state_cb` and `tud_cdc_line_coding_cb`.

**HOLD.** The adapter can detect it: the 3V3 pin stays up after the adapter switches off. It then reports it and refuses. It cannot reset the camera, so problem 1's firmware rule is still needed.

### What it cannot prevent

- **An upward slip while programming.**
  - After the first pin leaves its dot, 0.30 mm more travel reaches a reverse-polarity contact through the collar or the outline. Charging, that takes 3.0 mm.
  - The TPS2553 limit (544–673 mA, 2 µs response) and the series pair bound the fault.
  - F201 tripping is not assured, and the pin-side FET dissipates watts until the cut.
  - It is too fast for firmware. Nesting the magnets (fix 1) or a shroud removes it.
- **A slide or turn while charging.** For straight slides, the charger cannot overdrive the camera's 3V3 rail: the worst case is 2.45 V, because the GND pin is then off ground. A 2.5° turn, though, lets the BAT+ pin reach the 3V3 dot while the GND pin is on the outline. With the camera running, 100 mA lifts that rail from 3.3 to 3.6 V in 0.14–0.5 ms *est.* The 3.45 V comparator is therefore essential, not optional. Future scans should include turns of at least ±10°.
- **Shorted protection.** A shorted series FET silently removes one of the two barriers. Self-test while lifted (the test reads nothing): enable each output with its pair off, and check that the pin stays near 0 V.
- **Unmeasured figures.** Every band and threshold here is a paper figure. The unpowered module's load on the 3V3 rail is not modelled.

### Owner decisions

1. **Strict: all six pins correct before any output, charge-only included.** Recommended.
2. **Reject a hard-low BAT+ (policy B).** This catches a BAT+ tip shorted to the outline. It relies on the pack's protection never showing a low-impedance source below about 2.75 V, and it refuses a pack that really reads 0 V. Recommended.
3. **Never power 3V3 unless the host asks.** Recommended: powering it boots the application, which sets HOLD.
4. **Clearing a fault: lift the adapter off, or press a button.** The button costs a pin.
5. **The 0.30 mm program-mode slip margin.** Options: nest the magnets, add a shroud, or accept a bounded fault during short program sessions.
6. **Contacts with a tip radius of 0.25 mm or less.** Measured, not taken from the catalogue.
7. **Problem 1's HOLD rule in the camera firmware.**
8. **Whether `misfit()` should model the collars.**

## First-adapter tests

1. Measure the pull of one real 3x1/3x2 pair before choosing contacts.
2. Scope EN, 3V3 and BOOT at plug-in, on a data host and on a power-only source, and during esptool's sequences on Windows and Linux.
3. Measure the camera's rail decay and its current in download mode.
4. Check item 8 of the board report: back-feed through U101 with a flat cell. If it happens, it changes the no-cell signature, and BAT+ could follow 3V3.
5. Measure the six signatures on a real camera in each state:
   - off;
   - no cell or a flat cell;
   - running;
   - download mode.

   Measure them in the misfit positions too. Then re-derive the bands with `adapter-fingerprint/run.py` on the drawn network.
6. Measure the chosen contact's real tip patch (it must be 0.25 mm radius or less).
7. Force a short and a reversal on each output, and time the cut. Measure the camera's download-mode current and its rail capacitance.

## Sources

The maker datasheets read, with page references, are recorded in the research run's results:

- Harwin S7231-45R, S7221-45R and P70-6000045R drawings, and the Harwin range table;
- Mill-Max catalogue pages 23 and 28.2;
- Same Sky CPG-70-SMT-B;
- Rogers PORON 4701-30 publication 17-006 and its CFD curves;
- JLCPCB flex capabilities;
- WCH CH340DS1 V3D;
- Microchip DS20001984H;
- TI SLVS841G (TPS2553), TLV757P, BQ21040, SLVSBO7O (TPD4E05U06);
- onsemi MBT3904DW1;
- GCT USB4110, USB4500 and USB4510 drawings;
- the Grepow cell specification in the repository.

The sense-first runs, with page references in their results:
- ST DS14693 Rev 2 (STM32C071);
- TI SLVS841G (TPS2553), SLVSEZ8A (LM66100), INA2180, SN74LVC2G125 and TPD1E10B06;
- Microchip DS20001984H (MCP73831);
- Vishay SI2333DDS and SI2312CDS;
- WCH CH32X035 V2.2;
- Atmel-42363 (SAMD11), and the SAMD21 and RP2040 datasheets;
- the ESP32-P4 datasheet and an ECO1 ROM log;
- the esptool sources, and TinyUSB commit 9adcc93.

Not read:
- the STM32C071 reference manual: can the analog watchdog trigger the cut through TIM1 with no CPU?;
- AN2606: which pins the ROM bootloader drives.

The TPS2553's EN turn-off time and the MCP73831's shutdown time are not specified, so the fast cut rests on the series pairs.

Magnet figures come from supermagnete's S-03-01-N and S-03-02-N product data. Two independent calculations of the model agree to 0.01 N.
