from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from sheng.controller import Controller
from sheng.gpt import Invalid
from sheng.server import SESSION_HEADER, TouchServer
from sheng.storage import Storage
from sheng.usb import tablet
from tests.test_plan import options


class UsbTests(unittest.TestCase):
    def setUp(self):
        self.url = "http://127.0.0.1:12345/#" + "a" * 48
        self.calls = []

    def runner(self, *args):
        self.calls.append(args)
        if args == ("-d", "get-serialno"):
            return "demo-sheng"
        self.assertEqual(args[:2], ("-s", "demo-sheng"))
        cmd = args[2:]
        if cmd == ("get-state",):
            return "device"
        if cmd == ("shell", "getprop", "ro.product.device"):
            return "sheng"
        if cmd == ("reverse", "--list"):
            return "usb tcp:23456 tcp:23456\nusb tcp:12345 tcp:12345"
        return ""

    def test_only_browser_and_own_reverse(self):
        with tablet(12345, self.url, run=self.runner):
            pass
        self.assertEqual([cmd[2:] for cmd in self.calls[3:]], [
            ("reverse", "--no-rebind", "tcp:12345", "tcp:12345"),
            ("shell", "am", "start", "-W", "-a", "android.intent.action.VIEW", "-d", self.url),
            ("reverse", "--list"),
            ("reverse", "--remove", "tcp:12345"),
        ])

    def test_no_cleanup_of_another_mapping(self):
        def fake(*args):
            reply = self.runner(*args)
            return "usb tcp:12345 tcp:12346" if "--list" in args else reply
        with tablet(12345, self.url, run=fake):
            pass
        self.assertFalse(any("--remove" in cmd for cmd in self.calls))

    def test_reject_device_options_or_target(self):
        for url in ("file:///bad", "http://127.0.0.1:12345/#bad", self.url+";"):
            with self.assertRaises(Invalid), tablet(12345, url, run=self.runner):
                self.fail()
        self.assertFalse(self.calls)

        def bad(*args):
            result = self.runner(*args)
            return "other" if result == "sheng" else result
        with self.assertRaises(Invalid), tablet(12345, self.url, run=bad):
            self.fail()
        self.assertFalse(any("reverse" in cmd for cmd in self.calls))

    def test_browser_failure_releases_mapping(self):
        def fail(*args):
            if "am" in args:
                raise Invalid("browser unavailable")
            return self.runner(*args)
        with self.assertRaises(Invalid), tablet(12345, self.url, run=fail):
            self.fail()
        self.assertEqual(self.calls[-1][2:], ("reverse", "--remove", "tcp:12345"))

    def test_multiple_devices_stop_at_discovery(self):
        def fail(*args):
            self.calls.append(args)
            raise Invalid("multiple devices")
        with self.assertRaises(Invalid), tablet(12345, self.url, run=fail):
            self.fail()
        self.assertEqual(self.calls, [("-d", "get-serialno")])


class TransportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        store = Storage(Path(temp.name) / "sim").__enter__()
        self.addCleanup(store.__exit__)
        controller = Controller(store)
        self.addCleanup(controller.close)
        with patch("subprocess.run", side_effect=AssertionError("unexpected external command")):
            self.http = TouchServer(controller)
        self.addCleanup(self.http.server_close)
        self.thread = threading.Thread(target=self.http.serve_forever, args=(.01,))
        self.thread.start()
        self.addCleanup(self.thread.join, 3)
        self.addCleanup(self.http.shutdown)

    def request(self, path, data=None, headers=None):
        c = HTTPConnection(self.http.host, timeout=4)
        if data is not None:
            safe = {SESSION_HEADER: self.http.token, "Content-Type": "application/json",
                    "Origin": self.http.origin}
            c.request("POST", path, data if isinstance(data, bytes) else json.dumps(data), {**safe, **(headers or {})})
        else:
            c.request("GET", path, headers=headers or {})
        r = c.getresponse()
        raw = r.read()
        self.assertNotIn(self.http.token.encode(), raw)
        self.assertIsNone(r.getheader("Access-Control-Allow-Origin"))
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        c.close()
        return r.status, raw

    def test_page_and_session_scope(self):
        self.assertEqual(self.http.server_address[0], "127.0.0.1")
        self.assertIn(b"Sheng MultiBoot", self.request("/")[1])
        self.assertEqual(self.request("/artwork/avatar.jpg")[0], 200)
        for path in ("/api/status", "/.sessions/state.json", "/../start.py", "/index.html"):
            self.assertEqual(self.request(path)[0], 404)
        for headers in ({"Host":"invalid"}, {"Origin":"null"}, {SESSION_HEADER:"bad"},
                        {"Content-Type":"text/plain"}):
            self.assertEqual(self.request("/api/status", {}, headers)[0], 403)

    def test_binary_route_is_fixed_length_and_scoped(self):
        from sheng.gpt import factory
        import uuid
        source = json.loads(self.request("/api/status", {})[1])["source"]
        table = factory(256, uuid.uuid4())
        headers = {"X-Sheng-Stock":source, "Content-Type":"application/octet-stream"}
        self.assertEqual(self.request("/api/geometry", b"x", headers)[0],409)
        self.assertEqual(self.request("/api/status", table.pack(), headers)[0],403)
        self.assertEqual(self.request("/api/geometry", table.pack(), {})[0],403)
        code, payload = self.request("/api/geometry", table.pack(), headers)
        self.assertEqual(code, 200)
        self.assertNotIn(table.uid.hex.encode(), payload)
        self.assertEqual(json.loads(payload)["disk_bytes"], table.size)
        self.assertEqual(self.request("/api/geometry", table.pack(), headers)[0],409)

    def test_body_filter_and_plan(self):
        status, body = self.request("/api/status", {})
        self.assertEqual(status, 200)
        state = json.loads(body)
        self.assertTrue(state["simulation"])
        self.assertFalse(state["usb"])
        req = dict(source=state["source"], settings=options())
        review = self.request("/api/preview", req)
        self.assertEqual(review[0], 200)
        self.assertEqual(json.loads(review[1])["tail"][-1]["name"], "macos")
        for content in (b'{"a":1,"a":2}', b"[1]", b"x"*8193, b'{"disk": "not-a-file"}'):
            self.assertEqual(self.request("/api/status", content)[0], 409)
        self.assertEqual(self.request("/api/confirm", {"ticket":"invalid"})[0], 409)
        self.assertEqual(self.request("/api/flash", {})[0], 409)
        self.assertEqual(self.request("/api/exit", {})[0], 200)
        self.thread.join(2)
        self.assertFalse(self.thread.is_alive())


class CommandTests(unittest.TestCase):
    """Run start.main with the real HTTP server and a fake, synchronous adb."""
    def test_tablet_can_request_page_before_activity_returns(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from subprocess import CompletedProcess
        from urllib.parse import urlsplit
        import start

        calls = []

        def pretend_adb(argv, **kwargs):
            self.assertEqual(argv[0], "adb")
            command = argv[1:]
            calls.append(command)
            output = ""
            if command == ["-d", "get-serialno"]:
                output = "demo-sheng"
            elif command[2:] == ["get-state"]:
                output = "device"
            elif command[2:] == ["shell","getprop","ro.product.device"]:
                output = "sheng"
            elif command[2:4] == ["shell","am"]:
                url = urlsplit(command[-1])
                self.assertEqual(url.hostname, "127.0.0.1")
                headers = {SESSION_HEADER: url.fragment, "Origin": "http://"+url.netloc,
                           "Content-Type": "application/json"}
                conn = HTTPConnection(url.netloc, timeout=3)
                conn.request("GET", "/")
                self.assertIn(b"Sheng MultiBoot", conn.getresponse().read())
                conn.request("POST", "/api/status", "{}", headers)
                state = json.loads(conn.getresponse().read())
                self.assertTrue(state["usb"] and state["simulation"])
                conn.request("POST", "/api/exit", "{}", headers)
                self.assertTrue(json.loads(conn.getresponse().read())["closed"])
                conn.close()
            elif command[2:] == ["reverse","--list"]:
                channel = calls[3][-1]
                output = f"usb {channel} {channel}"
            return CompletedProcess(argv, 0, output, "")

        with tempfile.TemporaryDirectory() as root, patch.object(start, "__file__", str(Path(root)/"start.py")), \
                patch("sys.argv", ["start.py", "--usb"]), patch("subprocess.run", side_effect=pretend_adb), \
                patch("webbrowser.open", side_effect=AssertionError("no desktop browser")), \
                redirect_stdout(StringIO()) as log:
            self.assertEqual(start.main(), 0)
            self.assertNotIn("demo-sheng", log.getvalue())
            self.assertNotIn("http://", log.getvalue())
        self.assertEqual(len(calls), 7)
        self.assertEqual(calls[-1][2:], ["reverse", "--remove", calls[3][-1]])
