# Sheng MultiBoot

小米平板 6S Pro 12.4（`sheng`，SM8550）的多系统首装演练。电脑运行一条命令，在平板上选择系统、调整分区、核对数据影响、长按确认，最后从模拟盘的启动菜单试选系统。

> [!IMPORTANT]
> **仅限文件模拟盘。** 写入目标是电脑端由程序新建的稀疏文件。不会解锁、重启、刷写或重新分区你的平板。所有系统内容均为不可启动的测试数据，仓库不提供真机刷机包。

| 日间 · 首装规划 | 夜间 · 核对方案 |
| --- | --- |
| ![暖白首装规划](docs/planning.png) | ![石墨核对方案](docs/review.png) |

## 用平板操作

1. [下载本分支 ZIP](https://github.com/zus12873/Sheng-MultiBoot/archive/refs/heads/feat/hyperos-touch-install.zip)，解压到电脑本地支持稀疏文件的磁盘。请勿放到云同步目录。
2. 电脑需有 Python 3.9 或更高版本和 [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools)。将 `adb` 加入 PATH，只接一台 sheng，打开 USB 调试并授权这台电脑。
3. 在包含 `start.py` 的目录中运行下方命令。Windows 可用 `py -3 start.py --usb`。

```sh
python3 start.py --usb
```

平板浏览器会打开首装页。**保持电脑运行和 USB 连接。** 如果弹出应用选择器，请在平板上选用浏览器。

- 在首装规划中选择模拟盘容量，启用两个或三个系统。轻点系统名称设为默认，用箭头调整启动顺序。可自动分配或输入整数 GiB。
- 打开「核对方案」，查看容量、起止扇区和数据影响。按住按钮两秒开始，提前松手或移出按钮会取消。
- 安装期间可暂停。电脑程序意外退出后，在同一目录重复原命令，平板会显示原有演练，选择「继续演练」或「还原模拟盘」。
- 完成后查看校验报告，或点「试启动」验证菜单读取、倒计时和记忆选择。右上角的电源图标会结束服务，平板不会关机。

### 不接平板也能试

只需 Python 标准库，在同一目录运行下方命令。默认打开电脑浏览器，不调用 ADB。若不希望自动打开浏览器，可使用 `python3 start.py --no-open`。

```sh
python3 start.py
```

## 按原厂 GPT 副本的实际容量演练

此步骤可选。已有 sheng 原厂 `gpt_both0.bin` 备份时，可在「首装规划 → 读取 GPT 副本」中选择它。只接受 45,056 字节的主备表，核对两个表头、分区数组、CRC 和原厂 29 项布局，拒绝已有多系统布局。文件通过当前回环连接交给本机助手，仅在内存中校验。完整备份按表中的总扇区数新建模拟盘，重新生成全部标识。切换到内置容量即可退出此模式。

部分原厂 ROM 的表把 userdata 写成零长度占位，不含实际设备容量。通过模板校验后，页面会请你选择模拟容量。这种模板不能当作完整磁盘备份。

请选择自己的原厂副本。没有副本直接使用内置模拟盘即可。**不要把设备备份放进源码仓库、发到 issue 或分享给他人。**

## 可选布局

模拟源对应原厂 HyperOS 单尾分区结构。第 1–28 项的位置保持不变，第 29 项从原来的 `userdata` 起点重新分配。下面的编号是 GPT 槽位，与启动顺序无关。

| 组合 | 29 | 30 | 31 | 32 |
| --- | --- | --- | --- | --- |
| HyperOS + macOS | HyperOS 数据 | macos_esp | macos | 空 |
| HyperOS + Windows | HyperOS 数据 | winesp | win11 | winstage |
| Windows + macOS | macOS 测试卷 | winesp | win11 | winstage |
| HyperOS + Windows + macOS | HyperOS 数据 | winesp | win11 | macos |

ESP 为 1 GiB。带 Windows 的双系统预留 9 GiB 暂存区。三系统第 32 项属于 macOS，Windows 演练按外部安装源规划。**不得对三系统运行会改写第 32 项的旧安装脚本。**

> [!WARNING]
> 规划按全新安装处理。即使保留 HyperOS，也假定清空 `userdata` 与 `metadata` 的原有内容。演练中的还原依赖保留的只读原始文件，不能据此推断真机可恢复个人数据。请勿将 `.sessions/` 中的文件用于刷机、复制到平板或上传分享。

## 实现与验证

- [安装事务、写入边界与恢复](docs/simulation.md)
- [测试方法和验证矩阵](docs/testing.md)

## 鸣谢

特别感谢 **[yzddmr6](https://github.com/yzddmr6)** 创建 [onepluspad-2pro-macos](https://github.com/yzddmr6/onepluspad-2pro-macos)。电脑只运行一条命令、在平板核对布局和长按确认、断点恢复的交互参考了该项目的[安装说明](https://github.com/yzddmr6/onepluspad-2pro-macos/blob/8ba1bacd308cd8c9f370867ffa0f331450a854c4/docs/INSTALL.md)。该项目使用独立安装环境，本版本使用 ADB 转发电脑上的演练服务。切勿混用安装镜像。

感谢 [SharkyWoA-sheng](https://github.com/SharkyWoA/SharkyWoA-sheng) 提供的平台分区规则与启动菜单基础。感谢「幻梦OuO」提供壁纸和头像。代码采用 [GNU AGPL v3](LICENSE)，详见 [来源与说明](NOTICE.md)。

> **分发声明：请勿将本项目及其发布文件发布或转载至酷安，严禁使用任何中国的网盘进行分发。**
