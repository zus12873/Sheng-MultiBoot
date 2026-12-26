# Sheng MultiBoot · 小米平板 6S Pro 12.4

为 `sheng`（SM8550）设计的触控多系统首装工具。可以搭配 HyperOS、macOS 和 Windows 11 ARM64，先用文件模拟盘走通首装流程。

**[打开首装开发分支](https://github.com/zus12873/Sheng-MultiBoot/tree/feat/hyperos-touch-install)　·　[下载该分支源码](https://github.com/zus12873/Sheng-MultiBoot/archive/refs/heads/feat/hyperos-touch-install.zip)**

本页是主分支入口。解压开发分支后，在含有 `start.py` 的目录中运行一条命令。需要 Python 3.10 或更高版本。

```sh
python3 start.py
```

要在已授权 USB 调试的 sheng 平板上操作，电脑安装 ADB 后改用 `python3 start.py --usb`。选系统、调容量、核对、长按确认和恢复都在触控页完成。

> [!IMPORTANT]
> 当前为**模拟盘验证版**。只写电脑上由程序创建的稀疏文件。USB 用于打开平板浏览器和转发本机页面。没有刷机、解锁、格式化真机或安装真实操作系统的能力。仓库不附带系统镜像、厂商固件和设备备份。

## 鸣谢

感谢 **[yzddmr6](https://github.com/yzddmr6)** 的 [onepluspad-2pro-macos](https://github.com/yzddmr6/onepluspad-2pro-macos)。从电脑一条命令进入平板触控安装、核对数据影响和中断后恢复的交互设计参考了该项目的[安装流程](https://github.com/yzddmr6/onepluspad-2pro-macos/blob/8ba1bacd308cd8c9f370867ffa0f331450a854c4/docs/INSTALL.md)。请勿在 sheng 上使用一加的安装镜像。

感谢 [SharkyWoA-sheng](https://github.com/SharkyWoA/SharkyWoA-sheng) 提供的平台分区规则和启动菜单基础。项目采用 [GNU AGPL v3](LICENSE)，详见 [来源与说明](NOTICE.md)。

> **分发声明：请勿将本项目及其发布文件发布或转载至酷安，严禁使用任何中国的网盘进行分发。**
