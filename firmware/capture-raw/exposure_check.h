#ifndef RAW_EXPOSURE_CHECK_H
#define RAW_EXPOSURE_CHECK_H

#include <stdint.h>

/* Post-save exposure verdict from the packed RAW10 frame still in RAM.
 * MIPI RAW10 packing: per 4 pixels, 4 bytes of value>>2 then 1 byte of LSBs.
 * Only the MSB bytes of every EXPOSURE_ROW_STEP-th row are read (~380k reads).
 * Blown-out and black shares are graded the same way and independently, so a
 * frame can be both: *bright 0..6, *dark 0..6 (more = more of the frame).
 * ponytail: fixed thresholds on 8-bit MSBs; tune these on real shots. */
#define EXPOSURE_WIDTH 1120U
#define EXPOSURE_HEIGHT 1364U
#define EXPOSURE_ROW_BYTES (EXPOSURE_WIDTH * 5U / 4U)
#define EXPOSURE_ROW_STEP 4U
#define EXPOSURE_CLIP_MSB 250U        /* >= ~1000/1023 counts as blown out */
#define EXPOSURE_BLACK_MSB 20U        /* <= counts as black: measured black level is 15-16 MSB
                                         (2026-11-29 photos), so this is ~4 MSB above it */
/* Share (per mille): over 2% gives 1 blink, +1 per 3.6% more, 6 past 20%. */
#define EXPOSURE_FIRST 20U
#define EXPOSURE_STEP 36U
#define EXPOSURE_MAX_BLINKS 6U

static inline uint32_t exposure_grade(uint32_t count, uint32_t total)
{
    uint32_t blinks = 0U;
    for (uint32_t i = 0U; i < EXPOSURE_MAX_BLINKS; i++)
        if (count * 1000U > total * (EXPOSURE_FIRST + EXPOSURE_STEP * i)) blinks = i + 1U;
    return blinks;
}

/* Volatile reads keep the compiler from vectorizing (no MVE/FPU use). */
static inline void exposure_check(const volatile uint8_t *image, uint32_t *bright, uint32_t *dark)
{
    uint32_t total = 0U, clipped = 0U, black = 0U;
    for (uint32_t y = 0U; y < EXPOSURE_HEIGHT; y += EXPOSURE_ROW_STEP) {
        const volatile uint8_t *row = image + y * EXPOSURE_ROW_BYTES;
        for (uint32_t x = 0U; x < EXPOSURE_ROW_BYTES; x += 5U) {
            for (uint32_t i = 0U; i < 4U; i++) {
                uint32_t v = row[x + i];
                clipped += v >= EXPOSURE_CLIP_MSB;
                black += v <= EXPOSURE_BLACK_MSB;
            }
            total += 4U;
        }
    }
    *bright = exposure_grade(clipped, total);
    *dark = exposure_grade(black, total);
}

#endif
