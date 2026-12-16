"""Portable entry and exact verification of this camera's early UART park.

Importing this module does not enumerate devices or access hardware. Recovery
requires the existing reviewed FLASH guard; it cannot repair a missing guard or
corrupt boot header. The caller must establish stable power and completed
storage work before requesting a reset. No automatic retries are performed.

BREAK driving NRST is observed behavior of this prototype's ST-LINK firmware,
not a general UART feature. The byte train and a successful serial write alone
are not proof of entry: always call verify_park before loading a RAM helper.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import re
import struct
import threading
import time


VID, PID = 0x0483, 0x3754
PREFIX_ADDRESS = 0x34180400
STATUS_ADDRESS = 0x341F7000
VCP_ADDRESS = 0x341F7080
PARK_ADDRESS = 0x3418078C
FIELDS = (
    'magic schema words state reason pin nominal_hz settle_cycles '
    'begin_cycle sample_cycle elapsed_cycles polls idr moder pupdr '
    'ahb4enr demcr dwt_ctrl control ipsr primask dbgcr ap_unlock reserved'
).split()
VCP_FIELDS = (
    'magic schema words pin nominal_hz window_cycles baud min_low max_low '
    'min_high max_high required first_cycle last_cycle edges good_pulses '
    'bad_pulses max_train last_low last_high request request_cycle initial_level '
    'final_level source_bits polls reserved26 reserved27 reserved28 reserved29 '
    'reserved30 reserved31'
).split()

# Independently reviewed input tuples. A self-consistent profiles.json alone
# must never authorize a halt or flash operation. Adding an image needs review.
APPROVED = {
    'b1b032c7ae48e68a8942922b9a6a2d8e57983030a331b1d5b590c01ee3571c52': {
        'prefix_bytes': 7164,
        'sector0_sha256': '1a9278ab1733134a86e382af61b3a78627fe40d82e9e137dd33f2bfcf8de1197',
        'sector1_sha256': 'ed6d416974bf0801f1b1daa6e29520db06fa3294bb33060a9dfbc48b761fbc38',
    },
    'b866589cf472cac9820d961f3243cb8280759614826083757fae374ccee7e242': {
        'prefix_bytes': 7160,
        'sector0_sha256': '6ddf4499865264aec845150597aa6b8d44cb89e7d5e621dd324a0e1a9170b499',
        'sector1_sha256': '206da4c0a8bdcda6205d7ccdb3d9ac02548e9db6852b1fa47afa6327b76473d8',
    },
    # r2 with the exposure table rescaled to 1/1000-1/8 s; reviewed by byte diff against r2 (release/NOTES.md 2026-11-16).
    '0633756fc55b59263d4ff53847dee01a1497b96299ecb5fc6d17f36aef01c783': {
        'prefix_bytes': 7160,
        'sector0_sha256': 'dadacbe3f00aaccdbd2b3472c0fc576763262cf0e20fd4974f374dc003072595',
        'sector1_sha256': 'f07fa11316fbce5f2a842796f3cfe0e43cbc562113573ce95e28c4cffabf5506',
    },
    # The 1/8 s image with ASA fixed at 200; built with the release compiler, host-tested, not independently reviewed.
    '571ea294ccee7e1ceed509a742cf1bdeef09eae87eeecbdfd109975d3d9803fc': {
        'prefix_bytes': 7160,
        'sector0_sha256': '653b5b290c085c85f5b990e721a15fa0c4c0909ca0519d336458c8f7bdd7ed9b',
        'sector1_sha256': '5ac715acfe633cbef6cdc6dc396b077b041e377b5978315ef064e5ed70f72ea5',
    },
    # Exposure 1/6000-1/8 s with ASA fixed at 100. Recognised only so it can be replaced: the capture receiver rejects
    # every exposure under 1000 us (error 0x7D), so the fastest quarter of its dial cannot save a photo.
    'f9ded0b08a04d27d3e3f683010d767a410657c8e3bb817c9a16ca3af4c6b850a': {
        'prefix_bytes': 7160,
        'sector0_sha256': '32a29fb271bc1c71fb3bf239142cdfb2dc45c3912a276be846504266c7555e7a',
        'sector1_sha256': '26b3e31b3c4d4823001a6c4cf0b3390c7eca5b47d6c728166c92d22269d8baae',
    },
    # The 1/8 s image with ASA fixed at 100; built with the release compiler, host-tested, not independently reviewed.
    '55f693018dcc5fec816cd6d03b4fe42e9634ad20f6acbc13847f0af132866785': {
        'prefix_bytes': 7160,
        'sector0_sha256': '95c65f793f041ff182c7b68245e1a78fc1495e4f84f873d05bd4f368f47999c3',
        'sector1_sha256': '17b5381b46f17d92b0b8411260395aa752cf44870689737d563b7c550eb80062',
    },
    # Exposure 1/6000-1/8 s, ASA 100, with the capture receiver and USB app rebuilt on macOS for the 167 us floor.
    # Not independently reviewed; arm-time margin at the short end is unmeasured.
    '509fd7969951d893fd2bc7c30162b7b0dbf857f63c16dd747af0bb8c356fd2e5': {
        'prefix_bytes': 7160,
        'sector0_sha256': '98e1eb4ec591e2ea8994e46c3b916294f59638bfb39d146847c68d518f27c60d',
        'sector1_sha256': '27205e4ee5b22eac6ce9a2f8b7014af87244d2e4f4acd6ed7e51fad8e008fadf',
    },
    # Exposure 1/25000-1/8 s (39 us = 5 lines, UM2602 Table 38 minimum for fast-boot silicon), ASA 100.
    # Not independently reviewed; behaviour under 21 lines ("an extra delay is added once") is untested.
    '784fc2014b0d748d9075984c3ceb9f3d9366033787ee6b68e874bdd3114f6376': {
        'prefix_bytes': 7160,
        'sector0_sha256': 'b57a840d12214a415bd73fca88957b52c2468fb5062d69d49bf50003fcc70a21',
        'sector1_sha256': 'cb0d52eb2fafe9ccddd3f06ce8e3aad979464bb3b0563f2c49ad9acc29978c59',
    },
    # Same capture receiver as the entry above (1/25000-1/8 s, ASA 100); the USB app also writes the raw exposure
    # knob reading and its two references into each photo's comment. Not independently reviewed.
    'c1a5ba3f2462f787133759173d582110d00f2c11676074ac20b6501c814ab53e': {
        'prefix_bytes': 7152,
        'sector0_sha256': '82305fb37e2e14358e3608c24e7b5375f97a136cc1edaac257f2467878b5ed98',
        'sector1_sha256': 'e3e0906f7bc2cbc44a58e00271bb9ff8c4909b5c814b5170bc9da8f3dc0ca786',
    },
    # November 25 image plus post-save exposure feedback blinks (capture-raw runtime.c exposure_feedback).
    # Same USB app; capture receiver rebuilt. Not independently reviewed or bench-tested.
    '26ad5b25341d33f995825b2412693ecfdea8193105317c2f4b8c7d0e19410156': {
        'prefix_bytes': 7152,
        'sector0_sha256': '33dd10d35071cedee0e7b06a3abe1c9894ac4a68f47ed37333b38542d89692ad',
        'sector1_sha256': 'e3e0906f7bc2cbc44a58e00271bb9ff8c4909b5c814b5170bc9da8f3dc0ca786',
    },
    # Graded exposure feedback blinks (1-6 green, 1-3 blue). Same USB app. Not reviewed or bench-tested.
    'e383a2b0c0473d56d6b6a8cee15fd41f69d6426199508fe9a44be58cf0a9dd6e': {
        'prefix_bytes': 7152,
        'sector0_sha256': '550cecec4819652376268111bed27a8e9c78c4095496f6861debdfc6d499692e',
        'sector1_sha256': 'e3e0906f7bc2cbc44a58e00271bb9ff8c4909b5c814b5170bc9da8f3dc0ca786',
    },
    # Graded exposure blinks, fast timing. Same USB app. Not reviewed or bench-tested.
    '822067dce05689b18c292dd611ae3059b6cbf2a5278e105f6e62e50628547093': {
        'prefix_bytes': 7152,
        'sector0_sha256': '328574f2867657c2be1ff43c7635e78bbe90e1c5c046e02d34c29511ef8b7e60',
        'sector1_sha256': 'e3e0906f7bc2cbc44a58e00271bb9ff8c4909b5c814b5170bc9da8f3dc0ca786',
    },
    # exposure-fast capture plus the ASA wiper reading (asa_raw) in the photo comment; ASA stays fixed at 100.
    'ac9711887003a116f2ba2ea95cfab69d989974b15886bb11ccbf604a41676a8d': {
        'prefix_bytes': 7160,
        'sector0_sha256': '29cee4f46de1d9538bea75a5e7010882897f0c6cd45439fe20789616f32ac08d',
        'sector1_sha256': 'c9142ec29b0f6bfbf96b2cec19ff4957c7a0dba14db1727719c53eee1db4aa96',
    },
    # asa-reading plus the ASA knob selecting 100/200/400/800 again.
    'd316678a042d715687be2ec1b49caeced2a18375fc8a0828ecd4661cd125baa0': {
        'prefix_bytes': 7160,
        'sector0_sha256': '7be602f2a8f88dc88d10fcb2e7b604c47a2da4c6f7c4fe54240c5b7a467d53ba',
        'sector1_sha256': 'c585848ca8a5f7e6f8e163419d32a1cea2718b1f3f06526e0a9b66d57c8bd552',
    },
    # asa-knob with green-then-blue exposure blinks when a frame is both blown out and dark.
    '31613a3ab4eb1c07c7c884b99c6624109d96451de11b374194df574d00d842e3': {
        'prefix_bytes': 7160,
        'sector0_sha256': '92c4b1f0be7804ff30f1ac53fb68e1079f3854b4017d8785b2ddca7fdbde550d',
        'sector1_sha256': 'c585848ca8a5f7e6f8e163419d32a1cea2718b1f3f06526e0a9b66d57c8bd552',
    },
    # exposure-both plus LED dark while saving and one fast red error set (re-pinned error engine).
    '87eedeb12d15e6a008f98140537b458a3e8ae3e527dcace8ea5039a07135e7f1': {
        'prefix_bytes': 7160,
        'sector0_sha256': '6341a5ad4dc1a93ffa28a46e9d7f60ab144a39a8e21b80f1b0894ebea277837e',
        'sector1_sha256': 'c585848ca8a5f7e6f8e163419d32a1cea2718b1f3f06526e0a9b66d57c8bd552',
    },
    # fast-led plus exposure knob to 1/2 s with 2 s START/STOP deadlines.
    'b45f9c010eb786c040e5ba3dca0f37a7d433d75c7d2d344efaf33a2df54a9473': {
        'prefix_bytes': 7160,
        'sector0_sha256': '37edb333f666b4586367992571edb41ac2deb8f825d166c92d225a45cabc2b12',
        'sector1_sha256': '2ca2f06b59f8ee3bf66a97761c75c2d49941d940e7c82d9a1a18f583b796c825',
    },
    # half-second plus green/blue exposure blinks lit together and no green save light.
    '56a84d35385e4e9585577fa1df1168837a20dfa808804d01d18939de7d662ecf': {
        'prefix_bytes': 7160,
        'sector0_sha256': 'd58b3281f717b86520d99102282ebe1d88f1f2923623ef798ee12fd097316995',
        'sector1_sha256': '2ca2f06b59f8ee3bf66a97761c75c2d49941d940e7c82d9a1a18f583b796c825',
    },
    # led-mix with the exposure knob capped at 240 ms (frame under 32768 lines).
    'c2391f0210cf49fc671f984c7b25e03a6e1947b14e34df74f75ad502f81a03ef': {
        'prefix_bytes': 7160,
        'sector0_sha256': 'e67ac451164dffa9fbaf01a8cd38746c6f0fdf5aff806d4b6e9f104de1bc2f7d',
        'sector1_sha256': '0c83f1f8bc2ad3d571f8172b0194f1c1f499a5bd10a793a0416b29e324835c0d',
    },    # quarter-second plus a green+blue blink for a good exposure.
    '16c249677cec8703aff4872380868ea6d5962348392dd695e0b391ba973af8c0': {
        'prefix_bytes': 7160,
        'sector0_sha256': '791ac5e76404de5d6035b7b9c16c1af452970d25c85f0ab217437d8471333a57',
        'sector1_sha256': 'd5e55489dfd3774b27fd8e65eb777ea74d55981d87ec06d471b3a73e7719ad5c',
    },
    # blink-good plus the S-curve exposure knob and up to 10 faster exposure blinks.
    '07b815794b4df87e33263c5e7e3e6291bd11dc0cb6bb5138c24d720390362d9f': {
        'prefix_bytes': 7160,
        'sector0_sha256': '378630ed76ce16a9cee5b0b830716d3b55c086bf95f9c9210a838b8b9e3c1701',
        'sector1_sha256': '5ccfc849c6d390223d1505e0bec943fc9f23482bd5741b8f9251d281d9a0525d',
    },
    # scurve with the exposure blinks started during the save.
    '70d770dda40e14796056d034caa5273ffe667dbfa47fa342dbb91964819975a0': {
        'prefix_bytes': 7160,
        'sector0_sha256': '25e56b7784ba4f8a7797ed93591a8a41d6fea4f02ff778e1b83745a1740de8ab',
        'sector1_sha256': '5ccfc849c6d390223d1505e0bec943fc9f23482bd5741b8f9251d281d9a0525d',
    },
    # early-blink plus one red blink when the save is complete.
    '56745b9ebdfe862e0a2ffaaadd0a2dc8eff1482dd1cee924a8181b8e99ce02b2': {
        'prefix_bytes': 7160,
        'sector0_sha256': '71497e098f1d6c1c1210ee1592bb7e1b9ce16be0d3cdf57f365af7b716b53d3c',
        'sector1_sha256': '5ccfc849c6d390223d1505e0bec943fc9f23482bd5741b8f9251d281d9a0525d',
    },
    # red-done with the exposure grades moved to 5-80 % of the frame.
    '1204e076ac18e81ad133aee4b51007e7d63ab42e16ec98c3862197c1165f3f5d': {
        'prefix_bytes': 7160,
        'sector0_sha256': '53762b1bf6f4b7eb7885fca1c1feccf4b40f69b91f241348464ef9af6d976db3',
        'sector1_sha256': '5ccfc849c6d390223d1505e0bec943fc9f23482bd5741b8f9251d281d9a0525d',
    },
    # grade5 with shutter speed and ISO as EXIF fields in exported photos (USB app only).
    '00874bd42192e80a6b021b4f464da660ecc6f7acb27e8d48462fb26e9384f932': {
        'prefix_bytes': 7160,
        'sector0_sha256': '98640ad1b7a0ef95c71240e80045efab9f5b22bab1050ec87be0666451778375',
        'sector1_sha256': '6d0042d4d0cc9ec3f9deee5beb83523ade1918e73ac9f78b01efba0238265931',
    },
    # exif with ASA locked at 100 while the ASA wheel's ground is disconnected.
    'fe1a5110b0a665a2c0228eacc7681afd1433fed40bc4b873344e732fe66b123c': {
        'prefix_bytes': 7160,
        'sector0_sha256': '57d4a7fb0b4e7639179e5471221c6b44adc6616d7464901629ae5e40fd49b590',
        'sector1_sha256': 'd55d278267f2e101e064d43662ce9f09d75faecd24d3a7ea23fe0257cfaaa5b0',
    },
    # iso100 with the shutter wheel in third stops, equally spaced.
    '23364048b9f692483df1356576a2c8b7c293326b1d0dc1e6aca46b34fa7ef8c4': {
        'prefix_bytes': 7152,
        'sector0_sha256': 'aad9080074f1b6b104d26e87ae137abba4a56ff66beaaa15eae19efaa74a5f68',
        'sector1_sha256': '01de78ff10e8f28bc822e1b80b235a37e5e05fcfd30e808c8c0a3db5ee742f4a',
    },
    # thirdstop with the wheel on the standard speeds and the USB app naming them 1/N.
    'c04d8aa13ffcce00f93853bd670a886256e3d4aa06f28e4c2c1d6a1b4c55bdfb': {
        'prefix_bytes': 7160,
        'sector0_sha256': '36934dc7e8ba1f3f4f1595656a58509def6e91fc76cef6409d510004729c9e21',
        'sector1_sha256': '4cb0ea4722fc23b43e75388ae2ddd1584e065480268270730ba929ac2e664361',
    },
    # standard-speeds with the USB app subtracting black and applying gamma 1/2.2.
    '55f2454fe473da0292b0bd0e2be5d26b8d45154c6df2493ee2a78824ab47f0c8': {
        'prefix_bytes': 7160,
        'sector0_sha256': 'd8caa246d878b650eb0a3a4837750e0d70c6cf2b0e24e39893bc2077e0671e78',
        'sector1_sha256': '468ff8fd4967e2bc6701948189981222ca90d06e3f0599138925904ed7dc0df3',
    },
    # tone with the exposure blinks stricter on blown-out areas and easier on dark ones.
    '03969119425b13efe867b395d8ae7cae8b90fe2e85ea78efc133ef28d18d4bec': {
        'prefix_bytes': 7160,
        'sector0_sha256': 'eabcc714a072cd62632cde570e9be112534ceeb0f7cf9c1c280b6a156b1f363c',
        'sector1_sha256': '468ff8fd4967e2bc6701948189981222ca90d06e3f0599138925904ed7dc0df3',
    },
}


def discover_serial_ports(ports=None):
    """List only this ST-LINK V3EC's VID/PID; no serial port is opened."""
    if ports is None:
        from serial.tools import list_ports
        ports = list_ports.comports()
    return [p for p in ports if p.vid == VID and p.pid == PID]


def select_serial_port(serial_number, explicit_port=None, ports=None):
    """Bind the UART to the full serial of the selected ST-LINK debugger.

    Prefer macOS callout devices when a driver exposes both cu/tty aliases.
    An explicit port does not waive USB identity or ambiguity checks.
    """
    if not isinstance(serial_number, str) or not serial_number:
        raise ValueError('A full ST-LINK serial number is required')
    candidates = [p for p in discover_serial_ports(ports)
                  if p.serial_number == serial_number]
    if explicit_port is not None:
        candidates = [p for p in candidates if p.device == str(explicit_port)]
    else:
        # Discard only an actual tty alias of a matching cu device, not an
        # unrelated second serial interface belonging to the same debugger.
        devices = {p.device for p in candidates}
        candidates = [p for p in candidates
                      if not (p.device.startswith('/dev/tty.') and
                              '/dev/cu.' + p.device[len('/dev/tty.'):] in devices)]
    if len(candidates) != 1:
        raise RuntimeError('Expected one matching ST-LINK UART; found '
                           f'{len(candidates)}. Select its exact port/serial.')
    return candidates[0].device


def _serial(port):
    import serial
    uart = serial.Serial()
    uart.port = str(port)
    uart.baudrate = 1_000_000
    uart.bytesize = serial.EIGHTBITS
    uart.parity = serial.PARITY_NONE
    uart.stopbits = serial.STOPBITS_ONE
    uart.timeout = 0.5
    uart.write_timeout = 2
    uart.rts = False
    uart.dtr = False
    uart.xonxoff = uart.rtscts = uart.dsrdtr = False
    return uart


def _close_serial(uart, log, worker=None):
    """Release reset and close even after a partial send or host exception."""
    failures = []
    if uart.is_open:
        # Do not send a CDC BREAK control request for the power-on-only path.
        # pyserial tracks its requested BREAK state; if asserting it failed
        # partway, that state is still True and cleanup attempts release.
        actions = []
        if uart.break_condition:
            actions.append(lambda: setattr(uart, 'break_condition', False))
        actions.append(uart.cancel_write)
        for action in actions:
            try:
                action()
            except Exception as exc:
                failures.append(repr(exc))
        if worker is not None:
            worker.join(3)
            if worker.is_alive():
                failures.append('UART sender did not stop after cancellation')
        for action in (uart.reset_output_buffer, uart.close):
            try:
                action()
            except Exception as exc:
                failures.append(repr(exc))
    log('uart_closed', cleanup_errors=failures)
    if failures:
        raise RuntimeError('UART cleanup failed; reset/port state needs checking: '
                           + '; '.join(failures))


class RecoveryStream:
    """Keep C0 data queued while the operator powers the target on.

    Opening this context sends no BREAK or reset. check() surfaces sender
    failures/deadline expiry while the caller polls exact recovery evidence.
    Exit this context before starting any flash operation. It owns only the
    selected serial port, not target power or the debugger transport.
    """
    def __init__(self, port, log, max_duration=120):
        if not math.isfinite(max_duration) or max_duration <= 0:
            raise ValueError('Recovery stream duration must be positive and finite')
        self.port, self.log, self.max_duration = port, log, max_duration
        self.uart = None
        self.worker = None
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._error = None
        self._expired = False
        self._closed = False
        self.bytes_written = 0

    def __enter__(self):
        if self.uart is not None:
            raise RuntimeError('A recovery stream cannot be opened twice')
        self.uart = _serial(self.port)
        try:
            self.uart.open()
            self.deadline = time.monotonic() + self.max_duration
            self.log('uart_power_on_stream_started', port=str(self.port),
                     baud=1_000_000, pattern='c0', reset_sent=False,
                     max_duration=self.max_duration)
            self.worker = threading.Thread(target=self._send,
                                           name='camera-power-on-uart', daemon=True)
            self.worker.start()
            if not self._ready.wait(3):
                raise TimeoutError('Initial UART recovery train was not queued within 3 seconds')
            self.check()
            self.log('uart_power_on_stream_armed', bytes_written=self.bytes_written,
                     reset_sent=False)
            return self
        except BaseException:
            self._stop.set()
            try:
                _close_serial(self.uart, self.log, self.worker)
            finally:
                self._closed = True
            raise

    def _send(self):
        try:
            while not self._stop.is_set():
                if time.monotonic() >= self.deadline:
                    self._expired = True
                    return
                count = self.uart.write(b'\xc0' * 32768)
                self.bytes_written += count or 0
                if self._stop.is_set():
                    return  # cancel_write can intentionally return a short send
                if count != 32768:
                    raise RuntimeError(f'Partial UART write: {count} of 32768 bytes')
                # A successful OS/USB queue write is stronger than thread
                # startup, but is still not proof of the physical waveform.
                self._ready.set()
        except Exception as exc:
            if not self._stop.is_set():
                self._error = exc
        finally:
            # Wake __enter__ immediately on error/expiry as well as success;
            # its check() distinguishes those outcomes before claiming armed.
            self._ready.set()

    def check(self):
        if self.uart is None or self.worker is None or self._closed:
            raise RuntimeError('Recovery stream is not open')
        if self._error is not None:
            raise RuntimeError('UART recovery stream failed') from self._error
        if self._expired or time.monotonic() >= self.deadline:
            raise TimeoutError('Recovery power-on window expired; no reset was sent')
        if not self.worker.is_alive() and not self._stop.is_set():
            raise RuntimeError('UART recovery stream stopped unexpectedly')

    def __exit__(self, exc_type, exc, traceback):
        self._stop.set()
        try:
            _close_serial(self.uart, self.log, self.worker)
        finally:
            self._closed = True
        self.log('uart_power_on_stream_stopped', bytes_written=self.bytes_written,
                 reset_sent=False)
        return False


def request_recovery(port, log, wait_for_power=0):
    """Send one measured C0/BREAK request; verification is a separate step.

    Uses a queued 32768-byte train so UART data spans the BREAK-controlled
    reset release. No reset, helper reload or write retry follows failure.
    """
    if not math.isfinite(wait_for_power) or wait_for_power < 0:
        raise ValueError('Power-on wait must be nonnegative and finite')
    if wait_for_power:
        with RecoveryStream(port, log, max_duration=wait_for_power + 1) as stream:
            deadline = time.monotonic() + wait_for_power
            while time.monotonic() < deadline:
                stream.check()
                time.sleep(min(0.05, max(0, deadline - time.monotonic())))
            stream.check()
            log('uart_power_on_wait_complete', bytes_written=stream.bytes_written,
                seconds=wait_for_power, reset_sent=False)
        return
    uart = _serial(port)
    result = {}
    worker = None

    def send():
        try:
            result['written'] = uart.write(b'\xc0' * 32768)
        except Exception as exc:
            result['error'] = repr(exc)

    try:
        uart.open()
        log('uart_opened', port=str(port), baud=1_000_000, pattern='c0')
        time.sleep(0.3)
        worker = threading.Thread(target=send, name='camera-recovery-uart', daemon=True)
        worker.start()
        time.sleep(0.023)
        if 'error' in result or ('written' in result and result['written'] != 32768):
            raise RuntimeError(f'UART stimulus failed before reset: {result}')
        uart.break_condition = True
        log('break_on')
        time.sleep(0.1)
        uart.break_condition = False
        log('break_off')
        worker.join(3)
        if worker.is_alive() or result.get('written') != 32768 or 'error' in result:
            raise RuntimeError(f'Incomplete UART recovery stimulus: {result}')
        time.sleep(0.75)
        log('uart_stimulus_complete', **result)
    finally:
        _close_serial(uart, log, worker)


def normal_reset(port, log):
    """Release a powered normal reset, without sending recovery bytes.

    Caller must first prove all NOR/SD work complete. This does not switch power
    and can start a photo capture when target USB VBUS is absent.
    """
    uart = _serial(port)
    try:
        uart.open()
        uart.reset_output_buffer()
        log('uart_opened_no_recovery_train', port=str(port))
        uart.break_condition = True
        log('break_on')
        time.sleep(0.1)
        uart.break_condition = False
        log('break_off_normal_reset_release')
    finally:
        _close_serial(uart, log)


def load_profiles(profiles_dir):
    """Validate offline metadata and exact prefix bytes before any transport."""
    root = Path(profiles_dir).resolve()
    document = json.loads((root / 'profiles.json').read_text(encoding='utf-8'))
    if document.get('schema') != 1 or not isinstance(document.get('profiles'), list):
        raise ValueError('Unsupported recovery profiles schema')
    profiles = document['profiles']
    if not profiles:
        raise ValueError('No reviewed recovery profiles supplied')
    seen_ids, seen_hashes = set(), set()
    result = []
    for profile in profiles:
        if not isinstance(profile, dict):
            raise ValueError('Malformed recovery profile')
        identity = profile.get('id')
        digest = profile.get('prefix_sha256')
        approved = APPROVED.get(digest)
        if (not isinstance(identity, str) or not identity or identity in seen_ids or
                digest in seen_hashes or approved is None or
                any(profile.get(k) != v for k, v in approved.items())):
            raise ValueError('Recovery profile is not an exact reviewed image')
        filename = profile.get('prefix_file')
        if not isinstance(filename, str) or Path(filename).is_absolute():
            raise ValueError('Recovery prefix path must be relative to profiles')
        path = (root / filename).resolve()
        try:
            path.relative_to(root)
        except ValueError as exc:
            raise ValueError('Recovery prefix escapes the profiles directory') from exc
        code = path.read_bytes()
        if (len(code) != approved['prefix_bytes'] or
                hashlib.sha256(code).hexdigest() != digest or
                code[PARK_ADDRESS-PREFIX_ADDRESS:PARK_ADDRESS-PREFIX_ADDRESS+2] != b'\xfe\xe7'):
            raise ValueError('Recovery prefix bytes differ from the reviewed image')
        seen_ids.add(identity)
        seen_hashes.add(digest)
        result.append((dict(profile), code))
    return result


def validate_status(words):
    if len(words) != len(FIELDS):
        raise ValueError('Incomplete recovery status')
    s = dict(zip(FIELDS, words))
    expected = dict(magic=0x52475031, schema=1, words=24, state=3, reason=1,
                    pin=0x40001, nominal_hz=400000000, settle_cycles=40000,
                    control=0, ipsr=0, primask=1, dbgcr=0xB451B400, ap_unlock=0xB4)
    if any(s[k] != v for k, v in expected.items()):
        raise ValueError('Not a requested early recovery park')
    if (s['moder'] & 12 or s['pupdr'] & 12 != 4 or
            s['elapsed_cycles'] < 40000 or not 0 <= s['polls'] < 100000 or
            (s['sample_cycle']-s['begin_cycle']) & 0xFFFFFFFF != s['elapsed_cycles'] or
            not s['ahb4enr'] & (1 << 4) or not s['demcr'] & (1 << 24) or
            not s['dwt_ctrl'] & 1 or s['dwt_ctrl'] & (1 << 25)):
        raise ValueError('Pin, settling, or timer evidence is inconsistent')
    if (s['reserved'] not in (1, 2, 3) or
            bool(s['reserved'] & 1) != (not bool(s['idr'] & 2)) or
            s['moder'] & 0x3000 or s['pupdr'] & 0x3000 != 0x1000):
        raise ValueError('PE1/PE6 source or GPIO configuration is inconsistent')
    return s


def validate_vcp_status(words, guard):
    if len(words) != len(VCP_FIELDS):
        raise ValueError('Incomplete VCP proof')
    s = dict(zip(VCP_FIELDS, words))
    expected = dict(magic=0x56504331, schema=1, words=32, pin=0x40006,
                    nominal_hz=400000000, window_cycles=40000, baud=1000000,
                    min_low=2400, max_low=5200, min_high=100, max_high=1600,
                    required=3, last_cycle=guard['sample_cycle'],
                    source_bits=guard['reserved'], polls=guard['polls'],
                    final_level=int(bool(guard['idr'] & 64)))
    if (any(s[k] != v for k, v in expected.items()) or
            any(s[f'reserved{i}'] for i in range(26, 32)) or
            s['initial_level'] not in (0, 1) or
            s['request'] != int(bool(guard['reserved'] & 2)) or
            s['good_pulses'] + s['bad_pulses'] > s['edges'] // 2 or
            s['max_train'] > s['good_pulses'] or s['edges'] > s['polls']):
        raise ValueError('VCP proof disagrees with the requested park')
    first = (s['first_cycle'] - guard['begin_cycle']) & 0xFFFFFFFF
    if first > guard['elapsed_cycles']:
        raise ValueError('VCP observation starts outside the guard interval')
    if s['request']:
        request = (s['request_cycle'] - guard['begin_cycle']) & 0xFFFFFFFF
        if (s['max_train'] < 3 or s['good_pulses'] < 3 or s['edges'] < 6 or
                not first < request < 40000 or request - first < 7400):
            raise ValueError('No qualified pulse train within the startup deadline')
    elif s['request_cycle'] or s['max_train'] >= 3:
        raise ValueError('VCP request flag disagrees with pulse evidence')
    return s


def validate_context(context, ccr, fpccr):
    if (context.get('PC') != PARK_ADDRESS or context.get('CONTROL') != 0 or
            context.get('PRIMASK') != 1 or context.get('FAULTMASK') != 0 or
            context.get('XPSR', 511) & 511 or
            not context.get('XPSR', 0) & (1 << 24) or
            ccr & 0x30000 or fpccr & 1):
        raise ValueError('Not the reviewed awake, uncached, integer-only recovery context')


def verify_park(transport, profiles_dir):
    """Identify an exact reviewed prefix and prove its early maintenance state.

    No RAM writes, reset, power changes, standard external loader or NOR
    commands occur here. The halt is issued only after prefix/status checks.
    Return identifies the prefix; caller must separately read and compare both
    complete NOR sectors before programming. RAM prefix proof is not that proof.
    """
    profiles = load_profiles(profiles_dir)

    def words(address, count, label):
        data = transport.upload(address, count * 4, label)
        if len(data) != count * 4:
            raise ValueError(f'Incomplete {label}')
        return struct.unpack('<' + 'I' * count, data)

    status = validate_status(words(STATUS_ADDRESS, 24, 'recovery-status'))
    vcp = validate_vcp_status(words(VCP_ADDRESS, 32, 'vcp-status'), status)
    # This installer enters through UART, so require that source even if a
    # separately asserted PE1 pin could also select the same reviewed park.
    if not vcp['request']:
        raise ValueError('No observed UART recovery request; no halt authorized')
    maximum = max(len(code) for _, code in profiles)
    live = transport.upload(PREFIX_ADDRESS, maximum, 'live-prefix')
    if len(live) != maximum:
        raise ValueError('Incomplete live prefix')
    matches = [(p, code) for p, code in profiles if live[:len(code)] == code]
    if len(matches) != 1:
        raise ValueError('Live prefix is not one reviewed image; no halt authorized')
    profile, _ = matches[0]
    text = transport.call('-halt', '-coreReg')
    context = {key: int(value, 16) for key, value in re.findall(
        r'^\s*(PC|XPSR|CONTROL|PRIMASK|FAULTMASK)\s*=\s*0x([0-9A-Fa-f]+)',
        text, re.M)}
    ccr = words(0xE000ED14, 1, 'ccr')[0]
    fpccr = words(0xE000EF34, 1, 'fpccr')[0]
    validate_context(context, ccr, fpccr)
    enabled = words(0x56028260, 1, 'ahb5enr')[0]
    reset = words(0x56028220, 1, 'ahb5rstr')[0]
    if enabled & 0x2020 != 0x2020 or reset & 0x2020:
        raise ValueError('Do not read unclocked or reset XSPI/XSPIM')
    sr = words(0x58025020, 1, 'xspi-sr')[0]
    if sr & 0x7F20:
        raise ValueError('XSPI controller is not idle with empty FIFO')
    after = validate_status(words(STATUS_ADDRESS, 24, 'recovery-status-rechecked'))
    if after != status:
        raise ValueError('Recovery status changed while validating park')
    vcp_after = validate_vcp_status(words(VCP_ADDRESS, 32, 'vcp-status-rechecked'), after)
    if vcp_after != vcp:
        raise ValueError('VCP proof changed while validating park')
    transport.log('recovery_verified', profile=profile['id'],
                  prefix_sha256=profile['prefix_sha256'], status=status,
                  vcp_status=vcp, context=context, ccr=ccr, fpccr=fpccr,
                  xspi_sr=sr, persistent_halt_after_disconnect=False)
    return profile
