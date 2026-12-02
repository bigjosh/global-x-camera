# Product storage and retrieval decisions

## 2026-10-13  Preserve prior photos even if the current capture is lost

**Why:** the user accepts losing the current photo on abrupt power loss but requires previously saved photos to survive. Used-but-not-completed data remains occupied and potentially corrupt, not automatically reusable. The same preservation priority means stop when full and reclaim only through explicit host deletion.
**Rejected:** guaranteed completion of the current capture as a requirement; automatic erase/overwrite, automatic retake, or treating an interrupted save as successful. Marker presence alone does not establish device-level power-loss safety.
**Evidence:** [F-02](failure-response-review.md#f-02-abrupt-power-loss--approved); [D-09/D-17](2026-10-13-project-baseline.md); commits `cf9302c9`, `d787e62d`.
**Provenance:** reconstructed from explicit user approvals. The later SD bring-up explicitly leaves power-loss protection unqualified; this policy is a product requirement, not a claim of current compliance.

## 2026-10-13  Make full payload readback configurable without waiving completion checks

**Why:** bring-up needs full readback/comparison, while normal capture should be able to avoid its time and energy cost. Required device completion/status and storage commit checks remain separate from the optional full-image scan; a program-status result is not a readback ECC result.
**Rejected:** making full readback permanently mandatory or interpreting its disable switch as permission to skip essential integrity/transaction checks.
**Evidence:** [D-08](2026-10-13-project-baseline.md); [failure policy](failure-response-review.md); commit `cf9302c9`; later measured implementation choices live in [capture notes](../../firmware/capture-sd/NOTES.md).
**Provenance:** reconstructed from explicit user instruction in review transcript message 034 and the accepted scope clarification.

## 2026-10-13  Abort faults to shutdown rather than retrying into an unexpectedly late photograph

**Why:** the approved fault map ends a failed capture cycle in the lowest attainable state and requires another power cycle. Low battery at any point gets one red flash when energy permits; camera initialization and capture use distinct codes. Missing time/orientation instead records BAD and omits those export fields, preserving the photo rather than inventing attributes.
**Rejected:** automatic capture retries/queues, a fabricated timestamp, or making the 50 ms deadline a separate runtime fault. No additional boot-hang/watchdog response was selected for the prototype; exact thresholds and shutdown circuitry remain engineering work.
**Evidence:** [complete failure response map](failure-response-review.md); commits `853b0348`, `490ab98f`.
**Provenance:** reconstructed from the user's explicit checklist and approved shutdown definition. The delay-avoidance rationale is stated in the contemporaneous review; no implemented fault-code coverage is inferred.

## 2026-10-14  Qualify retention after reuse without requiring powered refresh

**Why:** the accepted storage workload is ten years at room temperature fully unpowered, including photos saved after 1,000 complete fill/download/explicit-erase cycles. Battery exhaustion must not shorten photo retention. Nominal device endurance and fresh-device retention headlines do not establish their simultaneous applicability, and management records matter as much as pixels.
**Rejected:** periodic refresh/power as a prerequisite; calling 1,000 downloads 1,000 erases; using a headline erase rating as proof of ten-year worn-media retention. Hot-car storage is outside the defined room-temperature requirement.
**Evidence:** [retention/reuse review](storage-retention-review.md); commits `dce01178`, `a4c13f2b`.
**Provenance:** reconstructed from explicit user approvals and their documented qualification boundary. Neither NAND research nor SD functional tests demonstrate this lifetime.

## 2026-10-14  Use PTP objects and explicit deletion instead of emulating a writable disk

**Why:** PTP gives the camera direct photo enumeration/read/delete requests that fit its internal object store. A synthesized read-only disk cannot implement normal deletion, while writable filesystem emulation must interpret arbitrary host sector updates and preserve unrelated photos. A download does not prove the host has durably backed up the image.
**Rejected:** the original host-visible drive requirement, automatic erase after connection/download, or treating host reads as delete authorization. Logical deletion must be durable before success is acknowledged; reclamation can follow safely.
**Evidence:** [USB interface review](usb-photo-access-review.md); commit `b37b8355`.
**Provenance:** reconstructed from the explicit PTP/per-photo deletion approval and documented comparison. PTP remains a product interface direction, not implemented USB access on the current bench firmware.

## 2026-10-14  Return recoverable damaged data instead of discarding the photo on an integrity error

**Why:** the user values whatever image content remains readable. The NAND policy uses device-appropriate ECC and stored CRC-32C; corrected/checksum-valid content is distinct from residual damage. FULL or PARTIAL objects may be exported with `_RECOVERED` and EXIF UserComment and/or PTP diagnostics; missing optional metadata or final checksum must not suppress safely attributable bytes.
**Rejected:** blanket transfer failure on checksum mismatch, claiming a PARTIAL object was successfully saved, or replacing the expected checksum with one over damaged data. Real transport failures and untrustworthy mappings still need explicit errors.
**Evidence:** [ECC and best-effort recovery policy](ecc-read-error-review.md); commits `7c5204e8`, `0fa03407`, `9f8d63f9`.
**Provenance:** reconstructed from explicit user approvals/refinements. These are NAND/product policies; current SD magic markers do not implement a stored payload checksum or this USB warning path.

## 2026-10-14  Read each requested original into RAM and retire unreliable slots without relocating photos

**Why:** every host image-data request should reflect a fresh read of the original NAND, so repeated reads may differ. A predictive media error permanently excludes the whole image slot from future allocation, including after deletion, while preserving its current image for further reads. Retirement and deletion are independent states.
**Rejected:** background image scans, refreshing/copying a marginal image to another slot, substituting an earlier RAM read, or erasing/withholding a retained photo merely because its slot is BAD. A checksum failure alone does not establish a physical-media cause.
**Evidence:** [host-requested reads and retirement](ecc-read-error-review.md); commit `127384a8`.
**Provenance:** reconstructed from the user's detailed clarification rejecting the earlier relocation proposal. Vendor marginal-read requirements still need exact-part reconciliation; retirement does not restore retention.

## 2026-10-14  Store pixels and photo attributes once as one object

**Why:** the user defines image data and its name/time/orientation metadata as one stored object and expressly rejects duplicating either. Storage-control mapping, journals/checkpoints, transaction identities and integrity codes have separate implementation responsibilities; their redundancy does not authorize a backup catalog of duplicated photo attributes.
**Rejected:** the earlier proposal for one image payload plus duplicated critical photo metadata; a universal structural replica count. Exact storage-control redundancy remains implementation-dependent.
**Evidence:** [object/redundancy policy](storage-redundancy-review.md); commit `651ab999`; the current SD layout decision is owned by [raw-slot notes](../../firmware/raw-slots/NOTES.md).
**Provenance:** reconstructed from explicit user correction, not inferred from current code. The single-object policy predates the SD format and survives that change.

## 2026-10-14  Pencil in NAND journals while retaining external-table and self-describing-slot alternatives

**Why:** rewriting a shared NAND state table for every photo transition would concentrate wear. The provisional approach keeps a RAM table backed by redundant append-only journals/checkpoints, with a circular cursor recovered from durable allocations rather than a separate pointer write. The user deliberately left the page/block protocol and table location open.
**Rejected:** freezing the illustrative reserve size/replica count; treating FRAM as atomic or backup SRAM as authoritative unpowered retention; presenting provisional circular allocation as a finalized storage architecture. Off-NAND tables and in-slot state remain alternatives.
**Evidence:** [slot-state review](slot-state-storage-review.md); commits `772fb1a5`, `8c058a29`.
**Provenance:** reconstructed from explicit provisional acceptance and later deferral. This is historical NAND design direction; the active SD format subsequently chose self-describing slots as recorded in [raw-slot notes](../../firmware/raw-slots/NOTES.md).

## 2026-10-14  NAND 1-to-0 bit changes are not a general mutable state-table primitive

**Why:** a tiny change still consumes an array page-program operation, and ECC parity may require impossible 0-to-1 changes even when user data only clears bits. The reviewed original Alliance parameter-page limit was one program per page; another vendor's four-partial-program allowance cannot be borrowed. Block erases and page-program limits are separate accounting rules.
**Rejected:** repeatedly changing FREE/PARTIAL/FULL bits in an already programmed ECC page; counting wear only by changed bits; assuming disabling ECC removes the exact device's program restrictions.
**Evidence:** [partial programming and wear analysis](slot-state-storage-review.md#follow-up-individual-bit-updates-and-wear); commit `756c5694`.
**Provenance:** reconstructed from exact-part documentation analysis. Confirm the delivered revision before a NAND backend; no NAND driver operation is qualified by this note.

## 2026-10-14  Reverse-order NAND erase improves ordering but a blank first page is still only a hint

**Why:** erasing blocks last-to-first and waiting for each successful completion means starting the first-block erase implies later blocks finished. After power loss during that final erase, however, a first page can read FF while other cells in its block are not safely erased. Factory bad-block markers also identify physical blocks, not arbitrary reusable slot-state storage.
**Rejected:** single blank-page reads as proof of successful erase; overwriting factory/OOB markers without exact ECC/program rules; freeing an undeleted or uncertain slot. Durable delete/recovery state is still needed until the full reusable state is established.
**Evidence:** [reverse-order erase and marker analysis](slot-state-storage-review.md#future-directions-retained-october-14); commit `36d4be07`.
**Provenance:** reconstructed from the user refinement and Macronix interrupted-erase analysis. The later simplified SD allocator deliberately leaves arbitrary power-loss protection unqualified; it does not repeal this NAND constraint.

## 2026-10-15  Generate lossless PNG16 on USB power and defer host-integration details

**Why:** the user selected 16-bit grayscale PNG because lossless compression can occur on USB power while retaining all ten sensor bits. Native storage and export representation are separate; object size, warning filename timing, memory and real-host PTP compatibility need bring-up rather than speculative finalization.
**Rejected:** the earlier TIFF recommendation as the selected export; lossy eight-bit JPEG as the only preserved representation; assuming an EXIF comment guarantees a visible host warning. Encoding/host details were consciously deferred, not removed from the interface requirement.
**Evidence:** [PNG and USB deferral](usb-photo-access-review.md#exported-image-format--png-selected-october-15); commits `29981446`, `712d7181`; later encoder specifics belong in [capture-SD notes](../../firmware/capture-sd/NOTES.md).
**Provenance:** reconstructed from explicit format selection and deferral. Subsequent `sample << 6` implementation and RAW storage evolution do not imply PTP is complete.

## 2026-11-11  Raw NAND only on the custom PCB, with no SD fallback

**Why:** the user set the purpose of the next board spin as executing every power-saving strategy, including power-efficient storage, probably raw NAND. Asked whether a microSD footprint should stay as a bring-up fallback, since no NAND firmware exists, the user answered that there will be no fallback: the new PCB will require extensive firmware changes anyway. The review's power model agrees with the direction: an SD save does not fit the coin-cell budget, while NAND programming draws 20-35 mA at 1.8 V and lets the MCU sleep during each page.
**Rejected:** keeping the SD card as the storage for this spin, or carrying both a NAND and a microSD socket so the board works before NAND firmware exists. The SD fixed-slot format and its qualification remain the record of the Nucleo prototype; they are not withdrawn. Not decided: serial versus parallel NAND, the part, and the on-media layout.
**Evidence:** direct user replies, November 11, in the PCB readiness review; [punch-list item PL-03](../review/2026-11-10-pcb-readiness-punch-list.md) with the candidate comparison from the stored datasheets; [peak-power exploration](../power/custom-pcb-peak-power.md). The retention, reuse and recovery policies written for NAND (D-17, D-23 to D-33) apply again and remain unimplemented. No hardware, firmware or CAD change.

## 2026-11-11  Prefer host error correction, larger capacity and easily sourced NAND

**Why:** offered a serial NAND with on-chip error correction, the user asked to explore further. The user is concerned that letting the chip handle error correction adds non-determinism and expects firmware to do it more efficiently; would like larger storage if the only tradeoff is cost; and treats a standard, easily sourced part as very important, meaning DigiKey and/or the parts library of an assembler that also holds the project's other parts. The review then confirmed in RM0486 that the MCU has hardware BCH (4-bit or 8-bit per 512 bytes) with a command sequencer, but only on its parallel NAND controller. Host error correction is therefore efficient with parallel NAND and costly in software on serial NAND.
**Rejected:** the review's first recommendation of serial NAND with on-chip correction as the default. Not yet decided: parallel NAND as the interface, the part or the capacity. The revised recommendation for parallel NAND with host 8-bit BCH in the common 63-ball package awaits the user's agreement and a live stock check.
**Evidence:** direct user reply, November 11; [punch-list item PL-03](../review/2026-11-10-pcb-readiness-punch-list.md); RM0486 Rev 4 §27.9.6 and §27.9.7; stored NAND datasheets in `datasheets/memory/`. The software BCH cost is the reviewing assistant's estimate, not a measurement. Stock figures are September records and search summaries, not live checks. No hardware, firmware or CAD change.

## 2026-11-11  Parallel raw NAND with host BCH on the custom PCB

**Why:** the user agreed to the revised recommendation: parallel raw NAND with error correction computed by the host. The MCU's parallel NAND controller supplies 4-bit or 8-bit BCH per 512-byte sector in hardware, with a command sequencer, so parity costs no extra time and its timing is fixed. This matches the user's wish to keep error correction out of the memory chip, gives exact error counts and positions for the slot-retirement policy, and uses the most widely second-sourced package, the 63-ball 9 x 11 mm 1.8 V part.
**Rejected:** serial NAND with on-chip correction, the review's first recommendation; serial NAND with software BCH, estimated at 7-15 mJ and 70-140 ms of CPU per photo. Not decided: the part, the capacity, and the on-media layout. The intent is to use 8-bit BCH throughout and read geometry from the part so that vendor and capacity stay a purchasing choice.
**Evidence:** direct user reply, November 11; [punch-list item PL-03](../review/2026-11-10-pcb-readiness-punch-list.md); RM0486 Rev 4 §27.9.6 and §27.9.7. A 1.8 V parallel part needs the MCU's main I/O bank at 1.8 V. Stock has not been checked live. No hardware, firmware or CAD change.

## 2026-11-25  The beta board stores photos on an SD card, not raw NAND, and has no FRAM

**Why:** the user switched the first custom board from raw NAND back to SD and ruled out an FRAM for this version. The prototype already captures to SD through SDMMC2, so the storage firmware carries over, where NAND had no firmware at all. This replaces, for the beta board, the November 11 decision for parallel raw NAND with host BCH and no SD card.
**Rejected:** raw NAND on this board; a second non-volatile store for the slot table. Not decided here: the card socket, and whether raw NAND returns on a later board.
**Evidence:** direct user replies, November 25, in the open-questions review ([items 8, 11 and 26](../review/2026-11-25-open-questions.md)); the working SD path recorded in [SD storage notes](../../firmware/sd-storage/NOTES.md). No hardware or firmware change.

## 2026-11-26  Beta parts are chosen on DigiKey stock alone; an assembler's library is no longer a criterion

**Why:** the MCU (STM32N657X0H3Q) is in JLCPCB's library but out of stock there, so it has to be bought from DigiKey or another distributor whoever assembles the board, and several parts (the dials, the cell, the camera module) are fitted by hand from a DigiKey order anyway. The user concluded that library parts no longer buy any time. The reviewer agreed, with one note: library parts still save a little money and attrition at JLCPCB (no consignment handling, no overage to buy for small passives), but nothing on the schedule, provided the MCU and any consigned parts are bought and shipped while layout is under way. Parts are therefore chosen on DigiKey stock, documentation and quality; JLCPCB listing is not even a tie-breaker.
**Rejected:** the November 11 wording "Digi-Key or the assembler's library" as an equal choice. Not decided here: the assembler itself (open-questions item 23).
**Evidence:** direct user reply, November 26; search snippets of the same day: LCSC C42418080 out of stock; DigiKey US 6 in stock at $20.62, Canada 547, Germany 686; Future Electronics about 714. Buy MCUs early: US DigiKey stock is thin.

## 2026-11-27  The user assembles the beta boards, including the BGA

**Why:** the user asked what JLCPCB sourcing DigiKey parts would cost in time and then chose to place the MCU personally ("Ok I'll will give it a go"), with a hot plate or skillet, hot air and a reballing kit for rework. JLCPCB's published figures put its global-sourcing route at about five to seven weeks (9 to 20 business days for the parts to reach its warehouse, about 8 to 9 days for a six-layer board with standard assembly, then shipping), against about two to three weeks for bare boards plus a DigiKey kit sent to the user. Every part is on one side, which suits bottom heat.
**What this asks of the board:** a silkscreen outline and corner marks for the MCU, ENIG finish, a paste stencil ordered with the boards, ordinary fan-out with covered vias and no via-in-pad, and SWD pads reachable before the hand-formed parts are fitted, so a build can be checked after the first reflow. Order spare MCUs: a bad joint cannot be seen without X-ray.
**Not decided here:** the fabricator (JLCPCB is the reviewer's assumption, not yet confirmed by the user), the quantity, and four or six layers, which is under study.
**Rejected:** JLCPCB assembly with globally sourced parts, on lead time; a paid sourcing order there also cannot be cancelled.
**Evidence:** direct user replies, November 27; JLCPCB help pages read the same day through search results (global sourcing 9-20 business days; standard PCBA at least 4 days; August 2026 multilayer lead-time notices). No live quote was obtained. The reflow advice is general practice, not tested on this part.

## 2026-11-27  Six layers, a provision for an external core regulator, and PCBWay preferred for bare boards

**Why:** the user chose six layers for the look of the back ("Look matters so let go 6"): the back can then be one unbroken ground pour with no escape tracks under the MCU. The user agreed to provision the board for an external core regulator in case the MCU's internal SMPS, never yet run in this project, gives trouble, and to buy that regulator's parts with the first order so they are on hand; they are not fitted unless needed. With no assembly service wanted, the user has a small preference for PCBWay from good past experience, and is willing to go back to JLCPCB if something justifies it.
**Rejected:** four layers. A study the same day found them workable electrically (see [prototype notes](../prototype/NOTES.md)), but they put up to 25 escape tracks and their vias on the visible back, and the price gap looked small.
**Not decided here:** the quantity; the stackup and via treatment, which depend on the fabricator's six-layer offer; the regulator part and the links that select it. These are being worked out and will be recorded where they land (power tree, hardware notes).
**Evidence:** direct user replies, November 27.

## 2026-11-27  First run: ten bare boards

**Why:** the user wants slack for assembly mistakes ("10 boards forst run to give me some slack for mistakes"); the BGA is hand-placed and a bad joint cannot be seen.
**Not decided here:** how many of the ten get a full set of parts. The MCU is the costly and thinly stocked part (about $21 each; DigiKey US showed 6 on November 26), so the kit quantity is a separate choice from the board quantity.
**Evidence:** direct user reply, November 27.

## 2026-11-27  Parts for five builds, plus spare MCUs

**Why:** the user accepted the reviewer's proposal ("5 builds plus spare mcus is good"): parts for five complete boards and three spare MCUs, eight MCUs in all, with the other five bare boards kept for practice and as spares. A hand-placed BGA can fail without showing it, and the MCU is the thinly stocked part.
**Evidence:** direct user reply, November 27. The count of three spares is the reviewer's figure, which the user accepted without restating it.

## 2026-11-27  Parts quantity changed: ten of everything except the MCU

**Why:** the user revised the entry above the same day ("Actually just order 10x everything except the mcu"): parts for all ten boards, so any board can be completed. The MCU count stays at eight, the earlier five plus three spares; that reading is the reviewer's, since the user did not restate the MCU number.
**Rejected:** parts for only five builds, the proposal accepted an hour earlier.
**Evidence:** direct user reply, November 27.

## 2026-11-27  The clock's battery must be field-replaceable in the product; the beta uses the LiPo

**Why:** the user set the requirement while choosing the RTC's backup source ("Battery needs to be field replaceable"), and accepted the LiPo as the backup for this early revision because the LiPo is expected to go in a later one, which frees board area. On the beta the clock therefore loses the time if the LiPo goes flat or is unplugged.
**Consequence for later revisions:** a soldered, tabbed coin cell does not meet the requirement; the cell goes in a holder or retainer. A CR2032 is 3.2 mm thick, over the height limit on a 1.6 mm board; a CR2016 in a low-profile retainer is about 2.2 mm and needs roughly a 20 mm circle of board, and a 12 mm cell would run the RTC for over ten years.
**Evidence:** direct user reply, November 27; cell and retainer figures from the RTC study's search summaries, not from drawings.

## 2026-11-28  The MCU cannot be bought; a survey of replacements, not yet decided

**Why:** the user found the STM32N657X0H3Q at zero stock at DigiKey with none expected for about a year, the STM32N655X0H3Q likewise, and no ordinary US distributor with stock. Search-snippet stock figures for both parts had shown hundreds; they were wrong, for the second time on this project. The user asked what else could do the job: a MIPI CSI port, fast boot, a 4-bit SD card, low power, enough RAM for a whole frame, ideally leads instead of balls and an easier power supply.
**Learned (requirements, from the repository):** the frame arrives at the sensor's pace, about 1.9 MB in about 11 ms, far faster than any SD bus, so the whole frame must sit in RAM: 1.91 MB packed, 3.06 MB if the receiver unpacks to 16 bits. The receiver must take two lanes at about 800 Mbit/s. The 50 ms rule runs from the press to the start of exposure; the STM32N6 measured about 24 ms.
**Learned (candidates, all from search snippets and recollection, none checked a second time):** no microcontroller with a confirmed MIPI CSI-2 receiver comes in a leaded package through ordinary distributors, and none has a simpler supply with normal stock. Staying in the family is possible only by package: the 178-ball STM32N657I0H3Q (12 x 12 mm, the same 0.8 mm pitch, one SD port, everything else kept) showed stock snippets at four distributors. Outside the family: Alif Ensemble E3 (frame and code on chip, possibly a single supply, but 0.5 mm balls and one distributor), Renesas RA8P1 (camera port reported below the sensor's lane rate, 2 MB RAM), Renesas RZ/A2M (4 MB RAM, but a 19 mm, 2.1 mm tall package and three rails), Espressif ESP32-P4 (QFN with RAM in package, but zero bare-chip stock in snippets and a slow boot chain). Himax HX6538 has leads and DigiKey stock, but the project abandoned it on October 12 because it could not take a full-width frame.
**Rejected:** AVR and leaded Arm parts (no CSI-2 receiver, too little RAM); the Chinese camera processors in QFN or QFP (Allwinner, Rockchip, Sophgo, Bouffalo, Ingenic), which no ordinary US distributor sells; taking chips off ST's boards.
**Not done:** the survey of a CSI-2 bridge chip with a leaded MCU, and the independent checks of the front-runners, did not run: the session's usage limit for sub-agents was reached part-way.
**Deferred:** the choice, until the user has looked at live distributor pages for the 178-ball part.
**Evidence:** direct user reports of November 27 and 28; four researchers' reports of November 28.

## 2026-11-28  The design forks: STM32N6 frozen, the active board moves to the Waveshare ESP32-P4-Module

**Why:** with the STM32N657X0H3Q unobtainable, the user chose the Waveshare ESP32-P4-Module (ESP32-P4NRW32X with an ESP32-C6 radio chip, 25 x 25 mm, castellated edge) as the processor: it can be bought in quantity, solders with an iron, takes a single 3.3 V supply, carries 32 MB of RAM and its own flash, and exposes a two-lane MIPI camera port and an SD host. The user checked its height against the 5 mm target on Waveshare's page. The radio version was chosen over the radio-less ESP32-P4-Core because the Core is only available in limited quantities; the module's schematic shows the radio chip's enable wired to ESP32-P4 GPIO54 with a 10 kilohm pull-up and 1 uF, so firmware can hold it in reset for about 0.33 mA.
**Fork:** the STM32N6 design is frozen as it stood at commit `dd1bae63` on branch `ccr-2fc483d6-bkdh6g`: pin table, parts list and order file, power tree, six-layer board rules, fallback core regulator. Those documents now carry a banner and are not maintained. The dial and shutter-switch footprints, the control layout, the cell, the camera module, the card socket, the LED and the RTC arrangement are not STM32-specific and carry over.
**Working rule for the new design:** the user has no ESP32-P4 hardware yet, so hardware decisions may rest on reasonable assumptions from Espressif's and Waveshare's documents, forums and public projects, each marked as an assumption.
**Not proven:** cold-boot time against the 50 ms press-to-exposure rule; capture of a full 1124 x 1364 10-bit frame from this sensor into the module's RAM; holding the radio chip off needs the application running within about 10 ms. All existing firmware is STM32N6-specific and is rewritten.
**Rejected:** staying on the STM32N6 in its 178-ball package STM32N657I0H3Q, of which DigiKey showed the user 1,000 in stock (same die and supply risk, still a BGA with a sequenced supply); the ESP32-P4-Core (limited quantity).
**Evidence:** direct user replies, November 28; Waveshare's module schematic V1.1 and Espressif's ESP32-P4 documents, stored in `datasheets/esp32-p4`.

## 2026-11-29  ESP32-P4 board: the user's answers to the hardware questions

**Why:** the user answered the open questions in [p4-hardware-questions.md](../custom-pcb/p4-hardware-questions.md).
- **No translator hedge.** The unfitted translator footprints and their links come off the first boards ("No translate needed"); the camera's control lines run on the 1.8 V bank only.
- **Cell:** the Grepow 210 mAh cell stays. Pulses of about 1 A for about a second are accepted, and firmware is to stagger the loads so the peak is lower.
- **Latch:** the existing shutter-held start network stays, with no self-timed hold added; its capacitors and resistors may be changed if the hold time has to be longer.
- **Board:** four layers. No tracks on the back if possible; where they are needed they are allowed, laid out artfully, for example all running the same way.
- **Programming:** pogo pads on the parts side and firmware updates from the SD card; no USB connector.
- **Radio:** the user asked whether the second SD host's pins can be shared between the card and the radio chip by enabling only one device at a time. To be checked, with the antenna question it raises.
- **Chip revision:** the user believes the module carries the newer ESP32-P4 "X" revision and asked for research, and for the design to accept either revision if that is practical.
**Rejected:** the self-timed HOLD kick the study recommended (it holds the board on for about half a second per press whatever firmware does); six layers (chosen on November 27 for the STM32 BGA's escape tracks, which no longer exist); the translator hedge.
**Evidence:** direct user reply, November 29.

## 2026-11-29  ESP32-P4 board: latch values kept, a minimal antenna added, ordinary vias

**Why:** the user answered the three remaining questions.
- **Latch:** the present values stay (47 k, 10 uF, 220 nF): "we can always swap passives if we need to extend time". The longer set (100 k, 22 uF, 470 nF) fits the same pads and covers a chip whose first boot attempt fails; with the present values that press is lost and the user presses again.
- **Antenna:** the board is to carry a minimally functional antenna, good enough for a close-range connection. This reverses "pad 2 unconnected". Its form (a small printed antenna or a chip antenna) and its place are to be set with the placement draft; it needs a 50 ohm feed from module pad 2, a matching footprint, and a keep-out with no copper on any layer, which will show on the back.
- **Vias:** ordinary covered vias for this revision, not plugged. The user would like them placed artfully if that does not constrain routing. Rule adopted: ground-stitching vias go on a regular pattern; signal vias follow it only where that is free.
**Rejected:** fitting the longer latch values now; plugged or filled vias; leaving the radio without any antenna.
**Not checked:** the module's radio approvals cover only the antennas tested with it, so a board antenna of our own is unapproved; this is a hand-built prototype.
**Evidence:** direct user reply, November 29; [p4-hardware-questions.md](../custom-pcb/p4-hardware-questions.md).

## 2026-11-30  ESP32-P4 board: matte black solder mask on both sides

**Why:** the user wants the back's "Global X" logo to read as yellow-gold lettering on a black body, after the name line of a late-1990s compact digital camera, and confirmed that the mask is matte black over the whole board, not only around the logo ("Yes matte black mask every where"). The logo is formed by openings in the mask over plated copper.
**Consequences to carry into layout and ordering:** logo candidates are judged on black only; the plating colour (ENIG gold) is the logo's colour, so the surface finish is part of the look; legend ink, if any is used, is white; tracks and covered vias on the back show far less under matte black than under green, which eases the rule about tracks on the back but does not remove it.
**Not checked:** the fabricator's minimum mask web and minimum opening for matte black, which are usually coarser than for green; the logo rule of no feature under 0.25 mm was set before this and must be checked against the chosen fabricator's figure. Whether the fabricator charges more or takes longer for matte black. Matte black shows fingerprints and flux residue.
**Rejected:** green mask (the earlier default for the candidate sheet); black only around the logo (not something a fabricator offers).
**Evidence:** direct user reply, November 30.

## 2026-11-30  ESP32-P4 board: five programming pads, powered at 3.3 V from the fixture

**Why:** asked for the fewest pads that program the chip and give a console, the user chose GND, UART TX, UART RX and BOOT, plus a 3.3 V pad that powers the module directly from the debug adapter; download mode is entered by cycling that supply with BOOT low. The console needs no pad of its own: it is UART TX. The force-on pad is not needed in the cluster once the fixture supplies 3.3 V.
**Constraint learned:** the TPS63802's power-good cannot drive the module's enable pin in this arrangement. Its truth table (datasheet table 9-1) releases power-good only with enable high and the input above lockout; with the cell's latch off and 3.3 V fed to the output it is low or undefined, which would hold the chip in reset. Proposed to the user, not yet confirmed: the open-drain supervisor on the 3.3 V rail (its footprint already exists) drives pad 87, and power-good goes behind an unfitted link.
**Not checked:** whether the regulator tolerates 3.3 V on its output with 0 V on its input; the datasheet gives output leakage in shutdown only with the input at 3.6 V. To be measured on the first board before the module is fitted. Whether the chosen adapter supplies enough current.
**Rejected:** the eight-pad cluster of the first study (force-on, EN and the USB serial pair as well); feeding the fixture's power into the cell pads at 3.7 to 4.0 V with force-on held; the USB serial port as the only route (three pads, but firmware can lock it out).
**Evidence:** direct user replies, November 30; TI TPS63802 datasheet SLVSEU9D, sections 9.3.4 and 9.3.10 and the electrical table, stored in `datasheets/power`.

## 2026-12-02  ESP32-P4 board: generated from circuit files; contact pads under the logo; build tools

**Why:** on November 30 the user asked for a complete routed board package to be made without them. The board is therefore generated: the circuit is seven files in `hardware/beta/p4/circuit`, and scripts make the schematic, the placement, the board and the fabrication files from them ([how it is built](../../hardware/beta/p4/README.md)). Each circuit block was written by one engineer and checked pin by pin against datasheets by a second; none of the seven had a wiring error left.
- **Contact pads under the logo (user, November 30):** a square gold pad with a plated hole under each of the logo's seven letters, wired as the programming and charging contacts: G ground, L 3.3 V in, O UART TX, B BOOT, A UART RX, second L spare (unfitted link to reset), X the cell's positive terminal through a fitted 0 ohm link. They replace the five-pad cluster on the parts side. BOOT's pull-up is 4.7 k, not 10 k, and its neighbours are TX and RX, so a damp finger cannot select download mode. The logo's rule becomes: no via inside its box except these seven.
- **Lettering:** the user supplied their own "GLOBAL X" as a 512 x 52 pixel bitmap. It was traced three ways and judged twice; the chosen outline is within a quarter of a source pixel everywhere. Made 30 mm wide, with the slot in the G opened by 0.05 mm so the mask web there is 0.35 mm.
- **Autorouter:** the user allowed Freerouting to be fetched by adding `.claude/settings.json` themselves (the session may not write its own permission rules). It runs with its usage reporting off and no network.
**Rejected:** the twenty logo candidates drawn earlier; the pogo footprint on the parts side (deleted, with its generator); a diode in the charging path (the user asked for a direct connection; the link position can take one).
**Not checked:** nothing has been checked against parts in hand. The cell's positive terminal is exposed on the face the user holds, 26 mm from ground.
**Evidence:** direct user replies, November 30 and December 2; the block reports and their second checks; `tools/check_p4_circuit.py` and `tools/check_p4_schematic.py` (0 differences, 0 rule-check errors).

## 2026-12-02  ESP32-P4 board: the owner's cuts, the contact row with magnets, and the first complete routing

**Why:** back from the break, the user went through the circuit on one principle: "hardware is expensive - software is free". Each cut below is the user's, by direct reply, unless marked as the lead's. The circuit went from 164 to 132 footprints (83 fitted parts).
- **LED:** the three FETs and their gate pull-downs are gone; each cathode goes through its resistor straight to a module pin (GPIO29 to 31), which sinks the current. The anode stays on the latched cell voltage.
- **ADC inputs:** no capacitors on the dial wipers (firmware averages). The cell-sense capacitor is gone too, and because it was what the ADC sampled from, the divider became 10 k over 4.7 k (lead's change; it draws 0.3 mA only while the camera is on).
- **Reset:** no supervisor. The enable pin has Espressif's RC (10 k, 100 nF) and a 1 k bleed is fitted on 3.3 V. The user chose this knowing Espressif advises a reset chip for frequent power cycling; the estimate is 0.1 to 0.15 s after power-off before a new press is sure to start the chip.
- **Card:** no power switch (the card sits on 3.3 V; the user will choose a card with a low idle current), no series resistors (firmware lowers the pins' drive strength if the clock rings), no card-detect pull-up (the pin's own pull-up).
- **Sensor bus:** no SCL pull-up (single master, clock driven); moved to GPIO2 and GPIO3, with the orientation sensor's interrupt on GPIO6, because the user allowed any pins and these are on the module's edge nearest the parts.
- **Small parts:** the HOLD series resistor, the card rail's discharge link and the RTC event pin's pull-down are gone (plain tracks, pin to ground). The UART TX series resistor moves to the adapter.
- **Contacts:** not under the logo any more. The user asked for a small cluster flanked by magnets, then for an artful arrangement behind the cell on a vintage-camera motif, and chose candidate B of eight ("baseplate row"): a bare magnet, a pocket of six gold contacts in a fine outline, and a magnet in a gold collar, on the logo's centre line, the magnets under the LED window and the dial window. Magnets are 3 x 1 mm discs in unplated holes. The logo is plain lettering again.
- **Lead's choices in the contact row, not yet confirmed by the user:** the contact order (top BAT+ RX 3V3, bottom GND TX BOOT: reasons in `tools/build_contacts_footprint.py`); a resettable fuse in place of the direct link to the cell; 1 k back in the RX line, because RX is the charging contact's neighbour.
- **Lead's choice:** front-layer tracks are allowed under the module (no pour); without them its top and cell-side rows cannot be routed. The earlier rule was "tented vias only".
**Routing:** Freerouting, which the user enabled by adding the permission file, finished 62 of 88 nets. Of two routers written here, the second (`tools/route_p4_b.py`) completes the board after `tools/route_p4_camera.py` has laid the camera connector's fan-out; `tools/build_p4_all.py` runs the whole chain. Last run: nothing unconnected; the rule check shows only the four accepted courtyard overlaps of the control group, one 3.7 mm track on the back and one silkscreen mark over a pad.
**Rejected:** the supervisor (user); a diode in the charging path; contact candidates A and C to H; moving the contacts to an edge; keeping the pads under the logo; Freerouting as the router; the first router (`tools/route_p4.py`, which re-routed the camera pairs).
**Not checked:** driving the LED from the pins, the bare ADC inputs and the other cuts were not checked against datasheets when made (a review was started on December 2); magnets' holding force (3 mm discs, estimated about 2 N a pair against 1.8 to 3.5 N of spring pins); the fuse's part number; nothing against parts in hand.
**Evidence:** direct user replies, December 2; `hardware/beta/p4/circuit/*.json` assumptions; `hardware/beta/p4/gxb.route-report.json` and `gxb.drc.json`.

## 2026-12-02  ESP32-P4 board: what the independent review changed in the circuit and the order

**Why:** before calling the package ready, three reviewers (circuit, routing, fabrication) read the routed board and its files, and a challenger checked each of them. The user was not present for these changes; each is the lead's and is listed for the user in the [board report](../custom-pcb/p4-board-report.md).
- **Orientation sensor interrupt: not connected.** On December 2 it had been moved to module pad 21 (GPIO6). Waveshare's schematic joins that pad to the radio chip's GPIO2 inside the module, and Espressif's hosted-radio firmware drives that wire. Two push-pull outputs would have shared a net. The project's own pin study already listed the pad as used up; the circuit check had no rule for it and passed. `tools/check_p4_circuit.py` now refuses any net on that pad.
- **Series resistors on every signal contact, on the board:** 1 k in TX (back from the adapter, where the user had moved it), 1 k in RX, 510 ohm in BOOT. Cell voltage on a bare TX dot, the cell dot's diagonal neighbour at 1.7 mm, would feed the whole 3.3 V rail through the pin's protection diode without opening the fuse; a misplaced adapter can do the same through BOOT. A resistor on the adapter protects the adapter.
- **The contact order stays.** A bridge from BAT+ to 3V3 is not protected by the fuse. All 720 orders were tried against the row's rules: none keeps 3V3 out of BAT+'s row and off its diagonal. The script now says what it does not protect, and the adapter gets rules (BOOT low only through a resistor; never BAT+ to 3V3).
- **Contact holes open in the mask on both faces.** Covered on the parts side they were pockets closed at one end, which can hold plating chemistry and stain the gold dot.
- **Radio test pads removed (TP203 to TP205).** Their tracks were 22 and 25 mm open-ended conductors on the antenna's ground edge.
- **No impedance control ordered.** The note asked for 100 ohm on pairs "drawn 0.17 / 0.18 mm" and allowed 0.03 mm of adjustment; two of the three pairs are 0.127 / 0.127 mm throughout, so the request did not match the files and the adjustment would have broken the minimum gap.
- **The order note is built from the files.** It described an older back (three unplated holes, square pads under the letters). The hole counts, slot size and contact sizes are now filled in by `tools/build_p4_fab.py`, which fails if a via is open in a mask or a contact hole is not.
- **Added for the bench:** polarity marks at the cell and charge pads, assembly drawings, a build order, spares and a bought-separately section in the parts list.
**Rejected:** moving the interrupt to pad 19 or 20 instead of dropping it (the sensor cannot wake a camera whose only power path is the latch); a diode in the charging path, which would cure the BAT+ exposures at the price of the charger's end voltage (the user asked for a direct connection); reordering the contacts; keeping impedance control with a rewritten item; 1 uF on the enable pin to cover a weak adapter supply (the adapter is asked for 500 mA instead, and the user wants fast power cycling).
**Not checked:** whether PCBWay accepts the six open contact holes as drawn (the note asks them to say); what Waveshare's factory radio firmware does with the wire on pad 21; download mode with a powered card in the socket; nothing against parts in hand.
**Evidence:** Waveshare module schematic p.1 (`datasheets/esp32-p4`); the review's results, kept in the session's scratch files and summarised in the board report; `tools/build_contacts_footprint.py` (its checks and misfit table); commits 26f5acfc and 94108ba6.
