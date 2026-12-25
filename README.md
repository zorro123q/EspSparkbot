# ESP-SparkBot · 小智 AI 桌面机器人二次开发

[![Build My Board](https://github.com/zorro123q/EspSparkbot/actions/workflows/build-my-board.yml/badge.svg?branch=main)](https://github.com/zorro123q/EspSparkbot/actions/workflows/build-my-board.yml)
[![License](https://img.shields.io/badge/License-MIT%20%2B%20Apache--2.0-blue.svg)](#11-许可与致谢)
[![ESP-IDF](https://img.shields.io/badge/ESP--IDF-v5.4-000000?logo=espressif)](https://docs.espressif.com/projects/esp-idf/en/v5.4/)
[![ESP32-S3](https://img.shields.io/badge/MCU-ESP32--S3-red)](https://www.espressif.com/en/products/socs/esp32-s3)
[![Firmware Release](https://img.shields.io/github/v/release/zorro123q/EspSparkbot?label=firmware)](https://github.com/zorro123q/EspSparkbot/releases)

**简体中文** | [English](README.en.md)

![ESP-SparkBot 大模型 AI 桌面机器人](docs/esp-sparkbot-cover.png)

基于 [xiaozhi-esp32](https://github.com/78/xiaozhi-esp32) **v1.9.4**（MIT）的二次开发分支：把上游语音助手固件适配到 **ESP-SparkBot** 桌面移动机器人，并扩展出底盘运动控制、3D 骰子、色块视觉跟随、手机网页遥控、本地人脸识别等能力。

本仓库同时包含三部分：

| 目录 | 内容 |
| --- | --- |
| 仓库根目录 | 小智固件源码（ESP-IDF 工程），板级定制集中在 `main/boards/esp-sparkbot/` |
| [`face_service/`](face_service/) | 局域网人脸识别服务（FastAPI + InsightFace），供设备端 MCP 工具调用 |
| [`esp_sparkbot/`](esp_sparkbot/) | 乐鑫官方 ESP-SparkBot 示例源码（底盘固件、3D 打印模型、例程），**原样引入作参考，未做修改** |

> 上游 xiaozhi-esp32 的原始介绍见 [`docs/xiaozhi-upstream/`](docs/xiaozhi-upstream/)（中文 / English / 日本語）。

---

## 1. 目前所具有的功能

- **语音链路沿用上游**：离线唤醒 → 流式 ASR → LLM → TTS，OPUS 编码走 WebSocket / MQTT+UDP，支持小智官方服务器或自建服务。
- **唤醒词「你好小智」**：ESP-SR WakeNet9 模型，由 `sdkconfig.defaults.esp32s3` 的 `CONFIG_SR_WN_WN9_NIHAOXIAOZHI_TTS=y` 决定（换唤醒词必须连 model 分区一起烧，见下文）。
- **底盘控制**：UART1 单向指令驱动 SparkBot 底盘，MCP 暴露 14 个 `self.chassis.*` 工具（运动、转向校准、灯光、舞蹈）。
- **3D 骰子**：`cube_view.{h,cc}` 自写软光栅，说一句「掷个骰子」即可动画展示 1~6 点。#这个目前效果不是很好
- **色块视觉跟随**：`visual_follow.{h,cc}` RGB565 逐像素判色 + 8 邻接洪水填充 + PD 转向 + 距离闭环。
- **手机网页遥控**：`components/wifi_remote_control/`，常驻 8080 端口的摇杆 / 实时画面 / 电量页面，不依赖路由器。
- **本地人脸识别**：设备端 `self.camera.identify_person` 把帧上传到 `face_service/`，识别结果直接交给大模型寒暄；配套 `list_known_people`、`set_face_service_url` 工具。
- **CI 构建**：`.github/workflows/build-my-board.yml` 推送即自动编译，产出「纯 app」与「整片 merged」两种镜像。

---

## 2. 仓库结构

```
.
├── main/
│   ├── boards/esp-sparkbot/          # 本分支全部板级定制（约 3000 行）
│   │   ├── esp_sparkbot_board.cc     # 板级主类：初始化、底盘、灯光、24 个 MCP 工具
│   │   ├── config.h / config.json    # 引脚、板型与构建配置
│   │   ├── cube_view.{h,cc}          # 3D 骰子软光栅
│   │   ├── visual_follow.{h,cc}      # 色块视觉跟随
│   │   └── sparkbot_battery.h        # ADC 电量检测
│   ├── boards/common/
│   │   ├── camera.h                  # Camera 抽象基类（本分支加识别接口）
│   │   └── esp32_camera.{h,cc}       # JPEG 分块上传 / 识别路由 / 持续预览
│   ├── mcp_server.cc                 # 通用 MCP 工具 + 人脸识别工具注册
│   ├── display/                      # 上游显示层（本分支扩展了持续预览能力）
│   └── audio/ protocols/ ...         # 上游语音与通信链路
├── components/wifi_remote_control/   # 自建 HTTP + 网页遥控组件
├── .github/workflows/                # CI 构建（双产物）
├── partitions/v2/16m.csv             # 16MB 分区表
├── scripts/                          # 构建脚本（release.py 等）与日志/联调辅助脚本
├── sdkconfig.defaults.esp32s3        # 唤醒词模型、PSRAM、Flash 配置
├── docs/                             # 协议文档、预览图、上游 README
├── face_service/                     # 人脸识别服务端（Python）
└── esp_sparkbot/                     # 乐鑫官方 ESP-SparkBot 仓库源码（参考）
```

协议文档见 `docs/websocket.md`、`docs/mqtt-udp.md`、`docs/mcp-protocol.md`、`docs/mcp-usage.md`。

---

## 3. 硬件

### 3.1 规格

| 部件 | 配置 |
| --- | --- |
| 主控 | ESP32-S3，240MHz，16MB Flash，8MB Octal PSRAM |
| 显示屏 | 240×240 SPI LCD（背光与 PA 共用 GPIO46） |
| 音频 | ES8311 单声道编解码，16kHz 输入/输出，I2S + PA |
| 摄像头 | 8 位并口，RGB565 / 240×240 / `fb_count=2`；PWDN、RESET 均 NC |
| 底盘 | UART1 @115200，TX-only 无回执，指令 `x{转向} y{速度}` / `d{n}` / `w{n}` |
| 电池 | 100k/100k 分压 → ADC2_CH3(GPIO14)，充电状态靠电压趋势软件判断 |
| 触摸 | TOUCH_PAD_NUM1/2/3（GPIO1/2/3） |
| 扩展 | 引脚基本打满，**唯一可用扩展通道是 I2C**（GPIO4/5） |

### 3.2 引脚占用

| 功能 | GPIO |
| --- | --- |
| I2S 音频 | 39 / 40 / 41 / 42，MCLK 45 |
| I2C（编解码 + 摄像头 SCCB + IMU） | 4 / 5 |
| SPI 屏 | 21（CLK）/ 43（DC）/ 44（CS）/ 47（MOSI） |
| PA、背光 | 46 |
| 底盘 UART | 38（TX）/ 48（RX，实际无回执） |
| 电池 ADC | 14 |
| 触摸 / BOOT | 1 / 2 / 3 / 0 |
| 摄像头 | 6–18 |

### 3.3 分区表（`partitions/v2/16m.csv`）

| 分区 | 偏移 | 大小 |
| --- | --- | --- |
| nvs | `0x9000` | 16KB |
| otadata / phy_init | `0xd000` / `0xf000` | 8KB / 4KB |
| **model**（唤醒词模型） | `0x10000` | **960KB** |
| ota_0 / ota_1 | `0x100000` / `0x500000` | 各 4MB |
| assets | `0x900000` | 7MB |

---

## 4. 构建与烧录

### 4.1 云端构建（推荐）

无需本地安装 ESP-IDF：`.github/workflows/build-my-board.yml` 在 `push main` 或手动 `workflow_dispatch`（可指定板名，默认 `esp-sparkbot`）时触发，使用 `espressif/idf:release-v5.4` 容器执行 `python scripts/release.py esp-sparkbot`，约 4–6 分钟产出两个 artifact：

| 产物 | 大小 | 烧录偏移 | 内容 | 用途 |
| --- | --- | --- | --- | --- |
| `xiaozhi-esp-sparkbot-merged` | ≈4.9MB | **`0x0`（默认推荐）** | 整片，含 bootloader、分区表、唤醒词模型 | **默认首选**：首次烧录、救砖、换分区表、**换唤醒词**都用它；nvs 区是 0xFF，**刷后会清空 WiFi 配置、转向标定、音量** |
| `xiaozhi-esp-sparkbot-app` | ≈3.9MB | `0x100000`（ota_0） | 只有 app | **仅增量更新**：已经烧过同分区表的整片、之后只想改程序时用；不碰 nvs / model，配置全部保留 |

> **烧录地址默认用 `0x0` 刷整片 merged**；只有设备已经运行同版整片、只需更新应用代码时，才用 `0x100000` 只刷 app。分区表未变的前提下，`merged[0x100000:]` 与 `xiaozhi.bin` 逐字节一致；分区表一改就只能用 merged。

### 4.2 命令行烧录

用安装了 esptool 的环境（`pip install esptool`），建议走 `python -m esptool`：

```bash
# 默认推荐：整片烧录，地址 0x0（首次 / 救砖 / 换唤醒词）
python -m esptool --chip esp32s3 --port COMx --baud 921600 \
  write_flash 0x0 merged-binary.bin

# 仅增量更新 app（已烧过同版整片后再用），地址 0x100000
python -m esptool --chip esp32s3 --port COMx --baud 921600 \
  write_flash 0x100000 xiaozhi.bin
```

烧完可校验镜像头部 `magic = 0xE9`、`chip_id = 0x09`（ESP32-S3）。浏览器 WebSerial 烧录页在 `face_service/flash.html`（`/flash` 路由）。

### 4.3 配网与日志

| 事项 | 说明 |
| --- | --- |
| 配网 | 热点 `Xiaozhi-XXXX`，页面走 80 端口；**已联网后按 BOOT 进不了配网**，必须在启动窗口内按 |
| 日志 | `DISPLAY_DC/CS` 与 UART0 冲突，排针上拿不到日志，只能走 USB-Serial-JTAG，辅助脚本 `scripts/serial_log.py` |
| 调试口 | USB-JTAG 设备 `303A:1001`，**不要用 pyserial 拉 DTR/RTS** |

---

## 5. 人脸识别服务（face_service）

独立的 Python 服务，和固件通过局域网 HTTP 通信。

### 5.1 启动

```bash
cd face_service
pip install -r requirements.txt
python face_server.py          # 或 Windows 双击 start.bat / Linux 执行 start.sh
```

- 首次启动自动下载 InsightFace `buffalo_l` 模型（约 300MB，缓存于 `~/.insightface`）。
- 启动后打开 `http://localhost:8001/admin` 管理页，拍照 / 上传 / 图库选图即可录入人脸并命名。
- 设备端识别接口：`POST http://<本机局域网IP>:8001/recognize`。

详细接口与配置见 [`face_service/README.md`](face_service/README.md)。

### 5.2 设备端配置

- 默认服务地址写在 `main/mcp_server.cc` 的 `kDefaultFaceUrl`（示例值 `http://192.168.1.100:8001/recognize`，**部署时改成运行 face_service 那台机器的局域网 IP**）。
- 也可以说一句「识别服务地址改成 192.168.1.20:8001」，模型会调用 `self.camera.set_face_service_url` 写入 NVS（命名空间 `face`，键 `url`），换网络不必重刷固件。

### 5.3 识别链路

1. 用户问「这是谁」→ 模型调 `self.camera.identify_person`（或误调 `take_photo`，由 `IsPersonQuestion()` 中文关键词兜底改路由）。
2. `Capture()` 取一帧，`PostImage()` 在独立线程编码 JPEG（质量 80），经 40 项 FreeRTOS 队列分块发送，`multipart/form-data` + chunked，带 `Device-Id` / `Client-Id` 头。
3. 服务端做人脸检测、特征提取与阈值（默认 0.45）比对，返回 `{"success": true, "name": "...", "result": "..."}`。
4. 返回的 `result` 本身就是写给大模型的指令（如「这位是某某。只回一句招呼……不要说任何分数、相似度或耗时」）；置信度与耗时只留在服务端日志。**改话术只改服务端，不用重新编译固件**。
5. 失败路径统一收敛成 JSON：未配置地址 → `Face recognition URL is not set`；连接失败 / 非 200 → `{"success": false, "message": "..."}`。

服务端接口：

| 接口 | 作用 |
| --- | --- |
| `POST /recognize` | 设备调用（multipart：`question` + `file`） |
| `POST /recognize_base64` | 调试调用（JSON base64） |
| `GET /admin` · `/api/state` · `/api/gallery` · `/api/logs` | 管理页与状态查询 |
| `POST /api/preview` · `/api/enroll` · `DELETE /api/users/{name}` | 入库前预检 / 入库 / 删除某人 |
| `POST /reload` · `GET /health` · `/list` · `/uploads` | 全量刷新 / 健康检查 / 名单 / 上传图浏览 |
| `GET /flash` | 浏览器 WebSerial 烧录页 |

---

## 6. MCP 工具一览（共 32 个）

### 6.1 底盘 `self.chassis.*`（14 个）

| 工具 | 作用 |
| --- | --- |
| `move` | 持续行走，`speed` / `turn` 各 -100~100，60 秒上限 |
| `go_forward` / `go_back` | 走一小段自动停，`duration` 1–10 秒 |
| `turn_left` / `turn_right` | 原地转一小段（不给角度时用） |
| `turn_degrees` | 按角度转，`degrees` 原样传（一圈 360、掉头 180），不换算 |
| `stop` | 立即停车 |
| `set_speed` / `get_status` | 设置巡航速度并持久化 / 查运动状态 |
| `dance` | 舞蹈（约 16 秒），自动切灯光秀并在结束后还原 |
| `switch_light_mode` / `get_light_mode` | 灯光模式读写，编号 0–8 原样传 |
| `set_turn_calibration` / `get_turn_calibration` | 实测一圈耗时后校准「度/秒」，结果存 NVS |

### 6.2 视觉、玩具与诊断（10 个）

| 工具 | 作用 |
| --- | --- |
| `self.follow.start` | 按颜色跟随，`hue` 0红/1绿/2蓝，`target_area` 3~25（默认 8，越大跟得越近） |
| `self.follow.stop` | 停车、关预览、退出跟随 |
| `self.follow.get_status` | 命中像素、偏移、车速、帧率、`size_pm`（1000 = 距离正好） |
| `self.camera.set_camera_flipped` | 画面方向翻转（NVS `camera-orient`） |
| `self.cube.show` / `roll` / `hide` | 显示 / 掷（返回 1~6 点）/ 关闭 3D 骰子 |
| `self.battery.get_level` | 电量百分比与充电状态 |
| `self.imu.probe_info` | 开机 I2C 扫描结果，用于确认头板 IMU 型号 |
| `self.network.get_ip` | 局域网 IP 与遥控页地址 |

### 6.3 通用工具（`main/mcp_server.cc`，8 个）

`self.get_device_status`、`self.audio_speaker.set_volume`、`self.screen.set_brightness`、`self.screen.set_theme`、`self.camera.take_photo`，以及本分支新增的：

| 工具 | 作用 |
| --- | --- |
| `self.camera.identify_person` | 把当前帧交给本地识别服务，拿姓名后直接打招呼 |
| `self.camera.list_known_people` | 查询人脸库名单（启动时会预取名单写进工具描述） |
| `self.camera.set_face_service_url` | 语音修改识别服务地址并写入 NVS |

---

## 7. 手机网页遥控

`WifiRemoteControl` 组件常驻 **8080 端口**（80 被配网组件占用，撞端口会导致配网页起不来）。APSTA 模式下即使没连路由器也会开热点。

| 接入方式 | 地址 |
| --- | --- |
| 直连设备热点 `SparkBot-Car`（默认密码见 `components/wifi_remote_control/wifi_remote_control.cc` 的 `kApPass`） | `http://192.168.4.1:8080` |
| 手机与车同局域网 | `http://<车的IP>:8080`（开机画面会显示，也可问语音助手要 IP） |

页面提供虚拟摇杆、实时画面、电量显示、画面上下/左右翻转。遥控指令下发与视觉跟随共用底盘写入权，摇杆一接管跟随即让出控制权。

> 视觉跟随时**不要同时开网页预览**：网页抢 JPEG 帧会明显拖低跟随帧率。

---

## 8. 开发约束（都是踩过的坑）

| # | 约束 | 后果 |
| --- | --- | --- |
| 1 | 自建任务优先级 **≤ 2**（AFE 取数是 3） | 高了会刷 `Ringbuffer of AFE(FEED) is full` |
| 2 | MCP 回调绝不能阻塞，异步动作要写预计时长 | 主任务卡死 / 模型提前播报完成 |
| 3 | `main/CMakeLists.txt` 的 `idf_component_register` **不要加 REQUIRES / PRIV_REQUIRES** | 会关掉自动依赖，CI 连挂；板级新文件由 `file(GLOB)` 自动收集 |
| 4 | `CONFIG_NEWLIB_NANO_FORMAT=y` → `printf` / `ESP_LOG` **不支持 `%f`** | 拼小数一律用整数千分比 |
| 5 | 底盘串口 TX-only、无分隔符无校验，底盘 `sscanf` 只解析第一组 | 多条指令必须错峰 ≥150ms；`d1` 阻塞 15.8 秒，`w{n}` 必须先发 |
| 6 | 摄像头 RGB565 是**大端** | 逐像素前必须 `__builtin_bswap16`，否则红蓝对调；并卡 `fb->len >= 240*240*2` |
| 7 | 持续预览用 `PreviewBuffer()/CommitPreview()/HidePreview()` | 别用 `Capture()`；同指针不重绘，必须 `lv_obj_invalidate` |
| 8 | 跟随距离环 = `sqrt(面积/目标面积)`，取目标用 8 邻接洪水填充 | 拿面积直接乘增益会近处过猛、远处过肉；固定 7×7 窗口会在 19% 饱和 |
| 9 | 速度斜坡限幅必须在 `clamp` **之前** | 反了会冲过 `max_speed` |
| 10 | 唤醒词换模型会改 model 分区内容 | 只烧 app 不生效，必须连 model 分区一起烧 |

---

## 9. 已知限制与下一步

| 限制 | 说明 / 出路口 |
| --- | --- |
| 转向是开环 | 无编码器，角度 = 转速 × 时长；默认 90°/s 是估值，需 `set_turn_calibration` 实测覆盖 |
| IMU 尚未接入 | 头板有 IMU（疑似 BMI270 @ 0x68，待 `self.imu.probe_info` 确认），是做 yaw 闭环的唯一入口，目前固件只扫描不使用 |
| 音频 | ES8311 单麦、无双麦 → DOA 做不了；服务端 AEC 已移除，只有唤醒词能打断 |
| 摄像头 | PWDN / RESET 都是 NC，软件关不掉，只能外部断电 |
| 模型容量 | model 分区仅 960KB，YOLO / esp-dl 语义跟随装不进；字面定制唤醒词需换 4MB model 分区表，分区地址变化后只能整机 USB 刷 |
| 扩展性 | 引脚打满，唯一扩展通道是 I2C |
| 人脸识别依赖外部服务 | 设备不缓存人脸库，服务离线即不可用；中文关键词兜底对英文提问无效 |
| 触摸通道待标定 | 三路触摸已全部注册并打诊断日志，但哪一路对应顶部确认键没有文档，需双击后看 `Touch[n]` 日志再改 `TOUCH_PRIMARY_INDEX` |
| 灯光 | 协议编号 0–8，实测 3/4/5/7 可用，其余待验证 |

---

## 10. 数据与隐私

仓库**不包含**任何真实人脸照片、人脸特征库与运行日志，以下路径已在 `.gitignore` 中忽略，请勿提交：

```
face_service/photos/        # 录入用原始照片（文件名=人名）
face_service/face_db.json   # 人脸特征库（姓名 + 512 维向量）
face_service/uploads/       # 设备上传的待识别图片
face_service/*.log          # 识别日志
```

首次部署请用自己的照片重新录入，所有人脸数据都留在本机。

---

## 11. 许可与致谢

- 上游 **xiaozhi-esp32** 由虾哥开源，**MIT** 许可，见 [`LICENSE`](LICENSE)；原始 README 保留在 [`docs/xiaozhi-upstream/`](docs/xiaozhi-upstream/)。
- [`esp_sparkbot/`](esp_sparkbot/) 为乐鑫官方 [ESP-SparkBot](https://github.com/espressif/esp-sparkbot) 仓库源码，**Apache-2.0** 许可，见 [`esp_sparkbot/LICENSE`](esp_sparkbot/LICENSE)。
- `face_service/` 基于 FastAPI + InsightFace（ buffalo_l 模型）实现，模型与依赖遵循各自许可。
- 依赖 ESP-IDF 5.4、ESP-SR、LVGL、esp32-camera 等乐鑫开源组件。
- 本分支的板级定制、遥控组件与视觉跟随代码沿用 MIT 许可。
