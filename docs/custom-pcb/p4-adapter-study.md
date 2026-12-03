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

Parts, all checked against their datasheets:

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
6. **Sliding on.** The BAT+ pin can cross the camera's 3V3 dot, and the charger would then push the rail toward 4.2 V over about 30 ms *est.* Either test it on the bench, or enable the charger only once seated: the MCP73831 is off with PROG open, so a FET in the RPROG leg does it.
7. **Smaller items:**
   - add about 10 µF on the adapter's 3.3 V near the TPS2553;
   - check the total VBUS capacitance;
   - use a red or green LED rather than white;
   - keep a separate esptool configuration for Windows, since `U` works only on Unix.

## First-adapter tests

1. Measure the pull of one real 3x1/3x2 pair before choosing contacts.
2. Scope EN, 3V3 and BOOT at plug-in, on a data host and on a power-only source, and during esptool's sequences on Windows and Linux.
3. Measure the camera's rail decay and its current in download mode.
4. Check item 8 of the board report: back-feed through U101 with a flat cell.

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

Magnet figures come from supermagnete's S-03-01-N and S-03-02-N product data. Two independent calculations of the model agree to 0.01 N.
