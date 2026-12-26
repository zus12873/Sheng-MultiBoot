"""ADB transports only a loopback URL. This module never writes tablet storage."""
from __future__ import annotations

from contextlib import contextmanager
import re
import subprocess
import sys

from .gpt import Invalid, require


def adb(*args):
    try:
        result = subprocess.run(["adb", *args], capture_output=True, text=True, errors="replace",
                                timeout=20, check=False)
    except FileNotFoundError as e:
        raise Invalid("请安装 Android SDK Platform-Tools 并将 adb 加入 PATH") from e
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Invalid("ADB 执行失败或超时，请检查 USB 连接") from e
    if result.returncode or "Error:" in result.stdout or "Error:" in result.stderr:
        raise Invalid("ADB 连接失败，请只连接一台已授权 USB 调试的 sheng，并确认可打开浏览器")
    return result.stdout.strip()


@contextmanager
def tablet(port, url, *, run=adb):
    require(type(port) is int and 1024 <= port <= 65535 and
            re.fullmatch(rf"http://127\.0\.0\.1:{port}/#[0-9a-f]{{48}}", url),
            "会话地址无效")
    # -d selects a single physical USB device and fails if there is more than one.
    serial = run("-d", "get-serialno")
    require(re.fullmatch(r"[a-zA-Z0-9._-]{1,128}", serial) and serial != "unknown",
            "请连接一台已授权 USB 调试的 sheng")

    def target(*args):
        return run("-s", serial, *args)

    require(target("get-state") == "device" and
            target("shell", "getprop", "ro.product.device") == "sheng", "仅支持 sheng 平板")
    channel = f"tcp:{port}"
    target("reverse", "--no-rebind", channel, channel)
    try:
        target("shell", "am", "start", "-W", "-a", "android.intent.action.VIEW", "-d", url)
        yield
    finally:
        try:
            mappings = target("reverse", "--list").splitlines()
            if any(line.split()[-2:] == [channel, channel] for line in mappings):
                target("reverse", "--remove", channel)
        except (Invalid, OSError):
            print("USB 已断开，无法确认已清理本次端口映射。服务将停止。", file=sys.stderr)
