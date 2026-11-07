# V2.2 固件说明

本版本沿用 V2.1 的 bootloader + application 分离架构，bootloader 兼容后续所有版本固件。
V2.2 的 bootloader 新增了屏幕升级进度显示，建议与 V2.2 应用固件一同升级（旧 bootloader 也可以升级 V2.2 应用固件，只是升级过程中没有进度界面）。

> 注意：U盘自动更新只会更新应用固件。升级 bootloader 需要使用 ST-Link / USB DFU 烧录 F405_CUP_MAT_Bootloader.hex，或直接烧录合并固件 F405_Release_Merged.hex。

## 概述

芯片型号：STM32F405RG

### 应用固件
- 固件起始地址：0x08010000
- 固件分区大小：960KB（0x000F0000）

| 文件 | 大小 | 占应用分区 | SRAM 占用 |
|---|---|---|---|
| F405_CUP_MAT_V2_Release.bin / .hex | 691.66KB | 72.1% | 189.27KB (98.6%) |
| F405_CUP_MAT_V2_Debug.bin / .hex | 696.51KB | 72.6% | 189.27KB (98.6%) |

### 引导程序
- 固件起始地址：0x08000000
- 固件分区大小：64KB（0x00010000）

| 文件 | 大小 | 占引导分区 |
|---|---|---|
| F405_CUP_MAT_Bootloader.hex | 51.18KB | 80.0% |

## 固件列表

- F405_CUP_MAT_Bootloader.hex：提醒喝水杯垫F405主板引导程序（V2.2，支持升级进度显示）
- F405_CUP_MAT_V2_Debug.bin：应用程序，包含调试信息，改名为 update.bin 后放入U盘，可被bootloader识别并自动更新
- F405_CUP_MAT_V2_Debug.hex：应用程序，包含调试信息（包含屏幕帧率、CPU占用率、串口日志等，仅供调试）
- F405_CUP_MAT_V2_Release.bin：应用程序，无调试信息，改名为 update.bin 后放入U盘，可被bootloader识别并自动更新
- F405_CUP_MAT_V2_Release.hex：应用程序，无调试信息（日常使用版）
- F405_Release_Merged.hex：合并固件，包含应用程序和引导程序，用于工厂批量生产

## V2.2 更新内容

1. 修复天气页面卡顿：离开天气页时停止刷新并复位所有从外部Flash加载的元素，重新进入时逐个加载，避免刷新到一半切页再返回导致的明显卡顿。
2. 修复WS2812灯效偶发闪烁：驱动改为双缓冲，DMA只读取发送缓冲，由定时器中断在传输空闲时提交新一帧，消除任务与DMA争用同一缓冲区的问题。
3. 优化USB供电检测：自动识别新旧两款硬件的分压电阻（旧版5K/10K、新版10K/10K），修复旧硬件电压读数偏大、低压告警不触发的问题；USB电压过低提示改为最多1分钟弹出一次，避免反复遮挡界面。
4. Bootloader升级过程可视化：检测到 update.bin 后在屏幕上显示升级界面（校验 / 擦除 / 写入 / 回读校验 / 成功或失败），无新固件时保持息屏直接进入应用。
5. Bootloader写入提速：固件写入由逐字节编程改为4字节字编程，并改为逐个扇区擦除以显示分段进度，缩短升级耗时。
6. 固件体积优化：裁剪LVGL中未使用的颜色格式与控件，应用固件由约917KB降至约692KB，为后续功能预留空间。
7. 修复ESP8266通信解析中的栈溢出隐患，并调整FatFs配置，提升文件系统稳定性。

## 下载方式

推荐使用STM32CubeProgrammer工具下载，可通过ST-Link或USB DFU下载。

### 方案1：U盘自动更新
> 该方案适用于所有运行在V2.1及以上版本固件的杯垫，旧版V2.0及以下版本固件不适用。

1. 寻找心仪的固件（固件列表里后缀为.bin的文件），将其改名为 update.bin，并记住位置
2. 进入U盘模式，将需要更新的固件文件（update.bin）放入U盘根目录，待传输完成后，弹出U盘
3. 为系统重新上电
4. 若检测到待更新固件，屏幕会显示升级界面，左上角LED灯为黄色；若无新固件，屏幕保持熄灭并直接进入应用
5. 升级界面依次显示 CHECKING → ERASING → WRITING → VERIFYING，并显示进度百分比
6. 升级成功后显示 UPDATE OK，LED变为绿色，系统自动运行新固件；失败则显示 UPDATE FAILED 并按原有逻辑重试或进入U盘模式

### 方案2：ST-Link
> 该方案最为稳定，也是最推荐的方案，但是需要额外准备一个ST-Link调试器。

连接ST-Link SWD接口到PCB板，推荐按如下方式接线：

左侧为ST-Link接口，右侧为PCB接口：
- 3V3   <---> 3V3
- SWCLK <---> SCK
- GND   <---> GND
- SWDIO <---> SDA
- RESET <---> RST

同时，建议断开USB供电，全板仅通过ST-Link提供STM32F4所需的3.3V电源

完成连接后，将ST-Link插入电脑，打开STM32CubeProgrammer软件，选择ST-Link模式，点击Connect按钮，选择下载的固件文件（.hex后缀），点击Program按钮，等待下载完成。

> HEX 文件自带地址信息，直接选择文件烧录即可，无需手动设置起始地址。若使用 .bin 通过 ST-Link 烧录，应用固件需指定起始地址 0x08010000，bootloader 需指定 0x08000000。

### 方案3：USB DFU
> 该方案有概率失败（受限于USB线材质量，焊接质量，以及STM32F4系列众所周知的USB bug，有概率无法被电脑识别）

按住PCB上的ST-BOOT按键不松开，通过USB-TypeC线连接PCB板和电脑，打开STM32CubeProgrammer软件，选择USB DFU模式，点击Connect按钮，选择下载的固件文件，点击Program按钮，等待下载完成。

# 版权
bilibili 平韵の小窝 原创作品

仅限个人学习使用，严禁无授权的商业用途！
