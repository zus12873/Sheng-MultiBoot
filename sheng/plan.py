"""Compute only the four sheng first-install layouts accepted by the touch flow."""
from __future__ import annotations

from dataclasses import dataclass
import json

from .gpt import ALIGN, GIB, PER_GIB, START, Table, digest, require

NAMES = {"hyperos": "HyperOS", "macos": "macOS", "windows": "Windows 11"}
MINIMUM = {"hyperos": 32, "macos": 64, "windows": 64}
STAGE_GIB = 9


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


@dataclass(frozen=True)
class Plan:
    original: Table
    target: Table
    settings: dict
    owners: dict
    limits: dict

    @property
    def esp(self):
        return self.target.part("winesp" if "windows" in self.settings["systems"] else "macos_esp")

    @property
    def fingerprint(self):
        return digest(self.original.pack() + self.target.pack() + canonical(self.settings))

    def boot_config(self) -> bytes:
        s = self.settings
        return (f"systems={','.join(s['systems'])}\ndefault={NAMES[s['default']]}\n"
                f"timeout={s['timeout']}\nlang=zh\ntheme={s['theme']}\n"
                f"remember_last={int(s['remember_last'])}\n").encode()

    def describe(self):
        return dict(
            id=self.fingerprint, settings=self.settings, limits=self.limits,
            input_sha256=digest(self.original.pack()), target_sha256=digest(self.target.pack()),
            stock_bytes=self.original.tail[0].size, disk_bytes=self.original.size,
            external_winpe=len(self.settings["systems"]) == 3,
            tail=[dict(slot=i, name=p.name, owner=self.owners[p.name], first=p.first, last=p.last,
                       bytes=p.size) for i, p in enumerate(self.target.tail, 29)],
        )


def plan(table: Table, request: dict) -> Plan:
    table.validate(stock=True)
    fields = {"systems", "sizes", "default", "theme", "timeout", "remember_last"}
    require(type(request) is dict and request.keys() == fields, "方案字段缺失或多余")
    systems = request["systems"]
    require(type(systems) is list and 2 <= len(systems) <= 3 and
            all(type(x) is str and x in NAMES for x in systems) and len(set(systems)) == len(systems),
            "请选择两个或三个不同的系统")
    require(request["default"] in systems and request["theme"] in ("light", "dark") and
            type(request["timeout"]) is int and 0 <= request["timeout"] <= 60 and
            type(request["remember_last"]) is bool, "默认系统、主题或启动设置有误")
    # In the desktop-only layout SHNGROOT replaces Android data in slot 29.
    primary = "hyperos" if "hyperos" in systems else "macos"
    adjustable = [x for x in ("windows", "macos") if x in systems and x != primary]
    reserve = STAGE_GIB if "windows" in systems and len(systems) == 2 else 0
    boundary = (table.last + 1) // ALIGN * ALIGN
    pool = (boundary - START) // PER_GIB - 1 - reserve
    available = pool - MINIMUM[primary]
    require(available >= sum(MINIMUM[x] for x in adjustable), "容量不足，无法容纳所选组合")
    proposed = request["sizes"]
    require(type(proposed) is dict and (not proposed or set(proposed) == set(adjustable)),
            "请完整设置可调整的分区，或使用自动分配")
    if not proposed:
        each = min(available // len(adjustable), max(64, pool // len(systems) // 4 * 4))
        proposed = dict.fromkeys(adjustable, each)
    sizes = dict(proposed)
    require(all(type(n) is int and MINIMUM[x] <= n <= 1024 for x, n in sizes.items()),
            "桌面系统容量至少为 64 GiB，且应为整数")
    require(sum(sizes.values()) <= available,
            f"{NAMES[primary]} 至少需要保留 {MINIMUM[primary]} GiB，请调小其他分区")
    limits = {x: available - sum(sizes.values()) + n for x, n in sizes.items()}

    tail = [("userdata", START)]
    esp = "winesp" if "windows" in systems else "macos_esp"
    owners = {"userdata": primary, esp: "boot"}
    cursor = boundary - (1 + reserve + sum(sizes.values())) * PER_GIB
    tail.append((esp, cursor))
    cursor += PER_GIB
    for owner in adjustable:
        name = "win11" if owner == "windows" else "macos"
        tail.append((name, cursor))
        owners[name] = owner
        cursor += sizes[owner] * PER_GIB
    if reserve:
        tail.append(("winstage", cursor))
        owners["winstage"] = "winpe"

    target = table.with_tail(tail)
    for p in target.tail:
        require(p.size >= MINIMUM.get(owners[p.name], 0) * GIB, "对齐后分区容量不足")
    return Plan(table, target, {**request, "systems": systems[:], "sizes": sizes}, owners, limits)
