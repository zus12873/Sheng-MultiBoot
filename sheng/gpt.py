"""Sheng 4 KiB LUN0 tables. Pure byte transformations, no file/device access."""
from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
import struct
from uuid import UUID, uuid5
import zlib

from .profile import FIXED, USERDATA_TYPE_HEX, ESP_TYPE_HEX, BASIC_TYPE_HEX, APPLE_APFS_TYPE_HEX

BLOCK = 4096
GIB = 1 << 30
PER_GIB = GIB // BLOCK
ALIGN = (1 << 20) // BLOCK
CAPACITIES = (256, 512, 1024)
START = FIXED[-1][3] + 1
TYPES = {
    "userdata": USERDATA_TYPE_HEX, "macos_esp": ESP_TYPE_HEX, "winesp": ESP_TYPE_HEX,
    "win11": BASIC_TYPE_HEX, "winstage": BASIC_TYPE_HEX, "macos": APPLE_APFS_TYPE_HEX,
}
ROWS = (
    ("userdata",),
    ("userdata", "macos_esp", "macos"),
    ("userdata", "winesp", "win11", "winstage"),
    ("userdata", "winesp", "win11", "macos"),
)
HEADER = struct.Struct("<8sIIIIQQQQ16sQIII")
ENTRY = struct.Struct("<16s16sQQQ72s")


class Invalid(ValueError):
    """An invariant failed. Messages are suitable for the local touch screen."""


def require(ok, message):
    if not ok:
        raise Invalid(message)


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def check_size(size):
    # A trial must be able to exercise even the three-system minimum layout.
    minimum = (START + 6 + ALIGN)*BLOCK + (32 + 64 + 64 + 1)*GIB
    require(type(size) is int and size % BLOCK == 0 and minimum <= size <= 1024*GIB,
            "此容量无法容纳三系统最小布局，或超过 1 TiB 演练上限")
    return size


def disk_size(gb: int | None, *, sectors=None) -> int:
    if gb is None:
        require(type(sectors) is int, "缺少已核对的模拟盘几何")
        return check_size(sectors*BLOCK)
    require(sectors is None, "不可同时指定模拟容量和自定义扇区数")
    require(type(gb) is int and gb in CAPACITIES, "仅提供 256、512 和 1024 GB 模拟盘")
    return gb * 10**9


@dataclass(frozen=True)
class Part:
    name: str
    kind: str
    first: int
    last: int
    attrs: int
    uid: UUID

    @property
    def offset(self):
        return self.first * BLOCK

    @property
    def size(self):
        return (self.last - self.first + 1) * BLOCK

    def pack(self):
        return ENTRY.pack(bytes.fromhex(self.kind), self.uid.bytes_le, self.first, self.last,
                          self.attrs, self.name.encode("utf-16le"))


def protective(size):
    mbr = bytearray(BLOCK)
    struct.pack_into("<B3sB3sII", mbr, 446, 0, b"\0\2\0", 0xee, b"\xff"*3, 1,
                     min(size // BLOCK - 1, 0xffffffff))
    mbr[510:512] = b"\x55\xaa"
    return bytes(mbr)


@dataclass(frozen=True)
class Table:
    size: int
    uid: UUID
    parts: tuple[Part, ...]

    @property
    def last(self):
        return self.size // BLOCK - 6

    def part(self, name):
        return next(p for p in self.parts if p.name == name)

    @property
    def tail(self):
        return self.parts[28:]

    def validate(self, *, stock=False):
        require(self.size % BLOCK == 0 and START < self.last < 2**32 and self.uid.int,
                "磁盘几何或标识无效")
        require(len(self.parts) in (29, 31, 32), "不支持的分区数量")
        names = tuple(p.name for p in self.tail)
        require(names in ROWS and (not stock or names == ROWS[0]),
                "首装要求原厂单一 userdata 尾区，拒绝已分区或未知布局")
        ids = {self.uid}
        start = 6
        for i, p in enumerate(self.parts):
            require(p.first == start <= p.last <= self.last and p.uid.int and p.uid not in ids,
                    "分区不连续、标识重复或超出容量")
            if i < 28:
                require((p.name, p.kind, p.first, p.last, p.attrs) == FIXED[i],
                        f"前 28 项不符合 sheng 模板，第 {i+1} 项异常")
            else:
                require(p.kind == TYPES[p.name] and p.attrs == 0 and
                        (p.first == START or p.first % ALIGN == 0), "尾区类型、属性或对齐不符")
            ids.add(p.uid)
            start = p.last + 1
        require(start == self.last + 1, "尾分区未覆盖可用容量")
        return self

    def pack(self):
        self.validate()
        entries = b"".join(p.pack() for p in self.parts).ljust(BLOCK, b"\0")

        def header(me, other, array):
            h = bytearray(BLOCK)
            HEADER.pack_into(h, 0, b"EFI PART", 0x10000, 92, 0, 0, me, other, 6, self.last,
                             self.uid.bytes_le, array, 32, ENTRY.size, zlib.crc32(entries))
            struct.pack_into("<I", h, 16, zlib.crc32(h[:92]))
            return bytes(h)

        end = self.last + 5
        padded = entries + bytes(3 * BLOCK)
        return (protective(self.size) + header(1, end, 2) + padded + padded +
                header(end, 1, end - 4))

    @classmethod
    def parse(cls, data: bytes, size: int, *, stock=False):
        return cls._decode(data, size).validate(stock=stock)

    @classmethod
    def _decode(cls, data: bytes, size: int):
        # Header/entry integrity first. Only imported_sectors() may interpret the
        # exact sheng ROM placeholder. A disk operation always calls validate().
        require(size % BLOCK == 0 and size // BLOCK >= START + 5 and len(data) == 11 * BLOCK,
                "磁盘长度或分区表长度异常")
        require(data[:BLOCK] == protective(size), "保护 MBR 或磁盘容量不一致")
        end = size // BLOCK - 1
        disk_id = data[BLOCK+56:BLOCK+72]
        rows = data[2*BLOCK:3*BLOCK]
        for hdr, array, me, other, entry_lba in ((1, 2, 1, end, 2), (10, 6, end, 1, end-4)):
            h = bytearray(data[hdr*BLOCK:(hdr+1)*BLOCK])
            crc, = struct.unpack_from("<I", h, 16)
            struct.pack_into("<I", h, 16, 0)
            table = data[array*BLOCK:(array+4)*BLOCK]
            require(table == rows + bytes(3*BLOCK) and not any(h[92:]) and
                    crc == zlib.crc32(h[:92]) and HEADER.unpack_from(h) ==
                    (b"EFI PART", 65536, 92, 0, 0, me, other, 6, end-5, disk_id,
                     entry_lba, 32, ENTRY.size, zlib.crc32(rows)),
                    "主备 GPT、保留区、几何或 CRC 校验失败")
        parts = []
        for index, (kind, uid, first, last, attrs, name) in enumerate(ENTRY.iter_unpack(rows)):
            if not any(kind):
                require(not any(rows[index * ENTRY.size:]), "GPT 含空洞或隐藏分区")
                break
            try:
                label = name.decode("utf-16le").rstrip("\0")
            except UnicodeError as exc:
                raise Invalid("分区名称编码无效") from exc
            parts.append(Part(label, kind.hex(), first, last, attrs, UUID(bytes_le=uid)))
        return cls(size, UUID(bytes_le=disk_id), tuple(parts))

    def with_tail(self, starts: list[tuple[str, int]]):
        """Retain the first 28 entries, disk GUID and original userdata GUID."""
        self.validate(stock=True)
        previous = self.tail[0]
        require(starts[0] == ("userdata", previous.first), "userdata 起点不可移动")
        parts = list(self.parts[:28])
        for i, (name, start) in enumerate(starts):
            end = starts[i+1][1] - 1 if i+1 < len(starts) else self.last
            parts.append(replace(previous, last=end) if i == 0 else
                         Part(name, TYPES[name], start, end, 0, uuid5(self.uid, name)))
        return Table(self.size, self.uid, tuple(parts)).validate()


def imported_sectors(data: bytes) -> int | None:
    """Verify a 4K stock dump. The ROM template has no device-specific capacity."""
    require(type(data) is bytes and len(data) == 11*BLOCK, "需要完整的 45,056 字节原厂 GPT 副本")
    last_lba, = struct.unpack_from("<Q", data, BLOCK+32)
    size = (last_lba+1) * BLOCK
    # sheng ROM packages use CHS 00:01:00 and the saturated 32-bit protective
    # length. Accept those exact bytes only on import, never on active trials.
    vendor_mbr = bytearray(protective((1 << 32) * BLOCK))
    vendor_mbr[447:450] = bytes((0, 1, 0))
    vendor = data[:BLOCK] == vendor_mbr
    if vendor:
        data = protective(size) + data[BLOCK:]
    if last_lba == START+4:
        require(vendor, "原厂模板保护 MBR 不符合预期")
        template = Table._decode(data, size)
        require(len(template.parts) == 29 and template.last == START-1 and
                template.tail[0].first == START and template.tail[0].last == START-1,
                "原厂 ROM 模板占位异常")
        # Supply a temporary end only to validate fixed fields, GUIDs and types.
        # No ROM-derived table can be used as a writable disk or install target.
        probe = replace(template, size=disk_size(256))
        replace(probe, parts=probe.parts[:28] + (replace(probe.tail[0], last=probe.last),)).validate(stock=True)
        return None
    table = Table.parse(data, check_size(size), stock=True)
    require(table.pack() == data, "原厂 GPT 含无法识别的字段")
    return size // BLOCK


def factory(gb: int | None, disk_id: UUID, *, sectors=None) -> Table:
    """Make a model of the stock layout. No real GPT dump or device GUIDs."""
    size = disk_size(gb, sectors=sectors)
    values = (*FIXED, ("userdata", TYPES["userdata"], START, size // BLOCK - 6, 0))
    return Table(size, disk_id, tuple(Part(*v, uuid5(disk_id, v[0])) for v in values)).validate(stock=True)
