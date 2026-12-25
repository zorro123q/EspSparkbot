# face_service · 本地人脸识别服务

小智 ESP-SparkBot 配套的局域网人脸识别服务端。设备端通过 MCP 工具 `self.camera.identify_person` 把摄像头抓拍上传到这里，服务端用 InsightFace 做人脸检测与特征比对，把「是谁」返回给设备端大模型。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `face_server.py` | FastAPI 主体：`/recognize`（设备 multipart）、`/recognize_base64`（调试）、`/admin` 管理页、`/flash` 浏览器 WebSerial 烧录页、`/list`、`/reload`、`/health` 等 |
| `enroll.py` | 命令行注册人脸，不依赖服务进程 |
| `admin.html` / `flash.html` | 人脸库管理页 / 烧录页 |
| `static/vendor/esptool.bundle.js` | 烧录页使用的 esptool-js |
| `requirements.txt` | Python 依赖 |
| `start.bat` / `start.sh` / `open_admin.bat` | 一键启动脚本 |

## 安装与启动

```bash
pip install -r requirements.txt
python face_server.py
```

或 Windows 双击 `start.bat`，Linux/macOS 执行 `./start.sh`。

- 首次运行会自动下载 InsightFace `buffalo_l` 模型（约 300MB，缓存目录 `~/.insightface`）。
- 服务默认监听 `0.0.0.0:8001`。
- 管理页：`http://localhost:8001/admin`；设备调用地址：`http://<本机局域网IP>:8001/recognize`。

## 录入人脸

**网页**：打开 `/admin`，拍照或上传图片 → 命名 → 入库（`mode=replace` 覆盖 / `append` 追加）。

**命令行**：

```bash
python enroll.py 张三 photo.jpg          # 注册单张
python enroll.py 张三 a.jpg b.jpg        # 同一个人的多张
python enroll.py --dir photos/           # 扫描目录，文件名即人名
python enroll.py --list                  # 查看已注册
python enroll.py --remove 张三           # 删除某人
```

## 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `PHOTOS_DIR` | `photos` | 录入用照片目录（文件名=人名） |
| `DB_PATH` | `face_db.json` | 特征库路径 |
| `UPLOAD_DIR` | `uploads` | 设备上传的待识别图片 |
| `LOG_PATH` | `recognize.log` | 日志文件 |
| `THRESHOLD` | `0.45` | 相似度阈值（设备仰拍图偏低，0.45 更稳） |
| `PORT` | `8001` | 监听端口 |

## 接口速查

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/recognize` | 设备调用：multipart `question` + `file` |
| POST | `/recognize_base64` | 调试调用：JSON base64 |
| GET | `/health` · `/list` | 健康检查 / 已注册名单 |
| GET | `/api/state` · `/api/logs` · `/api/gallery` · `/api/firmware` | 管理页数据 |
| POST | `/api/preview` · `/api/enroll` | 入库前预检 / 入库 |
| DELETE | `/api/users/{name}` | 删除某人 |
| POST | `/reload` | 重读 `face_db.json` 并全量刷新 |
| GET | `/admin` · `/flash` · `/uploads` | 管理页 / 烧录页 / 上传图浏览 |

`/recognize` 返回 `{"success": true, "name": "...", "result": "..."}`，其中 `result` 是写给设备端大模型的提示词（已包含「不要报置信度 / 耗时」等约束），**改话术只改服务端，不需要重编固件**。

## 数据与隐私

以下内容已在仓库根 `.gitignore` 中忽略，**切勿提交**：

- `photos/` — 录入用原始人脸照片
- `face_db.json` — 姓名 + 人脸特征向量
- `uploads/` — 设备上传的待识别图片
- `*.log` / `*.out` — 识别日志与运行输出

克隆仓库后直接启动即可，首次入库会自动生成 `face_db.json`。
