# Release decisions

## 2026-11-14  Publish explicitly and preserve firmware tag and asset identity

**Why:** an uploaded firmware image must continue to identify the same source
commit and recovery metadata. The previous push-triggered workflow could replace
assets under an existing tag without checking its commit, so a normal merge or
retry could silently change the meaning of a release. Publishing now requires
manual workflow dispatch, an explicitly enabled committed request and its exact
tag. The historical knob request is disabled. A tag on another commit, changed
metadata or an existing mismatched asset stops publication. A matching published
release is a no-op; only a matching unpublished draft may receive missing assets,
and all downloaded asset bytes are checked before publication.

**Rejected:** publication triggered by an ordinary source push; moving a release
tag; replacing existing assets with `--clobber`; treating network/authentication
errors as proof a release does not exist; publishing a partly uploaded release.
Correcting historical release notes is a separate, explicit action and does not
authorize changing the associated tag or binary assets.

**Evidence:** `.github/workflows/publish-release.yml`, `publish.py`,
`test_publish.py`, and the superseded notice in
`knobs-2026-11-14/RELEASE_NOTES.md`. Offline fake-service tests cover partial
upload/retry, byte mismatches, moved tags, metadata changes and HTTP failures.
No GitHub publication or hardware operation is performed by those tests.

## 2026-11-14  A timed-out NOR write must finish safely before readback or retry

**Why:** `firmware/usb-ptp/nor.py read` halts the target and replaces the RAM
helper. A host timeout does not stop an in-progress flash operation, and even a
`DONE` record can report controller/flash uncertainty. The old release notes
incorrectly suggested an immediate read and retry. Corrected instructions require
a fresh operation-matched completion record and the same result/safety-flag
checks used by `firmware/boot-timing/nor_bench.py` before a helper replacement.

**Rejected:** treating a host timeout, a stale status file, or `DONE` alone as
proof of a safe halt; automatically resetting, reading flash or repeating a
write while the original operation's completion remains unknown.

**Evidence:** `knobs-2026-11-14/RELEASE_NOTES.md`, "If something goes wrong";
`firmware/boot-timing/nor_bench.py` completion checks and timeout behavior;
`firmware/usb-ptp/nor.py` read-helper loading path. This documents the existing
hardware safety requirement and adds no new approval requirement.


## 2026-11-14  Publish calibrated controls as a new r2 prerelease

**Why:** after consolidation the user explicitly asked for the release to
contain our firmware and for a review of its notes. The previous release still
identifies different bytes, so `knobs-2026-11-14-r2` carries the canonical image
under a new immutable tag. It includes both flash sectors, a complete package
with exact recovery records, an installation guide and checksums that match
the actual downloadable files. The outer manifest relocates build provenance
to committed evidence; executable and recovery bytes are unchanged.

**Rejected:** replacing binaries under the old tag, reusing a whole-build hash
list that cannot verify loose downloads, labeling publication as installation,
or calling this bench-specific procedure a portable installer. The notes
separate offline checks from the remaining physical controls, images, USB,
latch/recovery, timing and energy qualification.

**Evidence:** `knobs-2026-11-14-r2/RELEASE_NOTES.md`, `INSTALL.md`, package
manifest and inner/outer SHA256SUMS; `request.json` explicitly enables this
user-requested publication. No instrument or target-memory operation is part
of preparing or publishing this release.


## 2026-11-14  Confirm an existing draft before resuming after lookup uncertainty

**Why:** r2 creation returned successfully, but the immediate tag/list lookup
failed to rediscover the new draft. Subsequent read-only checks found one
matching empty draft, and the normal publisher safely resumed missing uploads.
The cause of the transient lookup result was not determined. After publication,
all eight public downloads and both checksum lists were verified, and the
completed request was disabled again. A future publisher improvement can use
the returned draft ID or bounded read-only rediscovery before reporting failure.

**Rejected:** treating a lookup miss after creation as permission to create
another release, overwriting assets during retry, or assuming upload success
alone proves the public downloads contain the intended firmware.

**Evidence:** `knobs-2026-11-14-r2/PUBLICATION.json`; source/release tag remains
`a2e30d251c39c08378f84ffccc002ea3737b2c5e`. No hardware operation occurred.

## 2026-11-14  Add current knob artwork without replacing release firmware

**Why:** the user explicitly requested the current two-knob SVG in the
repository and attached to the most recent release. The additive
`knob-labels-15p5mm.svg` asset on `knobs-2026-11-14-r2` contains two solid
15.5 mm labels, exposure 1/1000–1/2 second and provisional ASA 100–800,
with centered captions and ASA-only sector dividers. The source generator
and design inputs are retained with the SVG. This artwork is published
after the original firmware release; its asset record carries its own hash.

**Rejected:** moving the firmware tag, repackaging or replacing the eight
existing assets, rewriting their original checksum lists to imply the art
was present at firmware publication, or changing the automatic publisher's
immutable-firmware policy. This is the user's specific authorization for
an additional artwork attachment, not a change to firmware publication rules.

**Evidence:** [SVG](../docs/prototype/knob-labels/knob-labels-15p5mm.svg),
[generator](../docs/prototype/knob-labels/generate-labels.ps1), and
[download verification](knobs-2026-11-14-r2/KNOB_LABELS_ASSET.json).
The downloaded SVG and GitHub's asset digest match the local SHA-256;
the eight previous asset IDs, sizes and digests are unchanged. No hardware
or laser operation occurred.


## 2026-11-14  Give clean Mac installs a development-mode loader procedure

**Why:** the user requested beginner/AI instructions at the top of the release,
starting without project files or STM tooling. STM32CubeProgrammer's bundled
Nucleo external loader provides that route after deliberate development boot
(JP2 pins 2–3), with verified sector1 then sector0 writes. CN10 carries ST-LINK;
CN8 and the prototype selector's USB position supply the target independently
of HOLD. This differs from our normal-boot UART park, where the same standard
loader previously stalled. The Windows bench helpers remain a separate path.
The Mac GUI/CLI route is documented from ST's current guidance and the recorded
Windows development-mode success, not claimed as a fresh Mac hardware test.

**Rejected:** requiring a repo/compiler/Python installation for prebuilt firmware;
using a normal-boot recovery park with the standard loader; carrying forward the
old diagram's CN8-unplugged advice for this two-cable USB-powered procedure;
changing published firmware/archive bytes merely to correct installation text.
`CURRENT_RELEASE_NOTES.md` is the mutable live body. Original attached notes,
INSTALL, ZIP and checksums remain their publication snapshot, explicitly labeled
as such in the current body.

**Evidence:** `knobs-2026-11-14-r2/CURRENT_RELEASE_NOTES.md` and its official ST
links; `firmware/capture-timing/evidence/2026-10-20-vcp-sd-smoke/programming/`
contains successful standard-loader programming, full64KiB verification and
preservation of the following4KiB. The normal-boot distinction is recorded in
`firmware/boot-timing/NOTES.md`. No instrument, firmware or SD operation occurs
in this documentation task.


## 2026-11-14  Use a guided UART installer because the boot jumpers are inaccessible

**Why:** before the preceding Mac-guide draft was published, the user clarified
that the boot jumpers cannot be reached and requested a Python utility using
the existing debug boot path. They then specified novice-friendly prompts:
connect both USB cables, arm recovery, switch to USB, detect the MCU and show
programming progress. The default utility queues C0 at1Mbaud before requesting
the switch, verifies the exact early UART park, backs up both NOR sectors and
the following4KiB, programs secondary then primary, independently rereads all
three regions, and verifies the new UART park before normal reset. The user
explicitly requested offline preparation only; no board/instrument operation
is part of this task.

**Rejected:** the unpublished development-jumper guide (superseding the
preceding entry's proposed path); using ST's stock external loader after
normal-boot UART recovery; hardcoded COM8/Windows/tmp paths; compiling helpers
on the user's Mac; treating timeout or DONE alone as safe flash completion;
resetting or retrying after uncertain completion; silently assuming a physical
power-switch state from elapsed time. The GUI-style console reports actual
stages/pages, and the source-selector instruction remains necessary because
software observes verified recovery, not the switch contact itself.

**Evidence:** `installer/` source, frozen helper manifests/disassemblies and
`assets/PROVENANCE.json`, exact D8/r2 recovery profiles, and offline tests of
recovery, NOR completion and complete installation failure paths. Helper
binaries are unchanged; the new host orchestration and macOS behavior are
explicitly unqualified on hardware. A persistent per-probe record prevents
blind retries after unresolved mutation, including serial reset before a SWD
halt. Original firmware release assets stay immutable; the guided installer
is a separately identified additive asset. `CURRENT_RELEASE_NOTES.md` supplies
the current release body; its older attached notes remain the publication snapshot.

## 2026-11-16  First Mac hardware install needed 200 kHz SWD and two output filters

The guided installer first completed on a Mac (Apple Silicon, STM32CubeProgrammer
2.23.0, ST-LINK V3J15M6 serial 002100203335511035383531) only after three local
changes to `installer/camera_install.py`, all still uncommitted:

- strip ANSI colour codes from CLI output (they hid the `-coreReg` lines from
  the `^`-anchored parser, giving a false "not the reviewed recovery context");
- drop `libusb: warning` lines before the `Error:` check;
- `freq=200` instead of `freq=1000`.

**Rejected:** keeping 1000 kHz. With the camera parked in recovery, hot-plug
reads and `-halt -coreReg` were reliable, but RAM downloads froze the ST-LINK
USB interface (`device not responding`, then `DEV_USB_COMM_ERR` until replug)
after roughly 30-70 KiB sent, on two different Mac ports. Splitting the 64 KiB
download into 4 KiB pieces did not help (failed on the ninth). At 200 kHz about
1.5 MB of RAM downloads and the full install passed with no libusb warning.
Cause not established; a hub and a newer ST-LINK firmware were not tried.

**Evidence:** `~/global-x-camera-installs/20261116-125222-144111` on that Mac
(`complete.json`, verified sector hashes 6ddf4499... / 206da4c0..., backup of the
D8 image 1a9278ab... / ed6d4169...). Knob behaviour, D8 latch and capture on
the r2 image were not checked in this session. `test_camera_transport` has two
path tests that fail on macOS (`/var` vs `/private/var`).

## 2026-11-16  Mac reproduces r2 byte-for-byte; installer gains a second pinned image

ST's macOS build of the same compiler (GNU Tools for STM32
12.3.rel1.20240612-1315, plugin `...gnu-tools-for-stm32.12.3.rel1.macos64_1.0.200.202406191456`
from ST's public STM32CubeIDE 1.16.0 update site, SHA-256 `c11d71cc...1bbb`
as published in that site's index) rebuilds r2 exactly: `package.py` on
unmodified source with the committed `2026-11-13-knob-controls` USB and capture
inputs, HAL v1.3.0 and the committed CMSIS gives sector0 `6ddf4499...` and
sector1 `206da4c0...`. Arm's stock 12.3.Rel1 does not (selector ~300 bytes
larger, hook one word over its slot). Only `package.py` is needed for a
controls-table change; the Windows-only `build.py` scripts are not.

The same build with the 1/8 s exposure table gives sector0 `dadacbe3...2595`,
sector1 `f07fa113...5506`, recovery prefix `0633756f...c783`. Against r2 it
differs in 148 bytes of sector1 (the 65-entry table and the 500000 -> 125000
literal) and 5 bytes of sector0 (boot-header checksum byte at 0x64 and the
4-byte word at hook offset 0x1b4). Nothing else changed; sizes are identical.

Installer: `--target eighth-second-2026-11-16` selects this image from
`assets/firmware-eighth-second`; the default stays r2. The image is added to
`camera_recovery.APPROVED` and `profiles.json` so a camera running it is
recognised and can be rolled back to r2. That allowlist says adding an image
needs review: the review here is the byte diff above, done on the Mac at the
camera owner's request, not an independent one.

Rejected: retargeting the installer's single pinned image (the original
installer would then not recognise the camera, leaving no rollback path).
Not done: release packaging, tag, README/profile wording, knob label.

## 2026-11-16  1/8 s image installed on hardware from the Mac

`camera_install.py --target eighth-second-2026-11-16` over r2 at 200 kHz:
backup matched r2 (`6ddf4499...` / `206da4c0...`), independent readbacks match
`dadacbe3...` / `f07fa113...`, the following 4096 bytes are unchanged, and
post-install UART recovery identified the new prefix. No libusb warnings.
Evidence is the installer's own log folder on the Mac
(`global-x-camera-installs/20261116-213908-892559`, not committed). Photos and
knob behaviour on this image were not checked in this entry.

## 2026-11-16  Third installer image: 1/8 s maximum with ASA fixed at 200

`--target asa200-eighth-second-2026-11-16` (assets in `firmware-asa200`):
sector0 `653b5b29...ed9b`, sector1 `5ac715ac...2ea5`, recovery prefix
`571ea294...03fc`, same compiler and committed inputs as the entries above.
Unlike the 1/8 s image this is a code change, not a table change: the selector
is 72 bytes shorter (7644), so most of sector1 differs and the hook's selector
length and checksum words change. Checked by host test and by disassembly of
`capture_controls_map` (stores gain code 16 and ASA 200 unconditionally); not
independently reviewed. Reason for the change is in `firmware/usb-ptp/NOTES.md`.

## 2026-11-16  ASA-200 image installed on hardware from the Mac

`camera_install.py --target asa200-eighth-second-2026-11-16` over the 1/8 s
image at 200 kHz: backup matched `dadacbe3...` / `f07fa113...`, independent
readbacks match `653b5b29...` / `5ac715ac...`, the following 4096 bytes are
unchanged, and post-install UART recovery identified the new prefix. Photos on
this image were not checked in this entry.

## 2026-11-20  Fourth installer image: exposure 1/6000-1/8 s with ASA fixed at 100

`--target fast-asa100-2026-11-20` (assets in `firmware-fast-asa100`): sector0
`32a29fb2...5e7a`, sector1 `26b3e31b...baae`, recovery prefix
`f9ded0b0...850a`, same compiler and committed inputs as the 2026-11-16
entries. Selector is 7644 bytes, as in the ASA-200 image; the new 65-entry
table is present in `selector.bin` and the disassembly stores ASA 100. Host
test passes; not independently reviewed. `camera_install.py --check` passes
for this target. The two `test_camera_transport` path failures on this Mac
(`/private/var` versus `/var`) are the same without this change. Reason for
the change is in `firmware/usb-ptp/NOTES.md`.

## 2026-11-21  1/6000 s, ASA-100 image installed with `--restart` after three power-on waits found no recovery park

`camera_install.py --target fast-asa100-2026-11-20 --restart` over the ASA-200
image at 200 kHz: readbacks match `32a29fb2...` / `26b3e31b...`, the following
4096 bytes are unchanged, and post-install UART recovery identified the new
prefix (installer log `global-x-camera-installs/20261121-013225-521720` on the
Mac, not committed). Photos on this image were not checked in this entry.

Three attempts without `--restart` (logs `20261120-232448-445382`,
`20261120-233533-945612`, `20261121-011719-711868`) each stopped after 600 s
with "Not a requested early recovery park" and wrote nothing. In the third the
user moved the selector to BATTERY and back to USB while the stream was armed
(Image Capture logged the camera removed 01:17:10 and added 01:17:31 local;
stream armed 01:17:20), yet every status read from 01:17:22 on succeeded and
returned the same record, state 2 / reason 0. On 2026-11-16 the same wait
showed `cube_timeout` until the switch reached USB. So on this day the MCU
stayed powered and readable with the selector on BATTERY and the ST-LINK
attached, and the selector did not produce a power-on reset. Why is not
established; the ST-LINK had been replugged into a different Mac port. The
first attempt's failure was put down to an early flip at the time; that
explanation is not supported by the third attempt.

## 2026-11-21  1/6000 s image withdrawn as a target; fifth image (1/8 s maximum, ASA 100) built and installed

`fast-asa100-2026-11-20` is removed from `TARGETS` and its sector files are
deleted; its entry stays in `APPROVED` and `profiles.json` (marked
superseded) so a camera carrying it is recognised and can be replaced. Reason
in `firmware/usb-ptp/NOTES.md` of this date.

`--target asa100-eighth-second-2026-11-21` (assets in `firmware-asa100`):
sector0 `95c65f79...99c3`, sector1 `17b5381b...0062`, recovery prefix
`55f69301...6785`. Host test passes, `--check` passes, not independently
reviewed. Installed with `--restart` over the 1/6000 s image at 200 kHz:
backup matched `32a29fb2...` / `26b3e31b...`, readbacks match, the following
4096 bytes are unchanged, post-install UART recovery identified the new prefix
(log `global-x-camera-installs/20261121-014418-738162`, not committed). Photos
on this image were not checked in this entry.

## 2026-11-21  Sixth installer image: 1/6000-1/8 s, ASA 100, with rebuilt capture receiver and USB app

`--target sixthousandth-asa100-2026-11-21` (assets in
`firmware-sixthousandth-asa100`): sector0 `98e1eb4e...c60d`, sector1
`27205e4e...fadf`, recovery prefix `509fd796...d2e5`. Unlike every earlier
image from this Mac it is not the 2026-11-13 capture and USB binaries with a
new selector: both were rebuilt from source with the exposure floor at 167 µs
(`firmware/usb-ptp/NOTES.md`, same date). Against the installed ASA-100 image
the 7160-byte prefix differs in 12 bytes: two receiver-CRC words and the
selector checksum word. Not independently reviewed. `--check` passes.

Installed with `--restart` over `asa100-eighth-second-2026-11-21` at 200 kHz:
backup matched `95c65f79...` / `17b5381b...`, readbacks match, the following
4096 bytes are unchanged, post-install UART recovery identified the new prefix
(log `global-x-camera-installs/20261121-021233-105583`, not committed). Photos
on this image were not checked in this entry.

## 2026-11-21  Seventh installer image: 1/25000-1/8 s (5-line floor), ASA 100

`--target twentyfivethousandth-asa100-2026-11-21` (assets in
`firmware-twentyfivethousandth-asa100`): sector0 `b57a840d...0a21`, sector1
`cb0d52eb...8c59`, recovery prefix `784fc201...6376`. Same macOS rebuild as the
sixth image with the exposure floor lowered from 167 µs to 39 µs
(`firmware/usb-ptp/NOTES.md`, same date). Against the installed 1/6000 s image
the 7160-byte prefix differs in 12 bytes. Not independently reviewed.
`--check` passes.

Installed with `--restart` over `sixthousandth-asa100-2026-11-21` at 200 kHz
with the camera on USB: backup matched `98e1eb4e...` / `27205e4e...`,
readbacks match, the following 4096 bytes are unchanged, post-install UART
recovery passed (log `global-x-camera-installs/20261121-121653-473561`, not
committed). The photo importer was paused for the write and restarted after.
No photo taken on this image yet.

## 2026-11-25  Eighth installer image built (raw knob reading in the photo comment); NOT installed, ST-LINK did not answer

`knob-reading-asa100-2026-11-25`: same capture receiver as
`twentyfivethousandth-asa100-2026-11-21`; the USB app's photo comment gains
`knob_raw`, `knob_low`, `knob_high` (12-bit ADC counts of the exposure wiper
and the two references sampled with it), to find where the knob's travel goes
dead (`firmware/usb-ptp/NOTES.md`, same date). Only `storage/photo_store.c`
changed, but sector 0 and the stage1 prefix change too because the boot hook
and selector embed the USB app's size and CRC. `--check` passes.

Two install attempts stopped at 5%. Each did the UART BREAK and stimulus, then
the first SWD read failed (`cube_call` 1, return 1); no helper ran and no write
was issued. Attempt 1: "Access port is not valid" with the camera off USB
power. Attempt 2, camera on USB: `ST-LINK error (DEV_USB_COMM_ERR)`, and
`STM32_Programmer_CLI -l stlink` then listed the probe with no serial, so the
probe's debug interface is not answering the Mac at all. The camera still
enumerates and lists its photos on the previous image. The first safety record
was moved to
`~/global-x-camera-installs/20261125-201222-711807/cleared-safety-record.json`
with the operator's go-ahead; the second is still in place at
`~/.global-x-camera/installer/`. Note the lock is taken as soon as the BREAK is
sent, so a dead probe leaves a record even though nothing reached the MCU.

## 2026-11-25  `knob-reading-asa100-2026-11-25` installed after replugging the ST-LINK

Third attempt, after the operator unplugged and replugged the ST-LINK cable
(`-l stlink` then showed serial and firmware V3J15M6 again): installer exit 0,
both sections read back identical, neighbouring flash unchanged, post-install
UART recovery passed. The backup matched the previous image (`b57a840d…`,
`cb0d52eb…`). Log: `~/global-x-camera-installs/20261125-202530-105011`. The
second safety record was moved to
`~/global-x-camera-installs/20261125-201612-545049/cleared-safety-record.json`.
The camera enumerated afterwards and 15 photos were downloaded from it; no new
photo has been taken on this image.

## 2026-11-28  `exposure-feedback-2026-11-28` installed

The November 25 image with the capture receiver rebuilt to add post-save
exposure feedback (3 quick green blinks = blown out, 3 slow blue blinks = too
dark, none = OK; see `firmware/capture-raw/NOTES.md`). Same USB app (sector1
`e3e0906f…`). Installed with `--restart` while the camera was idle on USB:
exit 0, both sections read back identical, neighbouring flash unchanged,
UART recovery passed. Log and backup of the previous image:
`~/global-x-camera-installs/20261128-093652-exposure`. Rollback target:
`knob-reading-asa100-2026-11-25`. No photo has been taken on this image yet.

## 2026-11-28  `exposure-levels-2026-11-28` installed

Graded exposure blinks (1-6 green by blown-out share, 1-3 blue by stops under),
replacing `exposure-feedback-2026-11-28` about eight minutes after it went on.
Same `--restart` path, exit 0, both sections read back identical, UART recovery
passed. Log and backup: `~/global-x-camera-installs/20261128-094437-exposure-levels`.
No photo has been taken on this image yet.

## 2026-11-28  `exposure-fast-2026-11-28` installed

Same graded exposure blinks at 50 ms on / 100 ms off. `--restart` path, exit 0,
both sections read back identical, UART recovery passed. Log and backup:
`~/global-x-camera-installs/20261128-103544-exposure-fast`. No photo taken yet.

## 2026-11-28  `asa-reading-2026-11-28` built

The `exposure-fast-2026-11-28` capture receiver with a USB app that adds
`asa_raw` to the photo comment (`firmware/usb-ptp/NOTES.md`, same date).
Sector0 `29cee4f4…`, sector1 `c9142ec2…`, stage1 prefix 7160 bytes
`ac971188…` (8 bytes longer, since the hook embeds the USB app's size).
`--check` passes. Rollback target: `exposure-fast-2026-11-28`.

## 2026-11-28  `asa-reading-2026-11-28` installed

`--restart` while idle on USB, exit 0, both sections read back identical,
neighbouring flash unchanged, UART recovery passed. Log and backup of the
`exposure-fast-2026-11-28` image: `~/global-x-camera-installs/20261128-104605-750477`.
No photo taken yet.

## 2026-11-28  `asa-knob-2026-11-28` built and installed

`asa-reading-2026-11-28` with the ASA sector mapping restored
(`firmware/usb-ptp/NOTES.md`, same date). Sector0 `7be602f2…`, sector1
`c585848c…`, stage1 prefix 7160 bytes `d316678a…`. Installed with `--restart`
while idle on USB: exit 0, both sections read back identical, neighbouring
flash unchanged, UART recovery passed. Log and backup of `asa-reading-2026-11-28`:
`~/global-x-camera-installs/20261128-112407-222549`. No photo taken yet.

## 2026-11-28  `asa-knob-2026-11-28` shot across the ASA range

Slots 1059-1070, all `settings=applied` at the 40 us exposure floor: ASA
followed the knob through all four positions (asa_raw 0-150 -> 100, 671-1915
-> 200, 2177-3062 -> 400, 3841 -> 800, gains 1x/2x/4x/8x), every shot saved.
No top-end dropout was caught in this series.

## 2026-11-29  `exposure-both-2026-11-29` built, not installed

`asa-knob-2026-11-28` with the capture receiver from `tmp/exposure-both-capture`:
a frame that is both blown out and dark now blinks green, pauses 400 ms, then
blinks blue (`firmware/capture-raw/NOTES.md`, same date). USB app and sector1
`c585848c…` are unchanged from asa-knob. Sector0 `92c4b1f0…`, stage1 prefix
7160 bytes `31613a3a…`. Package `tmp/exposure-both-package`. Installer
`--check` passes. The user asked to package only; nothing was written to the
camera. Rollback target stays `asa-knob-2026-11-28`.

## 2026-11-29  `fast-led-2026-11-29` built, not installed

`exposure-both-2026-11-29` plus LED dark while saving and one fast red error
set (`firmware/capture-raw/NOTES.md`, same date). This build changes the early
error engine, which was re-pinned with user approval; the HOLD release bytes
are identical, and the rest is not independently reviewed. USB app and sector1
`c585848c…` are unchanged from asa-knob. Sector0 `fc38b95f…`, stage1 prefix
7160 bytes `8fd61705…`. Package `tmp/fastled-package`. Installer `--check`
passes. Rollback target stays `asa-knob-2026-11-28`.

## 2026-11-29  `fast-led-2026-11-29` rebuilt at 100/150 ms red blinks

Replaces the never-installed 150/250 ms assets of the same target. Sector0
`6341a5ad…`, sector1 `c585848c…` (unchanged), stage1 prefix 7160 bytes
`87eedeb1…`. Package `tmp/fastled2-package`. Installer `--check` passes.

## 2026-11-29  `half-second-2026-11-29` built, not installed

`fast-led-2026-11-29` plus the exposure knob to 1/2 s, with 2 s START and STOP
deadlines (`firmware/usb-ptp/NOTES.md`, same date). The USB-side knob table
changes, so sector1 is new: `2ca2f06b…`. Sector0 `37edb333…`, stage1 prefix
7160 bytes `b45f9c01…`. Package `tmp/halfsec-package`. Installer `--check`
passes. Rollback target stays `asa-knob-2026-11-28`.

## 2026-11-29  `half-second-2026-11-29` installed

Installed with `--restart --non-interactive --confirm-idle` while the camera
was idle on USB: exit 0, both sections read back identical, neighbouring flash
unchanged, UART recovery passed. The ST-LINK had to be replugged first ("No
ST-Link detected"). Log and backup of the previous image (`asa-knob-2026-11-28`):
`~/global-x-camera-installs/20261129-221551-887274`. No photo taken yet.

## 2026-11-29  `led-mix-2026-11-29` built

`half-second-2026-11-29` plus green/blue exposure blinks lit together and no
green save light (`firmware/capture-raw/NOTES.md`, same date). Sector0
`d58b3281…`, sector1 `2ca2f06b…` (unchanged from half-second), stage1 prefix
7160 bytes `56a84d35…`. Package `tmp/ledmix-package`. Installer `--check` passes.

## 2026-11-29  `led-mix-2026-11-29` installed

`--restart --non-interactive --confirm-idle` while idle on USB: both sections
read back identical, neighbouring flash unchanged, UART recovery passed. Log and
backup of `half-second-2026-11-29`: `~/global-x-camera-installs/20261129-222825-820638`.
On half-second (and so here too) the user reports the knob's long end still ends
in red flashes with no photo; the code count is not yet known.

## 2026-11-29  `quarter-second-2026-11-29` built

`led-mix-2026-11-29` with the knob capped at 240 ms (`firmware/usb-ptp/NOTES.md`,
same date). Sector0 `e67ac451…`, sector1 `0c83f1f8…`, stage1 prefix 7160 bytes
`c2391f02…`. Package `tmp/quarter-package`. Installer `--check` passes.

## 2026-11-29  `quarter-second-2026-11-29` installed

`--restart --non-interactive --confirm-idle` while idle on USB: both sections
read back identical, neighbouring flash unchanged, UART recovery passed. Log and
backup of `led-mix-2026-11-29`: `~/global-x-camera-installs/20261129-223614-976851`.
No photo taken yet; the first check is a knob-maximum (240 ms) shot that saves.

## 2026-11-30  blink-good-2026-11-30

quarter-second plus: one fast green+blue blink means a good exposure, then
one extra green per clipped grade and one extra blue per black grade; and the
exposure knob's last 2 % of travel at each stop pinned to 240 ms / 39 µs. Pinned in `camera_install.py`, `camera_recovery.py`
and `profiles.json`; offline `--check` passes. Not yet on hardware.
Installed 2026-11-30 20:42: both sections read back exact, UART recovery
still accepted. Previous image backup: `~/global-x-camera-installs/20261130-204243-561161`.

## 2026-11-30  blink-good rolled back: it could not start USB

`blink-good-2026-11-30` took photos but never enumerated on USB (selector
error 0xE003: the USB app load ran past its 100 ms limit; details in
`firmware/usb-ptp/NOTES.md`). Rolled back to `quarter-second-2026-11-29` at
21:18, read back exact; USB works and the 11 photos taken on blink-good were
imported. Do not install `blink-good-2026-11-30` as built. Backup of the
blink-good image: `~/global-x-camera-installs/20261130-211856-597026`.

## 2026-11-30  blink-good rebuilt with the 400 ms loader limit and installed

Same target name, new hashes (sector0 791ac5e7…, sector1 d5e55489…, prefix
16c24967…). Installed 21:25, read back exact; USB app loads in 114 ms and the
camera enumerates. This supersedes "do not install" above, which applied to
the first build. Backup of the image it replaced (quarter-second):
`~/global-x-camera-installs/20261130-212525-838267`.

## 2026-12-04  scurve-2026-12-04

blink-good plus: the exposure knob on an S-curve (half as sensitive in the
middle, twice at the ends) and exposure blinks at ten a second, up to ten,
graded up to 80 % of the frame. Hashes: sector0 378630ed…, sector1 5ccfc849…,
prefix 07b81579…. Pinned in `camera_install.py`, `camera_recovery.py` and
`profiles.json`; offline `--check` passes.
Installed 2026-12-04 11:31: both sections read back exact, UART recovery
still accepted, camera enumerates, selector record `USB1, 4`, USB app load
121 ms. Backup of the image it replaced (blink-good):
`~/global-x-camera-installs/20261204-113114-275548`. Blinks and knob feel not
yet confirmed by the user on battery.

## 2026-12-04  early-blink-2026-12-04

scurve plus: the exposure blinks start as soon as the frame is validated and
run while the card is written, instead of after the save. Hashes: sector0
25e56b77…, sector1 5ccfc849… (unchanged from scurve), prefix 70d770dd….
Pinned in `camera_install.py`, `camera_recovery.py` and `profiles.json`;
offline `--check` passes.
Installed 2026-12-04 19:48: both sections read back exact, UART recovery
still accepted, camera enumerates, selector record `USB1, 4`. Backup of the
image it replaced (scurve): `~/global-x-camera-installs/20261204-194823-517567`.
No photo taken on it yet: a saved short exposure and a saved 240 ms exposure
are the first checks, since the blinks now run inside the save.

## 2026-12-04  early-blink confirmed; red-done-2026-12-04

early-blink: the user took eight photos on battery (GX_0002212 to GX_0002219);
all eight imported with no failure. Which shutter speeds they covered was not
checked.

red-done: early-blink plus one 40 ms red blink when the save and SD shutdown
are complete. Hashes: sector0 71497e09…, sector1 5ccfc849… (unchanged),
prefix 56745b9e…. Pinned in `camera_install.py`, `camera_recovery.py` and
`profiles.json`; offline `--check` passes.
Installed 2026-12-04 20:03: both sections read back exact, UART recovery
still accepted, selector record `USB1, 4`. The HOST port was not connected to
the Mac, so enumeration was not checked. Backup of the image it replaced
(early-blink): `~/global-x-camera-installs/20261204-200349-760486`.
No photo taken on it yet.

## 2026-12-04  red-done confirmed; grade5-2026-12-04

red-done: the user took 14 photos on it (GX_0002220 to GX_0002233); all 14
imported with no failure.

grade5: red-done with the exposure grades at 5, 7, 10, 14, 20, 28, 40, 57,
80 % of the frame. Hashes: sector0 53762b1b…, sector1 5ccfc849… (unchanged),
prefix 1204e076…. Pinned in `camera_install.py`, `camera_recovery.py` and
`profiles.json`; offline `--check` passes.
Installed 2026-12-04 20:09: both sections read back exact, UART recovery
still accepted, selector record `USB1, 4`. Backup of the image it replaced
(red-done): `~/global-x-camera-installs/20261204-200953-239613`.
No photo taken on it yet.

## 2026-12-15  exif-2026-12-15 built, not installed

grade5 with the USB app that writes shutter speed and ISO as EXIF fields in
exported photos (`firmware/usb-ptp/storage/NOTES.md`, same date). Capture code
is grade5's: sector0 differs from it in 5 bytes (the USB app's length and the
checksum words), the selector in 8, the hook in 4. Built from `tmp/exif-usb`
and `tmp/grade5-capture/staged` into `tmp/exif-package`. Hashes: sector0
98640ad1…, sector1 6d0042d4…, prefix 00874bd4…. Pinned in `camera_install.py`,
`camera_recovery.py` and `profiles.json`; offline `--check` passes for it and
for grade5. USB app load time not measured: the app is 148 bytes longer than
the one that loaded in 121 ms against the 400 ms limit.

## 2026-12-15  exif-2026-12-15 installed

First attempt (`--restart --non-interactive --confirm-idle`) stopped at 5 %:
the first programmer call, a read, failed with `DEV_USB_COMM_ERR` 90 ms after
the UART stimulus, although the probe had listed normally a minute before.
Nothing was written. The user replugged the ST-LINK and approved clearing the
record; it was moved to
`~/global-x-camera-installs/20261215-221106-637820/safety-record-moved.json`.
Second attempt installed 22:17: both sections read back exact, neighbouring
flash unchanged, UART recovery still accepted, camera enumerates. Backup of
the image it replaced (grade5): `~/global-x-camera-installs/20261215-221751-072688`.
Checked on the camera: GX_0003787 and GX_0003788, taken before the install,
re-downloaded at 3,064,220 bytes; macOS's image library reads ExposureTime
0.000048 and 0.000159 s and ISO 800 from them, matching their comments.
Not checked: how Apple Photos shows the two fields; a photo taken on this
image; the USB app's load time.

## 2026-12-15  exif confirmed; iso100-2026-12-15 installed

exif: the user took seven photos on it (GX_0003789 to GX_0003795); all seven
imported with no failure.

iso100: exif with ASA locked at 100 while the ASA wheel's ground is
disconnected (`firmware/usb-ptp/NOTES.md`, same date). Hashes: sector0
57d4a7fb…, sector1 d55d2782…, prefix fe1a5110…. Pinned in `camera_install.py`,
`camera_recovery.py` and `profiles.json`; offline `--check` passes.
Installed 22:32 with `--restart --non-interactive --confirm-idle`: both
sections read back exact, UART recovery still accepted, camera enumerates.
Backup of the image it replaced (exif):
`~/global-x-camera-installs/20261215-223249-897092`.
No photo taken on it yet, so ASA 100 in a saved photo is not confirmed.

## 2026-12-15  quarterstop-2026-12-15 built

iso100 with the shutter wheel stepped in quarter stops
(`firmware/usb-ptp/NOTES.md`, same date). Hashes: sector0 ccf72c55…, sector1
7142f5bc…, prefix 63aa71c7…. Pinned in `camera_install.py`,
`camera_recovery.py` and `profiles.json`; offline `--check` passes.
`capture-raw/test_knob_controls.py` has one error, a bring-up file missing
from `tmp/bringup/d8-hold-20261113`; it does not read the mapping.

## 2026-12-15  iso100 confirmed; quarterstop removed; thirdstop-2026-12-15 built, not installed

iso100: GX_0003803 and GX_0003804, taken on it, read ISO 100 in their EXIF.

quarterstop: the user changed to third stops before it was installed; its
target, recovery entry, profile and assets are removed.

thirdstop: iso100 with the shutter wheel in third stops, equally spaced
(`firmware/usb-ptp/NOTES.md`, same date). Hashes: sector0 aad90800…, sector1
01de78ff…, prefix 23364048… (7,152 bytes). Pinned in `camera_install.py`,
`camera_recovery.py` and `profiles.json`; offline `--check` passes.
Not installed: the ST-LINK was not connected.

## 2026-12-15  thirdstop-2026-12-15 installed

Installed 23:02 with `--restart --non-interactive --confirm-idle`: both
sections read back exact, UART recovery still accepted, camera enumerates.
Backup of the image it replaced (iso100):
`~/global-x-camera-installs/20261215-230241-994333`.
No photo taken on it yet, so the third-stop values in a saved photo are not
confirmed.

## 2026-12-15  thirdstop confirmed on photos

GX_0003805 to GX_0003818, the first 14 photos on it, all saved and imported.
EXIF ExposureTime: 0.24 (three), 0.101596, 0.040318, 0.016, 0.010078,
0.005039, 0.002523, 0.000629, 0.000318, 0.000096, 0.00004 (two); every one is
a table setting (whole lines of it). All read ISO 100.

## 2026-12-15  standard-speeds-2026-12-15 built, not installed

thirdstop with the wheel on the standard shutter speeds and a new USB app
that names them 1/N in `ExposureTime` (`firmware/usb-ptp/NOTES.md`, same
date). Capture code is still grade5's. Pinned in `camera_install.py`,
`camera_recovery.py` and `profiles.json`; offline `--check` passes.
Not installed: the ST-LINK was not connected.

## 2026-12-15  standard-speeds-2026-12-15 installed

Installed 23:17 with `--restart --non-interactive --confirm-idle`: both
sections read back exact, UART recovery still accepted, camera enumerates on
the new USB app. Backup of the image it replaced (thirdstop):
`~/global-x-camera-installs/20261215-231753-506560`.

## 2026-12-15  standard-speeds confirmed on photos

GX_0003819 to GX_0003829, the first 11 photos on it, all saved and imported.
EXIF ExposureTime: 1/25600 (two), 1/16000, 1/2500, 1/500, 1/200, 1/60, 1/13,
1/4 (three); the comment's exact values are 40, 64, 398, 1998, 4999, 16669,
76919 and 240000 us. All read ISO 100.

## 2026-12-16  tone-2026-12-16 built, not installed

standard-speeds with the USB app exporting black-subtracted gamma 1/2.2 photos
and thumbnails (`firmware/usb-ptp/storage/NOTES.md`, same date). Package
`tmp/tone-package`. The selector differs from standard-speeds in 10 bytes and
keeps its length; the capture code is the same build. The USB app is 11 % larger, so its load
should take about 135 ms, from 121 ms, against the 400 ms limit. Offline
installer check passes.

## 2026-12-16  tone-2026-12-16 installed and confirmed on downloaded photos

First attempt (22:57) stopped at 5% with `DEV_USB_COMM_ERR`: the ST-LINK had
hung and the single `cube_call`, a read, failed; nothing was written. After the
user replugged the ST-LINK the lock was moved into that run's folder
(`~/global-x-camera-installs/20261216-225732-066809`) and the second attempt
(23:02) completed: both sections read back exact, UART recovery still accepted.
Backup of the image it replaced (standard-speeds):
`~/global-x-camera-installs/20261216-230211-515168`.

GX_0003811 to GX_0003814, downloaded again through the new USB app: every pixel
inverts to the sensor value in the copy exported by the previous firmware.
6.1 s per photo, as before.

## 2026-12-16  highlight-2026-12-16 built, not installed

tone with the new exposure blink limits (`firmware/capture-raw/NOTES.md`, same
date). Only the capture half changes: sector1 is tone's. First target since
grade5 with a new capture build. Pinned in `package.py`, `camera_install.py`,
`camera_recovery.py` and `profiles.json`; offline `--check` passes.

## 2026-12-16  highlight-2026-12-16 installed

Installed 23:20 with `--restart --non-interactive --confirm-idle`: both
sections read back exact, UART recovery still accepted. Backup of the image it
replaced (tone): `~/global-x-camera-installs/20261216-232025-964988`.
No photo taken on it yet, so the new blinks have not been seen on the camera.

## 2026-12-16  First 24 photos on highlight

GX_0003918 to GX_0003941 saved with no failed reads or zero-filled sectors and
were imported. Running the blink check on them gives no extra blinks for the
best exposed shot of each bracketed scene. Whether the LEDs showed the same
counts is not confirmed.
