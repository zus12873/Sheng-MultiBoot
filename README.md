# Sheng MultiBoot · 小米平板 6S Pro 12.4

**电脑运行一条命令，在平板上完成多系统首装演练。** 适用小米平板 6S Pro 12.4（`sheng`，SM8550）。从原厂 HyperOS 布局开始，在触控页选择双系统或三系统、分配空间、查看数据影响、确认安装和检查启动菜单。

**[下载首装模拟器 ZIP](https://github.com/zus12873/Sheng-MultiBoot/archive/refs/heads/feat/hyperos-touch-install.zip)**　·　[进入功能分支](https://github.com/zus12873/Sheng-MultiBoot/tree/feat/hyperos-touch-install)　·　[查看使用说明](https://github.com/zus12873/Sheng-MultiBoot/blob/feat/hyperos-touch-install/README.md)

> [!IMPORTANT]
> 当前仅支持模拟盘。所有写入都发生在电脑上的应用专用稀疏文件中，不会对平板分区、解锁或刷机。系统载荷为不可启动的测试数据，不包含真实系统镜像和固件。`main` 是说明页，程序位于 `feat/hyperos-touch-install`。

| 日间 · 首装规划 | 夜间 · 核对方案 |
| --- | --- |
| ![日间触控页](https://raw.githubusercontent.com/zus12873/Sheng-MultiBoot/ae6885d6003d6a1c8d51a3566a62f6a15b404dad/docs/planning.png) | ![夜间触控页](https://raw.githubusercontent.com/zus12873/Sheng-MultiBoot/ae6885d6003d6a1c8d51a3566a62f6a15b404dad/docs/review.png) |

## 在平板上操作

解压上方的功能分支 ZIP，准备 Python 3.9 或更高版本，以及 [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools)。只连接一台已授权 USB 调试的 sheng，保持电脑运行和 USB 连接。在含有 `start.py` 的目录中运行下方命令。

```sh
python3 start.py --usb
```

平板浏览器会打开首装页。没有平板时可直接在电脑运行 `python3 start.py`，无需 ADB。

- 可选 HyperOS + macOS、HyperOS + Windows、Windows + macOS 或三系统。
- 提供 256、512、1024 GB 模拟容量。也可从页面选择 sheng 原厂 GPT 副本。完整备份只取总扇区数，遇到 ROM 占位模板会提示选择模拟容量。
- 查看分区布局后长按 2 秒确认。即使保留 HyperOS，规划仍按清空旧用户数据处理。可暂停、续装、还原模拟盘、验证菜单和结束会话。

[查看模拟盘写入范围](https://github.com/zus12873/Sheng-MultiBoot/blob/feat/hyperos-touch-install/docs/simulation.md)　·　[复现测试](https://github.com/zus12873/Sheng-MultiBoot/blob/feat/hyperos-touch-install/docs/testing.md)

## 鸣谢

特别感谢 **[yzddmr6](https://github.com/yzddmr6)** 的 [onepluspad-2pro-macos](https://github.com/yzddmr6/onepluspad-2pro-macos)。电脑单命令入口、平板端确认、分区影响提示和中断恢复参考了该项目的[安装流程](https://github.com/yzddmr6/onepluspad-2pro-macos/blob/8ba1bacd308cd8c9f370867ffa0f331450a854c4/docs/INSTALL.md)。请勿在 sheng 上使用一加的安装镜像。

感谢 [SharkyWoA-sheng](https://github.com/SharkyWoA/SharkyWoA-sheng) 提供的平台分区规则和启动菜单基础。页面使用「幻梦OuO」提供的壁纸和头像。代码采用 [GNU AGPL v3](LICENSE)，详见 [来源与说明](NOTICE.md)。

> **分发声明：请勿将本项目及其发布文件发布或转载至酷安，严禁使用任何中国的网盘进行分发。**
