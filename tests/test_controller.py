from pathlib import Path
import tempfile
import unittest

from sheng.controller import Controller
from sheng.gpt import Invalid
from sheng.storage import Storage
from tests.test_plan import options


class ControllerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "session"
        self.time = 0.0
        self.store = Storage(self.path).__enter__()
        self.addCleanup(self.store.__exit__)
        self.app = Controller(self.store, interval=0, clock=lambda: self.time)
        self.addCleanup(lambda: self.app.close())
        self.state = self.app.request("status", {})

    def arm(self):
        request = dict(source=self.state["source"], settings=options())
        review = self.app.request("preview", request)
        ticket = self.app.request("hold", {**request, "plan": review["id"]})
        return dict(ticket=ticket["ticket"])

    def install(self):
        body = self.arm()
        self.time += 2
        return self.app.request("confirm", body)

    def test_hold_is_timed_expiring_cancelable_and_single_use(self):
        for length in (0, 1.99, 21):
            token = self.arm()
            self.time += length
            with self.assertRaises(Invalid):
                self.app.request("confirm", token)
            self.assertEqual(self.state, self.app.request("status", {}))
        a, b = self.arm(), self.arm()
        self.time += 3
        with self.assertRaises(Invalid):
            self.app.request("confirm", a)
        self.app.request("cancel", b)
        with self.assertRaises(Invalid):
            self.app.request("confirm", b)
        c = self.arm()
        self.time += 3
        self.app.request("confirm", c)
        with self.assertRaises(Invalid):
            self.app.request("confirm", c)

    def test_changed_plan_source_or_capacity(self):
        request = dict(source=self.state["source"], settings=options())
        review = self.app.request("preview", request)
        request["settings"]["timeout"] = 3
        with self.assertRaises(Invalid):
            self.app.request("hold", dict(**request, plan=review["id"]))
        token = self.arm()
        new = self.app.request("capacity", dict(source=self.state["source"], capacity=256))
        self.assertEqual(new["capacity"], 256)
        self.time += 2.5
        with self.assertRaises(Invalid):
            self.app.request("confirm", token)
        with self.assertRaises(Invalid):
            self.app.request("preview", request)
        self.assertEqual(len(list(self.path.glob("*.stock"))), 1)
        self.assertEqual(len(list(self.path.glob("*.trial"))), 0)

    def test_restart_and_restore(self):
        self.app.interval = 5
        state = self.install()
        job = dict(job=state["job"])
        self.app.request("pause", job)
        self.app.close()
        self.app = Controller(self.store, interval=0)
        self.assertEqual(self.app.request("status", {})["phase"], "paused")
        with self.assertRaises(Invalid):
            self.app.request("resume", {**job, "settings": options("macos windows")})
        with self.assertRaises(Invalid):
            self.app.request("restore", dict(job="other"))
        self.app.request("resume", job)
        self.app.thread.join(10)
        self.assertEqual(self.app.request("status", {})["phase"], "complete")
        self.app.request("boot", dict(**job, system="windows"))
        self.app.close()
        self.app = Controller(self.store)
        result = self.app.request("status", {})
        self.assertEqual(result["last"], "windows")
        self.assertEqual(self.app.request("restore", job), self.state)
        self.assertFalse(list(self.path.glob("*.trial")))
        with self.assertRaises(Invalid):
            self.app.request("resume", job)

    def test_post_install_damage_blocks_virtual_boot(self):
        state = self.install()
        self.app.thread.join(10)
        tx = self.app.tx
        with self.store.open(tx.trial, writable=True) as disk:
            disk.seek(tx.work.esp.offset)
            disk.write(b"bad")
        with self.assertRaises(Invalid):
            self.app.request("boot", dict(job=state["job"], system="windows"))
        self.assertEqual(self.app.request("status", {})["phase"], "blocked")
        self.assertEqual(self.app.request("restore", dict(job=state["job"])), self.state)

    def test_journal_damage_is_not_silently_reinitialized(self):
        self.app.close()
        path = self.path / "state.json"
        path.write_bytes(path.read_bytes().replace(b"512", b"256"))
        with self.assertRaises(Invalid):
            Controller(self.store)

    def test_strict_job_id_and_controller_shutdown(self):
        state = self.install()
        self.app.thread.join(10)
        with self.assertRaises(Invalid):
            self.app.request("boot", dict(job=state["job"], system="other"))
        with self.assertRaises(Invalid):
            self.app.request("resume", dict(job=state["job"]))
        self.app.close()
        with self.assertRaises(Invalid):
            self.app.request("status", {})
