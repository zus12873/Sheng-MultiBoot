#!/usr/bin/env python3
"""Sheng MultiBoot. One command, synthetic sparse files only."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
from pathlib import Path
import sys
import webbrowser

from sheng.controller import Controller, failure
from sheng.server import TouchServer
from sheng.storage import Storage
from sheng.usb import tablet


def main():
    parser = argparse.ArgumentParser(description="小米平板 6S Pro 触控首装 · 仅模拟文件盘",
                                     allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--usb", action="store_true", help="通过 ADB 在一台已授权的 sheng 上打开触控页面")
    mode.add_argument("--no-open", action="store_true", help="只打印电脑端本地地址，不自动打开浏览器")
    args = parser.parse_args()
    print("Sheng MultiBoot · 仅模拟盘，不刷入真实设备", flush=True)
    try:
        with Storage(Path(__file__).resolve().parent / ".sessions") as store:
            app = Controller(store)
            try:
                with TouchServer(app, usb=args.usb) as server:
                    with tablet(server.server_port, server.url) if args.usb else nullcontext():
                        if args.usb:
                            print("已在平板打开首装演练，请保持 USB 连接。", flush=True)
                        else:
                            print(server.url, flush=True)
                            if not args.no_open:
                                webbrowser.open(server.url)
                        print("在页面选择「结束会话」或在电脑按 Ctrl+C 退出。", flush=True)
                        server.serve_forever(poll_interval=0.15)
            finally:
                app.close()
    except KeyboardInterrupt:
        print("\n已停止，重复运行同一条命令可返回上次演练。")
    except (ValueError, OSError) as error:
        print(failure(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
