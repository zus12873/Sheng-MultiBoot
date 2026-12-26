"""One persistent simulation, one writer, and no client-authoritative disk geometry."""
from __future__ import annotations

import secrets
import threading
import time
import uuid

from .gpt import CAPACITIES, Invalid, digest, factory, imported_sectors, require
from .plan import plan
from .storage import Storage
from .transaction import Transaction, check_original, make_stock

HOLD_SECONDS = 2
HOLD_EXPIRY = 20


def fields(body, *keys):
    require(type(body) is dict and set(body) == set(keys), "操作参数不完整或多余")


def failure(error):
    if isinstance(error, Invalid):
        return str(error)
    if isinstance(error, OSError):
        return "模拟文件读取或写入失败，请检查电脑的可用空间和文件权限"
    return "演练校验未通过，请还原模拟盘后重试"


class Controller:
    def __init__(self, store: Storage, *, interval=0.36, clock=time.monotonic):
        self.store = store
        self.lock = threading.RLock()
        self.interval = interval
        self.clock = clock
        self.hold = None
        self.stop = threading.Event()
        self.thread = None
        self.busy = False
        self.closed = False
        self.error = ""
        self.result = None
        self.tx = None
        state = store.load()
        if state is None:
            self._new_disk(512)
            return
        extra = ["sectors"] if state.get("capacity") is None else []
        fields(state, "version", "capacity", "stock", "job", *extra)
        require(type(state["version"]) is int and state["version"] == 1,
                "演练记录版本不兼容")
        store.name(state["stock"], "stock")
        table = factory(state["capacity"], uuid.UUID(hex=state["stock"]), sectors=state.get("sectors"))
        self.table = check_original(store, table)
        self.state = state
        job = state["job"]
        if job is not None:
            fields(job, "id", "plan", "settings", "count", "last")
            self.tx = Transaction(store, plan(self.table, job["settings"]), job["id"])
            require(job["plan"] == self.tx.work.fingerprint and type(job["count"]) is int and
                    0 <= job["count"] <= len(self.tx.stages) and
                    (job["last"] is None or (job["last"] in self.tx.work.settings["systems"] and
                     job["count"] == len(self.tx.stages))), "演练记录与方案不一致")
            if job["count"] == len(self.tx.stages):
                try:
                    self.result = self.tx.verify_complete()
                except (OSError, ValueError) as e:
                    self.error = failure(e)

    def _new_disk(self, capacity, *, sectors=None):
        stock = uuid.uuid4().hex
        table = make_stock(self.store, capacity, stock, sectors=sectors)
        state = dict(version=1, capacity=capacity, stock=stock, job=None)
        if sectors is not None:
            state["sectors"] = sectors
        self.store.save(state)
        self.state, self.table = state, table
        self.hold = None

    def _journal(self, job):
        updated = {**self.state, "job": job}
        self.store.save(updated)
        self.state = updated

    def _status(self):
        job = self.state["job"]
        base = dict(capacity=self.state["capacity"], capacities=list(CAPACITIES),
                    source=digest(self.table.pack()), device="sheng", simulation=True,
                    stock_bytes=self.table.tail[0].size, disk_bytes=self.table.size, error=self.error)
        if not job:
            return dict(**base, phase="ready")
        stages = self.tx.stages
        if self.busy:
            phase = "pausing" if self.stop.is_set() else "installing"
        elif self.result is not None:
            phase = "complete"
        elif self.error:
            phase = "blocked"
        else:
            phase = "paused"
        return dict(**base, phase=phase, job=job["id"], count=job["count"], last=job["last"],
                    stages=[label for _, label in stages], review=self.tx.work.describe(), result=self.result)

    def _source(self, body):
        require(not self.tx and body["source"] == digest(self.table.pack()),
                "该页对应的模拟盘已变化，请刷新页面")
        check_original(self.store, self.table)

    def _job(self, body):
        job = self.state["job"]
        require(job and body["job"] == job["id"], "演练已变更，请刷新页面")
        return job

    def _start(self):
        self.stop.clear()
        self.busy = True
        self.error = ""
        self.thread = threading.Thread(target=self._run, name="sheng-writer", daemon=False)
        self.thread.start()

    def _run(self):
        try:
            while not self.stop.is_set():
                with self.lock:
                    job = self.state["job"]
                    count = job["count"]
                report = self.tx.advance(count)
                with self.lock:
                    self._journal({**job, "count": count+1})
                    if count+1 == len(self.tx.stages):
                        self.result = report
                        return
                # Allow people to see each verified phase and pause at a checkpoint.
                self.stop.wait(self.interval)
        except Exception as exc:
            with self.lock:
                self.error = failure(exc)
        finally:
            with self.lock:
                self.busy = False

    def close(self):
        with self.lock:
            self.closed = True
            self.hold = None
            self.stop.set()
            thread = self.thread
        if thread:
            thread.join()

    def _request(self, action, body):
        if action == "status":
            fields(body)
            return self._status()
        if action == "geometry":
            fields(body, "source", "data")
            self._source(body)
            sectors = imported_sectors(body["data"])
            if sectors is None:
                self.hold = None
                return {**self._status(), "template": True}
            old = self.state["stock"]
            self._new_disk(None, sectors=sectors)
            self.store.retire(self.store.name(old, "stock"))
            return self._status()
        if action == "capacity":
            fields(body, "source", "capacity")
            self._source(body)
            require(type(body["capacity"]) is int and body["capacity"] in CAPACITIES,
                    "请选择支持的模拟容量")
            old = self.state["stock"]
            if body["capacity"] != self.state["capacity"]:
                self._new_disk(body["capacity"])
                self.store.retire(self.store.name(old, "stock"))
            return self._status()
        if action == "preview":
            fields(body, "source", "settings")
            self._source(body)
            return plan(self.table, body["settings"]).describe()
        if action == "hold":
            fields(body, "source", "settings", "plan")
            self._source(body)
            work = plan(self.table, body["settings"])
            require(work.fingerprint == body["plan"], "方案已改变，请重新核对")
            token = secrets.token_hex(24)
            self.hold = (token, self.clock(), work)
            return dict(ticket=token, seconds=HOLD_SECONDS)
        if action in ("cancel", "confirm"):
            fields(body, "ticket")
            require(self.hold and type(body["ticket"]) is str and
                    self.hold[0] == body["ticket"], "长按已取消或失效，请重新确认")
            _, started, work = self.hold
            self.hold = None
            if action == "cancel":
                return self._status()
            require(HOLD_SECONDS <= self.clock()-started <= HOLD_EXPIRY, "请持续长按 2 秒确认")
            require(not self.tx and check_original(self.store, work.original) == self.table,
                    "原厂布局已改变，请重新核对")
            identifier = uuid.uuid4().hex
            tx = Transaction(self.store, work, identifier)
            self._journal(dict(id=identifier, plan=work.fingerprint, settings=work.settings,
                               count=0, last=None))
            self.tx = tx
            self._start()
            return self._status()
        if action == "boot":
            fields(body, "job", "system")
            job = self._job(body)
            require(self.result and not self.busy, "首装尚未完成")
            system = body["system"]
            try:
                verified = self.tx.verify_complete()
            except (OSError, ValueError) as e:
                self.error, self.result = failure(e), None
                raise Invalid(self.error) from e
            require(system in verified["menu"]["systems"], "该系统不在菜单中")
            self._journal({**job, "last": system})
            return self._status()
        if action in ("pause", "resume", "restore"):
            fields(body, "job")
            job = self._job(body)
            if action == "pause":
                if self.busy:
                    self.stop.set()
                return self._status()
            require(not self.busy, "请等待当前阶段完成")
            check_original(self.store, self.table, deep=True)
            if action == "resume":
                require(not self.result and job["count"] < len(self.tx.stages), "当前阶段无法续装")
                self._start()
                return self._status()
            # Switching back to the immutable source is the rollback commit.
            previous = self.tx
            self._journal(None)
            self.tx = self.result = self.hold = None
            self.error = ""
            for name in (previous.trial, previous.choice, previous.backup):
                self.store.retire(name)
            return self._status()
        raise Invalid("未知操作")

    def request(self, action, body):
        with self.lock:
            require(not self.closed, "演练会话已结束")
            return self._request(action, body)
