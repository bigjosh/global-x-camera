# PTP storage decisions

## 2026-11-08  Generate deterministic PNG directly from a fresh packed RAW snapshot

**Why:** USB must browse existing RAW slots and retrieve all readable image data
without adding battery-powered capture work. Keeping one 1,909,760-byte slot in
RAM and emitting grayscale16 rows preserves `sample << 6` while fitting beside
USB firmware. Stored DEFLATE and a fixed-size EXIF UserComment give an exact
3,064,188-byte object length before reading pixels. Failed transfers are not
trusted; unreadable sectors are zero-filled and described, with no invented
dates or pixel-integrity claim. The existing RAW format has no payload checksum.

**Rejected:** holding packed and full unpacked images simultaneously; assuming
compressed length from a previous read; claiming completion markers detect
silent corruption; caching successful image reads indefinitely; hiding errors
by sending stale failed-DMA contents; inventing an opaque metadata schema.
Compression remains a later USB performance choice. Freshly regenerated
partial-object downloads need a stable snapshot across their component reads.

**Evidence:** `photo_store_load`, `photo_store_png` and `test_photo_store.py`;
independent full-pixel/CRC/zlib/TIFF tests for GXR2 and GXRS; native Windows WIC
decoded the actual C-generated PNG as grayscale16 with zero low six bits.
The source format and sample mapping remain owned by
[RAW slots](../../raw-slots/NOTES.md) and [PNG encoder](../../png-encoder/NOTES.md).

## 2026-11-08  Clear an explicitly deleted slot tail first and release its header last

**Why:** fixed 3,730-sector slots need reusable holes without overwriting other
photos. The existing allocator only checks the first four bytes for the
SCR-reported erased pattern. Logical writes confined to the requested slot,
tail first and header last after a readiness barrier, remove the old completion
marker before making the slot reusable. A complete first-sector scan continues
past holes, and slot index plus one provides stable handles during USB mode.

**Rejected:** merely clearing the header and leaving an old completion marker;
issuing an unqualified arbitrary-range CMD38 that might include adjacent erase
groups; stopping enumeration at the first free slot; automatically erasing
unknown occupied objects. A new journal and power-loss-atomic SD deletion are
deferred under the user's accepted unqualified prototype power-loss policy.

**Evidence:** `photo_store_delete`, `photo_store_scan` and injected failure/
cancellation tests prove logical write boundaries, header-last ordering, fresh
readiness barriers, unaffected neighbors and reuse for both SCR erase patterns.
This is an offline implementation; it does not establish SD controller
power-loss behavior or physical erase granularity.

## 2026-11-08  Treat a late delete error as an uncertain catalogue state

**Why:** the final header write can succeed before its readiness check or
readback fails. The storage API correctly returns an error, but that return
value does not prove the object still occupies its slot. Conversely, cancelling
after tail clearing leaves an occupied header and an already damaged/partial
photo. A successful cancellation response cannot restore the requested data.
Any protocol reconciliation must first establish safe card readiness/recovery,
then use a fresh header read; an error or unknown marker is not proof of FREE.

**Rejected:** automatically retrying deletion, resetting an uncertain active
write, removing the catalogue handle solely from an error code, or claiming a
retained handle guarantees preserved pixels. A journal/atomic delete remains
outside the prototype's accepted power-loss qualification scope.

**Evidence:** three explicit offline cases in `test_photo_store.py` reproduce
final-sync failure, final-readback failure and cancellation after tail clearing.
Neighbors remain unchanged in the mock; a subsequent successful header read
distinguishes the absent object from the occupied partial one. These tests do
not claim corresponding physical-card failure behavior was observed.

## 2026-11-13  Export validated capture settings without changing PNG geometry or inventing ISO

**Why:** the new capture path snapshots a CRC-protected CKN1 settings record into
existing first-sector padding. Its snapshot can precede applied-register checks,
so exports must distinguish configured from applied-verified settings. The
existing fixed EXIF UserComment now includes actual line-quantized exposure,
analog gain and provisional ASA only after schema, CRC, flags, timing arithmetic,
gain and digital-unity checks. Unknown/invalid legacy metadata reports settings
unavailable. Fixed EXIF and PNG sizes remain unchanged, including damaged-image
warnings and the absent pixel-checksum limitation.

**Rejected:** labeling configured settings as verified applied values, inferring
calibrated ISO from provisional ASA labels, synthesizing dates/orientation,
discarding legacy photos, rewriting the saved header after its first publication,
or allowing settings text to truncate corruption warnings.

**Evidence:** `photo_store.c` and 19 passing native storage tests, including valid
configured/applied records, CRC/semantic corruption, legacy data, and maximum-size
warning/comment bounds. Live USB export of the new settings remains unqualified
in the user's requested load-and-manual-test workflow.

## 2026-12-15  Shutter speed and ISO as EXIF fields; the PNG grows 32 bytes

**Why:** the user: "update protoype firmware to write to the filename or better yet to the metadata, the iso and shutter speed info." Both were already in the UserComment text, which hosts show only as a comment. With a valid CKN1 record the Exif IFD now carries `ExposureTime` (0x829A, the comment's `exposure_us` over 1,000,000) and `ISOSpeedRatings` (0x8827, the record's `asa`), ahead of UserComment. macOS's image library reads them from the `eXIf` chunk (checked on a PNG from the storage tests' harness: ExposureTime 0.500004, ISO 800).

**Supersedes** the 2026-11-13 rejection of "inferring calibrated ISO from provisional ASA labels", by the user's request. The field holds the ASA knob's label (100, 200, 400, 800 for analog gain 1x to 8x); it is still not a calibrated sensitivity.

**Constraint:** two IFD entries and one rational are 32 bytes, and the comment's worst case already fills its 504. `PHOTO_STORE_EXIF_BYTES` is 588 (was 556) and every PNG 3,064,220 bytes (was 3,064,188). A photo without valid settings keeps the one-entry IFD and has 32 zero bytes after the comment, so the size is the same for every photo. Photos already on a card get the fields too: the PNG is made at export.

**Rejected:** the filename (the user preferred metadata; a name the host has cached does not change); shortening the warning text to keep 3,064,188 bytes; writing the two fields as zeros when settings are unavailable.

**Evidence:** `photo_store.c` `exif()`, 19 passing native storage tests (both layouts, tag order, padding), `test_ptp.py` and `test_boot_storage.py` passing; `test_boot_package.py` has the one error it had before (2026-11-30 entry in `../NOTES.md`). The USB app built from the unchanged sources reproduces the installed one (`8fea513b…`); with the change it is 35,630 bytes (was 35,482), `d433cfd0…`. Not yet exported from a camera.

## 2026-12-16  Exported photos have black subtracted and gamma 1/2.2

**Why:** the user asked why photos push up a lot but not down, then: "yes, build the black level and brightness curve fix". The PNG held linear samples with black at 64 and no transfer tag, and macOS reads an untagged gray PNG as Generic Gray Gamma 2.2 (checked with ImageIO), so mid-grays showed about two stops too dark and shots exposed to look right had their highlights clipped. Black at 64 also turned to haze when a photo was pushed. `tone.h` now maps samples for both the PNG and the thumbnail.
**Supersedes** `sample << 6` with `sBIT=10` (D-40, D-49) for USB exports only. The card format, capture code and `raw-slots` host tools are unchanged; photos already on a card export with the curve too.
**Black is 64** at every gain and exposure: UM2602 Rev 8, section 14.5 (automatic dark calibration to `DARKCAL_PEDESTAL`, 64 in RAW10) and register 0x0415 default 0x40; nothing in this firmware writes it, and dark photos read 64.0.
**Cost:** samples of 60 to 63 (noise below black) become 0. The other 960 levels stay distinct and invert exactly, so no highlight or shadow detail is lost. `sBIT` is 16 because the curve uses the low bits; 10 would invite a reader to drop them, which merges highlight levels.
**Rejected:** a `gAMA 1.0` chunk over linear samples (leaves black at 64, and relies on every viewer honouring it); the sRGB curve (macOS reads the file as plain 2.2); a brighter or per-photo curve (not asked for, and it would hide what the exposure was). Nothing recovers a clipped highlight.
**Measured on GX_0003787 to GX_0003829:** noise floor 0.66 counts, shot noise variance 0.052 per count, 959 counts of range: about 10.5 stops at ISO 100. A mid-gray stays at signal-to-noise 17 after a 3-stop push and 11 after 4.
**Evidence:** 20 storage tests (table equals its formula, every pixel in both layouts), `test_ptp.py`, `test_thumbnail.py` (now runs on macOS). Five real photos rebuilt as slots and exported by this code: every sensor level recovered. USB app 39,666 bytes (was 35,782; the table is in it twice, once per file that uses it), PNG size unchanged. Not yet exported from a camera.
