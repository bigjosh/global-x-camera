"""Host check of the post-save exposure verdict on synthetic packed RAW10 frames."""
from pathlib import Path
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent

DRIVER = r'''
#include <stdio.h>
#include <string.h>
#include "exposure_check.h"
static uint8_t f[EXPOSURE_ROW_BYTES*EXPOSURE_HEIGHT];
static void run(uint8_t base, uint8_t hot, uint32_t hot_rows) {
    memset(f, base, sizeof f);
    for (uint32_t y = 0; y < hot_rows; y++)
        for (uint32_t x = 0; x < EXPOSURE_ROW_BYTES; x += 5) memset(f + y*EXPOSURE_ROW_BYTES + x, hot, 4);
    uint32_t bright, dark;
    exposure_check(f, &bright, &dark);
    printf("%u/%u ", bright, dark);
}
int main(void) {
    /* LSB byte (every 5th) is 0xFF in the bright frames; it must be ignored. */
    /* Every 4th row is sampled, so hot_rows/4 of 341 sampled rows are hot. */
    int cases[][3] = {
        {128, 128, 0},   /* mid grey: ok */
        {21, 21, 0},     /* just above the black threshold: ok */
        {16, 16, 0},     /* all black (sensor black level): 0/6 */
        {16, 255, 20},   /* 1.5% blown, rest black: 0/6 */
        {16, 255, 30},   /* 2.3% blown, rest black: 1/6 */
        {16, 255, 200},  /* 14.7% blown, 85% black: 4/6 */
        {100, 255, 80},  /* 5.9% blown sky, well-exposed rest: 2/0 */
        {255, 255, 0},   /* all blown: 6/0 */
        {100, 16, 40},   /* 2.9% black: 0/1 */
        {100, 16, 80},   /* 5.9% black: 0/2 */
        {100, 16, 200},  /* 14.7% black: 0/4 */
        {100, 16, 276},  /* 20.2% black: 0/6 */
    };
    for (unsigned i = 0; i < sizeof cases / sizeof cases[0]; i++)
        run(cases[i][0], cases[i][1], cases[i][2]);
}
'''


class ExposureCheckTests(unittest.TestCase):
    def test_verdicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, exe = Path(tmp, 't.c'), Path(tmp, 't')
            src.write_text(DRIVER)
            subprocess.run(['cc', '-O2', '-I', str(HERE), str(src), '-o', str(exe)], check=True)
            out = subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout
        self.assertEqual(out.split(), ['0/0', '0/0', '0/6', '0/6', '1/6', '4/6', '2/0', '6/0',
                                       '0/1', '0/2', '0/4', '0/6'])


if __name__ == '__main__':
    unittest.main()
