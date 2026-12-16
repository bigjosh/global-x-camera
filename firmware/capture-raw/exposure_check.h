#ifndef RAW_EXPOSURE_CHECK_H
#define RAW_EXPOSURE_CHECK_H

#include <stdint.h>

/* Post-save exposure verdict from the packed RAW10 frame still in RAM.
 * MIPI RAW10 packing: per 4 pixels, 4 bytes of value>>2 then 1 byte of LSBs.
 * Only the MSB byte of every 9th pixel of every 7th row is read (~24k reads,
 * under 1 ms): the check now runs inside SD waits, so it must be short. Both
 * steps are odd so the samples cover every row and column parity (2026-12-04;
 * before, every pixel of every 4th row, ~380k reads).
 * Blown-out and black shares are graded independently, so a
 * frame can be both: *bright 0..9, *dark 0..9 (more = more of the frame).
 * ponytail: fixed thresholds on 8-bit MSBs; tune these on real shots. */
#define EXPOSURE_WIDTH 1120U
#define EXPOSURE_HEIGHT 1364U
#define EXPOSURE_ROW_BYTES (EXPOSURE_WIDTH * 5U / 4U)
#define EXPOSURE_ROW_STEP 7U
#define EXPOSURE_PIXEL_STEP 9U
#define EXPOSURE_CLIP_MSB 250U        /* >= ~1000/1023 counts as blown out */
#define EXPOSURE_BLACK_MSB 17U        /* <= counts as black: RAW10 71 or less, at most 7 counts above
                                         the black level of 64, too little to brighten (2026-12-16; was 20) */
/* Share (per mille) needed for each grade. Blown-out areas cannot be recovered, dark ones
 * mostly can, so bright starts at 2% of the frame and dark at 5%; both reach 9 at 80%. */
#define EXPOSURE_MAX_BLINKS 9U
static const uint16_t exposure_bright_steps[EXPOSURE_MAX_BLINKS] = {20U, 32U, 50U, 80U, 130U, 200U, 320U, 500U, 800U};
static const uint16_t exposure_dark_steps[EXPOSURE_MAX_BLINKS] = {50U, 70U, 100U, 140U, 200U, 280U, 400U, 570U, 800U};

static inline uint32_t exposure_grade(uint32_t count, uint32_t total, const uint16_t *steps)
{
    uint32_t blinks = 0U;
    while (blinks < EXPOSURE_MAX_BLINKS && count * 1000U > total * steps[blinks]) blinks++;
    return blinks;
}

/* Volatile reads keep the compiler from vectorizing (no MVE/FPU use). */
static inline void exposure_check(const volatile uint8_t *image, uint32_t *bright, uint32_t *dark)
{
    uint32_t total = 0U, clipped = 0U, black = 0U;
    for (uint32_t y = 0U; y < EXPOSURE_HEIGHT; y += EXPOSURE_ROW_STEP) {
        const volatile uint8_t *row = image + y * EXPOSURE_ROW_BYTES;
        for (uint32_t p = 0U; p < EXPOSURE_WIDTH; p += EXPOSURE_PIXEL_STEP) {
            uint32_t v = row[(p >> 2) * 5U + (p & 3U)];
            clipped += v >= EXPOSURE_CLIP_MSB;
            black += v <= EXPOSURE_BLACK_MSB;
            total++;
        }
    }
    *bright = exposure_grade(clipped, total, exposure_bright_steps);
    *dark = exposure_grade(black, total, exposure_dark_steps);
}

#endif
