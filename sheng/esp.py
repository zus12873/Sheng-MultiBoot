"""Minimal FAT32 fixture writer and bounded readback for the 1 GiB sheng ESP.

The declared volume is 1 GiB. Only the used prefix is written to a fresh zeroed
partition. The writer intentionally accepts a small, fixed set of demo files.
"""
from __future__ import annotations

from collections import defaultdict
import struct

from .gpt import BLOCK, GIB, require

SECTORS = GIB // BLOCK
RESERVED = 32
FAT = 256
DATA = RESERVED + 2 * FAT
CLUSTERS = SECTORS - DATA
EOC = 0x0fffffff
LABEL = b"SHENG TEST "
LFN_INDEX = (1, 3, 5, 7, 9, 14, 16, 18, 20, 22, 24, 28, 30)
LIMIT = 64


def _checksum(short):
    acc = 0
    for octet in short:
        acc = (((acc & 1) << 7) + (acc >> 1) + octet) & 255
    return acc


def _alias(name, number):
    # A unique short alias per directory. Preserve conventional EFI short names.
    base, _, extension = name.partition(".")
    if len(base) > 8 or len(extension) > 3 or "." in extension:
        base = base[:5] + "~" + str(number)
    return (base.upper().ljust(8) + extension.upper()[:3].ljust(3)).encode("ascii")


def _record(alias, attrs, cluster, size):
    entry = bytearray(32)
    entry[:11] = alias
    entry[11] = attrs
    # 2026-01-01. Stable FAT dates keep retries byte-for-byte reproducible.
    for pos in (16, 18, 24):
        struct.pack_into("<H", entry, pos, (46 << 9) | 33)
    struct.pack_into("<HI", entry, 26, cluster, size)
    return bytes(entry)


def _entry(name, number, is_dir, cluster, size):
    short = _alias(name, number)
    require(len(short) == 11 and name.isascii() and 0 < len(name) <= 80, "演练文件名无效")
    records = bytearray()
    if name != ".".join(filter(None, (short[:8].decode().rstrip(), short[8:].decode().rstrip()))):
        chars = [ord(x) for x in name]
        if len(chars) % 13:
            chars.append(0)
        while len(chars) % 13:
            chars.append(65535)
        for n in reversed(range(len(chars) // 13)):
            e = bytearray(32)
            e[0] = (n + 1) | (0x40 if n*13+13 == len(chars) else 0)
            e[11], e[13] = 15, _checksum(short)
            for offset, value in zip(LFN_INDEX, chars[n*13:n*13+13]):
                struct.pack_into("<H", e, offset, value)
            records.extend(e)
    return bytes(records) + _record(short, 16 if is_dir else 32, cluster, size)


def build(files: dict[str, bytes], first_lba: int, serial: int) -> bytes:
    """Return the contiguous, non-empty prefix of the FAT32 test volume."""
    tree = defaultdict(set)
    directories = {""}
    for path, data in files.items():
        require(0 < len(data) <= BLOCK and path.isascii(), "ESP 演练对象需放在单个簇内")
        parent = ""
        nodes = path.split("/")
        for index, name in enumerate(nodes):
            require(name not in ("", ".", ".."), "ESP 路径无效")
            tree[parent].add(name)
            parent = (parent + "/" + name).lstrip("/")
            if index+1 < len(nodes):
                directories.add(parent)
    require(not directories.intersection(files), "ESP 目录与文件名冲突")
    all_paths = sorted(directories) + sorted(files)
    ids = {name: number for number, name in enumerate(all_paths, 2)}
    used = len(ids)
    require(1 < used <= LIMIT, "ESP 演练簇数量无效")
    buf = bytearray((DATA + used) * BLOCK)
    boot = bytearray(BLOCK)
    boot[:11] = b"\xeb\x58\x90SHENGSIM"
    struct.pack_into("<HBHBHHBHHHII", boot, 11, BLOCK, 1, RESERVED, 2, 0, 0, 0xf8,
                     0, 63, 255, first_lba, SECTORS)
    struct.pack_into("<IHHIHH", boot, 36, FAT, 0, 0, 2, 1, 6)
    struct.pack_into("<BBBI11s8s", boot, 64, 128, 0, 41, serial, LABEL, b"FAT32   ")
    boot[510:512] = b"\x55\xaa"
    info = bytearray(BLOCK)
    info[:4] = b"RRaA"
    struct.pack_into("<4sII", info, 484, b"rrAa", CLUSTERS - used, used+2)
    info[510:512] = b"\x55\xaa"
    for n in (0, 6):
        buf[n*BLOCK:(n+2)*BLOCK] = boot + info
    for start in (RESERVED, RESERVED + FAT):
        struct.pack_into("<II", buf, start*BLOCK, 0x0ffffff8, EOC)
        for cluster in ids.values():
            struct.pack_into("<I", buf, start*BLOCK+4*cluster, EOC)
    for path, cluster in ids.items():
        if path in directories:
            if path:
                up = path.rpartition("/")[0]
                contents = _record(b".          ", 16, cluster, 0)
                contents += _record(b"..         ", 16, ids[up] if up else 0, 0)
            else:
                contents = _record(LABEL, 8, 0, 0)
            aliases = set()
            for n, name in enumerate(sorted(tree[path]), 1):
                child = (path + "/" + name).lstrip("/")
                entry = _entry(name, n, child in directories, ids[child], len(files.get(child, b"")))
                require(entry[-32:-21] not in aliases, "ESP 短文件名重复")
                aliases.add(entry[-32:-21])
                contents += entry
        else:
            contents = files[path]
        require(len(contents) <= BLOCK, "ESP 演练目录过大")
        start = (DATA + cluster - 2) * BLOCK
        buf[start:start+len(contents)] = contents
    return bytes(buf)


def read_files(prefix: bytes) -> dict[str, bytes]:
    """Walk the saved FAT and directory records instead of reusing the plan."""
    require((DATA+1)*BLOCK <= len(prefix) <= (DATA+LIMIT)*BLOCK and len(prefix) % BLOCK == 0,
            "ESP 长度错误")
    require(prefix[510:512] == b"\x55\xaa" and prefix[82:90] == b"FAT32   " and
            struct.unpack_from("<HBHB", prefix, 11) == (BLOCK, 1, RESERVED, 2) and
            struct.unpack_from("<II", prefix, 32) == (SECTORS, FAT) and
            prefix[:2*BLOCK] == prefix[6*BLOCK:8*BLOCK], "FAT32 引导信息损坏")
    table = prefix[RESERVED*BLOCK:(RESERVED+FAT)*BLOCK]
    require(table == prefix[(RESERVED+FAT)*BLOCK:DATA*BLOCK], "ESP 两份 FAT 不一致")
    visited = set()
    files = {}

    def cluster(number):
        start = (DATA + number - 2) * BLOCK
        require(number not in visited and 2 <= number < 2+LIMIT and
                start+BLOCK <= len(prefix) and struct.unpack_from("<I", table, number*4)[0] == EOC,
                "ESP 簇指向无效")
        visited.add(number)
        return prefix[start:start+BLOCK]

    def walk(directory, parent):
        longname = []
        checksum = None
        for offset in range(0, BLOCK, 32):
            rec = directory[offset:offset+32]
            if not rec[0]:
                break
            if rec[11] == 15:
                if rec[0] & 64:
                    require(not longname, "ESP 长文件名顺序错误")
                    checksum = rec[13]
                    longname = [None] * (rec[0] & 63)
                pos = (rec[0] & 63) - 1
                require(0 <= pos < len(longname) and longname[pos] is None and rec[13] == checksum,
                        "ESP 长名称损坏")
                longname[pos] = "".join(chr(struct.unpack_from("<H", rec, i)[0]) for i in LFN_INDEX)
                continue
            if rec[11] & 8 or rec[0] == 46:
                continue
            if longname:
                require(all(longname) and checksum == _checksum(rec[:11]), "ESP 文件名校验失败")
                name = "".join(longname).split("\0")[0]
                longname = []
            else:
                name = ".".join(filter(None, [rec[:8].decode().strip(), rec[8:11].decode().strip()]))
            key = parent + name
            number, size = struct.unpack_from("<HI", rec, 26)
            require(name and "/" not in name and key not in files and size <= BLOCK, "ESP 目录内容无效")
            data = cluster(number)
            if rec[11] == 16:
                walk(data, key + "/")
            else:
                files[key] = data[:size]

    walk(cluster(struct.unpack_from("<I", prefix, 44)[0]), "")
    require((DATA + len(visited)) * BLOCK == len(prefix), "ESP 存在无法访问的演练簇")
    return files
