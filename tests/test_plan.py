import itertools
import struct
import unittest
import uuid
import zlib

from sheng.gpt import ALIGN, BLOCK, CAPACITIES, GIB, START, Invalid, Table, factory, imported_sectors
from sheng.plan import plan

LAYOUTS = {
    "hyperos macos": ("userdata", "macos_esp", "macos"),
    "hyperos windows": ("userdata", "winesp", "win11", "winstage"),
    "macos windows": ("userdata", "winesp", "win11", "winstage"),
    "hyperos macos windows": ("userdata", "winesp", "win11", "macos"),
}


def options(names="hyperos macos windows", **changes):
    systems = names.split()
    base = dict(systems=systems, default=systems[0], sizes={}, timeout=5,
                theme="light", remember_last=False)
    return {**base, **changes}


def fix_crcs(data):
    data[6*BLOCK:7*BLOCK] = data[2*BLOCK:3*BLOCK]
    for offset in (BLOCK, 10*BLOCK):
        struct.pack_into("<I", data, offset + 88, zlib.crc32(data[2*BLOCK:3*BLOCK]))
        struct.pack_into("<I", data, offset + 16, 0)
        struct.pack_into("<I", data, offset + 16, zlib.crc32(data[offset:offset+92]))


def rom_sample():
    """Synthesize the capacity-less ROM placeholder using only public geometry."""
    data = bytearray(factory(512, uuid.uuid4()).pack())
    data[448] = 1
    struct.pack_into("<I", data, 458, 0xffffffff)
    struct.pack_into("<Q", data, BLOCK+32, START+4)
    struct.pack_into("<Q", data, 10*BLOCK+24, START+4)
    struct.pack_into("<Q", data, 10*BLOCK+72, START)
    for header in (BLOCK, 10*BLOCK):
        struct.pack_into("<Q", data, header+48, START-1)
    struct.pack_into("<Q", data, 2*BLOCK+28*128+40, START-1)
    fix_crcs(data)
    return bytes(data)


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.disk = factory(256, uuid.uuid4())

    def test_skus_all_layouts_and_boot_orders(self):
        for gb, names in itertools.product(CAPACITIES, LAYOUTS):
            src = factory(gb, uuid.uuid4())
            self.assertEqual(src, Table.parse(src.pack(), src.size, stock=True))
            for order in itertools.permutations(names.split()):
                with self.subTest(gb=gb, order=order):
                    work = plan(src, options(" ".join(order)))
                    self.assertEqual(plan(src, work.settings), work)
                    dst = Table.parse(work.target.pack(), src.size)
                    self.assertEqual(src.parts[:28], dst.parts[:28])
                    self.assertEqual(src.tail[0].uid, dst.tail[0].uid)
                    self.assertEqual(src.uid, dst.uid)
                    self.assertEqual(sum(p.size for p in dst.tail), src.tail[0].size)
                    self.assertEqual(work.esp.size, GIB)
                    self.assertEqual(tuple(p.name for p in dst.tail), LAYOUTS[names])
                    self.assertEqual(work.owners["userdata"], "hyperos" if "hyperos" in order else "macos")
                    self.assertTrue(all(p.first % ALIGN == 0 for p in dst.tail[1:]))
                    self.assertEqual(work.describe()["external_winpe"], len(order) == 3)
                    self.assertIn(("systems=" + ",".join(order)).encode(), work.boot_config())
                    with self.assertRaises(Invalid):
                        Table.parse(dst.pack(), dst.size, stock=True)

    def test_boundaries_and_unallocated_space(self):
        for names in LAYOUTS:
            req = options(names)
            work = plan(self.disk, req)
            for key, maximum in work.limits.items():
                for n in (64, maximum, 96):
                    new = plan(self.disk, dict(req, sizes={**work.settings["sizes"], key: n}))
                    part = next(p for p in new.target.tail if new.owners[p.name] == key)
                    self.assertTrue(n * GIB <= part.size < n * GIB + (1 << 20))
                for n in (63, 0, -1, False, "96", 64.1, maximum+1, 10**10):
                    with self.assertRaises(Invalid):
                        plan(self.disk, dict(req, sizes={**work.settings["sizes"], key: n}))

    def test_rom_template_is_capacityless_and_never_an_install_target(self):
        raw = rom_sample()
        self.assertIsNone(imported_sectors(raw))
        with self.assertRaises(Invalid):
            Table.parse(raw, (START+5)*BLOCK, stock=True)
        for offset in (448, 458, BLOCK+16, 2*BLOCK+128+32, 2*BLOCK+28*128+40, 10*BLOCK+16):
            data = bytearray(raw)
            data[offset] ^= 1
            if 2*BLOCK <= offset < 3*BLOCK:
                fix_crcs(data)
            with self.assertRaises(Invalid):
                imported_sectors(bytes(data))
        # A populated backup may retain the package MBR.
        full = self.disk.pack()
        self.assertEqual(imported_sectors(raw[:BLOCK]+full[BLOCK:]), self.disk.size//BLOCK)

    def test_sheng_reference_lbas(self):
        source = factory(512, uuid.uuid4())
        p = plan(source, options(sizes={"macos": 96, "windows": 96}))
        self.assertEqual([part.first for part in p.target.tail],
                         [3094592, 74406144, 74668288, 99834112])
        self.assertEqual(p.target.last, 124999994)
        self.assertEqual(p.target.part("win11").size, 96*GIB)

    def test_reject_malformed_and_unknown_fields(self):
        for changes in (dict(default="unknown"), dict(systems=["macos"]), dict(timeout=True),
                        dict(systems=["windows", "windows"]), dict(systems="hyperos"),
                        dict(remember_last=1), dict(timeout=61), dict(theme=[]), dict(device="other"),
                        dict(sizes={"macos": 96}), dict(sizes=[]), dict(systems=[{}, "macos"])):
            with self.assertRaises(Invalid):
                plan(self.disk, options(**changes))

    def test_both_headers_arrays_and_mbr(self):
        raw = self.disk.pack()
        for n in (450, 511, BLOCK+20, 2*BLOCK, 3*BLOCK+40, 6*BLOCK+1, 8*BLOCK, 10*BLOCK+16):
            data = bytearray(raw)
            data[n] ^= 1
            with self.assertRaises(Invalid):
                Table.parse(data, self.disk.size, stock=True)
        for size in (self.disk.size+BLOCK, self.disk.size-1):
            with self.assertRaises(Invalid):
                Table.parse(raw, size, stock=True)

    def test_reject_plausible_but_modified_stock(self):
        for idx, position in ((0, 0), (8, 56), (15, 32), (27, 48), (28, 0), (28, 40), (31, 16)):
            data = bytearray(self.disk.pack())
            data[2*BLOCK + 128*idx + position] ^= 1
            fix_crcs(data)
            with self.assertRaises(Invalid):
                Table.parse(bytes(data), self.disk.size, stock=True)

    def test_lookalike_guid_is_rejected(self):
        data = bytearray(self.disk.pack())
        data[2*BLOCK+16:2*BLOCK+32] = data[2*BLOCK+144:2*BLOCK+160]
        fix_crcs(data)
        with self.assertRaises(Invalid):
            Table.parse(bytes(data), self.disk.size, stock=True)
