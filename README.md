<!-- en-overview-added -->
> **English Overview** · *Full Chinese documentation is preserved below.*

# ZeroAmiibo

Bilingual (ZH/EN) Amiibo NTAG215 emulator for **M5Stack CardputerZero** + **Cap CC1101 (ST25R3916)**.

- **Hardware / Platform**: M5Stack CardputerZero (ARM64 Linux, 320×170) + Cap CC1101
- **Author**: [Hebian (`wwhebian-sudo`)](https://github.com/wwhebian-sudo)

---

# CardputerZero Amiibo Emulator (中英文双语版)

专为 **M5Stack CardputerZero**（树莓派 CM0 Linux 掌机，**320×170 ST7789v3 屏幕 + 46 键物理键盘**）打造的任天堂 Amiibo 图鉴浏览、本地文件管理与 NTAG215 模拟软件。

## 功能特性

- **完整公开图鉴（932 款 Amiibo）**：基于公开的 [AmiiboAPI](https://github.com/N3evin/AmiiboAPI) 元数据构建 `data/amiibo_db.json`（仅 160 KB），覆盖全部 **30 个系列**（大乱斗、塞尔达传说、马力欧、动物森友会、斯普拉遁、卡比、火焰之纹章、宝可梦、怪物猎人等）。
- **实时中英文切换**：随时按 `L` 键或在「设置」中切换 **中文 / English**，设置自动持久化保存到 `data/config.json`。
- **本地 `.bin` / `.nfc` 自动识别**：支持标准 NTAG215 `.bin`（532/540/572 字节）和 Flipper Zero `.nfc` 文件，自动校验 BCC0/BCC1、提取 7 字节 UID 与 8 字节 Amiibo ID，并匹配中英文名称与系列。
- **收藏、搜索与系列筛选**：按 `Tab` 切换「本地库 / 全图鉴 / 收藏 / 设置」，`←` / `→` 切换系列，`/` 模糊搜索，`F` 收藏。
- **随机 UID 轮换**：支持在模拟界面按 `R` 随机生成新 UID（或在设置中开启每次随机）。
- **双平台运行**：
  - CardputerZero Linux 端：`--driver fb0` 直写 `/dev/fb0`（RGB565/BGRA32 自适应）。
  - Windows / macOS 桌面预览：`--driver tk`（默认 3 倍缩放 960×510 窗口）。

> **重要合规与版权说明**：本软件**不包含**任何受版权保护的任天堂 Amiibo `.bin` 镜像文件或 `key_retail.bin` 加密密钥。请仅将您自己合法备份的 `.bin` / `.nfc` 文件放入 `amiibo/` 目录使用。

## 硬件说明（给 Switch 刷 Amiibo）

**CardputerZero 机身没有内置 NFC 芯片**，本软件已预留三种硬件模拟后端，并在无硬件时自动进入 `Dry-Run` 演示模式：

| 后端 | 硬件需求 | 连接方式 |
| :--- | :--- | :--- |
| `ST25R3916` | 官方 Cap CC1101 + NFC 模块 | SPI (`/dev/spidev0.0`)，贴近 Switch 右摇杆 NFC 区 |
| `PN532` | M5Stack Unit NFC / PN532 | Grove I2C (`/dev/i2c-1`) |
| `USB-C OTG` | **免额外 NFC 模块** | 右侧支持 OTG 的 USB-C 口直连 Switch（需配置 Linux `hidg0` Gadget 及对应辅助工具 `nx-amiibo-gadget`） |
| `Dry-Run` | 无 | 电脑桌面预览 / 测试界面与数据库 |

> 说明：ST25R3916 / PN532 / USB-OTG 后端在检测到对应设备及底层驱动工具（如 `zerotag-cli`、`pn532-ntag215`、`nx-amiibo-gadget`）时会自动调用；未安装时会在界面提示缺失的底层工具。

## 按键说明

| 按键 | 功能 |
| :--- | :--- |
| `Tab` | 切换顶部标签页（本地库 / 全图鉴 / 收藏 / 设置） |
| `↑` / `↓` | 上下移动光标 |
| `←` / `→` | 切换 Amiibo 系列筛选（设置页中用于切换选项） |
| `/` | 进入搜索模式（`Enter` 确认，`Esc` 取消/清空） |
| `Enter` | 查看详情 / 开始模拟 |
| `F` | 收藏 / 取消收藏 |
| `L` | 一键切换 **中文 / English** |
| `R` | 模拟中随机轮换 UID |
| `Esc` / `Backspace` | 返回 / 停止模拟 |
| `Q` | 在列表页退出程序 |

## 快速使用

### 1. 在电脑上预览（Windows / macOS / Linux）

```bash
pip install -r requirements.txt
python main.py --driver tk --scale 3
```

导出单帧 320×170 截图：

```bash
python main.py --dump-png preview_zh.png --lang zh
python main.py --dump-png preview_en.png --lang en
```

### 2. 部署到 CardputerZero

```bash
chmod +x scripts/install_cardputerzero.sh
./scripts/install_cardputerzero.sh
python3 main.py --driver fb0
```

将您自己的 Amiibo `.bin` 或 `.nfc` 备份放入 `amiibo/` 目录（可选：若有自己的 `key_retail.bin` 也可放入 `amiibo/` 或 `data/` 目录），然后在「设置」中选择「重新扫描 amiibo/ 目录」。

## 目录结构

```text
cardputerzero-amiibo/
├── main.py                         # 入口（tk / fb0 / dump-png）
├── app/
│   ├── amiibo.py                   # 图鉴加载 & .bin/.nfc 解析 & BCC/UID
│   ├── i18n.py                     # 中英文语言包
│   ├── state.py                    # 界面状态机与键盘控制
│   ├── storage.py                  # 配置/收藏/历史记录持久化
│   ├── ui_render.py                # 320×170 像素界面渲染器
│   └── backends/                   # 模拟后端（DryRun / ST25R3916 / PN532 / USB-OTG）
├── data/
│   └── amiibo_db.json              # 932 款 Amiibo 公开双语元数据
├── amiibo/                         # 放置用户自己的 .bin / .nfc 文件
├── scripts/
│   ├── build_db.py                 # 从 AmiiboAPI 重新生成双语数据库
│   └── install_cardputerzero.sh    # CardputerZero 一键安装依赖脚本
└── tests/
    └── test_app.py                 # 单元测试
```
