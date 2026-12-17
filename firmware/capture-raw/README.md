# Packed RAW capture to fixed SD slots

**November13 controls candidate:** opt-in `--knob-controls` integrates the
latched exposure/ASA record supplied by the combined USB selector. Exposure
runs from **39µs to 240ms** in 39 third-stop settings equally spaced on the wheel (since 2026-12-15; `../usb-ptp/README.md`); ASA100/200/400/800 (locked at 100 since 2026-12-15) selects
analog gain1×/2×/4×/8×, with digital gain fixed1×. Both physical knobs increase
their setting counterclockwise; exposure ADC polarity is inverted while ASA
polarity is positive. The ASA numbers are a provisional control scale, not a
calibrated photographic sensitivity claim. Current wiring remains A0 LOW,
A1 exposure wiper, A2 excitation; ASA uses A4 excitation, A5 wiper and GND.

This receiver **requires the combined selector package**. A standalone staged
capture image lacks its ADC sampler and sensor helper. The builder deliberately
keeps the existing prefix exact; the combined packager audits two sensor-only
relocations: FRAME_LENGTH call0x34181332 to helper0x34200101, and manual table
pointer0x341816A4 to record0x343F9440. All UART recovery, HOLD, error engine and
other prefix bytes remain unchanged. Without the option, receiver/prefix/sector
reproduce the prior D8 build byte-for-byte.

The candidate uses a constant **1280-pixel line** at nominal160.8MHz, keeping
the requested0.5s endpoint inside16-bit coarse/frame limits: coarse62813,
frame64813, nominal500003.98µs after upward quantization. Frame length is at
least4336 and at least coarse+2000. The existing READ_OFFSET18 remains consistent
with ceil(18×1236/1280). Post-FRAME checks compare actual line/coarse/frame,
margin, applied analog code and applied digital gain with the latched record.
The3s first-sector/final-frame waits remain; autonomous-stop's1s deadline starts
after FRAME. These are bounded firmware deadlines, not measured new timing.

The existing152-byte front reservation now stores a **128-byte CKN1** record
and24zero bytes. It carries raw knobs, electrical positions, requested timing,
line/frame/manual settings, provisional ASA, validation flags and CRC32. The
first publication freezes it once: state3 means configured, state4 means the
post-FRAME applied checks had already passed. Later checks may update the RAM
record but never rewrite an already-offered first block. Slot magic, image
offset156, RAW10 payload size and trailing GXRE remain unchanged. Timestamp
and orientation are still unavailable. The host decoder reports the stored
validation state without upgrading configured metadata to applied evidence.

Offline candidate `tmp/bringup/knobs-capture-20261113/capture-v3` passed exact
HOLD/prefix/error audits,327 tests (four optional linked checks then covered
by25 passing linked HOLD tests), and baseline reproduction. Receiver SHA256
`8cd86fa71e1cd2422897558567b9c66035c66ca103cea537e50ad3ebd4d5caaa`.
Installation and live image qualification belong to the combined-package
campaign; this paragraph makes no new hardware or photographic-accuracy claim.
The user requested loading this candidate and testing it personally, without
another automated functional campaign. The half-second/8× endpoint and new
saved-image controls metadata therefore remain hardware-unqualified here.

Reproduce the frozen capture-v3 input to the combined packager with:

```powershell
python firmware/capture-raw/build.py `
  --out tmp/bringup/knobs-capture-20261113/capture-v3 `
  --flash --standby --error-blinks --magic-format --line-stream --async-stop `
  --sd-bus-width 4 --sd-clock-hz 25000000 --sd-clock-negedge `
  --sd-clock-negedge-init --sd-review-profile --sd-startup-opt `
  --ethernet-powerdown --sensor-single-frame --gpio-hold --knob-controls
```

The resulting standalone prefix SHA256 is
`8eabee637bec3d54c42dbf725a588c67b65f6d55c52f346d8bbcb73cd0a7bbc7`;
standalone sector SHA256 is
`d836c5ea1f432ebf63b2fd3759433eb6b240006276ffc54164511e47fbcd533c`.
These identify packager inputs, not the final combined image to program.

**November 13 current HOLD pin: Arduino D8 / CN14.1 / PD12.** The user
requested this substitution and reload without another test campaign.
`--gpio-hold` now emits schema5 for PD12; schemas1–4 retain their historical
meanings. PD12's former phase-marker output is disabled in this profile so
it cannot interrupt HOLD. RAM timing/status records and the separate PD0
exposure mirror remain. Boot assertion and final Standby release policy are
unchanged. Compiler/layout/package checks and complete NOR programming
readbacks passed. The user subsequently confirms D8 works; no new automated
capture or power test campaign was run. See the
[installed combined package and user confirmation](../usb-ptp/evidence/2026-11-13-d8-hold/README.md).
The D3 record below is historical.

**Historical November 13 D3 HOLD implementation:** that build asserted **PE9 /
Arduino D3 / CN13.4** before the original startup/UART guard, retains HIGH
through capture, saving, error display and recovery, and floats only this
pin immediately before Standby. An unexpected WFI return reasserts it.
The user moved HOLD after A3 failed to toggle externally in the standalone
pin test. This change does not drive A3 or integrate exposure/ASA ADC sampling.
PE9 uses the main VDD supply; it does not need an auxiliary supply-valid bit.

Contract schema 4 binds PE9; exact schema 3/PA2 and schemas 1/2/PD7 retain frozen
packages. The stackless 76-byte hook uses reserved padding at 0x34181DF0,
leaving the USB selector's tail at 0x34181E40 free. Original UART instructions,
addresses and all twenty literals remain exact. All 324 capture regression
tests pass, including linked PE9 shutdown checks; disabled-HOLD binaries still
match October 28. The capture-only candidate is an offline artifact: use
[D3 build and checks](evidence/2026-11-13-d3-hold/README.md),
[USB integration](../usb-ptp/README.md) and AGENTS.md for the separately
qualified combined package and latest bench state. The old A3 installation
remains [historical evidence](../control-smoke/evidence/2026-11-09-a3-live/README.md).
Normal exposure remains fixed, ASA is not integrated, and DMA sleep remains
unqualified. Schematic/assembly edits were deferred during D3 bring-up;
the [current assembly guide](../../docs/prototype/nucleo-assembly-guide.md)
now uses the subsequently selected and user-confirmed D8 connection.

**Single-frame normal firmware installed October 28:** the sensor automatically
stops after one exposure. The normal capture path retains unused Ethernet PHY
power-down, four-bit 25 MHz SD saving, guarded Standby, UART recovery and the
relocated error engine. Three cold cycles passed all eleven phase markers,
one observed exposure each and recovery. Awake slot 142 matched the original
camera RAM; cold slots 143 and 144 passed complete SD readback and visual
inspection. Slot 145 passed its first 2,560 of 3,730 sectors before testing
stopped at the user's request; that partial read is not full-image verification.
[Current build and qualification](evidence/2026-10-28-sensor-single-frame/README.md).

**October 30 DMA-sleep implementation:** `--dma-sleep` now supports the selected
single-frame 25 MHz profile as an opt-in candidate. Hardware qualification and
promotion are pending; this option does not change the installed firmware.
See [DMA sleep qualification](#sleep-during-complete-frame-sd-dma).
The [offline results and resume checkpoint](evidence/2026-10-30-sd-dma-sleep/README.md)
record the completed checks and the disconnected-bench boundary.

This integration captures the sensor's unchanged ten-bit samples as packed MIPI
RAW10 bytes, writes them directly to the native SDMMC2 interface, and retains
the existing UART recovery mechanism. It uses the container in
[raw-slots](../raw-slots/README.md); there is no FAT filesystem, image conversion,
compression or full-frame CPU checksum in the normal save path.

The selected error policy is now **five sets of numbered red blinks followed
by shutdown**, enabled explicitly with `--error-blinks`. Red still marks normal
startup before acquisition. The [code table and failure shutdown contract](ERROR_SIGNALS.md)
distinguish implemented detectors, reserved codes, UART recovery and the
separate successful-save path. The [error-signaling qualification](evidence/2026-10-26-error-handler-fix/README.md)
records the October 26 image, post-frame failure regression and real SD error.
The live bench state remains in [the checkpoint](../../AGENTS.md).

For fine phase timing, the optional [`--cycle-trace` profile](CYCLE_TRACE.md)
stores cycle-counter timestamps in fixed RAM slots. Its first qualified cold
run on October 25 captured 101 events, including 203.689 ms in ACMD41 negotiation and
159.403 ms in the multiblock data phase. The diagnostic completion stays awake
for guarded ST-LINK retrieval; normal Standby firmware was restored afterward.

## Current selected profile — October 28: single frame at 25 MHz with Ethernet power-down

The current error-blink Standby receiver is
`560a8734306436fe95bc1407031e70f1bc5b448949366e1bd007779c1736f646`,
with 64 KiB NOR sector
`79a379470927135bc03841098fe070912cad8275e91c5d5985cc066c294cf64e`
and ROM-loaded prefix
`6378483a91b560ffc6b31d74a9dd1205996a14c8030447ffddf7deddc9d23874`.
All recovery instructions/literals and the 1,536-byte error engine are
unchanged. The prefix substitutes one acknowledged context-setting burst for
a duplicate exposure-mode write; its production-only audit also checks the
two receiver CRC words and shifted post-recovery table pointers. Runtime
errors still execute from the checked copy at
`0x343C8000`, outside the frame. The earlier post-frame/real SD error signaling
tests are retained in [the error-handler evidence](evidence/2026-10-26-error-handler-fix/README.md).
The cold awake proof showed exactly one frame/exposure, zero explicit STOP
writes and stable autonomous standby. Three normal Standby cycles each passed
all eleven markers, one external exposure envelope and exact UART recovery;
guarded SBF=1/PDDS=1/STOPF=0 was observed afterward. Cold slots 143 and 144
passed full SD readback and visual inspection; awake slot 142 also matched
every image byte to original camera RAM. Slot 145 passed its first 2,560 of
3,730 sectors before the user stopped testing; complete-image verification is
not claimed for that slot. The installed NOR image is ready for the next
power cycle; the final live execution state belongs to the bench checkpoint.
See [the current installation and qualification
limits](evidence/2026-10-28-sensor-single-frame/README.md).

The selected `--ethernet-powerdown` option runs once after the receiver is
armed and flash's checked late-code load has completed, before SD initialization.
`board_eth_powerdown.inc` verifies the LAN8742 identity and stable BMCR, sets
power-down with one write, and verifies two readbacks. A stable already-down
PHY needs no write. It restores PF4/MDIO and PG11/MDC configuration and any GPIO
clock bits it added, leaving the PHY down through saving and shutdown. All
transactions and counter waits are bounded; a missing PHY, unsuitable clock,
unexpected register value or uncertain write produces a nonfatal `ETH1` RAM
record. It does not replace camera/SD errors or claim a power saving on failure.
RAM READ requests bypass the helper and do not infer or change retained PHY state.

All helper functions reside in the checked late region; the 15,804-byte early
load and 6,720-byte recovery prefix boundaries remain fixed. The helper itself
is outside the exposure-start path, but its work delays SD initialization and
the enlarged late image/BSS must be included in full-cycle comparisons. The
RAM candidate saved slot 126 with complete SD-to-original-camera-RAM equality.
The [campaign record](evidence/2026-10-28-ethernet-powerdown/README.md) separates
that proof, installation, cold-cycle readbacks and energy measurements.

The selected profile uses **four-bit SDMMC2 at 25 MHz, falling-edge host
launch during both identification and transfer, and rising-edge feedback input
sampling**. `NEGEDGE` changes transmit timing; receive selection stays at
`SELCLKRX=00`. GPIO speed 3, inherited compensation, 3.3 V signaling, the
PZSSD001 carrier are retained. The earlier successful25MHz qualification used
the27-ohm CLK resistor. The current CLK connection is a **direct jumper with
no series resistor**. The user clarified that this has been true throughout
the slew-rate and PIO/IDMA tests; earlier carried-forward resistor assumptions
in those records are superseded by the
[wiring correction](evidence/2026-10-27-sd-wiring-correction/README.md).
The automated CLK-only speed3/2/1 comparison failed the first CMD17 at every
setting under its recorded earlier wiring geometry.
On October 27 the user selected a **twisted CLK/GND pair** after reporting
successful cycles without probes, and moved SD GND to **CN3.8** and VCC to
**CN3.5 / main VDDIO (3.3 V)**. CLK remains direct, without a resistor.
This is the [canonical prototype wiring](../../docs/prototype/sd-breakout-benchmark.md).
Wire placement remains a known failure risk. October 28 baseline slot 122 and
Ethernet-power-down candidate slot 126 passed complete automated image
write/readback equality against their original camera RAM on this arrangement;
see [the campaign evidence](evidence/2026-10-28-ethernet-powerdown/README.md).
Those digital checks do not establish analog signal margins.
The current card is the
user's faster-initializing 64 GB-class card (122,507,264 logical sectors).
Check [the bench checkpoint](../../AGENTS.md) for the live probe and power state.

The RAM-only `--sd-clk-gpio-speed {1,2,3}` diagnostic changes PC2/CLK slew
while retaining CMD/DAT speed3,25MHz and the reviewed startup profile.
Its three matched binaries differ at only one selector byte, and a retained
GPIO record verifies the actual pin settings. All nine formal attempts
(three per setting) failed before image writes, so no full-image verification
or setting promotion was possible. The comparison did not change the installed
SD GPIO settings. See [the October27 comparison and failed-data analysis](evidence/2026-10-27-clk-slew/README.md).

The subsequent RAM-only `--sd-read-diagnostics` comparison holds the camera
in reset and retains a single-sector receive buffer even when CRC fails.
Three PIO and three IDMA reads at 25 MHz produced identical corrupted bytes;
a fresh 12.5 MHz PIO read matched the saved pattern. This strongly disfavors
CPU FIFO servicing. Subsequent matched controls isolate the CLK probe effect:

| Probe condition at 25 MHz | PIO | IDMA |
|---|---|---|
| Initial signal-probe-free condition | 3/3 CRC failures | 3/3 CRC failures |
| CMD + CLK + ground | 3/3 correct | 3/3 correct |
| CLK + ground only | 3/3 correct | 3/3 correct |
| Ground only | 3/3 CRC failures | 3/3 CRC failures |

All successful512-byte reads match the reference; all failures reproduce the
same corrupted bytes. Ground stayed connected across the CLK-only to
ground-only reversal, and CMD stayed disconnected. This identifies a CLK
probe effect on these isolated reads, not the analog mechanism. It does not
rule out a CMD-probe effect during a full capture/write cycle. See
[the four-condition evidence](evidence/2026-10-27-pio-idma-ground-only/README.md),
which links the preceding sealed records and the no-resistor wiring correction.
No new full-image write/read or cold-cycle qualification is claimed.
The diagnostic is opt-in, READ-only and never treats failed data as valid.

The subsequent October27 reproduction supports the user's reported need for
both probes in that earlier setup. With CLK alone, unchanged normal cold firmware
failed the first slot-header CMD17 at LBA0 with data CRC failure, before any
image-sector write. The exact earlier warm PIO helper then failed too, returning
the same512 corrupt bytes. Adding only CMD restored that helper's complete
512-byte equality and zero error/cleanup result. A both-probe cold run returned
to low current before the1.5s observer check, without the extended error sequence;
its new image and Standby flags were not reread. The earlier CLK-only passes
are not presently reproducible, so cold-versus-warm alone does not explain the
discrepancy. Camera STOP preceded the failed cold read by about37ms. See
[the current comparison and retained failure bytes](evidence/2026-10-27-cold-clk-only/README.md).
The physical cause remains unresolved; no production termination or electrical
margin is established by these probe-dependent outcomes.

The [25 MHz twenty-image campaign](evidence/2026-10-26-sd25-twenty/README.md)
qualified twenty complete RAM captures and same-speed readbacks on the user's
replacement 64 GB-class card with the logic probes removed. Every image matched
its original camera RAM, including four long exposures; two additional sensor
patterns and a later preservation reread also passed. Both IDMA and progressive
PIO writes were exercised with zero reported CRC/operation/cleanup errors.
Those RAM tests preceded the explicit promotion below. They did not establish
analog timing margins or a new energy baseline.
After the user illuminated the scene, [one additional real-scene capture](evidence/2026-10-26-sd25-lit-scene/README.md)
also passed complete same-speed source-RAM equality and recognizable image
inspection; it is separate from the twenty-image count.

`--sd-review-profile` enables the reviewed command, busy completion, abort and
ownership guards. `--sd-startup-opt` retains the 1 ms GPIO settling interval,
uses a 1 ms / 100 kHz initial clock train, reduces the inactive run-divider
settling delay to 1 microsecond, and reuses the validated SCR within that card
session. This assumes the existing board's card supply is already stable;
it does not qualify a newly switched or slowly ramping supply. The `SOP1` RAM
record verifies these intervals and the SCR cache behavior during inspection.

The separate **RAM-only `--sd-early-run-clock` experiment** moves the run-clock
transition to after CSD validation and before CMD7. Three alternating A/B
pairs passed complete original-camera-RAM/readback equality. The targeted
sequence improved by approximately 2.4 ms after removing the effect of frame
validation moving to a later phase; card initialization varied too much to
attribute a whole-cycle or energy gain. The normal installed Standby profile
is unchanged, and identification remains at 100 kHz. See the
[timing, safeguards and qualification limits](evidence/2026-10-26-sd-early-clock/README.md).

The image still uses one preannounced CMD25, conservative LINE publication and
asynchronous sensor STOP. A completely published slot uses polling IDMA;
otherwise the existing progressive PIO path starts without an added wait.
**The optional 10 ms DMA-tail wait is disabled:** at 12.5 MHz it timed out
without improving the approximately 321.6 ms storage phase. The observed warm
RAM cycle was 377.752 ms without the wait versus 386.271 ms with it; these are
not cold-start or energy measurements. See the
[startup trials](evidence/2026-10-26-sd-review/STARTUP-TRIALS.md) and
[selection rationale](NOTES.md#2026-10-26--select-reviewed125-mhz-startup-improvements-without-the-tail-wait-for-cold-qualification).
Receive-IDMA diagnostics, WFI during transfers and experimental electrical
settings are also disabled. **50 MHz remains unqualified:** successful writes
did not resolve repeated read CRC failures, including receive-IDMA trials.

The user explicitly selected 25 MHz for active firmware after these tests.
The cold awake flash image saved slot 47 and passed complete SD-to-original
camera-RAM equality and independent PNG decoding. The normal Standby image
then saved slot 48, returned to about 8.18 mA on the JS-fed Nucleo branch,
and passed first-attempt warm UART recovery. The guarded flag read observed
SBF=1/PDDS=1/STOPF=0; its `trial_entry_proven:false` limitation is retained.
Complete slot-48 readback and independent PNG decoding showed a recognizable
scene. Original camera RAM was lost in Standby, so slot 48 is not another
source-RAM comparison. Both installations passed independent physical reads
of all 64 KiB, with the following 4 KiB unchanged. See the
[promotion evidence and final bench state](evidence/2026-10-26-sd25-active/README.md).
The earlier [12.5 MHz qualification](evidence/2026-10-26-sd-review/FINAL-QUALIFICATION.md)
remains historical evidence. No new energy or power-loss qualification is claimed.

**Qualified 25 MHz Standby sector before the error-blink change:**
`c68593cebeddf5b9c24f85249505ae719dd1ea73d11f309e3a8553e9c1a9fa47`.
Exact recovery prefix:
`0592a543cb1e75b176e97f715f139a0a13d8a4d791ba44efd0ec94dc4f5b6754`.
Frozen awake/Standby hashes, source identities and the unchanged 15,804-byte
early-load boundary are in
[promotion evidence](evidence/2026-10-26-sd25-active/README.md).
The [review evidence](evidence/2026-10-26-sd-review/README.md) separates digital
waveforms, complete image readback, recovery and energy evidence.

### Build the selected profile explicitly

Historical defaults remain one bit, 25 MHz and the old launch phase; merely
omitting diagnostic options does not select this profile. These commands are
offline builds into **new** directories and never program the target:

```powershell
# RAM scene capture; stays awake for inspection and original-frame comparison.
python firmware/capture-raw/build.py --out tmp/bringup/raw-reviewed25-single-frame-ram `
  --sensor-single-frame --error-blinks --ethernet-powerdown --magic-format --line-stream --async-stop --transport idma `
  --sd-bus-width 4 --sd-clock-hz 25000000 --sd-gpio-speed 3 `
  --sd-clock-negedge --sd-clock-negedge-init --sd-review-profile --sd-startup-opt

# Cold-boot awake image; retains the frame and startup proof.
python firmware/capture-raw/build.py --out tmp/bringup/raw-reviewed25-single-frame-awake `
  --flash --sensor-single-frame --error-blinks --ethernet-powerdown --magic-format --line-stream --async-stop --transport idma `
  --sd-bus-width 4 --sd-clock-hz 25000000 --sd-gpio-speed 3 `
  --sd-clock-negedge --sd-clock-negedge-init --sd-review-profile --sd-startup-opt

# Same selected capture path, followed by guarded final Standby.
python firmware/capture-raw/build.py --out tmp/bringup/raw-reviewed25-single-frame-standby `
  --flash --standby --sensor-single-frame --error-blinks --ethernet-powerdown --magic-format --line-stream --async-stop --transport idma `
  --sd-bus-width 4 --sd-clock-hz 25000000 --sd-gpio-speed 3 `
  --sd-clock-negedge --sd-clock-negedge-init --sd-review-profile --sd-startup-opt
```

These use the normal scene and 1,428-line exposure defaults. Single-frame
operation and Ethernet power-down are explicit selections; omitting
`--sensor-single-frame` reproduces the preceding explicit-STOP behavior.
Do not substitute `--power-probe ethernet-powerdown`; that RAM-only experiment
adds a diagnostic hold and restores the PHY afterward. Do not add
`--raw-dma-tail-wait`, `--sd-idma-read`, `--dma-sleep` or electrical trial flags.
With `--error-blinks`, capture failures shut down in both awake and Standby
profiles; "awake" describes successful diagnostic completion only. Omit the
option when reproducing the historical solid-red failure-park firmware.
The selected startup flash admission also excludes `--cycle-trace`, preinit,
snapshots, poison and pattern diagnostics; use a separately bound RAM build
for those experiments. Flash installation still requires exact build/recovery
admission and independent readback; compilation alone is not qualification.

### Diagnostic gap between sensor STOP and SD initialization

`--sd-init-gap-ms 200` adds a temporary power-attribution experiment to the
selected Ethernet-powerdown profile. It waits for the existing validated FRAME
and acknowledged sensor STOP, then waits 80,000,000 DWT cycles at the checked
400 MHz configuration before issuing any SD command. The frame/STOP wait and
the gap both have finite failure bounds; failed guards use normal failure
cleanup. The normal streaming and image-validation rules remain in force.

```powershell
python firmware/capture-raw/build.py --out tmp/bringup/raw-sd-gap-standby `
  --flash --standby --error-blinks --ethernet-powerdown --sd-init-gap-ms 200 `
  --magic-format --line-stream --async-stop --transport idma `
  --sd-bus-width 4 --sd-clock-hz 25000000 --sd-gpio-speed 3 `
  --sd-clock-negedge --sd-clock-negedge-init --sd-review-profile --sd-startup-opt
```

Omit `--standby` for a cold-boot awake diagnostic, or omit both `--flash` and
`--standby` for a RAM diagnostic. The latter retains the `GAP1` record and frame
for inspection, but a warm RAM run does not reproduce cold card startup. The
builder accepts only 0 (default) or 200 ms, requires `--ethernet-powerdown`, and
rejects incompatible diagnostic profiles, including `--cycle-trace`.

The existing PD12 marker output emits event 11 (`sd_init_gap_begin`) after STOP
and event 12 (`sd_init_gap_end`) after the wait; SD-init event 4 follows them.
The separate 64-byte `GAP1` proof records entry, FRAME, STOP and gap timestamps,
the requested cycle count, frame/STOP validity and zero SD command counts at
the boundaries. Normal phase IDs 1–10 retain their meanings. RAM READ operations
leave the gap proof zero; Standby does not retain a complete inspectable SRAM
record, so cold measurements also use the external markers.

This separates **host-command activity** from capture. The SD card remains
powered and can perform internal work before its first command. The sensor and
receiver rails stay powered after STOP, and the CPU runs an awake wait. The gap
plateau therefore includes the board, CPU, stopped camera/receiver and powered
uninitialized card; it is neither isolated SD idle current nor sensor-only
power. Ethernet stays powered down. Do not compare the intentionally extended
cycle's total energy as a production optimization.

Omitting the gap reproduces the installed Ethernet candidate's receiver,
recovery prefix and full 64 KiB sector byte-for-byte. The diagnostic retains the
15,804-byte early load and error engine; its prefix changes only the two approved
receiver-CRC literals. Build identity is separate from hardware qualification.
See the [gap campaign evidence](evidence/2026-10-28-sd-init-gap/README.md) for the
measured results and final restored firmware.

## Historical October 26 capture: v23 default phase at 12.5 MHz

Before the falling-edge and startup work, the user requested a slower clock
for precise logic capture. The earlier `flash125-v23` Standby image was restored:
four bits, 12.5 MHz, default launch phase, speed 3 and unchanged compensation.
The 27-ohm CLK resistor remained and all six SD signals were probed. Full flash
readback and the following 4 KiB guard passed; no card erase was needed.

One cold capture showed all 3,730 packets in slot 16 accepted, all four lane
CRCs valid, and final CMD12 DAT0 busy of 819.108 microseconds. This checked the
recorded bus transaction; it did not establish new image readback or energy
qualification. That saved trace used rising-edge decoding at 250 MS/s with
offset 8 (+32 ns), CMD=CH0, CLK=CH1 and DAT0..3=CH2..5. This decoder offset is
specific to that historical capture, not a receiver setting or a default for
the selected profile. See
[saved evidence](../../tools/saleae-sd-native/evidence/2026-10-26-sd125.json).

## Historical October 25 qualification: four-bit SDMMC2 at 25 MHz

The October 25 PZSSD001/SanDisk Extreme 32 GB setup used **four-bit SDMMC2,
25 MHz, NEGEDGE launch phase, GPIO speed 3 and unchanged compensation**, with
**27 ohms in series with CLK midway along the jumper wire**. The six SD signal
probes had been removed for those tests; only NRST, recovery UART and analyzer
ground remained. This is a historical profile, not the current selection.
Its explicit reproduction command is:

```powershell
python firmware/capture-raw/build.py --out tmp/bringup/raw-flash25-standby `
  --flash --standby --magic-format --async-stop --line-stream `
  --sd-bus-width 4 --sd-clock-hz 25000000 --sd-clock-negedge
```

See the
[qualification record](evidence/2026-10-25-sd25-crc/QUALIFICATION.md) for the
complete results, installation hashes and measurement limits.

Three cold capture/save/Standby cycles measured a median **419.518 ms /
229.913 mJ**, versus **578.942 ms / 309.532 mJ** at four-bit/12.5 MHz:
**27.5% less total time and 25.7% less energy**. Each passed first-attempt warm
UART recovery, an independently attributed Standby flag, full slot readback,
independent PNG decoding and recognizable scene inspection. Original capture
RAM was lost in Standby, so these three readbacks are not source-RAM comparisons.
This is current-onset-to-stable-plateau energy for the JS-fed Nucleo branch,
not isolated MCU or battery energy. Resistor/probe/launch-phase and slot-position
differences prevent attributing the complete improvement to frequency alone.

Probe-free tests passed complete SD-to-original-RAM comparisons for a retained
pattern image, a fresh normal scene, a 230.597 ms exposure and a cold flash
capture. The long exposure used progressive PIO and began writing 9.434 ms
before FRAME; all twenty immediate LINE snapshots matched final RAM. The cold
awake capture used IDMA and saved the complete slot in **169.826 ms** from first
submission to payload completion. That single counter result is separate from
the complete-cycle measurements and does not isolate card programming time.

At that historical checkpoint, the installed 64 KiB sector SHA-256 was:
`79c7c4ef3fb7d06baf3c2fb16dccaae4cd7f585c2319af7065f939bd006a39cd`.
The full NOR readback matched and the following 4 KiB remained unchanged.
Exact recovery prefix:
`6858d267f89814ba87326dde34e3c763b0fb6a2c5c82ab437ea3bf19a0eaf5b7`.
Every recovery instruction and literal and the 15,804-byte early load are
preserved; only the two reviewed receiver-CRC data words differ from v23.
CRC, width, clock, ownership and idle checks remain enabled. The on-media
format and exposure are unchanged. Check [the current bench state](../../AGENTS.md)
before any hardware work.

## Historical v23 fallback: four-bit SDMMC2 at 12.5 MHz

The earlier full-pin PZSSD001 baseline ran **native four-bit SDMMC2 at 12.5 MHz,
3.3 V, GPIO speed 3, with no compensation modification**. Build this profile
explicitly with `--sd-bus-width 4 --sd-clock-hz 12500000`; omitted options
retain the historical one-bit/25 MHz defaults. SCR support, accepted ACMD6,
host CLKCR and selected width must agree. The
[driver contract](../sd-storage/README.md#explicit-four-bit-build) and
[wiring guide](../../docs/prototype/sd-breakout-benchmark.md#october-24-replacement-pzsmocn-pzssd001-full-pin-breakout)
describe the pins and negotiation.

Three cold capture/save cycles on the same SanDisk Extreme 32 GB passed
complete slot readback, independent PNG decoding, recognizable scene inspection,
warm UART recovery and an independently attributed Standby flag. Median cycle
time is **578.942 ms**, energy **309.532 mJ**, and first payload submission to
full-slot commit **327.321 ms (5.834 MB/s image payload)**. Compared with
the original carrier at one bit/25 MHz, the measured medians are **34.4% less
cycle time, 31.3% less energy and 48.3% less storage time**. This compares two
carrier/clock configurations; the added LED and CLK/CMD probes are not isolated.
Energy is the JS-fed Nucleo branch, not production battery energy.

Separate deterministic and 230.597 ms exposure captures matched every saved
image byte to original camera RAM. The long exposure began writing 4.711 ms
before FRAME, and twenty immediate LINE snapshots matched final RAM. Original
camera RAM was lost in Standby during the three measured cycles, so those
readbacks are not original-RAM comparisons.

At this earlier checkpoint 25 MHz was unresolved: reads passed, but default-slew and fixed-compensation
writes failed CRC checks; a low-slew trial failed its first header read. Initial
CMD8 failures disappeared after attaching CLK/CMD probes, without an established
cause. No CRC/idle checks were relaxed. See the
[complete results, diagnostics and verification record](evidence/2026-10-25-sd-fourbit/README.md).

The historical v23 64 KiB sector fully read back as
`bb31867394a4e0d0fb9ab3f9fa96d0d16ffc7256e2a274db74be4f11f9cfdc14`;
the following 4 KiB remained unchanged. Prefix
`09fb59cfed0f715927e76f32d5f74187e4c2f1702a70ce192e0d17dcee2f822a`
keeps the reviewed recovery instructions and 15,804-byte early load. The
on-media format and exposure remain unchanged. After verification the target
was left powered in an idle **awake RAM READ park**, not Standby; the next
normal cold boot then used v23. The 25 MHz profile above supersedes that
installed-image checkpoint.

### Write-time budget at 12.5 MHz

For the measured four-bit profile, 1,909,760 slot bytes at 6.25 MB/s require
**305.562 ms of payload clocking**. Each of the 3,730 packets also has start,
CRC16 and end bits on each parallel data line: 18 clocks per packet, or
**5.371 ms**. Against the measured **327.321 ms** median first-submission-to-commit
interval, **16.389 ms remains** for CRC responses, turnarounds, command/status
handling, card-busy pauses and host gaps. This is a calculated budget using the
configured clock, not a direct measurement of DAT0 busy. Card busy alone cannot
be assigned all of that residual.

The old one-bit/25 MHz payload clocking requirement was 611.123 ms, with a
632.876 ms measured write interval. Nonpayload time is therefore about 21.75 ms
in both configurations; the observed speed gain nearly equals the serialization
gain. The separate approximately 216 ms SD initialization is excluded here.

One preannounced CMD25 lets the card accept successive blocks whenever ready.
The SD protocol permits programming earlier data while buffering later data;
the amount of internal overlap is not exposed by our counters. While DAT0 is
busy the host must wait. See the SD Association's
[data packet framing](https://www.sdcard.org/cms/wp-content/themes/sdcard-org/dl.php?f=Part1_Physical_Layer_Simplified_Specification_Ver6.00.pdf)
and [write buffering rules](https://www.sdcard.org/cms/wp-content/themes/sdcard-org/dl.php?f=Part1_Physical_Layer_Simplified_Specification_Ver5.10.pdf),
and the [counter interpretation constraint](../sd-storage/NOTES.md#2026-10-25--do-not-treat-driver-timing-counters-as-isolated-card-programming-time).

## October 24 replacement-card baseline

The user-labelled SanDisk Extreme 32 GB has completed three cold capture/save
cycles on the **original seven-pin carrier, one-bit SDMMC2 at 25 MHz**, with
unchanged v18. Median complete cycle: **882.627 ms / 450.788 mJ**, current onset
to qualified Standby plateau on the JS-fed Nucleo branch. Median payload-to-card
ready was **632.854 ms (3.017 MB/s image payload)**. The old 64 GB card's same-v18
single recorded cycle was 780.173 ms / 411.753 mJ; its 116.164 ms initialization
was shorter than the SanDisk's 220.053 ms median. These small samples do not
establish general card rankings.

All three fresh slots 0-2 passed complete readback, markers/front metadata and
independent PNG decoding, with SBF=1 attributed to each cycle. Frames were near
black; original capture RAM was lost in Standby. Full results, reproducible
compact energy sums, recovery findings and limitations are in the
[SanDisk baseline archive](evidence/2026-10-24-sandisk-extreme32/README.md).
No NOR programming or four-bit change occurred. After readback, the board was
left powered at an idle RAM READ terminal, rather than another normal capture.

## Selected layout: v18 front metadata slots

The selected format moves the former 152 trailing padding bytes immediately
after the leading magic. It keeps the same **3730 sectors per image** and one
announced CMD25. The user prefers this simple fixed-slot format for its expected
mapping to future NAND storage, independently of the current SD timing result.

**V18 established this front-metadata format; the selected 25 MHz profile retains it.** The historical v18 complete
64 KiB NOR sector readback matched
`174424c6792f96c72e336fc68e442474e9da665718552d3239a772d59ba73e2e`;
the following 4 KiB remained unchanged. Its exact recovery prefix is
`9401bed4076d6e9e4d2e4f9236661faf7b8f0e051cb332ea4dcbba09da336eba`.

| Slot byte offset | Contents | Bytes |
| ---: | --- | ---: |
| 0 | Leading `GXR2` magic | 4 |
| 4 | Reserved photo metadata | 152 |
| 156 | Unchanged 1120 × 1364 packed RAW10 image | 1,909,600 |
| 1,909,756 | Trailing `GXRE` completion magic | 4 |
| | Total | 1,909,760 |

The first sector therefore contains occupancy, all 152 metadata bytes and the
first 356 image bytes. A directory listing can read just this sector to obtain
occupancy and metadata. Completion remains unknown until the last sector is
read; a leading magic is not a successful-save indication. The metadata region
is opaque and explicitly zeroed before acquisition for now. Timestamp, date,
orientation and other field schemas remain deferred; zeros are not a valid
capture date.

`GXR2` identifies the new image offset. The host utility also recognizes the
previous `GXRS` format, whose image begins at offset 4. Both formats have the
same stride and may coexist on the card: allocation skips every non-erased
first word, including both markers and unknown values. This transition requires
**no erase or rewrite of existing photos**. The
[format and directory/extraction utility](../raw-slots/README.md#front-metadata-magic-slots-selected-october-24)
document the read behavior.

Camera DMA now writes at `0x340000A0`, 156 bytes after the word-aligned slot
buffer at `0x34000004`. No image copy is introduced. Metadata is prepared before
any prefix can be sent and remains unchanged through saving. Producer
publication includes the 156-byte prefix, but still withholds the final sector
until validated FRAME, successful sensor STOP and guard checks. The one-CMD25
PIO/IDMA choices and conservative 64-line holdback remain unchanged.

The trailer is now the final word of the slot. Consequently, the original
32-byte camera guard and persistent 32-byte end guard overlap by 28 bytes.
They use a consistent nine-word sequence: original guard words 0–7, end guard
words 1–8. Publishing `GXRE` replaces only word 0; the end guard remains intact.
Two independently initialized guards at these addresses would corrupt each
other.

**Qualification checkpoint:** The four generated capture/integration tests
pass, including ARM-linked allocation geometry, nonzero retained-SRAM metadata
initialization, arbitrary metadata preservation, final-sector withholding and
corruption of every distinct overlapping guard word. All twenty format/host
tests pass, including mixed-format extraction and one-sector directory reads.

The new RAM builds also passed full SD readback against original camera RAM:

| Path | Verified result |
| --- | --- |
| Deterministic capture, slot 7 | All 1,909,600 image bytes matched RAM; GXR2, 152 zero metadata bytes and final GXRE were valid |
| Long-exposure capture, slot 8 | The same full comparison passed; progressive PIO started before FRAME, and twenty immediate LINE snapshots matched final RAM |
| Existing GXRS photo, slot 0 | Full readback after the new captures remained byte-identical to its original deterministic image |
| Installed flash capture, slot 9 | Normal cold boot, first-attempt warm UART recovery, exact early park and independent SBF=1 passed; the complete saved scene reconstructed and was visually inspected |

Both deterministic payloads have SHA-256
`5edaa1705f76b8434993271c86e71d5d83bce1c0ec7272caeec9564594279c1e`.
The 230.597 ms exposure test submitted its first write **9.447 ms before FRAME**;
SD was ready 213.383 ms before FRAME. The twenty LINE snapshots cover 10,240
bytes and provide sampled memory-visibility evidence, not a hardware AXI-drain
guarantee. This run did not exhaust its published prefix, so it does not qualify
prolonged physical FIFO starvation. The card was not erased for the layout
change.

The slot-9 readback contains the expected markers and zero metadata, and
independent PNG decoding agrees with the saved RAW bytes. The image shows the
lit panel, cables and notebook. Original camera RAM was lost in Standby, so
this cold test does not claim the original-RAM equality provided by slots 7–8.
The UART recovery detector recorded nine good pulses and zero bad pulses;
Standby was established independently without an intervening power-off.

A separate directory test read exactly one sector each for slots 0, 7, 8 and 9
before the cold capture: old slot 0 and new slots 7–8 were occupied, all new
metadata bytes were available, and slot 9 was free. Completion correctly
remained unchecked by those first-sector reads.

See the [front-metadata evidence](evidence/2026-10-24-front-metadata/README.md)
for exact builds, readbacks and final bench state. This is functional layout
qualification, not a fresh time/energy comparison. The v17d measurements below
remain historical results, not a v18 speed or energy baseline.

The final extra normal cold boot left the target powered at the low-current
plateau, **4.892723 V / 8.078679 mA**, at 19:02:04.963439 UTC. Its expected
slot 10 and SBF were not reread. Events 1–9 decoded and the final pulse remained
unidentified; this handoff is not another image/Standby-qualified sample.
JS110 stopped cleanly and restored range 128, COM8 was closed and BREAK
released, Logic 2 was left running, and no bench helper remained active.

## Historical prototype and measurements: v17d magic slots

The preceding prototype was **v17d capture → magic RAW slot → Standby**, using
one announced multiblock write and the existing PE6 UART recovery guard. Its
installed 64 KiB sector is
`2ad7168302fe05b928b2b1aa62ef9732dfeab0d61e6092de2c086412d4485880`.
The flash executable is byte-identical to v17c: v17d corrects the explicit
erase operation in the RAM maintenance build, which flash capture cannot enter.
The early load remains 15,804 bytes; the recovery instructions and literals are
unchanged. See the [magic-slot evidence archive](evidence/2026-10-24-magic-slots/README.md)
for exact builds, readbacks, measurements, failure evidence and final bench state.

Each fixed **3730-sector** slot starts at `slot_index * 3730`, including LBA 0.
There is no superblock, generation, allocation table or separately written
PARTIAL/FULL header. The complete object is:

| Contents | Bytes |
| --- | ---: |
| Leading `GXRS` magic | 4 |
| Unchanged 1120 × 1364 packed RAW10 image | 1,909,600 |
| Trailing `GXRE` completion magic | 4 |
| Zero padding | 152 |
| Total | 1,909,760 |

The card is explicitly erased during commissioning. Allocation scans the first
sector of each slot and uses a slot only if its first four bytes all equal the
erased byte reported by SCR `DATA_STAT_AFTER_ERASE`. Any other word is occupied,
including malformed magic; a read error stops allocation. Normal boot never
formats, and a full card preserves existing images. The
[format and extraction utility](../raw-slots/README.md#magic-slot-format-selected-october-24)
retain support for the older header-based format.

Its capture/save sequence was:

1. Put `GXRS` at `0x3400000C`; arm camera DMA at the 16-byte-aligned
   `0x34000010`, immediately after it. Seed separate image-boundary and
   post-slot guards.
2. Load the remaining storage code after receiver arm, then initialize SD and
   scan for the first erased slot while acquisition continues.
3. Wait for a safely published complete sector. The present conservative
   64-line holdback first publishes **89,600 image bytes**, yielding 175 complete
   slot sectors (89,600 bytes including the magic). It does not yet start at
   the first 512 image bytes.
4. Send `CMD55 → ACMD23(3730) → CMD25(slot LBA)` once. If the entire validated
   object is already available, use hardware IDMA. Otherwise feed only published
   sectors with CPU PIO and SDMMC hardware flow control, continuing the same
   CMD25 as more data becomes available.
5. Validate FRAME, stop the receiver and sensor, and check both guards. Only
   then replace the original image-boundary guard with `GXRE` and 152 zero
   padding bytes, publishing the final sector. Camera errors return to the SD
   owner for bounded transfer cleanup; callbacks do not park inside CMD25.
6. Require complete data transfer, CMD12, fresh READY/TRANSFER, DAT0 high and
   idle host state. Check final guards, deinitialize SD, and enter Standby.

The entire approximately 1.91 MB slot buffer remains in RAM throughout capture
and saving. It is a linear producer/consumer buffer, not a small circular FIFO;
transmitted memory is never recycled during acquisition. The separate 256 KiB
buffer is for maintenance readback. DMA sleep remains disabled. The current
hardware is still one-bit SDMMC at 3.3 V; four-bit operation is future work.

The first explicit erase exposed an SDMMC R1b busy-timer error: CMD38 inherited
the preceding SCR read's two-second timer at 25 MHz. The card later reported
READY and DAT0 high, but the host retained its timeout/busy state. The original
600-second software timeout remains a failed erase record; it does not mean
the card required 600 seconds. A bounded host recovery established idle without
reset or power cycling. V17d sets 100 kHz and a hardware timer longer than the
requested erase timeout before CMD38, restoring the previous clock/timer only
after fresh idle proof. The corrected full-card erase completed; twenty sampled
sectors matched the SCR-reported erased byte. This is not a readback of every
sector or proof of physical NAND placement. Details are in the
[SD driver documentation](../sd-storage/README.md#scr-and-explicit-whole-card-erase).

Functional qualification:

| Path | Verified result |
| --- | --- |
| Deterministic RAM capture, slot 0 | Complete SD object equals the original camera RAM; PNG decoding matches every sample |
| Long-exposure RAM capture, slot 1 | Same complete comparison, plus twenty immediate LINE snapshots; progressive PIO began before FRAME |
| Normal awake flash scene, slot 2 | Complete SD object equals the retained camera RAM; independent PNG decoding passed |
| Standby flash, slots 3–5 | All three cold cycles passed warm recovery, independent SBF checks, full slot readback and PNG/sample decoding; original camera RAM was lost in Standby |

The long diagnostic used coarse exposure 30,000, frame length 32,000 and a
nominal 230,597 µs exposure. Recorded 400 MHz DWT timestamps put first write
submission **9.451 ms before FRAME** and SD readiness **213.447 ms before FRAME**.
This qualifies the overlap path; it is not the normal cold-cycle timing or
energy baseline. It did not exhaust the published prefix, so prolonged physical
FIFO starvation is still covered by the register model rather than this run.

Three fresh cold cycles per build were measured from current onset to stable
Standby plateau on the JS-fed Nucleo branch:

| Metric | Header-format v16 | Magic-format v17d |
| --- | ---: | ---: |
| Median complete cycle | 997.516 ms | 998.118 ms |
| Cycle range | 796.301–1041.987 ms | 983.274–1016.510 ms |
| Median measured energy | 549.897 mJ | 536.883 mJ |
| Energy range | 444.034–582.389 mJ | 528.532–546.401 mJ |

There is **no demonstrated speed gain**: the median increased by 0.602 ms
(0.060%). Median measured energy decreased by 13.014 mJ (2.367%). The card was
erased between groups, and scan positions and internal card state differed;
three samples do not isolate the firmware change or establish a statistical
advantage. These are board-branch measurements, not production battery energy.
The earlier v16 result below is a separate historical baseline.

All six comparison cycles passed warm recovery, independent SBF checks and
complete saved-image readback. Their PNG samples match the retrieved RAW bytes;
the original camera RAM was lost in Standby, so this is not an original-frame
comparison. Separate awake captures above provide that comparison. All three
candidate scenes were also visually inspected and showed the discernible LED
panel and bench. The strict decoder identifies events 1–9; the final pre-WFI
pulse remains unidentified, with Standby established independently. Slot 0 was
reread after the later saves and still matched its original deterministic image.

The final extra normal cold boot returned to the low-current plateau at
**4.892311 V / 8.075647 mA** at 17:56:22.939300 UTC. Its expected slot 6 and SBF
were not reread, so it is not another qualified comparison sample. JS110 stopped
cleanly and restored range 128, leaving target power on; COM8 was closed and
BREAK released. The v17d image remained installed at that checkpoint. The tables
below retain the earlier firmware measurements as historical evidence.

The two magic words are completion markers, **not a payload checksum or a
power-loss guarantee**. Logical erase and ACMD23 do not expose or reserve
physical NAND. The object stores no exposure, timestamp or orientation metadata;
exposure telemetry is currently retained only in RAM/evidence. Automatic
reclamation, deletion, allocation hints and on-camera PNG/PTP export remain
deferred. Host extraction reconstructs RAW or PNG16 with `sample << 6`.

## Historical measurements: v12–v16

The preceding prototype was **RAW v16, polling IDMA with whole-image ACMD23
preannouncement and asynchronous sensor STOP, followed by Standby**. Its
programmed 64 KiB sector is
`285fba4951f88deb12033e7b3c2948c802371862982da5a8e304c6cae35fb58f`.
The earlier chunked LINE path remains selectable. The new option waits for
validated FRAME before writing; on this card, cold SD initialization already
finishes after FRAME, so this adds no observed wait. Early receiver load remains
15,804 bytes and the recovery instructions are unchanged.

Three fresh cold runs per build gave the following medians, measured from
current onset to stable Standby plateau on the JS-fed Nucleo branch:

| Metric | Chunked v15 | ACMD23 + one CMD25, v16 |
| --- | ---: | ---: |
| Total cycle | 796.377 ms | 780.385 ms |
| Energy | 435.297 mJ | 426.796 mJ |
| Payload submission through final card readiness | 633.320 ms | 626.438 ms |

The observed total reductions are 2.01% in time and 1.95% in energy. The payload
improvement is 6.882 ms (1.09%). SD initialization also varied by about 9.6 ms
between group medians; scan positions and card internal state differed. Do not
attribute the entire cycle difference to preannouncement, or separate the hint's
effect from the single-transaction effect. See the
[preerase experiment](evidence/2026-10-24-preerase/README.md) for every run,
readback qualification and exact final bench state.

The following measurements describe the earlier RAW qualification.
The preceding v12 three-run baseline reached hardware-confirmed Standby and passed first-attempt
warm PE6 UART recovery. Separate deterministic and cold scene captures passed
complete SD-to-RAM byte comparisons. The forced-overlap LINE test also checked
each immediately published tail before SD could conceal premature publication.
See the [durable evidence](evidence/2026-10-24-raw-slots/README.md) for exact
builds, positive and failed experiments, and readback limits.

Final review found that fixed SRAM could retain the late-loader success marker
across a warm reset. V15 clears that marker before camera initialization; only
the current boot's verified loader can authorize late-code failure cleanup.
Its early load stays 15,804 bytes and its recovery instructions are unchanged.
A separate v15 cold smoke run passed Standby/SBF, first-attempt UART recovery,
and complete slot-8 readback with independent PNG decoding. It measured
0.778143 s / 0.424945 J using the same criteria. This single run is not a new
three-run baseline; its original sensor RAM was lost on entering Standby.

| Same measured boundary: current onset → stable Standby plateau | Previous PNG v66c | RAW v12 |
| --- | ---: | ---: |
| Median of three cold runs | 2.057802 s | 0.793888 s |
| Measured JS branch energy | 1.061503 J | 0.441400 J |

The observed reductions are 61.4% in duration and 58.4% in measured energy.
These are Nucleo branch measurements, with the existing USB/debug bypass and
instrument-calibration limitations. Scene, format and card-state differences
prevent attributing the whole improvement to one change. RAW cycle duration
ranged 0.789634–0.807867 s and energy 0.431091–0.441541 J. The card and board
remain physically supplied; Standby plateau current was 8.08–8.19 mA.

The strict timing decoder directly identifies events 1–9 in these runs. Its
last pulse fails the pre-WFI width tolerance and remains unidentified; Standby
is established independently by the warm-recovery SBF checks. Payload transfer
through final padded-sector readiness took 632.2–634.2 ms. Reset release to the
first observed exposure strobe took 22.60–22.82 ms.

An early IDMA trial reported SD protocol success but saved zero payload bytes.
Full readback caught the failure. STM32N6's SDMMC2 configuration-port security
attribute overrides the DMA master's security setting: the port and master must
both be secure before reading the secure camera SRAM. The runtime now verifies
both attributes, without weakening SRAM protection. A successful controller
status is therefore insufficient evidence of a correct image.

## Build and ownership

`build.py` is an offline builder. It verifies the frozen v66c receiver and prefix
sources before applying explicit transformations, then writes all transformed
sources, binaries, listings and hashes into a new output directory. Vendor
sources and the installed STM32 GNU toolchain remain the same pinned dependencies
used by `capture-sd` and `capture-packed`.

```powershell
python firmware/capture-raw/build.py --out tmp/bringup/raw-example `
  --magic-format --line-stream --async-stop --pattern diagonal `
  --sd-bus-width 4 --sd-clock-hz 12500000 --sd-gpio-speed 3 `
  --sd-clock-negedge --sd-clock-negedge-init --sd-review-profile --sd-startup-opt
```

The default output is a RAM test image. It must be entered through a verified
early recovery and SRAM bridge; the build command never connects to hardware.
Only the bench owner operates instruments. The selected full-pin carrier uses
native four-bit 3.3 V SDMMC after SCR/ACMD6 negotiation; it is not QSPI and does
not switch to 1.8 V signaling. The historical seven-pin carrier uses one bit.

The image's privileged top-level entry owns its CPU/FPU context and never returns
to a C caller. Its completion branch records and clears only its inactive owned
FP context after all work has finished. This is not a reusable context cleanup
routine for a returning function. Success requires a fresh terminal proof,
idle/deinitialized card, disabled caches, exact immutable code and the expected
park address. A failure report alone does not authorize a power cycle.
The selected `--error-blinks` capture path instead performs its own explicit
[failure shutdown](ERROR_SIGNALS.md#failure-shutdown-and-storage), retaining
the nonzero error and never publishing a successful storage-idle proof.

## Historical v12–v16 capture and storage paths

This section preserves the earlier header-based implementation and experiments.
The magic-slot sequence above supersedes its addresses, header writes and
publication rules for the selected prototype.

The camera retains the previously qualified ForceRx/lane sequencing and the
idle-checked receiver-data disable before sensor STOP. Sensor output datatype
is `0x30`, while its sample depth remains ten bits; CSI treats it as opaque
eight-bit transport data. The frame is 1,909,600 bytes at `0x34000000` with an
independent 32-byte guard immediately after the true image boundary. V16 also
allocates a separate guard after the padded 1,909,760-byte sector extent.

After arming capture, the remaining storage code loads from NOR and SD
initialization runs while camera DMA and its interrupts continue. The selected
LINE producer publishes conservative completed prefixes; the complete-frame
producer remains available as a fallback. The current card finishes acquisition
before cold SD initialization completes, so the overlap improves readiness but
cannot make this card accept the first sector during that cold frame.

The slot layer scans valid headers for the first FREE slot. With
`--whole-image-preerase`, it waits for validated FRAME before writing PARTIAL,
then checks the original guard and replaces that boundary area with exactly
160 zero padding bytes.
The separate post-padding guard remains live. This avoids copying the full frame
or placing the final sector in a separate transaction. The driver sends
`CMD55(RCA) → ACMD23(3730) → CMD25(payload LBA)`, transferring all 3730 sectors
in one IDMA request. CMD12 and fresh card-ready checks still terminate the write;
ACMD23 is a preparation hint, not automatic transfer termination.

FULL is a separate header write after payload completion, sensor STOP and the
post-padding guard check. The driver then deinitializes before Standby. Without
the option, the original published-prefix chunks and separate padded final
sector remain unchanged. That path preserves before-FRAME streaming for future
cards which finish initialization sooner.

The available `--line-stream` producer can publish conservative prefixes before
FRAME; the whole-image option waits for FRAME even when this producer is enabled.
Its separate [LINE qualification procedure](LINE.md) explains the
64-line holdback, immediate ISR snapshots and forced-overlap diagnostic. The
linear frame buffer is retained in full; transmitted memory is never overwritten
or recycled while camera capture is active.

The optional `--async-stop` experiment starts the same STOP command after the
qualified data-disable sequence, but polls its acknowledgement and standby state
once per nominal millisecond while IDMA writes run. It does not change the sensor
command order. A failed or timed-out poll is deferred until the active SD call
returns; it never parks the CPU in the middle of a healthy IDMA transaction.
The slot is not marked FULL until sensor STOP completes. This option requires
IDMA because CPU-serviced FIFO transfers cannot tolerate an I2C polling delay.

The separate `--dma-sleep` experiment permits shallow WFI inside the IDMA data
wait only for transfers begun after full camera validation and sensor STOP.
Earlier transfers retain polling. The driver requires an active 1 ms SysTick,
enabled interrupts, shallow sleep and retained SRAM/SD/security clocks; it
changes none of those conditions. The owner explicitly enables the required
AXISRAM1–6, ACLK/ACLKNC, RIFSC/RISAF and SDMMC2 sleep clocks using set aliases
that preserve unrelated bits. It clears only the debugger's `DBG_SLEEP`
emulation bit after checking debug-register clock/reset access. Before/after
values are exposed through the manifest's `dma_sleep_clocks` record. The driver
independently checks the result before launch and before sleeping.

The first sleep diagnostic failed closed before its second payload transfer:
the measured SRAM, RIF and SD sleep-clock enables were absent, and no WFI had
occurred. Its PARTIAL slot and original failure evidence remain unchanged.
Enabling those clocks is an explicit owner setup step; relaxing the guard would
have hidden the missing bus/memory retention configuration.

The follow-up RAM v14b enabled those clocks, the NoC sleep clocks, and cleared
debug sleep emulation. It then failed to reach its terminal proof, with high
SRAM inaccessible during the recorded observation. Its actual sleep/wake state
and cause remain under investigation; do not promote this experiment to an
autonomous flash build or treat its current plateau as successful completion.
The polling IDMA path remains the fallback. All original failure evidence is
preserved in the linked durable evidence archive, with large raw waveforms and
private scene pixels kept only under `tmp/bringup/raw-slots-20261024/bench/`.

Cumulative wait statistics are exposed through
the manifest's `dma_wait` address, with the exact HAL tick callback identity.
The option is off by default. When enabled, DWT durations that span WFI measure
active cycles, not elapsed wall time; use the independent millisecond counter
and external instruments for elapsed-time comparisons.

SD protocol READY, DAT0 high and an idle host controller establish completion
under the present powered conditions. Sudden-power-loss protection in the card's
internal translation layer remains unqualified. An unknown card is never
automatically formatted.

## RAM requests and results

Each request is sixteen little-endian 32-bit words at `0x343FD000`. Words 0–2
are magic `0x52535131`, a nonzero request nonce and operation:

| Operation | Number | Arguments in words 3 onward |
| --- | ---: | --- |
| Capture and save | 1 | None |
| Explicit destructive format | 2 | Magic format: words 3 onward must be zero; erase the entire card |
| Read sectors only | 3 | First LBA, count from 1 to 512 |

The older header format instead requires generation low/high and an optional
slot limit for FORMAT. Its request rules remain separate; a zero-generation
request is accepted only for an explicitly identified magic-format build.

READ writes only the dedicated RAM buffer at `0x34200000`, at most 256 KiB,
and issues no card writes. It can retrieve a retained image in chunks without
changing its packed frame in SRAM. A fresh request must still be bound to the
exact terminal state before restarting the entry point.

The 96-word proof at `0x343FD100` is defined by `runtime.h`. It records operation,
nonce, geometry, camera state, slot allocation, SD ownership, counts, timing,
final CPU context and terminal word. The build manifest identifies all code,
frame, proof and structured-card addresses. Per-chunk rows at `0x343FE000`
record call start/end, payload-sector offset, count, published producer bytes,
last READY response, return result and driver transfer cycles. Only the published
row count is current; unused rows deliberately retain prior contents.

Exposure telemetry uses the read-back coarse exposure and line length with the
fixed sensor's nominal 160.8 MHz pixel clock, rounded only after multiplication.
This avoids the shipped driver's integer-microsecond line-time truncation.
The historical fixed-exposure magic profile does not store this telemetry;
the opt-in controls profile stores the CKN1 snapshot described above. The legacy
header format retains its metadata validity flags; timestamp and orientation
remain explicitly unavailable.

## Cold-start constraint

The camera receiver must be ready within the existing 4.5 ms START-to-receiver
budget. Loading an entire combined receiver/storage binary before arming capture
can exceed that deadline on the one-bit boot NOR interface. A `--flash` build
therefore places storage code in a separate contiguous load range after the
early receiver. The prefix loads and checks only the early range. After capture
is armed, a bounded NOR reader loads and checks the late range while camera
interrupts remain enabled. The manifest identifies both immutable ranges and
the `RLD1` loader proof at `0x343F9E00`; `RLOK` is published only after the CRC
and transfer-idle checks pass.

The current source also clears `RLD1`'s `RLOK` word at receiver dispatch,
before any camera preparation or arm failure can consult it. This fixed-address
diagnostic area lies outside `.bss` and can retain a previous boot's success
marker across reset. Clearing it prevents early failure cleanup from trusting
late code that the current boot has not yet loaded and verified. This review
fix is **not present in the frozen, measured v12 image**. V15 and later builds,
including selected v17d, contain it. The separate v15 cold
save/Standby/recovery/readback smoke test is described above; the early-failure
case itself is covered offline.

The linker audit requires the vectors and camera interrupt handlers to remain
in the early range, checks direct crossings into late code, and caps early
loading at the qualified v66c receiver's 15,804 bytes. These are offline layout
checks, not a new measured timing guarantee. A failed late load may leave
capture or a NOR read active. The historical failure park is not a maintenance
permission; with `--error-blinks`, the ROM-loaded failure engine can shut down
without entering the unverified late range.

The early load is padded to exactly 15,804 bytes. GCC otherwise changes prefix
register allocation and literal-pool placement for some receiver lengths or CRC
values, causing the conservative byte-identity guard to fail. To keep this
deterministic, the prefix compiles with v66c's original CRC constant, then the
builder relocates only the two reviewed CRC data words at offsets `0xC9C` and
`0x1354`. It verifies their exact original bytes, disassembled data-literal form,
and unique ELF mapping. The ELF, raw binary and listing are updated together;
the CRC relocation itself leaves instructions unchanged. The manifest records both CRCs, exact offsets
and hashes, and preserves the unrelocated artifacts. The unchanged recovery
identity checks run again after relocation. This is not permission to patch
arbitrary code or admit a changed recovery branch.

The separate `--error-blinks` transformation replaces only the six bytes of
the prefix's later failure loop and alignment, then appends a fixed bridge and
self-contained error engine. Its reviewed prefix grows from 5,140 to 6,500
bytes; the early receiver remains 15,804 bytes and the full UART recovery guard
and all 20 referenced literals remain identical. The larger ROM load may add
startup time; preserving the receiver boundary is not a claim of unchanged
power-on latency. See [the layout and recovery review](ERROR_SIGNALS.md#boot-layout-and-recovery).

Flash builds support the scene configuration only. The diagonal-pattern prefix
changes literal addresses before the existing conservative recovery boundary,
so it is rejected rather than weakening that check. Deterministic pixel tests
use the RAM build. Both flash completion variants retain the exact PE1/PE6 early
recovery guard; adding their reviewed prefix and sector identities to the
maintenance allowlist is a separate explicit bench preparation step.

```powershell
python firmware/capture-raw/build.py --out tmp/bringup/raw-flash-awake `
  --flash --magic-format --async-stop --line-stream
```

Only after awake hardware qualification should `--standby` be added. It retains
the previously qualified peripheral teardown and accepts it only after complete
camera validation, sensor STOP, full slot commit, and idle/deinitialized SD.

## RAM-only power attribution probes — October 28

`--power-probe` adds a bounded diagnostic hold to the reviewed, awake RAM
capture profile. It does not change the installed normal flash firmware.
Every mode waits up to three seconds for a complete validated frame and sensor
STOP **before SD initialization**, then holds for 200 ms between PD12 phase
markers 11 and 12. The ordinary image save follows the hold. Thus the compared
hold windows contain no active SD transaction and do not require pausing one.

| Mode | State during the matched hold | Qualification |
|---|---|---|
| `hold-after-stop` | Sensor stopped; reset released; receiver retained | Measured control |
| `reset-after-stop` | Same state, with sensor reset asserted | Measured against the control |
| `receiver-off` | Sensor reset asserted; CSI receiver/PHY disabled, APB and kernel clocks retained | Measured against `reset-after-stop` |
| `ethernet-control` | Sensor stopped; read/verify PHY identity and write unchanged BMCR | Initial attempt exposed the MDIO sampling defect; corrected source is built/tested offline, integrated capture rerun pending |
| `ethernet-powerdown` | Matched PHY sequence, setting BMCR power-down during hold and save | Corrected management method passed separate isolated-board A/B/A; integrated capture/save profile not rerun |

The 64-byte `PWP1` record binds mode, completion order, hold duration, reset
levels and camera preconditions. `power_csi.inc` retains an additional
128-byte record of receiver idle state, changes and unchanged clocks.
`power_phy.inc` uses bounded MDIO transactions, checks IDs and BMCR, restores
its GPIO configuration, and requires exact BMCR restoration after SD teardown
on success. Its 256-byte record retains failure and restoration details.
`bench.py` validates the records against the exact frozen executable and
existing successful storage/terminal proofs; diagnostic telemetry never
substitutes for those proofs.

**MDIO correction:** sample the PHY's current bit at the end of MDC-low,
before raising MDC. The PHY may advance its output immediately after that
rising edge; sampling after the following high wait shifted the IDs by one
bit and made the next register's first bit appear to be a bad turnaround.
The corrected standalone diagnostic read IDs `0007/C131` and BMCR `3000`;
separate isolated-board A/B/A tests verified power-down and restoration.
`test_power_phy.py` retains the actual clock routine in a rising-edge PHY
model, checks control/power-down/restore and failure guards, and deliberately
regresses the sample placement to prove the old defect fails the same test.
This hold-and-restore probe remains experimental RAM-only; it has not been
rerun as an integrated capture/save profile. The separately installed normal
[`--ethernet-powerdown` helper](evidence/2026-10-28-ethernet-powerdown/README.md)
uses the corrected sampling method without the hold or PHY restoration.
Clearing PHY power-down
resets the PHY internally, so exact BMCR restoration does not prove identical
negotiation state or immediate restoration of the original current waveform.
See the [isolated-board evidence](../../docs/power/evidence/2026-10-28-isolated-nucleo/README.md)
and [owning decision](NOTES.md#2026-10-28--sample-mdio-before-the-phy-advances-on-rising-mdc).

For example, build the stopped-sensor control with:

```powershell
python firmware/capture-raw/build.py --out tmp/bringup/power-control `
  --sd-review-profile --sd-startup-opt --sd-bus-width 4 --sd-clock-hz 25000000 `
  --sd-clock-negedge --sd-clock-negedge-init --magic-format --line-stream `
  --async-stop --cycle-trace --power-probe hold-after-stop
```

The builder rejects flash, Standby and incompatible diagnostic combinations.
Normal, preinitialized-SD and long-exposure comparisons remain separate
experiments. All measurements belong to the JS-fed 5 V board branch; a
stopped-sensor-to-reset difference is not the sensor's active capture power,
and receiver disable with retained clocks is not total MCU power.
See the [aligned ablation results and image checks](../../docs/power/evidence/2026-10-28-aligned-ablation/README.md).

A separate temporary shallow-WFI stub compared a 200 ms busy loop with a lower
current plateau. It deliberately masked/cleared all interrupts and left
`DBG_SLEEP` clear. Live ST-LINK observation and the normal UART/BREAK recovery
attempt failed; hardware reset attempts did not
restore verified AP1 access; a cold cycle with the UART guard did restore the
exact installed early park. The retained proof was abandoned. This is only an
externally observed sleep-path result, **not verified WFI entry, an isolated
CPU power measurement, or a production sleep policy**. It is not exposed as a
normal build option. The installed recovery mechanism uses the observed
BREAK-to-NRST behavior followed by polling the C0 pulse pattern in the early
prefix; no runtime UART interrupt listener was identified. The reason those
warm recovery attempts failed is unresolved, so IRQ masking is not an
established cause. Future sleep diagnostics must qualify finite wake-up,
autonomous recovery and proof retrieval before removing observation paths.
See the [correction to the initial recovery interpretation](../../docs/power/evidence/2026-10-28-aligned-ablation/CORRECTION.md).

## Cold-cycle measurements

`cold_cycle.py` records one root-owned cold cycle through JS110 and the existing
Saleae API. It is dry-run by default and never sends debugger/UART commands,
changes firmware, or retries a cycle. Execution requires a fresh root-authored
safe-start record that binds the exact flash sector and hashed evidence of idle
NOR/storage ownership. A current plateau by itself never grants permission to
remove power.

The helper retains the earlier qualified owner and power state machine. Its
byte-identical owner source is pinned under `support/single_cycle.py`; only the
`Owner` and fresh-statistics functions are imported. The copied owner's old v59
standalone entry point is not used for RAW measurements.

```powershell
python firmware/capture-raw/cold_cycle.py --out tmp/bringup/raw-cold-01 `
  --build tmp/bringup/raw-flash-standby --safe-start-proof tmp/safe-start.json
```

Future RAW builds use phase protocol v2: each event adds 800 nominal CPU cycles
(2 microseconds), with a 0.4 microsecond decoding tolerance. The first awake
cold run showed about 0.24 microseconds of GPIO/call overhead; that exceeded the
legacy protocol's 0.15 microsecond tolerance. Wider spacing separates the IDs
without changing the old recording's result. The legacy 0.5 microsecond protocol
and its original strict tolerance remain selectable only through its exact
bound build manifest. The shared PNG phase implementation is unchanged.

Camera and SD phases may overlap, so the decoder checks their required
precedence rather than numeric event order. Failed widths remain failed; it
does not assign labels from the expected source sequence. Recordings still need independent image integrity,
actual Standby/SBF and UART recovery qualification. Energy belongs to the
measured JS-fed board branch, not an isolated MCU or production battery path.

For the initial awake flash qualification, add `--expected-end awake`. This
requires a matching awake build and records ten powered seconds after startup.
It makes no terminal-state claim and cannot authorize a follow-up cycle: inspect
the exact RAW terminal/idle proof first. Awake captures have nine markers; only
Standby builds emit marker ten before WFI.

`summarize_cycles.py` is an offline report generator. It replays the exact frozen
v66c native-sample energy analyzer and threshold criteria, so the primary
current-onset → stable-plateau boundary is comparable. The extra one second used
to confirm the plateau is reported separately. Run it after recorders stop:

```powershell
python firmware/capture-raw/summarize_cycles.py --spec tmp/raw-summary-spec.json `
  --out tmp/raw-summary --recorders-stopped
```

The specification has `schema: 1`, a `build` directory, and a `cycles` array.
Each cycle contains `name`, `recording`, and an optional `qualification` JSON
path. Paths are relative to the specification. Without qualification the tool
explicitly reports a current signature, not a completed capture/save cycle.
A qualification binds the cycle name, exact sector, recording-result hash and
hashed SBF reader result. It requires root attestations that SBF was cleared
before this trial and no power-off intervened between the cycle and its warm
recovery/SBF read. The fresh exact-prefix park and unchanged CPUCR/reset state
are checked from that evidence. A separately hashed image report and explicit
full-slot readback attestation can qualify image integrity; SBF alone cannot.

The report emits directly width-decoded phase intervals even when another pulse
fails, but never fills a missing endpoint. In v12's first Standby trial, events
1–9 passed; the last pulse measured 20.49 microseconds and failed the original
20 ±0.4 microsecond rule. Its pre-WFI time remains unidentified. Native JS
energy can still be qualified by independent SBF evidence. Saleae and JS clocks
are independent, so this tool does not assign energy to individual phases.

`energy_compacts.py export` packages small native-sample energy artifacts with
the unchanged v66c exporter. Its sums include every sample and split bins at
the exact integration boundaries; partial boundary bins are never approximated.
The resulting folder retains compressed sums/extrema, raw manifests and chunk
identities, without copying the multi-gigabyte sample arrays. Run
`energy_compacts.py replay --folder PATH` to reproduce all four selected energy
intervals and the primary time/energy medians from that folder alone. This
replays numerical integration, not raw onset/plateau classification or analog
calibration. The existing 9.5 A validity criterion is unchanged.

## RAM diagnostic for sensor automatic stop

`--sensor-autostop` is an opt-in, awake RAM experiment on the normal Ethernet
power-down, four-bit 25 MHz profile. It programs VD56G3 context 0's repeat count
to 1 and next context to 4, reads both back, and reads the 16-bit frame counter
before START. A fresh counter of zero is required. It retains the ordinary
single-snapshot receiver checks and normal concurrent SD initialization/save;
there is no intentional delay between capture and SD initialization.

The successful capture path sends no explicit sensor STOP. Instead, a bounded
one-second observer waits for sensor FSM 2 and records the sensor frame counter
and all PA0 STROBE rising edges. The proof accepts independent counts of one or
two because the manual also describes a first-two-frame exception; accepting a
diagnostic outcome of two does not qualify it as single-frame operation. After
the final SD payload acknowledgement, a second observation must still show FSM
2, unchanged counter and STROBE counts, and STROBE low. Failure retains a failed
proof and never becomes permission to treat the card or camera as idle.

The `AST1` proof is forty 32-bit words at the manifest's
`sensor_autostop_proof` address. The early configuration record is eight words
at `0x343F4060`; the host saves both before validating the result. The STOP
counter instruments actual `wr8(0x0202,1)` calls, including failed attempts and
the existing receiver-deadline failure fallback. Marker 11 means **first
observed autonomous standby**. PD0 mirrors PA0's rising/falling IRQ callbacks
after the recorded activation timestamp; these are IRQ-observed exposure
envelopes, not direct sensor-pin measurements. The FSM timestamp is also an
observation, not the exact physical transition time. READ operations must
leave the entire AST proof zero.

```powershell
python firmware/capture-raw/build.py --out tmp/autostop-ram `
  --sensor-autostop --error-blinks --ethernet-powerdown `
  --magic-format --line-stream --async-stop --transport idma `
  --sd-bus-width 4 --sd-clock-hz 25000000 --sd-gpio-speed 3 `
  --sd-clock-negedge --sd-clock-negedge-init --sd-review-profile --sd-startup-opt
```

This historical diagnostic rejects FLASH, Standby, the SD-init gap and other
experimental profiles. The separately selected single-frame profile below
implements cold integration. See the [RAM experiment evidence and qualification
limits](evidence/2026-10-28-sensor-autostop/README.md) for frozen builds,
image comparisons and observed frame counts. The frozen `ram-auto-v2`
manifest's `storage_overlap` prose mistakenly mentions a 200 ms gap; its
separate correction record and current builder describe the actual no-gap
code. The frozen binary and manifest were not rewritten.

## Normal single-frame profile

The user requested promotion of automatic single-frame capture after the RAM
experiment. Select `--sensor-single-frame` for the installed implementation;
its cold awake and Standby qualification, including the user-requested testing
stop and limits on image readback coverage, is recorded in the
[single-frame promotion evidence](evidence/2026-10-28-sensor-single-frame/README.md).
The existing explicit-STOP profile remains reproducible by omitting this option,
and `--sensor-autostop` continues to reproduce the historical RAM diagnostic.

Stage one already writes exposure mode 2 in its twelve-byte manual-exposure
transaction. The single-frame profile replaces the later duplicate mode-2
write with one four-byte transaction to `0x048C`: `01 00 04 00`, meaning
context-0 repeat count 1 and next context 4. No context command or exposure-mode
write intervenes between the original manual-exposure transaction and this
replacement. The transaction is acknowledged before START. Using the existing
byte-array writer preserves the shared pre-recovery helper's machine code.

The forty-word AST proof uses **schema 2**. Context readback and the first frame
counter observation happen **after START and after the checked late-code
load**. This differs from the RAM diagnostic's pre-START proof: the first
observed counter may already be 1, and the final counter field means the count
since sensor reset, not a difference from that later observation. Successful
capture requires exactly one sensor frame, exactly one observed exposure
strobe, zero explicit STOP writes, and stable autonomous standby after the
saved payload. A second frame or exposure is a failure in this profile.

The receiver retains its 15,804-byte early load. Post-START readback and the
16-bit sensor helper are placed after the checked late load; interrupt handlers
and the exposure mirror remain in the early region. The 6,720-byte prefix and
the existing error-engine placement are retained. The production-only prefix
audit pins its complete unrelocated image, preserves every recovery instruction
and all twenty recovery literals, checks both relocated CRC data words, and
requires the fixed error bridge/engine bytes to match the preceding normal
firmware. The explicit-STOP prefix checker remains unchanged.

```powershell
python firmware/capture-raw/build.py --out tmp/single-frame-standby `
  --flash --standby --sensor-single-frame --error-blinks --ethernet-powerdown `
  --magic-format --line-stream --async-stop --transport idma `
  --sd-bus-width 4 --sd-clock-hz 25000000 --sd-gpio-speed 3 `
  --sd-clock-negedge --sd-clock-negedge-init --sd-review-profile --sd-startup-opt
```

Omit `--standby` for the awake FLASH qualification build. Exact installed-state,
cold-image, recovery and power results belong to the linked evidence, not to
the presence of this build option. PD0 still mirrors exposure IRQs until
shutdown masks interrupts; later low level through marker 10 is output
continuity, not ongoing sensor observation.

## Sleep during complete-frame SD DMA

Add `--dma-sleep` to the normal single-frame build command above. The CPU may
enter shallow WFI while SDMMC2's internal DMA sends the complete immutable
slot. The existing 1 ms SysTick wakes it to recheck transfer completion, errors
and the 5 s wall-time bound. The card still receives one preannounced CMD25
write, followed by CMD12 and the existing final-ready checks. Card/DMA, all
six AXI SRAM banks, interconnect/security and BSEC clocks remain enabled in
shallow sleep. No deep sleep occurs until the usual completed-save shutdown.

Sleep is selected only when frame validation and sensor standby are already
complete at transport entry. If capture is still producing data, the unchanged
progressive PIO path runs awake. A frame that finishes between this decision
and initial publication may use awake DMA. There is no extra wait to force
DMA, no new interrupt-vector routing and no change to the ST-LINK/UART reset
and early recovery guard. Its reset recovery still needs hardware verification
with this candidate; it is not a runtime UART interrupt wake source.

The 24-byte `raw_dma_wait` record counts WFI calls, immediate returns, elapsed
SysTick milliseconds, active CPU cycles and context failures. The new
16-word clock record adds BSEC low-power-clock snapshots to the legacy
14-word record. These records describe the wait path; they are not permission
to reset active storage. DWT intervals spanning WFI are **active CPU time**,
not wall time. Compare cycle duration and energy using the external Joulescope
phase markers. WFI calls alone do not prove that clocks actually stopped.

First qualify the separate no-write diagnostic on the connected board:
build the same profile with `--dma-sleep --dma-sleep-probe`, omitting
`--flash`, `--standby` and `--error-blinks`. This RAM-only diagnostic waits for
three normal timer ticks, then performs a bounded 20 ms idle-card WFI test.
It retains a 24-word `DSP1` result and deliberately returns a storage error
before CMD25, leaving the diagnostic awake for inspection. It must never be
promoted as normal capture firmware. The next qualification steps are complete
image readback, external time/energy comparison and recovery checks.
