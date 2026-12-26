import itertools
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import uuid

from sheng import payloads
from sheng.gpt import BLOCK, CAPACITIES, Invalid, Table
from sheng.plan import plan
from sheng.storage import Storage, read_at, write_at
from sheng.transaction import Transaction, check_original, make_stock, read_tables
from tests.test_plan import LAYOUTS, options


class TransactionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "run"
        self.store = Storage(self.path).__enter__()
        self.addCleanup(self.store.__exit__)
        self.stock = make_stock(self.store, 512, uuid.uuid4().hex)

    def new(self, names="hyperos macos windows"):
        return Transaction(self.store, plan(self.stock, options(names)), uuid.uuid4().hex)

    def test_full_sku_matrix(self):
        for gb, names in itertools.product(CAPACITIES, LAYOUTS):
            with self.subTest(gb=gb, systems=names):
                self.stock = make_stock(self.store, gb, uuid.uuid4().hex)
                tx = self.new(names)
                for count in range(len(tx.stages)):
                    self.assertFalse(self.store.exists(tx.choice))
                    tx.advance(count)
                result = tx.verify_complete()
                self.assertEqual(result["protected_boundaries"], 54)
                self.assertEqual(result["menu"]["systems"], names.split())
                self.assertEqual(check_original(self.store, self.stock), self.stock)
                self.assertEqual(self.store.path(tx.backup).read_bytes(), self.stock.pack())
                with self.store.open(tx.trial) as disk:
                    raw = read_tables(disk, self.stock.size)
                    self.assertEqual(Table.parse(raw, self.stock.size), tx.work.target)
                    self.assertEqual(read_at(disk, self.stock.part("metadata").offset, BLOCK), bytes(BLOCK))
                    self.assertEqual(read_at(disk, self.stock.tail[0].offset+8*BLOCK, BLOCK), bytes(BLOCK))
                    self.assertEqual(read_at(disk, self.stock.last*BLOCK, BLOCK), bytes(BLOCK))
                    marker = read_at(disk, self.stock.tail[0].offset, BLOCK)
                    self.assertTrue(marker.startswith(payloads.NOTE if "hyperos" in names else b"SHNGROOT"))
                    if os.name != "nt":
                        self.assertLess(os.fstat(disk.fileno()).st_blocks * 512, 256 << 20)
                for name in (tx.trial, tx.choice, tx.backup, self.store.name(self.stock.uid.hex, "stock")):
                    self.store.retire(name)

    def test_restart_after_each_write_before_checkpoint(self):
        for names in LAYOUTS:
            tx = self.new(names)
            for index, (step, _) in enumerate(tx.stages):
                with self.subTest(names=names, stage=step):
                    tx.advance(index)
                    # Simulate loss before the new stage number is journaled.
                    again = Transaction(self.store, tx.work, tx.trial.split(".")[0])
                    again.advance(index)
            tx.verify_complete()

    def test_interrupted_multiblock_writes(self):
        tx = self.new()
        for index, (step, _) in enumerate(tx.stages):
            if step in {"secondary", "primary", "clear", "macos", "windows", "esp"}:
                d = next(x for x in tx.deltas if x.stage == step)
                with self.store.open(tx.trial, writable=True) as out:
                    write_at(out, d.offset, d.after[:BLOCK])
            tx.advance(index)
        tx.verify_complete()

    def test_saved_pair_never_claims_success_between_gpts(self):
        tx = self.new()
        tx.advance(0)
        tx.advance(1)
        with self.store.open(tx.trial) as f:
            raw = read_tables(f, self.stock.size)
            self.assertEqual(raw[:6*BLOCK], self.stock.pack()[:6*BLOCK])
            self.assertEqual(raw[6*BLOCK:], tx.work.target.pack()[6*BLOCK:])
            with self.assertRaises(Invalid):
                Table.parse(raw, self.stock.size)
        self.assertFalse(self.store.exists(tx.choice))
        tx.advance(2)
        with self.store.open(tx.trial) as f:
            self.assertEqual(read_tables(f, self.stock.size), tx.work.target.pack())

    def test_reject_corruption_and_keep_stock(self):
        for loc in ("guard", "secondary", "esp", "primary", "macos", "windows"):
            with self.subTest(location=loc):
                tx = self.new()
                d = next(d for d in tx.deltas if d.stage == loc)
                for idx, (name, _) in enumerate(tx.stages):
                    if name == "activate":
                        break
                    tx.advance(idx)
                with self.store.open(tx.trial, writable=True) as f:
                    write_at(f, d.offset, b"x"*BLOCK)
                with self.assertRaises(Invalid):
                    tx.advance(idx)
                self.assertFalse(self.store.exists(tx.choice))
                self.assertEqual(check_original(self.store, self.stock), self.stock)

    def test_interrupted_stage_rejects_foreign_bytes(self):
        tx = self.new()
        tx.advance(0)
        with self.store.open(tx.trial, writable=True) as f:
            write_at(f, self.stock.size - BLOCK, b"x"*BLOCK)
        with self.assertRaises(Invalid):
            tx.advance(1)
        self.assertFalse(self.store.exists(tx.choice))

    def test_changed_backup_and_disk_length_block_resume(self):
        tx = self.new()
        tx.advance(0)
        self.store.path(tx.backup).write_bytes(b"bad")
        with self.assertRaises(Invalid):
            tx.advance(1)
        tx = self.new()
        tx.advance(0)
        with self.store.open(tx.trial, writable=True) as f:
            f.truncate(1024)
        with self.assertRaises(Invalid):
            tx.advance(1)

    def test_wrong_files_links_and_writer_lock(self):
        name = self.store.name(self.stock.uid.hex, "stock")
        with self.assertRaises(Invalid):
            self.store.open(name, writable=True)
        for filename in ("../../other", "stock", "/dev/null", "other.trial", "state.json/../state.json"):
            with self.assertRaises(Invalid):
                self.store.open(filename)
        with self.assertRaises(Invalid):
            with Storage(self.path):
                self.fail("second writer")
        tx = self.new()
        if os.name == "posix":
            self.store.path(tx.trial).symlink_to(self.store.path(name))
            with self.assertRaises(Invalid):
                tx.advance(0)
            self.store.path(tx.trial).unlink()
            os.link(self.store.path(name), self.store.path(tx.trial))
            with self.assertRaises(Invalid):
                tx.advance(0)
            self.store.path(tx.trial).unlink()
            check_original(self.store, self.stock)

    @unittest.skipUnless(hasattr(os, "SEEK_DATA"), "no filesystem extent support")
    def test_unplanned_writes_between_sentinels_block_activation(self):
        tx = self.new()
        for count in range(len(tx.stages)-1):
            report = tx.advance(count)
        if report["scan"] != "allocated":
            self.skipTest("filesystem does not report allocated ranges")
        with self.store.open(tx.trial, writable=True) as f:
            write_at(f, self.stock.part("super").offset + 12345*BLOCK, b"x"*BLOCK)
        with self.assertRaisesRegex(Invalid, "窗口以外"):
            tx.advance(count+1)
        self.assertFalse(self.store.exists(tx.choice))

    def test_changed_original_never_writes(self):
        tx = self.new()
        path = self.store.path(self.store.name(self.stock.uid.hex, "stock"))
        with path.open("r+b") as file:
            write_at(file, self.stock.part("super").offset, b"x"*BLOCK)
        with self.assertRaises(Invalid):
            tx.advance(0)
        self.assertFalse(self.store.exists(tx.trial))

    @unittest.skipUnless(shutil.which("mtype"), "optional mtools not installed")
    def test_independent_readback_from_actual_lun0(self):
        tx = self.new()
        for index in range(len(tx.stages)):
            tx.advance(index)
        image = str(self.store.path(tx.trial)) + "@@" + str(tx.work.esp.offset)
        for name, data in tx.files.items():
            self.assertEqual(subprocess.check_output(["mtype", "-i", image, "::/"+name]), data)
