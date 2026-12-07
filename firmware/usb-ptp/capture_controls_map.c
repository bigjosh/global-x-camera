#include "capture_controls.h"
/* 64 log-spaced intervals, linear interpolation; <1.6% curve error including integer rounding (worst at the short end, where entries are small integers;
 * the sensor then rounds up to whole 7.96 us lines, so the shortest settings are 5, 6, 7... lines).
 * The 39 us floor (5 lines, UM2602 Table 38 for fast-boot silicon) is also enforced by the capture receiver (capture-raw/knob_capture.inc, error 0x7D) and by
 * the USB metadata check (storage/photo_store.c); all three must change together.
 * The label itself is logarithmic in seconds, including its conventional marks. */
static const uint32_t exposure_lut[65]={
/* round(39*(240000/39)^(i/64)): 39 us to 240 ms. 240 ms is 30150 lines in a 32150-line frame; shots fail with
 * code 2 once a frame needs more than ~32768 lines (inferred from 219 ms saving and 263 ms failing; UM2602 states
 * no such limit). The other three checks still accept up to 500 ms. */
39,45,51,59,67,77,88,101,116,133,152,175,200,229,263,301,345,396,454,520,596,683,783,897,1028,1178,1350,1547,1773,2032,2329,2670,3059,3506,4018,4605,5278,6049,6932,7945,9105,10435,11959,13706,15707,18001,20631,23644,27097,31055,35591,40789,46746,53574,61398,70366,80643,92422,105920,121390,139120,159439,182726,209414,240000};
uint32_t capture_controls_exposure(uint32_t position) {
 if(position>=65535U)return 240000U;
 uint32_t scaled=position*64U,index=scaled/65535U,fraction=scaled%65535U;
 return exposure_lut[index]+(uint32_t)(((uint64_t)(exposure_lut[index+1]-exposure_lut[index])*fraction+32767U)/65535U);
}
static uint32_t normalize(uint32_t raw,uint32_t low,uint32_t high) {
 if(raw<=low)return 0;
 if(raw>=high)return 65535U;
 return ((raw-low)*65535U+(high-low)/2U)/(high-low);
}
int capture_controls_map(capture_controls_t *p) {
 if(p->adc_low>128U || p->exposure_high>4095U || p->asa_high>4095U ||
    p->exposure_high<p->adc_low+3000U || p->asa_high<p->adc_low+3000U ||
    p->exposure_raw>4095U || p->asa_raw>4095U)return -1;
 const uint32_t end=(p->exposure_high-p->adc_low)/50U; /* last 2% at each stop pins the end value: the slow stop reads 0.5-0.9% (2026-11-25, 2026-11-30) */
 p->exposure_q16=65535U-normalize(p->exposure_raw,p->adc_low+end,p->exposure_high-end);
 p->asa_q16=normalize(p->asa_raw,p->adc_low,p->asa_high);
 p->requested_us=capture_controls_exposure(p->exposure_q16);
 p->line_length=1280U; /* 500 ms plus conservative2000-line reserve fits16 bits. */
 uint32_t coarse=(uint32_t)(((uint64_t)p->requested_us*160800000U+
   (uint64_t)p->line_length*1000000U-1U)/((uint64_t)p->line_length*1000000U));
 p->frame_length=coarse+2000U;if(p->frame_length<4336U)p->frame_length=4336U;
 if(coarse<5U || p->frame_length>65535U)return -2;
 uint32_t q=p->asa_q16*6U;unsigned sector=q<65535U?0:(q<196605U?1:(q<327675U?2:3)); /* ASA 100/200/400/800 at 0-1/6, 1/6-1/2, 1/2-5/6, 5/6-1 of travel; re-enabled after the knob swept live (NOTES 2026-11-28) */
 static const uint8_t gains[4]={0,16,24,28};
 p->asa=100U<<sector;p->vt_hz=160800000U;
 p->manual[0]=2;p->manual[1]=gains[sector];p->manual[2]=(uint8_t)coarse;p->manual[3]=(uint8_t)(coarse>>8);
 for(unsigned i=4;i<12;i+=2){p->manual[i]=0;p->manual[i+1]=1;}
 return 0;
}
