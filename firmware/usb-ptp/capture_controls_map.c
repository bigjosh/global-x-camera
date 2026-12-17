#include "capture_controls.h"
/* Shutter settings: the 39 standard third-stop speeds of capture_controls.h (1/25600 ... 1/1000, 1/800, 1/640, 1/500 ... 1/5, 1/4 s), each with the
 * same share of the wheel's travel (user requests 2026-12-15; the S-curve of 2026-12-04 and its table are gone). The request is the longest
 * whole microsecond count that gives the setting's line count: floor(lines*1280e6/160.8e6) = lines*1600/201.
 * The 39 us floor (5 lines, UM2602 Table 38 for fast-boot silicon) is also enforced by the capture receiver (capture-raw/knob_capture.inc, error 0x7D) and by
 * the USB metadata check (storage/photo_store.c); all three must change together. The slowest setting is 240 ms and not 250:
 * 240 ms is 30150 lines in a 32150-line frame, and shots fail with code 2 once a frame needs more than ~32768 lines (inferred from 219 ms
 * saving and 263 ms failing; UM2602 states no such limit). The other three checks still accept up to 500 ms. */
uint32_t capture_controls_exposure(uint32_t position) {
 if(position>65535U)position=65535U;
 return shutter_lines(shutter_denominators[position*39U>>16])*1600U/201U;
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
 p->exposure_q16=65535U-normalize(p->exposure_raw,p->adc_low,p->exposure_high); /* no end pin since 2026-12-15: the end settings are 2.6% of the travel wide and the slow stop reads 0.5-0.9% (2026-11-25, 2026-11-30) */
 p->asa_q16=normalize(p->asa_raw,p->adc_low,p->asa_high);
 p->requested_us=capture_controls_exposure(p->exposure_q16);
 p->line_length=1280U; /* 500 ms plus conservative2000-line reserve fits16 bits. */
 uint32_t coarse=(uint32_t)(((uint64_t)p->requested_us*160800000U+
   (uint64_t)p->line_length*1000000U-1U)/((uint64_t)p->line_length*1000000U));
 p->frame_length=coarse+2000U;if(p->frame_length<4336U)p->frame_length=4336U;
 if(coarse<5U || p->frame_length>65535U)return -2;
 /* ASA locked at 100 while the ASA wheel's ground is disconnected (NOTES 2026-12-15): with it open the wiper reads full scale, which was ASA 800. asa_raw and asa_q16 are still recorded.
    To give the wheel back: uint32_t q=p->asa_q16*6U;unsigned sector=q<65535U?0:(q<196605U?1:(q<327675U?2:3));  (100/200/400/800 at 0-1/6, 1/6-1/2, 1/2-5/6, 5/6-1 of travel, NOTES 2026-11-28) */
 unsigned sector=0;
 static const uint8_t gains[4]={0,16,24,28};
 p->asa=100U<<sector;p->vt_hz=160800000U;
 p->manual[0]=2;p->manual[1]=gains[sector];p->manual[2]=(uint8_t)coarse;p->manual[3]=(uint8_t)(coarse>>8);
 for(unsigned i=4;i<12;i+=2){p->manual[i]=0;p->manual[i+1]=1;}
 return 0;
}
