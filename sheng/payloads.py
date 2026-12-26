"""Reproducible, non-bootable fixtures. No OS, firmware, keys or downloads."""
from __future__ import annotations

import hashlib
import io
import json
import struct
import zipfile

from .gpt import BLOCK, digest, require
from .plan import NAMES, Plan, canonical

KERNEL = "EFI/UniXNU/Payloads/kernel.macho"
BOOTMGFW = "EFI/Microsoft/Boot/bootmgfw.efi"
BCD = "EFI/Microsoft/Boot/BCD"
CONFIG = "sharky-boot.cfg"
VOLUMES = ("OS", "SystemOS", "App")
NOTE = b"SHENG SIMULATION ONLY - NOT BOOTABLE\n"


def marker(label: str, fingerprint: str) -> bytes:
    return (NOTE + label.encode() + b"\n" + fingerprint.encode()).ljust(BLOCK, b"\0")


def mac_fixture(fingerprint: str) -> tuple[bytes, bytes]:
    """Six SHNGROOT v2 windows paired with a synthetic VROOTB01 policy."""
    header = bytearray(BLOCK)
    policy = bytearray(1712)
    struct.pack_into("<8sQQQ", policy, 0, b"VROOTB01", 1, 3, len(policy))
    struct.pack_into("<8sIIQ", header, 0, b"SHNGROOT", 2, 6, 7*BLOCK)
    payload = bytearray()
    for i, name in enumerate(VOLUMES + tuple(x + ".vroot" for x in VOLUMES)):
        block = marker("macOS fixture " + name, fingerprint)
        sha = hashlib.sha256(block).digest()
        unit, flags = (512, 1) if i < 3 else (BLOCK, 3)
        struct.pack_into("<32sQQII32s", header, 24+128*i, name.encode(), (i+1)*BLOCK,
                         BLOCK, unit, flags, sha)
        if i < 3:
            start = 80 + 544*i
            struct.pack_into("<QQ", policy, 32+16*i, start, 544)
            policy[start+56:start+88] = sha
        payload.extend(block)
    header[-32:] = hashlib.sha256(header[:-32]).digest()
    return bytes(header + payload), bytes(policy)


def check_mac(root: bytes, policy: bytes):
    require(len(root) == 7*BLOCK and len(policy) == 1712 and
            struct.unpack_from("<8sIIQ", root) == (b"SHNGROOT", 2, 6, len(root)) and
            hashlib.sha256(root[:BLOCK-32]).digest() == root[BLOCK-32:BLOCK] and
            struct.unpack_from("<8sQQQ", policy) == (b"VROOTB01", 1, 3, len(policy)),
            "模拟 SHNGROOT 或 VROOTB01 头错误")
    for i, label in enumerate(VOLUMES + tuple(x + ".vroot" for x in VOLUMES)):
        name, start, length, unit, flags, sha = struct.unpack_from("<32sQQII32s", root, 24+128*i)
        require(name.rstrip(b"\0") == label.encode() and start == (i+1)*BLOCK and
                length == BLOCK and (unit, flags) == ((512, 1) if i < 3 else (BLOCK, 3)) and
                hashlib.sha256(root[start:start+length]).digest() == sha, "模拟 macOS 卷摘要不匹配")
        if i < 3:
            off, size = struct.unpack_from("<QQ", policy, 32+i*16)
            require((off, size) == (80+i*544, 544) and policy[off+56:off+88] == sha,
                    "模拟启动策略与卷摘要不一致")


def windows_fixture(work: Plan) -> bytes:
    """A tiny ZIP models the ARM64 payload and target mapping. Never a WIM/NTFS image."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(zipfile.ZipInfo("Windows/System32/sheng-simulation.txt"), NOTE)
        archive.writestr(zipfile.ZipInfo("layout.json"), canonical({
            "architecture": "arm64", "image": "simulation", "plan": work.fingerprint,
            "target": str(work.target.part("win11").uid), "esp": str(work.esp.uid),
            "source": "external" if len(work.settings["systems"]) == 3 else "winstage",
        }))
    return buffer.getvalue().ljust(BLOCK, b"\0")


def check_windows(work, data, bcd):
    require(0 < len(data) == BLOCK and bcd == NOTE + digest(data).encode(), "模拟 Windows 摘要不匹配")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        layout = json.loads(archive.read("layout.json"))
        require(archive.read("Windows/System32/sheng-simulation.txt") == NOTE and
                layout["target"] == str(work.target.part("win11").uid) and
                layout["esp"] == str(work.esp.uid) and layout["plan"] == work.fingerprint,
                "Windows 演练卷与 ESP 未配对")


def fixtures(work: Plan):
    files = {CONFIG: work.boot_config(), "EFI/SHENG/SIM.TXT": NOTE + work.fingerprint.encode()}
    objects = {}
    if "hyperos" in work.settings["systems"]:
        objects["userdata"] = marker("empty HyperOS userdata", work.fingerprint)
    if "macos" in work.settings["systems"]:
        mac_part = next(name for name, owner in work.owners.items() if owner == "macos")
        objects[mac_part], files[KERNEL + ".vroot"] = mac_fixture(work.fingerprint)
        for suffix in ("", ".adt", ".crypto-hmac.json", ".trustcache"):
            files[KERNEL + suffix] = NOTE + suffix.encode()
        files["EFI/UniXNU/unixnu.toml"] = b"# Simulation only\n"
    if "windows" in work.settings["systems"]:
        objects["win11"] = windows_fixture(work)
        files[BOOTMGFW] = NOTE + b"Windows ARM64"
        files[BCD] = NOTE + digest(objects["win11"]).encode()
        if "winstage" in work.owners:
            objects["winstage"] = marker("local staging fixture", work.fingerprint)
    require(set(objects) == set(work.owners) - {work.esp.name}, "布局与模拟卷集合不一致")
    return objects, files


def config(data: bytes) -> dict:
    """Read the boot menu's Sharky format from the FAT volume."""
    rows = data.decode("ascii").splitlines()
    fields = dict(row.split("=", 1) for row in rows)
    require(len(rows) == len(fields) == 6 and fields.keys() == {
        "systems", "default", "timeout", "lang", "theme", "remember_last"
    }, "菜单字段有误")
    systems = fields["systems"].split(",")
    require(2 <= len(systems) <= 3 and len(set(systems)) == len(systems) and
            all(x in NAMES for x in systems) and fields["default"] in {NAMES[x] for x in systems}
            and fields["lang"] == "zh" and fields["theme"] in ("light", "dark")
            and 0 <= int(fields["timeout"]) <= 60 and fields["remember_last"] in ("0", "1"),
            "引导配置不一致")
    return dict(systems=systems, default=next(x for x in systems if NAMES[x] == fields["default"]),
                timeout=int(fields["timeout"]), theme=fields["theme"],
                remember_last=fields["remember_last"] == "1")
