"""Stock -> private sparse candidate -> verified virtual boot selection.

The only writable disk is an exclusively created, application-owned file. A
restart can replay a stage if each affected block is old or already correct.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from uuid import UUID

from . import esp, payloads
from .gpt import BLOCK, GIB, Part, Table, digest, factory, require
from .plan import Plan, canonical
from .storage import Storage, durable, read_at, scan_allocated, sparse, write_at


def read_tables(file, size):
    require(os.fstat(file.fileno()).st_size == size, "模拟盘长度发生变化")
    return read_at(file, 0, 6*BLOCK) + read_at(file, size-5*BLOCK, 5*BLOCK)


def sentinels(table: Table):
    """All non-zero stock extents, including stale data near the original end."""
    table.validate(stock=True)
    raw = table.pack()
    yield 0, raw[:6*BLOCK]
    yield table.size-5*BLOCK, raw[6*BLOCK:]
    for part in table.parts:
        for label, offset in (("first", part.offset), ("last", part.last*BLOCK)):
            yield offset, payloads.marker(part.name + " " + label, table.uid.hex)
    yield table.tail[0].offset + 8*BLOCK, payloads.marker("old userdata sample", table.uid.hex)


def check_original(store: Storage, table: Table, *, deep=False):
    with store.open(store.name(table.uid.hex, "stock")) as file:
        actual = Table.parse(read_tables(file, table.size), table.size, stock=True)
        require(actual == table, "初始 GPT 与本次演练不符")
        for offset, data in sentinels(table):
            require(read_at(file, offset, len(data)) == data, "原厂模拟盘样本发生变化")
        if deep:
            scan_allocated(file, table.size, sentinels(table))
    return actual


def make_stock(store: Storage, gb: int | None, identifier: str, *, sectors=None):
    name = store.name(identifier, "stock")
    table = factory(gb, UUID(hex=identifier), sectors=sectors)
    with store.new(name) as file:
        sparse(file, table.size)
        for offset, data in sentinels(table):
            write_at(file, offset, data)
    return check_original(store, table)


@dataclass(frozen=True)
class Delta:
    offset: int
    before: bytes
    after: bytes
    stage: str
    label: str

    def verify(self, file, done, pending):
        data = read_at(file, self.offset, len(self.before))
        if data == (self.after if self.stage in done else self.before):
            return
        if self.stage == pending:
            # Replay only complete old or new 4 KiB blocks. Reject unknown bytes.
            for i in range(0, len(data), BLOCK):
                require(data[i:i+BLOCK] in (self.before[i:i+BLOCK], self.after[i:i+BLOCK]),
                        f"{self.label} 存在未知写入，请还原模拟盘")
            return
        require(False, f"{self.label} 回读不符，已停止写入")


class Transaction:
    def __init__(self, store: Storage, work: Plan, identifier: str):
        self.store = store
        self.work = work
        self.trial = store.name(identifier, "trial")
        self.backup = store.name(identifier, "backup")
        self.choice = store.name(identifier, "choice")
        self.volumes, self.files = payloads.fixtures(work)
        require(work.esp.size == GIB, "ESP 大小不正确")
        self.prefix = esp.build(self.files, work.esp.first, int(work.fingerprint[:8], 16))
        self.stages = [
            ("backup", "备份原厂布局并创建副本"),
            ("secondary", "写入并核对备份 GPT"),
            ("primary", "写入并核对主 GPT"),
            ("clear", "重置模拟数据与加密元数据"),
        ]
        if "macos" in work.settings["systems"]:
            self.stages.append(("macos", "写入 macOS 测试卷"))
        if "windows" in work.settings["systems"]:
            self.stages.append(("windows", "写入 Windows 测试卷"))
        self.stages.extend([
            ("esp", "建立 FAT32 启动分区"),
            ("verify", "核对分区、卷摘要与菜单"),
            ("activate", "启用模拟启动菜单"),
        ])
        self.deltas = sorted(self._deltas(), key=lambda d: d.offset)
        last = 0
        for d in self.deltas:
            require(last <= d.offset and len(d.before) == len(d.after) and
                    d.offset+len(d.after) <= work.original.size and
                    d.stage in {"guard", *(s[0] for s in self.stages)}, "模拟写入计划越界或冲突")
            last = d.offset + len(d.after)
        self.activation = canonical(dict(version=1, simulation=True, plan=work.fingerprint,
                                         config=digest(self.files[payloads.CONFIG])))

    def _deltas(self):
        w = self.work
        old = dict(sentinels(w.original))
        new = w.target.pack()
        yield Delta(0, old.pop(0), new[:6*BLOCK], "primary", "主 GPT")
        offset = w.target.size-5*BLOCK
        yield Delta(offset, old.pop(offset), new[6*BLOCK:], "secondary", "备份 GPT")
        meta = w.original.part("metadata")
        for offset, block in old.items():
            if meta.offset <= offset <= meta.last*BLOCK:
                yield Delta(offset, block, bytes(BLOCK), "clear", "metadata")
            elif offset < w.original.tail[0].offset:
                yield Delta(offset, block, block, "guard", "固定分区边界")
            elif offset != w.original.tail[0].offset:
                yield Delta(offset, block, bytes(BLOCK), "clear", "旧 userdata 样本")

        def payload(part: Part, data, step):
            require(0 < len(data) < part.size and len(data) % BLOCK == 0, "演练对象超出分区")
            previous = old.get(part.offset, b"").ljust(len(data), b"\0")
            return Delta(part.offset, previous, data, step, part.name)

        for p in w.target.tail:
            owner = w.owners[p.name]
            if owner == "boot":
                yield payload(p, self.prefix, "esp")
            else:
                step = {"hyperos": "clear", "macos": "macos", "windows": "windows", "winpe": "windows"}
                yield payload(p, self.volumes[p.name], step[owner])
            # The final LBA already contains a stock userdata canary cleared above.
            if p.last != w.target.last:
                yield Delta(p.last*BLOCK, bytes(BLOCK), bytes(BLOCK), "guard", p.name + " 尾部")

    def _prepare(self):
        original = check_original(self.store, self.work.original, deep=True)
        self.store.store_once(self.backup, original.pack())
        if not self.store.exists(self.trial):
            with self.store.open(self.store.name(original.uid.hex, "stock")) as src:
                with self.store.new(self.trial) as dst:
                    sparse(dst, original.size)
                    for off, expected in sentinels(original):
                        block = read_at(src, off, len(expected))
                        require(block == expected, "原始数据在备份期间发生了变化")
                        write_at(dst, off, block)

    def _verify(self, file, count, *, replay=False):
        w = self.work
        self.store.check(self.backup, w.original.pack())
        done = {name for name, _ in self.stages[:count]}
        pending = self.stages[count][0] if replay and count < len(self.stages) else None
        require(os.fstat(file.fileno()).st_size == w.target.size, "候选模拟盘大小不正确")
        for d in self.deltas:
            d.verify(file, done, pending)
        if "primary" in done:
            pair = read_tables(file, w.target.size)
            require(Table.parse(pair, w.target.size) == w.target, "目标 GPT 与方案不一致")
        if "activate" in done or self.store.exists(self.choice):
            require("activate" in done or pending == "activate", "启动菜单过早切换")
            self.store.check(self.choice, self.activation)
        if "esp" not in done:
            return None
        saved = esp.read_files(read_at(file, w.esp.offset, len(self.prefix)))
        require(saved == self.files, "启动文件与方案不一致")
        for name, data in self.volumes.items():
            actual = read_at(file, w.target.part(name).offset, len(data))
            if w.owners[name] == "macos":
                payloads.check_mac(actual, saved[payloads.KERNEL + ".vroot"])
            if name == "win11":
                payloads.check_windows(w, actual, saved[payloads.BCD])
        menu = payloads.config(saved[payloads.CONFIG])
        require(menu == {k: v for k, v in w.settings.items() if k != "sizes"}, "菜单与方案不一致")
        return dict(menu=menu, target_sha256=digest(pair), config_sha256=digest(saved[payloads.CONFIG]),
                    esp_files=sorted(saved), protected_boundaries=sum(
                        d.label == "固定分区边界" for d in self.deltas),
                    payloads={n: digest(obj) for n, obj in self.volumes.items()})

    def _scan(self):
        with self.store.open(self.trial) as reader:
            return scan_allocated(reader, self.work.target.size, ((d.offset, d.after) for d in self.deltas))

    def verify_complete(self):
        check_original(self.store, self.work.original, deep=True)
        with self.store.open(self.trial) as file:
            report = self._verify(file, len(self.stages))
        report["scan"] = self._scan()
        return report

    def advance(self, count):
        """Run and read back one stage. The caller checkpoints count+1 afterwards."""
        require(type(count) is int and 0 <= count < len(self.stages), "断点超出任务范围")
        check_original(self.store, self.work.original)
        key = self.stages[count][0]
        if key == "backup":
            self._prepare()
        writes = [d for d in self.deltas if d.stage == key]
        with self.store.open(self.trial, writable=bool(writes)) as file:
            self._verify(file, count, replay=True)
            if writes:
                for d in writes:
                    write_at(file, d.offset, d.after)
                durable(file)
            if key in ("verify", "activate"):
                coverage = self._scan()
            if key == "activate":
                check_original(self.store, self.work.original, deep=True)
                self.store.store_once(self.choice, self.activation)
            result = self._verify(file, count+1)
            if key in ("verify", "activate"):
                result["scan"] = coverage
            return result
