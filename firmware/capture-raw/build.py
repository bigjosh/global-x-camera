"""Build packed RAW sector capture; offline only, no debugger/instrument calls."""
import argparse
import copy
import hashlib
import importlib.util
import json
from pathlib import Path, PureWindowsPath
import re
import shutil
import struct
import subprocess
import sys
import zlib
from producer_transform import transform as transform_producer
from phase_protocol import PHASE_PROTOCOL
from magic_transform import transform as transform_magic, sensor_exposure
from cycle_trace_transform import transform as transform_cycle_trace
import sensor_autostop_transform
import single_frame_prefix
import error_build
import gpio_hold_prefix
import gpio_hold_transform
import knob_transform

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'firmware/capture-timing'))
from build_raw10 import compile_sources,replace,make_image,inspect_image,write_manifest,TC
from late_build import compile_with_late
sys.path.insert(0,str(ROOT/'firmware/capture-sd'))
_spec=importlib.util.spec_from_file_location('capture_sd_builder',ROOT/'firmware/capture-sd/build.py')
_sd_builder=importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_sd_builder)
check_recovery_identity=_sd_builder.check_recovery_identity
BASE=ROOT/'firmware/capture-sd/evidence/2026-10-24-normal-profile/build/v66c-normal-standby'
BASE_RECEIVER='20c5ddaef2e1bf6b78d272e3ee23f891ead2d41f88e922538962e218987f4e99'

def sha(data): return hashlib.sha256(data).hexdigest()

WIN_ROOT='-ID:\\Github\\global-x-camera\\'
def local_flag(flag):
    """Frozen manifests record the original build host's absolute include paths; point them at this checkout."""
    if not flag.startswith(WIN_ROOT): return flag
    return '-I'+str(ROOT.joinpath(*PureWindowsPath(flag[len(WIN_ROOT):]).parts))

def relocate_prefix_crc(folder,prefix,compiled_crc,actual_crc,single_frame=False,gpio_hold=False):
    """Patch only two reviewed literal words, preserving compiler instruction layout.

    Arbitrary CRC constants can change GCC instruction selection and literal
    pool placement, including code before the conservative recovery boundary.
    Compile with v66c's pinned constant, then relocate its exact two data words.
    The generated ELF, raw image and disassembly remain mutually consistent.
    """
    offsets=single_frame_prefix.CRC_OFFSETS if single_frame else (0xC9C,0x1354)
    if gpio_hold: gpio_hold_prefix.check(folder,prefix)
    elif single_frame: single_frame_prefix.check(folder,prefix)
    old=struct.pack('<I',compiled_crc); new=struct.pack('<I',actual_crc)
    if compiled_crc!=0x3E97C7F7 or not 5140<=len(prefix)<=0x1C00:
        raise ValueError('Unreviewed prefix CRC relocation geometry')
    if [i for i in range(len(prefix)) if prefix.startswith(old,i)]!=list(offsets):
        raise ValueError('Pinned CRC must occur only at its two reviewed literals')
    listing=(folder/'stage1.lst').read_text()
    elf_path=folder/'stage1.elf'; elf=bytearray(elf_path.read_bytes())
    if elf[:6]!=b'\x7fELF\x01\x01': raise ValueError('Expected little-endian ELF32')
    shoff=struct.unpack_from('<I',elf,32)[0]
    entsize,count=struct.unpack_from('<HH',elf,46)
    if entsize!=40 or shoff+entsize*count>len(elf): raise ValueError('Invalid ELF section table')
    result=bytearray(prefix)
    for offset in offsets:
        address=0x34180400+offset
        if not re.search(rf'^{address:x}:.*\s\.word\s+0x{compiled_crc:08x}\b',listing,re.M):
            raise ValueError('CRC relocation is not a disassembled data literal')
        matches=[]
        for i in range(count):
            section=struct.unpack_from('<10I',elf,shoff+i*entsize)
            _,kind,flags,base,at,length,*_=section
            if kind!=8 and flags&2 and base<=address and address+4<=base+length:
                matches.append(at+address-base)
        if len(matches)!=1 or elf[matches[0]:matches[0]+4]!=old:
            raise ValueError('CRC literal is not uniquely mapped in ELF')
        elf[matches[0]:matches[0]+4]=new
        result[offset:offset+4]=new
    (folder/'stage1-unrelocated.bin').write_bytes(prefix)
    (folder/'stage1-unrelocated.elf').write_bytes(elf_path.read_bytes())
    (folder/'stage1-unrelocated.lst').write_text(listing)
    elf_path.write_bytes(elf)
    subprocess.run([str(TC/'arm-none-eabi-objcopy.exe'),'-O','binary',str(elf_path),
                    str(folder/'stage1.bin')],check=True)
    if (folder/'stage1.bin').read_bytes()!=result:
        raise ValueError('Relocated ELF and raw prefix differ')
    listing=subprocess.check_output([str(TC/'arm-none-eabi-objdump.exe'),'-d',str(elf_path)],text=True)
    (folder/'stage1.lst').write_text(listing)
    return bytes(result),dict(schema=1,compiled_crc32=compiled_crc,actual_crc32=actual_crc,
        literal_offsets=list(offsets),unrelocated_sha256=sha(prefix),relocated_sha256=sha(result),
        instructions_unchanged=True)

def frozen_manifest(folder):
    """Use the archived bytes, not the old absolute/tmp provenance paths."""
    m=json.loads((folder/'manifest.json').read_text())
    names=set()
    for path,digest in m['sources'].items():
        name=PureWindowsPath(path).name  # manifest keys are Windows paths; this splits both separators on any host
        if name in names: raise ValueError('Ambiguous archived source basename '+name)
        names.add(name)
        if sha((folder/name).read_bytes())!=digest:
            raise ValueError('Archived source hash differs: '+str(folder/name))
    return m

def transform_capture(text):
    text=replace(text,'#define BYTES (WIDTH * HEIGHT * 2U)',
        '#define BYTES (WIDTH * HEIGHT * 5U / 4U)\n#include "runtime.h"')
    text=replace(text,'uint8_t g_frame[BYTES];',
        'uint8_t g_frame[RAW_WHOLE_IMAGE_PREERASE?RAW_SLOTS_PADDED_BYTES+32U:BYTES];')
    text=replace(text,'  for(unsigned i=0;i<8;++i) guard[i]=0xA15A1000U+i;',
        '''  for(unsigned i=0;i<8;++i) guard[i]=0xA15A1000U+i;
#if RAW_WHOLE_IMAGE_PREERASE
  volatile uint32_t *pad_guard=(volatile uint32_t *)(0x34000000U+RAW_SLOTS_PADDED_BYTES);
  for(unsigned i=0;i<8;++i) pad_guard[i]=0xA15A1000U+i;
#endif''')
    text=replace(text,'DCMIPP_CSI_DT_BPP10)','DCMIPP_CSI_DT_BPP8)')
    text=replace(text,'.DataTypeIDA=DCMIPP_DT_RAW10','.DataTypeIDA=0x30U')
    text=replace(text,'if(raw_bits!=10U || raw_dt!=0x2BU)','if(raw_bits!=10U || raw_dt!=0x30U)')
    text=replace(text,'int main(void)\n{\n  fast_init();',
        'int main(void)\n{\n  raw_runtime_dispatch();\n  fast_init();')
    text=replace(text,'    frames++; event(30);','    frames++; raw_capture_frame_event(); event(30);')
    text=replace(text,'  arm_receiver();','  arm_receiver();\n  raw_capture_armed();')
    start=text.index('  uint32_t start=HAL_GetTick();\n  while (!frames)')
    body_start=text.index('  event(31);',start)
    body_end=text.index('  extern int photo_save_load(void);',body_start)
    body=text[body_start:body_end]
    body=replace(body,'  check(33, VD6G_Stop(&sensor));\n  CPROF[CP_SENSOR_STOP_DONE]=DWT->CYCCNT;\n  CPROF[CP_FLAGS]|=CP_F_SAFE_STOP;', '''#if RAW_ASYNC_STOP
  check(33,wr8(&sensor,0x0202,1U));
  capture_stop_started=DWT->CYCCNT; capture_stop_pending=1U;
#else
  check(33, VD6G_Stop(&sensor));
  CPROF[CP_SENSOR_STOP_DONE]=DWT->CYCCNT;
  CPROF[CP_FLAGS]|=CP_F_SAFE_STOP;
  capture_sensor_stopped=1U;
#endif''')
    body=replace(body,'  CPROF[CP_FLAGS]|=CP_F_RAW10;', '''  uint16_t exposure_coarse=0;
  check(0x8A,rd16(&sensor,0x0064,&exposure_coarse));
  /* Nominal sensor VT pixel clock from the frozen 160.8 MHz configuration;
   * retain the fractional line duration until the final integer-us rounding. */
  capture_exposure_us=((uint64_t)exposure_coarse*line_length*10000U+804000U)/1608000U;
  CPROF[CP_FLAGS]|=CP_F_RAW10;''')
    # Extract unchanged post-frame validation and the qualified STOP sequence.
    # It is called from the SD polling progress hook, never from an ISR.
    text=text[:start]+'  raw_storage_execute();\n}\n\n'+'''static uint32_t capture_finalizing,capture_ready,capture_sensor_stopped,capture_exposure_us,capture_async_error;
#if RAW_ASYNC_STOP
static uint32_t capture_stop_started,capture_stop_pending,capture_stop_poll;
#endif
uint32_t raw_capture_available(void) { return capture_ready?BYTES:0U; }
uint32_t raw_capture_fault(void) { return errors|hcam.ErrorCode|capture_async_error; }
uint32_t raw_capture_sensor_stopped(void) { return capture_sensor_stopped; }
uint32_t raw_capture_exposure_us(void) { return capture_exposure_us; }
void raw_capture_poll(void)
{
#if RAW_ASYNC_STOP
  if(capture_stop_pending) {
    uint32_t now=DWT->CYCCNT;
    if((uint32_t)(now-capture_stop_started)>400000000U) { capture_async_error=0x8BU; capture_stop_pending=0; return; }
    if((uint32_t)(now-capture_stop_poll)<400000U) return;
    capture_stop_poll=now;
    uint8_t ack=0xFF,state=0xFF;
    if(rd8(&sensor,0x0202,&ack)) { capture_async_error=0x8CU; capture_stop_pending=0; return; }
    if(ack) return;
    if(rd8(&sensor,0x0028,&state)) { capture_async_error=0x8DU; capture_stop_pending=0; return; }
    if(state!=2U) return;
    sensor.ctx.is_streaming=0; capture_stop_pending=0; capture_sensor_stopped=1;
    CPROF[CP_SENSOR_STOP_DONE]=DWT->CYCCNT; CPROF[CP_FLAGS]|=CP_F_SAFE_STOP;
    raw_capture_stopped(); return;
  }
#endif
  if(!frames || capture_finalizing || capture_ready) return;
  capture_finalizing=1U;
  volatile uint32_t *early_sensor=(volatile uint32_t *)0x343F4000U;
'''+body+'''  capture_ready=1U; __DSB();
  raw_capture_data_ready();
  if(capture_sensor_stopped) raw_capture_stopped();
  event(40);
}
'''
    return transform_producer(text)

def sensor_source(text):
    text=replace(text,'write_value(0x030F,0x2B,1)','write_value(0x030F,0x30,1)')
    return replace(text,'TRY(34,write_value(0x0400,0,2));', '''if(RAW_PATTERN) {
        TRY(38,write_value(0x0318,0,1)); TRY(39,write_value(0x0340,2,1));
    }
    TRY(34,write_value(0x0400,RAW_PATTERN?0x0121U:0U,2));''')

def shutdown_source(text):
    # Preserve the qualified peripheral teardown. Replace only its format-
    # specific admission checks, and use the new complete transaction record.
    text=replace(text,'#include "save_protocol.h"\n#include "save_module_config.h"\n#include "photo_fs.h"',
        '#include "runtime.h"')
    begin=text.index('#define SAVE_REPORT')
    end=text.index('#define DATA_OFF_REPORT',begin)
    text=text[:begin]+text[end:]
    begin=text.index('_Static_assert(sizeof(sd_card_t)')
    end=text.index('static int finish(',begin)
    text=text[:begin]+'''static int storage_complete(void)
{ return raw_storage_shutdown_ready()?CAMERA_PERIPHERAL_OK:CAMERA_PERIPHERAL_BAD_SAVE; }

'''+text[end:]
    text=text.replace('LOADER_REPORT[11]','((volatile const uint32_t *)RAW_PROOF_ADDRESS)[RP_END]')
    text=text.replace('SAVE_REPORT[P_TERMINAL]','((volatile const uint32_t *)RAW_PROOF_ADDRESS)[RP_TERMINAL]')
    text=text.replace('CARD_REPORT->media_idle','raw_card.media_idle')
    text=text.replace('FS_REPORT->completed','!raw_slots.active')
    return text

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--base',type=Path,default=BASE)
    p.add_argument('--pattern',choices=('scene','diagonal'),default='scene')
    p.add_argument('--transport',choices=('pio','idma'),default='idma')
    p.add_argument('--sd-bus-width',type=int,choices=(1,4),default=1,
                   help='Native SDMMC data width; four-bit requires the full-pin carrier')
    p.add_argument('--sd-clock-hz',type=int,choices=(12500000,25000000,50000000),default=25000000,
                   help='Native SD clock; explicitly select 12.5 MHz for the qualified fallback')
    p.add_argument('--sd-gpio-speed',type=int,choices=(0,1,2,3),default=3,
                   help='SD GPIO OSPEEDR encoding; nondefault slew is RAM diagnostic only')
    p.add_argument('--sd-clk-gpio-speed',type=int,choices=(1,2,3),default=None,
                   help='RAM25 isolated CLK OSPEEDR trial; CMD/DAT remain speed3')
    p.add_argument('--sd-fixed-compensation',action='store_true',
                   help='RAM-only ES0620 VDDIO5 fixed-code test at 25 MHz and GPIO speed3')
    p.add_argument('--sd-clock-negedge',action='store_true',
                   help='Explicit four-bit falling-edge launch; 12.5 MHz and flash require speed3/default compensation')
    p.add_argument('--sd-clock-negedge-init',action='store_true',
                   help='Also launch identification commands on falling edges; requires --sd-clock-negedge')
    p.add_argument('--sd-review-profile',action='store_true',
                   help='Opt into reviewed completion/abort guards; required for explicit 50 MHz High Speed')
    p.add_argument('--sd-high-speed-mixed-slew',action='store_true',
                   help='RAM50-only CLK speed1 and CMD/DAT speed0, with unchanged compensation')
    p.add_argument('--sd-high-speed-fixed-compensation',action='store_true',
                   help='RAM50-only uniform-speed3 ES0620 VDDIO5 fixed-code0x287 trial')
    p.add_argument('--sd-high-speed-combined-electrical',action='store_true',
                   help='Explicitly combine the two reviewed RAM50 slew/compensation experiments')
    p.add_argument('--sd-idma-read',action='store_true',help='Reviewed RAM read-only diagnostic using SDMMC receive IDMA')
    p.add_argument('--sd-read-diagnostics',action='store_true',help='RAM single-sector READ diagnostic with pre-cleanup receive registers; PIO or IDMA')
    p.add_argument('--sd-startup-opt',action='store_true',help='Reviewed startup delays/SCR cache; flash admits only the exact 12.5/25 MHz no-tail profiles')
    p.add_argument('--sd-early-run-clock',action='store_true',help='RAM experiment: validate CSD speed and switch to 12.5 MHz before CMD7')
    p.add_argument('--raw-dma-tail-wait',action='store_true',help='RAM capture: wait up to 10 ms for validated frame tail before choosing PIO')
    p.add_argument('--chunk-sectors',type=int,default=1024)
    p.add_argument('--whole-image-preerase',action='store_true',help='One CMD55/ACMD23 + CMD25 for all3730 padded payload sectors')
    p.add_argument('--magic-format',action='store_true',help='GXR2 + front metadata + packedRAW + GXRE slots; one progressive CMD25')
    p.add_argument('--exposure-coarse',type=int,default=1428,help='RAM diagnostic exposure in sensor lines')
    p.add_argument('--flash',action='store_true')
    p.add_argument('--standby',action='store_true')
    p.add_argument('--error-blinks',action='store_true',help='Five coded red sets followed by failure shutdown; preserves early UART recovery')
    p.add_argument('--error-test-code',type=int,choices=range(10),default=0,help='RAM-only synthetic failure qualification; 9 selects request word6; never admitted to flash')
    p.add_argument('--error-after-frame-test',action='store_true',help='FLASH diagnostic: validated real frame/STOP then code4, without any SD operation')
    p.add_argument('--cycle-trace',action='store_true',help='Fixed RAM timestamps; awake diagnostic completion preserves logs for ST-LINK')
    p.add_argument('--async-stop',action='store_true')
    p.add_argument('--dma-sleep',action='store_true',help='Experimental shallow WFI during SD DMA, after sensor STOP')
    p.add_argument('--dma-sleep-probe',action='store_true',
                   help='RAM-only finite idle-card WFI qualification; ends before any image write')
    p.add_argument('--line-stream',action='store_true',help='Experimental conservative 64-line producer')
    p.add_argument('--preinit',action='store_true',help='RAM diagnostic: initialize SD before sensor start')
    p.add_argument('--snapshot',action='store_true',help='RAM diagnostic: copy the last 512 B at each published prefix')
    p.add_argument('--poison',action='store_true',help='RAM diagnostic: fill the frame with A5 before sensor start')
    p.add_argument('--power-probe',choices=('hold-after-stop','reset-after-stop','ethernet-control','ethernet-powerdown','receiver-off'),default=None,
                   help='RAM-only: finish camera before SD init, then hold 200 ms with optional sensor reset')
    p.add_argument('--ethernet-powerdown',action='store_true',
                   help='Power down unused Nucleo LAN8742 after camera arm; bounded nonfatal diagnostic')
    p.add_argument('--sd-init-gap-ms',type=int,choices=(0,200),default=0,
                   help='Diagnostic: wait 200 ms after validated FRAME and sensor STOP before SD init')
    p.add_argument('--sensor-autostop',action='store_true',
                   help='Diagnostic: context0 repeat1/next4; observe autonomous standby without explicit STOP')
    p.add_argument('--sensor-single-frame',action='store_true',
                   help='Single-frame capture: minimal pre-START context write, strict one-frame autonomous standby')
    p.add_argument('--gpio-hold',action='store_true',
                   help='Candidate: assert PD12/D8 before UART recovery; float immediately before Standby')
    p.add_argument('--knob-controls',action='store_true',
                   help='Combined-selector-only: latched exposure/ASA controls and immutable slot metadata')
    a=p.parse_args()
    if a.knob_controls and (not a.gpio_hold or not a.magic_format or not a.sensor_single_frame or
            a.dma_sleep or a.cycle_trace or a.exposure_coarse!=1428):
        p.error('Knob controls require the normal D8 single-frame magic FLASH profile and combined selector')
    if a.gpio_hold and (not a.flash or not a.sensor_single_frame or not a.error_blinks or
            a.dma_sleep or a.dma_sleep_probe or a.cycle_trace or a.sd_init_gap_ms):
        p.error('GPIO HOLD requires normal single-frame FLASH with error shutdown, without DMA sleep or diagnostics')
    dma_sleep_profile=a.dma_sleep and a.magic_format
    if a.dma_sleep_probe and (not dma_sleep_profile or a.flash or a.standby or a.error_blinks):
        p.error('DMA sleep probe requires RAM-awake magic DMA sleep without error shutdown')
    autostop_enabled=a.sensor_autostop or a.sensor_single_frame
    if a.sensor_single_frame and (a.sensor_autostop or not a.ethernet_powerdown or a.cycle_trace or a.sd_init_gap_ms):
        p.error('Single-frame capture requires the normal Ethernet-powerdown profile without other diagnostics')
    if a.sensor_single_frame and a.flash and not a.error_blinks:
        p.error('Single-frame FLASH requires the reviewed recovery/error-engine profile')
    if a.sensor_autostop and (a.flash or a.standby or not a.ethernet_powerdown or a.cycle_trace or a.sd_init_gap_ms):
        p.error('Sensor auto-stop is a RAM-awake diagnostic requiring the normal Ethernet-powerdown profile without other diagnostics')
    if a.sd_init_gap_ms and (not a.ethernet_powerdown or a.cycle_trace):
        p.error('SD init gap requires the normal Ethernet-powerdown profile without cycle trace')
    if a.ethernet_powerdown and (not a.sd_review_profile or not a.sd_startup_opt or
            a.sd_bus_width!=4 or a.sd_clock_hz!=25000000 or a.sd_gpio_speed!=3 or
            not a.sd_clock_negedge or not a.sd_clock_negedge_init or not a.magic_format or
            not a.line_stream or not a.async_stop or a.transport!='idma' or a.preinit or
            a.snapshot or a.poison or a.whole_image_preerase or (a.dma_sleep and not dma_sleep_profile) or a.raw_dma_tail_wait or
            a.sd_early_run_clock or a.sd_idma_read or a.sd_read_diagnostics or a.sd_clk_gpio_speed is not None or
            a.sd_fixed_compensation or a.sd_high_speed_mixed_slew or a.sd_high_speed_fixed_compensation or
            a.sd_high_speed_combined_electrical or a.power_probe or a.error_test_code or a.error_after_frame_test or
            a.pattern!='scene' or a.exposure_coarse!=1428):
        p.error('Board Ethernet power-down requires the reviewed startup 25 MHz normal capture profile')
    power_probe_mode={None:0,'hold-after-stop':1,'reset-after-stop':2,
                      'ethernet-control':3,'ethernet-powerdown':4,'receiver-off':5}[a.power_probe]
    if a.power_probe and (a.flash or a.standby or not a.sd_review_profile or not a.sd_startup_opt or
            a.sd_bus_width!=4 or a.sd_clock_hz!=25000000 or a.sd_gpio_speed!=3 or
            not a.sd_clock_negedge or not a.sd_clock_negedge_init or not a.magic_format or
            not a.line_stream or not a.async_stop or a.transport!='idma' or a.preinit or
            a.snapshot or a.poison or a.whole_image_preerase or a.dma_sleep or a.raw_dma_tail_wait or
            a.sd_early_run_clock or a.sd_idma_read or a.sd_read_diagnostics or a.sd_clk_gpio_speed is not None or
            a.sd_fixed_compensation or a.sd_high_speed_mixed_slew or a.sd_high_speed_fixed_compensation or
            a.sd_high_speed_combined_electrical or a.error_blinks or a.error_test_code or a.error_after_frame_test or
            a.pattern!='scene' or a.exposure_coarse!=1428):
        p.error('Power probe requires the exact reviewed startup 25 MHz RAM scene profile')
    if dma_sleep_profile and (not a.sensor_single_frame or not a.ethernet_powerdown or
            not a.sd_review_profile or not a.sd_startup_opt or a.sd_bus_width!=4 or
            a.sd_clock_hz!=25000000 or a.cycle_trace or a.sd_init_gap_ms):
        p.error('Magic DMA sleep requires the single-frame Ethernet-down reviewed 25 MHz profile')
    if a.error_blinks and not a.magic_format:
        p.error('Error signaling currently requires the selected magic-slot layout')
    if a.error_test_code and (not a.error_blinks or a.flash or a.standby):
        p.error('Injected error requires an explicit RAM-only error-signaling build')
    if a.error_after_frame_test and (not a.error_blinks or not a.flash or a.error_test_code or not a.async_stop):
        p.error('Post-frame error diagnostic requires flash error signaling and asynchronous STOP')
    a.sd_high_speed=a.sd_clock_hz==50000000
    if a.sd_read_diagnostics and (a.flash or a.standby or not a.sd_review_profile or
            not a.sd_startup_opt or a.sd_bus_width!=4 or a.sd_clock_hz not in (12500000,25000000) or
            a.sd_gpio_speed!=3 or a.sd_clk_gpio_speed is not None or
            not a.sd_clock_negedge or not a.sd_clock_negedge_init or a.sd_fixed_compensation or
            a.sd_high_speed_mixed_slew or a.sd_high_speed_fixed_compensation or a.sd_high_speed_combined_electrical or
            a.sd_early_run_clock or a.raw_dma_tail_wait or a.dma_sleep or
            not a.magic_format or not a.line_stream or not a.async_stop or a.transport!='idma' or
            a.preinit or a.snapshot or a.poison or a.whole_image_preerase or a.pattern!='scene' or
            a.exposure_coarse!=1428 or a.error_blinks or a.error_test_code or a.error_after_frame_test):
        p.error('Receive diagnostics require the reviewed startup 12.5/25 MHz single-sector RAM READ profile')
    if a.sd_clk_gpio_speed is not None and (a.flash or a.standby or not a.sd_review_profile or
            not a.sd_startup_opt or a.sd_bus_width!=4 or a.sd_clock_hz!=25000000 or a.sd_gpio_speed!=3 or
            not a.sd_clock_negedge or not a.sd_clock_negedge_init or a.sd_fixed_compensation or
            a.sd_high_speed_mixed_slew or a.sd_high_speed_fixed_compensation or a.sd_high_speed_combined_electrical or
            a.sd_early_run_clock or a.sd_idma_read or a.raw_dma_tail_wait or a.dma_sleep or
            not a.magic_format or not a.line_stream or not a.async_stop or a.transport!='idma' or
            a.preinit or a.snapshot or a.poison or a.whole_image_preerase or
            a.error_test_code or a.error_after_frame_test):
        p.error('CLK-only slew requires the reviewed startup 25 MHz no-tail RAM capture/read profile')
    if a.sd_early_run_clock and (a.flash or a.standby or not a.sd_review_profile or
            not a.sd_startup_opt or a.sd_bus_width!=4 or a.sd_clock_hz!=12500000 or
            not a.sd_clock_negedge or not a.sd_clock_negedge_init or a.sd_gpio_speed!=3 or
            a.sd_fixed_compensation or a.sd_high_speed_mixed_slew or a.sd_high_speed_fixed_compensation or
            a.sd_high_speed_combined_electrical or a.sd_idma_read or a.raw_dma_tail_wait or a.dma_sleep or
            not a.magic_format or not a.line_stream or not a.async_stop or a.transport!='idma' or
            a.pattern!='scene' or a.exposure_coarse!=1428 or a.preinit or a.snapshot or a.poison or
            a.whole_image_preerase):
        p.error('Early run clock requires the exact reviewed startup 12.5 MHz no-tail RAM scene profile')
    reviewed_startup_flash=(a.flash and a.sd_review_profile and a.sd_bus_width==4 and
        a.sd_clock_hz in (12500000,25000000) and a.sd_clock_negedge and a.sd_clock_negedge_init and
        a.sd_gpio_speed==3 and not a.sd_fixed_compensation and not a.sd_high_speed_mixed_slew and
        not a.sd_high_speed_fixed_compensation and not a.sd_high_speed_combined_electrical and
        not a.sd_idma_read and not a.raw_dma_tail_wait and (not a.dma_sleep or dma_sleep_profile) and
        a.magic_format and a.line_stream and a.async_stop and a.transport=='idma' and
        a.pattern=='scene' and a.exposure_coarse==1428 and not a.preinit and not a.snapshot and
        not a.poison and not a.whole_image_preerase and not a.cycle_trace)
    if a.sd_startup_opt and (not a.sd_review_profile or a.sd_bus_width!=4 or
            ((a.flash or a.standby) and not reviewed_startup_flash)):
        p.error('Startup flash requires an exact reviewed 12.5/25 MHz no-tail capture profile')
    if a.sd_idma_read and (not a.sd_review_profile or a.flash or a.standby or a.raw_dma_tail_wait):
        p.error('IDMA read requires a reviewed RAM read-only profile without capture tail wait')
    if a.raw_dma_tail_wait and (a.flash or a.standby or not a.magic_format or not a.line_stream or
            a.transport!='idma' or not a.async_stop or a.dma_sleep):
        p.error('DMA tail wait requires RAM magic LINE/IDMA/asynchronous STOP')
    if a.sd_high_speed_fixed_compensation: a.sd_fixed_compensation=True
    if a.sd_high_speed and (not a.sd_review_profile or not a.sd_clock_negedge_init or
            not a.sd_clock_negedge or a.sd_bus_width!=4 or a.sd_gpio_speed!=3 or
            (a.sd_fixed_compensation and not a.sd_high_speed_fixed_compensation)):
        p.error('50 MHz requires reviewed four-bit falling-edge identification, default HS launch and unchanged base speed3/compensation')
    if a.sd_high_speed_combined_electrical and (not a.sd_high_speed_mixed_slew or not a.sd_high_speed_fixed_compensation):
        p.error('Combined electrical trial requires both explicit High Speed experiments')
    if a.sd_high_speed_fixed_compensation and (not a.sd_high_speed or a.flash or a.standby or
            (a.sd_high_speed_mixed_slew and not a.sd_high_speed_combined_electrical)):
        p.error('High Speed fixed compensation requires an isolated uniform-slew RAM50 profile')
    if a.sd_high_speed_mixed_slew and (not a.sd_high_speed or a.flash or a.standby):
        p.error('Mixed High Speed slew is a 50 MHz RAM diagnostic only')
    if a.cycle_trace and (a.standby or not a.magic_format):
        p.error('Cycle trace currently requires magic format and awake completion; Standby loses log SRAM')
    if a.sd_gpio_speed!=3 and (a.flash or a.standby):
        p.error('Nondefault SD GPIO speed is RAM diagnostic only')
    if a.sd_gpio_speed in (1,2) and (a.sd_clock_hz!=25000000 or a.sd_bus_width!=4 or a.sd_fixed_compensation):
        p.error('Intermediate GPIO speed is a four-bit 25 MHz RAM diagnostic without compensation changes')
    if a.sd_fixed_compensation and (a.flash or a.standby or (a.sd_clock_hz!=25000000 and not a.sd_high_speed_fixed_compensation) or a.sd_gpio_speed!=3):
        p.error('Fixed compensation is an isolated 25 MHz RAM diagnostic only')
    if a.sd_clock_negedge and (a.sd_bus_width!=4 or a.sd_gpio_speed==0 or (a.sd_fixed_compensation and not a.sd_high_speed_fixed_compensation) or
            a.sd_clock_hz==12500000 and a.sd_gpio_speed!=3):
        p.error('Clock phase requires four-bit mode without compensation changes; 12.5 MHz requires speed3')
    if a.sd_clock_negedge_init and (not a.sd_clock_negedge or a.sd_gpio_speed!=3):
        p.error('Initial clock phase requires falling-edge run phase and speed3')
    if a.sd_clock_negedge and a.sd_clock_hz==12500000 and not a.sd_clock_negedge_init:
        p.error('12.5 MHz clock phase requires explicit falling-edge identification')
    if a.magic_format and (a.transport!='idma' or (a.dma_sleep and not dma_sleep_profile) or a.whole_image_preerase or not a.line_stream):
        p.error('Magic format requires LINE producer and reviewed IDMA/flow-controlled stream, without legacy whole-image option')
    if not 1<=a.exposure_coarse<=63000 or (a.flash and a.exposure_coarse!=1428):
        p.error('Nondefault exposure is RAM diagnostic only; coarse range1..63000')
    if a.standby and not a.flash: p.error('First qualify RAM awake; Standby currently flash-only')
    if a.flash and a.pattern!='scene':
        p.error('Flash builds preserve the exact scene prefix and recovery guard; use RAM for diagonal-pattern tests')
    if not 1<=a.chunk_sectors<=1024: p.error('chunk sectors must be1..1024')
    if a.async_stop and a.transport!='idma': p.error('Asynchronous I2C STOP polling requires IDMA transport')
    if a.dma_sleep and a.transport!='idma': p.error('DMA sleep requires IDMA transport')
    if a.whole_image_preerase and (a.transport!='idma' or a.dma_sleep):
        p.error('Whole-image preerase requires polling IDMA')
    if (a.preinit or a.snapshot or a.poison) and (a.flash or not a.line_stream):
        p.error('Preinit/snapshot/poison require RAM LINEstreamdiagnostic mode')
    rbase=a.base/'receiver'; pbase=a.base/'staged'
    m=frozen_manifest(rbase); pm=frozen_manifest(pbase)
    if sha((rbase/'capture.bin').read_bytes())!=BASE_RECEIVER: raise ValueError('Frozen receiver mismatch')
    out=a.out.resolve(); out.mkdir(parents=True,exist_ok=False)
    compiled=[]
    excluded={'sleep.c','save_loader.c','module-save.bin','module-manifest.json','save_module_config.h','late_config.h'}
    for rel in m['sources']:
        src=rbase/PureWindowsPath(rel).name
        if src.name in excluded: continue
        dst=out/src.name
        data=src.read_bytes()
        if src.name=='capture.c':
            capture=transform_capture(data.decode().replace('\r\n','\n'))
            capture=transform_magic(capture) if a.magic_format else capture
            if autostop_enabled: capture=sensor_autostop_transform.capture(capture,a.sensor_single_frame)
            if a.knob_controls: capture=knob_transform.capture(capture)
            if a.cycle_trace: capture=transform_cycle_trace(capture)
            dst.write_text(capture,newline='\n')
        elif src.name=='phase_gpio.c':
            # RAW protocol v2: retain bounded GPIO writes but separate IDs by
            # 2 us, well above the measured ~0.24 us output/call overhead.
            phase=replace(data.decode().replace('\r\n','\n'),'event * 200U','event * 800U')
            phase=phase.replace('event * 200 nominal','event * 800 nominal')
            if a.power_probe or a.sd_init_gap_ms or autostop_enabled:
                phase=replace(phase,'event > 10U','event > 12U')
                phase=phase.replace('event 1..10','event 1..12')
            if a.gpio_hold:
                phase=(HERE/'phase_gpio_hold.inc').read_text()
            dst.write_text(phase,newline='\n')
        else: dst.write_bytes(data)
        if dst.suffix.lower() in ('.c','.s'): compiled.append(dst)
    # Keep driver headers relocatable when copied from their owning folder.
    for folder,names in [('capture-raw',('runtime.c','runtime.h','producer.c','producer.h')),
            ('sd-storage',('sd_card.c','sd_card.h')),
            ('raw-slots',('raw_slots.c','raw_slots.h'))]:
        for name in names:
            dst=out/name
            text=(ROOT/'firmware'/folder/name).read_text().replace('../sd-storage/sd_card.h','sd_card.h')
            if name=='runtime.c' and a.error_blinks:
                text=error_build.runtime_source(text)
                if a.error_test_code: text=error_build.inject_error(text,a.error_test_code)
                if a.error_after_frame_test: text=error_build.inject_after_frame(text)
            dst.write_text(text,newline='\n')
            if dst.suffix=='.c': compiled.append(dst)
    if a.error_blinks:
        for name in ('error_signal.h','error_codes.h'):
            (out/name).write_bytes((HERE/name).read_bytes())
        if not a.flash:
            (out/'error_signal.c').write_bytes((HERE/'error_signal.c').read_bytes())
            compiled.append(out/'error_signal.c')
    if a.magic_format:
        for folder,names in [('raw-slots',('magic_slots.c','magic_slots.h')),
                             ('capture-raw',('magic_runtime.inc',))]:
            for name in names:
                dst=out/name
                data=(ROOT/'firmware'/folder/name).read_text().replace('../sd-storage/sd_card.h','sd_card.h')
                if a.knob_controls and name=='magic_runtime.inc': data=knob_transform.magic_runtime(data)
                dst.write_text(data,newline='\n')
                if dst.suffix=='.c': compiled.append(dst)
    if a.knob_controls:
        (out/'capture_controls.h').write_bytes((ROOT/'firmware/usb-ptp/capture_controls.h').read_bytes())
        (out/'knob_capture.inc').write_bytes((HERE/'knob_capture.inc').read_bytes())
        (out/'exposure_check.h').write_bytes((HERE/'exposure_check.h').read_bytes())
    if a.cycle_trace:
        for name in ('cycle_trace.h','cycle_trace_events.h','cycle_trace_sd.h'):
            (out/name).write_bytes((HERE/name).read_bytes())
    if power_probe_mode in (3,4):
        (out/'power_phy.inc').write_bytes((HERE/'power_phy.inc').read_bytes())
    if a.ethernet_powerdown:
        (out/'board_eth_powerdown.inc').write_bytes((HERE/'board_eth_powerdown.inc').read_bytes())
    if dma_sleep_profile:
        (out/'dma_sleep.inc').write_bytes((HERE/'dma_sleep.inc').read_bytes())
    if a.dma_sleep_probe:
        (out/'dma_sleep_probe.inc').write_bytes((HERE/'dma_sleep_probe.inc').read_bytes())
    if a.sd_init_gap_ms:
        (out/'sd_init_gap.inc').write_bytes((HERE/'sd_init_gap.inc').read_bytes())
    if autostop_enabled:
        (out/'sensor_autostop.inc').write_bytes((HERE/'sensor_autostop.inc').read_bytes())
    if power_probe_mode==5:
        (out/'power_csi.inc').write_bytes((HERE/'power_csi.inc').read_bytes())
    if a.sd_high_speed:
        (out/'sd_clock_profile.h').write_bytes((ROOT/'firmware/sd-storage/sd_clock_profile.h').read_bytes())
    if not a.flash:
        sensor=sensor_source((pbase/'stage1_sensor.c').read_text())
        if a.sensor_autostop: sensor=sensor_autostop_transform.sensor(sensor)
        if a.sensor_single_frame: sensor=sensor_autostop_transform.sensor_single(sensor)
        if a.exposure_coarse!=1428: sensor=sensor_exposure(sensor,a.exposure_coarse)
        (out/'stage1_sensor.c').write_text(sensor,newline='\n')
        compiled.append(out/'stage1_sensor.c')
    if a.standby:
        for name in ('completion.c','completion.h','peripherals.c','peripherals.h'):
            data=(ROOT/'firmware/capture-sd/low_power'/name).read_text()
            if name=='peripherals.c': data=shutdown_source(data)
            if name=='completion.c':
                if a.error_blinks:
                    data=replace(data,'#include "completion.h"','#include "completion.h"\n#include "error_signal.h"')
                    data=replace(data,'    publish(LPC_STATE_REFUSED);','    publish(LPC_STATE_REFUSED);\n    error_signal_shutdown(8U);')
                    data=replace(data,'    publish(LPC_STATE_RETURNED);','    publish(LPC_STATE_RETURNED);\n    error_signal_shutdown(8U);')
                data=replace(data,'#include "status_leds.h"','#include "status_leds.h"\n#include "phase_gpio.h"')
                data=replace(data,'    LP[LPC_ARM_CYCLES]=DWT->CYCCNT;',
                    '    (void)phase_gpio_emit(10U);\n    LP[LPC_ARM_CYCLES]=DWT->CYCCNT;')
                if a.gpio_hold: data=gpio_hold_transform.completion_source(data)
            (out/name).write_text(data,newline='\n')
            if name.endswith('.c'): compiled.append(out/name)
    flags=[local_flag(f) for f in m['compile_flags'] if f!='-I'+str(rbase)]
    flags.insert(0,'-I'+str(out))
    if a.error_blinks: flags.append(f'-DRAW_ERROR_PREFIX={int(a.flash)}')
    if a.cycle_trace: flags.append('-DRAW_CYCLE_TRACE=1')
    if a.sd_clk_gpio_speed is not None: flags.append(f'-DSD_CLK_GPIO_SPEED={a.sd_clk_gpio_speed}')
    if a.sd_read_diagnostics: flags.append('-DSD_READ_DIAGNOSTICS=1')
    if a.power_probe: flags.append(f'-DRAW_POWER_PROBE={power_probe_mode}')
    if a.ethernet_powerdown: flags.append('-DRAW_BOARD_ETH_POWERDOWN=1')
    if dma_sleep_profile: flags.append('-DSD_DMA_SLEEP_PROFILE=1')
    if a.dma_sleep_probe: flags.append('-DRAW_DMA_SLEEP_PROBE=1')
    if a.sd_init_gap_ms: flags.append(f'-DRAW_SD_INIT_GAP_MS={a.sd_init_gap_ms}U')
    if autostop_enabled: flags.append('-DRAW_SENSOR_AUTOSTOP=1')
    if a.sensor_single_frame: flags.append('-DRAW_SENSOR_SINGLE_FRAME=1')
    if a.gpio_hold: flags.append('-DRAW_GPIO_HOLD=1')
    if a.knob_controls: flags.append('-DRAW_KNOB_CONTROLS=1')
    flags += [f'-DRAW_PATTERN={int(a.pattern=="diagonal")}',f'-DRAW_FLASH={int(a.flash)}',
              f'-DSD_BUS_WIDTH={a.sd_bus_width}',
              f'-DRAW_SD_CLOCK_HZ={a.sd_clock_hz}U',
              f'-DSD_GPIO_SPEED={a.sd_gpio_speed}',
              f'-DSD_FIXED_COMPENSATION={int(a.sd_fixed_compensation)}',
              f'-DSD_CLOCK_NEGEDGE={int(a.sd_clock_negedge)}',
              f'-DSD_CLOCK_NEGEDGE_INIT={int(a.sd_clock_negedge_init)}',
              f'-DSD_REVIEW_PROFILE={int(a.sd_review_profile)}',
              f'-DSD_IDMA_READ={int(a.sd_idma_read)}',
              f'-DSD_STARTUP_OPT={int(a.sd_startup_opt)}',
              f'-DSD_EARLY_RUN_CLOCK={int(a.sd_early_run_clock)}',
              f'-DSD_HIGH_SPEED={int(a.sd_high_speed)}',
              f'-DSD_HIGH_SPEED_MIXED_SLEW={int(a.sd_high_speed_mixed_slew)}',
              f'-DSD_HIGH_SPEED_FIXED_COMPENSATION={int(a.sd_high_speed_fixed_compensation)}',
              f'-DSD_HIGH_SPEED_COMBINED_ELECTRICAL={int(a.sd_high_speed_combined_electrical)}',
              f'-DRAW_STANDBY={int(a.standby)}',f'-DRAW_DMA={int(a.transport=="idma")}',
              f'-DRAW_ASYNC_STOP={int(a.async_stop)}',
              f'-DRAW_DMA_SLEEP={int(a.dma_sleep)}',
              f'-DRAW_DMA_TAIL_WAIT={int(a.raw_dma_tail_wait)}',
              f'-DRAW_WHOLE_IMAGE_PREERASE={int(a.whole_image_preerase)}',
              f'-DRAW_MAGIC_FORMAT={int(a.magic_format)}',
              f'-DRAW_EXPOSURE_COARSE={a.exposure_coarse}U',
              f'-DRAW_LINE_STREAM={int(a.line_stream)}',f'-DRAW_PREINIT={int(a.preinit)}',
              f'-DRAW_LINE_SNAPSHOTS={int(a.snapshot)}',f'-DRAW_LINE_POISON={int(a.poison)}',
              f'-DRAW_CHUNK_SECTORS={3730 if a.whole_image_preerase or a.magic_format else a.chunk_sectors}U','-DSTAGE1_SENSOR_TRIM=1',
              '-DLOW_POWER_MODE=3','-DLOW_POWER_ENTRY_DELAY_US=0']
    compiler=compile_with_late if a.flash else compile_sources
    if a.error_blinks and a.flash: error_build.reserve_runtime(out/'capture.ld')
    code,size=compiler(out,compiled,flags,out/'capture.ld','capture',libc=True)
    late_meta=json.loads((out/'raw-late.json').read_text()) if a.flash else None
    symbols=(out/'symbols.txt').read_text()
    def symbol(name,required=True):
        match=re.search(r'^([0-9a-f]+) [A-Za-z] '+re.escape(name)+'$',symbols,re.M)
        if not match and required: raise ValueError('Missing symbol '+name)
        return int(match[1],16) if match else None
    park=symbol('raw_terminal_park'); refused=symbol('raw_context_refused_park')
    assert code[park-0x34300000:park-0x34300000+2]==b'\xfe\xe7'
    assert code[refused-0x34300000:refused-0x34300000+2]==b'\xfe\xe7'
    sp,entry=struct.unpack_from('<II',code)
    assert sp==0x343B0000 and len(code)<0xE000
    manifest=dict(schema=1,kind='raw-slots',load=0x34300000,entry=entry,stack=sp,
        stack_floor=symbol('_sstack'),park=park,reject_park=refused,
        failure_park=park,failure_park_policy=('Five coded red sets then failure-only shutdown; never idle permission' if a.error_blinks else 'Same terminal loop; nonzero result is failure, never idle permission'),
        request=0x343FD000,request_words=16,
        proof=0x343FD100,proof_words=96,read_buffer=0x34200000,read_buffer_bytes=262144,
        abort_address=0x343FD300,abort_words=16,
        chunk_trace=0x343FE000,chunk_trace_capacity=128,chunk_trace_words=8,
        frame=0x340000A0 if a.magic_format else 0x34000000,frame_bytes=1909600,width=1120,height=1364,
        guard=(0x34000004 if a.magic_format else 0x34000000)+(1909760 if a.whole_image_preerase or a.magic_format else 1909600),guard_bytes=32,
        allocation_bytes=1909760 if a.whole_image_preerase or a.magic_format else 1909600,
        original_guard=(0x340000A0 if a.magic_format else 0x34000000)+1909600,whole_image_preerase=a.whole_image_preerase,
        magic_format=a.magic_format,slot_buffer=0x34000004 if a.magic_format else None,
        magic_layout_version=2 if a.magic_format else None,
        image_offset=156 if a.magic_format else 0,
        metadata_offset=4 if a.magic_format else None,metadata_bytes=152 if a.magic_format else 0,
        end_guard_word_bias=1 if a.magic_format else 0,
        magic_slots=symbol('raw_magic_slots',a.magic_format),magic_slots_bytes=576,
        magic_proof=symbol('raw_magic_proof',a.magic_format),magic_proof_words=8,
        sd_scr=symbol('raw_scr',a.magic_format),sd_scr_bytes=16,
        sd_erase=symbol('raw_erase',a.magic_format and not a.flash),sd_erase_bytes=32,
        sd_stream=symbol('raw_stream',a.magic_format),sd_stream_bytes=44,
        sd_width_proof=symbol('sd_bus_width_proof',a.sd_bus_width==4),
        sd_width_proof_bytes=24 if a.sd_bus_width==4 else 0,
        sd_gpio_proof=symbol('sd_gpio_proof',a.sd_gpio_speed!=3),
        sd_gpio_proof_bytes=32 if a.sd_gpio_speed!=3 else 0,
        sd_clk_gpio_proof=symbol('sd_clk_gpio_proof',a.sd_clk_gpio_speed is not None),
        sd_clk_gpio_proof_bytes=48 if a.sd_clk_gpio_speed is not None else 0,
        sd_compensation_proof=symbol('sd_compensation_proof',a.sd_fixed_compensation),
        sd_compensation_proof_bytes=32 if a.sd_fixed_compensation else 0,
        exposure_coarse=a.exposure_coarse,
        whole_proof=symbol('raw_whole_proof',a.whole_image_preerase),whole_proof_words=8,
        bss_start=symbol('_sbss'),bss_end=symbol('_ebss'),data_start=symbol('_sdata'),
        data_end=symbol('_edata'),immutable_bytes=symbol('_sdata')-0x34300000,
        system_core_clock=symbol('SystemCoreClock'),card=symbol('raw_card'),slots=symbol('raw_slots'),
        pattern=int(a.pattern=='diagonal'),transport=a.transport,sd_bus_width=a.sd_bus_width,
        sd_clock_hz=a.sd_clock_hz,sd_gpio_speed=a.sd_gpio_speed,
        sd_clk_gpio_speed=a.sd_clk_gpio_speed,
        sd_clock_negedge=a.sd_clock_negedge,
        sd_clock_negedge_init=a.sd_clock_negedge_init,
        sd_review_profile=a.sd_review_profile,sd_high_speed=a.sd_high_speed,
        sd_idma_read=a.sd_idma_read,
        sd_read_diagnostics=a.sd_read_diagnostics,
        sd_read_diagnostics_proof=symbol('sd_read_diagnostics',a.sd_read_diagnostics),
        sd_read_diagnostics_proof_bytes=64 if a.sd_read_diagnostics else 0,
        raw_read_camera_proof=symbol('raw_read_camera_proof',a.sd_read_diagnostics),
        raw_read_camera_proof_bytes=64 if a.sd_read_diagnostics else 0,
        sd_startup_opt=a.sd_startup_opt,
        sd_startup_proof=symbol('sd_startup_proof',a.sd_startup_opt),
        sd_startup_proof_bytes=64 if a.sd_startup_opt else 0,
        sd_early_run_clock=a.sd_early_run_clock,
        sd_early_clock_proof=symbol('sd_early_clock_proof',a.sd_early_run_clock),
        sd_early_clock_proof_bytes=64 if a.sd_early_run_clock else 0,
        sd_high_speed_mixed_slew=a.sd_high_speed_mixed_slew,
        sd_high_speed_fixed_compensation=a.sd_high_speed_fixed_compensation,
        sd_high_speed_combined_electrical=a.sd_high_speed_combined_electrical,
        sd_high_speed_gpio_values=dict(c=0x10 if a.sd_high_speed_mixed_slew else 0xFF3,
            e=0 if a.sd_high_speed_mixed_slew else 0x300) if a.sd_high_speed else None,
        sd_kernel_hz=100000000 if a.sd_high_speed else 150000000,
        sd_identification_clock_negedge=a.sd_clock_negedge_init,
        sd_transfer_clock_negedge=False if a.sd_high_speed else a.sd_clock_negedge,
        sd_switch_clock_hz=25000000 if a.sd_high_speed else None,
        sd_high_speed_proof=symbol('sd_high_speed_proof',a.sd_high_speed),
        sd_high_speed_proof_bytes=184 if a.sd_high_speed else 0,
        sd_clock_profile_proof=symbol('sd_review_clock_proof',a.sd_high_speed),
        sd_clock_profile_proof_bytes=128 if a.sd_high_speed else 0,
        sd_gpio_masks=dict(c=0xFF3 if a.sd_bus_width==4 else 0x3F0,
                           e=0x300 if a.sd_bus_width==4 else 0),
        sd_fixed_compensation=a.sd_fixed_compensation,
        sd_compensation_modified=a.sd_fixed_compensation,
        chunk_sectors=3730 if a.whole_image_preerase or a.magic_format else a.chunk_sectors,
        flash=a.flash,standby=a.standby,async_stop=a.async_stop,line_stream=a.line_stream,
        error_blinks=a.error_blinks,
        error_test_code=a.error_test_code,
        error_after_frame_test=a.error_after_frame_test,
        error_after_frame_proof=error_build.POST_FRAME_PROOF if a.error_after_frame_test else None,
        error_after_frame_proof_bytes=64 if a.error_after_frame_test else 0,
        error_after_frame_enable=symbol('raw_error_after_frame_enable',a.error_after_frame_test),
        dma_sleep=a.dma_sleep,dma_sleep_profile=dma_sleep_profile,
        dma_sleep_probe=a.dma_sleep_probe,
        dma_sleep_probe_address=symbol('raw_dma_sleep_probe',a.dma_sleep_probe),
        dma_sleep_probe_words=24,
        dma_wait=symbol('raw_dma_wait',a.dma_sleep),dma_wait_bytes=24,
        raw_dma_tail_wait=a.raw_dma_tail_wait,
        raw_dma_tail_wait_proof=symbol('raw_dma_tail_wait_proof',a.raw_dma_tail_wait),
        raw_dma_tail_wait_proof_bytes=64 if a.raw_dma_tail_wait else 0,
        dma_wait_clock=(symbol('raw_dma_milliseconds' if dma_sleep_profile else 'HAL_GetTick')|1) if a.dma_sleep else None,
        dma_sleep_clocks=symbol('raw_dma_sleep_clocks',a.dma_sleep),dma_sleep_clocks_words=16 if dma_sleep_profile else 14,
        preinit=a.preinit,line_snapshots=a.snapshot,line_poison=a.poison,
        power_probe=a.power_probe,
        board_eth_powerdown=a.ethernet_powerdown,
        board_eth_proof=symbol('raw_board_eth_proof',a.ethernet_powerdown),
        board_eth_proof_bytes=256 if a.ethernet_powerdown else 0,
        sd_init_gap_ms=a.sd_init_gap_ms,
        sd_init_gap_proof=symbol('raw_sd_init_gap_proof',bool(a.sd_init_gap_ms)),
        sd_init_gap_proof_bytes=64 if a.sd_init_gap_ms else 0,
        sensor_autostop=autostop_enabled,
        sensor_single_frame=a.sensor_single_frame,
        sensor_autostop_proof_schema=2 if a.sensor_single_frame else 1,
        sensor_autostop_readback_timing='post-start' if a.sensor_single_frame else 'pre-start',
        sensor_autostop_proof=symbol('raw_sensor_autostop_proof',autostop_enabled),
        sensor_autostop_proof_bytes=160 if autostop_enabled else 0,
        sensor_autostop_prestart=0x343F4060 if a.sensor_autostop else None,
        sensor_autostop_prestart_bytes=32 if a.sensor_autostop else 0,
        power_probe_proof=symbol('raw_power_probe_proof',bool(a.power_probe)),
        power_probe_proof_bytes=64 if a.power_probe else 0,
        power_phy_proof=symbol('raw_power_phy_proof',power_probe_mode in (3,4)),
        power_phy_proof_bytes=256 if power_probe_mode in (3,4) else 0,
        power_csi_proof=symbol('raw_power_csi_proof',power_probe_mode==5),
        power_csi_proof_bytes=128 if power_probe_mode==5 else 0,
        producer=symbol('raw_producer',False),producer_bytes=416,
        snapshot_address=0x343D0000,snapshot_capacity=20,snapshot_bytes=512,
        expected_flags=int(a.async_stop)|(int(a.line_stream)<<1)|(int(a.preinit)<<2)|
            (int(a.snapshot)<<3)|(int(a.poison)<<4)|(int(a.dma_sleep)<<5)|(int(a.whole_image_preerase)<<6)|(int(a.magic_format)<<7),
        phase_markers=PHASE_PROTOCOL,
        binary_bytes=len(code),binary_sha256=sha(code),
        base_receiver_sha256=BASE_RECEIVER,base_prefix_sha256=pm['stage1_raw_sha256'],
        flags=flags,size=size,capture_available_boundary=('experimental 64-line holdback, complete FRAME for tail'
            if a.line_stream else 'hardware-tested complete-frame boundary'),
        storage_overlap='SD init overlaps camera capture and guarded STOP',hardware_status='untested',
        source_hashes={f.name:sha(f.read_bytes()) for f in out.iterdir() if f.suffix.lower() in ('.c','.h','.s','.ld','.inc')})
    if late_meta:
        manifest['late_load']=late_meta
        manifest['immutable_ranges']=late_meta['immutable_ranges']
    if a.power_probe:
        manifest['phase_markers']=copy.deepcopy(PHASE_PROTOCOL)
        manifest['phase_markers']['events'].update({'11':'power_probe_hold_begin','12':'power_probe_hold_end'})
        manifest['storage_overlap']='Power probe: validated FRAME and sensor STOP, then 200 ms hold, then SD init/save'
    if a.sd_init_gap_ms:
        manifest['phase_markers']=copy.deepcopy(PHASE_PROTOCOL)
        manifest['phase_markers']['events'].update({'11':'sd_init_gap_begin','12':'sd_init_gap_end'})
        manifest['storage_overlap']='Diagnostic: validated FRAME and sensor STOP, then 200 ms CPU-awake gap, then SD init/save'
    if autostop_enabled:
        manifest['phase_markers']=copy.deepcopy(PHASE_PROTOCOL)
        manifest['phase_markers']['events']['11']='sensor_autonomous_standby_observed'
        manifest['storage_overlap']='Normal concurrent SD initialization/save; autonomous sensor standby observation and stable recheck after payload completion; no intentional gap'
    if dma_sleep_profile:
        manifest['dma_sleep_timebase']='1 ms SysTick; DWT intervals spanning WFI are active CPU cycles, not wall time'
        manifest['dma_sleep_selection']='Complete validated/stopped frame at transport entry: shallow WFI during IDMA; otherwise unchanged awake stream'
    if a.dma_sleep_probe:
        manifest['storage_overlap']='RAM-only idle-card WFI probe; intentional error terminal before any image write'
    if a.cycle_trace:
        manifest['cycle_trace']=dict(address=0x343FB000,words=256,schema=1,
            clock_hz=400000000,headers=['cycle_trace_events.h','cycle_trace_sd.h'],
            completion='awake terminal; no Standby entry timing')
    if a.gpio_hold:
        manifest['phase_markers']=copy.deepcopy(manifest['phase_markers'])
        manifest['phase_markers'].update(enabled=False, disabled_reason='PD12 is D8 HOLD',
            idle_level=None, pulse_high_cycles_per_id=None, nominal_high_us_per_id=None)
        manifest['gpio_hold']=True
        manifest['gpio_hold_contract']=gpio_hold_transform.contract(a.standby)
    if a.knob_controls:
        manifest['knob_controls']=knob_transform.contract(sha((out/'capture_controls.h').read_bytes()))
        manifest['exposure_control']='Latched knob; exposure_coarse=1428 is legacy builder default only'
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    if a.flash:
        pd=out/'staged'; pd.mkdir(); sources=[]
        for rel in pm['sources']:
            src=pbase/PureWindowsPath(rel).name; dst=pd/src.name
            if src.name=='stage1_sensor.c':
                sensor=sensor_source(src.read_text())
                if a.sensor_single_frame: sensor=sensor_autostop_transform.sensor_single(sensor)
                dst.write_text(sensor,newline='\n')
            else: dst.write_bytes(src.read_bytes())
            sources.append(dst)
        if a.error_blinks: sources.extend(error_build.prefix_sources(pd,HERE))
        if a.gpio_hold:
            error_path=pd/'error_signal.c'
            error_path.write_text(gpio_hold_transform.error_source(error_path.read_text()),newline='\n')
            sources.extend(gpio_hold_prefix.prepare(pd))
        pf=[local_flag(f) for f in pm['compile_flags'] if not f.startswith(('-DSTAGE2_BYTES=','-DSTAGE2_EXPECTED_CRC32='))]
        pf.insert(0,'-I'+str(pd))
        early_code=code[:late_meta['early_bytes']]
        if len(early_code)!=15804: raise ValueError('Prefix layout requires fixed v66c early load size')
        pf += [f'-DSTAGE2_BYTES={len(early_code)}U','-DSTAGE2_EXPECTED_CRC32=0x3e97c7f7U',
               f'-DRAW_PATTERN={int(a.pattern=="diagonal")}']
        if a.gpio_hold: pf.append('-DRAW_GPIO_HOLD=1')
        prefix,psize=compile_sources(pd,[s for s in sources if s.suffix.lower() in ('.c','.s')],pf,pd/'stage1.ld','stage1')
        hold_prefix_audit=gpio_hold_prefix.check(pd,prefix) if a.gpio_hold else None
        single_prefix_audit=single_frame_prefix.check(pd,prefix) if a.sensor_single_frame and not a.gpio_hold else None
        prefix,crc_relocation=relocate_prefix_crc(pd,prefix,0x3E97C7F7,zlib.crc32(early_code),a.sensor_single_frame,a.gpio_hold)
        original=(pbase/'stage1.bin').read_bytes()
        literals=(hold_prefix_audit['recovery_literal_offsets'] if a.gpio_hold else
            single_prefix_audit['recovery_literal_offsets'] if a.sensor_single_frame else
            error_build.check_prefix(pd,prefix,original,len(early_code),check_recovery_identity)
            if a.error_blinks else check_recovery_identity(pd,prefix,original,len(early_code)))
        if a.error_blinks:
            engine=error_build.audit_engine(pd)
            engine['sha256']=sha(prefix[error_build.ENTRY-0x34180400:error_build.ENTRY-0x34180400+error_build.COPY_BYTES])
            if (symbol('_error_runtime_start'),symbol('_error_runtime_end'))!=(error_build.RUNTIME_ENTRY,error_build.RUNTIME_ENTRY+error_build.COPY_BYTES):
                raise ValueError('Error runtime reservation moved')
            manifest['error_runtime_copy']=engine
            (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
        boot=make_image(prefix); assert len(boot)<=0x2000
        sector=bytearray(b'\xff'*65536); sector[:len(boot)]=boot; sector[0x2000:0x2000+len(code)]=code
        (pd/'stage1_boot.bin').write_bytes(boot); (pd/'stage2.bin').write_bytes(early_code)
        (pd/'stage2-full.bin').write_bytes(code)
        (pd/'capture_sector_0.bin').write_bytes(sector)
        pmanifest=copy.deepcopy(pm)
        for obsolete in ('capture_sd','low_power','status_leds','receiver_proof',
                         'receiver_byte_identical_to_v44','receiver_byte_identical_to_v45b'):
            pmanifest.pop(obsolete,None)
        pmanifest.update(stage1=inspect_image(boot),stage1_raw_bytes=len(prefix),stage1_raw_sha256=sha(prefix),
            stage2_bytes=len(early_code),stage2_crc32=hex(zlib.crc32(early_code)),stage2_sha256=sha(early_code),
            stage2_full_bytes=len(code),stage2_full_sha256=sha(code),late_load=late_meta,
            prefix_crc_relocation=crc_relocation,
            single_frame_prefix_audit=single_prefix_audit,
            stage2_build_manifest=str(out/'manifest.json'),
            stage2_manifest_sha256=sha((out/'manifest.json').read_bytes()),program_sha256=sha(sector),
            completion_policy='Standby after complete RAW slot' if a.standby else 'Awake RAW terminal park',
            frame_bytes=1909600,pixel_format='mipi_raw10_packed',bytes_per_pixel=1.25,
            sample_alignment='four MSB bytes plus packed low-two-bit byte',
            compile_flags=pf,size=psize,raw_slots=manifest,checked_recovery_literal_offsets=literals,
            hardware_status='untested')
        pmanifest['recovery_gpio']['receiver_unchanged']=False
        pmanifest['recovery_gpio']['receiver_comparison']='RAW integration; exact early recovery bytes preserved'
        if a.gpio_hold:
            pmanifest['gpio_hold_prefix_audit']=gpio_hold_prefix.check(pd,prefix)
            pmanifest['gpio_hold_source_audit']=gpio_hold_transform.audit_sources(out,a.standby)
            pmanifest['gpio_hold_binary_audit']=gpio_hold_transform.audit_binary(out,a.standby)
        write_manifest(pd,pmanifest,sources)
    print(json.dumps(manifest,indent=2))

if __name__=='__main__': main()
