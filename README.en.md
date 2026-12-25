# ESP-SparkBot · Custom Xiaozhi AI Desktop Robot

[![Build My Board](https://github.com/zorro123q/EspSparkbot/actions/workflows/build-my-board.yml/badge.svg?branch=main)](https://github.com/zorro123q/EspSparkbot/actions/workflows/build-my-board.yml)
[![License](https://img.shields.io/badge/License-MIT%20%2B%20Apache--2.0-blue.svg)](#11-license--credits)
[![ESP-IDF](https://img.shields.io/badge/ESP--IDF-v5.4-000000?logo=espressif)](https://docs.espressif.com/projects/esp-idf/en/v5.4/)
[![ESP32-S3](https://img.shields.io/badge/MCU-ESP32--S3-red)](https://www.espressif.com/en/products/socs/esp32-s3)
[![Firmware Release](https://img.shields.io/github/v/release/zorro123q/EspSparkbot?label=firmware)](https://github.com/zorro123q/EspSparkbot/releases)

[简体中文](README.md) | **English**

![ESP-SparkBot AI desktop robot](docs/esp-sparkbot-cover.png)

A custom fork of [xiaozhi-esp32](https://github.com/78/xiaozhi-esp32) **v1.9.4** (MIT) that ports the upstream voice assistant firmware to the **ESP-SparkBot** desktop mobile robot and adds chassis motion control, a 3D dice, color-blob visual following, a phone web remote, and local face recognition.

The repository contains three parts:

| Directory | Contents |
| --- | --- |
| Repository root | Xiaozhi firmware source (ESP-IDF project); board-specific code lives in `main/boards/esp-sparkbot/` |
| [`face_service/`](face_service/) | LAN face recognition service (FastAPI + InsightFace) called by the device through MCP tools |
| [`esp_sparkbot/`](esp_sparkbot/) | Espressif official ESP-SparkBot reference source (chassis firmware, 3D-print models, examples), **included unmodified** |

> The original upstream Xiaozhi READMEs are kept in [`docs/xiaozhi-upstream/`](docs/xiaozhi-upstream/) (Chinese / English / Japanese).

---

## 1. Highlights

- **Upstream voice pipeline**: offline wake word → streaming ASR → LLM → TTS, OPUS over WebSocket / MQTT+UDP, works with the official Xiaozhi server or a self-hosted backend.
- **Wake word "你好小智" (Nǐ hǎo Xiǎo Zhì)**: ESP-SR WakeNet9 model selected by `CONFIG_SR_WN_WN9_NIHAOXIAOZHI_TTS=y` in `sdkconfig.defaults.esp32s3` (changing the wake word requires flashing the model partition too).
- **Chassis control**: UART1 one-way commands drive the SparkBot chassis; 14 `self.chassis.*` MCP tools (motion, turn calibration, lights, dance).
- **3D dice**: `cube_view.{h,cc}` is a small software rasterizer; say "roll a dice" to animate 1–6 pips.
- **Color-blob visual following**: `visual_follow.{h,cc}` uses per-pixel RGB565 classification + 8-connected flood fill + PD steering + distance loop.
- **Phone web remote**: `components/wifi_remote_control/` serves a joystick / live view / battery page on port 8080, no router required.
- **Local face recognition**: `self.camera.identify_person` uploads a frame to `face_service/`, and the returned greeting is handed straight to the LLM; also `list_known_people` and `set_face_service_url`.
- **CI builds**: `.github/workflows/build-my-board.yml` compiles on every push and produces both an app-only and a merged full-flash image.

---

## 2. Repository Layout

```
.
├── main/
│   ├── boards/esp-sparkbot/          # all board-specific code (~3000 lines)
│   │   ├── esp_sparkbot_board.cc     # board class: init, chassis, lights, 24 MCP tools
│   │   ├── config.h / config.json    # pins, board and build config
│   │   ├── cube_view.{h,cc}          # 3D dice software rasterizer
│   │   ├── visual_follow.{h,cc}      # color-blob visual following
│   │   └── sparkbot_battery.h        # ADC battery gauge
│   ├── boards/common/
│   │   ├── camera.h                  # Camera base class (recognition API added)
│   │   └── esp32_camera.{h,cc}       # chunked JPEG upload / recognition routing / live preview
│   ├── mcp_server.cc                 # common MCP tools + face recognition tools
│   ├── display/                      # upstream display layer (extended live preview)
│   └── audio/ protocols/ ...         # upstream audio and transport stack
├── components/wifi_remote_control/   # custom HTTP + web remote component
├── .github/workflows/                # CI build (two artifacts)
├── partitions/v2/16m.csv             # 16MB partition table
├── scripts/                          # build scripts (release.py etc.) and debug helpers
├── sdkconfig.defaults.esp32s3        # wake word model, PSRAM, flash config
├── docs/                             # protocol docs, preview images, upstream READMEs
├── face_service/                     # face recognition server (Python)
└── esp_sparkbot/                     # Espressif official ESP-SparkBot source (reference)
```

Protocol docs: `docs/websocket.md`, `docs/mqtt-udp.md`, `docs/mcp-protocol.md`, `docs/mcp-usage.md`.

---

## 3. Hardware

### 3.1 Specs

| Part | Configuration |
| --- | --- |
| MCU | ESP32-S3, 240MHz, 16MB Flash, 8MB Octal PSRAM |
| Display | 240×240 SPI LCD (backlight shares GPIO46 with PA) |
| Audio | ES8311 mono codec, 16kHz in/out, I2S + PA |
| Camera | 8-bit parallel, RGB565 / 240×240 / `fb_count=2`; PWDN and RESET are NC |
| Chassis | UART1 @115200, TX-only, no ACK; commands `x{turn} y{speed}` / `d{n}` / `w{n}` |
| Battery | 100k/100k divider → ADC2_CH3 (GPIO14); charging detected from voltage trend in software |
| Touch | TOUCH_PAD_NUM1/2/3 (GPIO1/2/3) |
| Expansion | Pins are nearly exhausted; **I2C (GPIO4/5) is the only free bus** |

### 3.2 Pin Map

| Function | GPIO |
| --- | --- |
| I2S audio | 39 / 40 / 41 / 42, MCLK 45 |
| I2C (codec + camera SCCB + IMU) | 4 / 5 |
| SPI display | 21 (CLK) / 43 (DC) / 44 (CS) / 47 (MOSI) |
| PA, backlight | 46 |
| Chassis UART | 38 (TX) / 48 (RX, unused) |
| Battery ADC | 14 |
| Touch / BOOT | 1 / 2 / 3 / 0 |
| Camera | 6–18 |

### 3.3 Partition Table (`partitions/v2/16m.csv`)

| Partition | Offset | Size |
| --- | --- | --- |
| nvs | `0x9000` | 16KB |
| otadata / phy_init | `0xd000` / `0xf000` | 8KB / 4KB |
| **model** (wake word model) | `0x10000` | **960KB** |
| ota_0 / ota_1 | `0x100000` / `0x500000` | 4MB each |
| assets | `0x900000` | 7MB |

---

## 4. Build & Flash

### 4.1 Cloud Build (Recommended)

No local ESP-IDF needed: `.github/workflows/build-my-board.yml` runs on every push to `main`, or manually through `workflow_dispatch` (board name defaults to `esp-sparkbot`). It uses the `espressif/idf:release-v5.4` container and runs `python scripts/release.py esp-sparkbot`, producing two artifacts in about 4–6 minutes:

| Artifact | Size | Flash offset | Contents | When to use |
| --- | --- | --- | --- | --- |
| `xiaozhi-esp-sparkbot-merged` | ≈4.9MB | **`0x0` (default)** | full image: bootloader, partition table, wake word model | **Default choice**: first flash, unbricking, partition changes and **wake word changes**. nvs is 0xFF, so **WiFi config, turn calibration and volume are erased** |
| `xiaozhi-esp-sparkbot-app` | ≈3.9MB | `0x100000` (ota_0) | app only | **Incremental update only**: after flashing the matching full image, when you only changed application code. Keeps nvs / model, so all settings survive |

> **Flash the merged image at `0x0` by default**; only flash the app at `0x100000` when the board is already running the same full image and you just want to update the application. With an unchanged partition table, `merged[0x100000:]` is byte-identical to `xiaozhi.bin`; if the partition table changes you must use merged.

### 4.2 Flashing from the Command Line

Use an environment with esptool (`pip install esptool`), preferably through `python -m esptool`:

```bash
# Recommended default: full image at 0x0 (first flash / unbrick / wake word change)
python -m esptool --chip esp32s3 --port COMx --baud 921600 \
  write_flash 0x0 merged-binary.bin

# Incremental app update only (after flashing the matching full image), at 0x100000
python -m esptool --chip esp32s3 --port COMx --baud 921600 \
  write_flash 0x100000 xiaozhi.bin
```

Verify the image header afterwards: `magic = 0xE9`, `chip_id = 0x09` (ESP32-S3). A browser WebSerial flasher is available at `face_service/flash.html` (`/flash` route).

### 4.3 Wi-Fi Provisioning & Logs

| Item | Notes |
| --- | --- |
| Provisioning | AP `Xiaozhi-XXXX`, web UI on port 80; **holding BOOT after joining Wi-Fi does not enter provisioning** — press it inside the boot window |
| Logs | `DISPLAY_DC/CS` conflicts with UART0, so header pins give no logs; use USB-Serial-JTAG and `scripts/serial_log.py` |
| Debug port | USB-JTAG device `303A:1001`; **do not toggle DTR/RTS with pyserial** |

---

## 5. Face Recognition Service (`face_service`)

A standalone Python service that talks to the firmware over LAN HTTP.

### 5.1 Run It

```bash
cd face_service
pip install -r requirements.txt
python face_server.py          # or start.bat on Windows / start.sh on Linux
```

- The first start downloads the InsightFace `buffalo_l` model (~300MB, cached in `~/.insightface`).
- Open `http://localhost:8001/admin` to enroll and name people from the camera, an upload, or the gallery.
- Device endpoint: `POST http://<your-LAN-IP>:8001/recognize`.

See [`face_service/README.md`](face_service/README.md) for the full API and configuration.

### 5.2 Device Configuration

- The default URL lives in `main/mcp_server.cc` (`kDefaultFaceUrl`, example `http://192.168.1.100:8001/recognize`; **change it to the LAN IP of the machine running `face_service`**).
- Or just say "set the recognition service URL to 192.168.1.20:8001": the model calls `self.camera.set_face_service_url`, which stores it in NVS (namespace `face`, key `url`), so no reflash when the network changes.

### 5.3 Recognition Flow

1. The user asks "who is this" → the model calls `self.camera.identify_person` (or mistakenly `take_photo`, which `IsPersonQuestion()` reroutes using Chinese keywords).
2. `Capture()` grabs a frame; `PostImage()` encodes JPEG (quality 80) on a worker thread and streams it in chunks through a 40-slot FreeRTOS queue as `multipart/form-data` + chunked, with `Device-Id` / `Client-Id` headers.
3. The server detects faces, extracts embeddings and compares with threshold 0.45 (default); it returns `{"success": true, "name": "...", "result": "..."}`.
4. `result` is itself an instruction for the LLM (e.g. "This is X. Reply with one greeting… do not mention scores, similarity or latency"); confidence and timing stay in server logs. **Changing the wording only touches the server, no firmware rebuild needed.**
5. All failures collapse into JSON: no URL → `Face recognition URL is not set`; connection failure / non-200 → `{"success": false, "message": "..."}`.

Server endpoints:

| Endpoint | Purpose |
| --- | --- |
| `POST /recognize` | Device call (multipart: `question` + `file`) |
| `POST /recognize_base64` | Debug call (JSON base64) |
| `GET /admin` · `/api/state` · `/api/gallery` · `/api/logs` | Admin page and status |
| `POST /api/preview` · `/api/enroll` · `DELETE /api/users/{name}` | Pre-check / enroll / delete a person |
| `POST /reload` · `GET /health` · `/list` · `/uploads` | Reload / health / roster / uploaded images |
| `GET /flash` | Browser WebSerial flasher |

---

## 6. MCP Tools (32 Total)

### 6.1 Chassis `self.chassis.*` (14)

| Tool | Purpose |
| --- | --- |
| `move` | Continuous drive, `speed` / `turn` in -100..100, max 60 s |
| `go_forward` / `go_back` | Drive briefly then stop, `duration` 1–10 s |
| `turn_left` / `turn_right` | Turn in place briefly (when no angle is given) |
| `turn_degrees` | Turn by angle; `degrees` is passed through (360 = full turn, 180 = U-turn) |
| `stop` | Stop immediately |
| `set_speed` / `get_status` | Set and persist cruise speed / read motion status |
| `dance` | Dance (~16 s), switches light show and restores it afterwards |
| `switch_light_mode` / `get_light_mode` | Read/write light mode, raw IDs 0–8 |
| `set_turn_calibration` / `get_turn_calibration` | Calibrate degrees/second from a measured full-turn time, stored in NVS |

### 6.2 Vision, Toys & Diagnostics (10)

| Tool | Purpose |
| --- | --- |
| `self.follow.start` | Follow by color: `hue` 0 red / 1 green / 2 blue, `target_area` 3–25 (default 8; larger = closer) |
| `self.follow.stop` | Stop, hide preview, exit following |
| `self.follow.get_status` | Matched pixels, offset, speed, FPS, `size_pm` (1000 = at target distance) |
| `self.camera.set_camera_flipped` | Flip camera orientation (NVS `camera-orient`) |
| `self.cube.show` / `roll` / `hide` | Show / roll (returns 1–6) / hide the 3D dice |
| `self.battery.get_level` | Battery percentage and charging state |
| `self.imu.probe_info` | Boot-time I2C scan result, used to identify the head-board IMU |
| `self.network.get_ip` | LAN IP and remote-control page URL |

### 6.3 Common Tools (`main/mcp_server.cc`, 8)

`self.get_device_status`, `self.audio_speaker.set_volume`, `self.screen.set_brightness`, `self.screen.set_theme`, `self.camera.take_photo`, plus these custom ones:

| Tool | Purpose |
| --- | --- |
| `self.camera.identify_person` | Send the current frame to the local recognition service and greet by name |
| `self.camera.list_known_people` | Query the face roster (prefetched into the tool description at boot) |
| `self.camera.set_face_service_url` | Change the service URL by voice and store it in NVS |

---

## 7. Phone Web Remote

The `WifiRemoteControl` component always listens on **port 8080** (port 80 is taken by provisioning; conflicting ports break the setup page). In APSTA mode the hotspot stays up even without a router.

| How to connect | URL |
| --- | --- |
| Join the device hotspot `SparkBot-Car` (default password: see `kApPass` in `components/wifi_remote_control/wifi_remote_control.cc`) | `http://192.168.4.1:8080` |
| Phone and robot on the same LAN | `http://<robot-IP>:8080` (shown at boot, or ask the assistant for the IP) |

The page provides a virtual joystick, live view, battery level and horizontal/vertical flip. Remote commands and visual following share the chassis writer; once the joystick takes over, following yields.

> **Do not open the web preview while visual following is active**: it steals JPEG frames and noticeably lowers the following frame rate.

---

## 8. Development Constraints (All Learned the Hard Way)

| # | Constraint | Consequence if violated |
| --- | --- | --- |
| 1 | Custom task priority **≤ 2** (AFE feed task is 3) | Spams `Ringbuffer of AFE(FEED) is full` |
| 2 | MCP callbacks must never block; async actions must report their expected duration | Main task stalls / the model announces completion too early |
| 3 | Do **not** add REQUIRES / PRIV_REQUIRES to `idf_component_register` in `main/CMakeLists.txt` | Disables automatic dependencies and breaks CI; new board files are picked up by `file(GLOB)` |
| 4 | `CONFIG_NEWLIB_NANO_FORMAT=y` → `printf` / `ESP_LOG` **do not support `%f`** | Format decimals as integer per-mille instead |
| 5 | Chassis UART is TX-only, no delimiter, no checksum; chassis `sscanf` parses only the first group | Space commands ≥150ms apart; `d1` blocks for 15.8 s; send `w{n}` first |
| 6 | Camera RGB565 is **big-endian** | Byte-swap with `__builtin_bswap16` before per-pixel work, and check `fb->len >= 240*240*2` |
| 7 | Live preview must use `PreviewBuffer()/CommitPreview()/HidePreview()` | Do not use `Capture()`; same pointer is not redrawn, so call `lv_obj_invalidate` |
| 8 | Distance loop = `sqrt(area/target_area)`; target blob via 8-connected flood fill | Raw area × gain is too aggressive up close and too weak far away; a fixed 7×7 window saturates at 19% |
| 9 | Speed ramp limiting must come **before** `clamp` | Reversed order overshoots `max_speed` |
| 10 | Changing the wake word changes the model partition | Flashing only the app does nothing; flash the model partition too |

---

## 9. Known Limitations & Next Steps

| Limitation | Notes / Path Forward |
| --- | --- |
| Open-loop turns | No encoders; angle = rate × time. Default 90°/s is an estimate; run `set_turn_calibration` |
| IMU not integrated yet | Head board has an IMU (likely BMI270 @ 0x68; confirm via `self.imu.probe_info`), the only path to yaw closed-loop; firmware only scans it today |
| Audio | ES8311 single mic, no dual-mic → no DOA; server-side AEC removed, only the wake word can interrupt |
| Camera | PWDN / RESET are NC; cannot be powered down in software, only externally |
| Model capacity | model partition is only 960KB; YOLO / esp-dl semantic following does not fit; literal custom wake words need a 4MB model partition, which changes addresses and requires full USB flashing |
| Expansion | Pins exhausted; I2C is the only free bus |
| Face recognition needs the external service | Device does not cache the face DB; offline means unavailable. The Chinese-keyword reroute fails for English questions |
| Touch channels uncalibrated | All three channels are registered and log diagnostics, but which is the top confirm key is undocumented; double-tap and check `Touch[n]` logs, then change `TOUCH_PRIMARY_INDEX` |
| Lights | Raw IDs 0–8; tested 3/4/5/7 work, others unverified |

---

## 10. Data & Privacy

The repository contains **no** real face photos, face embedding databases or runtime logs. These paths are ignored by `.gitignore`; please do not commit them:

```
face_service/photos/        # raw enrollment photos (filename = person name)
face_service/face_db.json   # face database (name + 512-d embedding)
face_service/uploads/       # images uploaded by the device
face_service/*.log          # recognition logs
```

Enroll your own photos on first deployment; all face data stays on your machine.

---

## 11. License & Credits

- Upstream **xiaozhi-esp32** by 虾哥, **MIT**, see [`LICENSE`](LICENSE); original READMEs kept in [`docs/xiaozhi-upstream/`](docs/xiaozhi-upstream/).
- [`esp_sparkbot/`](esp_sparkbot/) is Espressif's official [ESP-SparkBot](https://github.com/espressif/esp-sparkbot) source, **Apache-2.0**, see [`esp_sparkbot/LICENSE`](esp_sparkbot/LICENSE).
- `face_service/` is built on FastAPI + InsightFace (`buffalo_l` model); models and dependencies follow their own licenses.
- Built on ESP-IDF 5.4, ESP-SR, LVGL, esp32-camera and other Espressif open-source components.
- Board customizations, the remote-control component and the visual following code in this fork remain MIT licensed.
