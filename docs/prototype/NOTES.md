# Prototype hardware decisions and constraints

## 2026-10-13  Select the 73-degree VD56G3 module and defer custom VD5943 optics

**Why:** CAM-6G3-073CLR provides monochrome global-shutter capture with fitted 73° diagonal optics in a published 4.68 mm module. It avoids making custom optics a prerequisite for the functional prototype. The higher-resolution VD5943 remains a future direction, but stock modules are much taller and no qualified near-73°, under-5-mm fitted assembly was found.
**Rejected:** silently retaining the recovered CAM-5G0-079CLR selection, substituting the 84° VD56G3 module, or treating a compact lens catalog's optical TTL as complete module thickness/compatibility. The complete camera still needs a ≤5 mm stackup review.
**Evidence:** [camera/module and optics research](prototype-parts-and-camera-research.md); [D-02 and FD-01](../decisions/2026-10-13-project-baseline.md); commit `cf9302c9`.
**Provenance:** reconstructed from explicit user selection in review transcript message 020 and dated manufacturer research. No quantity-500 supplier allocation is established by small-stock observations.

## 2026-10-14  Build the first prototype by hand on Nucleo and defer factory selection

**Why:** the user chose to assemble the NUCLEO-N657X0-Q prototype personally before selecting a custom-board manufacturer. This keeps current bring-up independent of production BOM, stackup, sourcing and assembly decisions.
**Rejected:** promoting the earlier JLCPCB Standard recommendation or PCBWay fallback into an approved factory/order; requiring production PCB fabrication before a functional camera. Manufacturing selection is deferred until the custom-board design is ready to qualify.
**Evidence:** [D-35](../decisions/2026-10-13-project-baseline.md); [historical PCBA feasibility](../manufacturing/china-pcba-feasibility.md); commit `73fe5a31`.
**Provenance:** reconstructed from the explicit user instruction recorded with D-35. Prior manufacturing research establishes feasibility leads, not a purchase or supplier commitment.

## 2026-10-14  Defer photographic flash until ambient-light images justify it

**Why:** the user selected ambient light for the first prototype and retained photographic flash as future work. The earlier flash-specific battery/brightness discussion did not select a camera power replacement or a ready circuit; working distance, pulse energy, recharge, thickness and timing depend on actual image needs.
**Rejected:** including xenon/chemical/LED flash hardware or the separate AA-cell proposals in the current prototype BOM. Status LEDs are unaffected.
**Evidence:** [D-34 and FD-06](../decisions/2026-10-13-project-baseline.md); [earlier flash discussion](../../research_notes/Global%20X%20Camera%20decision%20review/chat_sources/6a887bc5-aa48-83ea-bda2-31a0fa35fd91.md); commit `b45283b5`.
**Provenance:** reconstructed from explicit user deferral and the preserved related-project discussion; no unrecorded rejection of future flash is inferred.

## 2026-10-15  Start with manual exponential exposure and fixed unity gains

**Why:** the user selected a potentiometer sampled by the ADC before acquisition, with fixed analog/digital 1× gains and an exponential exposure range from the fastest supported setting to one second. Finer adjustment at the short end is intentional; the actual camera will determine the tuned curve.
**Rejected:** a linear exposure mapping or an implicit automatic-gain/exposure algorithm for this starting point. Exact potentiometer, ADC interface and calibrated mapping remain deferred to hardware testing; settling/configuration time belongs in the exposure-start budget.
**Evidence:** [D-36, D-38 and D-39](../decisions/2026-10-13-project-baseline.md); commits `b3ac8292`, `5cf7aae8`.
**Provenance:** reconstructed from explicit user choices on October 14–15; the note dates the final curve/gain selection. It does not claim the potentiometer is implemented in current fixed-exposure bench firmware.

## 2026-10-17  Choose the existing Alliance NAND over a smaller convenience board

**Why:** the user selected AS5F14G04SND-10LIN for the NAND path. Its 4 Gbit capacity is a closer fit to the ≥200-photo requirement; Flash 5 Click's fitted 1 Gbit W25N01GV is convenient for commands but cannot hold that many full-resolution photos. Choosing the existing Alliance avoids a later device port if a compatible carrier is available.
**Rejected:** treating the Click board as the same NAND or as sufficient final capacity; promoting historical Micron/Winbond/parallel recommendations into a new part selection. Exact production device and retention qualification remain open.
**Evidence:** [selection and alternatives](alliance-nand-wiring.md); [procurement context](prototype-parts-and-camera-research.md); commits `c0e316e7`, `dd97c945`.
**Provenance:** reconstructed from explicit user choice and exact fitted-part comparison. The later SD prototype does not retroactively qualify Alliance NAND operation.

## 2026-10-18  Prefer Arduino convenience over hardware quad for the deferred NAND assembly

**Why:** after considering hardware quad options, the user made the final choice to use the existing Alliance NAND on Arduino headers, allowing bit-banging. VDDIO4 can be isolated to 1.8 V; the separate CN16 hardware XSPI port is on stock 3.3 V VDDIO2 without a simple isolation link. Sharing the 1.8 V boot-NOR bus would add fine solder taps, loading and boot-recovery risk.
**Rejected:** describing Arduino quad GPIO as hardware QSPI/DMA; combining the old CN3/VDDIO5 map with VDDIO4 rework; unqualified VDDIO2 cuts or silent boot-bus sharing. The physical convenience knowingly trades off throughput.
**Evidence:** [final mapping and hardware alternatives](alliance-nand-wiring.md); [assembly guide](nucleo-assembly-guide.md); commits `921a4a6b`, `dc423503`, `d6e28a9c`.
**Provenance:** reconstructed from the final explicit choice superseding the earlier hardware-quad preference. October 19 confirmed the banks still at 3.3 V; this remains a deferred NAND plan, not performed rework.

## 2026-10-18  Repurpose Arduino AREF only after isolating it and the NAND bank

**Why:** the user preferred all NAND connections on Arduino headers, so CN14.8/AREF became the canonical 1.8 V VCC contact fed from CN3.10/VDDIO4. R125 must remain absent to isolate VREFP; SB24 and the 3.3 V pull-ups R88/R89 must be removed before feeding the bank at 1.8 V. PA3 remains a main-domain output and must use open-drain CS with a 1.8 V pull-up.
**Rejected:** a separate direct CN12.14-to-NAND lead as the canonical plan; applying 1.8 V without removing 3.3 V paths; driving CS push-pull high; attaching a 3.3 V shield to the converted bank.
**Evidence:** [canonical Arduino wiring](alliance-nand-wiring.md#selected-arduino-header-bit-bang-mapping); commit `aedefb74`.
**Provenance:** reconstructed from explicit user wiring preference and the reviewed board connections. This conditional NAND-only plan must not be applied to the active 3.3 V SD setup.

## 2026-10-18  Do not assume the Alliance page cache permits next-page loading during programming

**Why:** the exact AS5F14G04SND-10LIN review found load → execute → OIP-clear sequencing, no supported pipelined cache-program command, and no separate cache-ready status. Random-data loads belong to Internal Data Move, not an independently loadable second page. MCU preparation can overlap array programming, but the documented SPI loads remain serialized.
**Rejected:** using `max(transfer, program)` for this device merely because generic text mentions cache operations; probing undocumented load-during-busy behavior and treating one success as production support. Manufacturer exact-part confirmation would be required to reopen that assumption.
**Evidence:** [next-page preload audit](alliance-nand-wiring.md#estimated-time-and-energy-penalty); [faster-part comparison](../../reports/Faster%20camera%20storage%20alternatives.md); commit `6ebd4d5e`.
**Provenance:** reconstructed from the dated command/status/timing audit. Faster serial parts and genuine-cache parallel NAND were research alternatives, not replacements selected by the user.

## 2026-10-19  Use native one-bit SDMMC2 with the seven-pin breakout

**Why:** the passive SPI-labelled breakout exposes CLK/CMD/DAT0/DAT3 but not DAT1/DAT2. Native one-bit SDMMC2 uses those available contacts with hardware CRC/flow control/DMA support, while the reviewed CN3 route avoids the Arduino analog-divider/LED loads. The user chose to use the existing board without socket rework and maximize one-bit throughput.
**Rejected:** calling the four-data-line SD interface QSPI; expecting four-bit operation from missing contacts; substituting mechanical CD for DAT1/2; continuing the older Arduino SPI wiring. A later full-pin breakout can support a separately qualified four-bit change.
**Evidence:** [breakout limits and selected wiring](sd-breakout-benchmark.md); commits `777a4b96`, `0c9d601d`, `6224f912`.
**Provenance:** reconstructed from user hardware constraints, the final interface decision and subsequent read smoke test. The GPIO banks remained 3.3 V; no NAND voltage conversion is implied.

## 2026-10-19  Internal pulls are a bench convenience, not complete SD reset-time bias

**Why:** internal CMD/DAT0/DAT3 pulls can support the requested unchanged-breakout experiment, but MCU pulls disappear in reset and the card's own startup pull covers DAT3 only. Hidden DAT1/DAT2 contacts cannot be biased by those MCU pins. Native CS/DAT3 is an input with pull-up, not a driven SPI chip select.
**Rejected:** treating successful initialization as full electrical qualification; selecting four-bit/UHS 1.8 V mode on this wiring; assuming weak pull-ups generate high-speed transfer edges. Keep the interface at 3.3 V until a separate physical change is qualified.
**Evidence:** [supply, pull-ups and initialization](sd-breakout-benchmark.md#supply-pull-ups-and-initial-firmware-setup); commits `b49741cc`, `0c9d601d`.
**Provenance:** reconstructed from the accepted experimental convenience and documented carrier/reset limitations, not an additional hardware-change authorization.

## 2026-10-19  Evaluate SD cards for predictable write completion as well as throughput

**Why:** in the related card comparison the user made unpredictable write delay as important as write speed, with read speed unimportant, capacity above 1 GB sufficient, a simple STM32N6 interface, and a preference for 3.3 V. This makes completed-write latency under the actual image workload a selection criterion, not just advertised sequential bandwidth.
**Rejected:** selecting a card solely by read MB/s, capacity, an industrial label or a video-speed badge. Specific SanDisk/Kingston models and four-bit 50 MHz operation in the response were candidates, not user-approved purchases or qualified results; p90 alone does not bound rare stalls.
**Evidence:** [Compare SD Cards](https://chatgpt.com/c/6ad6749b-fed8-83ea-9d9f-433ae6ae2652), user turns October 19 at 19:51:58 and 20:22:49 UTC; [related-chat coverage](../notes-bootstrap-2026-10-24.md); [benchmark boundary](sd-breakout-benchmark.md#what-the-comparison-can-establish).
**Provenance:** reconstructed from the complete related chat retrieved during October 24 bootstrap. User selection criteria are explicit; proposed card models remain research.

## 2026-10-24  Give the gain slider the full analog range while retaining unity digital gain

**Why:** the user wants separate manual exposure and gain controls and explicitly approved 1×–8× analog gain for the second slider. This adds low-light adjustment without requiring longer exposure, while keeping the stored RAW samples free of an additional digital-gain multiplier. Higher analog gain trades highlight headroom for signal amplification; it does not collect more photons.
**Rejected:** retaining the October 15 fixed-1× analog policy, extending the slider through digital gain, or selecting an automatic gain/exposure loop. Digital gain stays 1×. Equal-stop slider mapping (approximately 1×, 2×, 4×, 8× at equal travel intervals) is the recommended firmware mapping, quantized to the sensor's 29 analog codes; endpoint calibration and exact ADC wiring remain to settle.
**Evidence:** the user's “Yes” to “Shall we use the full 1×–8× analog-gain range for the gain slider?” in this chat on 2026-10-24; [current policy D-50](../decisions/2026-10-13-project-baseline.md); [VD56G3 datasheet §3.4.4](https://www.st.com/resource/en/datasheet/vd56g3.pdf), analog gain = 32/(32−code), code 0…28. Check the configured analog ceiling and verify the applied gain during implementation; [UM2602](https://www.st.com/resource/en/user_manual/um2602-how-to-integrate-and-configure-the-vd56g3-vd66gy-and-vd16gz-devices-from-a-hardware-and-software-perspective-stmicroelectronics.pdf) documents the default 4× limit.
**Provenance:** recorded contemporaneously after explicit approval. This supersedes only the analog-gain part of the October 15 unity-gain note; the exposure-range requirement remains. No slider wiring or gain-control firmware has been installed or qualified.

## 2026-10-24  Use conditioned Arduino analog inputs and switch both control pots together

**Why:** the user approved two 10 kΩ linear sliders, their low ends at ground and high ends supplied by one 3.3 V GPIO during sampling, with wipers routed through the Nucleo's conditioned A0/A1 inputs. The board's dividers/buffers translate the header range to the MCU's 1.8 V ADC, avoiding a voltage-bank modification. Nominal pot current is 2 × 3.3 V / 10 kΩ = 0.66 mA while enabled.
**Rejected:** applying 3.3 V directly to an unconditioned MCU ADC input; keeping the pots continuously energized; or merely floating their shared supply after reading. Wait for the analog supply, drive HIGH, overlap settling/ADC setup with independent initialization, sample and latch both positions, drive LOW, then apply sensor parameters. Keep the shared drive LOW before analog-rail shutdown. Companion digital pins PF5/PC10 remain high impedance with pulls disabled.
**Evidence:** the user's “Yes” to the buffered Arduino-input proposal on 2026-10-24; [UM3417 analog input adaptation and connector map](https://www.st.com/resource/en/user_manual/um3417-stm32n6-nucleo144-board-mb1940-stmicroelectronics.pdf); reviewed MB1940 C02 schematic sheet 10 (470 kΩ/560 kΩ dividers and TSZ122 buffers). A0/CN4.1 feeds PA8/ADC12_INP5; A1/CN4.2 feeds PA9/ADC12_INP10. [TSZ122 timing](https://www.st.com/resource/en/datasheet/tsz122.pdf) makes instantaneous sampling inappropriate; 100–200 µs is a provisional settling window to test, not a qualified system limit.
**Provenance:** recorded contemporaneously after approval. A0 is assigned to exposure and A1 to gain as the wiring convention. Exact shared-supply GPIO, settling/calibration implementation and physical wiring remain to qualify. Separate GPIO/ADC-reference rails are not inherently ratiometric; calibrate endpoints and test rail variation. Switching removes pot current, not the onboard buffers' own powered bias. No firmware or hardware was changed.

## 2026-10-24  Reserve Arduino D7 PE11 for the shared slider supply

**Why:** the user already has sliders and asked for the high-side connection. PE11 is available on Arduino D7/CN13 pin 8 and the same net at CN15 pin 23, on the board's main 3.3 V I/O supply. It provides a convenient common switched supply for the two 10 kOhm controls without disturbing native SD, camera, recovery or phase-marker wiring. Configure low-speed push-pull, LOW initially and after sampling; nominal combined pot current is 0.66 mA.
**Rejected:** using D2/PD0 or D4/PE0 as apparently spare Arduino pins: current capture code still uses both as diagnostic outputs. A permanently connected 3.3 V rail would defeat the selected switched-pot behavior.
**Evidence:** [UM3417 tables 16-20](https://www.st.com/resource/en/user_manual/um3417-stm32n6-nucleo144-board-mb1940-stmicroelectronics.pdf); MB1940 C02 schematic sheets 3, 6 and 10 and ODB++ net 147 (only U21-E11, CN13-8 and CN15-23); DS14791 PE11 supply note (1); current `firmware/capture-raw/runtime.c` initialization of PD0/PE0 and `firmware/capture-timing/stage1_sensor.c` PE0 trace toggles. [Canonical control wiring](../hardware-firmware-interface.md#current-behavior-and-firmware-contract).
**Provenance:** selected contemporaneously in response to the user's wiring question. This resolves D-51's previously unassigned shared GPIO. Physical wiring, ADC/pot firmware and measured settling remain unqualified; no hardware or firmware was changed in this documentation step.

## 2026-10-24  Reserve the requested bulb region pending sensor capability qualification

**Why:** the user wants the upper 10% of exposure-slider travel to select B, integrating while the shutter button remains pressed and finishing on release. Preserve that UI request, but true single-frame bulb is not established for the VD56G3. The remaining travel would retain manual timed exposure if this mode is qualified.
**Rejected:** treating a frame-start trigger as an exposure gate; promising that STOP_STREAM ends the active integration and returns its partial exposure; or silently substituting stacked frames for the requested continuous exposure. Stacking is only an alternative to discuss because it changes noise, timing, memory, energy and the stored object representation.
**Evidence:** [UM2602 Rev 8](https://www.st.com/resource/en/user_manual/um2602-how-to-integrate-and-configure-the-vd56g3-vd66gy-and-vd16gz-devices-from-a-hardware-and-software-perspective-stmicroelectronics.pdf), sections 6, 13.5 and 14.7: streaming stop, frame-start synchronization, and programmed 16-bit integration duration in lines. No documented exposure-end input or command was found. Whether a live duration update can affect the integration already underway requires an experiment or ST confirmation; it must not be assumed.
**Provenance:** contemporary user request and documentation review; no sensor experiment or firmware change. Button sensing independently of regulator RUN, power hold through readout/save, long-exposure limits and fault/timeouts would also need implementation. Existing capture behavior is unchanged.

## 2026-10-24  Defer bulb mode to future feature FD-07

**Why:** after reviewing the undocumented sensor capability, the user explicitly moved bulb mode to the future-features list. Retain the requested behavior: the upper 10% of the exposure slider selects B, exposure continues while the button is held, and release ends exposure before readout/save. It is not part of current prototype implementation.
**Rejected:** making bulb experiments a prerequisite for the current controls, reserving an inactive 10% band in the current timed-exposure mapping, or substituting frame accumulation without a separate decision. The current plan keeps the full slider range for manual timed exposure, from the fastest qualified duration to the existing 1 s target; endpoints still need hardware qualification.
**Evidence:** the user's October 24 instruction, "ok, lets add this to the list of future features," following the sensor-interface review above; [future direction FD-07](../decisions/2026-10-13-project-baseline.md#future-directions-explicitly-retained).
**Provenance:** recorded contemporaneously. Supersedes the earlier provisional reservation as current scope, preserving its desired future UI. Revisit actual sensor exposure-end control, long-exposure limits, button sensing, power hold through saving and energy before adoption. No firmware or hardware changed.

## 2026-10-24  Retain the SDMMC2 wiring when moving to a full-pin SD carrier

**Why:** the user selected Pzsmocn PZSSD001 (Amazon B08FB3GC34), which exposes D1 and D2 in addition to the signals already wired. Retaining CN3 CLK/CMD/D0/D3 and the existing supply/ground avoids moving established Nucleo connections; adding PC5/CN3.15 and PC0/CN3.17 prepares the native four-bit interface.
**Rejected:** calling the wider SD bus QSPI, using mechanical CD as data, or treating new wiring as an already negotiated/qualified four-bit link. Existing CS maps to D3, not CD. Installed v18 stays one-bit until the driver and card/controller width negotiation are changed and tested.
**Evidence:** [replacement wiring table and supplier pin diagram](sd-breakout-benchmark.md#october-24-replacement-pzsmocn-pzssd001-full-pin-breakout); existing MB1940 C02 CN3 mapping and DS14791 AF11 assignments cited there; `firmware/sd-storage/sd_card.c` configures only PC2/3/4 and keeps PE4 input/pull-up.
**Provenance:** recorded from the user's October 24 replacement-board selection and request for old-wire-to-new-pin instructions. Physical rewiring, delivered carrier bias network and four-bit throughput remain unverified; no firmware or instrument state was changed for this plan.

## 2026-10-27  Lock the prototype SD clock/ground pair and nearby power pins

**Why:** after reporting successful cycles without probes when CLK and ground were brought together, the user explicitly selected a twisted CLK/GND pair for the prototype. Moving SD ground to CN3.8 and VCC to CN3.5 allows tighter routing next to CLK at CN3.3. This is the canonical connection plan; CMD and all four data connections remain unchanged. Keep the pair short and closely coupled, with no series CLK resistor in this selected setup. Wire placement remains a known cause of link failures and must be preserved or requalified after handling.

**Rejected:** restoring the separated CLK/ground wiring or previous CN3.19/CN5.4 power endpoints as the current assembly plan; treating successful cycles as measured analog margin or complete image-readback qualification; assuming both 3.3 V supply contacts use the same regulator branch. CN3.5 is main VDDIO, while old CN5.4 is auxiliary VDD3V3. Account for the branch change in subsequent power comparisons; no voltage-bank conversion is selected.

**Evidence:** direct user instruction on October27 to lock in the twisted connections, explicitly reporting GND→CN3.8 and VCC→CN3.5. [Canonical wiring and diagram](sd-breakout-benchmark.md); [UM3417 Rev4 Table20](https://www.st.com/resource/en/user_manual/um3417-stm32n6-nucleo144-board-mb1940-stmicroelectronics.pdf) lists CN3.3=PC2, CN3.5=VDDIO and CN3.8=GND. MB1940 C02 manufacturing ODB++ independently maps those contacts to PC2/net186, VDDIO/net11 and GND/net358. [Electrical interpretation and earlier uncertainty](../../firmware/sd-storage/NOTES.md#2026-10-27--treat-clockground-routing-as-an-experimental-variable). No agent bench operation, firmware change, new energy measurement or full-image readback accompanied this documentation change.

## 2026-11-07  Verify the supplied uxcell thumbwheel electrically before assigning physical pins

**Why:** the user identified the actual control as Amazon B07JLFC7FC, uxcell
50 kOhm 16 x 2 mm five-pin duplex thumbwheel, replacing the earlier assumed
10 kOhm slider hardware. The matching product listing identifies B503 and SKU
a18081800ux0125 but supplies no pinout. The search did not establish a
manufacturer datasheet tied to this SKU. A firsthand uxcell B503 teardown
draws a shared end (1), wipers (2/3), and opposite ends (5/4 respectively),
but does not qualify the user's delivered batch or physical viewing direction.

**Rejected:** presenting an ALPS RK14J lookalike datasheet or a generic B503
pin diagram as authoritative for this uxcell part; wiring by an assumed
left-to-right numbering. Confirm constant end-to-end resistance near 50 kOhm
and complementary variable wiper resistances with the unpowered part isolated.
Use one verified track for each independent knob; a duplex wheel moves both
tracks together. Revisit ADC settling/loading for 50 kOhm during control
bring-up rather than silently retaining a 10 kOhm qualification.

**Evidence:** user product photograph and [exact purchase link](https://www.amazon.com/dp/B07JLFC7FC);
[matching uxcell product listing](https://www.harfington.com/products/p-1100763);
[firsthand teardown and internal-track photograph](https://theblinkyledblog.blogspot.com/2016/04/uxcell-b503-b501-audio-duplex.html).
No meter measurements, control firmware, or new canonical pot pin assignment
were made in this lookup. Existing MCU-side A0/A1 and PE11 assignments remain
the proposed interface, not proof of this component's internal connections.

## 2026-11-07  Move the shared control supply to Arduino A5 PH2

**Why:** the user prefers the shared switched supply beside the A0/A1 wipers
for neater assembly. A5/CN4.6 connects to PH2 through fitted SB3 on the stock
C02 board. SB2 is open, isolating PH9/I2C SCL and its pull-up. PH2's VDDIO4
remains at 3.3 V in this SD prototype. Two separate 50 kOhm pot tracks draw
132 uA nominal together; the A0/A1/A5 470 kOhm + 560 kOhm conditioning
dividers add at most about 10 uA nominal. This is well below the 6.5 mA
load specified for low-speed GPIO output-high performance at 3.3 V.

**Rejected:** retaining the more distant PE11/D7 assignment solely because it
was selected earlier; driving PG15 (the buffered ADC companion) or PH9
instead of PH2; assuming the historical 1.8 V NAND-bank conversion happened.
Use PH2 low-speed push-pull, initially LOW, HIGH for settling/sampling,
then LOW before analog-rail shutdown. The high ends are supplied; the wipers
remain A0 and A1. D9/PD7 power HOLD is unchanged. If VDDIO4 is later converted
to 1.8 V, revisit the control range and calibration rather than retaining a
3.3 V assumption.

**Evidence:** [UM3417 Rev4 table 17 and default bridge footnote](https://www.st.com/resource/en/user_manual/um3417-stm32n6-nucleo144-board-mb1940-stmicroelectronics.pdf#page=31);
saved MB1940 C02 schematic sheet 10 (SB3/SB2, A5 divider and U9B);
[DS14791 Rev11 table 66](https://www.st.com/resource/en/datasheet/stm32n657x0.pdf#page=172);
[current wiring](../hardware-firmware-interface.md#current-behavior-and-firmware-contract).
This supersedes the October 24 PE11/D7 supply choice. Component pin numbering
still needs the meter check recorded above. ADC firmware, settling and
accuracy remain unqualified; no firmware or bench operation accompanied this
wiring update, and the board remains disconnected for assembly.

## 2026-11-07  Group the exposure control on A3 A4 and A5

**Why:** the user wired the exposure thumbwheel to three adjacent Arduino
contacts: low end A3/CN4.4, wiper A4/CN4.5, high end A5/CN4.6, and confirmed
that A4 is the input to read. Stock C02 routing gives PA2 for the LOW drive,
PH2 for the switched HIGH drive, and buffered PF3/ADC1_INP16 for the wiper.
Keep A4's PC12 digital companion input/no-pull. Configure PA2 LOW before
enabling PH2 and retain it LOW during sampling; A3 is not a fixed ground pin.

**Rejected:** retaining A0/GND as the current exposure hookup, reading A3's
analog companion instead of the A4 wiper, or treating successful raw samples
as camera exposure integration. Gain's A1/CN4.2 wiper, CN5.6/GND return and
shared A5 high remain proposed, not newly confirmed. The earlier physical
thumbwheel pin-numbering caution and endpoint/settling qualification remain.

**Evidence:** direct user wiring statement and A4 clarification on November 7;
saved MB1940 C02 sheet 10 (SB6, SB5/SB4, SB3/SB2 and U9A) and DS14791
PF3/ADC1_INP16 mapping; [current wiring table](../hardware-firmware-interface.md#current-behavior-and-firmware-contract)
and [RAM-only diagnostic](../../firmware/control-smoke/README.md). The first
v5 diagnostic reads A4 at 10 Hz with raw values around 1190, PA2 LOW and PH2
HIGH, without reported errors. Full-travel validation is pending. No NOR
programming or integration into capture firmware accompanied this smoke test.
This supersedes only the exposure A0/GND plan in earlier notes; A5 remains
the selected shared supply and D9/PD7 power HOLD is unchanged.

## 2026-11-09  Exposure control now occupies A0 through A2, freeing A3

**Why:** while reviewing whether HOLD could move to A3, the user reports
that the exposure knob has physically moved to A0–A2. This supersedes the
previous A3–A5 exposure hookup and frees A3 from that knob connection.
Exact low/wiper/high roles within the new group were not restated; do not
invent them or assume the older proposed gain use of A1 remains available.

**Rejected:** reusing the old control-smoke program unchanged with the new
hookup, or claiming it already supports A3 HOLD. That diagnostic explicitly
drives PA2/A3 LOW. Installed USB HOLD remains PD7; an A3 migration needs
capture/USB/recovery/shutdown firmware updates before use.

**Evidence:** direct November9 user clarification; current
`firmware/control-smoke/control.c` drives `output(GPIOA,2,0)` and the current
manifest names A3-low/A4-wiper/A5-high. A3 is CN4.4/PA2 through fitted SB6
on MB1940 C02. Its R159=470kohm/R158=560kohm analog-conditioning branch
loads a3.3V HIGH by approximately3.2uA. This report records the knob move,
not a selected/installed HOLD relocation or a bench test.

## 2026-11-09  Reserve A3 for HOLD and confirm A0 A1 A2 exposure roles

**Why:** the user explicitly selects A3/CN4.4/PA2 for HOLD and confirms the
adjacent exposure contacts as A0 LOW, A1 wiper and A2 HIGH. Grouping the
control wiring on CN4 simplifies assembly. Stock C02 routing provides PF5
for A0 LOW, buffered PA9/ADC1 channel10 for the A1 wiper and PF6 for A2 HIGH;
A1's digital companion PC10 stays input/no-pull. PA2 is a main-VDD GPIO
through fitted SB6, so no PCB or voltage-bank conversion is needed.

**Rejected:** retaining D9/PD7 as the canonical HOLD endpoint; running the
old A3–A5 diagnostic, which deliberately drives PA2 LOW; or keeping the
earlier gain-on-A1 proposal when exposure now occupies A1. No gain replacement
is selected in this pin migration. The conditioned PA8/PA10/PA12 companions
remain analog/Hi-Z and are not the GPIO outputs to drive. A3's existing
470kohm/560kohm divider adds about3.2uA load at3.3V; it does not prevent
driving Q2, but it belongs in any future HOLD-current accounting.

**Evidence:** direct user selection and explicit A0 LOW/A1 wiper/A2 HIGH
confirmation; UM3417 Rev4 Table17, MB1940 C02 sheet10/SB6/U8B and DS14791
PA2 main-VDD supply note2. [Current interface](../hardware-firmware-interface.md)
and [canonical SVG](../power/lipo-latch-wiring.svg) use the new assignments.
The power topology is unchanged: Q3 before Q1; R0 in the battery branch;
D_USB joins after R0. New firmware changes are offline while the user has
the board disconnected for assembly. Package08 remains the last installed
PD7 image; new A3 takeover, recovery, ADC endpoints and latch cutoff require
hardware tests after reconnection. No instrument operation or installation
accompanied this documentation update.

## 2026-11-10  Put the ASA analog-gain knob on A4 A5 and ground

**Why:** the user installed an additional potentiometer for ASA control,
with its track between A4 and GND and its wiper on A5. It will set sensor
analog gain. This assigns the remaining nearby Arduino analog-header
contacts while preserving exposure on A0 LOW/A1 wiper/A2 HIGH and power
HOLD on A3. A4/CN4.5 uses PC12 for future switched excitation; A5/CN4.6
feeds the conditioned PG15/ADC1 channel7 input, with PH2 input/no-pull.

**Rejected:** leaving gain wiring unassigned or retaining gain on A1;
sharing exposure's A2 supply after the user's separate A4 connection;
driving A5/PH2 as in the historical exposure diagnostic; mapping ASA to
digital gain; or claiming the added wiring already changes sensor settings.
Keep the accepted 1×–8× analog range and unity digital gain. Exact ASA scale,
endpoint calibration, curve and settling remain implementation work.
Normal capture still uses fixed settings, and the current RAM diagnostic
tests only exposure. The older A3–A5 helper also lowers A3 HOLD and must
not be used with this wiring.

**Evidence:** direct November10 user hardware report; saved MB1940 C02
schematic sheet10 (A4 PC12/SB5, A5 PH2/SB3 and divider/U9B to PG15), default
SB4/SB2 open; historical [A5 endpoint manifest](../../firmware/control-smoke/evidence/2026-11-08-diagnosis/builds/v11-default-secure/manifest.json)
names ADC1_INP7/PG15. The current SD prototype retains 3.3V VDDIO4 for
PC12/PH2. PF3, A4's buffered ADC companion, stays analog/Hi-Z rather than
driving the header. Future firmware should drive PC12 LOW initially, HIGH
for settling/sampling, then LOW; never feed header-level3.3V directly into
an unconditioned ADC pin. [Current interface](../hardware-firmware-interface.md)
records both knobs. No firmware, instrument or hardware-test operation
accompanied this documentation update.

## 2026-11-10  Preserve revision-matched Nucleo source documents in Git

**Why:** the user asked to include the Nucleo schematic and relevant supporting
references in the pushed repository. The complete C02 schematic, BOM and
revision C manufacturing sources underpin connector, power-tree and component
location findings, but their originals were only in ignored temporary storage.
Archive those exact source bytes alongside UM3417 Rev 4, with source URLs and
SHA-256 records, so a fresh checkout can reproduce the reference review. The
external DC1863A manual accompanies the already tracked LTC3621 datasheet.

**Rejected:** leaving essential source documents only under `tmp/` or behind
external links; silently replacing the evidence-matched C02 source with a
newer board variant; treating generic manufacturing population as the fitted
C02 BOM; or describing the original schematic as our modified as-built board.

**Evidence:** [reference bundle and manifest](../../datasheets/boards/nucleo-n657x0-q/README.md);
[October 18 source hashes](nucleo-assembly/locations.json). The archived full
schematic and manufacturing ZIP match those historical hashes; all copied
vendor files have provenance records and verified content/archive integrity.
No firmware, hardware or instrument operation accompanies this publication.

## 2026-11-11  Keep the ST promodule as the camera for the custom PCB

**Why:** during the PCB readiness review the user noted "I think we have to
use the promodule". The custom PCB is therefore planned around the complete
CAM-6G3-073CLR module rather than a bare VD56G3 with separately sourced
optics. This fixes the module's 4.68 mm height, its 30-pin flex connector and
the need for the host board to supply all three sensor rails and the clock.

**Rejected:** planning this board spin around a bare sensor and custom lens to
recover thickness or power. The earlier VD5943/custom-optics direction stays a
future direction and is not reopened here. The user's wording is a working
constraint ("I think"), not a statement that no alternative can ever exist.

**Evidence:** direct user note, November 11, in the PCB readiness review;
[punch-list items PL-09 and PL-12](../review/2026-11-10-pcb-readiness-punch-list.md).
That the module carries no regulators is the repository's second-hand record
of ST's module documents, which are still not stored locally. No hardware,
firmware or CAD change.

## 2026-11-11  The RTC for the custom PCB is the RV-3032

**Why:** the user named the RV3032 as the source of temperature for a possible
exposure limit, and confirmed on request that the RV-3032 is the intended RTC.
The recovered design carries an RV-3028-C8, which that choice replaces for the
custom PCB.

**Rejected:** carrying the RV-3028-C8 forward by default from the recovered
schematic. Not decided: the backup supply arrangement, pins, or whether the
accelerometer is on this board spin.

**Evidence:** direct user replies, November 11, in the PCB readiness review;
[punch-list item PL-19](../review/2026-11-10-pcb-readiness-punch-list.md).
No RV-3032 datasheet is stored yet, so its backup current, temperature
accuracy and footprint are unverified here. No hardware, firmware or CAD
change.

## 2026-11-11  Include an orientation sensor, sized for four-way sensing, and cut it first

**Why:** the user decided to add the accelerometer to the custom PCB but to be
ready to cut it if other constraints require. The user noted that camera
orientation is only needed to within 90 degrees in the plane of the sensor,
which leaves many options beyond a three-axis accelerometer.

**Rejected:** leaving orientation off this spin by default; treating a full
accelerometer as a hard requirement. Not decided: the sensing part. The
recovered design's LIS2DW12 with its own load switch and I2C bus is one
candidate, not a selection.

**Evidence:** direct user note, November 11, in the PCB readiness review;
[punch-list item PL-19](../review/2026-11-10-pcb-readiness-punch-list.md);
earlier finding ACC-001 on the accelerometer's start-up time. No hardware,
firmware or CAD change.

## 2026-11-13  Check both sides of SB6 when MCU HOLD and Arduino A3 disagree

**Why:** the user reports no external A3 HIGH despite continuity from A3 to
Q2's gate. Live rechecking found the complete boot/HOLD prefix unchanged and
PA2 output/pad HIGH in verified UART recovery. ST's schematic routes PA2
directly to CN3.34 but through SB6 to CN4.4/A3. Header-to-gate continuity does
not test that MCU-to-header connection. The official C02 BOM confirms SB6 is
factory fitted; its present physical condition remains unverified.

**Rejected:** concluding that firmware changed from the external trace alone;
calling an open SB6 proven; using PA12, the buffered ADC companion, as the
HOLD GPIO; or treating software pad readback as an external voltage measurement.
The requested direct-PA2 and A3 voltage readings remain pending.

**Evidence:** [November13 live prefix, recovery and GPIO comparison](../../firmware/control-smoke/evidence/2026-11-13-hold-recheck/README.md),
including official schematic/BOM/manual references. No firmware or board
wiring change; target left in recovery with HIGH HOLD for the user's meter.

## 2026-11-25  Custom-board dials: Alps RK10J11E0034, mounted face-down behind windows

**Why:** the user likes the present 16 mm hobby thumbwheels, but they have no datasheet. Asked for a similar part at DigiKey, a search by maker and by DigiKey category found one family still in production with a flat, edge-turned wheel: the Alps RK10J. The user chose RK10J11E0034 for both dials: single track, 10 kΩ linear (Alps taper 1B), 14 mm wheel, rated for DC use. The user then described the arrangement. The board's bare face is the user side. Both dials sit on the parts side with the wheel face against the board and are read through window holes sized to the labels. Each wheel stands about 2 mm above the top edge. The control group is on the top edge toward the right as seen from the user side, in the order ASA dial, shutter button, exposure dial, about 1 inch from the right edge. The button also stands about 2 mm proud, and a hole below it shows one reverse-mount RGB LED. The user will fold the legs by hand so the part mounts this way inside the 5 mm profile, and asked for a footprint with five lands for the terminals and two for the anchor lugs.
**Rejected:** keeping the hobby wheel; Panasonic EVU 16 mm wheels (obsolete at DigiKey); Bourns 3352 and TT 91 (9 mm trimmer wheels); Piher PT-10 and PT-15 with press-on wheels (a trimmer body under the wheel); the dual-track RK10J12 parts (audio taper, and Alps lists DC use as not applicable); a four-position switch for ASA, which the open-questions sweep had suggested. Not decided here: window diameter, dial spacing, how the anchor lugs are held, the button part and the LED part.
**Constraints read from Alps's drawing and model, nothing measured:** with 2 mm of wheel above the edge the knob centre is 5 mm below it, so a closed round window can be at most about 8 mm across, while the wheel's flat face would take a label of about 13 mm. Mounted face-down, the board is 1.9 mm from where the terminals leave the body and the terminals have 1.9 mm of free length, so they only just reach. The lugs are 1.8 mm long and would have to travel about 2.7 mm around the wheel's overhang, so they cannot reach the board. Board plus part is 3.4 mm thick.
**Evidence:** direct user replies, November 25, in the open-questions review; [Alps catalog and 3D model](../../datasheets/controls/Alps_RK10J_series_catalog.pdf) with their source records; Alps's product page read that day, supply status Standard; [preview drawing](../custom-pcb/control-cluster-preview.svg) from `tools/build_control_cluster_preview.py`, not yet confirmed by the user. DigiKey's listing could not be opened from the review environment and search snippets disagreed on stock (none, or about 1,900). No part in hand.

## 2026-11-25  Control group confirmed: centred in the right half, with a small hole showing the selected label

**Why:** shown a preview of the user side, the user confirmed the arrangement with two changes. The group moves right so that it is centred in the right half of the top edge. The windows are not label-sized: each is a small hole, about where the preview had its index arrows below the dial centre, only large enough to show the one selected label. The labels sit as close to the outer edge of the wheel as possible, so they can be large and well spaced. This replaces the label-sized windows of the earlier entry of this date, so the 8 mm limit on a closed window no longer matters.
**Rejected:** windows the size of the whole label; a group placed one inch from the right edge, which was the reviewer's reading of the first description. Not decided here: the hole diameter and radius (drawn as 2.8 mm at 5.2 mm from the knob centre, kept clear of the centre terminal's land), dial spacing (drawn as 24 mm), how the anchor lugs are held, the button part and the LED part.
**Evidence:** direct user reply, November 25; [preview drawing](../custom-pcb/control-cluster-preview.svg) regenerated by `tools/build_control_cluster_preview.py`. No part in hand.

## 2026-11-25  Control group geometry locked

**Why:** shown the regenerated preview, the user answered "yes this is perfect! lock it in." The drawn geometry is therefore the placement baseline, seen from the user side with the origin at the board's top-left corner: the group is centred at x = 64.2 mm, three quarters of the way along the top edge; the ASA dial's knob centre is at (52.2, 5.0) and the exposure dial's at (76.2, 5.0), 24 mm apart, so each 14 mm wheel stands 2 mm above the top edge; a 2.8 mm hole 5.2 mm below each knob centre shows the selected label; the shutter button is centred between the dials and also stands about 2 mm proud; the LED hole is below the button.
**Rejected:** nothing new. Still provisional, because they follow parts not yet chosen: the button's width and body, the LED hole's diameter and depth below the edge. Still open: how the dials' anchor lugs are held, and the label artwork for a 14 mm wheel with 270 degrees of travel.
**Evidence:** direct user reply, November 25; [preview](../custom-pcb/control-cluster-preview.svg) and [the recorded positions](../custom-pcb/control-cluster.json), both written by `tools/build_control_cluster_preview.py`.

## 2026-11-25  Dial mounting tabs fold outward and solder to their own pads

**Why:** told that the mounting tabs cannot reach the board when the dial is mounted face-down, the user marked the tabs on Alps's drawing and decided to fold them outward until they lie flat with the back of the pot, and asked for a rectangular pad for each to solder down to. The footprint now has two `MP` pads per dial. With the knob face on the board the back of the pot is 1.8 mm above it, and a folded tab ends about 6.7 mm from the knob centre, level with the knob's rim. Each pad therefore sits just outside the rim, 7.4 to 8.9 mm from the centre, and the tab needs a short wire or riser down to it; solder alone will not span 1.8 mm.
**Rejected:** pads under the tabs themselves, where the turning knob lies between tab and board; a single strap across both tabs, which the reviewer had suggested, in favour of the user's two pads. Consequences for the locked layout: 6.2 mm remains between the two dials' inner tab pads for the shutter switch body, and the exposure dial's outer pad ends about 0.4 mm from the board edge.
**Evidence:** direct user reply with a marked copy of Alps Drawing No. 1, November 25; [footprint](../../hardware/beta/GXB.pretty/ALPS_RK10J11E0034_FaceDown.kicad_mod) and [its notes](../../hardware/beta/README.md), written by `tools/build_dial_footprint.py`; tab and rim positions from Alps's 3D model. A draft: no part in hand.

## 2026-11-25  Dial footprint corrected after a second reading of Alps's model

**Why:** two independent checkers re-measured Alps's 3D model against the new footprint. They confirmed the pad positions, the mirroring and the clearances to the knob, and corrected four things. A folded tab is part of the back plate, so its underside is 1.5 mm above the board, not 1.8 mm, and its tip reaches about 6.97 mm from the knob centre, not 6.7 mm. The exposure dial's outer tab pad came within 0.12 mm of the board's rounded corner, so the tab pads now end at 8.6 mm. The terminal pads now start at 7.7 mm, outside the terminal strip's edge, because a folded terminal cannot sit inboard of it. And Alps's drawings disagree about which terminal is the wiper: the terminal figure for this part reads 1, dummy, 2, dummy, 3, while the leaders on its hole drawing and the reflow twin's land drawing point to 1, 2, dummy, dummy, 3.
**Rejected:** renaming the pads on the drawings alone. The pads keep the names from the part's own terminal figure, and the schematic is to tie both dummy pads to the wiper until a part has been metered.
**Still untested, no part in hand:** whether the terminals survive having the factory bend reversed next to the eyelet; whether they reach the pads once a label lifts the knob off the board; knob drag on the board.
**Evidence:** the two checkers' reports, November 25, both from measurements of `RK10J1_E.STEP` and Drawing No. 1; [footprint notes](../../hardware/beta/README.md). KiCad itself was not run on the file.

## 2026-11-26  Placement inputs for the beta board, and a first draft

**Why:** asked where the lens and card slot go, the user gave the placement brief, all as seen from the back. The lens is vertically centred, about a third of the board's width from the left edge, which leaves the right side under the control group as the handhold. The module sits in a cut-out so that its back is flush with the back of the board; the user plans to pot it in place and invited a neater mounting. The module's flex needs clearance to rise from the cut-out to its connector on the parts side. The SD slot is vertically centred on the left edge. The shutter switch should have long travel and a strong click, as far as an SPDT part that fits allows. A strip a few millimetres wide along the right edge is kept clear so the housing's front edge can be radiused like an old Nikon body. A keep-out centred on the bottom edge leaves room for a tripod socket. The layout should look composed, with symmetry, repeated patterns and alignment where they can be found, because the parts may be seen through a clear cast case.
**Proposed in the draft, not decided:** the SD slot, lens and cell on the horizontal centre line; the MCU, lens and regulator block on the lens's vertical axis; the cell landscape under the control group with its unfolded protection board at the lead end; four FETs in a row under the LED; charge pads and the ST-LINK connector along the bottom.
**Conflicts and unknowns the draft exposes:** the locked exposure dial reaches 2.4 mm from the right edge and its outer tab pad 0.8 mm, inside any keep-out of a few millimetres; a standard 1/4 inch tripod thread is 6.35 mm across, wider than the 5 mm camera, so the socket is a local bulge or a smaller thread; the module's flex has only about 3 mm of free length in which to climb about 2.2 mm from a head sunk flush with the back, and the direction it leaves the head fixes whether the frame is upright or on its side, so both need a module in hand.
**Evidence:** direct user reply, November 26; [draft](../custom-pcb/beta-placement-draft.svg) from `tools/build_beta_placement_preview.py`; module dimensions from the stored ST data brief. Nothing measured.

## 2026-11-26  Part searches for the beta: card socket, LED, debug connector, shutter switch

**Why:** four searches, each with a second checker, looked for the remaining user-facing parts. These are proposals; the user has not chosen.
- **Card socket:** Molex 503398-1892 (DigiKey WM11190CT-ND), push-push, 1.28 mm high, 13.1 x 14.05 mm, 10,000 cycles, detect switch to ground. From its drawing, which the checker opened: the card stands 2.8 mm past the socket front when locked, needs a 0.9 mm press to release and stands 6.2 mm out when ejected; the card's centre line is 0.83 mm off the body's centre. Alternate: Molex 104031-0811, push-pull, 1.42 mm, card 4.0 mm proud.
- **LED:** SunLED XZMDKCBDDG45S-9, a reverse-mount ("bottom entry") RGB, 3.2 x 2.8 mm, 1.9 mm high, six-figure DigiKey stock in snippets. Common anode rests on one listing snippet; pinout and hole diameter are unread. Alternate: Würth 156125M173000, 0.8 mm high.
- **Debug:** the STDC14 land pattern for a Samtec FTSH-107-01-L-DV-K header, which is 5.97 mm tall and so is soldered on development boards only, with BOOT0 and BOOT1 pads beside it; probe STLINK-V3MINIE, which ST states supports 1.65 to 3.6 V targets. No holes, nothing on the back. Alternate: Tag-Connect TC2070 pads, which need three 1 mm holes through the visible back and a cable DigiKey does not sell.
- **Shutter switch:** nothing found is SPDT, clicks, and fits the 6.2 mm between the dials' inner tab pads. The best is the Omron D2MQ-4L-105-1-L (DigiKey SW1396-ND): a true changeover snap-action microswitch with gold contacts for the microamp load, 8.2 x 6.5 mm and 2.7 mm thick laid flat, lever actuator, about 2 mm of pretravel, light force (about 40 gf on the silver-contact sibling). It needs about 8.5 mm along the edge.
**Rejected:** detector switches sold as "SPDT", which are centre-off with no normally-closed contact; right-angle click tactiles, all single-throw; the Panasonic ASQ sliding-contact switch (no click, too thick); the C&K K5V (far too large); reverse-mount status assumed for the Kingbright AAA3528L part.
**Evidence:** the searchers' and checkers' reports of November 26. The Molex, Hirose and GCT socket drawings were opened from public mirrors; everything else is distributor snippets. Stock figures are undated.

## 2026-11-26  Placement draft accepted as the direction; keep-outs and debug pads settled

**Why:** the user liked the first placement draft and answered its open points. The right-edge keep-out shrinks to accommodate the locked exposure dial: it now stops at the dial's rim, 2.4 mm from the edge, and the dial's flat outer tab pad is the one thing inside it. The tripod socket becomes part of the housing, so the board keeps nothing clear for it. The camera module's cut-out, flex path and flex direction stay pending until the user has a module in hand. The debug connection is header pads only: the STDC14 land pattern left bare, reached with a pogo fixture the user will make, with BOOT0 and BOOT1 pads beside it. The user will look at the proposed Omron D2MQ shutter switch and answer later.
**Rejected:** Tag-Connect, because its three holes would show on the back; a tripod keep-out on the board; moving the control group for the keep-out's sake.
**Still proposed, not decided:** the card socket (Molex 503398-1892), the LED (SunLED XZMDKCBDDG45S-9), and every block position outside the control group.
**Evidence:** direct user reply, November 26; [second draft](../custom-pcb/beta-placement-draft.svg) from `tools/build_beta_placement_preview.py`.

## 2026-11-26  Beta pin table drafted; three prototype pins move

**Why:** the pin table is the last input schematic capture needs. A researcher assigned every signal from ST's pin tables, the boot ROM manual and the prototype firmware, keeping the prototype's pin wherever it sits on a 1.8 V bank, and a second reader checked all rows. Three signals leave their prototype pins: the camera strobe goes from PA0 to PA5, because PA0 is a boot ROM UART pin that may be driven after any failed flash boot; XSHUTDOWN goes from PO5 to PF1, so the VDDIO2 bank stays unused as decided; the red LED goes from PG10, the ROM's boot-failed output, to PA7. The checker also found that 100 kilohm gate pull-downs are too weak against the datasheet's 5 microamp pin leakage: HOLD and the LED FETs get 10 to 22 kilohm and the 3.3 V enable 47 kilohm or less.
**Rejected:** keeping PA0, PO5 and PG10 for firmware's sake; a shared bus for the camera and the RTC, in favour of a second bus so that only the sensor is on the camera bus during start-up.
**Learned:** every reset returns HOLD to a floating input, so on the cell a reset drops power unless something else holds the latch; a force-on pad beside the debug pads is needed for programming.
**Evidence:** [pin table](../custom-pcb/beta-pin-table.md); the researcher's and checker's reports of November 26, citing DS14791 Rev 10 Tables 17 to 20 and UM3234 Tables 27 to 34. Nothing run on hardware; the user has not reviewed the table.

## 2026-11-26  Shutter switch: Omron D2MQ lever microswitch, terminals folded flat

**Why:** the user looked at the proposed Omron D2MQ-4L-105-1 and chose it: a true changeover snap-action switch with gold contacts, which the capacitor start circuit needs, with about 2 mm of lever travel. It lies flat on the parts side, 2.7 mm thick, lever toward the top edge, and the user will fold its three terminals flat onto rectangular pads so nothing passes through the board. Its 8.2 mm body does not fit the 6.8 mm between the dials' inner tab pads at the locked 24 mm spacing.
**Proposed, awaiting the user's answer:** move the ASA dial 2 mm left and the switch and LED hole 1 mm left, which leaves 0.3 mm each side of the body and keeps the exposure dial and the right-edge keep-out as they are; the LED hole moves down to about 12 mm below the edge to clear the terminal pads, so the FET row moves too. The alternative is to keep the 24 mm spacing and drop each dial's inner tab pad.
**Not yet known:** the terminal positions and which hand (-L or -R) to order; Omron's datasheet is not stored and its site cannot be reached from the review environment. Figures used are from distributor listings: body 8.2 x 6.5 x 2.7 mm, lever 6.3 mm, operating position 7.1 mm and free position 8.7 mm above the base, terminal spacings 2.5 and 4 mm, operating force about 0.39 N on the silver-contact sibling.
**Evidence:** direct user reply, November 26; [fit drawing](../custom-pcb/shutter-switch-fit.svg) from `tools/build_shutter_fit_preview.py`.

## 2026-11-26  Shutter switch: Omron's datasheet stored; hinge lever with straight terminals

**Why:** the user supplied Omron's D2MQ datasheet and named the hinge-lever model with straight terminals, D2MQ-4L-1, because the terminals come straight out of the case bottom and are easy to bend. The straight version replaces the question of -L or -R hands in the entry above.
**Corrects the entry above:** the operating position (7.1 ±0.5 mm) and free position (8.7 mm max) are measured from the mounting-hole centre line, which is 1.6 mm above the case bottom, not from the case bottom. The three terminals are at 2.5 mm pitch, centred, 0.8 x 0.6 mm and 3.4 mm long. With the lever resting 2.0 mm above the board edge the case bottom is 8.3 mm below the edge and the lever snaps about 0.4 mm above the edge; the proposed pads run to 11.0 mm and the LED hole centre moves to 12.6 mm below the edge.
**Open, raised with the user:** D2MQ-4L-1 has silver contacts with a minimum load of 5 VDC 50 mA; D2MQ-4L-105-1 is the same switch with gold contacts and a minimum of 5 VDC 5 mA. The start circuit switches far less than either, so the gold one is the nearer fit. The proposed 26 mm dial spacing is still awaiting the user's answer. A straight terminal leaves the case about 1 mm above the board when the switch lies flat, so each needs a small joggle down to its pad. The terminal order (datasheet: COM, NO, NC) is to be confirmed with a meter before the footprint is drawn.
**Evidence:** `datasheets/controls/Omron_D2MQ_datasheet.pdf` (user upload, November 26); [fit drawing](../custom-pcb/shutter-switch-fit.svg) and [full-board drawing with the proposed spacing](../custom-pcb/beta-placement-proposed-spacing.svg), both generated. No part in hand.

## 2026-11-26  Control group re-locked: dials 26 mm apart, gold-contact D2MQ between them

**Why:** the user confirmed the spacing the switch needs and the contact material ("26mm spacing and gold contacts. lock it in."). The part is Omron D2MQ-4L-105-1: hinge lever, straight terminals, gold contacts, minimum load 5 VDC 5 mA. In the back view the ASA dial centre is now at x = 50.2 mm, the switch at 63.2 and the exposure dial unchanged at 76.2, all 5.0 mm below the top edge for the dials. The switch is midway between the dials, so the group is still symmetric; it sits 1 mm left of the centre of the right half of the top edge. The switch case bottom is 8.3 mm below the edge, its pads end at 11.0 mm, and the LED hole centre is at 12.6 mm with two FETs each side.
**Rejected:** keeping the 24 mm spacing and dropping each dial's inner tab pad, which would leave each dial held by one tab and its terminals. The silver-contact D2MQ-4L-1 first named: its minimum load is 5 VDC 50 mA, far above what the start circuit switches.
**Removed:** `docs/custom-pcb/beta-placement-proposed-spacing.svg`, linked from the entry above. It showed the proposal; the placement draft now carries the same positions, and `tools/build_beta_placement_preview.py` no longer writes a second drawing.
**Evidence:** direct user reply, November 26; [control-cluster.json](../custom-pcb/control-cluster.json) and its preview, the [fit drawing](../custom-pcb/shutter-switch-fit.svg) and the [placement draft](../custom-pcb/beta-placement-draft.svg), regenerated. No part in hand; DigiKey stock of the straight-terminal gold part has not been checked on a live page.

## 2026-11-26  Dial wiring: outside terminals are the track ends, middle terminal is the wiper, dummies unconnected

**Why:** the user settled it: "two outside pins as top and bottom and middle pin as tap is flippable." The wiring is mirror-symmetric, so the face-down footprint works whichever way the terminal numbering runs; only the direction of rotation changes, and firmware sets that. Each dummy terminal keeps its own pad with no net.
**Rejected:** the earlier rule in the footprint notes, tying both dummy pads to the wiper until a part is metered. It assumed the dummies connect to nothing inside the part, which is not known. The user's first idea of the same day, shorting each outside pair of terminals and tapping the middle, which they withdrew: the opened part they photographed was not this one. That photo shows a two-gang element board (one shared end, two collectors, two far ends), the arrangement already recorded on November 7 for the uxcell duplex wheel; on such a part the shorted pairs would tie a live wiper to a track end.
**Still to check:** Alps's hole drawing hints at 1, 2, dummy, dummy, 3 instead of 1, dummy, 2, dummy, 3. Meter the first RK10J11E0034 before boards are ordered; the pads are separate, so a solder bridge to the neighbouring pad corrects it.
**Evidence:** direct user replies and photo, November 26; [footprint notes](../../hardware/beta/README.md). No Alps part has been metered or opened.

## 2026-11-26  Shutter switch footprint drafted and checked; dial wiper position is less certain than the terminal figure suggests

**Why (switch):** `tools/build_shutter_footprint.py` now holds the one definition of the D2MQ's geometry and lands, and the fit and placement drawings read it. A second reader re-measured Omron's drawings and agreed with every dimension, the contact order (pad 1 COM at the lever pivot, 2 NO, 3 NC, from the contact-form figure only) and the mirroring. Pads were widened from 1.4 to 1.6 mm after the check, to cover the terminals' 1.3 mm barbs by Omron's general tolerance.
**Learned (switch):** the free position is a maximum, so "2 mm proud" is the most the lever can stand. At the confirmed position the switch snaps 0.4 ±0.5 mm above the board edge and needs 0.3 mm more travel, so a worst-case part is pressed 0.4 mm below the edge. Moving the switch 0.5 mm toward the edge would avoid that. Deferred to the user: it changes the position confirmed today.
**Learned (dial):** Alps's dual-unit RK10J12 parts use the same outline drawing and a byte-identical 3D model, and their five terminals read shared end, wiper, wiper, far end, far end. The reflow single-unit twin RK10J11R0A0L is labelled 1, 2, dummy, dummy, 3, and the dummy leaders on the RK10J11E0034 hole drawing end on the third and fourth holes. Against that stand the part's own terminal figure and the digits over the holes: 1, dummy, 2, dummy, 3. The documents cannot settle which of the second or middle terminal is the wiper. The two outside terminals are the track ends in every figure. The wiring the user chose today is kept; the meter check before ordering is what decides, and the footprint notes give the procedure.
**Rejected:** tying the second and middle pads together now as insurance. It would work for a single wiper on either, but it presumes the unused one is isolated, and the user's rule is simpler to correct with a solder bridge once a part is metered.
**Evidence:** reports of the footprint builder, its checker and the Alps document reader, November 26 (stored catalogue pages 2 and 3; Alps product pages for RK10J11E0034, RK10J11R0A0L, RK10J12E0A0A and RK10J12R0A0B); three independent traces of the user's photo agreed on the two-gang layout of that other part. No Alps or Omron part has been metered; the footprint has not been loaded in KiCad.

## 2026-11-26  Shutter switch moved 0.5 mm toward the board edge

**Why:** the user chose it ("0.5 up please") after the footprint check showed that, 8.3 mm below the edge, a worst-case switch only finished its stroke 0.4 mm below the board edge. The case bottom is now 7.8 mm below the edge. The lever rests at most 2.5 mm above the edge, snaps 0.9 ±0.5 mm above it and, with Omron's 0.3 mm minimum overtravel, always finishes at least 0.1 mm above it. The pads run 7.9 to 10.5 mm below the edge and the LED hole centre is 12.1 mm below it.
**Constraint this adds:** the lever's fixed pivot hub now stands 0.4 mm beyond the board edge, and the lever rests up to 0.5 mm higher than the dial rims; the housing has to allow for both.
**Corrected in the drawings:** the four FETs beside the LED are now drawn standing on end at their real 2.4 x 2.9 mm outline, 0.5 mm below the LED centre. Drawn lying down at 2.9 x 1.6 mm they overlapped the corners of the dial bodies by 0.5 mm, in this and the earlier drawings. The fit script now checks the row against the switch pads and the dial bodies.
**Evidence:** direct user reply, November 26; `tools/build_shutter_footprint.py` and its checks; regenerated [fit drawing](../custom-pcb/shutter-switch-fit.svg), [control-cluster.json](../custom-pcb/control-cluster.json) and [placement draft](../custom-pcb/beta-placement-draft.svg). No part in hand.

## 2026-11-27  Dial and switch pin orders: build on the best guess, rework if wrong

**Why:** the user has neither part in hand and will not hold the board for meter checks ("go with best guess and we can always rework if issues"). The board is drawn with the dial wiper on the middle terminal and the switch as pad 1 COM (lever-pivot end), 2 NO, 3 NC.
**Basis for each guess:** dial: the part's own terminal figure and the digits over its hole drawing both give the middle terminal, and Alps drew a different figure for the reflow twin, which suggests the difference is deliberate; the stray dummy leader on the hole drawing looks like a leftover from the twin's drawing. That is the reviewer's reading, not a fact. Switch: two independent readings of Omron's contact-form figure agree.
**Rework if wrong:** dial: bridge the middle pad to the neighbouring dummy pad with solder (0.8 mm gap); the track ends are on the outside terminals in every Alps figure, so nothing else changes. Switch: a wrong order needs cuts and wires at the three pads, so keep the three nets as short, exposed surface traces near the pads.
**Deferred, not dropped:** the meter checks and the trial fold of a dial move from "before ordering" to the first parts to arrive.
**Evidence:** direct user reply, November 27; the entry of November 26 on the Alps documents.

## 2026-11-27  Four layers are enough for the beta board; the open risks do not depend on layer count

**Why:** the user asked whether the board can be four layers. Four researchers and two reviewers arguing opposite sides found no blocker. The board uses 55 signal balls of the MCU's 264 (the Nucleo uses 172): 30 are in the two outer rings and leave on the parts side, 25 are deeper (none past ring 5) and need one through via each; every ring-6 ball is power or ground. All three CSI pairs and the six boot-flash lines can stay on the parts side with no via. ST's hardware guide gives four layers as its minimum, and ST's Nucleo manufacturing data shows this package on four copper layers (signal, ground, split power, signal) with 0.203 mm drills in 0.406 mm lands and no via in any pad.
**What four layers costs against six:** the back face carries up to 25 short escape tracks and tented via dimples under the MCU instead of an unbroken pour; the core-supply loop inductance is about a third higher by closed-form estimate (about 0.4 to 0.5 nH against 0.3 nH; ST's own layout about 0.2 nH). The price gap seen in search results was about $15 to $30 for five boards, and six layers there include filled, capped vias, so cost is a weak reason either way.
**Risks that six layers would not remove:** the bare back forbids capacitors under the BGA, where the Nucleo keeps all 37 of the MCU's; and the internal SMPS has never been run in this project (the Nucleo ships on an external core regulator). Both apply at any layer count.
**Conditions if four layers are chosen (reviewers' list, not yet adopted):** JLCPCB stackup JLC04161H-3313 ordered by name, not the default 7628, which doubles the top-to-ground distance; L1 parts and fast signals, L2 unbroken ground, L3 supply islands, L4 ground with escapes; vias 0.45 mm land and 0.20 mm drill, dog-boned and tented, no track between two adjacent vias; BGA land 0.40 mm with 0.47 mm mask opening (DS14791 Table 138); L4 kept as ground under the VDDCORE and 1.8 V islands; one via per supply ball; ST's capacitor count placed against the package edge; SMPS rows H, J and K taken out on L1 to the coil and capacitors; a VDDCORE test pad and a footprint for an external core regulator; the MCU moved further than 2.6 mm from the board edge so capacitors fit on that side; a trial fan-out of rows A to E, columns 9 to 13 (the SD corner, 15 used balls) before placement is frozen.
**Rejected:** the November 10 recommendation of six layers with filled via-in-pad (already withdrawn on November 25 for the via-in-pad part); counting tie-off and reserved balls as signals, which two of the reports did (71 instead of 55).
**Evidence:** reports of November 27: escape count computed from `datasheets/_work/pin_review/mcu_document_pin_map.json` and `docs/custom-pcb/beta-pin-table.json`; Nucleo MB1940C manufacturing files under `datasheets/boards/nucleo-n657x0-q`; AN5967 Rev 5 pages 26 and 37 to 43; DS14791 Rev 10. Not verified: nothing was routed in CAD, simulated or measured; no JLCPCB page could be opened, so every fabricator rule, stackup figure and price is from search summaries or recollection.

## 2026-11-27  Six-layer layer assignment proposed; the fabricator decides the via treatment and the price

**Why:** with six layers chosen for the look of the back (see [decision notes](../decisions/NOTES.md)), the proposal in the [hardware notes](../../hardware/beta/README.md) puts ground on L2 and L4, supply islands on L3, the inner BGA escapes on L5, and nothing but a ground pour on the back. The core rail then sits on a plane pair about 0.11 mm apart, 0.7 mm below the parts.
**Learned:** only resin-filled, capped vias leave the back flat; covered vias leave a dimple each and mask plugging is not allowed close to pads. By search summaries JLCPCB includes filled, capped vias and ENIG on six layers, while PCBWay charges for both and its standard annular ring is larger than the planned 0.45 mm land on a 0.20 mm drill. PCBWay offers matte mask; JLCPCB is believed not to. A completely featureless back would need blind vias.
**Deferred:** the fabricator. The user prefers PCBWay and will go back to JLCPCB if justified; the live quotes for filled, capped vias decide it. A first [parts list](../custom-pcb/beta-parts-list.md) now exists.
**Evidence:** two researchers' reports of November 27. Neither could open a fabricator page; stackup figures come from a May 2025 third-party copy of JLCPCB's data and from search summaries of PCBWay's pages. Impedance widths are from a field solve written for the purpose, not from either fabricator's calculator.

## 2026-11-27  LED, clocks, RTC, orientation sensor and connectors picked and checked once

**Why:** the same study and single check covered the remaining lines of the [parts list](../custom-pcb/beta-parts-list.md). Kept: SunLED XZMDKCBDDG45S-9 (datasheet now read: common anode on pin 2, lens-down over a 3.2 mm hole) with 1.0 k for red and 510 ohm for green and blue; ECS-2520MVLC-120-CN-TR, the oscillator on ST's adapter; LIS2DW12TR at address 0x19; the Hirose BM28 receptacle, confirmed as the module's mate; Molex 503398-1892; STDC14 pads numbered from UM2448 Table 6. The 48 MHz crystal stays unfitted: only the USB code turns it on.
**Learned:** the RV-3032-C7 cannot run from the cell with a 1.8 V bus (input high is 0.8 x VDD), and the backup pin leaves it in backup with I2C off. Proposed: an always-on TPS7A0218PDBVR feeding only the RTC, about 1.6 mAh a year. That changes the agreed power tree and awaits the user.
**Rejected:** capacitor-only backup (hours, not weeks); Molex 104031-0811 as first choice (push-pull, needs an exposed card end); lengthened receptacle pads and fluxed touch-up, against Hirose's instructions.
**Corrected by the checker:** order RV-3032 -TA-QC or -TA-QA, whichever is in stock; EVI through 10 k and a 10 k INT pull-up; receptacle power pads are 0.53 x 0.33 mm; wait 20 ms or more before releasing XSHUTDOWN; the SD socket's footprint and detect polarity cannot be verified until Molex's drawing is read.
**Evidence:** the pickers' and checkers' reports of November 27. RTC figures come from third-party mirror copies, stored in `datasheets/sensors_timing` and labelled as such. Nothing was measured; stock figures are undated search snippets.

## 2026-11-27  Camera flex may leave the module upward or downward

**Why:** the user reported that the module's flex can exit either up or down on the board ("the ffc on the sensor can exit either up or down"). The placement drafts so far draw it leaving sideways toward a connector beside the lens, which was a placeholder pending a module in hand. The next placement draft is to run the flex vertically and choose the direction that gives the shortest camera pairs to the MCU and leaves room for the MCU's capacitors, which now sit around the package edge. The two directions differ by a half turn of the module, so the image comes out upside down in one of them; that is a readout or software flip, to be confirmed against the sensor's settings.
**Not yet known:** which direction the user prefers, if either; the module's exact flex length and connector position, which the stored module drawing gives and a module in hand will confirm.
**Evidence:** direct user remark, November 27. The half-turn and flip statement is the reviewer's inference, not checked against the VD56G3 register list.

## 2026-11-27  RTC supply: what the RV-3032's backup pin can and cannot do here

**Why:** the user questioned the always-on 1.8 V regulator proposed for the RTC and suggested, in turn, the cell directly, a CR2032, 3.3 V pins with internal pull-ups, and finally the RTC's supply pin on the switched 3.3 V rail with the LiPo on its backup pin. A study with an independent reviewer examined the backup pin with a coin cell; its findings apply equally to the LiPo on that pin.
**Learned:** the RTC's inputs need 0.8 of its supply and tolerate its supply plus 0.3 V, so on any 3 to 4.2 V source its bus cannot be a 1.8 V bus. The MCU has only "3.3 V-tolerant" pins: absolute maximum 3.6 V, so no pin may be pulled to the cell. Direct switchover mode fails whenever the backup source is above the supply pin: the part stays in backup with I2C off. Level switchover mode (EEPROM C0h, BSM = 10) runs from the supply pin whenever it is above about 2.0 V (2.4 V worst case), whatever the backup voltage, so supply from `3V3_SW` and backup from the LiPo works on paper. It does not work with a 1.8 V supply, which is below the threshold. The part ships with switchover disabled: until firmware writes C0h = 60h once, the time is lost at every power-off. The backup pin wants a 100 to 1000 ohm series resistor and a capacitor, not the 10 kilohm to ground now on the parts list; the optional clock-output link to PC14 must never be fitted at 3.3 V.
**MCU side:** bank VDDIO4 (balls E8 and F8, beside the SD bank's) is wholly unused and offers I2C1 on PH9 and PC1 or I2C4 on PC10 and PC11. Running it from `3V3_SW` needs no fuse; its range bit stays 0 and firmware sets its supply-valid bit after a delay. It carries the same open question to ST as the SD bank: Table 24's "Min(VDD, VDDIOx) + 0.3". The orientation sensor would stay on I2C4 at 1.8 V.
**Also learned about the plan on record:** the TPS7A02's output rises at about 5 V/ms, below the RTC's stated 10 to 55 V/ms power-on window. A paper risk, at pack connection only.
**Rejected:** a CR2032 anywhere (3.2 mm, over the height limit); a coin cell on the RTC's supply pin with pull-ups to either source; the backup pin with a 1.8 V supply.
**Deferred:** the user's choice between the regulator and the LiPo-on-backup arrangement.
**Evidence:** reports of November 27 reading the stored third-party copies of the RV-3032-C7 application manual Rev 1.3 (pp. 45, 58 to 61, 127 to 131, 137 to 141), DS14791 Rev 10 Tables 18, 19, 21 and 24, RM0486 Rev 4 and ES0620 Rev 5. Nothing was built or measured.

## 2026-11-27  Proposed parts confirmed; 22 uF on the SMPS output; a one-board DigiKey kit file

**Why:** the user confirmed the four parts still marked proposed: RGB LED SunLED XZMDKCBDDG45S-9, camera connector Hirose BM28B0.6-30DS/2-0.35V(51), card socket Molex 503398-1892 and orientation sensor LIS2DW12TR. The user accepted Murata GRM188R60J226MEA0J, 22 uF, for the four SMPS output capacitors, the part the Nucleo fits, in place of the 15 uF in ST's table. To check stock the user asked for a one-board kit to import into DigiKey, order ten of, and see what is backordered: [beta-digikey-kit.csv](../custom-pcb/beta-digikey-kit.csv), 49 lines.
**Rejected for the stock check:** driving DigiKey's site from a browser in the review session (the site refuses automated traffic, and the session's own rules stopped the attempt); passing the user's login through chat.
**Still unverified on the confirmed parts:** the card socket's drawing has not been read, so its detect switch and setback are not fixed; the 22 uF line and the reviewer's added 100 nF for the boot flash were not checked by a second reader.
**Evidence:** direct user replies, November 27; the kit file was cross-checked once against the parts list by a second reader, who found no errors.

## 2026-11-29  Hardware questions for the ESP32-P4 board worked out on paper

**Why:** the user asked what the move to the Waveshare ESP32-P4-Module opens up on the hardware side before layout and routing. Five researchers and a reviewer answered from the stored schematic, Espressif's documents and public sources. Result: [p4-hardware-questions.md](../custom-pcb/p4-hardware-questions.md).
**Learned:** the module's enable pin (pad 87) has no pull-up or RC; the board supplies it. VO4 (pad 66) is 0 V until firmware sets it and feeds the SD pin bank, so the SD pull-ups go to pad 66 and nothing needed before firmware runs may sit on that bank. VBAT (pad 84) has a 3.6 V maximum and must not go on the cell. The radio chip starts by itself about 10 ms after power-up unless pad 82 is pulled down. The radio link consumes four ADC pins (GPIO16 to 19). Every other usable bank is 3.3 V, so the sensor's 1.8 V I2C, XSHUTDOWN and strobe need translation. The November 27 latch only holds while the shutter is pressed.
**Rejected:** the camera on the VO4 bank at 1.8 V (a firmware step before the sensor's rail and clock); an LDO for 3.3 V (the 3.0 V floor, about 1 A peaks); Espressif's 10 k and 1 uF on the enable pin (about 12.5 ms of the 50 ms); a fixed pull-up on the HOLD gate (a hang holds the board on); a USB connector (height).
**Deferred:** the user's answers on the translators, the cell's discharge rate, the latch kick, four layers, programming access, the radio, and who freezes the pin table.
**Evidence:** study reports of November 28 and 29. Nothing was built or measured.

## 2026-11-29  Camera control lines go directly to the 1.8 V pin bank, set from an early boot hook; the SD card moves to the second host

**Why:** the user wants our own code to run very early in boot to start the long initialisations, and asked whether that code could set the chip's adjustable pin bank to 1.8 V so the processor talks to the sensor directly. It can: the GPIO39 to GPIO48 bank is fed by the chip's own regulator output VO4, which software sets, and Espressif's second-stage bootloader has user hooks that run before the application loads. The user adopted it. The sensor's I2C, XSHUTDOWN and strobe go straight to pins of that bank; the same hook asserts HOLD, releases XSHUTDOWN and starts configuring the sensor. The sensor's own rails and oscillator stay on hardware regulators, so nothing in the sensor's supply waits for firmware.
**Reverses:** question 1 of the hardware questions as first written the same day, which chose two BSS138 translators, a divider on XSHUTDOWN and a buffer on the strobe, with the SD card on the chip's dedicated SD pins. Those pins are this same bank, and the card needs 3.3 V signalling, so the card moves to the second SD host on ordinary 3.3 V pins.
**Rejected:** powering the sensor's 1.8 V rail and oscillator from VO4 as well (that would put a firmware step in front of the sensor's supply); pull-ups to the sensor's rail (they would back-feed the bank before the hook has switched it on; they go to the bank's own supply pad).
**Not verified at the time of the decision:** the register sequence for VO4 from inside a bootloader hook; the second SD host at 3.3 V through general-purpose pins on this module; the hook's timing. A check of all three, and a rebuilt pin table, were started the same day.
**Evidence:** direct user replies, November 29; the study of November 28 and 29 ([p4-hardware-questions.md](../custom-pcb/p4-hardware-questions.md)).

## 2026-11-29  The 1.8 V bank plan checked: it works on paper; pin table rebuilt

**Why:** the check the previous entry said was started has finished. Question 1 and the pin table in [p4-hardware-questions.md](../custom-pcb/p4-hardware-questions.md) were rebuilt and checked once.
**Learned:** the hook must be `bootloader_before_init` and use local variables only: the bootloader clears its static memory afterwards. The regulator writes have an order: mode control forced to software before the enable bit, because the bypass select is shared with the SD hosts. Espressif's stock SD example sets this same regulator to 3.3 V, above the sensor's 2.5 V absolute maximum, so firmware must never give the SD power driver that channel. Documents disagree on pad 66 before software (0, about 1.1 or 1.8 V); the wiring is safe in every case. The regulator's stated accuracy is about 50 to 100 mV; the bank's minimum is 1.65 V. With the card on the second host the radio chip's link has no host left, so the radio cannot be used on this board revision. The card takes GPIO8 to 13 (pads 23 to 28). 40 MHz through the pin matrix is unproven; 20 MHz is the safe plan.
**Rejected:** the unfitted RC on XSHUTDOWN (it would hold a pin of the unpowered bank at 1.8 V); a translator hedge sharing the pull-ups on pad 66 (it fails with the regulator it hedges against).
**Deferred:** to the first board: pad 66 before the hook, the regulator's settled voltage, the XSHUTDOWN high level, 40 MHz. To the user: whether the unfitted translator footprints stay.
**Evidence:** the reports of November 29. Nothing was built or measured.

## 2026-11-29  ESP32-P4 board: chip revision, shared SD host and the kept latch researched and checked

**Why:** the user's answers of November 29 left three things to research. Result: [p4-hardware-questions.md](../custom-pcb/p4-hardware-questions.md).
**Learned:** expect an ESP32-P4NRW32X, revision v3.0, v3.1 or v3.2; old v1.3 stock is possible. Every hardware difference between the families is inside the module, so the carrier does not depend on the revision; firmware is built per family. A failed first boot costs about 0.65 s by the watchdog's reset values, not 325 ms. The card and the radio sit on separate pins; firmware can move the second SD host between them one at a time with no hardware change. Traps: a radio call while the card is mounted crashes and cuts power; esp-hosted's restart-on-failure option must be off; its SD power option would take regulator 4, the camera's bank; the driver leaves pull-ups on the card pins. Pad 2 is the live RF output on the plain module; the connector variants were shown as not purchasable. The latch's present values give 0.17 s of full gate drive at a 3.0 V cell and do not cover a failed first boot. Proposed starting values on the same footprints, 100 k, 22 uF and 470 nF, give about 0.95 s; power-off then takes 45 to 80 ms, and a held shutter leaves a 2 to 3.5 s tail.
**Rejected:** the earlier finding that the radio has no host on this board (wrong); planning on the "-U" module; a 100 ms HOLD ride-through target (unsourced; the proposed values tolerate 35 to 75 ms).
**Deferred:** to the user: any antenna provision; which latch values to fit. To the first module: reading its revision with esptool before soldering.
**Evidence:** three reports and one check, November 29. Nothing was built or measured.

## 2026-11-29  First placement draft around the ESP32-P4 module: the cell turns upright and the lens moves 3 mm

**Why:** the module's pads span 26.5 mm, and with the card slot centred on the left edge and the lens on the centre line there is no 26.5 mm square free in the left half of the back view, above or below them. The module therefore shares the right-hand two thirds with the cell and the controls. The draft stands the cell upright under the controls against the housing-radius keep-out, puts the module beside it, and turns the module a quarter turn so its camera pads face the camera connector (flex leaving the head upward), its SD pads face the card slot, its HOLD and LED pads face the controls and its radio pad faces a printed-antenna patch on the bottom edge. Cell, module, lens and card slot then share the horizontal centre line.
**Costs, for the user to accept or reject:** the lens sits 3 mm nearer the card slot than one third of the width (25.5 mm from the left edge, 29.8%); without that the cell would need 1.5 mm of the housing-radius keep-out or the module's pads would touch the camera connector. The cell's protection board lies beside the module, not at the cell's end, which assumes its tabs can be re-formed or wired. The camera's control pads end up on the module edge next to the cell, so those four slow lines cross under the module on an inner layer. The antenna patch is 1.2 mm from the cell.
**Rejected:** the cell lying flat under the controls as in the STM32 drafts (the module then overlaps it or the camera head); the module in the top or bottom of the left half (20 mm of height against 26.5).
**Evidence:** `tools/build_p4_placement_preview.py`, which asserts that no two blocks overlap and prints gaps under 1.5 mm; [p4-placement-draft.svg](../custom-pcb/p4-placement-draft.svg). Block sizes for the regulators, latch and pogo pads are guesses; the module's pad positions come from the hardware study's reading of the land pattern, not from a drawing with pad numbers.

## 2026-11-29  The cell's protection board cannot be moved; second placement draft

**Why:** the first placement draft drew the cell's protection board as a separate block beside the module, and the user doubted that could be done. It cannot. Grepow's pack drawing (specification p.9) shows the board welded to the cell's two tabs across the tab end, under Kapton, with three 90 mm wires leaving it; the tabs are 3.0 mm wide and 10 mm apart (p.5). Moving the board would mean cutting and re-joining the cell's tabs. The draft was wrong to draw it apart: the pack's 36.5 mm length already includes the board at that end (the bare cell is 33.5 mm), so the board stays where it is and the separate block is gone. Its wires go to two pads beside the pack.
**Corrects:** the entry above, where the protection board "lies beside the module".
**Still unknown:** how much longer the pack becomes when the board, which makes that end 3.8 mm thick as delivered, is laid flat to get under 2.9 mm. The draft leaves 1.68 mm below the pack. Measure it on the first cell; if it needs more, the pack has about 1 mm to move up toward the controls.
**Decided by the user the same day:** the lens may sit 3 mm nearer the card slot than one third of the width; the bare antenna patch on the back is accepted. The reviewer took the reply on the antenna as agreement to the printed form it had recommended; the patch is sized for that, and a chip antenna would fit inside it.
**Evidence:** direct user reply, November 29; `datasheets/power/Grepow_GRP292434-1C_210mAh_specification.pdf` pp.5 and 9, read as an image; [p4-placement-draft.svg](../custom-pcb/p4-placement-draft.svg), regenerated. That the cell's positive tab cannot be soldered is general knowledge of pouch cells, not from this document.

## 2026-11-30  Camera opening becomes a slot the flex climbs through; a logo on the back is planned

**Why:** the user pointed out that the camera's flex leaves the head at the board's back face and has to reach a connector on the parts side, so the opening must be taller than the head, and proposed taking up the slack by sliding the head in the slot before fixing it. ST's module brief (DB5264, figure 1) shows the flex's plug on the same face as the head's back plate, so the flex does come up through the board with its plug facing the parts side: the scheme is geometrically right. The placement draft now draws a slot 2.7 mm taller than the head: 1.4 mm toward the connector, 1.3 mm the other way.
**Learned:** the flex climbs about 2.2 mm (1.6 mm of board plus the connector's 0.6 mm) in the roughly 3 mm of free flex between the head and the connector. It cannot lie flat, so the receptacle must sit nearer the lens than the flat 7.45 mm: the draft uses 6.45 mm, an estimate. With a bend radius of 1 to 1.5 mm the climb needs about 3.3 to 3.9 mm of flex, which is at or beyond what is free, so the bends will be tight. Try it with a module on a scrap of 1.6 mm board before the footprint position is frozen. The lens then lands within about a millimetre of its nominal height, which the housing's aperture has to allow.
**Also planned:** a "Global X" logo on the back, made from openings in the solder mask over the copper, in the manner of 1960s and 1970s camera nameplates; it is to be designed and placed now so that vias are kept out of it. Candidates are being drawn.
**Evidence:** direct user note, November 29 to 30; `datasheets/camera/CAM-56G3_DB5264_module_brief.pdf` p.2, read as an image; arithmetic for two tangent arcs. The flex's free length and thickness were estimated from the photograph, not measured.


## 2026-11-30  Back logo: twenty candidates drawn, none chosen

**Why:** the user asked for a few "Global X" logos in the style of 1960s and 1970s camera names, then added a second reference: the yellow model-name line of a late-1990s compact digital camera, to be matched in gold on black mask. Six groups were drawn as outline paths, each in both polarities (letters opened in the mask; a plate opened with the letters left in mask): S, squared wide capitals after the second reference; N, nameplate capitals; M, upper and lower case with a model letter; D, single-stroke letters drawn without a typeface; I, italics; O, heavy slanted capitals. They are in `hardware/beta/logo/candidates`, listed with their lettering sources in `candidates.json`, and shown in [logo-candidates.svg](../custom-pcb/logo-candidates.svg). [logo-placement-draft.svg](../custom-pcb/logo-placement-draft.svg) shows a shortlist at true size on the back.
**Constraints learned:** all lettering is original setting from open-licence typefaces (SIL Open Font License) converted to outlines, or drawn; no maker's logotype or letter shapes were traced. Michroma and Aldrich are too light to hold 0.25 mm at 20 mm wide and were thickened by an outline offset; several G apertures were opened by hand for the same reason. The O group exists because the second reference was first guessed, before its photo arrived, to be slanted; it is upright.
**Placement found:** two areas of the back have no part pads behind them, so a keep-out there costs routing nothing: behind the cell (24.1 x 36.5 mm; a 20 mm logo fits) and the lower left under the camera opening (a 28 mm logo fits between the left edge and the antenna patch). The logo needs copper under it, so it cannot enter the antenna patch. Keep-out drawn: 1 mm beyond the logo's box, no via and no break in the pour.
**Not checked:** each candidate's thinnest feature at 20 mm wide (0.27 to 0.32 mm) is its designer's own measurement; nothing was checked independently or against a fabricator's limits for matte black mask. No candidate was compared against existing trademarks.
**Rejected:** nothing yet; the choice, the size and the place are the user's.
**Evidence:** `tools/build_logo_candidates.py` and its printed checks; the five designers' reports of November 30.

## 2026-11-30  Back logo placed: gold letters, lower left, 28 mm wide

**Why:** shown the candidates, the user asked for gold letters on the black background, at the lower left of the back, "sized appropriately". The message said "here is what I'd like the logo to be" but carried no image, so the lettering was taken to be candidate S1, the squared wide capitals closest to the user's second reference; this is an assumption, told to the user. Size: 28 mm wide (cap height about 2.9 mm), the widest that sits centred under the camera opening with 3 mm to the antenna patch; at that size the designer's thinnest feature scales to about 0.38 mm. Place: centre (25.53, 47.5) mm in the back view. No part in the placement draft has pads behind its keep-out.
**How it is made:** `tools/build_logo_footprint.py` writes `GLOBAL_X_Logo_28mm.kicad_mod`: mask polygons only, no copper, because copper of its own would make the pour stand off round each letter. KiCad polygons cannot have holes, so letters with counters are single outlines with zero-width slits. The keep-out (1 mm beyond the lettering, no via, unbroken back pour) is drawn on a drawing layer in the footprint and checked in `tools/build_p4_placement_preview.py`; the rule area itself is to be drawn in the board file.
**Rejected:** the plate polarity; behind the cell; a rule area inside the footprint (its file syntax could not be checked without KiCad installed).
**Not checked:** the footprint has not been opened in KiCad; fabricator limits for matte black mask; an independent check of geometry, file validity, fabrication and placement was running when this was written.
**Evidence:** direct user reply, November 30; the scripts' printed checks.

## 2026-12-02  ESP32-P4 board: what the automatic build changed in the mechanical design

**Why:** drawing the real footprints showed four things the placement drafts had wrong, and the camera connector's routing needed a fifth.
- **LED hole:** the SunLED part needs a 3.2 mm hole, not the 2.0 mm drawn. At 12.1 mm below the top edge that hole touches the shutter switch's centre pad, so the LED sits at 12.6 mm. The footprint owns the hole.
- **FETs beside the LED:** four SOT-23 in a row do not fit the real lands. They stand two and two: Q501 (17.1, 13.1), Q502 (17.1, 9.6), Q503 (27.7, 13.1) in the front view; the fourth place is free, and the HOLD FET sits with the latch. Two LED resistors stand between the LED and the FETs with courtyards overlapping; their lands and bodies are clear.
- **Card socket:** 14.05 mm deep from the edge and 13.1 mm along it; the draft had the two swapped.
- **Corner radius:** 3.18 mm, the control-cluster script's figure.
- **Camera slot (user agreed December 2):** its connector-side edge is 0.9 mm from the head, not 1.4 mm, and the far side 1.8 mm, not 1.3 mm. The connector's lens-side row carries the clock pair and a data pair out through the strip between its pads and the slot, and four tracks need the half millimetre. The total travel of the head is unchanged.
- **Camera pairs:** one layer, no vias, clock true. The D0 pair's polarity is exchanged at the connector and undone in the sensor (register 0x030c = 0x00C2; the prototype's value gives no image). Tracks neck to 0.127 mm under and beside the connector, so the order is 5/5 mil. D1 is 5.9 mm longer than the clock.
- **Antenna:** TI's AN043 meandered inverted-F, which is the 15.2 x 5.7 mm one; DN007 is 25.7 x 7.5 mm and does not fit. KiCad's own AN043 footprint was not used (its ground via has a 0.1 mm ring). Two millimetres beyond the open tip are kept free of copper, which is why the logo sits 2.5 mm further left than first drawn.
**Constraints learned from PCBWay's own pages:** inner copper is 1 oz on every standard 1.6 mm four-layer stack; 100 ohm pairs are 0.17 mm with a 0.18 mm gap, the 50 ohm feed 0.30 mm; black mask keeps a bridge only between pads 0.22 mm or more apart; hole to hole 0.3 mm; JLCPCB lists no matte black. The order form's options and the note to paste are in `hardware/beta/p4/fab-rules.json`.
**KiCad 10 lessons:** zones must be filled by `kicad-cli pcb drc --refill-zones --save-board`, not from Python; a footprint is flipped only after it is on a board; a syntax error in a `.kicad_dru` file is silent; KiCad applies one skew rule and one pair-gap range per net; `SaveBoard` rewrites the project file; this machine has no global library tables.
**Rejected:** vias in the camera pairs; a swapped clock; moving the camera connector; four FETs in a row; a 2.0 mm LED hole.
**Not checked:** the camera connector's numbering rests on ST's photograph of the flex (read twice, by two people); the LED's handedness and the dial's wiper pad are from drawings; the antenna is neither simulated nor measured.
**Evidence:** the seven block files' notes and their second checks; `tools/route_p4_camera.py`'s report; `hardware/beta/p4/fab-rules.json`; direct user reply, December 2 ("Slot change is fine").

## 2026-12-02  ESP32-P4 board: supply copper laid by rule before the router; where the trunk and the 3.3 V spine run

**Why:** the review of the routed board found the cell's 1 A on 0.4 mm tracks through single vias (170.6 mOhm from J101 to the regulator's VIN on the board as placed that day, by the same calculation as below), the regulator on thin necks with its front ground in two pieces, and the module's 3.3 V depending on whatever the router left of the In2 pour. The router treats every net alike, so this copper is now laid first and locked by `tools/route_p4_power.py`, and `tools/check_p4_routing.py` measures it on the filled board and fails the build.
- **Cell trunk:** VCELL crosses under the module on the FRONT, 1.5 mm wide, with In2 leads under the two pad rows and a group of vias at each end of each lead; VLATCH is one 1.5 mm In2 track. 21 mOhm from J101 to U101 VIN, every layer change on two or three vias.
- **3.3 V spine:** one 2.2 mm In2 track from the regulator's output vias along the top edge, across the top left corner and down beside the cell to module pads 84 to 86, with 1.0 mm branches along the top and right edges to the card socket and to the three camera regulators. The pour flows over it; nothing else can enter it.
- **Regulator turned half a turn** (template rotation 180 in `tools/place_p4.py`): output capacitors toward the top edge, input toward the latch FET. The spine then leaves along the edge and the trunk arrives below it, and they never cross on In2.
- **Ground edge:** within 1.5 mm of the antenna's keep-out the router lets only ground stand, on every layer (open round the feed and the matching parts); the placer keeps pads out of that band; a row of ground vias goes along the keep-out after routing, and ground vias on an 8 mm grid elsewhere.
- **The back:** the router keeps the back for its last attempt and then tries to take each back track off again; a light branch of a supply (resistors, dials, diodes, test pads, 0402 capacitors: known from the reference designators) may be 0.2 mm.
**Constraints learned:**
- A wide In2 track is a wall for every other net on that layer. Where the walls stand decides whether the board routes at all, far more than their length does. The edge of the board is the only place where nothing has to cross.
- Under the module every net that changes sides crosses on In2, so the trunk there has to be on the front.
- The strip under the card socket's shell can take no via (no front copper allowed), so In2 is the only way through for the card's own lines: a supply track across it or along its open side shuts them out.
- North of the camera connector, between it and the module, its clock, bus and two supplies leave on In2: nothing wide may lie across that either.
- KiCad writes a board's items in the order of their identifiers and draws those at random on every build. The router read them in file order, so the same board gave a different routing each time: one build complete in nine minutes, the next with a connection open after three runs of fifteen. It now sorts everything it reads by what the item is and where it lies, and two builds give the same copper (88 s of routing, the same 246 vias). `tools/build_p4_all.py` still runs the router again with another `--short-span` if a run leaves something open or on the back.
- The router's use of the back and its number of fresh attempts go by count, not by the clock, for the same reason.
- The free end of a fan-out track (the camera connector's escapes) needs the same protection as a fine pad: a ground via dropped beside one left CAM_SDA with no way out.
- A light branch of a supply net (the cell-sense divider 25 mm from the trunk) routed at class width was the last and widest thing the router laid, and the connection it left open. Such branches are now 0.2 mm from the start.
**Rejected:**
- The whole trunk on In2 under the module (36 mm, 1.5 mm): the module's underside was cut in two and the router left nets open and put 28 mm of track on the back.
- The spine south of the cell pad, through the 3 mm lane between the cell pads' vias and the antenna, then under the card socket's shell or past the camera connector's pin 1 end: 77 to 82 mm, and it closed the lane, the card's lines and the connector's east side in turn.
- The spine straight under the module from its top right corner (49 mm, the shortest): it lay across the camera connector's north side.
- The regulator left as it was (output toward the module): every way to the module then crossed the trunk or the board's middle.
- A dedicated 1.0 mm In2 link from the card's VDD via to its capacitors west of the pads: it crossed the ways out of the card's other pads; it now runs under the pad column.
- A second and third ground via for the camera connector's spine beside the first, toward the board's edge: it closed the only front-layer way CAM_2V8 has to pad 1. The third via stands where the spine leaves the channel.
- Short-hop limit 3.8 mm and a first round of hops under 1.6 mm in the router, and a 600 s time limit per run: each left more nets open (judged while the router's result still changed from build to build, so not a fair trial).
- Laying the far light branches (to R113, to the LED) before the router, on the front or on In2: each became a wall of its own, round the camera connector's pin 1 end or under the module's top row.
**Not solved:** the re-placement that followed the regulator's turn exchanged U302 and U303 and moved R306, C303 to C306 and R307; CAM_1V2 and CAM_1V8 are longer for it. The placer's order of work would have to pin those parts to undo it.
**Evidence:** `hardware/beta/p4/gxb.route-report.json`, "supply_checks" (each figure with its limit); the docstrings of `tools/route_p4_power.py` and `tools/check_p4_routing.py`.

## 2026-12-02  ESP32-P4 board: what two independent checks of the supply copper changed

**Why:** two checkers measured the board built from the entry above. One claim did not hold and four things were missing; each is now a rule or a check.
- **Antenna band whole.** The opening the router left for the feed and the matching parts was on every layer, for every net and for good, and the check read the router's own band, so EN ran on In2 1.23 mm from the keep-out and was counted as 0. The opening is now on the front only, open while the two radio nets are routed (the first thing the router does) and closed straight after. `tools/check_p4_routing.py` works the band out itself from the rule areas and excuses only ground and the radio class.
- **A supply load never hangs on a light branch.** The router decided "light" by the pads being joined, so a load joined later could end on a 0.2 mm branch laid earlier (the charge pad J103 on R101's, the unfitted regulator U103 and C111 on R109's, the sensor's 1.2 V pin on a 7 mm 0.2 mm In2 track). Now `tools/route_p4_power.py --loads` joins the loads of every routed supply net at class width before the router runs, along the net's shortest tree, and in the router a connection between two groups that both hold a load starts and ends on full-width copper. The check removes every track narrower than three quarters of the class width, except near a load's own pad, and asks that every load still reaches its net's source.
- **The module's 22 uF (C201) stands below the module's left corner**, 7.4 mm from pad 85 instead of 16.7 mm, on the same front copper as pads 84 to 86 through a 1.2 mm track (2.9 mOhm, was 18.7). The placer puts it there first; the enable network (R112, C108) lost that pocket and stands right of the cell pads, on the EN line's way to its test pad.
- **Each camera regulator stands on its own pin's side of the connector** (U302 north by C311, U303 south-east by C309). All three name pin 1 as their place, and after the buck-boost was turned the 1.8 V and 1.2 V ones had changed sides: CAM_1V8 was 76.8 mOhm and CAM_1V2 42.9; they are 16.6 and 13.1.
- **A via in the logo's or the contact row's keep-out fails the build.** `items_not_allowed` errors are no longer accepted wholesale, and the check tests every via's land against the rule areas and the mask openings itself: KiCad does not report a via in the contact row's area, which is on the back layer only.
- **Tighter limits:** regulator pin to capacitor 1.5 mOhm (was 3: the unimproved board passed it), CAM_2V8 under 25 mOhm over front copper alone (it had no limit).
**Constraints learned:**
- "At pads 85 and 86" has no legal place for an 0603: the cell's keep-out begins 1.2 mm left of the pad column and the module covers the rest. The nearest ground is a pocket 2.8 mm wide between the cell and the antenna feed's via strip. It holds the 0603 upright and one 0402 beside it, only with the feed's strip on that side taken at 1.45 mm (the via lands' true reach) and the capacitor held to the 0402-only strips by its body, not its courtyard.
- When that capacitor left the ground right of the cell pads, R201 and R601 moved into it in a second row and walled in EN and the fuse's branch. That ground now takes one row of 0402s; the rest is kept free of parts.
- Below C311 and C312 three of the camera connector's escapes (pins 5, 7, 9) end side by side, 0.35 mm apart. The middle one has exactly one place for its via and the outer one exactly one way west. A supply via or track dropped there shuts CAM_GPIO0 in for good, because supply copper laid before the router is locked. The loads pass therefore puts no via just ahead of a fan-out track's free end, and joins loads along the net's shortest tree (pin 5 straight on to C312, then C311) instead of load to load.
- The same pass first places a via beside every plane pad, for itself only, so that its tracks leave those places free.
- The router does not converge reliably when a rule is added. With the same placement and rules, entering the band's opening as fixed instead of routed copper changed a 350 s run into one that had not finished after 13 minutes. Left to the router, the full-width connections of the supply loads compete with the camera's control lines for the connector's pin 1 end: six runs with different placements and orders of work were stopped after 5 to 13 minutes, each still losing nets from one fresh attempt to the next. Laid first, they leave the router what it had before. The build that works takes 375 s of routing and uses five of its eight fresh attempts.
- `pcbnew.SaveBoard` to a new folder writes a project file beside the board with default net classes. A scratch copy checked that way has no radio class; copy the project file after saving, not before.
**Rejected:**
- A 1.0 mm In2 branch from the spine's end to C201 where it stood (about 21 mm, 10 mOhm, through the 2.6 mm lane south of the module that CONTACT_BAT and EN need).
- C201 lying along x in the pocket (0.16 mm too long for it).
- Failing the build on any supply track under class width: the router necks a supply connection to 0.3 mm where 0.4 mm does not fit, and CAM_2V8's first leg is 0.3 mm round C308's ground pad because 0.4 mm goes a third further. These are reported in the route report, not failed.
- A fixed room of 0.75 mm round every fan-out track's free end on every layer during the loads pass: pin 5's own end lies inside its neighbours' rooms and could not be reached.
**Not solved:** the router's margin. Five fresh attempts of eight is not comfortable, and a change of placement may need the other `--short-span` runs or fail. A router that orders the nets at the camera connector's pin 1 end by rule (as `tools/route_p4_camera.py` does for the fan-out itself) would remove most of the searching.
**Evidence:** `hardware/beta/p4/gxb.route-report.json`, "supply_checks" and "notes" (the fresh attempts); the tables FIRST, AIM, TALL_BY_BODY and NEAR_OVERRIDE in `tools/place_p4.py`.

## 2026-12-02  ESP32-P4 board: the checks' blind spots at the antenna row and at fine-pitch pads

**Why:** a second round of independent checks found two places where `tools/check_p4_routing.py` could not fail, and a ground row looser than asked. The routing itself did not change; three ground vias were added.
- **The antenna row's gaps are measured round the corners.** The check walked a closed line round the keep-out from wherever shapely starts it, which was the corner where the left edge meets the ground edge, so the gap round that corner was read as two short ones (2.52 and 1.50 mm; it was 4.02 mm by the check's own row, 3.07 mm with the via 1.23 mm out from the corner counted). The line is now taken from a point off the board. A ground via counts as part of the row up to 1.5 mm from the keep-out (was 1.2). Limits: 3.0 mm between neighbours (was 4.0), 3.5 mm for the gap the feed passes through (was 5.5).
- **`tools/route_p4_power.py --stitch` fills what the pitch leaves.** After the row at 2.5 mm pitch, the widest gap over 2.8 mm gets the legal via nearest its middle, on the row's line first, then nearer the keep-out or further from it, until no such gap is left. That put one via round the top-left corner and one on each side of the feed: the row's largest gap is 2.52 mm and the feed's is 2.00 mm (was 4.30).
- **No stitching via nearer than 1.0 mm to the feed's centre line** (`FEED_SIDE`; `antenna.json`, ground_vias). The router's via test alone let one stand 0.8 mm from it, 0.25 mm from the feed pad.
- **A narrow supply track is excused only where it ends on a load's pad, measured along the track.** The excuse was a radius round the pad: 2.6 mm round each of the camera connector's 0.18 mm pads, which covered a 3.5 mm stretch of CAM_2V8 between its two capacitors at 0.2 mm. Now the track that ends on a load's pad is followed from the pad: 0.5 mm of it outside the pad is excused, 2.6 mm if the pad is narrower than the class width and the track keeps the width it left the pad with (its escape). The built board needs none of the 0.5 mm.
- **A load behind a stretch under class width fails the build**, except on a net named in `UNDER_CLASS_WIDTH` with its reason. One net is named: CAM_2V8. Its limit is 20 mOhm (17.0 as laid; 21.1 with the stretch between its capacitors at 0.2 mm).
**Constraints learned:**
- Left of the feed, one place takes a row via: (29.75, 47.60), between the antenna's ground pad and C702's. On the row's own line (0.55 mm from the keep-out) C702's ground pad is 0.02 mm from the land. The via stands 0.38 mm from the keep-out instead, its land 0.08 mm from the keep-out's edge.
- CAM_2V8's first leg cannot be 0.4 mm by turning C308: C310 stands above it with 0.63 mm between the two capacitors' pads, and a 0.4 mm track needs 0.7 mm. With C308 turned half a turn the leg to C307 would have to pass the same gap. Both capacitors would have to move.
- The router's necks at ordinary pads lie inside the pads; only a fine-pitch pad's escape is narrow outside its pad (up to 2.44 mm at 0.15 mm).
**Rejected:**
- A count as the limit for nets under class width (one today): another net could take CAM_2V8's place unnoticed. The exception is by name.
- Straight-line distance between neighbouring row vias as the gap: a via 1.2 mm out from the keep-out's corner makes the straight line longer than the edge it guards (3.25 against 3.07 mm).
- Starting the row's pitch from the board's edge instead of the keep-out's first corner: the same row, shifted; the vias the checkers had measured would all have moved.
**Evidence:** `hardware/beta/p4/gxb.route-report.json`, "supply_checks" (the row's vias and every gap are listed in the antenna check's detail). Planted on copies of the built board, each fails the build: the corner's via removed (gap 3.07), both of the feed's vias removed (4.30), CAM_2V8 at 0.2 mm between its capacitors, CAM_1V8 at 0.3 mm, 1.4 mm of CAM_1V2 at 0.2 mm at C309's pad.

## 2026-12-02  ESP32-P4 board: the last gaps in the build's pass/fail gate, closed after the third round of checks

**Why:** the third round of independent checks found nothing wrong on the board, but five places where the build would still end "clean" on a worse one. Each was closed before the fabrication files were made; the copper and the placement did not change.
- **A courtyard overlap is accepted only between two parts of the control group** (`build_p4_board.control_group`). The gate in `tools/build_p4_all.py` accepted any number of them anywhere.
- **Holes too close together fail the build.** KiCad reports them as a warning (the project file's severity), and the gate counted errors only. The gate now counts them; the project file's severity is left alone, because other tools read it.
- **Ground vias at the cell's minus pad are counted by connection** (on the pad's own front copper, 4), not by distance (6): with the pad's four via tracks removed the old count still passed.
- **Cell path limit 30 mOhm** (was 40; 22.5 as laid): the trunk at 0.6 mm instead of 1.5 mm reads 36.
- **CAM_2V8 limit 18.5 mOhm** (was 20; 17.0 as laid): with every 0.4 mm stretch at 0.3 mm it reads 19.0, and the net is excused from the width check by name.
- **The placer's box for the camera ground spine's third via** reaches x 64.60 (was 64.55): the via's land ends at 64.597.
**Rejected:** a separate measurement of the trunk's and the switch nodes' widths (the rule in `tools/route_p4_power.py` lays them, locked, and stops the build if 1.0 mm does not fit; the lower resistance limit catches a thin trunk); reading capacitor values so that a 1 uF 0402 counts as a supply load (C302 stays on a 0.2 mm spur: the router and the check would both need the table, and the regulator's 100 nF and 10 uF are on the wide path).
**Not solved:** the 3.3 V pour is in eight pieces and no check lists what hangs on each; the feed line has two ground vias beside it where `antenna.json` lists four.
**Evidence:** the build of December 2, 22:01: 23 of 23 supply checks, placement byte-identical to the build before these changes.

## 2026-12-03  ESP32-P4 board: what the independent check of the fabrication files changed

**Why:** three checkers read the regenerated package with their own Gerber and drill readers, and a second reader challenged each serious finding. The Gerbers and drills were exact plots of the board; four things were wrong beside them.
- **Three of the four polarity marks were not on the silkscreen.** The mark rule tried four places of one size at each pad, found room only at J102, listed the rest under a heading about pin lists and went on. A mark now tries every place within 1.2 mm of its pad at 1.2, 1.0 and 0.8 mm, must stand at least 1 mm nearer its own pad than any other cell or charge pad, and a mark with no place stops the build. All four are 1.2 mm on the built board.
- **A reference is printed only where it is plainly its own part's** (its middle 0.1 mm nearer its own part than any other), with 0.15 mm between texts: several had stood as near a neighbour as their own part. 42 are printed (57 before); parts are placed from the assembly drawings.
- **The ground pour stood 0.1275 mm from the camera connector's pads 11 to 21** and from four of its tracks. The fine clearance rule for the connector's area had no item type, so it governed the pour too. It now leaves zones out: 0.2505 mm to every pad and track, 0.4005 mm to the pairs, measured on the built board. The copper tracks and vias did not change.
- **The order note is measured where it was remembered.** The layers and reach of the 0.127 mm tracks (layers 1 and 3, 7 mm from J301: the note had said 5 mm) and the antenna area's size come from the board; the antenna sentence says that layer 1 carries the antenna there (it had said no copper on any layer).
- **The stack-up no longer says "dielectric constraints yes"**: the Gerber job file repeated it as impedance control, which is not ordered.
**Constraints learned:**
- A check that only lists a failure is not a check. The mark rule was added on December 2 and its result was not looked at on the board; the build's "clean" did not cover it.
- KiCad applies a clearance rule with no item type to zones as well, and the rule check then agrees with the fill it made.
**Rejected:**
- A polarity mark inside the pad's own silkscreen outline: 0.2 mm of room, on the gold.
- Widening the three 0.127 mm stubs the router left outside the connector's area (CAM_CLK twice, CAM_SCL): the order is 5/5 mil either way, and the router has little margin for a rule change.
- Moving the edge of the connector's no-fill area instead of changing the rule: it clears the pads and leaves the pour at 0.1275 mm from the tracks.
**Not solved:**
- Six covered vias stand inside 7.3 mm of the dial centres (five at RV501, 1.5 to 5.2 mm; one at RV502, 2.8 mm), against `hardware/beta/README.md`. The placer keeps pads out; the router and the stitching pass do not know the discs. Not tried: a via keep-out there changes what the router has to solve.
- U302's reference touches U302's own pin 1 mark (one silkscreen warning): a reference under its own body is not tested against the part's own drawing.
- The second reader of the circuit files' text corrections did not run (the agents' spend limit); those edits were proved by machine to touch text fields only and were not re-read statement by statement.
- PCBWay's site could not be reached: the stencil form's 0.08 mm and the capability figures in `fab-rules.json` were not re-read.
**Evidence:** the build of December 3: 0 unconnected, 4 accepted courtyard overlaps, 23 of 23 supply checks, copper identical to the build before (1727 tracks and vias, same hash), placement byte-identical; six 0.2 mm silkscreen strokes at J101 to J104.

## 2026-12-03  ESP32-P4 board: the board's name cut into the front mask, nothing on the back silkscreen

**Why:** the owner asked for no silkscreen on the back and for the board's name, in three lines ("GLOBAL X CAMERA", "BETA P4-01", "(c) josh.com 2026"), cut into the front mask rather than printed.
- **The back silkscreen was already empty** (its Gerber has no draw; `tools/build_p4_fab.py` fails otherwise). What read as back legend in the pictures was the fabrication-drawing layer (the contact names, "CONTACTS", "Global X logo"), which is not sent to the fabricator. The pictures of the back now show only copper, mask, silkscreen and outline.
- **The name is placed after routing** (`tools/mark_p4_id.py`, after `--stitch`), because an opening shows whatever copper is under it: it must stand on the front ground fill and on nothing else. It reads the fill of a copy filled by kicad-cli and takes the place on a 0.25 mm grid farthest from any track, via, pad, part or legend, outside rule areas that forbid parts (the cell, the housing's wall). It landed on the front side of the back logo's no-via box, where the ground is unbroken by design.
- **Size:** 1.3 mm letters, 0.18 mm stroke, 1.7 mm between lines. The least mask left between two openings is 0.130 mm (under the j's dot; 0.19 mm between letters), above PCBWay's 4.5 mil (0.114 mm) bridge for black; the script stops below 0.12 mm.
**Rejected:**
- Placing the name with the silkscreen, before routing: the router could then run a track under an opening and expose it. A rule area to keep tracks out first would change the router's input, and it has little margin.
- 1.0 mm letters: KiCad's spacing leaves 0.106 mm of mask between capitals and 0.058 mm under the j's dot. 1.4 mm letters (0.20 mm): no place on the ground pour is large enough.
- The copyright sign (©) for "(c)": not for want of room (at 1.3 mm it leaves 0.22 mm of mask between its ring and its c), but the owner wrote "(c)". It is one character in `LINES`.
- Dropping the empty back silkscreen file from the package: some fabricators read a missing layer as a mistake; the order note says it is empty on purpose.
**Constraint learned:** a drawing on a mask layer is not seen by the zone filler or by the clearance rules; only placement after the fill keeps the copper under it clean. KiCad's solder-mask-bridge check would still report an opening across two nets.


## 2026-12-03  Programming adapter: first study of contacts, magnets and electronics

**Why:** the owner proposed USB-C on the adapter's top side with the cable leaving past the camera's bottom edge, a simple charger, low-profile compliant contacts below, and magnets glued on or sunk in holes, and asked for thoughts. The study is [p4-adapter-study.md](../custom-pcb/p4-adapter-study.md); nothing is drawn or bought.
**Constraints learned:**
- The magnets touching are the hard stop, so the gap between the boards is the adapter magnets' protrusion. No catalogue contact is as light as a third of the seated pull: six contacts push at least 2.3 N against about 3.9 N (3x1/3x1) or 4.8 N (3x1/3x2) estimated practical pull.
- A larger adapter magnet (4 or 5 mm) pulls less at contact than a matched 3 mm one and hardly centres.
- Friction leaves the adapter anywhere within about ±0.2–0.33 mm of the magnetic centre; with build errors the contacts can stand 0.35–0.6 mm off the dots against about 0.55 mm allowed. The magnets alone do not locate it.
- The firmware's HOLD latch (set at every reset) means a power cycle from the adapter does not reset a camera with a charged cell: automatic download needs a firmware rule.
- A ground-referenced ESD diode on the adapter's BOOT pin would join BAT+ to 3V3 when seated one row up.
**Rejected:**
- SMT pogo pins as the low-profile choice: the lowest work at 1.5–2.1 mm and are no lighter than spring fingers (0.39 N and up).
- Elastomer sheets (Shin-Etsu MT, Fujipoly W): about 0.1 mm of usable travel, no force data for a full 1.4 mm dot, and silicone residue on the visible back. Zebra strips (too stiff), Fuzz Buttons (custom quote, strands near the 0.3 mm holes), ball contacts (none under 3 mm).
- A blind milled pocket for the adapter magnets: ±0.1 mm or worse.
**Deferred (owner's choice):** spring fingers (Harwin S7231-45R / S7241-45R, 1.0 mm gap) with 3x2 adapter magnets, or flex pads on PORON foam with the force set by foam area; recessing the camera's magnets 0.25–0.35 mm so the adapter's nest (an assembly change that marks the visible back); the HOLD firmware rule. Measure one real magnet pair first.
**Evidence:** research run of December 3 (16 agents; each part's figures re-read from the maker's datasheet by a second agent; magnet model computed two independent ways and calibrated on supermagnete's published pulls).

## 2026-12-03  ESP32-P4 board: a MacroFab package beside the PCBWay one; the camera slot's corners R0.8

**Why:** the owner asked for a MacroFab files package. `tools/build_p4_macrofab.py` writes `hardware/beta/p4/macrofab/` from the finished board and the "macrofab" section of `fab-rules.json`; `tools/build_p4_all.py --fab` runs it after the PCBWay package. MacroFab's help centre could not be read (HTTP 503 and 403); the format was taken from MacroFab's own EDALibraries repository (Eagle CAM job `MF_4_Layer_V7.cam`, placement exporter `MF_Eagle_Placement.ulp`, `example.XYRS`) and its capability pages.
- **Slot corners R0.5 to R0.8.** MacroFab routes no inside corner under R0.8. R1.0 (the standard 2 mm cutter at PCBWay) was tried first: all three router runs left one 3.3 V pour island (R204.2) unjoined. R0.8 routed on the first run (125 of 125 nets, 220 vias, 23 of 23 supply checks). The board was rerouted as a whole, so the routing differs from the morning's; PCBWay now needs a 1.6 mm cutter, which its order note states.
- **Files as MacroFab's CAM job writes them:** plain RS-274X (no X2), its extensions (GTL, G2L, G3L, GBL, GTS, GBS, GTO, GBO, GTP, GBP, BOR), the outline on the copper layers only (on the masks it would draw a line of bare gold round the visible back), all holes in one metric Excellon file (.XLN) with plated and non-plated tools marked.
- **XYRS:** one row per footprint of the circuit; Populate 0 and no MPN for footprints that get no part, for those KiCad keeps out of placement files, and for the parts fitted by hand after delivery (RV501, RV502, SW101). U201, the Waveshare module, is consigned.
**Rejected:**
- R1.0 slot corners: the router could not finish (above).
- Keeping R0.5 and asking MacroFab for an exception: the radius costs nothing on the board, an exception costs a question and a risk.
- Uploading the KiCad 10 board file: MacroFab states support for KiCad 8.
- The outline on every layer, as the Eagle job does: on the matte-black back it would expose a gold line round the edge and the slot.
**Not solved (asked of MacroFab in MACROFAB-NOTES.txt, "confirm first"):** whether its 0.5 mm PTH drill-to-drill figure is wall to wall (16 pairs are under 0.5 mm, 15 of them different nets, the closest of those 0.46 mm wall to wall) or centre to centre (none under 0.65 mm); matte black on both faces (Production Class?); the board has no fiducials; stencil 0.08 mm for J301.
**Evidence:** the build of December 3 (R0.8): clean, first router run, 395.8 s; the MacroFab script's own checks (hole counts against the board, paste only for fitted parts, empty back legend, vias covered, contacts open on both faces).

## 2026-12-03  ESP32-P4 board: two fiducials, the MacroFab notes corrected, and the router is not repeatable

**Why:** an independent check of the MacroFab package (four reviewers, each finding re-measured by a second) found that MacroFab asks for at least two fiducials per board ("Fiducials are fun", MacroFab blog) and the board had none, and that several notes did not describe the files. The Gerbers and the drill file had no fault.
- **Fiducials:** `tools/mark_p4_fiducials.py` puts KiCad's `Fiducial_1mm_Mask2mm` (board-only, out of the parts list and the placement files) on the front ground pour after the board's name, like the name after routing, so the router never sees them. Two fit, 4 mm or more from the edge, about 45 mm apart on a diagonal; a third would make a triangle of 42 mm², too near a line to help.
- **Notes now match the files:** plated hole pairs under 0.5 mm wall to wall are counted with a tolerance (0.3 mm holes 0.8 mm apart are exactly 0.5 mm; float rounding had counted them as under); J301 keeps 0.17 mm mask dams and U602 has 0.05 mm ones (the note had said both rows were opened, which was PCBWay's instruction turned into a statement); the copper files' outline line also runs round the cut-out; the lettering's size is measured on its openings (18 x 5 mm, not the text boxes' 19 x 6); D501's size in gxb.XYRS no longer includes its lens hole; the assembly drawings in the MacroFab PDF show what MacroFab places, not what the circuit fits; J401 joins the parts to inspect; MacroFab has one design-rule table (3 mil), not Standard and Extended.
**Constraint learned:**
- **The router does not always give the same routing from the same files.** Two builds today from identical inputs (R0.8) took 396 and 486 s and gave 220 and 231 vias; their first two fresh attempts left the same nets over and the third did not. The comment in `tools/build_p4_all.py` that said two builds give the same routing is corrected; the cause is not found (Python's per-process string hashing is a candidate, not tested). So the R1.0 failure in the entry above was one build, not proof that R1.0 cannot route.
- The board kept is the second build: its copper is the reviewed one of December 2 but for 14 of 1727 tracks and vias, with the same supply figures, so the board report's routing figures of December 2 stand. The report had been updated to the first build's figures in commit ea87b6d3; that is undone.
- MacroFab's two placement references disagree: `example.XYRS` turns X-Size and Y-Size with the part, its Eagle exporter does not. gxb.XYRS follows the example; which the importer reads is asked first.
**Rejected:**
- Fiducials before the name: they took the only stretch of pour large enough for the lettering, and the name then found no place.
- Fiducials within 4 mm of the edge (the first try put two 2 mm from it): conveyor clamps and panel tabs (4 mm is an estimate; MacroFab gives no figure).
- Thickening the 0.12 mm legend lines to MacroFab's 0.127 mm minimum in the footprints: the notes ask them to thicken rather than drop, which changes nothing on the board.
**Not solved:** the router's variation between builds; 13 plated-hole pairs on different nets under 0.5 mm wall to wall (asked of MacroFab).
**Evidence:** build of December 3 with fiducials: clean, 125 of 125 nets, 231 vias, 23 of 23 supply checks, 4 accepted courtyard overlaps, schematic parity clean; the review run's findings in this session.

## 2026-12-03  Programming adapter: sense the contacts before arming

**Why:** the owner asked whether the adapter could keep every pin high-impedance or grounded and let software confirm the contacts before powering anything. Three runs designed and modelled it: the contact fingerprint, the adapter hardware and the firmware sequence. Two further runs checked them against the maker datasheets and the esptool sources. The result is "Sense before arming" in `docs/custom-pcb/p4-adapter-study.md`. The fingerprint model is kept in `docs/custom-pcb/adapter-fingerprint/`; its result files (about 110 MB) are not kept and are rebuilt by `run.py`.

**Constraints learned:**
- **Pins must stay high-impedance in both polarities.** Every adapter pin but GND must hold from −4.3 to +7.5 V against adapter ground. No part with a junction to adapter ground (a switched-off TPS2553 output, MCP73831 VBAT, an open-drain GPIO, a ground ESD diode) may sit directly on BAT+, 3V3 or BOOT. If one does, 36 reachable placements short the cell with nothing powered.
- **The ground outline and the magnet collars are contacts in a slip.** They are bare gold ground. `misfit()` in `tools/build_contacts_footprint.py` ignores the collars (one pitch right puts 3V3 and BOOT on a collar). Whether it should model them is open; it was not changed.
- **Tip radius 0.25 mm or less.** At 0.35 mm, a tip can bridge a dot to the outline, and on BAT+ that is a cell short no test can stop.
- **Program-mode slip margin.** After the first pin leaves its dot, 0.30 mm more upward travel reaches a reverse-polarity contact. That is too fast for firmware, so the hardware limits must bound it.
- **Turns break the straight-slide result.** The charger cannot overdrive 3V3 in a straight slide, but a 2.5° turn lets it, so a 3V3 over-voltage comparator with no CPU in the loop is required.
- **The voltage bands depend on the network.** They are valid only for the network they were derived on and must be re-derived on the drawn one.

**Rejected:**
- LM66100 as the charger's switch: its body diode conducts input to output when disabled.
- A plain N-FET BOOT driver, a BOOT pair driven from an MCU pin through a diode, and an open-drain GPIO on BOOT: each clamps the pin to ground when it goes negative.
- Feeding the camera's TPS2553 from VBUS: this was the first drawing, and it would put 5 V on the module's 3V3.
- RP2040 as the adapter MCU: 4 ADC inputs, and it needs a crystal.
- Plain DTR/RTS following: it loses esptool's download request; the request must be latched.

**Superseded if adopted:** the first study's CH340K, the two-transistor auto-program, the EN capacitor and the button wiring.

**Deferred to the owner:**
- strict all-six check;
- reject a hard-low BAT+;
- never power 3V3 unless asked;
- how a fault clears;
- nest the magnets, add a shroud, or accept the program-mode slip;
- the camera firmware's HOLD rule.

## 2026-12-04  ESP32-P4 board: silkscreen outlines widened to 0.15 mm, away from the pads

**Why:** 276 front-silkscreen outlines came from KiCad's own footprints at 0.12 mm, under PCBWay's 0.15 mm least line (`fab-rules.json`, "silkscreen line width"). The owner expects PCBWay to accept them, but to print them smudged. MacroFab's 0.127 mm limit brought this up; it is not new with MacroFab, which the owner has dropped. `widen_silk()` in `tools/build_p4_board.py` now runs at the start of `silkscreen()`.
**Rejected:**
- Widening each line about its centre: every edge comes 0.015 mm nearer its pad. On the December 3 board that put 141 lines under 0.1 mm from a pad opening, against 8 before.
- Leaving 0.12 mm.

Instead, a straight line moves away from the nearer pad by half the added width and loses as much at each end. A circle grows or shrinks by the same amount. Any line that would still come nearer a pad than 0.15 mm, or nearer than it was, stays as drawn.
**Measured on a copy of the December 3 board:**
- 263 outlines widened.
- Left thin: the three dots between U602's pad rows and Y301's arc.
- 438 pad openings: none has silk nearer than before.
- Six openings already had silk under 0.1 mm (C701 pad 1 touching, C305 pad 1 and four of U602's at 0.09 mm), and they are unchanged.
- KiCad's rule check is unchanged.
- No copper moves.

## 2026-12-04  A simple passive programming adapter (A1)

**Why:** the owner asked for "a very simple adapter pcb": pads for fingers on the back, a 1.27 mm SMD header on the top and two magnet holes. It is `tools/build_adapter_p4.py`, writing to `hardware/beta/adapter/`. It has no electronics; the USB adapter in the study stays a study.

**Constraints learned:**
- **The fingers lie across the rows.** The Harwin S7231-45R is 2.5 mm long and the dots are 2.2 mm apart, so the fingers cannot lie along a row. Each lies across, pointing away from the other row.
- **Each finger's stop pad needs its own track.** KiCad sees the stop pad as unconnected from the main pad, so a short tented track joins them.
- **The board is 1.0 mm thick so the magnets set the gap.** A 3 x 2 mm magnet flush with the top stands 1.0 mm proud of the bottom: the fingers' working height. The magnets are glued after soldering (N52 weakens above about 80 °C), on 1.0 mm shims, so the board's ±0.1 mm thickness tolerance does not reach the gap.

**Rejected:**
- The header over the fingers: its 6 mm of pads and the six vias do not fit there. The board instead reaches 2.1 mm past the camera's bottom edge.
- Pin labels under the header: there is no room at 1.27 mm pitch and PCBWay's 0.8 mm least text. The legend is beside the header, and the name is on the bottom.

**Not chosen:** J1's part number.

## 2026-12-04  Adapter A1: header centred, a label in line with each pin

**Why:** the owner asked for the header to be centred between the magnet holes and for each pin's label to sit in line with that pin. The board grows from 13.4 to 14.7 mm and now reaches 3.4 mm past the camera's bottom edge.

**Constraints learned:**
- **Labels go in the free slots.** The header's pads alternate above and below its centre line, so the only free place in line with a pin is the slot on the other side of the line. For GND, TX and BOOT that slot is where their tracks ran. They now stay on the bottom and come up through a via just beyond their pads, and the bottom row's three vias beside the fingers are gone.
- **Tracks step across at 45°.** They reach the pins 1.1 mm apart while the pins are 1.27 mm apart. Steps at one height overlapped: TX's and RX's came within 0.09 mm, and RX's and BOOT's crossed.

**Removed:** the header footprint's own silkscreen outline, which crossed the labels; a "1" marks pin 1. Also the pin legend beside the header.

## 2026-12-04  Adapter A1: fixes from an independent check

**Constraints learned:**
- **Labels ran under the header's body.** The M50's body is 2.10 mm deep, so the labels now start 1.45 mm from the centre line and run outward. To fit, the glyphs are 0.65 mm wide at the 0.8 mm height. BAT+ and BOOT had ended 0.07 mm from their own pads' mask openings; now every label is at least 0.38 mm from any opening.
- **The silk clearance lives only in the project file.** Without a `.kicad_pro`, KiCad's check ran with 0 mm silk clearance. `pcbnew.SaveBoard` writes the project only for a board loaded from disk. In the generator's own process, where a project is already open, it writes nothing. So the generator now writes the project from a second process.
- **The magnet jig must not bear on the fingers.** Soldered fingers (1.28–1.48 mm free) hold the board up off 1.0 mm shims. The jig needs a relief pocket under them.
- **Soldering order.** A hot plate can do only the first side, and an iron cannot reach a finger's pads under its body. So the order is: fingers on the hot plate first, then the header by iron or hot air, then the magnets, cold.

**Rejected:**
- **Gluing the magnets flush with the top face** (the BOM's and docstring's old wording). It adds the board's and the magnet's tolerances, about ±0.2 mm, to the gap. The jig sets the protrusion from the bottom face.
- **Pin labels at 0.6 mm**, below PCBWay's 0.8 mm least height.

**Chosen:**
- J1 is Harwin M50-3630642 (verified against the footprint).
- Mask openings are 0.05 mm beyond the pads.

**Deferred to the owner:** the header is not polarised, and a reversed plug puts the supply's 3V3 on the camera's GND (and BOOT on BAT+). The choices are to keep the order and mark or key the plug, or to re-route to an order that survives reversal, such as GND, BAT+, TX, 3V3, RX, BOOT.

## 2026-12-04  MacroFab dropped

**Why:** MacroFab's review returned more than 50 rule findings, and its price and lead time were not worth fixing them. The owner will build the boards by hand from PCBWay bare boards.

**Removed:** the MacroFab step from `tools/build_p4_all.py --fab`. `tools/build_p4_macrofab.py` and `hardware/beta/p4/macrofab/` stay for now. The two board changes made for MacroFab are still under review: the camera slot's inside corners went from R0.5 to R0.8, and two fiducials were added.

## 2026-12-04  MacroFab work shelved; silkscreen widened on the routed board

**Why:** an audit of the four MacroFab commits (560e3021, ea87b6d3, 0c4b3b73, 9b5ac06f) against the last PCBWay-only board (f48d2b2a) found that the board in git differs from f48d2b2a in only four ways:
- the slot's inside corners (R0.8 instead of R0.5);
- 14 of 1727 tracks and vias;
- the two fiducials;
- a drawing-layer label.

Both boards route all nets. Their supply figures and rule-check results are the same.

**Chosen (the owner may still revert):**
- **The current board is kept, R0.8 and fiducials included.** Either corner radius needs a "special" cutter at PCBWay, and PCBWay states no extra charge for milling. Going back to R0.5 means restoring f48d2b2a's board, DRC and route report, and fab/ together, with SLOT_CORNER_R set to 0.5 in the same change. That brings no reroute, but it does undo the fiducials and the silkscreen pass below until `--finish` is run again.
- **The fiducials stay.** They are harmless for hand assembly and kept for a machine assembler later.
- **Pulled forward from the MacroFab work:**
  - the assembly drawings' uncut legend;
  - the board name's size measured from its mask openings;
  - the order note's cutter worked out from the corner radius;
  - the corrected comment on router determinism.

**Removed:**
- `tools/build_p4_macrofab.py`, `hardware/beta/p4/macrofab/` and the `macrofab` section of `fab-rules.json`. Their last working state is commit 9b5ac06f.
- The `placed`/`by` arguments of `build_p4_fab.assembly()`, which only the MacroFab script used.
- MacroFab as the reason for R0.8 and the fiducials in the code and docs. The 1.6 mm cutter is back in the unverified prices.

**Constraint learned:** `widen_silk` (43bb675f) ran in `build_p4_board.silkscreen()`, before routing. So it could reach the board only through a full rebuild, and the router is not repeatable. It now runs after routing, in `tools/widen_p4_silk.py`, like the name and the fiducials. `build_p4_all.py --finish [--fab]` checks the board in git and writes its fabrication files without routing.
- On the current board it widened 263 outlines. Copper, mask, paste, outline and drill files came out identical apart from their dates.
- KiCad's rule check now adds 123 "differs from library" notices, one per footprint touched.
- Still at 0.12 mm: U602's three dots and Y301's arc, which a wider line would bring nearer a pad, and nine filled marks.

**Rejected:**
- **R1.0 corners** for PCBWay's standard 2.0 mm cutter. Larger corners only add board inside the slot, so they would need no reroute. But they cost the camera head more slide, and PCBWay charges nothing for the special cutter.
- **A sentence in the order note asking PCBWay to thicken 0.12 mm lines.** It invites centred widening, which brings silk nearer the pads.

**Found, not changed:**
- **Two GND vias at (128.85, 59.5) and (128.85, 60.15) leave a 0.05 mm gap between their pads on In2.** They are on the same net, so KiCad does not flag it. It predates the MacroFab work. PCBWay may query it or merge the pads, and either is harmless.
- **Neither router seed nor reroute was used today.**

## 2026-12-04  Corrections after an independent check of the silk pass, the shelving and adapter A1

**Evidence:** an independent check of commits 5c11597e, 5bc80722 and 92ee64ee: five checkers, each problem re-measured by a sceptic. Also the `python3 tools/build_p4_all.py --finish --fab` and `python3 tools/build_adapter_p4.py` runs of this date. All coordinates below are in KiCad page coordinates (mm).

**Constraints learned (they correct the entries above):**
- **The silk guard protected only each line's nearest pad opening.** 97 other openings came up to 0.03 mm nearer; the nearest is now 0.25 mm. Lines also moved toward neighbouring silk: C603's and C604's facing outlines went from 0.17 to 0.11 mm apart, under PCBWay's "keep legend elements 5 mil apart".
  - `widen_silk` now refuses a move if any opening within reach ends nearer than before and under 0.15 mm, or any other front silkscreen (outlines, references, marks) ends nearer than before and under 0.127 mm. It tries the other side before giving up.
  - It now repeats until nothing changes, so a second run finds nothing. A line refused next to a thin neighbour can pass once that neighbour is wide. Each accepted step keeps every distance at least min(before, limit), so the result holds against the original board.
  - A one-off check against 92ee64ee~1 found no violation.
  - 258 outlines are widened, not 263. One line each at C303, C603 and R302 is now kept thin.
- **`PCB_SHAPE.GetStart()` returns a live reference.** A "restored" line had kept its moved ends. This did not show before, because the lines it then refused (U602's zero-length dots) never moved.
- **`build_p4_fab.py` now runs the pass again in memory and stops if it would widen anything.** Before, the report called the 0.15 mm outlines a fab check, but nothing checked them.
- **`--finish` does not place fiducials.** On a board restored from f48d2b2a, run `tools/mark_p4_fiducials.py --in-place` first if they are wanted.
- **The 123 library items are KiCad warnings, not "notices".** The DRC has 4 errors and 125 warnings.
- **The special cutter's price is not stated by PCBWay.** It says only that milling in general needs no additional charge, and the board report now says so. The cutter is back in "unverified".
- **The adapter's "every label at least 0.38 mm from any opening" means the six pin names.** The "1" and the pole marks are 0.32–0.37 mm away.

**Changed for adapter A1:**
- **The README states the force figures as scaled from Harwin's minimum force.** Neither figure is a ceiling.
- **The jig pocket is now at least 1.0 mm deep, and the header-soldering spacers at least 2 mm.** The old 0.6 mm and 1.5 mm left 0.02–0.07 mm once a 1.48 mm finger's joint is counted.
- **The reversal-safe order now lists both its costs:** a re-route, and 3V3 two pins from BAT+.
- **The generator checks silk-to-opening itself (0.15 mm).** KiCad's silk-to-mask check allows zero.
- **The project file now sets PCBWay's least text, 0.8 mm high and 0.15 mm thick.** Two planted faults, a label on a pad and 0.1 mm text, both fail the build.

**Changed in the P4 docs:** the board report, `fab-rules.json` (bought-separately rows, assembly step 9) and ASSEMBLY-NOTES now point to A1 while the full adapter is not designed. The 3 x 1 mm magnets are for boards only; A1 takes 3 x 2 mm magnets.

## 2026-12-04  Owner decisions: adapter pin order kept, slot corners R0.8 kept

**Evidence:** the owner, December 4: "keep the pin order, i'll mark the plug. slot coners are fine."

**Chosen:**
- **Adapter A1 keeps the header order GND, BAT+, TX, RX, BOOT, 3V3, and the owner marks the plug.**
- **The camera slot keeps its R0.8 inside corners (1.6 mm cutter), and the fiducials stay with that board.**

**Rejected:**
- The reversal-safe order GND, BAT+, TX, 3V3, RX, BOOT.
- Going back to f48d2b2a's R0.5 board.

## 2026-12-04  Pre-order review: "x10" at TP104, assembly and doc fixes

**Evidence:** a pre-order readiness review, run with six lenses, with each item re-checked by a sceptic. Also the `--finish --fab` run of this date: copper, mask, paste, outline, drill and back silkscreen are unchanged; only the front silkscreen changed.

**Chosen:**
- **"x10" above TP104**, the latch P-FET's gate: a 1 MΩ probe there can turn the FET on (power.json asked for the mark).
  - It is printed after routing by `tools/widen_p4_silk.py`, 1.5 mm above the pad, at 0.8 mm text.
  - ASSEMBLY-NOTES (handling) says what it means.

**Rejected:**
- **"x10 PROBE" or "x10 ONLY".** No place for them leaves TP104 clearly the nearest pad: TP101 is 2.2 mm away. "x10" is the longest text that does.

**Constraints learned:**
- **The camera plug (8.0 mm) is wider than the slot (7.1 mm).** It passes edge-on along the slot's 9.2 mm length, with the module turned a quarter turn. This is now in the assembly steps; it has not been tried.
- **The thin silk at U602 is four dots and one 0.3 mm line**, not three dots as written above.

**Changed (text only):**
- `sd.json`: the socket meter check is before ordering if a socket is to hand, else on the first bare board.
- `build_microsd_footprint.py`: its docstring now says the Molex drawing is stored.
- Board report: the adapter's hold figures include A1's. "Still owed" now names only the full USB adapter.
- A1's README: the PCBWay table gains the size, board type, material and copper rows.

**Deferred (not before the order):**
- `control-cluster.json` and the board's User.Drawings dimension still draw the LED hole at 12.1 mm; the LED sits at 12.6 mm. Neither is in the Gerbers.
- AE701 in the parts list.
- The 0.05 mm gap between two GND via pads on In2.
- U201's silk at C701.

**Still owed before ordering (owner):**
- Check J301's orientation with a camera module.
- A yes or no on the decisions-table rows that touch copper: the contact order, INT1 left unconnected, and the radio chip's test pads removed.
- Whether U201's stencil openings stay.

## 2026-12-04: J301 orientation, a second source from ST's adapter board

**Evidence:**
- **ST's photograph of the module mounted on its adapter**, STEVAL-CAM-M0I (PCB4280D), in DB5264 p.2. The flex runs straight from J2 to the head, with no fold and the lens up. Here the flex leaves J301 toward the lens opening and the lens looks out of the parts side, so the head side of ST's J2 corresponds to the opening side of J301.
- **ST's product photo of the bare adapter**, sent by the owner. It is not stored, because it is ST's image, and at 1000 px it gives about 6 px per pin.
- **Three readers looked at it independently**, with different methods, without being told the expected answer. All three said the even row is on the head side, with confidence 0.7, 0.7 and 0.85. What they saw:
  - On the head-side row, each pad drops to its own via. The vias include three paired groups over the columns where pins 10/12, 16/18 and 22/24 would sit.
  - The CSI pairs reach J1's pins 14-21 through three via pairs, not by top-layer tracks from J2.
  - The row on the J1 side carries an evenly spaced single-ended bus that runs toward the GPIO3-5 test pads and J1's low-numbered end.
  - At the place of the two NC pins (19, 21) no track shows.
  - The devil's-advocate reader also placed pin 1 at the left end of the J1-side row, seen from the top with the head up. Turned half a turn, that is J301's pad 1: the right end of the row farther from the opening, in front view.

**Constraint learned:** the footprint now rests on two independent ST sources:
- the printed numbers and flex copper of the module (November 30);
- the routing of ST's own adapter (this entry).

**Unchanged:** the direct test is still a module laid on a 1:1 print. It is recorded as still owed in the board report and in camera.json open[0]. That text was left as it is because the schematic generator prints it on the sheet, and the sheet should not be regenerated just before the order.

**Owner, December 4**, on the pre-order list (decisions-table rows that touch copper, test pads, U201's stencil openings, the stencil thickness): "everything looks fine", apart from the J301 question answered here.

## 2026-12-04: camera fit in the slot (reach, slide, width), checked against ST's figures

**Evidence:**
- Fact-finders measured three sources:
  - the routed board, with pcbnew;
  - the module, from ST's DB5264 table and its two photographs, scaled by the plug's 0.35 mm pitch (170 px/mm) and by the 12.4 mm overall length;
  - the repository's own statements.
- Three analysts then worked independently: a side-section model, a worst-case stack, and a refuter. They agreed on every verdict.
- Nothing was measured on a real module.

**Constraints learned:**
- **The free flex is shorter than this file has said.**
  - It is about 2.4 mm (range 2.1 to 2.7) from the head's back-plate edge to the stiffener edge. ST's figures give 12.4 - 6.5 - 3.4 = 2.5.
  - The figure of "roughly 3 mm" (November 26 and 30 above) was an overestimate.
  - The stiffener is rigid, 3.4 mm long, centred on the plug, and on the lens face. Its near edge therefore sits 0.60 mm back over the board from the slot edge (J301's centre is 2.30 mm from the edge).
- **The flex leaves the head at its base**, one back-plate thickness above the back face. With the head flush, it climbs about 2.05 mm (range 1.75 to 2.37 over board, mated-height and plate tolerances).
- **Reach with a flush head: expected to fail.**
  - Free flex needed: about 2.55 mm creased and about 2.7 mm with 0.5 mm bends at the nominal 0.9 mm gap.
  - The hard floor, wherever J301 or the head sits, is the climb + (pi - 2) x bend radius.
  - Moving J301 cannot beat that floor, and the 0.92 mm strip limit (camera.json) forbids it without a reroute.
- **Slide.**
  - Away from J301 there is 1.62 to 1.8 mm, enough to take up any flex up to about 3.8 mm.
  - Toward J301 the slide recovers at most about 0.2 mm of path. Below a gap of about r + 0.06 it presses the flex on the routed edge.
  - The R0.8 corners stand about 0.13 mm into the gap at the flex's edges; the free flex is 6.36 mm wide.
- **Width.**
  - The head's photographed envelope is 6.5 mm body, 6.58 mm flex rim, and 6.66 mm over two flex tabs at mid-side.
  - The slot is 7.10 mm (6.90 mm at -0.2 mm), so the head fits in every computed case. The worst is 0.13 mm in total, at the tabs, which are flex.
  - The plug end (8.0 mm, about 0.8 mm thick) passes edge-on along the 9.2 mm length with 0.5 mm or more at each end.

**Chosen (proposal for the owner, no board change):**
- If the measured free flex is under about 2.9 mm, pot the head raised toward the parts side by about 0.5 to 0.8 mm.
- This leaves a shallow pocket on the back face, which the potting fills.

**Rejected:**
- **Moving J301 toward the slot.** It gains about 0.1 mm and needs a reroute.
- **Widening the slot.** The copper is 0.31 mm from both long edges.
- **A 1.0 or 1.2 mm board.** It takes its saving straight off the climb, but it changes the stack-up the CSI widths were sized for.

**Owed (owner, before ordering if possible):**
- Calipers on the module: the free flex length, and the width over the side tabs (it must be 6.85 mm or less).
- The scrap-board mock-up described in the reply of this date.

## 2026-12-04: making the camera flex reach with the head flush (no physical test before the order)

The owner can test nothing before ordering, and wants the camera thin, so raising the head is a last resort. The owner asked whether moving J301 nearer the slot would fix the flex path.

**Evidence:**
- Four analyses, run independently: a shortest-path model of the flex (Dubins paths with contacts, cross-checked by a second solver), what a J301 move costs on a copy of the board, PCBWay's thinner stack-ups, and other ideas.
- Two judges then reviewed them, one pragmatic and one sceptical, re-running the decisive numbers.
- PCBWay's laminated-structure page was read on this date: structures 1, 17, 23 and 29.

**Constraints learned:**
- **The climb sets the reach, not the gap.**
  - The free flex needed cannot fall below the climb + (pi - 2) x bend radius, where the climb is t + 0.6 - plate, about 2.05 mm on 1.6 mm. That floor holds wherever J301 sits.
  - At a 0.5 mm bend, today's position needs 2.68 to 2.75 mm. The best J301 position needs 2.62 mm. Both are against about 2.4 mm of flex (range 2.1 to 2.7).
  - At a 0.75 mm bend, today's position is already the optimum.
- **Moving the slot edge toward J301 can only go 0.2 mm (0.225 at most) without a new fan-out.**
  - It needs 4/4 mil tracks in the strip. At a 0.5 mm bend it gains 0.02 to 0.06 mm.
  - 0.3 mm needs a new fan-out with a lane remap and a clock P/N swap.
  - 0.6 mm or more cannot be routed on this stack-up.
  - Letting the stiffener overhang the slot gains 0.01 mm or less.
- **PCBWay's thinner four-layer structures keep the same outer prepreg.** At 1.2, 1.0 and 0.8 mm (structures 17, 23 and 29, 1 oz / 1 oz / 70 %), the layer under F.Cu is the same 7628 RC46 %, 0.1855 mm pressed, as today's 1.6 mm structure 1. Only the core changes: 1.03 becomes 0.63, 0.43 or 0.23 mm.
  - **So the CSI pairs and the 50 ohm feed, all on F.Cu over In1, keep their impedance.** The "Rejected" line in the entry above ("it changes the stack-up the CSI widths were sized for") was wrong.
  - Only In2 tracks change: slow camera control, the 12 MHz clock and the card lines, by 3 to 16 %.
  - The 2 oz-outer structures switch prepreg and are not to be picked.
- **A thinner board needs no reroute and no copper change.** On a scratch copy with only the thickness and core changed, every Gerber and drill file exported identical apart from its date, and DRC was identical.
- **Flex needed with the head flush and today's J301, at a 0.5 mm bend:**

  | Board | Nominal | Worst stack |
  |---|---|---|
  | 1.2 mm | about 2.3 | about 2.5 |
  | 1.0 mm | 2.15 to 2.24 | 2.33 to 2.49 (models differ) |
  | 0.8 mm | about 1.95 to 2.02 | 2.13 to 2.27 |

  The worst stack is t +10 %, mated height 0.7, a thin plate and a thick flex.
- **The finished camera gets thinner, not thicker.** At 1.6 mm the P4 module (3.30 mm) sets the stack at about 4.9 to 4.96 mm, above the flush head's 4.68. At 1.0 mm the head becomes the limit, about 0.23 to 0.28 mm thinner overall, and more wherever the cell pack's 3.8 mm maximum sets the height.
- **Other effects of 1.0 mm:**
  - The printed antenna moves to TI's AN043 reference thickness (1.0 mm FR-4, antenna.json).
  - The 1 mm magnets sit within +/-0.1 of flush on both faces.
  - Adapter A1 is unaffected.
  - Stiffness is about 0.24x (t^3, not quantified further).

**Rejected:**
- **Moving J301, or the slot's near edge, toward the slot.** The gain is under the uncertainty in the flex length, and it costs fan-out work.
- **A notch, chamfer or pocket at the slot edge.** These are the same as moving the edge, or no use.
- **A lower Hirose mate.** BM28 has one stacking height, 0.6 mm.
- **Mounting J301 on the back, or rotating the module.**

**Deferred (owner):** which board thickness or thicknesses to order. The proposal is 1.0 mm, with a 0.8 mm (or 1.6 mm) item in the same order as a hedge. Nothing is changed until the owner decides.

## 2026-12-07: PCBWay's engineering question on the stencil

The boards are ordered. PCBWay asked whether to add stencil openings for pads it had circled on the front: pads that have no opening in `gxb-F_Paste.gbr`.

**Evidence:** each circled group was matched to its footprint with pcbnew, and the paste Gerber's component attributes were compared with the board.
- The paste Gerber has openings for 80 parts, and none for any unfitted footprint.
- The only fitted footprints without openings are RV501, RV502, SW101 (soldered by hand), J101 (a wire pad) and the two fiducials.

**The circled pads are:**
- **Soldered by hand:** the dials RV501 and RV502 (five terminals and two lugs each) and the shutter switch SW101.
- **Not fitted:**
  - D101;
  - the alternative regulator U103 with L102, C111 to C114, R115 and R116;
  - C314;
  - R307 and LK301;
  - U402 and C405;
  - R413;
  - C701 and C702.

**Chosen:** answer no. The stencil is cut as the paste file is, with no added openings.

**Rejected:** adding the openings. Paste on unfitted pads leaves solder with no part to take it up. U402's lands are 0.2 mm wide at 0.5 mm pitch on the card's data lines, where a bridge would short them.

## 2026-12-07: DigiKey upload file for the P4 board

**Chosen:** `tools/build_p4_fab.py` writes `fab/gxb-digikey-kit.csv` (and `--kit-only` writes just that) from the circuit files and `fab-rules.json` "digikey_kit", in the four columns of the frozen STM32 kit. Fitted lines take the parts list's order quantities. Each unfitted footprint with a part number is its own ALT line sized for three boards, so the owner's "include the alt parts in case we need them" can be undone by deleting the ALT lines. Added by hand: the camera module, the A1 adapter's Harwin fingers and header (two adapters), the optional 1.2 mm coil for L101's pads, and a 10 pF C0G part for C405.

**Constraint:** C405's GRM1555C1H100JA01D is picked for the kit only; sd.json still gives C405 no part number, and the generated parts list is unchanged. Three boards' worth of alternates is a guess, not the owner's figure.

**Left out:** the Waveshare module and the Grepow cell (not DigiKey parts as far as known; not checked online), the C701/C702 tuning values (unknown until measured), and everything in the parts list's BOUGHT SEPARATELY section except the camera module and the adapter's DigiKey parts. Stock, prices and DigiKey's own part numbers were not checked.

## 2026-12-07: DigiKey upload file, after a second check

**Learned:** the Grepow cell is a DigiKey Marketplace item (15285146) and the owner chose on November 25 to buy it from DigiKey (docs/power/NOTES.md), so the earlier entry's "not DigiKey parts as far as known" was wrong for the cell. It is now a fitted line in the kit; only the Waveshare module is left out.

**Chosen:** ALT lines added for alternates that fit this board's pads, all named by the frozen STM32 parts list and none rechecked for this board: TDK TFM201610ALM-R47MTAA (coil), onsemi FDN306P (Q101, guaranteed at 1.8 V gate drive only), onsemi NTR3C21NZT1G (Q102), RV-3032-C7 -TA-QA (U601), TPS62826DMQR (U103).

**Rejected:** ALT lines for alternates that need another footprint (NCP115CMX120TCG and NCP115CMX280TCG in XDFN4, Molex 104031-0811, Würth 156125M173000) or have no part number (the alternate values in the circuit notes). The kit's .txt lists them.

**Constraint:** power.json's open items still say R115 "is not ordered"; the kit now orders it as an ALT line. The circuit file is left alone because its open items are printed on the schematic.

## 2026-12-07: DigiKey upload file is for one camera

**Chosen (owner):** "make the kit file be parts for a single camera. No adapter, no extras." `gxb-digikey-kit.csv` now lists each fitted part with a part number at its count on one board, with no spares, plus one camera module. The Waveshare module is still left out (bought from Waveshare).

**Removed:** the ALT lines (unfitted footprints' parts and the same-footprint alternates named in the two entries above), the adapter A1's fingers and header, the 10 pF part picked for C405, and the ten-board quantities with spares. Those quantities stay in `gxb-bom.csv`; the alternates stay recorded in the entries above.

**Kept on my reading:** the camera module, as one camera needs it; drop its line if it is bought elsewhere.

## 2026-12-07: DigiKey upload file for one adapter A1

**Chosen (owner):** a kit file for a single adapter. `tools/build_adapter_p4.py` writes `hardware/beta/adapter/fab/gxa-digikey-kit.csv` with every build, and `--kit-only` writes just that file without rebuilding the board: six Harwin S7231-45R and one Harwin M50-3630642, no spares, in the camera kit's four columns.

**Left out:** the two 3 x 2 mm NdFeB magnets (supermagnete S-03-02-N or similar), not a DigiKey part as far as known; not checked online. The A1 part numbers were confirmed on DigiKey's pages by the second check earlier today; stock was not checked.

## 2026-12-08: E-Switch TS0101F020P compared with the Omron shutter switch

**Why:** the owner found the Omron D2MQ-4L-105-1 out of stock and asked how the E-Switch TS0101F020P differs. No choice is made here.

**Learned, from E-Switch drawing Q980000 rev D against Omron's sheet:** the case, the two holes and the terminal places are the same (8.2 x 2.7 mm, terminals 1.6 mm from the pivot side at 2.5 mm pitch, C, NO, NC from the pivot side), so it lands on SW101's pads as they are; its terminals are 1.2 x 0.5 mm and 3.1 mm long against 0.8 x 0.6 and 3.4. Two things differ that matter. (1) Its operating point is 6.7 +/-0.5 mm from the hole line against 7.1 +/-0.5. SW101's place puts the board edge 6.2 mm above the hole line, so a lowest-tolerance part would snap only with the lever level with the edge, where the Omron's worst case snaps 0.4 mm above it. E-Switch gives no free position and no overtravel. (2) E-Switch's product page says silver contacts and no source gives a minimum load; the owner chose the Omron's gold contacts on November 26 because the start circuit switches very little, and rejected the silver D2MQ-4L-1 for that reason.

**Constraint if it is used:** solder it about 0.4 mm nearer the board edge than the outline, which puts its operating point where the Omron's is. The pads allow it: the 3.1 mm terminals then end at the pads' far end with no trimming. Not checked on a drawing or with a part.

**Evidence:** `datasheets/controls/ESwitch_TS0101F020P_drawing.pdf` and `ESwitch_TS_series_datasheet.pdf` (fetched December 8); `datasheets/controls/Omron_D2MQ_datasheet.pdf`; `tools/build_shutter_footprint.py`. The silver contact material is from E-Switch's product page, not from either stored document. Nothing measured.

## 2026-12-08: Shutter switch is the E-Switch TS0101F020P

**Chosen (owner):** "lets go with the replacement switch", after the comparison in the entry above: the Omron D2MQ-4L-105-1 is out of stock at DigiKey. SW101 is now E-Switch TS0101F020P in power.json, the schematic, the board's fields, the parts list and the DigiKey kit.

**Unchanged:** the footprint (`GXB:OMRON_D2MQ-4L-105-1_Flat`, still named and outlined for the Omron part), every pad, all copper. The Gerbers and drill files written after the change are the same as before but for their dates (compared file by file).

**Constraint:** fit it about 0.4 mm nearer the board edge than the drawn outline (ASSEMBLY-NOTES, step 7). Silver contacts in a circuit that switches very little: gold was chosen on November 26 for that reason, so missed starts on the first boards point here first.

**Learned:** a text-only change of part reaches the board without a new routing through the new `tools/sync_p4_fields.py` (it sets the footprints' Value, MPN, Manufacturer, Datasheet and Notes from the circuit files and refuses if a footprint or a net differs), then `build_p4_schematic.py` and `build_p4_all.py --finish --fab`. The schematic parity check stays clean that way.

## 2026-12-08: Nine passives swapped for parts DigiKey has in stock

**Why:** the owner found many of the commodity passives out of stock at DigiKey and asked for the recommended replacement of each. Every kit line's DigiKey page was read on December 8 and each proposed replacement was checked by a second reader told to refute it. The pages were read through the page-fetch tool, which summarises them: no browser on the owner's computer was linked to the session, and DigiKey's bot check refused the session's own browser. Stock figures are that day's and were not seen as raw page text.

**Chosen** (same value, tolerance, voltage, dielectric and case in every line; fitted and unfitted positions alike):

| Was (0 in stock, or 3) | Now | Difference |
|---|---|---|
| GRM155R71C224KA12D, 220 nF | Samsung CL05B224KO5NNND | other maker; DigiKey's listed equivalent of its Direct substitute |
| GRM155R71H223KA12D, 22 nF | Murata GRM155R71H223KA12J | reel code only |
| GRM188R61A106KE69D, 10 uF (no longer carried by DigiKey) | Yageo CC0603KRX5R6BB106 | other maker; 0.8 +/-0.2 mm thick against 0.8 +/-0.15 |
| GRM188R60J226MEA0D, 22 uF | Murata GRM188R60J226ME15D | Murata's other design code, DigiKey "Parametric Equivalent" |
| GRM155R71C104KA88D, 100 nF | Murata GRM155R71C104KA88J | reel code only |
| GRM155R61E105KA12D, 1 uF | Taiyo Yuden MSAST105SB5105KFNA01 | other maker; same 0.5 +/-0.05 mm |
| RC0402FR-0747KL | Yageo RC0402FR-1347KL | reel code only |
| RC0402FR-0722KL | Yageo RC0402FR-1322KL | reel code only |
| RC0402JR-070RL, 0 ohm | Yageo RC0402FR-070RL | tolerance letter of a jumper |

**Rejected:** Samsung CL05A105KA5NQNC for the 1 uF (0.5 +/-0.10 mm by Samsung's own page, where DigiKey says 0.55 mm max; 1.5 million in stock, the fallback if the Taiyo Yuden part runs out). Waiting for the Murata parts: several are due back within weeks, the 22 uF not until April 2027.

**Constraint accepted:** the second reader rejected the Yageo 10 uF for being up to 0.05 mm taller than the Murata part; no 10 uF 10 V 0603 of 0.95 mm or less was in stock from any listed maker. It is taken anyway: the 22 uF parts beside it are 1.00 mm max and nothing on the board limits a 0603's height. Capacitance under DC bias differs by maker and was not compared for the 10 uF, 22 uF, 1 uF or 220 nF parts: the regulator's and the LDOs' capacitors and the latch's C101 are the places to look if a rail or the start behaves oddly.

**Not changed, and out of stock at DigiKey the same day:** SI2333DDS-T1-GE3 (Q101; 3,000 expected February 1, 2027), SI2312CDS-T1-GE3 (Q102; expected December 28), LIS2DW12TR (U602; expected December 28). The -BE3 codes of both FETs are at 0 too, as is NTR3C21NZT1G, the frozen list's alternate for Q102; FDN306P's stock could not be read. These need the owner's choice. Thin: the camera module (23) and the cell (53, Marketplace).

**How it was applied:** the part numbers in the circuit files, then `build_p4_schematic.py`, `sync_p4_fields.py --in-place` and `build_p4_all.py --finish --fab`. No copper changed; the Gerbers and drill files are the same but for their dates.

## 2026-12-08: Q101 and Q102 replaced by parts DigiKey has in stock; accelerometer left off this run

**Why:** the owner orders today for five kits. SI2333DDS-T1-GE3 and SI2312CDS-T1-GE3 were both at 0, the first until February 2027. The owner asked for replacements that fit the existing pads and are in stock, and allowed the accelerometer (U602, LIS2DW12TR, also at 0) to be left off this run: it stays in the circuit and the parts list, and is only kept out of the DigiKey kit.

**Chosen:** Q101 Vishay SI2305CDS-T1-GE3; Q102 onsemi NTR4003NT1G. Both SOT-23 with pin 1 gate, 2 source, 3 drain, read from each maker's drawing. No copper changed; the Gerbers and drill files are the same but for their dates.

| | Was | Now |
|---|---|---|
| Q101 drain rating | -12 V | -8 V |
| Q101 threshold | -0.4 to -1.0 V | the same |
| Q101 on-resistance, max | 28 mohm at 4.5 V, 40 at 2.5 V, 63 at 1.8 V, 150 at 1.5 V | 35, 48, 65; no 1.5 V row |
| Q101 leakage | 1 uA, 10 uA at 55 C; gate 100 nA | the same |
| Q102 threshold | 0.45 to 1.0 V | 0.8 to 1.4 V |
| Q102 on-resistance, max | 36 mohm at 2.5 V | 2 ohm at 2.5 V |
| Q102 drain leakage, max | 1 uA at 25 C, 10 uA at 70 C | 1 uA at 25 C; no hot limit, typical curve only |
| Q102 gate | no protection, 100 nA | protected against static, 1 uA |

**Why these two:** the SI2305CDS is the same maker's part in the same package drawing (Vishay document 71196) with the same threshold and leakage limits and the lowest resistance of the P-FETs in stock. Q102 carries under 0.1 mA from a 3.3 V pin with a 10 k pull-down, so a small-signal part does the job; its higher threshold and small die leave more room between its off leakage through R101 (1 uA x 47 k = 47 mV) and Q101's 0.4 V minimum threshold than the power FETs offered.

**Constraints:**
- Nothing above about 8 V may reach the CELL or CHARGE pads; a single-cell charger's 4.2 V is fine. D101, the 5.5 V clamp position across the charge pads, is unfitted.
- With no 1.5 V row, the guaranteed window with the shutter held and no HOLD is about 0.18 s at a 3.0 V cell (2.47 V on the gate decaying with 0.57 s to 1.8 V). The hardware study already counted full drive as ending at 0.17 s, so its conclusions stand.
- The NTR4003N suits only this position on this board. It has no on-resistance figure below 2.5 V of gate drive and would be wrong for a 1.8 V pin.
- Q102's leakage when hot is not bounded by its datasheet. The SI2312CDS's limit was no help either: 10 uA x 47 k is 0.47 V, above Q101's minimum threshold.

**Rejected for Q101** (all in stock, all fit, each read twice): Diodes DMG3415U-7 (the maker marks it not for new designs); onsemi FDN306P (threshold up to 1.5 V; it is the frozen list's own alternate and the next choice if the 8 V rating is not wanted: 12 V, 40/50/80 mohm); Taiwan Semiconductor TSM500P02CX RFG (lead span 2.6 to 3.0 mm, wider than the standard outline; 50/65/85 mohm); Diodes DMP2045U-7 (20 V, 45/58/90 mohm, gate leakage 10 uA); Diodes DMP2305U-7 (60/90/113 mohm).

**Rejected for Q102:** Vishay SI2302CDS-T1-GE3 (the nearest relative of the original and equally usable; threshold as low as 0.40 V and a hot leakage limit of 15 uA, which is 0.7 V across R101); Infineon IRLML6244TRPBF (leakage limit 150 uA at 125 C); onsemi NTR4501NT1G (1.5 uA at 25 C).

**How it was checked:** one reader proposed each part from its DigiKey page and datasheet and a second, told to refute it, read both again. Stock was read on December 8 through the page-fetch tool, which summarises pages: SI2305CDS-T1-GE3 about 63,800, NTR4003NT1G about 174,800. The two datasheets are stored in `datasheets/discretes/`.

**Learned:** `tools/sync_p4_fields.py` failed when a part gained a field it did not have (Q102's first note). It now creates the field hidden on the fab layer at the part.

**Left stale:** `docs/custom-pcb/p4-block-diagram.svg` still names the old FETs. `tools/build_p4_block_diagram.py` refuses to write it, for a reason that predates this change (a label across a block's edge, the same with the circuit as it was).

## 2026-12-08: Adapter kit orders the header by its tape code; magnets at DigiKey looked up and left out

**Why:** the owner asked for the adapter's upload file while ordering for five. Both lines were read at DigiKey and re-read by a second reader told to refute the first (through the page-fetch tool, which summarises pages).

**Changed:** the kit's header line is now M50-3630642R. Harwin's drawing M50-363XX42X gives blank for tube and R for tape and reel, the same connector. DigiKey sells the bare number only in tubes with a first price at 76 pieces, and the R code as cut tape from one piece (952-3937-1-ND, about 2,500 in stock). The parts on tape carry a pick-and-place cap, to be pulled off after soldering. S7231-45R: about 23,800 in stock, cut tape from one piece.

**Magnets, not added to the kit:**
- 3 x 1 mm, the camera's: Radial Magnets 8015 (469-8015-ND), N35, nickel, axial by its own spec sheet, +/-0.1 mm, about 2,200 in DigiKey's stock. Usable.
- 3 x 2 mm, the adapter's: nothing was both in DigiKey's own stock and confirmed axial. Eclipse N800 is axial by DigiKey's attribute but only as a Marketplace item (shipped by Eclipse in about 5 days, apparently packs of 10, minimum 2), with DigiKey's own listing at 0. Comus M1219-2 is in DigiKey's stock (about 850) but its direction of magnetisation could not be read: the maker's site refused the datasheet.
- Rejected: Radial 9098 (2.5 mm thick, listed diametric); Radial 8063 (1/8 inch, not clearly under the 3.2 mm hole).

**Deferred:** whether to buy the adapter's magnets as two stacked 8015 discs, the Eclipse pack, or elsewhere as before. The owner's choice.

## 2026-12-09: What a bare ESP32-P4NRW32X would cost in parts and work (asked, nothing decided)

**Why:** the owner asked how much extra circuitry replacing the Waveshare module with the chip itself would take. Five readers went through Waveshare's schematic V1.1, Espressif's datasheet and design guidelines (stored copies, and the guidelines v2.1 of December 4), this board's circuit files and DigiKey. Nothing was changed.

**Learned:**
- The module holds 80 fitted parts: 55 for the P4 (chip, core buck MP1605 with a 1 uH inductor, 16 MB flash GD25Q128, 40 MHz and 32.768 kHz crystals, 39 capacitors, 10 resistors) and 25 for the ESP32-C6 radio.
- The chip needs two rails from the board: 3.3 V, and a core rail of about 1.1 V (0.5 A or more) from one buck that the chip itself switches and trims through its EN_DCDC and FB_DCDC pins. Espressif accepts only listed converters (TLV62569DBVR among them) and none that discharges its output; v3 chips need two 499 k and 22 pF in the feedback. The other four rails come from the chip's own regulators and need capacitors only. No converter on this board can serve as the core rail.
- Espressif's reference circuit has 63 fitted parts beside the chip, 66 with the reset parts its text asks for. Trimmed to this board (camera port only, no USB, no display, links replaced by track) it is about 44: 35 capacitors, 5 resistors, 1 inductor, 1 crystal, the buck and the flash.
- The package is a 104-lead QFN, 10 x 10 mm, 0.35 mm pitch, with the 7.5 mm centre pad as its only ground. It is the pitch of J301, but it cannot be soldered or reworked with an iron. Four layers are allowed; Espressif's own layout uses 0.127 mm tracks and 0.254 mm holes, where this board uses 0.3 mm holes.
- The radio goes with the module. This board only provisions it (printed antenna, no firmware). Keeping one means an ESP32-C6-MINI-1 (about 10 parts, 13.2 x 16.6 mm) or a bare C6 (22 to 29 parts).
- Waveshare's schematic is drawn for the old chip: pin 54 unpowered, 200 k feedback parts, and a buck that is not on Espressif's list. Which chip revision a module bought today carries is still unknown.
- Buying: DigiKey lists ESP32-P4NRW32X at $6.82 with none in stock and 2,000 expected on May 19, 2027; no other seller with stock was found (Mouser and LCSC could not be read). Chip, flash, crystal and buck come to about $10.50, against $11.49 to $12.49 for the module.
- Waveshare's ESP32-P4-Core is the P4 half alone on 24 x 20 mm with 1 mm castellated pads, $9.99 to $10.99. It was passed over on November 28 for being available only in limited quantities.

**Deferred:** whether to go to the bare chip at all. It would be a new layout and routing of the whole board.

## 2026-12-10: Where the ESP32-P4 can be bought today (asked; AliExpress itself could not be read)

**Why:** the owner finds the modules constrained and asked to confirm that the bare chip is easier to get on AliExpress. Three searchers and three second readers used public pages on December 10. AliExpress returned empty item and store pages to the session and was not worked around; no browser on the owner's computer could be reached (JoshDEV offers no folder to cloud sessions, and the session has no browser tools).

**Learned:**
- Espressif's own product page sends small buyers of ESP32-P4NRW32X and ESP32-P4NRW16X to one AliExpress item, 1005011646391336, at reference prices of $4.50 and $4; volume is 2,000 minimum through sales. Its stock, limit and shipping were not read. Search snippets disagree: one shows 41 available at $5.20, another says the item is no longer available. Neither is dated.
- Other AliExpress listings titled ESP32-P4NRW32X cost $10.50 to $12.92 from sellers that could not be identified.
- Catalogue distributors have none of the X chip: DigiKey 0 (2,000 expected May 20, 2027), LCSC 0, elpro 0 (week 2 of 2027, a date that has slipped before). Brokers hold only the old ESP32-P4NRW32, which is end of life and not pin-compatible.
- Wireless-Tag, an Espressif distributor, lists the bare ESP32-P4NRW32X in its own shop at $5.00, shown as available with "only 20 items in stock", and its WT0132P4-A1 module "with P4 v3.2" at $6.50 (25 x 20 mm, 82 pads at 1 mm, no radio).
- Waveshare's store rations: ESP32-P4-Module 1 per purchase, ESP32-P4-Core 5 per purchase; both pages name the X chip. Resellers: Electrokit 19 of the 32 MB module (revision unstated), Spotpear lists Core and Module as in stock with no count.

**Deferred:** the owner's choice between chip and module. A signed-in look at the AliExpress item settles the chip's stock.
