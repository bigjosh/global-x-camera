# USB PTP decisions

## 2026-11-08  Preserve the qualified capture image behind a checked USB boot selector

**Why:** USB photo access should survive normal reset without replacing the
working single-frame capture sequence or its early UART recovery. The selector
is reached after SRAM preparation and after the exact original recovery guard.
A non-linking branch preserves LR; the hook preserves registers and flags,
synchronizes newly copied code and refuses enabled caches. A separately checked
NOR region holds the selector and USB program. The original capture tail stays
byte-identical, while only a small hook is added to the ROM-loaded prefix.

**Rejected:** initializing the entire USB stack on every battery capture,
overwriting the capture payload, replacing the proven NOR programmer with the
previously failing vendor external loader, or admitting arbitrary self-consistent
firmware manifests as safe recovery code. USB and capture code may share SRAM
because they are mutually exclusive modes, not concurrent applications.

**Evidence:** `package.py`, `boot_hook.S`, `boot_read.h`, `selector.c`,
`recovery.py`, the pinned October 28 capture archive and November 8 campaign.
Offline package checks and hardware qualification are separate claims.

## 2026-11-08  Detect host power using the existing analog VBUS divider

**Why:** MB1939 R80/R81 divide CN8 VBUS by fifteen onto PA11/ADC2 channel 12.
Its approximately 0.33 V cannot be detected reliably as a digital HIGH. The
internal PHY's VBUS-valid indication is not connected to that external supply
on this configuration. The ADC temporarily owns its clock, security and analog
supply setup and restores the prior state before capture resumes.

**Rejected:** testing PA11 as a digital GPIO, assuming USB configuration exists
before the controller is initialized, or probing an unclocked peripheral.
The presence test deliberately includes a powered USB charger; physical
host enumeration is not required to enter USB mode. Ambiguous voltage fails
closed into an awake diagnostic park.

**Evidence:** `vbus.c`; MB1939 C02 R80/R81; RM0486 USB1 PHY VBUS limitation;
RAM04 returned ADC average 766/4095, three samples 766/767/766, zero ADC error
and a 2 ms sampling interval with CN8 connected.

## 2026-11-08  Keep each download tied to one fresh complete RAM snapshot

**Why:** the user requires best-effort retrieval even when an image becomes
unreadable on a later read. A complete fresh slot read precedes each GetObject
and GetThumb; transfer then consumes immutable RAM. Read warnings are included
in EXIF and remembered for later object names, with an ObjectInfoChanged event.

**Rejected:** advertising GetPartialObject while independently re-reading each
range, which could splice different damaged snapshots; inventing stored dates;
silently dropping known unreadable photos; deleting after download; calling
the existing marker-only RAW format checksummed. Compression is deferred until
basic native-host behavior is qualified. The storage/PNG rationale is owned by
[storage notes](storage/NOTES.md), not duplicated here.

**Evidence:** `ptp.c`, cancellation/event tests and the November 8 native WPD
downloads, including full equality of 1,527,680 exported pixels to slot175 RAW10.

## 2026-11-08  Keep PTP cleanup pending until the transport releases its buffers

**Why:** cancellation may arrive during the response phase, after image-data
cleanup has already been checked. Clearing the active flag then leaves a
pending cancel reporting Busy forever. A configured class DeviceReset also
needs real transfer cleanup; it is not a USB bus reset. One pending-cleanup
state now gates every new command and keeps Busy asserted across bounded abort
failures. Data and response buffers remain static and immutable until abort
success or an actual reset/disconnect invalidates hardware ownership.

**Rejected:** checking cancellation only before sending the response, ignoring
an abort failure in reset/error paths, treating a returned C function as proof
that USB has released its buffer, or keeping asynchronous response data on the
stack. Host cancel keeps the PTP session; class reset closes it. Neither may
allow a new operation to overwrite a still-owned transfer buffer.

**Evidence:** `ptp.c`, `test_ptp_transport_mock.c`, and the 21 passing native
cases in `test_ptp.py`, including response-phase cancel/reset, repeated abort
failure, queued-command exclusion, data/response buffer preservation and real
disconnect. The parent campaign owns live qualification of the resulting
firmware; these fault injections do not claim hardware abort failures occurred.

## 2026-11-08  Disable and invalidate instruction cache around the copied boot selector

**Why:** the first persistent USB package stopped with its intended E001
cache guard even though the RAM trial worked. The original stage1 enables
instruction cache after its early UART guard and before our post-memory hook.
The hook now records that state, disables/invalidates instruction cache before
copying and executing the selector, and restores it only when resuming the
original capture path. USB starts with caches disabled as its memory ownership
model requires. Data cache remains rejected. This supersedes the earlier
blanket statement that the hook simply refuses enabled caches.

**Rejected:** removing the coherency guard, assuming RAM-launch context equals
normal ROM boot, changing the capture loader, or enabling USB DMA against an
unqualified cache setup. The checked early UART guard recovered the initial
failure without a physical jumper change.

**Evidence:** package05 E001 diagnostic and UART recovery; package07/08 live
boot proofs; linked cache-transition tests in `test_boot_package.py`; the
[November 8 qualification](evidence/2026-11-08-native-ptp/README.md).

## 2026-11-08  Keep USB mode boot-selected and qualify capture separately

**Why:** the existing camera has a short capture-to-Standby cycle. Adding a USB
application must preserve its byte-exact capture payload and early recovery.
VBUS selects the application at boot; the USB mode owns SD and ADC12 exclusively
and does not capture. A temporary forced-capture selector exercised the return
path while the host cable remained attached, producing two new readable photos
and reusing the explicitly deleted slot. Final package08 restores real VBUS
selection. This test does not prove the physical cable-absent voltage branch,
cold-rail sequencing, or cable-removal Standby.

**Rejected:** silently promoting unrelated HOLD/DMA-sleep candidates, claiming
the two all-LOW GPIO recordings establish exposure timing, or treating a normal
reset as a fully discharged cold start. Automatic hot-plug wake from the existing
capture Standby state is deferred; the user starts a new cycle with USB attached.

**Evidence:** `package07-control`, the two final08 PNG validations, delete/reuse
and reboot tests, exact capture-tail comparison, and the qualification record.

## 2026-11-09  Compose USB with the reviewed early A3 HOLD capture build

**Why:** the canonical latch moved to A3/PA2, and must remain asserted through
the earliest custom boot code, UART recovery, capture/error handling and USB.
The prior USB package used plain October 28 capture plus a later PD7 assertion
inside USB, so changing USB alone would not hold power during battery capture.
The new package binds the exact PA2 capture image and preserves its payload.
The 76-byte early hook occupies verified unused error-reservation padding at
0x34181DF0; the 440-byte USB hook retains 0x34181E40. The UART guard and its
park remain byte-identical. The owning early-hook layout audit is in
[RAW capture notes](../capture-raw/NOTES.md).

**Rejected:** silently packaging the legacy no-HOLD capture image, overlapping
the two hooks in the 448-byte prefix tail, moving UART recovery, trusting an
arbitrary updated manifest, or changing the ADC's PA11 VBUS path to drive PA2.
The builder now requires an explicit reviewed capture input. USB shutdown
proof schema 2 distinguishes PA2 from historical PD7 records. Refused shutdown
and unexpected WFI return retain/reassert HOLD; PA2's WKUP2 source is disabled.

**Evidence:** `package.py`, `main.c`, `shutdown.c`, `test_boot_package.py`,
`test_shutdown.py` and [the offline candidate](evidence/2026-11-09-a3-hold/README.md).
The user confirmed the board is disconnected for assembly; no instrument,
NOR, SD, live recovery allowlist or installed-firmware state was changed.

## 2026-11-13  Move HOLD to D3 and retain USB-selected battery release

**Why:** the user moved the latch wire from A3 to Arduino D3 after PA2 failed
external output tests. D3 is PE9/CN13.4 on main VDD, with secure GPIO base
0x56021000. The combined image must bind its early capture assertion, error and
success shutdown, USB selector and USB teardown to the same physical pin.
The earlier user requirement that USB not keep the battery latch alive still
applies. This branch lacked the already committed `34a49be8` USB-off correction;
its selected-mode behavior is restored and moved to PE9. Capture and early UART
recovery retain HOLD; a USB-present or ambiguous VBUS result releases it before
loading USB. USB service/fault/refusal/WFI-return paths never set it HIGH.

**Rejected:** pairing PE9 USB code with a PA2 capture image; reasserting battery
HOLD on USB shutdown failure; changing the early recovery guard or adding an
unqualified early VBUS sampler. The provisional early HIGH before VBUS selection
is retained, so this is not a guarantee of a zero-pulse USB cold boot. Retired
PA2 and PE6 UART fields are preserved; D3's main-VDD assignment does not grant
powered-off input tolerance or prove the original A3 failure mechanism. Assembly
schematic updates are deferred until the requested firmware smoke test.

**Evidence:** `usb_hold.h`, `selector.c`, `shutdown.c`, exact-pin package guards,
the selector model and 34-case shutdown model (including 4,096 randomized GPIO
states), linked PE9 float/WFI instruction audit, and
[the offline D3 package](evidence/2026-11-13-d3-hold/README.md). USB shutdown schema
4 distinguishes PE9 OFF from older pin/policy records. No instrument operation
or installed-state claim accompanies this offline preparation.

**Provenance:** user D3 wiring request and prior USB HOLD-off instruction;
implementation policy recovered from commit `34a49be8`, whose November 10
candidate was not installed. The November 9 note above describes historical
PA2 behavior and is superseded by this pin and USB-selected release policy.

## 2026-11-13  Substitute D8 HOLD and preserve the existing USB release policy

**Why:** the user superseded D3 with Arduino D8/CN14.1/PD12 and explicitly
requested a simple substitution and reload without further tests. The capture
and USB images must agree on this pin, so USB selected-mode release, refusal
and final float now target only PD12 at secure GPIOD base 0x56020C00. USB
shutdown schema 5 and USB policy schema 4 distinguish this image from PE9.
The capture owner also disables PD12's former phase output to avoid pulsing HOLD.

**Rejected:** keeping different latch pins in capture and USB; retaining the
PD12 phase-marker output; starting another qualification campaign when the user
asked only for substitution/reload. Prior D3 test evidence remains historical;
D8 build/source/artifact checks are not a new hardware or regression qualification.

**Evidence:** `usb_hold.h`, `selector.c`, `shutdown.c`, the exact D8 capture pair
admitted by `package.py`, and [the D8 build record](evidence/2026-11-13-d8-hold/README.md).
Early UART recovery and the provisional pre-VBUS assertion policy are unchanged.
No instrument operation accompanies this offline work.

## 2026-11-13  Sample both knobs only on confirmed battery capture and keep a fixed helper ABI

**Why:** normal capture must use the physical exposure/ASA controls without
disturbing D8 HOLD, early UART recovery or USB-selected battery release. The
post-memory selector has room for a bounded ADC1 batch and sensor helper, while
the boot prefix does not have room for their complete implementation. Its
reviewed frame-write call and manual-data pointer therefore refer to a fixed,
CRC-loaded helper at 0x34200100 and a 128-byte CKN1 record at 0x343F9400.
Only confirmed absent VBUS samples controls; present/ambiguous VBUS keeps the
existing USB HOLD-off behavior. Excitation is off before capture resumes, and
ADC/security/rail/cleanup failures propagate through the camera initialization
error display and shutdown instead of silently using stale settings.

The user's calibration has exposure decreasing electrically toward CCW and ASA
increasing: normalize to measured endpoints/references and invert exposure only.
The manually estimated middle position is not a calibration anchor. The revised
range is logarithmic 1 ms to 500 ms, with ASA sectors 100/200/400/800 mapped to
analog gain codes 0/16/24/28 (1/2/4/8x), always unity digital gain. Constant line
length 1280 allows the true half-second endpoint plus 2000 lines of frame margin
inside 16 bits. It leaves READ_OFFSET18 valid; the actual coarse margin is read
and checked. MAX_AG_CODED defaults to 24 in the manual, so the helper explicitly
sets and verifies 28 before applying the requested 8x manual gain.

**Rejected:** runtime opcode mutation; expanding the tiny boot prefix; knob reads
in USB mode; an assumed 50% mechanical center; advertising 500 ms while clipping
at 488 ms; the superseded 1-second/dynamic-line-length design; inferring a hard
minimum coarse margin from conflicting vendor defaults; silently falling back
after ADC faults. Initial 10 ms settling is conservative and may later be tuned.
The requested load-only workflow defers new hardware and timing qualification;
provisional ASA labels are not calibrated ISO.

**Evidence:** `capture_controls*.c/.h`, `controls_entry.S`, selector/package
composition, capture owner's `knob_transform.py`, and final
`tmp/bringup/knobs-capture-20261113/package-v1`. Selector7716B fits the existing
8192B reservation; helper and manual-pointer patches are the only additional
prefix changes. Targeted ADC/map/callback/selector tests passed before the user
requested no further verification; the build's mandatory boundaries passed.
Package prefix SHA256 `b866589cf472cac9820d961f3243cb8280759614826083757fae374ccee7e242`.
This note records offline implementation, not installation or hardware success.

## 2026-11-14  Read both knobs in the boot selector and edit the loaded capture prefix

**Why:** the user asked for a firmware release in which the two knobs control
the photo. Exposure, gain and frame length are written to the sensor by the
capture prefix, which cannot be rebuilt outside the original ST compiler: it
has four spare bytes, its layout is pinned by hash, and neither stock GCC
12.3.1 nor 13.2.1 can link the capture stage's fixed layout from the same
sources. The selector is
the one piece of code that already runs on every boot before sensor setup,
already brings up the converter, and builds identically in logic with GCC
13.2.1. So `knob.c` reads both knobs there and writes the three values into the
RAM copy of the prefix: bytes 1 to 3 of the manual-exposure block and the
`MOVW` holding the frame length. It runs only when VBUS sampling returned a
certain "absent", checks the exact default bytes before writing, and leaves the
fixed 1428 lines at 1x on any failure, so a knob fault can cost control but not
the photo.

**Rejected:** rebuilding the capture stage to read a mailbox, which is the
cleaner end state but needs the ST compiler and a new capture qualification;
adding converter code to the prefix, which is full; converting the knobs inside
`vbus.c`'s ADC2 session, which would alter the hardware-proven VBUS sampler and
use inputs only proven on ADC1; exciting the knobs before the VBUS decision,
which would drive A4 and A2 in USB mode for no purpose; restoring registers
field by field, which cost 240 bytes of selector for no benefit in
single-threaded code; storing the applied values with the photo, which needs a
capture rebuild and a metadata schema that does not exist; treating the
host-side register model as hardware evidence.

**Evidence:** `knob.c`, `knob_map.h`, `knob_tables.py`, `selector.c`,
`package.py` `knob_sites()`, `test_knob.py`, and
[the build record](evidence/2026-11-14-knobs/README.md). Offline only: no
instrument or camera was used, and the package is not installed.

## 2026-11-14  Open the receiver's fixed-exposure assertion with a five-byte, checksum-neutral edit

**Why:** the reviewed receiver reads back the sensor's applied exposure and
fails the photo with code 0x90 unless it is 1428 lines, so an exposure knob
cannot work against unchanged capture bytes. The assertion is in the
late-loaded range, which the receiver loads and CRC-checks itself after
arming, and the receiver cannot be rebuilt here. `exposure_gate.py` turns its
`beq.n` into `b.n` to the same continuation, which leaves the two failure
instructions after it unreachable, and sets those four bytes so the late
range's CRC-32 is unchanged. Nothing else moves: the checksum constant, the
early receiver, its CRC literals in the prefix and every other capture byte are
as reviewed. The continuation reloads the registers the comparison used, and
no branch or stored address reaches the four bytes. The receiver's only other
exposure-dependent check, the frame-margin test, is not compiled into this
build; the knob mapping keeps the frame 2000 lines longer than the exposure.

**Rejected:** recomputing the late checksum instead, because its constant sits
in the early receiver, whose own checksum is held twice in the prefix: thirteen
bytes in four places rather than five in one; patching the receiver in RAM from
a trampoline, because the late range is loaded after the last point the
selector controls; leaving the assertion and offering gain only; calling the
edit reviewed capture code. It is a new, untested variant of it.

**Evidence:** `exposure_gate.py`; `test_knob.py` `ExposureGateTests`;
`test_boot_package.py` proves that undoing the recorded edit restores the
reviewed capture bytes; flash offsets 0x6B87 to 0x6B8B in
[the build record](evidence/2026-11-14-knobs/README.md); archived receiver
source `capture-raw/evidence/2026-11-13-d3-hold/hold-standby/capture.c` line 762.

## 2026-11-14  Knob ranges: 0.2 ms to 484 ms, 1x to 8x, frame at least exposure plus 2000 lines

**Why:** D-39 asks for an exponential exposure curve and D-50 for 1x to 8x
analog gain in equal stops; both are implemented as 33-point tables with
integer interpolation. The top of the exposure range is set by the sensor mode,
not by choice: exposure and frame length are 16-bit line counts at 7.69 µs per
line, and the receiver requires that line length, so about half a second is
the ceiling. The user had already accepted a 0.5 s limit on November 11. The
frame rule `max(4336, lines + 2000)` is the one the October 24 long-exposure
bench test used at 30000 lines, the only long exposure ever run here, which
caps exposure at 63000 lines. The floor of 26 lines is above the sensor
driver's minimum of 21. Readings below 120 and above 3720 are treated as end
of travel because the calibrated converter tops out near 3839 and the divider
puts the top few percent of travel beyond that.

**Rejected:** one second, which needs a longer line time that ST discourages
and the receiver rejects; a linear exposure scale, which crowds the useful
short exposures into the first few degrees; digital gain beyond 8x; the
sensor's own minimum frame margin of 75 lines, which has never been run;
deriving the top of the range from each boot's calibration factor, which adds
a failure mode for no visible gain; checking the knob's end pins as a wiring
test, which cannot detect a missing wiper.

**Evidence:** `knob_tables.py` and `test_knob.py` (every code 0 to 4095 mapped
and compared with an independent model); `capture-raw/magic_transform.py`
`sensor_exposure()` for the frame rule; `capture-timing/exposure-measurement.md`
for line time and the 650-line and 1301-line runs. Exposures outside 5 ms to
231 ms and gains above 1x are untested on hardware.

## 2026-11-14  Stop the converter before every channel change, and raise the exposure floor to 0.5 ms

**Why:** an independent review of the first knob build, before it was
released or installed, found that it could never read a knob. ST's
`HAL_ADC_ConfigChannel` returns an error while the converter is enabled, and
both calibration and a finished conversion leave it enabled; only
`HAL_ADC_Stop` disables it. `vbus.c` never met this because it converts one
channel. The reader selected its first channel straight after calibration, so
on the chip it would have returned result 6 on every boot and every photo
would have kept the fixed settings. `convert()` now stops the converter first,
as `control-smoke/control.c` always did. The host test missed it because its
stand-in for the driver asserted the rule instead of enforcing it; the
stand-in now returns the driver's error, and `hal_model/` runs the real driver
sources against a model of the bus so the next such rule is not left to a
stand-in.

The same review measured how little time separates arming the receiver from
the picture arriving. Across 37 recorded captures the receiver is armed 5.04
to 5.07 ms after sensor START; the exposure strobe rises at 5.29 ms and readout
starts 0.24 ms after it falls. A 0.2 ms exposure would start readout 0.7 ms
after arming, where the fixed exposure leaves 11.5 ms; if arming ever came
later than readout the single frame would be lost and the photo would fail
after a 3 s wait. The floor is now 65 lines, 0.5 ms, which leaves about 1 ms.
That margin is a judgement, not a measurement.

Three smaller changes came from the same review: the reader refuses to write
if memory protection is enabled, so an unexpected read-only prefix costs knob
control and not a fault; the selector marks the knob record "not read" on USB
boots, where it used to leave the previous photo's result; and the gate's
branch scan now decodes the low-overhead-loop branches the receiver contains.

**Rejected:** releasing the first build on the strength of its own tests;
keeping the 0.2 ms floor, the sensor's 21-line minimum or any other value
whose margin after arming is under 1 ms until the arm time has been measured
on the installed build; treating the recovery allowlist entry for the first
build as still valid, since the hashes changed with the fix.

**Evidence:** `knob.c` `convert()`; ST HAL v1.3.0 `stm32n6xx_hal_adc.c`
`HAL_ADC_ConfigChannel` and `stm32n6xx_hal_adc_ex.c`
`HAL_ADCEx_Calibration_Start`; `control-smoke/evidence/2026-11-09-a3-live/hardware/knob-sweep01/latest.json`,
where the enable bit reads 1 after a conversion and 0 only after a stop;
`hal_model/model.c` and `test_knob.py` (the committed first reader gives result
6 under both models, the corrected one gives 0 with four conversions);
`capture-raw/evidence/2026-10-26-sd25-twenty` and the other `verified.json`
records for the arm time; `capture-timing/exposure-measurement.md` for the
strobe and readout delays. Still offline only.

## 2026-11-14  Reconcile the two knob paths as mutually exclusive profiles

**Why:** upstream9f159586 added an independent runtime-prefix knob patch while
our uncommitted source-built controls path already existed. Applying both would
change the frame argument before the local helper validates its fixed call,
causing initialization failure; applying the upstream exposure gate to the new
receiver would also be invalid. Retain both historical implementations as
separate profiles, preserving the upstream toolchain/SDK portability and real
HAL test model, and preserve both frozen package identities. The selected
physical mapping remains the measured CCW-increasing1–500ms/four-ASA-sector
plan recorded in prototype notes. The reconciliation report recommends the
source-built controls path for a later consolidated release; it does not
qualify or install either candidate.

**Rejected:** automatic concatenation of both samplers; applying the old
checksum-neutral assertion-removal patch to the rebuilt receiver; treating
successful publication as hardware qualification; silently changing previously
frozen binaries or deleting the other implementation's history.

**Evidence:** [review, findings and intended consolidation](../../docs/review/2026-11-14-knob-firmware-reconciliation.md).
The pull preserved prior work in stashd0609865 and a separate working-file
backup. The published prerelease points at9f159586 and has matching sector
asset hashes. Both archived firmware manifests/hash lists remain unchanged.
No instrument operation, firmware load, publication or Git push occurred.

## 2026-11-14  Make calibrated source-built controls the default package

**Why:** after the upstream review, the user selected our implementation and
requested consolidation, retention of useful upstream improvements, release
fixes, commit and push. The canonical path preserves measured exposure polarity,
1–500 ms logarithmic exposure, four ASA sectors, the explicit 8× gain limit,
applied-setting checks and CKN1 metadata. Package toolchain/SDK portability and
real-ST-HAL regression coverage are retained. Historical runtime instruction
patching is available only through explicit `--legacy-knobs`; the default
rejects a fixed-settings capture reference instead of silently using that path.

**Rejected:** leaving the superseded profile as the default, sampling twice,
silent fixed-setting fallback, dropping metadata or applied-value checks to
match the old release, changing historical binaries, or treating offline
success as hardware qualification. Firmware installation remains separate.

**Evidence:** `package.py`, `selector.c`, profile regression tests and
[review/consolidation record](../../docs/review/2026-11-14-knob-firmware-reconciliation.md).
The user authorized committing and pushing this consolidation on November 14.
No instrument access is part of it.

## 2026-11-16  First hardware shots on r2: knobs apply to 88 ms; ~0.5 s fails with code 2 after settings verify

First battery captures on the installed `knobs-2026-11-14-r2` image (Mac
install, see `release/NOTES.md`). Thirteen saved photos carry
`settings=applied`: 1,003 to 88,366 us, at ASA 100 (1x) and ASA 800 (8x).
Slower exposure-knob positions give two red flashes (camera initialization)
and no photo; the exact threshold between 88 ms and 0.5 s was not bracketed.

For one failing shot the CKN1 record was read over hot-plug SWD during the
blink display: `state=4` (applied/verified), `error=0`, `flags=0x1f`,
`requested_us=497696`, coarse 62524 (`applied_coarse` equal), line 1280,
frame 64524, margin 68, ASA 100. So `capture_controls_sensor_apply` and the
applied-settings verification passed; the failure is later.

**Not established:** the failing location. The capture failure `where` value
was not read. A candidate from source reading only: the START-acknowledge and
streaming-state waits in `capture-timing/build.py` share a 500 ms
`HAL_GetTick` deadline (`fail(0x75,-100)` / `fail(0x76,-100)`, both classified
as code 2), and this frame lasts about 514 ms (64524 lines x 1280 / 160.8 MHz).

**Evidence:** photos `GX_0000412`-`GX_0000424` on the Mac
(`~/Pictures/Global X Camera`, eXIf user comment), and the record bytes
`434b4e31010000008000000004000000000000001f00000001000000000f0000000f0000`
`0400000002000000ccff00001100000020980700000500000cfc000002003cf400010001`
`0001000164000000009d95093cf40000000000000001000044000000d4d4270078df6d00`
`2bf27700df027a000000000000000000eded17ac`.

## 2026-11-16  Cap the exposure knob at 1/8 s after hardware shots bracketed the failure

Follow-up to the entry above, same day. Sixty-five r2 photos now carry
`settings=applied`. With no debugger attached the slowest saved exposures are
139,709, 142,790, 154,866, 175,180 and 219,256 us, at ASA 100 and 800. The
operator saw two red flashes at slower settings; the fastest such shot whose
value was read is 262,813 us. So the limit lies between 219 ms and 263 ms of
exposure (about 235 to 279 ms of frame time). Its cause is still not
established; the 500 ms START-acknowledge deadline suggested above does not
explain a failure at 263 ms unless that tick is not 1 ms.

**Caveat on the failure readings:** none of the twelve shots taken while the
ST-LINK was attached and polled over hot-plug SWD (200 kHz, about two reads
per second) produced a saved photo, including five the operator judged good
(3.5 ms, 4.6 ms, 79.6 ms). The debugger polling therefore appears to prevent
or lose the save. The failure values above 263 ms were read under that
condition; the two-red-flash symptom itself was first reported without it.

**Change (source only, uncommitted, not built or flashed):**
`capture_controls_map.c` now spans 1,000 to 125,000 us over the same 64
log-spaced intervals (`round(1000*125^(i/64))`), at the user's choice of 1/8 s.
`test_capture_controls.py` passes natively; `test_controls_real_hal.py` was
edited to match but not run here. The frozen-source hashes in `package.py`,
the README's 1/1000-1/2 s wording, the release profile and the 15.5 mm knob
label (`docs/prototype/knob-labels/design.json`) still describe 1/2 s and need
the same update before a release.

**Rejected:** clamping the existing table at 125 ms (leaves the last quarter
of an unmarked knob's travel dead); capping at 1/5 s (only one saved photo is
slower than 200 ms); building here (Arm's stock GCC does not reproduce the
release bytes on this Mac).

## 2026-11-16  1/8 s table built on the Mac, installed, and shot across its range

Supersedes "building here" in the rejected list above: ST's macOS build of the
same compiler reproduces r2 byte-for-byte, so the 1/8 s table was packaged and
installed from the Mac (build identity and byte diff in `release/NOTES.md`).

Six battery shots on that image, no debugger attached, all saved with
`settings=applied` at ASA 800: 1,003, 1,003, 2,683, 23,172, 105,672 and
124,553 µs. The operator reported no two-flash failures across the knob's
travel. The slowest reading is the top of the new table (125,000 µs nominal).

Still open: why exposures above ~220 ms fail on r2; ASA 100-400 and the
intermediate knob positions were not re-shot on this image.

## 2026-11-16  ASA fixed at 200 because the prototype's ASA knob only reads its ends

Every ASA reading from this prototype is at a rail: ten raw wiper samples read
over SWD on r2 were 0-3 or 3840-3841 (with `asa_high` 3840-3841), and all 79
saved photos record ASA 100 or 800, never 200 or 400. Eight shots taken while
stepping the ASA knob across its travel all recorded ASA 100. The exposure
wiper in the same sessions read smoothly (164-3065), and a pair of photos at
matched light (11.8 ms at ASA 800, 98.6 ms at ASA 100) has equal brightness,
so the gain path itself works. The cause at the knob is not established
(wiring, track or a slipping knob); a resistance check from A5 to GND was
suggested and not done.

At the operator's request `capture_controls_map()` now ignores the ASA sector
and always selects ASA 200 (gain code 16). `asa_raw`/`asa_q16` are still
sampled, validated and recorded, so the knob can be diagnosed from the record
later. Host test updated and passing; `test_controls_real_hal.py` edited, not
run.

Rejected: automatic ASA (needs a metering frame in the capture firmware, whose
build scripts are still Windows-only); ASA 100/400/800 (operator chose 200).
Restore the sector line from git history once the knob reads its full travel.

## 2026-11-20  Exposure table extended to the sensor's 21-line floor (1/6000 s) and ASA fixed at 100

**Why:** on the ASA-200 image the user's daylight photos at the 1 ms end were
50-96% clipped (GX_0000544 to GX_0000557, all `exposure_us=1003`), so the
short end needed several stops. The table now runs 167 µs to 125000 µs
(`round(167*(125000/167)**(i/64))`); 167 µs rounds up to 21 lines at line
length 1280, the floor `VD6G_MIN_MANUAL_EXP_COARSE` in ST's `vd6g.c` and the
bound `capture_controls_map` already enforced. Fixed gain drops from code 16 to
0 (ASA 100) for one more stop. Together about 3.6 stops below the previous
shortest setting. The user chose both, knowing the slow end gets a stop darker.

This goes below the 0.5 ms floor that the 2026-11-14 review set for the other
knob path on arm-time grounds: by those figures a 21-line exposure starts
readout about 0.65 ms after the receiver is armed. That margin is not measured
on this build. A late arm would show as a failed photo after the 3 s wait, so
the test is whether fast-end shots save.

Curve error against the ideal exponential is now up to 0.49% (was <0.17%),
because the short-end entries are small integers; the source comment says so.

**Rejected:** stopping at 0.5 ms or 0.25 ms (one or two stops is not enough
for frames that are 90% clipped); keeping ASA 200.

**Evidence:** `capture_controls_map.c`; `test_capture_controls.py` (passes:
endpoints 167/125000, coarse 21 at the short end, gain code 0);
`test_controls_real_hal.py` expectations edited but not run. Not yet installed
or shot when this entry was written.

## 2026-11-21  The 1/6000 s table could never work: the capture receiver rejects under 1000 µs. Table back to 1/1000 s, ASA stays 100

**Why:** on the 2026-11-20 image the user found that only dial positions at
or slower than about 1/1000 s saved a photo. The three that saved recorded
2173, 1114 and 2038 µs. The cause is not arm timing. The prebuilt capture
receiver's `knob_record_valid()` (`evidence/2026-11-13-knob-controls/capture/knob_capture.inc`)
returns 0 when `requested_us<1000U || requested_us>500000U`, and `capture.c`
then fails the photo with code 0x7D after the frame is captured. The helper
and `capture_controls_map.c` accept 21 lines, which is what the 2026-11-20
entry checked; the receiver was not read before that image was built and
installed. That was the mistake. The 2026-11-20 arm-timing concern is
therefore still untested, not disproved.

The table is back to 1000-125000 µs (the 2026-11-16 table) and the source
comment now names the receiver's floor. ASA stays fixed at 100, so daylight
gets one stop less light than the ASA-200 image and nothing more. Shorter
exposures need the receiver rebuilt with a lower bound, which is the Windows
`build.py` path, plus a measurement of the arm margin on that build.

**Rejected:** a byte edit of the receiver's bound from here (it is in the
CRC-checked late range and is reviewed capture code); leaving the 1/6000 s
image on the camera with a quarter of the dial dead.

**Evidence:** `knob_capture.inc` and `capture.c` line 750 in the evidence
folder above; photos GX_0000600 to GX_0000602; `test_capture_controls.py`
passes with endpoints 1000/125000 and gain code 0.

## 2026-11-21  Capture receiver and USB app now build on macOS; exposure floor lowered to 167 µs in all three places

**Why:** the user asked for the receiver to be buildable here so the 1000 µs
floor could be lowered without waiting for a Windows build. With four script
fixes `capture-raw/build.py` and `usb-ptp/build.py` reproduce the committed
2026-11-13 binaries byte for byte on macOS (receiver `8cd86fa7...caaa`,
stage1, capture sector 0, USB app `06dca8da...d6bf`), using ST's macOS build
of the same 12.3.rel1 compiler:

- `GLOBAL_X_TOOLCHAIN` overrides the hard-coded `D:/ST/...` folder in
  `capture-timing/build.py` and `build_raw10.py`. The scripts still call
  `arm-none-eabi-*.exe`, so on macOS the folder holds links with those names.
- `capture-raw/build.py` splits frozen-manifest source keys with
  `PureWindowsPath` (on POSIX `Path('a\\b').name` is the whole string) and
  remaps the manifests' recorded `-ID:\Github\global-x-camera\...` include
  paths onto the current checkout. On the original Windows path both are
  no-ops.
- `usb-ptp/build.py` sorts the `st-usbd` source glob. Unsorted, APFS returned
  a different order from NTFS, the link order changed, and 1853 bytes of
  `usb.bin` differed. Sorted order equals the NTFS order.
- `tmp/bringup/x-cube-n6-camera-capture` must be ST's public repository at
  `e9441cdbb5072a6d3bcef1a5ca4e4d80f850283a` (a plain clone; git-ignored).

Then the floor: `capture-raw/knob_capture.inc` (`requested_us<167U`),
`capture-raw/knob_transform.py` (contract and record check),
`storage/photo_store.c` (`requested_us<167`) and the table in
`capture_controls_map.c` (167-125000 µs again, ASA 100). 167 µs is 21 lines.
The receiver shrinks by 4 bytes, so most of it shifts; in the stage1 prefix
only the two receiver-CRC words change. `package.py` admits the new
(stage1, sector 0) pair as `pd12-knob-controls`, with a comment that it is not
independently reviewed.

**Rejected:** a checksum-neutral byte edit of the old receiver; keeping the
USB metadata check at 1000 µs (short exposures would save but export without
their settings).

**Evidence:** `test_capture_controls.py` passes; `capture-raw/test_knob_controls.py`
runs 4 tests with the same single error before and after (it needs
`tmp/bringup/d8-hold-20261113`, which is not in the repository). The arm-time
margin at the short end (2026-11-14 and 2026-11-20 entries) is unmeasured. No
photo had been taken on this build when this entry was written.

## 2026-11-21  First photos on the rebuilt 167 µs image: short exposures save

Fourteen photos (GX_0000603 to GX_0000616) taken on battery on
`sixthousandth-asa100-2026-11-21` all exported with `settings=applied`, ASA
100, and exposures from 167 µs to 125007 µs; five are at 167 µs (21 lines)
and two at 438 µs. So the receiver, the applied-value check and the USB
metadata check all accept the new floor, and a 21-line exposure did not lose
the frame to a late arm in these five shots. Whether any shot failed is not
known: failed shots leave no record, and the user reported none.

The scene was dim. Median level falls from 41.7% of full scale at 125 ms to
6.3% at 167 µs, which is about the sensor's black level, so these frames show
that short exposures complete and save, not that they are correctly exposed.
A daylight series is still needed for that.

## 2026-11-21  No failed shots in the first series on the 167 µs image

The user confirmed that none of the shots in the GX_0000603 to GX_0000616
series gave an error blink, so all fourteen attempts saved, five of them at
21 lines. This closes the open question in the previous entry; correct
exposure in daylight is still unchecked.

## 2026-11-21  `test_usb_exporter_must_bind_current_ckn1_schema_and_reader` now errors, and is left that way

`package.py` refuses a USB build whose recorded `storage/photo_store.c` hash
is not the tree's, and this test checks the archived 2026-11-13 USB manifest
against the tree. Lowering the metadata floor changed `photo_store.c`, so the
archived USB build no longer matches and the test raises "Canonical controls
require the matching CKN1 metadata-capable USB build". That refusal is the
check working: the 2026-11-13 USB app should not be packaged with a receiver
that accepts 167 µs. The consequence is that r2 and the three 1/8 s images
can no longer be repackaged from this tree's default inputs; they need the
tree at the commit before this one.

Deferred to the repository owner: freeze the 2026-11-21 capture and USB builds
as evidence and point the test at them, or decide the floor differently. The
build outputs themselves are under the git-ignored `tmp/` and are not
committed; the installer assets carry the resulting sectors.

On macOS two other tests in this folder fail with or without these changes
(`test_knob` and `test_selector_hold` selector cases: the host compiler rejects
an ELF section attribute for Mach-O).

## 2026-11-21  The sensor's own exposure minimum is 5 lines on this silicon, not 21

**Why:** the user asked whether 1/6000 s is the fastest possible. UM2602 Rev 8
is now stored at `datasheets/camera/VD56G3_UM2602_integration_configuration.pdf`
(downloaded from st.com on this date; no `.source.json` or manifest entry yet).
Table 38 (section 14.7, page 38) gives minimum `MANUAL_COARSE_EXPOSURE` in
10-bit ADC mode as 21 lines, and 5 lines "for VDxxGxCCA", with the note "Under
21 lines, an extra delay is added once. Over 40 lines, an extra delay is added
once." Page 1 defines VDxxGxCCA as the fast-boot version, and this camera is
fast-boot silicon (top die 0x31; the capture code accepts nothing else).
Table 15 (section 13.2, page 19) gives the minimum line length in 10-bit mode
as 1236 (7.69 µs); the knob path uses 1280 (7.96 µs). Five lines is therefore
about 40 µs at 1280, or 38 µs at 1236.

**Not done:** nothing in the firmware changed. The floor is still 167 µs in
the table, `knob_record_valid()` and the metadata check. ST's driver constant
`VD6G_MIN_MANUAL_EXP_COARSE` is 21 for every variant.

**Unknown:** what the "extra delay" under 21 lines does to strobe and readout
timing, and whether the arm-to-readout margin (estimated 0.65 ms at 21 lines,
never measured) survives it. Untested on hardware below 21 lines.

## 2026-11-21  Exposure floor lowered to 39 µs (5 lines, 1/25000 s) and installed

**Why:** the user asked for the image the previous entry describes. 39 µs is
the largest request that rounds to 5 lines at line length 1280
(`ceil(39*160.8/1280) = 5`; 40 µs gives 6), so the fast end of the knob is
5 lines, 39.8 µs actual. Changed together: the table in
`capture_controls_map.c` (`round(39*(125000/39)**(i/64))`, and `coarse<5`),
`knob_record_valid()` in `capture-raw/knob_capture.inc` (`requested_us<39`,
`coarse<5`), `capture-raw/knob_transform.py`, and the metadata check in
`storage/photo_store.c`. Line length stays 1280, ASA stays 100, slow end stays
125 ms. Against the 167 µs build the receiver differs in 6 bytes, the USB app
in 2 and the stage1 prefix in 8. `package.py` admits the new pair as
`FASTEST_CONTROLS_*`, not independently reviewed.

Curve error against the ideal exponential is now up to 1.6% at the short end
(small integer table entries). It matters less than the line rounding there:
the shortest settings are 5, 6, 7... whole lines, about 20% apart.

**Evidence:** `test_capture_controls.py` passes. Installed on the camera (see
`release/NOTES.md`, same date). No photo has been taken on this image.

**Unknown, to be answered by shooting at the fast end:** whether the sensor
really applies fewer than 21 lines on this unit (if it clamps, the applied
read-back differs and the photo fails), and whether the "extra delay" under 21
lines or the shorter exposure loses the frame to a late arm (photo fails after
the 3 s wait). Both fail safe: no photo, error blink. Roll back with
`--target sixthousandth-asa100-2026-11-21`.

## 2026-11-25 — 5-line exposures work on this camera; the exposure knob is not even over its travel

Checked the EXIF comment of the 145 photos taken since the 39 µs image was
installed (GX_0000640 to GX_0000784, read from the Photos library originals).
All say `settings=applied` and slot numbers have no gaps. 11 are at
`exposure_us=40` (5 lines) and 21 are shorter than the old 167 µs floor; the
5-line frames taken before the test series hold a real picture (mean 95-230 of 1023, under 1%
clipped), so the sensor accepts under 21 lines here and the frame still
arrives. Not shown: that the light collected scales with the line count under
21 lines. The one controlled series (GX_0000778-784, one scene, knob stepped
"a quarter turn" per shot) was at the dark floor (mean 64-66) from 167 µs
down, too dim to tell.

That series read 125007, 124760, 124267, 63475, 1887, 167, 40 µs: the first
two steps moved the exposure under 1%, the remaining four covered 1, 5.1, 3.5
and 2.1 stops. So the knob voltage is not linear in rotation at the slow end
(taper, or travel below `adc_low`); the raw ADC value is not in the photo
comment, so which one is not known.

## 2026-11-25  Exposure knob: about 3 stops per eighth turn in the middle, dead at both ends

Second series, one scene, knob stepped "an eighth turn" per shot by hand
(GX_0000785-792): 125007, 118583, 60577, 7626, 1099, 103, 40, 40 µs. Steps in
stops: 0.08, 0.97, 2.99, 2.79, 3.42, 1.36, 0. The three middle steps agree, so
the logarithmic curve holds where the wiper moves; the whole 11.7 stops sit in
roughly half a turn, with about a quarter turn of little or no change at the
slow end and an eighth at the fast end. `adc_low` and `exposure_high` are
sampled on every shot, so this is not a stale calibration constant. Cause not
established (pot track ends, taper or knob slipping on the shaft); the raw
wiper value is in the capture record but not in the photo comment. The scene
was again at the dark floor from 103 µs down, so exposure linearity under 21
lines is still not shown.

## 2026-11-25  The dead knob travel is at the pot, not in the firmware

The photo comment is written at export time, so re-downloading the two test
series (GX_0000778-792) on the new image gave their raw readings. References
are steady on every shot: `knob_low` 0-5, `knob_high` 3840-3842. The eighth-turn
series reads `knob_raw` 1, 29, 350, 1332, 2256, 3390, 3841, 3840, i.e. 0, 0.7,
9, 35, 59, 88, 100, 100 % of the reference span; the quarter-turn series reads
2, 2, 3, 326, 2000, 3169, 3842. So the wiper voltage itself sits at the low
reference for the first part of the rotation, rises about 25 % per eighth turn
through the middle and reaches the high reference before the end stop. The
mapping from voltage to exposure is doing what it should; no table or
calibration change can recover travel where the wiper does not move. Not
established: whether the pot's electrical angle is that short, or the knob
turns on the shaft, or the hand-judged eighth turns were larger than 45
degrees. The pot's datasheet has not been read.

## 2026-11-25  Third knob series: live within an eighth turn of each end

Four shots from "an eighth turn in" to "an eighth turn before the end"
(GX_0000793-796): `knob_raw` 495, 1303, 2022, 3400 of 3841 (12.8, 33.9, 52.6,
88.5 %), exposures 44474, 8127, 1799, 103 µs. That is 8.8 of the 11.7 stops;
1.5 stops at the slow end and 1.4 at the fast end lie outside it. An eighth
turn from the slow stop read 0.7 % in the previous series and 12.8 % here, so
hand-judged turns are not repeatable enough to size the dead travel; a marked
knob or a protractor is needed for that.

## 2026-11-25  Fourth knob series, stop to stop: full range, about one step in seven dead at each end

Eight shots from the slow stop to the fast stop (GX_0000797-804): `knob_raw`
19, 35, 581, 1331, 2046, 2812, 3738, 3841 (0.5, 0.9, 15.1, 34.6, 53.2, 73.2,
97.3, 100 %), exposures 120565, 116370, 37071, 7650, 1703, 342, 56, 40 µs.
Steps in stops: 0.05, 1.65, 2.28, 2.17, 2.32, 2.61, 0.49. The slow stop reads
19 counts, not the reference, so the longest exposure reached was 120.6 ms,
0.05 stop short of 125 ms. The first step moved the wiper 0.4 % and the last
2.7 %; the five between are 14-24 % each. If the seven steps were equal in
angle, about one seventh of the rotation at each end does little, which
matches the second series. All eight were fetched by the importer in one run
(catalog 804), the first plug-in since its `settle()` fix.

## 2026-11-28  ASA wiper reading in the photo comment, to diagnose the ASA knob

**Why:** the user wants the ASA knob working. It has read only its ends since
November 16 (entry above), and the comment showed only the exposure wiper.
`photo_store.c` now writes `asa_raw=` (12-bit ADC counts of the A5 wiper)
after `ASA=`. ASA itself stays fixed at 100 until the readings sweep.
**Removed:** the ` (provisional)` suffix after the ASA value, to keep the
worst-case comment inside its 503 bytes (the new field is the same 14 chars).
**Evidence:** `storage/test_photo_store.py` 19 tests pass; build
`tmp/asaraw-usb` (usb `8fea513b…`), package `tmp/asaraw-package` with the
`exposure-fast-capture` receiver, installer target `asa-reading-2026-11-28`.

## 2026-11-28  ASA wiper reads 0-4 counts on every shot of the asa-reading image

Photos at slots 984-992 (the user turned the ASA knob between shots) all record
`asa_raw` 0-4 with `knob_high` 3840-3842 and adc_low 0-4, while the exposure
wiper in the same shots reads 1482-3436. So A5/PG15 sits at ground whatever the
knob does; the 3840 readings seen on November 16 have not recurred. The A4
excitation reference itself reads full scale. Fault is between the A5 header
pin and the pot's wiper (wrong lug, other track, or open wiper joint); not
established until metered. ASA stays fixed at 100.

## 2026-11-28  ASA photo sweep: the wiper reads its full range, then sticks at 3841

Same asa-reading image, user's knob sweep. Slots 1020-1034 still read 0-3.
Slots 1035-1043 sweep cleanly: 3841, 3841, 3040, 1896, 1043, 1044, 350, 14, 2.
Slots 1044-1049 then read 3840-3841 on every shot. A4 reference stayed
3840-3841 and adc_low 0-4 throughout. The sampling path therefore works
(intermediate codes prove the A5 wiper reaches PG15); the sticking at one rail
then the other matches an intermittent wiper joint, as on November 16.

## 2026-11-28  Live A4/A5 read over ST-LINK: A5 flat at 0 with A4 high

A debugger-only register script (scratchpad `asa_live.py`, not committed) drives
PC12/A4 HIGH on the running USB app and reads ADC1 ch16 (A4 via PF3) and ch7
(A5 via PG15), uncalibrated. 108 samples over 75 s, 11:19:37-11:20:52: A4
4047-4095, A5 0-2 throughout. Non-obvious: in USB mode the CPU sleeps, so
ADC12 needs its sleep clock (`RCC_AHB1LPENSR` bit 5); N6 ADC calibration is a
software averaging loop and `ADCAL` never self-clears; the CLI's write verify
fails on write-only registers and aborts the rest of that call.

## 2026-11-28  Second live read: the ASA knob sweeps its full range

User turning the knob, 11:22:14-11:22:58, 65 samples: A5 swept smoothly 0 to
4072 and back about four times, with A4 4046-4095. Three single samples at
the top of a sweep read 0-2 between ~4050 neighbours (11:22:21, 11:22:50) and
recovered on the next sample. The first live run, 11:19:37-11:20:52, read 0
throughout, so the connection is intermittent rather than broken; the brief
drops at the top end look like the wiper losing contact at, or just past,
the end of the track. An open wiper reads 0 through the board's ~1 Mohm
divider, so a dropout maps to the lowest ASA, not the highest.

## 2026-11-28  ASA knob re-enabled: 100/200/400/800 by sixths of the travel

**Why:** the user chose to enable the knob after the second live read swept
cleanly. `capture_controls_map.c` gets back the original sector line
(0-1/6 ASA 100, 1/6-1/2 200, 1/2-5/6 400, 5/6-1 800, from f5a512f7);
`test_capture_controls.py` and `test_controls_real_hal.py` expect it again.
Host test passes; the real-HAL test skips on this Mac.
**Known limit:** a top-end contact dropout reads 0 and gives ASA 100 for that
shot; `asa_raw` in the comment shows it.
**Evidence:** package `tmp/asa-on-package` (asaraw-usb app, exposure-fast
capture), installer target `asa-knob-2026-11-28`.

## 2026-11-29  Exposure knob back to 1/2 s, with longer START and STOP deadlines

**Why:** the user asked for a 1/2 s maximum. The 2026-11-16 cap at 1/8 s followed shots that saved up to 219 ms exposure (about 235 ms frame) and failed with code 2 from 263 ms (about 279 ms frame). The START-acknowledge and streaming-state waits (`fail(0x75/0x76)`, both code 2) share one 500 ms `HAL_GetTick` deadline. The bracket fits that wait lasting about two frame times (470 ms passes, 558 ms fails). UM2602 §8 says only that the sensor clears a command register once the command has executed, with no timing relative to frames, so this cause is **inferred, not confirmed**.
**Change:** the knob table is `round(39*(500000/39)^(i/64))`, 39 us to 500 ms. The receiver, `photo_store.c` and `knob_transform.py` already accepted 500 ms. `knob_transform.capture` now rewrites both waits to 2048 ms (a single-instruction compare immediate), for knob builds only. The autostop STOP deadline `AST[31]` goes from 1 s to 2 s (800M cycles), because a 1/2 s frame is about 516 ms (62,813 + 2,000 lines). The frame and storage waits (2 s, 3 s) already cover it. A real sensor hang now takes about 2 s, instead of 0.5 s, before it reports code 2.
**Still to update:** the 15.5 mm knob label (`docs/prototype/knob-labels/design.json`) and the README range wording.
**Evidence:** `test_capture_controls.py` passes; `test_controls_real_hal.py` was skipped (no HAL here). Build `tmp/halfsec-capture` (stage1 `d99d2070…`, sector0 `feaa894b…`), package `tmp/halfsec-package`, installer target `half-second-2026-11-29`, `--check` passes. Not installed. The first hardware test is a 1/2 s shot that saves with `settings=applied`.

## 2026-11-29  1/2 s still fails with code 2; knob capped at 240 ms

**Why:** on `half-second`/`led-mix` the user reports two red flashes at the knob's long end, so the 2048 ms START/streaming wait did not fix it. The earlier bracket (219 ms saves at 27,544 coarse / 29,544 frame lines; 263 ms fails at 33,016 / 35,016) straddles 32,768 lines. UM2602 gives FRAME_LENGTH and MANUAL_COARSE_EXPOSURE as 16-bit with no stated maximum (Tables 16 and 38, p. 37). It does list LONG_COARSE_MAX_ERROR (0xA00) and BAD_FRAME_LENGTH_ERROR (0xA02), which put the sensor into ERROR state and stop streaming (§9). A device in ERROR state would also never reach state 3, which would explain why the longer wait made no difference. The 15-bit limit is **inferred**, not documented. The user chose to cap the knob at 240 ms (30,150 coarse / 32,150 frame lines) rather than try a longer line time for long shots or a diagnostic build. The 2048 ms wait and 2 s STOP deadline are kept: a 256 ms frame is close to the old 500 ms wait if that wait spans two frames.
**Rejected (for now):** a longer line length above about 1/5 s, which would reach 1/2 s in under 32,768 lines but touches all three checks and the sensor apply; a diagnostic that reads ERROR_CODE (0x001C) on failure.
**Evidence:** `test_capture_controls.py` passes; package `tmp/quarter-package` (led-mix capture, new sector1 `0c83f1f8…`), installer target `quarter-second-2026-11-29`, `--check` passes.

## 2026-11-29  240 ms saves on hardware

The user reports that a knob-maximum shot on `quarter-second-2026-11-29` saved (240 ms; 30,150 coarse / 32,150 frame lines). This narrows the failure to frames between 32,150 lines (saves) and 35,016 lines (fails), consistent with the inferred ~32,768-line limit. The photo's `exposure_us`/`settings=applied` comment has not yet been read on the Mac.

## 2026-11-30  S-curve exposure knob: the middle moves half as many stops

The user found the middle of the knob too sensitive. The table is now
`39*(240000/39)^f(x)` with `f(x)=0.5+0.5(x-0.5)+2(x-0.5)^3`: 0.5x the stops per
unit of wiper travel at the centre, 1.5x at both ends, same 39 us / 240 ms
endpoints. Chosen over a stronger curve because the ends of the pot are
already compressed (about one seventh of rotation dead at each stop, 2026-11-25),
so pushing more stops there would make them hard to set. The printed knob
label is logarithmic and no longer matches.

## 2026-11-30  Half-stop steps replace the S-curve

Superseding the S-curve entry above, same day: the user asked for every knob
step to be the same exposure change anywhere on the knob, a stop or half stop.
The knob's live travel is now cut into 26 equal slices of `39*2^(k/2)` µs
(39 µs to 225,912 µs), so the exposure only changes in half-stop jumps and
each jump takes the same wiper travel. The top is 226 ms instead of 240 ms to
keep every step exactly half a stop. Not done: hysteresis at slice edges;
ADC noise of a few counts against about 148 counts per slice may flip between
two neighbours if the knob is parked exactly on an edge. Physical rotation is
still not uniform at the pot's two dead ends (2026-11-25), which firmware
cannot fix.

## 2026-11-30  Back to the plain logarithmic curve

Superseding both entries above, same day: the user wants a smooth knob that
changes exposure evenly everywhere, not detents. That is the plain log table
`39*(240000/39)^(i/64)` already committed in e28833f2: every equal wiper
movement is the same number of stops (about 0.2 stop per 1 % of travel). The
middle feels fast because the pot's wiper is dead for about a seventh of the
rotation at each stop (2026-11-25), so all 12.6 stops land in the remaining
five sevenths; firmware cannot spread stops into travel where the voltage does
not change. Fixes for that are physical: a pot with a longer electrical angle,
or a gear/larger wheel.

## 2026-11-30  Live exposure-knob sweep: even in stops, about 1-1.7 stops per hand step

Debugger-only read on the running USB app (scratchpad `exposure_live.py`, not
committed; adapted from `asa_live.py`: drives PF5 LOW / PF6 HIGH, ADC1 ch5/ch11
references once, then ch10 wiper in continuous mode, ~1 sample/s). References
steady: low 0-3, high 4063-4071. User's sweep from the slow stop in roughly
equal hand steps, 20:39:18-20:40:33, held positions 0.9, 8.7, 19.5, 29.5,
38.5, 46.8, 57.3, 68.3, 81.9, 95.0 % of span: steps of 7.8-13.6 %, i.e.
1.0-1.7 stops each on the log map, slightly larger toward the fast end and
with no extra sensitivity in the middle. Readings match the firmware's log
curve. The slow stop reads 0.9 %, so the longest reachable exposure is
about 222 ms, not 240 ms. The "sensitive middle" is the whole range being
12.6 stops over a short turn, not a curve or taper defect.

## 2026-11-30  Exposure knob ends pinned over the last 2 % of travel

User's choice after the live sweep: keep the smooth log curve and range, but
map the last 2 % of the wiper span at each end to the end value
(`capture_controls_map.c`), so the slow stop (0.5-0.9 %) gives 240 ms and the
fast stop gives 39 us. The curve between is 2 % steeper (12.6 stops over 96 %
of the span).

## 2026-11-30  blink-good would not start USB: the selector's USB load ran past its 100 ms limit

After `blink-good-2026-11-30` was installed the camera took photos on battery
but never enumerated. Read over ST-LINK hot-plug with the CPU parked:
selector record `0x343F9000` = `USB1, 0xE003` (boot_read of the USB app
failed); XSPI1 `AR=0x12000`, `DLR=35481`, `SR` busy with data waiting, no
error flag; RAM at `0x34300000` matched `usb.bin` for the first 31,056 of
35,482 bytes. So `boot_read` hit its 40,000,000-cycle limit mid-copy, not a
CRC or flash fault. The installed sector 1 held the right USB app (CRC
2625412926). A power cycle repeated it.

Rolled back to `quarter-second-2026-11-29`: record reads `USB1, 4`, load done
13.36M cycles after selector start (2.58M of that before the load), i.e. about
27 ms for the same 35,482 bytes, and the camera enumerates. The two selectors
have the identical read loop, 8 bytes further on in blink-good (the 2 % end
pinning added 8 bytes to `capture_controls_map` ahead of it; loop at
`0x342016ca` instead of `0x342016c2`). Caches are off there by design, so the
loop's speed appears to depend on where it sits; why an 8-byte move costs about
4x is not established. 2026-11-08 measured 36.9 ms for 34,462 bytes.
**Constraint learned:** any change that moves code in the selector can break
USB start, and neither the host tests nor the installer's checks catch it;
after installing, read `0x343F9004` (4 = loaded) or see the camera enumerate.

The 11 sweep photos taken on blink-good (GX_0001558-1568) confirm the end
pinning: `knob_raw` 3 and 45 (1.0 %) both gave 240000 us, 3840-3841 gave 40 us
(5 lines), all `settings=applied`; between, 12.4 % -> 93 ms, 33 % -> 14 ms,
52 % -> 2.6 ms, 68 % -> 589 us, 89 % -> 88 us.

## 2026-11-30  Loader limit raised to 400 ms; blink-good starts USB

User's choice: `boot_read.h` limit 40M -> 160M cycles (hook and selector),
keeping the knob end pinning. Reinstalled `blink-good-2026-11-30` (new
hashes): selector record `USB1, 4`, load finished 48.27M cycles after selector
start (2.56M before the load), i.e. 114 ms for the 35,482 bytes, and the
camera enumerates. So this placement of the loop really is about 4x slower
than quarter-second's 27 ms; the cause is still not established, and the new
limit leaves 3.5x margin over the slow case. `test_boot_package` has one
error (`test_usb_exporter_must_bind_current_ckn1_schema_and_reader`) that
fails the same way without today's changes.

## 2026-12-04  S-curve exposure knob returns: the middle moves half as many stops

After four days on the plain log curve (blink-good) the user again asked for
the middle of the knob to be more spread out. Superseding "Back to the plain
logarithmic curve" (2026-11-30): the table is `39*(240000/39)^f(x)` with
`f(x)=0.5+0.5(x-0.5)+2(x-0.5)^3`, the curve of the first 2026-11-30 entry.
That entry said the ends run at 1.5x; the slope there is 2x. The middle half
of the wiper travel covers 3.9 stops (1/1280-1/85 s) instead of 6.3, and the
last tenth at each end covers 2.2 stops. Same 39 us / 240 ms ends; the 2 % end
pinning stays. Offered and not chosen: a quarter of the sensitivity at the
centre (2.5x at the ends, 2.6 stops in the last tenth), and keeping an even
knob over a narrower range (about 1/4000-1/15 s). Only table data changed in
the selector (123 bytes; `selector.symbols` and `hook.symbols` identical to
blink-good), so the loader code did not move. The printed label is logarithmic
and no longer matches.

## 2026-12-15  ASA locked at 100 while the ASA wheel's ground is disconnected

**Why:** the user: "the ground pin on the iso thumwheel got disconnected. can we lock iso to 100 for now until i get it repaired?" With the ground open the wiper sits at the excitation level: GX_0003787 and GX_0003788 carry `asa_raw=3828`, `ASA=800`. `capture_controls_map.c` sets `sector=0` again, as it did from 2026-11-20 to 2026-11-28; the line that reads the wheel is kept in the comment above it. `asa_raw` and `asa_q16` are still recorded, and the range checks on the ASA readings are unchanged, so a photo still fails if the excitation reading falls under 3000 counts above the low reference.
**To undo** when the wheel is repaired: restore that line, the two asserts in `test_capture_controls.py`, and package again, or install `exif-2026-12-15`, which is this image with the wheel live.
**Evidence:** `test_capture_controls.py` passes with every wheel position giving ASA 100. Package `tmp/iso100-package` (exif-usb app, grade5 capture), installer target `iso100-2026-12-15`. The selector is 7,660 bytes (was 7,724), so its code moved; `test_selector_hold.py` does not compile on macOS (Mach-O rejects the `.text.entry` section attribute), with or without this change.

## 2026-12-15  Shutter wheel stepped in quarter stops

**Why:** the user: "shutter speeds on a manual camera are stepped by exposure stops 1/2 stop or 1/3 stop. can we do something similar? maybe 1/4 stops?" `capture_controls_exposure` still follows the S-curve of 2026-12-04, then takes the nearest of 52 fixed settings: quarter stops counted from 1/1000 s, each rounded to whole sensor lines, 39 us to 240 ms. The top setting stays 240 ms (the next quarter stop, 256 ms, is past the frame limit) and the bottom stays 5 lines.
**What it does not change:** the three range checks (selector, `capture-raw/knob_capture.inc`, `storage/photo_store.c`) test the range and that lines match the request, not which values inside the range are used, so the capture code and the USB app are the ones already installed.
**Chosen:** counted from 1/1000 s and not from 1 s, so the whole stops read 1/1000, 1/500, 1/250, 1/125 s in the metadata; from 1 s they would be 1/1024, 1/512, 1/256, 1/128. The two differ by 0.03 stop. Below 1/125 the whole stops are 1/62.5, 1/31, 1/16, 1/8.
**Limits:** the wheel has no detents and each shot reads it fresh, so a wheel resting on a boundary can give either neighbour, a quarter stop apart. With the wheel reading 2 to 3840 counts the steps are 33 to 146 counts wide (narrowest near the ends, where the S-curve is steepest); ADC noise on this board has not been measured against that. Below about 1/5000 s one sensor line (7.96 us) is more than a quarter stop, so the fastest settings are 5, 6, 7, 8, 9, 11, 13 lines.
**To change the step:** `STEPS_PER_STOP` in `test_capture_controls.py`; the failing test prints the table to paste into `capture_controls_map.c`. Third stops would be 39 settings, 45 to 195 counts wide, and match the usual camera values (1/800, 1/640).
**Evidence:** `test_capture_controls.py` (table matches its formula; all 52 settings reachable over the travel and nothing between them; 1/1000 s is 126 lines, 1/500 s is 251). Selector 7,920 bytes (was 7,660). Package `tmp/quarterstop-package`, installer target `quarterstop-2026-12-15`; it carries the ASA lock of the entry above.

## 2026-12-15  Third stops, equally spaced on the wheel; quarter stops and the S-curve dropped

**Why:** the user, after the quarter-stop build above and before it was installed: "change to 1/3 stop values since that's more standard. make sure the distance on the wheel is the same for each 1/3 stop". This replaces the entry above and the S-curve chosen 2026-12-04.
**What:** `capture_controls_exposure` is now a 39-entry table indexed by position: third stops counted from 1/1000 s, each rounded to whole sensor lines, 39 us (5 lines) to 240 ms. In the metadata they read 1/1000, 1/800, 1/630, 1/500, 1/400, 1/315, 1/250 ... 1/8, 1/6, 1/5 and upward 1/1250, 1/1600, 1/2000 ... 1/21300, 1/25600. The 65-entry curve table and its interpolation are deleted.
**Removed:** the 2% end pin (2026-11-25). It made the two end settings about 1.8 times as wide as the others. Without it every setting is 1/39 of the electrical travel (98 or 99 counts with references at 2 and 3840); the mechanical stops at 0.9% and 99.9% leave the slowest setting about 64 counts of reach and the fastest about 95. The end values are still reached because the end settings (2.6% of travel) are wider than the 0.5-0.9% the slow stop reads.
**Limits:** the last step, 203 ms to 240 ms, is a quarter stop, not a third: the next third stop is 256 ms, past the frame limit. A wheel resting on a boundary can give either neighbour. ADC noise has not been measured against the 98-count settings.
**Removed too:** installer target `quarterstop-2026-12-15` and its assets; it was never installed.
**Evidence:** `test_capture_controls.py`: table matches its formula; over all 65,536 positions each of the 39 settings covers 1680 or 1681; 1/1000 s is 126 lines, 1/500 s is 251. Selector 7,488 bytes (7,660 in iso100), prefix 7,152 (was 7,160). Package `tmp/thirdstop-package`, installer target `thirdstop-2026-12-15`; it carries the ASA lock.

## 2026-12-15  Wheel settings are the standard shutter speeds, named 1/N in the photo

**Why:** the user, after seeing the third-stop photos (0.010078, 0.000629 ...): "round the shutter speed values to standard shutter speeds". The 39 settings are now the standard third-stop series itself, 1/25600 to 1/5 s, as a list of denominators in `capture_controls.h` shared by the selector and the USB exporter. The selector exposes for round(125625/N) lines; the exporter writes `ExposureTime` as 1/N when a photo's line count is one of those, and as microseconds over 1,000,000 otherwise (older photos, unless they happen to sit on a setting's line count). The comment text still carries the exact microseconds.
**Chosen:** the exposure itself is the named speed (1/60 s is 16.67 ms), not the even third stop a film camera times behind the same name (15.6 ms). Every name is then true to within half a 7.96 us line; the cost is uneven steps, 0.21 to 0.38 stop (1/15 to 1/13 to 1/10), where the names are uneven.
**Exception:** the slowest setting is 240 ms and is named 1/4 s, 4% (0.06 stop) short: 250 ms is past the frame limit. Above 1/8000 the names are the usual electronic-shutter ones (1/10000 ... 1/25600); at 5 to 13 lines the half-line rounding is up to 4%.
**Equal distance on the wheel and no end pin:** unchanged from the entry above. Its 2^(k/3) table is gone; `test_capture_controls.py` now checks that each setting's request gives exactly the line count the exporter names.
**Evidence:** `test_capture_controls.py`, `storage/test_photo_store.py` (a setting reads (1,640), the slowest (1,4), one line off a setting stays microseconds), `test_ptp.py`, `test_controls_adc.py` pass. USB app `tmp/standard-usb` (35,782 bytes, was 35,630; PNG size unchanged), package `tmp/standard-package`, installer target `standard-speeds-2026-12-15`.
