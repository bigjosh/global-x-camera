# USB photo access

Bare-metal PTP over the Nucleo's **CN8 MCU USB connector**. Windows uses its
native Portable Devices camera driver; no custom driver, drive emulation or
SD filesystem is required. The SD still holds the existing fixed RAW slots.

**November 14 consolidated controls:** the default package now uses our
source-built capture controls, with measured polarity, the selected 1–500 ms
range, four ASA sectors, applied-setting checks and CKN1 photo metadata.
Claude's real-ST-HAL test model and portable package tooling are retained.
The old `knobs-2026-11-14` prerelease is superseded; it remains available only
for explicit historical reproduction. See the
[review and consolidation record](../../docs/review/2026-11-14-knob-firmware-reconciliation.md).
The consolidated firmware is built and checked offline, **not installed or
hardware-qualified**. The last recorded installation remains the earlier D8
fixed-settings package.

**Canonical controls:** the combined package
samples exposure on A1 (A0 LOW/A2 HIGH) and ASA on A5 (A4 HIGH/GND) only after
VBUS is confirmed absent. Both excitation outputs turn off immediately after
the bounded ADC batch. CCW increases exposure through the 39 standard third-stop speeds (1/25600 ... 1/1000, 1/800, 1/640, 1/500 ... 1/5 s, then 240 ms, named 1/4; each with the same share of the travel) from 39 µs to 240 ms
and selects provisional ASA 100/200/400/800, corresponding to analog gain
1/2/4/8x (locked at ASA 100 since 2026-12-15 while the wheel's ground is disconnected). ASA labels are not a calibrated ISO sensitivity. The measured electrical
polarities are opposite; the mapper inverts exposure and leaves ASA positive.

This implementation is prepared for the user's load-and-manual-test workflow;
the new combined controls path is **hardware untested** at this documentation
checkpoint. It retains D8 HOLD and the original UART recovery, with USB-selected
HOLD LOW and no knob sampling in USB or ambiguous-VBUS mode. The following D8
installation record predates controls integration.

**November 13 D8 firmware installed:** HOLD is now **Arduino D8 / CN14.1 / PD12**.
This supersedes the earlier D3 assignment at the user's request. The combined
image preserves early battery HOLD and the UART guard, keeps HOLD through
capture/save/error display, and floats it immediately before battery Standby.
USB-selected HOLD remains LOW. The capture build disables the former PD12
phase-marker output so it cannot toggle the latch. Both flash-sector readbacks match;
[the D8 record](evidence/2026-11-13-d8-hold/README.md) records the reload.
No new functional test campaign was run, as requested.

Once VBUS selects USB mode, HOLD is driven LOW before the USB application is
loaded and stays LOW through service, faults, shutdown refusal and an unexpected
WFI return. It floats at the final USB Standby boundary. This incorporates the
previously committed November 10 USB-off correction. A provisional HIGH still
exists before VBUS selection, and early UART recovery parks before that decision;
there is no claim that a USB-powered cold boot has no initial HOLD pulse.
The original [November 9 PA2 installation](../control-smoke/evidence/2026-11-09-a3-live/README.md)
and [candidate](evidence/2026-11-09-a3-hold/README.md) remain historical evidence.

## Using the installed prototype

1. Connect **CN8** to the computer before starting the target. Keep its existing
   external power connection through the Joulescope; with CN9 shunts removed,
   the USB cable is not the target's complete power supply.
2. Start or reset the target and allow the full-card catalogue scan to finish.
   In Windows File Explorer, open **This PC → Global X RAW Camera → RAW photo
   slots**. This is a camera, so it has no drive letter. The underlying native
   Windows WPD browse/download/thumbnail/delete APIs are hardware-tested.
3. Copy the photos you want. Delete only those you explicitly want to discard.
   To take another photo, disconnect CN8 and start a new target cycle.

The selector checks USB power at boot. Attaching a cable after capture has
already entered Standby does not by itself restart this prototype. A powered
USB charger also selects USB mode. Windows high-speed USB is tested; macOS,
Linux and full-speed USB remain unqualified. Final-build test downloads took
about 6.9 seconds for each 3.06 MB PNG, including fresh SD reading and encoding.

## User-visible behavior

- Browse a flat collection of `GX_0000175.png`-style names and thumbnails.
- Download a fresh RAM snapshot of a stored photo as **1120 × 1364, 16-bit
  grayscale PNG**. The black level (64) is subtracted and gamma 1/2.2
  applied (`storage/tone.h`), so viewers show it at the right brightness; every
  level above black stays distinct. The card keeps the sensor's own values.
- Delete individual photos explicitly from the host. Downloading does not
  delete anything. Bulk deletion and remote capture are not advertised.
- Unreadable sectors are zero-filled in an otherwise valid PNG. Its EXIF
  UserComment describes the read errors; subsequent listings use
  `_RECOVERED`. A host that already cached the old name may retain it, so the
  embedded warning is authoritative for that download.
- Valid new CKN1 capture metadata adds configured/applied exposure, analog gain
  and provisional ASA to the existing EXIF comment, and since 2026-12-15 the
  EXIF fields `ExposureTime` and `ISOSpeedRatings` (the ASA knob's label). `ExposureTime` is 1/N when the photo's line count is one of the wheel's 39 settings (`shutter_denominators` in `capture_controls.h`), otherwise microseconds over 1,000,000. Old
  or invalid metadata reports settings unavailable and carries neither field. Capture dates and orientation remain omitted.
  A valid completion marker is not a pixel
  checksum; these old RAW slots have no stored payload checksum.

PNG uses stored DEFLATE for now. Each exported file is 3,064,220 bytes; the
card retains its smaller packed RAW representation. Thumbnails are generated
from a fresh snapshot too. Neither conversion runs during battery capture.

<a id="exposure-and-gain-knobs"></a>

## Exposure and gain knobs

Only a confirmed battery capture samples the controls, after VBUS detection
and before sensor START. USB-present or uncertain-VBUS boots do not sample.

| Knob | Wiring | Selected behavior |
|---|---|---|
| Exposure | A0/PF5 LOW, A1 wiper → buffered PA9/ADC1 input 10, A2/PF6 HIGH | The 39 standard third-stop speeds, each 1/39 of the wiper travel: 1/25600 ... 1/1000, 1/800, 1/640, 1/500 ... 1/5 s and 240 ms (named 1/4); longer counterclockwise |
| ASA | A4/PC12 HIGH, A5 wiper → buffered PG15/ADC1 input 7, low end GND | Locked at ASA 100 (gain 1×) since 2026-12-15 while the wheel's ground is disconnected. Otherwise four sectors: provisional ASA 100/200/400/800 → analog gain 1×/2×/4×/8×; higher counterclockwise |

The ADC reads the low and high references as well as both wipers. Exposure
uses inverted normalized voltage; ASA uses positive normalized voltage.
The supplies return LOW immediately after the sample batch, including failures.
Digital gain remains 1×. A failed ADC/configuration or applied-value check uses
the existing camera error indication and shutdown instead of silently taking
a photo with fixed settings. D8 HOLD and early UART recovery are preserved.

The 128-byte CKN1 record fits the existing first-sector metadata reservation.
The immutable saved snapshot says whether settings were configured or already
verified against the sensor; USB export preserves that distinction. Older
photos remain readable with settings reported as unavailable. The metadata CRC
does not checksum the pixel payload, and ASA labels are not calibrated ISO.

Tests use both targeted failure-injection fakes and ST's actual ADC/ADCEx driver
against the register model. They verify disabling ADC before channel selection,
cleanup and mappings. Analog settling, complete-cycle timing, long exposures,
high gain, image quality and the 50 ms startup target still need hardware checks.

## Architecture and build

`main.c` owns the SD transport; USB callbacks only publish protocol work.
`ptp.c` serializes requests, cancellation and events. The [storage adapter](storage/README.md)
owns on-card interpretation; the [transport](transport/README.md) wraps ST's
USB Device core and N6 PCD. The [Windows harness](host/README.md) exercises the
same native driver used by Explorer.

```powershell
python firmware/capture-raw/build.py --out tmp/my-controls-capture --flash --standby --sensor-single-frame --error-blinks --ethernet-powerdown --magic-format --line-stream --async-stop --transport idma --sd-bus-width 4 --sd-clock-hz 25000000 --sd-gpio-speed 3 --sd-clock-negedge --sd-clock-negedge-init --sd-review-profile --sd-startup-opt --gpio-hold --knob-controls
python firmware/usb-ptp/build.py --out tmp/my-usb-build
python firmware/usb-ptp/package.py --usb tmp/my-usb-build --capture tmp/my-controls-capture/staged --out tmp/my-usb-package
```

### Building off Windows

`capture-raw/build.py` and `usb-ptp/build.py` also run on macOS and Linux and
reproduce the 2026-11-13 receiver and USB binaries byte for byte. Set
`GLOBAL_X_TOOLCHAIN` to a folder holding ST's 12.3.rel1 tools under the
`arm-none-eabi-*.exe` names the scripts call (links to the native tools are
enough), and clone ST's `x-cube-n6-camera-capture` at commit
`e9441cdbb5072a6d3bcef1a5ca4e4d80f850283a` into `tmp/bringup/`.

The exposure range is enforced in three places that must agree: the table in
`capture_controls_map.c`, `knob_record_valid()` in `capture-raw/knob_capture.inc`
and the metadata check in `storage/photo_store.c`. The floor is 39 µs, 5 sensor
lines (UM2602 Table 38, fast-boot silicon).

### Historical upstream reproduction only

`package.py` uses the ST compiler recorded in `capture-timing/build_raw10.py`
when it is present, otherwise `arm-none-eabi-gcc` on `PATH`; set
`GLOBAL_X_TOOLCHAIN` to a tools directory to choose another. `--hal` and
`--cmsis` point it at ST driver sources other than the SDK copy under `tmp/`.
The historical knob package was built on Linux from committed inputs plus
ST HAL v1.3.0. Reproducing it requires `--legacy-knobs`; it is not the selected
controls implementation and retains the issues documented in the review:

```sh
python3 firmware/usb-ptp/package.py --legacy-knobs \
  --usb firmware/usb-ptp/evidence/2026-11-13-d8-hold/usb \
  --capture firmware/usb-ptp/evidence/2026-11-13-d8-hold/capture-input \
  --hal <stm32n6xx-hal-driver v1.3.0> \
  --cmsis firmware/capture-sd/evidence/2026-10-20-hardware/dependencies/st/STM32Cube_FW_N6/Drivers/CMSIS \
  --out <new folder>
```

The historical `knob.c`, `knob_tables.py` and `exposure_gate.py` remain for
reproduction. They are not linked or applied by the default build. Frozen
release artifacts and recovery identities have not been rewritten.

### Canonical controls package

The package command defaults to the reviewed controls-enabled capture profile;
`--capture-controls` remains an optional compatible alias. It rejects the older
fixed-settings D8 reference unless `--legacy-knobs` is explicitly selected. The
canonical USB input must include matching CKN1 metadata export; an older USB
payload is rejected. The selector is 7,716 bytes within the existing 8 KiB NOR
reservation; USB remains at NOR offset `0x12000`.

The sampling and sensor configuration record is 128 bytes at `0x343F9400`.
A fixed helper at `0x34200100` replaces only the reviewed frame-length call;
the manual-settings pointer changes to the record's 12-byte payload. All other
prefix bytes, including early UART recovery and D8 assertion, are preserved.
No runtime code patching occurs. ADC/security/rail or cleanup faults become
camera initialization errors through the existing red-code/shutdown path.

The sensor uses constant line length 1280 at 160.8 MHz, a rounded-up exposure
line count, and frame length `max(4336, coarse + 2000)`. The nominal 500 ms
endpoint is 62,813 lines (500,003.98 microseconds), within the 16-bit frame
limit. The helper reads the actual coarse margin, explicitly permits and verifies
analog gain code 28 (8x), and retains unity digital gain. A conservative 10 ms
pot-settling delay is included; the earlier cold-start budget is not requalified.

The canonical package requires the reviewed controls capture build with matching
HOLD policy and preserves its capture payload and original early UART guard.
The standalone capture build uses `--gpio-hold`; see the [capture build](../capture-raw/README.md).
The package builder requires an explicit capture directory and admits only
independently reviewed exact prefix/sector hashes, not a self-consistent manifest.
The legacy October 28 input is retained for explicit historical inspection;
it does not implement the D8 capture latch. A small branch after SRAM preparation
loads a checked selector from a separate NOR region. It samples **CN8 VBUS
through R80/R81 → PA11/ADC2 channel 12**. Present USB power selects the PTP
app; absent power resumes capture. A powered charger also selects USB mode.
An ambiguous voltage or failed loader check parks for debugger diagnosis.

Initial boot code remains small. The USB app is loaded only in USB mode.
Packages bind the original capture sector, USB image, selector and recovery
metadata to exact hashes. They are not automatically approved for live
maintenance merely because they build; `recovery.py` pins independently
reviewed packages and reuses the original live UART/context verifier.

`bench.py` runs explicit RAM trials and cooperative stop. `nor.py` is an
expert-only flash tool: first establish a fresh idle recovery context, preserve
both 64 KiB regions and the following 4 KiB, program the secondary region
before publishing the boot branch, and independently reread all regions.
No OTP settings or standard external-loader initialization are changed.

## Boundaries

- Prototype VID/PID `0483:572A` and serial are development identities, not a
  production USB allocation.
- Power-loss-atomic SD deletion remains unqualified. Deletion touches only the
  requested slot, clears the tail first, then releases the header after sync.
  An interrupted explicit deletion can damage that requested photo.
- Catalogue scanning reads every slot header, including beyond deleted holes.
  USB appearance therefore waits for this scan. Unknown occupied slots are
  hidden and are not erased automatically.
- USB mode does not take a photo or sample the exposure controls. Normal
  capture, DMA-sleep and physical HOLD-latch qualification remain separate.
- USB disconnect handling waits until protocol/storage work is quiescent,
  samples absent VBUS twice, deinitializes SD/USB, and attempts guarded
  Standby with PD12 floated at the final boundary. Shutdown proof schema 5
  identifies USB PD12 OFF; frozen schemas 1/2/3/4 describe PD7 HIGH, PA2 HIGH,
  PA2 OFF and PE9 OFF respectively. No refusal or WFI-return path asserts the battery latch.
  Physical cable-removal/shutdown remains unqualified for this candidate.
- A failed header read during initial catalogue scanning currently prevents
  USB service from starting. Unknown/torn header markers stay occupied and
  hidden. Best-effort recovery applies to recognized objects during download;
  warnings are remembered only for the current catalogue session. No
  persistent SD slot-retirement policy has been implemented.
- CN9 shunts must remain removed in this bench setup. CN8 can still cause
  partial backfeed; a Joulescope OFF command is not proof of a cold reset.

The previously installed November 8 release was **package08 / ram08**, USB executable
SHA256 `74c91b77062e899944941006e075ab76039055f5175bee5f497b8d1a242e3679`.
Both NOR regions were independently reread; the following 4 KiB was preserved.
See the [durable qualification record](evidence/2026-11-08-native-ptp/README.md)
for exact identities, test evidence and remaining limits. Full working traces
and local photos remain in `tmp/bringup/usb-ptp-20261108/`.
