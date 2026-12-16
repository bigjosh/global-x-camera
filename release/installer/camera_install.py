#!/usr/bin/env python3
"""Guided, no-jumper installer for the pinned r2 camera firmware.

Default execution is interactive. --check is entirely offline. Target access
starts only after the cabling/idle acknowledgement. No power-switch API,
standard external loader, OTP change, SD command, or automatic write retry.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"
TARGETS = {  # tag: (assets folder, sector hashes, prefix hash recovery reports once installed)
    "knobs-2026-11-14-r2": ("firmware", (
        "6ddf4499865264aec845150597aa6b8d44cb89e7d5e621dd324a0e1a9170b499",
        "206da4c0a8bdcda6205d7ccdb3d9ac02548e9db6852b1fa47afa6327b76473d8",
    ), "b866589cf472cac9820d961f3243cb8280759614826083757fae374ccee7e242"),
    "eighth-second-2026-11-16": ("firmware-eighth-second", (
        "dadacbe3f00aaccdbd2b3472c0fc576763262cf0e20fd4974f374dc003072595",
        "f07fa11316fbce5f2a842796f3cfe0e43cbc562113573ce95e28c4cffabf5506",
    ), "0633756fc55b59263d4ff53847dee01a1497b96299ecb5fc6d17f36aef01c783"),
    "asa200-eighth-second-2026-11-16": ("firmware-asa200", (
        "653b5b290c085c85f5b990e721a15fa0c4c0909ca0519d336458c8f7bdd7ed9b",
        "5ac715acfe633cbef6cdc6dc396b077b041e377b5978315ef064e5ed70f72ea5",
    ), "571ea294ccee7e1ceed509a742cf1bdeef09eae87eeecbdfd109975d3d9803fc"),
    "asa100-eighth-second-2026-11-21": ("firmware-asa100", (
        "95c65f793f041ff182c7b68245e1a78fc1495e4f84f873d05bd4f368f47999c3",
        "17b5381b46f17d92b0b8411260395aa752cf44870689737d563b7c550eb80062",
    ), "55f693018dcc5fec816cd6d03b4fe42e9634ad20f6acbc13847f0af132866785"),
    "sixthousandth-asa100-2026-11-21": ("firmware-sixthousandth-asa100", (
        "98e1eb4ec591e2ea8994e46c3b916294f59638bfb39d146847c68d518f27c60d",
        "27205e4ee5b22eac6ce9a2f8b7014af87244d2e4f4acd6ed7e51fad8e008fadf",
    ), "509fd7969951d893fd2bc7c30162b7b0dbf857f63c16dd747af0bb8c356fd2e5"),
    "twentyfivethousandth-asa100-2026-11-21": ("firmware-twentyfivethousandth-asa100", (
        "b57a840d12214a415bd73fca88957b52c2468fb5062d69d49bf50003fcc70a21",
        "cb0d52eb2fafe9ccddd3f06ce8e3aad979464bb3b0563f2c49ad9acc29978c59",
    ), "784fc2014b0d748d9075984c3ceb9f3d9366033787ee6b68e874bdd3114f6376"),
    "knob-reading-asa100-2026-11-25": ("firmware-knob-reading-asa100", (
        "82305fb37e2e14358e3608c24e7b5375f97a136cc1edaac257f2467878b5ed98",
        "e3e0906f7bc2cbc44a58e00271bb9ff8c4909b5c814b5170bc9da8f3dc0ca786",
    ), "c1a5ba3f2462f787133759173d582110d00f2c11676074ac20b6501c814ab53e"),
    "exposure-feedback-2026-11-28": ("firmware-exposure-feedback", (
        "33dd10d35071cedee0e7b06a3abe1c9894ac4a68f47ed37333b38542d89692ad",
        "e3e0906f7bc2cbc44a58e00271bb9ff8c4909b5c814b5170bc9da8f3dc0ca786",
    ), "26ad5b25341d33f995825b2412693ecfdea8193105317c2f4b8c7d0e19410156"),
    "exposure-levels-2026-11-28": ("firmware-exposure-levels", (
        "550cecec4819652376268111bed27a8e9c78c4095496f6861debdfc6d499692e",
        "e3e0906f7bc2cbc44a58e00271bb9ff8c4909b5c814b5170bc9da8f3dc0ca786",
    ), "e383a2b0c0473d56d6b6a8cee15fd41f69d6426199508fe9a44be58cf0a9dd6e"),
    "exposure-fast-2026-11-28": ("firmware-exposure-fast", (
        "328574f2867657c2be1ff43c7635e78bbe90e1c5c046e02d34c29511ef8b7e60",
        "e3e0906f7bc2cbc44a58e00271bb9ff8c4909b5c814b5170bc9da8f3dc0ca786",
    ), "822067dce05689b18c292dd611ae3059b6cbf2a5278e105f6e62e50628547093"),
    "asa-reading-2026-11-28": ("firmware-asa-reading", (
        "29cee4f46de1d9538bea75a5e7010882897f0c6cd45439fe20789616f32ac08d",
        "c9142ec29b0f6bfbf96b2cec19ff4957c7a0dba14db1727719c53eee1db4aa96",
    ), "ac9711887003a116f2ba2ea95cfab69d989974b15886bb11ccbf604a41676a8d"),
    "asa-knob-2026-11-28": ("firmware-asa-knob", (
        "7be602f2a8f88dc88d10fcb2e7b604c47a2da4c6f7c4fe54240c5b7a467d53ba",
        "c585848ca8a5f7e6f8e163419d32a1cea2718b1f3f06526e0a9b66d57c8bd552",
    ), "d316678a042d715687be2ec1b49caeced2a18375fc8a0828ecd4661cd125baa0"),
    "exposure-both-2026-11-29": ("firmware-exposure-both", (
        "92c4b1f0be7804ff30f1ac53fb68e1079f3854b4017d8785b2ddca7fdbde550d",
        "c585848ca8a5f7e6f8e163419d32a1cea2718b1f3f06526e0a9b66d57c8bd552",
    ), "31613a3ab4eb1c07c7c884b99c6624109d96451de11b374194df574d00d842e3"),
    "fast-led-2026-11-29": ("firmware-fast-led", (
        "6341a5ad4dc1a93ffa28a46e9d7f60ab144a39a8e21b80f1b0894ebea277837e",
        "c585848ca8a5f7e6f8e163419d32a1cea2718b1f3f06526e0a9b66d57c8bd552",
    ), "87eedeb12d15e6a008f98140537b458a3e8ae3e527dcace8ea5039a07135e7f1"),
    "half-second-2026-11-29": ("firmware-half-second", (
        "37edb333f666b4586367992571edb41ac2deb8f825d166c92d225a45cabc2b12",
        "2ca2f06b59f8ee3bf66a97761c75c2d49941d940e7c82d9a1a18f583b796c825",
    ), "b45f9c010eb786c040e5ba3dca0f37a7d433d75c7d2d344efaf33a2df54a9473"),
    "led-mix-2026-11-29": ("firmware-led-mix", (
        "d58b3281f717b86520d99102282ebe1d88f1f2923623ef798ee12fd097316995",
        "2ca2f06b59f8ee3bf66a97761c75c2d49941d940e7c82d9a1a18f583b796c825",
    ), "56a84d35385e4e9585577fa1df1168837a20dfa808804d01d18939de7d662ecf"),
    "quarter-second-2026-11-29": ("firmware-quarter-second", (
        "e67ac451164dffa9fbaf01a8cd38746c6f0fdf5aff806d4b6e9f104de1bc2f7d",
        "0c83f1f8bc2ad3d571f8172b0194f1c1f499a5bd10a793a0416b29e324835c0d",
    ), "c2391f0210cf49fc671f984c7b25e03a6e1947b14e34df74f75ad502f81a03ef"),    "blink-good-2026-11-30": ("firmware-blink-good", (
        "791ac5e76404de5d6035b7b9c16c1af452970d25c85f0ab217437d8471333a57",
        "d5e55489dfd3774b27fd8e65eb777ea74d55981d87ec06d471b3a73e7719ad5c",
    ), "16c249677cec8703aff4872380868ea6d5962348392dd695e0b391ba973af8c0"),
    "scurve-2026-12-04": ("firmware-scurve", (
        "378630ed76ce16a9cee5b0b830716d3b55c086bf95f9c9210a838b8b9e3c1701",
        "5ccfc849c6d390223d1505e0bec943fc9f23482bd5741b8f9251d281d9a0525d",
    ), "07b815794b4df87e33263c5e7e3e6291bd11dc0cb6bb5138c24d720390362d9f"),
    "early-blink-2026-12-04": ("firmware-early-blink", (
        "25e56b7784ba4f8a7797ed93591a8a41d6fea4f02ff778e1b83745a1740de8ab",
        "5ccfc849c6d390223d1505e0bec943fc9f23482bd5741b8f9251d281d9a0525d",
    ), "70d770dda40e14796056d034caa5273ffe667dbfa47fa342dbb91964819975a0"),
    "red-done-2026-12-04": ("firmware-red-done", (
        "71497e098f1d6c1c1210ee1592bb7e1b9ce16be0d3cdf57f365af7b716b53d3c",
        "5ccfc849c6d390223d1505e0bec943fc9f23482bd5741b8f9251d281d9a0525d",
    ), "56745b9ebdfe862e0a2ffaaadd0a2dc8eff1482dd1cee924a8181b8e99ce02b2"),
    "grade5-2026-12-04": ("firmware-grade5", (
        "53762b1bf6f4b7eb7885fca1c1feccf4b40f69b91f241348464ef9af6d976db3",
        "5ccfc849c6d390223d1505e0bec943fc9f23482bd5741b8f9251d281d9a0525d",
    ), "1204e076ac18e81ad133aee4b51007e7d63ab42e16ec98c3862197c1165f3f5d"),
    "exif-2026-12-15": ("firmware-exif", (
        "98640ad1b7a0ef95c71240e80045efab9f5b22bab1050ec87be0666451778375",
        "6d0042d4d0cc9ec3f9deee5beb83523ade1918e73ac9f78b01efba0238265931",
    ), "00874bd42192e80a6b021b4f464da660ecc6f7acb27e8d48462fb26e9384f932"),
    "iso100-2026-12-15": ("firmware-iso100", (
        "57d4a7fb0b4e7639179e5471221c6b44adc6616d7464901629ae5e40fd49b590",
        "d55d278267f2e101e064d43662ce9f09d75faecd24d3a7ea23fe0257cfaaa5b0",
    ), "fe1a5110b0a665a2c0228eacc7681afd1433fed40bc4b873344e732fe66b123c"),
    "thirdstop-2026-12-15": ("firmware-thirdstop", (
        "aad9080074f1b6b104d26e87ae137abba4a56ff66beaaa15eae19efaa74a5f68",
        "01de78ff10e8f28bc822e1b80b235a37e5e05fcfd30e808c8c0a3db5ee742f4a",
    ), "23364048b9f692483df1356576a2c8b7c293326b1d0dc1e6aca46b34fa7ef8c4"),
    "standard-speeds-2026-12-15": ("firmware-standard", (
        "36934dc7e8ba1f3f4f1595656a58509def6e91fc76cef6409d510004729c9e21",
        "4cb0ea4722fc23b43e75388ae2ddd1584e065480268270730ba929ac2e664361",
    ), "c04d8aa13ffcce00f93853bd670a886256e3d4aa06f28e4c2c1d6a1b4c55bdfb"),
    "tone-2026-12-16": ("firmware-tone", (
        "d8caa246d878b650eb0a3a4837750e0d70c6cf2b0e24e39893bc2077e0671e78",
        "468ff8fd4967e2bc6701948189981222ca90d06e3f0599138925904ed7dc0df3",
    ), "55f2454fe473da0292b0bd0e2be5d26b8d45154c6df2493ee2a78824ab47f0c8"),
    "highlight-2026-12-16": ("firmware-highlight", (
        "eabcc714a072cd62632cde570e9be112534ceeb0f7cf9c1c280b6a156b1f363c",
        "468ff8fd4967e2bc6701948189981222ca90d06e3f0599138925904ed7dc0df3",
    ), "03969119425b13efe867b395d8ae7cae8b90fe2e85ea78efc133ef28d18d4bec"),
}
TAG = "knobs-2026-11-14-r2"
FIRMWARE, TARGET_HASHES, TARGET_PREFIX = TARGETS[TAG]
HELPER_HASHES = {
    "reader/read.bin": "d6b63e6e993a9cb872cfe482c0fd4f8954f8edc398a7dfb1db25982b9e255b5d",
    "writer0/programmer.bin": "e69f0d0c3c49c2bad1ad5e7e8ff5907fcf3b251cb5b968629c18a9c57247f307",
    "writer1/programmer.bin": "5dcf3be40ef56443d0f9ecf011cb1f7acf4745ec449042cf0d9fe262be74949e",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def utc():
    return datetime.now(timezone.utc).isoformat()


def save_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + ".new")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def validate_assets(assets=ASSETS):
    """Pin executable bytes independently of user-editable build manifests."""
    images = []
    for index, digest in enumerate(TARGET_HASHES):
        data = (assets / FIRMWARE / f"sector{index}.bin").read_bytes()
        if len(data) != 65536 or sha(data) != digest:
            raise ValueError(f"Firmware sector {index} is missing or differs from {TAG}.")
        images.append(data)
    for name, digest in HELPER_HASHES.items():
        if sha((assets / "helpers" / name).read_bytes()) != digest:
            raise ValueError(f"Flash helper differs from the reviewed copy: {name}")
    from camera_recovery import load_profiles
    from camera_nor import validate_helpers
    load_profiles(assets / "profiles")
    validate_helpers(assets / "helpers")
    return images


def find_cube(explicit=None):
    if explicit:
        path = Path(explicit).expanduser().resolve()
        if path.is_dir():
            matches = [path / suffix for suffix in (
                "Contents/Resources/bin/STM32_Programmer_CLI",
                "Contents/MacOs/bin/STM32_Programmer_CLI",
                "bin/STM32_Programmer_CLI", "bin/STM32_Programmer_CLI.exe",
            ) if (path / suffix).is_file()]
            if len(matches) == 1:
                return matches[0]
        if not path.is_file():
            raise ValueError(f"STM32CubeProgrammer executable not found: {path}")
        return path
    names = ["STM32_Programmer_CLI", "STM32_Programmer_CLI.exe"]
    candidates = [Path(p).resolve() for n in names if (p := shutil.which(n))]
    # No drive-wide searches. These are ST's standard/application locations.
    roots = [Path.home() / "Applications", Path("/Applications")]
    if sys.platform == "win32":
        for env in ("ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(env):
                roots.append(Path(os.environ[env]) / "STMicroelectronics")
    for root in roots:
        if not root.exists():
            continue
        for suffix in (
            "STM32CubeProgrammer.app/Contents/Resources/bin/STM32_Programmer_CLI",
            "STM32CubeProgrammer.app/Contents/MacOs/bin/STM32_Programmer_CLI",
            "STMicroelectronics/STM32Cube/STM32CubeProgrammer/STM32CubeProgrammer.app/Contents/Resources/bin/STM32_Programmer_CLI",
            "STMicroelectronics/STM32Cube/STM32CubeProgrammer/STM32CubeProgrammer.app/Contents/MacOs/bin/STM32_Programmer_CLI",
            "STM32Cube/STM32CubeProgrammer/bin/STM32_Programmer_CLI.exe",
        ):
            path = root / suffix
            if path.is_file():
                candidates.append(path.resolve())
    candidates = sorted(set(candidates))
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise ValueError("Install STM32CubeProgrammer 2.23.0, then run again. "
                         "If installed elsewhere, use --cubeprogrammer with its CLI path. "
                         "Download: https://www.st.com/en/development-tools/stm32cubeprog.html")
    raise ValueError("More than one CubeProgrammer installation found. Select one with "
                     "--cubeprogrammer:\n" + "\n".join(map(str, candidates)))


class Console:
    def __init__(self):
        self.stage = 0
        self.last_pages = None

    def progress(self, percent, message):
        self.stage = percent
        print(f"{percent:3d}%  {message}", flush=True)

    def event(self, name, fields):
        if name == "nor_progress" and fields.get("pages_programmed"):
            pages = fields["pages_programmed"]
            key = (fields.get("sequence"), pages)
            if key != self.last_pages:
                print(f"      Flash write: {pages} pages programmed.", flush=True)
                self.last_pages = key


class Transport:
    def __init__(self, cli, serial_number, output, console=None):
        self.cli = Path(cli)
        self.serial = serial_number
        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=True)
        self.console = console
        self.calls = 0
        self.uploads = 0
        self.halt_requests = 0
        self.default_timeout = 20

    def log(self, event, **fields):
        with (self.output / "events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(dict(utc=utc(), event=event, **fields), default=str) + "\n")
        if self.console:
            self.console.event(event, fields)

    def call(self, *args, success=None, timeout=None):
        self.calls += 1
        if "-halt" in args:
            self.halt_requests += 1
        argv = [str(self.cli), "-c", "port=SWD", "mode=HOTPLUG", "ap=1",
                # 200 kHz: at 1000 kHz the ST-LINK USB link froze after ~30-70 KiB of RAM downloads on this Mac/board.
                "freq=200", "sn=" + self.serial, *map(str, args)]
        self.log("cube_call", number=self.calls, argv=argv)
        kwargs = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                      timeout=self.default_timeout if timeout is None else timeout)
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        path = self.output / f"cli-{self.calls:04d}.log"
        try:
            result = subprocess.run(argv, **kwargs)
        except subprocess.TimeoutExpired as exc:
            path.write_bytes(exc.stdout or b"")
            self.log("cube_timeout", number=self.calls)
            raise RuntimeError("Programmer timed out. The MCU may still be executing; "
                               "no target reset or retry was performed.") from exc
        path.write_bytes(result.stdout)
        # macOS CubeProgrammer colours its output; the codes break ^-anchored and \b parsing.
        text = re.sub(r"\x1b\[[0-9;]*m", "", result.stdout.decode("utf-8", errors="replace"))
        # macOS libusb prints "transfer error:" warnings on commands that succeed; they are not CLI errors.
        text = re.sub(r"(?m)^libusb: warning .*$", "", text)
        self.log("cube_result", number=self.calls, returncode=result.returncode)
        if result.returncode or re.search(r"\bError\s*:", text, re.I) or (success and success not in text):
            raise RuntimeError(f"Programmer command failed. Details: {path}")
        return text

    def upload(self, address, length, label):
        self.uploads += 1
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", str(label))
        if not safe.lower().endswith(".bin"):
            safe += ".bin"
        path = self.output / f"read-{self.uploads:04d}-{safe}"
        self.call("-u", hex(address), str(length), path.resolve())
        data = path.read_bytes()
        if len(data) != length:
            raise RuntimeError("Incomplete target read; leaving target unchanged.")
        return data


class SessionLock:
    """Persistent per-probe interlock; an interrupted install is never retried."""
    def __init__(self, serial_number, output, root=None):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", serial_number):
            raise ValueError("Unexpected ST-LINK serial number.")
        root = Path(root) if root else Path.home() / ".global-x-camera" / "installer"
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / (serial_number + ".json")
        self.state = dict(schema=1, serial=serial_number, started_utc=utc(),
                          logs=str(Path(output).resolve()), phase="waiting_for_recovery",
                          firmware_tag=TAG)
        try:
            with self.path.open("x", encoding="utf-8") as f:
                json.dump(self.state, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
        except FileExistsError as exc:
            raise RuntimeError(f"An earlier install is unresolved: {self.path}. "
                               "Do not reset or retry. Preserve power and inspect that log first.") from exc

    def phase(self, phase):
        self.state.update(phase=phase, updated_utc=utc())
        save_json(self.path, self.state)

    def release(self):
        self.path.unlink()


def choose_probe(serial_number=None, explicit_port=None):
    from camera_recovery import discover_serial_ports, select_serial_port
    ports = discover_serial_ports()
    serials = sorted({p.serial_number for p in ports if p.serial_number})
    if serial_number is None:
        if len(serials) != 1:
            raise ValueError("Connect one ST-LINK USB cable to CN10. "
                             "If multiple boards are connected, select --serial explicitly. "
                             f"Detected ST-LINK serials: {serials}")
        serial_number = serials[0]
    return serial_number, select_serial_port(serial_number, explicit_port, ports=ports)


def wait_for_recovery(transport, port, assets, console, seconds=120, reset=False):
    from camera_recovery import RecoveryStream, request_recovery, verify_park
    if reset:
        console.progress(5, "Requesting an early recovery restart over ST-LINK...")
        request_recovery(port, transport.log)
        return verify_park(transport, assets / "profiles")
    # Queue the train BEFORE asking for target power. No BREAK/target reset.
    with RecoveryStream(port, transport.log, max_duration=seconds + 15) as stream:
        print("\nOK, now switch the camera's power switch to USB.", flush=True)
        print("I am sending the recovery signal and will detect the camera when it starts.", flush=True)
        print("If it was already on USB, wait for any photo/transfer to finish, then switch "
              "away from USB and back. Leave both cables attached.", flush=True)
        deadline = time.monotonic() + seconds
        next_notice = time.monotonic() + 15
        transport.default_timeout = 5
        last_error = None
        try:
            while time.monotonic() < deadline:
                stream.check()
                halts = transport.halt_requests
                try:
                    profile = verify_park(transport, assets / "profiles")
                    stream.check()
                    return profile
                except (RuntimeError, ValueError, OSError) as exc:
                    last_error = str(exc)
                    # After a halt or valid-code context check failure, preserve
                    # state for diagnosis instead of blindly polling again.
                    if transport.halt_requests != halts:
                        raise
                    transport.log("waiting_for_camera", reason=last_error)
                if time.monotonic() >= next_notice:
                    print("Still waiting for the camera's recovery response. Check the switch is now on USB.", flush=True)
                    next_notice = time.monotonic() + 15
                time.sleep(0.5)
        finally:
            transport.default_timeout = 20
        raise RuntimeError("No verified recovery response arrived. No flash was written. "
                           "Check both cables, the USB selector and the existing firmware. "
                           f"Last observation: {last_error}")


def program_and_verify(transport, nor, profile, images, output, console, lock):
    """No reset here. All backing data is saved before any NOR write."""
    output = Path(output)
    backup = output / "backup"
    backup.mkdir(exist_ok=False)
    lock.phase("backing_up")
    console.progress(15, "Camera is safely in recovery. Backing up existing firmware...")
    existing = [nor.read(0), nor.read(65536)]
    following = nor.read(131072)
    for index, data in enumerate(existing):
        (backup / f"sector{index}.bin").write_bytes(data)
    (backup / "following-4096.bin").write_bytes(following)
    save_json(backup / "identity.json", dict(profile=profile, following_sha256=sha(following),
                                             actual_sector_sha256=[sha(x) for x in existing]))
    for index, data in enumerate(existing):
        if sha(data) != profile[f"sector{index}_sha256"]:
            raise ValueError("Existing flash does not match the recognized firmware pair. "
                             "No flash write started; saved backup for diagnosis.")
    console.progress(25, "Backup saved. Installing the USB/photo-access section...")
    lock.phase("writing_sector1")
    nor.write(65536, existing[1], images[1])
    console.progress(50, "USB section verified. Installing the boot/capture section...")
    lock.phase("writing_sector0")
    nor.write(0, existing[0], images[0])
    console.progress(75, "Both writes completed. Reading both sections back independently...")
    lock.phase("independent_readback")
    for index in (0, 1):
        readback = nor.read(index * 65536)
        (output / f"verified-sector{index}.bin").write_bytes(readback)
        if readback != images[index]:
            raise RuntimeError(f"Sector {index} independent verification failed. Do not restart.")
    after = nor.read(131072)
    if after != following:
        raise RuntimeError("Flash following the firmware changed. Do not restart.")
    lock.phase("flash_verified")
    console.progress(90, "Both sections match exactly; neighboring flash is unchanged.")


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true", help="offline bundle checks only; no device access")
    p.add_argument("--install", action="store_true", help="same guided installation as default")
    p.add_argument("--non-interactive", action="store_true", help="AI/terminal mode; requires --confirm-idle")
    p.add_argument("--confirm-idle", action="store_true", help="operator confirms no capture/transfer/programming is active")
    p.add_argument("--restart", action="store_true", help="use existing ST-LINK BREAK reset instead of waiting for the power switch")
    p.add_argument("--cubeprogrammer", type=Path, help="full STM32_Programmer_CLI path if autodetection fails")
    p.add_argument("--serial", help="ST-LINK serial if more than one is connected")
    p.add_argument("--port", help="serial port override; must belong to the selected ST-LINK")
    p.add_argument("--wait-seconds", type=int, default=120, help="maximum wait for the user's USB switch (10–600 seconds)")
    p.add_argument("--output", type=Path, help="new log/backup folder (must not already exist)")
    p.add_argument("--target", choices=TARGETS, default=TAG, help="pinned firmware image to install")
    return p


def main(argv=None):
    global TAG, FIRMWARE, TARGET_HASHES, TARGET_PREFIX
    args = parser().parse_args(argv)
    TAG = args.target
    FIRMWARE, TARGET_HASHES, TARGET_PREFIX = TARGETS[TAG]
    console = Console()
    lock = None
    transport = None
    safe_to_unlock = True
    out = None
    try:
        images = validate_assets()
        if args.check:
            # Module validators additionally pin manifests/layouts without touching hardware.
            from camera_recovery import load_profiles
            load_profiles(ASSETS / "profiles")
            print("Offline firmware/helper/recovery files checked. No camera was accessed.")
            return 0
        if not 10 <= args.wait_seconds <= 600:
            raise ValueError("--wait-seconds must be between 10 and 600.")
        if args.non_interactive and not args.confirm_idle:
            raise ValueError("--non-interactive requires --confirm-idle after the operator checks the camera is idle.")
        import serial  # noqa: F401 - actionable dependency check before any device activity
        print("Global X Camera firmware installer — " + TAG, flush=True)
        print("This installer is offline-tested; this portable path has not yet been tested on a camera/Mac.")
        print("It installs exposure/ASA controls. It does not erase photos or require boot-jumper access.")
        while True:
            try:
                cli = find_cube(args.cubeprogrammer)
                break
            except ValueError as exc:
                if args.non_interactive:
                    raise
                print(f"\n{exc}")
                print("Choose MacOS Arm on an M-series Mac, or MacOS Intel on an Intel Mac.")
                print("Run ST's installer, then return here. No CubeIDE or compiler is needed.")
                answer = input("Press Enter to look again, paste the installed .app path, or type q to quit: ").strip()
                if answer.lower() == "q":
                    return 1
                if answer:
                    args.cubeprogrammer = Path(answer.strip("'\""))
        print("\nConnect USB cables between this computer and BOTH camera USB ports:")
        print("  ST-LINK / CN10: programming.   HOST / CN8: camera power and photos.")
        print("Finish any capture or photo transfer and close camera/serial/debugger apps.")
        print("Do not press the shutter during installation. Leave the existing boot jumpers unchanged.")
        if args.restart:
            print("For --restart, put the power switch on USB NOW and keep it there.")
        else:
            print("First leave the power switch on the BATTERY side, without pressing the shutter.")
            print("I will ask you to switch to USB after the recovery signal is ready.")
        if not args.non_interactive:
            input("Press Enter when both cables are attached and the camera is idle: ")
        serial_number, port = choose_probe(args.serial, args.port)
        out = (args.output or Path.home() / "global-x-camera-installs" /
               datetime.now().strftime("%Y%m%d-%H%M%S-%f")).expanduser().resolve()
        out.mkdir(parents=True, exist_ok=False)
        transport = Transport(cli, serial_number, out / "transport", console)
        lock = SessionLock(serial_number, out)
        save_json(out / "session.json", dict(started_utc=utc(), tag=TAG, probe_serial=serial_number,
                                             port=port, programmer=str(cli), hardware_tested_installer=False))
        console.progress(5, "ST-LINK connected. Preparing the startup recovery signal...")
        if args.restart:
            # Serial reset can mutate the target before any SWD halt is issued.
            # A failed/uncertain BREAK release must not look like a harmless
            # power-on wait timeout and permit a blind new installation.
            safe_to_unlock = False
            lock.phase("recovery_reset_requested")
        profile = wait_for_recovery(transport, port, ASSETS, console, args.wait_seconds, args.restart)
        # From here RAM helpers may run. Any failure retains the persistent interlock,
        # including failures during a read, so a later run cannot reset uncertain work.
        safe_to_unlock = False
        lock.phase("recovery_verified")
        save_json(out / "recognized-firmware.json", profile)
        from camera_nor import Nor
        nor = Nor(transport, ASSETS / "helpers", work_dir=out / "nor")
        program_and_verify(transport, nor, profile, images, out, console, lock)
        from camera_recovery import normal_reset, request_recovery, verify_park
        console.progress(95, "Checking that the new firmware still accepts UART recovery...")
        lock.phase("post_install_recovery_check")
        request_recovery(port, transport.log)
        new_profile = verify_park(transport, ASSETS / "profiles")
        if new_profile["prefix_sha256"] != TARGET_PREFIX:
            raise RuntimeError(f"Post-install recovery did not identify the {TAG} firmware.")
        save_json(out / "post-install-recovery.json", new_profile)
        lock.phase("normal_boot_release")
        normal_reset(port, transport.log)
        save_json(out / "complete.json", dict(completed_utc=utc(), tag=TAG, sector_sha256=TARGET_HASHES,
                                              independent_readbacks_match=True, following_4096_unchanged=True,
                                              post_install_uart_recovery=True, normal_powered_reset_released=True,
                                              normal_usb_operation_tested=False, photos_tested=False))
        lock.release()
        lock = None
        console.progress(100, "Firmware installed and verified. The camera is restarting for USB photo access.")
        print("Keep HOST connected and the switch on USB to access photos. ST-LINK may now be unplugged.")
        print("To take a photo later: finish transfers, unplug HOST, select battery power, then press the shutter.")
        print(f"Logs and the original firmware backup: {out}")
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        print(f"\nSTOPPED: {exc or 'Cancelled by user.'}", file=sys.stderr, flush=True)
        if lock:
            if safe_to_unlock and (not transport or not transport.halt_requests):
                lock.release()
            else:
                print("Keep power/cables unchanged. Do not reset, retry, or delete the safety record.", file=sys.stderr)
                print(f"An unresolved session is recorded at: {lock.path}", file=sys.stderr)
        if out:
            print(f"Diagnostic logs: {out}", file=sys.stderr)
        if isinstance(exc, ModuleNotFoundError) and exc.name == "serial":
            print("Use Install.command to create the local Python environment with pyserial.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
