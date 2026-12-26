import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import uuid

from sheng import esp, payloads
from sheng.gpt import BLOCK, GIB, Invalid, factory
from sheng.plan import plan
from tests.test_plan import LAYOUTS, options


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.source = factory(512, uuid.uuid4())
        self.work = plan(self.source, options())
        self.volumes, self.files = payloads.fixtures(self.work)
        self.prefix = esp.build(self.files, self.work.esp.first, 123)

    def test_all_layouts_pair_correctly(self):
        for names in LAYOUTS:
            w = plan(self.source, options(names, theme="dark", remember_last=True))
            objects, files = payloads.fixtures(w)
            prefix = esp.build(files, w.esp.first, 456)
            found = esp.read_files(prefix)
            self.assertEqual(files, found)
            self.assertEqual(payloads.config(found[payloads.CONFIG]),
                             {k: v for k, v in w.settings.items() if k != "sizes"})
            if "macos" in names:
                payloads.check_mac(objects.get("macos", objects["userdata"]), files[payloads.KERNEL+".vroot"])
            else:
                self.assertFalse(any("UniXNU" in path for path in files))
            if "windows" in names:
                payloads.check_windows(w, objects["win11"], files[payloads.BCD])
            else:
                self.assertFalse(any("Microsoft" in path for path in files))
            self.assertEqual("winstage" in objects, "windows" in names and len(names.split()) == 2)

    def test_fat_damage(self):
        for index in (510, BLOCK+20, esp.RESERVED*BLOCK+1, esp.DATA*BLOCK+64+13):
            raw = bytearray(self.prefix)
            raw[index] ^= 1
            with self.assertRaises(Invalid):
                esp.read_files(bytes(raw))
        with self.assertRaises(Invalid):
            esp.read_files(self.prefix[:-BLOCK])

    def test_mismatched_payloads(self):
        root = self.volumes["macos"]
        policy = self.files[payloads.KERNEL+".vroot"]
        for index in range(7):
            bad = bytearray(root)
            bad[index*BLOCK] ^= 1
            with self.assertRaises(Invalid):
                payloads.check_mac(bad, policy)
        with self.assertRaises(Invalid):
            payloads.check_mac(root, bytes(len(policy)))
        with self.assertRaises(Invalid):
            payloads.check_windows(self.work, self.volumes["win11"], b"bad")

    @unittest.skipUnless(os.name == "posix" and shutil.which("fsck.fat") and shutil.which("mtype"),
                         "optional dosfstools and mtools not installed")
    def test_external_fat_tools(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "test.img"
            with path.open("xb") as file:
                file.write(self.prefix)
                file.truncate(GIB)
            subprocess.run(["fsck.fat", "-n", str(path)], check=True, capture_output=True)
            for name, expected in self.files.items():
                actual = subprocess.check_output(["mtype", "-i", str(path), "::/" + name])
                self.assertEqual(actual, expected)
