"""
face_server.py — 小智设备人脸识别服务

设备侧
  POST /recognize        设备调用（multipart: question + file）
  POST /recognize_base64 调试调用（JSON base64）
人脸库管理（浏览器打开 /admin）
  GET    /admin             可视化管理页：拍照 / 上传 / 图库选图 → 命名入库
  GET    /api/state         人数、特征总数、阈值、用户列表
  GET    /api/gallery       设备上传过的图片
  POST   /api/preview       入库前预检（检出几张脸、像库里的谁）
  POST   /api/enroll        入库（mode=append 追加 / mode=replace 覆盖）
  DELETE /api/users/{name}  删除某人
其它
  POST /enroll           旧的 JSON base64 注册接口（保留兼容）
  POST /reload           全量刷新：重读 face_db.json + 扫描 photos/
  GET  /health  /list  /uploads
"""
import os, json, time, base64, glob, logging
import itertools
from collections import deque
from typing import Dict, List, Optional
from urllib.parse import quote

import cv2
import numpy as np
from fastapi import FastAPI, File, UploadFile, Form, Request, HTTPException
from fastapi.responses import JSONResponse, HTMLResponse, FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from insightface.app import FaceAnalysis

PHOTOS_DIR = os.getenv("PHOTOS_DIR", "photos")
DB_PATH    = os.getenv("DB_PATH", "face_db.json")
UPLOAD_DIR = os.getenv("UPLOAD_DIR", "uploads")
LOG_PATH   = os.getenv("LOG_PATH", "recognize.log")
THRESHOLD  = float(os.getenv("THRESHOLD", "0.45"))  # 设备仰拍图相似度偏低，0.45 更稳
PORT       = int(os.getenv("PORT", "8001"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOG_PATH, encoding="utf-8"),
    ],
)
log = logging.getLogger("face")

# ---- 内存日志环形缓冲：终端里能看到什么，网页端就同步能看到什么 ----
LOG_BUF: deque = deque(maxlen=300)
_log_seq = itertools.count(1)


class RingBufferHandler(logging.Handler):
    """把 face 日志器的输出同步存进内存环，供 GET /api/logs 增量轮询"""
    def emit(self, record):
        try:
            msg = self.format(record)
        except Exception:
            return
        LOG_BUF.append({"id": next(_log_seq), "level": record.levelname, "msg": msg})


_ring = RingBufferHandler()
_ring.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S"))
log.addHandler(_ring)

log.info("loading InsightFace buffalo_l ...")
# det_size 用 320：设备上传的是 240x240 小图，用 640 会把人脸放大糊掉导致检测失败
face_app = FaceAnalysis(name="buffalo_l", providers=["CPUExecutionProvider"])
face_app.prepare(ctx_id=0, det_size=(320, 320))
log.info("model ready")

DB: Dict[str, List[np.ndarray]] = {}


def to_bgr(raw: bytes) -> Optional[np.ndarray]:
    return cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)


def imread_unicode(path: str) -> Optional[np.ndarray]:
    """Windows 下 cv2.imread 不支持中文路径，用 open + imdecode 绕开"""
    try:
        with open(path, "rb") as f:
            return to_bgr(f.read())
    except OSError:
        return None


def biggest_face_embedding(img_bgr: np.ndarray) -> Optional[np.ndarray]:
    faces = face_app.get(img_bgr)          # insightface 要求 BGR
    if not faces:
        return None
    faces.sort(key=lambda f: (f.bbox[2]-f.bbox[0]) * (f.bbox[3]-f.bbox[1]), reverse=True)
    return faces[0].normed_embedding       # 已 L2 归一化，点积即余弦


def save_db():
    with open(DB_PATH, "w", encoding="utf-8") as f:
        json.dump({k: [v.tolist() for v in vs] for k, vs in DB.items()},
                  f, ensure_ascii=False)
    log.info("db saved: %d people", len(DB))


def build_db(merge: bool = True) -> int:
    """扫描 PHOTOS_DIR 重建特征。

    merge=True（默认）：保留 face_db.json 里已有的人，只用 photos/ 里的同名文件覆盖。
                        这样用 enroll.py / /enroll 加进来的人不会被 /reload 冲掉。
    merge=False：清空重建，只保留 photos/ 里有的（原来会丢数据，慎用）。
    """
    if not merge:
        DB.clear()
    if not os.path.isdir(PHOTOS_DIR):
        log.warning("photos dir not found: %s", PHOTOS_DIR)
        return len(DB)
    for fn in sorted(os.listdir(PHOTOS_DIR)):
        if not os.path.isfile(os.path.join(PHOTOS_DIR, fn)):
            continue  # 跳过 _removed/ 等子目录
        if not fn.lower().endswith((".jpg", ".jpeg", ".png", ".bmp", ".webp")):
            continue
        name = os.path.splitext(fn)[0]
        img = imread_unicode(os.path.join(PHOTOS_DIR, fn))
        if img is None:
            log.warning("cannot read %s", fn); continue
        emb = biggest_face_embedding(img)
        if emb is None:
            log.warning("no face in %s", fn); continue
        # 覆盖式：同名文件重复 reload 不会累积重复特征
        DB[name] = [emb]
        log.info("registered %s", name)
    save_db()
    return len(DB)


def load_db() -> int:
    if not os.path.exists(DB_PATH):
        return build_db()
    with open(DB_PATH, encoding="utf-8") as f:
        data = json.load(f)
    DB.clear()
    for name, vecs in data.items():
        DB[name] = [np.asarray(v, dtype=np.float32) for v in vecs]
    if not DB and os.path.isdir(PHOTOS_DIR):
        log.info("db empty, scanning %s ...", PHOTOS_DIR)
        return build_db()
    log.info("db loaded: %d people", len(DB))
    return len(DB)


def match(emb: np.ndarray):
    best_name, best_score = None, -1.0
    for name, vecs in DB.items():
        for v in vecs:
            s = float(np.dot(emb, v))
            if s > best_score:
                best_name, best_score = name, s
    return best_name, best_score


def do_recognize(raw: bytes, client_ip: str = "-", question: str = "") -> JSONResponse:
    t0 = time.time()

    # 1) 先把设备传来的图片原样存下来，方便肉眼核对
    ts = time.strftime("%Y%m%d_%H%M%S")
    safe_ip = client_ip.replace(":", "-").replace(".", "-")
    fname = f"{ts}_{safe_ip}.jpg"
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    try:
        with open(os.path.join(UPLOAD_DIR, fname), "wb") as f:
            f.write(raw)
        log.info("收到图片 | 来源=%s | 大小=%dB | 问题=%r | 已存=%s",
                 client_ip, len(raw), question, fname)
    except OSError as e:
        log.warning("保存图片失败: %s", e)
        fname = None

    img = to_bgr(raw)
    if img is None:
        log.warning("识别失败 | 来源=%s | 原因=图片解码失败", client_ip)
        return JSONResponse({"success": False, "result": "图片解码失败"})

    h, w = img.shape[:2]
    emb = biggest_face_embedding(img)
    if emb is None:
        log.warning("识别失败 | 来源=%s | 图片=%dx%d | 原因=未检测到人脸", client_ip, w, h)
        return JSONResponse({"success": False, "result": "画面里没有检测到人脸"})

    if not DB:
        log.warning("识别失败 | 来源=%s | 原因=人脸库为空", client_ip)
        return JSONResponse({"success": False, "result": "人脸库是空的，请先在 photos/ 放照片"})

    name, score = match(emb)
    ms = int((time.time() - t0) * 1000)

    if score >= THRESHOLD:
        log.info("识别成功 | 来源=%s | 图片=%dx%d | 结果=%s | 置信度=%.3f | 耗时=%dms | 文件=%s",
                 client_ip, w, h, name, score, ms, fname)
        # 返回体里刻意不放 confidence / 耗时：模型看到数字就会念出来，用户只要打招呼。
        # 相似度和耗时只留在 log 里（终端 + 网页日志面板都能看到）。
        return JSONResponse({
            "success": True,
            "name": name,
            "result": f"这位是{name}。只回一句招呼：你好呀~，{name}！加一句亲切的问候语，同时不要说任何分数、相似度或耗时。",
        })

    log.info("未匹配 | 来源=%s | 图片=%dx%d | 最接近=%s | 相似度=%.3f | 耗时=%dms | 文件=%s",
             client_ip, w, h, name, score, ms, fname)
    return JSONResponse({
        "success": True,
        "name": None,
        "result": "这个人不在人脸库里。只礼貌地说一句不认识，不要说任何分数或相似度。",
    })


app = FastAPI(title="Xiaozhi Face Recognition", docs_url="/docs")
load_db()   # 启动即加载

# 品牌静态资源（训机师学苑 Logo 等），供 /admin 页面引用
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
os.makedirs(STATIC_DIR, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/health")
def health():
    return {"status": "ok", "people": len(DB), "threshold": THRESHOLD}


@app.get("/list")
def list_people():
    return {"users": list(DB.keys()), "count": len(DB)}


@app.get("/uploads", response_class=HTMLResponse)
def uploads_page():
    """浏览器打开 /uploads 直接看设备传来的照片"""
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    files = sorted(glob.glob(os.path.join(UPLOAD_DIR, "*.jpg")), reverse=True)[:40]
    cards = []
    for p in files:
        fn = os.path.basename(p)
        kb = os.path.getsize(p) / 1024
        cards.append(
            f'<a class="card" href="/uploads/{fn}" target="_blank">'
            f'<img src="/uploads/{fn}" loading="lazy" alt="{fn}">'
            f'<div class="meta">{fn}<br>{kb:.0f} KB</div></a>'
        )
    body = "".join(cards) if files else '<p class="empty">还没有收到图片。对设备说「看看这是谁」试试。</p>'
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<title>设备上传的图片</title><style>"
        "body{font-family:system-ui,-apple-system,sans-serif;background:#111;color:#eee;margin:24px}"
        "h1{font-size:16px;font-weight:500;margin:0 0 16px}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:14px}"
        ".card{background:#1b1b1b;border-radius:10px;overflow:hidden;text-decoration:none;color:#aaa}"
        ".card img{width:100%;display:block;aspect-ratio:1/1;object-fit:cover}"
        ".meta{padding:8px 10px;font-size:11px;line-height:1.5;word-break:break-all}"
        ".empty{color:#888}"
        "</style></head><body>"
        f"<h1>设备上传的图片（最近 {len(files)} 张）</h1>"
        f"<div class='grid'>{body}</div>"
        "</body></html>"
    )


@app.get("/uploads/{filename}")
def get_upload(filename: str):
    if os.path.basename(filename) != filename:
        return JSONResponse({"error": "invalid"}, status_code=400)
    path = os.path.join(UPLOAD_DIR, filename)
    if not os.path.exists(path):
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(path, media_type="image/jpeg")


@app.post("/reload")
def reload_db(merge: bool = True):
    """全量刷新：先重读 face_db.json（把 enroll.py 离线加的人拉进来），
    再扫描 photos/ 覆盖同名文件。

    - 默认 merge=true：不清空，enroll.py 注册的人不会丢
    - merge=false：清空重建，只保留 photos/ 里有的人（慎用）
    """
    if merge and os.path.exists(DB_PATH):
        with open(DB_PATH, encoding="utf-8") as f:
            data = json.load(f)
        DB.clear()
        for name, vecs in data.items():
            DB[name] = [np.asarray(v, dtype=np.float32) for v in vecs]
    return {"loaded": build_db(merge=merge), "merged": merge, "users": list(DB.keys())}


# ---------------- 人脸库 Web 管理页 ----------------

HERE = os.path.dirname(os.path.abspath(__file__))
ADMIN_PATH = os.path.join(HERE, "admin.html")


def locate_face(img_bgr: np.ndarray):
    """返回 (最大人脸对象, 人脸总数, bbox)"""
    faces = face_app.get(img_bgr)
    if not faces:
        return None, 0, None
    faces.sort(key=lambda f: (f.bbox[2]-f.bbox[0]) * (f.bbox[3]-f.bbox[1]), reverse=True)
    f = faces[0]
    return f, len(faces), [float(v) for v in f.bbox]


def nearest(emb: np.ndarray, exclude: Optional[str] = None):
    """在库里找最像的人（可排除某人自己）。返回 (名字, 相似度)"""
    best_name, best_score = None, -1.0
    for name, vecs in DB.items():
        if name == exclude:
            continue
        for v in vecs:
            s = float(np.dot(emb, v))
            if s > best_score:
                best_name, best_score = name, s
    return best_name, best_score


@app.api_route("/admin", methods=["GET", "HEAD"], response_class=HTMLResponse)
def admin_page():
    """浏览器打开 /admin 管理人脸库（HEAD 供探活/预览工具使用）"""
    if not os.path.exists(ADMIN_PATH):
        return HTMLResponse("<h3>admin.html 不见了</h3>", status_code=500)
    with open(ADMIN_PATH, encoding="utf-8") as f:
        return HTMLResponse(f.read())


@app.get("/")
def root_redirect():
    """浏览器访问根路径自动跳到管理页，防止打错地址一片 404"""
    return RedirectResponse("/admin", status_code=307)


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    """浏览器默认会来要 favicon，直接用学苑徽章"""
    p = os.path.join(STATIC_DIR, "logo.png")
    if os.path.exists(p):
        return FileResponse(p, media_type="image/png")
    raise HTTPException(status_code=404)


# ---------------- 固件烧录页（浏览器 WebSerial + esptool-js） ----------------
# 纯前端烧录：串口在浏览器里直接操作，固件由本服务提供下载。
# 参考实现同 esp.jziai.com（ESP Launchpad 内核），但库文件本地化，断网也能用。

FLASH_PATH = os.path.join(HERE, "flash.html")
PARENT_DIR = os.path.dirname(HERE)

# 芯片 ID → 名称（ESP 镜像头第 13 个字节）
CHIP_NAMES = {
    0: "ESP32", 2: "ESP32-S2", 5: "ESP32-C3", 9: "ESP32-S3",
    12: "ESP32-C2", 13: "ESP32-C6", 16: "ESP32-H2", 18: "ESP32-P4",
}


def firmware_roots() -> List[str]:
    """固件目录列表，可用环境变量 FIRMWARE_DIRS（分号/冒号分隔）覆盖"""
    raw = os.getenv("FIRMWARE_DIRS", "").strip()
    if raw:
        cands = [p for p in raw.split(os.pathsep) if p]
    else:
        cands = [
            os.path.join(PARENT_DIR, "烧录文件"),
            os.path.join(PARENT_DIR, "xiaozhi-esp32-1.9.4", "releases"),
            os.path.join(HERE, "firmware"),
        ]
    return [os.path.realpath(p) for p in cands if os.path.isdir(p)]


def firmware_meta(path: str):
    """(大小, 芯片名, 镜像头是否合法) —— 只看前 32 字节，5MB 的文件也不会读慢"""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(32)
    except OSError:
        return 0, None, False
    magic_ok = len(head) >= 13 and head[0] == 0xE9
    chip = CHIP_NAMES.get(head[12], "chip_id=%d" % head[12]) if magic_ok else None
    return size, chip, magic_ok


@app.api_route("/flash", methods=["GET", "HEAD"], response_class=HTMLResponse)
def flash_page():
    """浏览器打开 /flash：连接设备 + 烧录固件"""
    if not os.path.exists(FLASH_PATH):
        return HTMLResponse("<h3>flash.html 不见了</h3>", status_code=500)
    with open(FLASH_PATH, encoding="utf-8") as f:
        return HTMLResponse(f.read())


@app.get("/api/firmware")
def api_firmware():
    """扫描固件目录，返回可烧录的 .bin 列表（按修改时间倒序，最新的排最前）"""
    items = []
    for ri, root in enumerate(firmware_roots()):
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames.sort()
            for fn in sorted(filenames):
                if not fn.lower().endswith(".bin"):
                    continue
                full = os.path.join(dirpath, fn)
                if not os.path.isfile(full):
                    continue
                rel = os.path.relpath(full, root).replace("\\", "/")
                folder = os.path.basename(dirpath) if os.path.abspath(dirpath) != root else ""
                stem = os.path.splitext(fn)[0]
                if stem.startswith("merged-binary-"):
                    stem = stem[len("merged-binary-"):]   # releases/ 里的长文件名只留后缀
                size, chip, magic_ok = firmware_meta(full)
                items.append({
                    "id": "%d/%s" % (ri, quote(rel)),
                    "label": folder or stem,
                    "file": fn,
                    "source": os.path.basename(root) or root,
                    "size": size,
                    "mtime": time.strftime("%m-%d %H:%M", time.localtime(os.path.getmtime(full))),
                    "chip": chip,
                    "valid": magic_ok,
                    "_ts": os.path.getmtime(full),
                })
    items.sort(key=lambda x: x["_ts"], reverse=True)
    for it in items:
        it.pop("_ts", None)
    return {"items": items, "roots": [os.path.basename(r) for r in firmware_roots()]}


@app.get("/firmware/{fid:path}")
def get_firmware(fid: str):
    """按 id 下发固件二进制。路径必须落在允许的固件目录内，防目录穿越。"""
    roots = firmware_roots()
    try:
        ri_s, rel = fid.split("/", 1)
        root = roots[int(ri_s)]
    except (ValueError, IndexError):
        raise HTTPException(status_code=404, detail="固件不存在")
    rel = rel.lstrip("/")   # 路径里的中文已被 ASGI 层解码，这里不要再 unquote（会二次解码）
    if not rel.lower().endswith(".bin"):
        raise HTTPException(status_code=404, detail="只允许下载 .bin")
    full = os.path.realpath(os.path.join(root, rel))
    try:
        inside = os.path.commonpath([root, full]) == root
    except ValueError:
        inside = False
    if not inside or not os.path.isfile(full):
        raise HTTPException(status_code=404, detail="固件不存在")
    size = os.path.getsize(full)
    log.info("固件下载 | %s | %.2fMB", os.path.basename(full), size / 1048576)
    return FileResponse(full, media_type="application/octet-stream",
                        filename=os.path.basename(full))


@app.get("/api/state")
def api_state():
    return {
        "people": len(DB),
        "vecs": sum(len(v) for v in DB.values()),
        "threshold": THRESHOLD,
        "users": [{"name": k, "vecs": len(v)} for k, v in DB.items()],
    }


@app.get("/api/logs")
def api_logs(after: int = 0):
    """网页端实时日志：after 传上次拿到的最大 id，只返回增量"""
    items = [e for e in LOG_BUF if e["id"] > after]
    return {
        "logs": items,
        "last": items[-1]["id"] if items else after,
        "total": len(LOG_BUF),
    }


@app.get("/api/gallery")
def api_gallery(limit: int = 36):
    """设备上传过的图片，可直接点选注册"""
    items = []
    if os.path.isdir(UPLOAD_DIR):
        names = [f for f in os.listdir(UPLOAD_DIR)
                 if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))]
        for fn in sorted(names, reverse=True)[:limit]:
            p = os.path.join(UPLOAD_DIR, fn)
            try:
                kb = round(os.path.getsize(p) / 1024)
            except OSError:
                continue
            items.append({"filename": fn, "url": "/uploads/" + quote(fn), "kb": kb})
    return items


@app.post("/api/preview")
async def api_preview(file: UploadFile = File(...)):
    """入库前预检：能不能检出人脸、像库里的谁"""
    img = to_bgr(await file.read())
    if img is None:
        return {"success": False, "result": "图片解码失败"}
    face, n, bbox = locate_face(img)
    if face is None:
        return {"success": False, "result": "画面里没有检测到人脸", "faces": 0}
    name, score = nearest(face.normed_embedding)
    h, w = img.shape[:2]
    return {
        "success": True,
        "faces": n,
        "size": [w, h],
        "bbox": bbox,
        "similar_to": name,
        "similar_score": round(score, 4),
        "known": score >= THRESHOLD,
    }


@app.post("/api/enroll")
async def api_enroll(name: str = Form(""), file: UploadFile = File(...),
                     mode: str = Form("append")):
    """网页入库。mode=append 追加特征，mode=replace 覆盖这个人的全部特征"""
    name = name.strip()
    if not name:
        return {"success": False, "result": "姓名不能为空"}
    if len(name) > 20:
        return {"success": False, "result": "姓名太长了（最多 20 字）"}
    if mode not in ("append", "replace"):
        mode = "append"

    img = to_bgr(await file.read())
    if img is None:
        return {"success": False, "result": "图片解码失败"}
    face, n, _ = locate_face(img)
    if face is None:
        return {"success": False, "result": "画面里没有检测到人脸"}
    emb = face.normed_embedding

    # 同一张图重复入库：直接拦掉，避免特征里塞垃圾
    if name in DB and mode == "append":
        dup = max((float(np.dot(emb, v)) for v in DB[name]), default=-1.0)
        if dup > 0.995:
            return {"success": False, "result": "这张照片已经入库过了（特征几乎完全一致）"}

    # 和库里别人撞脸时给个提醒，但仍然入库（可能是双胞胎/误判，由人来判断）
    other, other_score = nearest(emb, exclude=name)
    warning = None
    if other is not None and other_score >= THRESHOLD:
        warning = f"注意：这张脸与「{other}」相似度 {other_score:.2f}，确认不是同一个人？"

    if mode == "replace" or name not in DB:
        DB[name] = [emb]
    else:
        DB[name].append(emb)
    save_db()

    log.info("网页入库 | 名字=%s | 模式=%s | 检测人脸=%d | 该人特征=%d | 库=%d人",
             name, mode, n, len(DB[name]), len(DB))
    return {
        "success": True,
        "name": name,
        "faces": n,
        "total_vecs": len(DB[name]),
        "people": len(DB),
        "warning": warning,
    }


@app.delete("/api/users/{name}")
def api_delete_user(name: str):
    if name not in DB:
        return JSONResponse({"success": False, "result": f"库里没有「{name}」"}, status_code=404)
    del DB[name]
    save_db()
    # 同步把 photos/ 下同名底图移入 _removed/：否则下次 /reload 会按同名文件"复活"
    moved = []
    removed_dir = os.path.join(PHOTOS_DIR, "_removed")
    if os.path.isdir(PHOTOS_DIR):
        os.makedirs(removed_dir, exist_ok=True)
        for fn in os.listdir(PHOTOS_DIR):
            path = os.path.join(PHOTOS_DIR, fn)
            if not os.path.isfile(path):
                continue
            root, ext = os.path.splitext(fn)
            if root == name and ext.lower() in (".jpg", ".jpeg", ".png", ".bmp", ".webp"):
                try:
                    os.rename(path, os.path.join(removed_dir, fn))
                    moved.append(fn)
                except OSError as e:
                    log.warning("底图移动失败 %s: %s", fn, e)
    log.info("网页删除 | 名字=%s | 剩余=%d人 | 移走底图=%s", name, len(DB), moved or "无")
    return {"success": True, "people": len(DB), "photos_moved": moved}


@app.post("/recognize")
async def recognize(request: Request, question: str = Form(""), file: UploadFile = File(...)):
    client_ip = request.client.host if request.client else "-"
    return do_recognize(await file.read(), client_ip, question)


class B64Body(BaseModel):
    image_base64: str
    question: str = ""


@app.post("/recognize_base64")
def recognize_base64(body: B64Body):
    return do_recognize(base64.b64decode(body.image_base64), "debug", body.question)


class EnrollBody(BaseModel):
    name: str
    image_base64: str


@app.post("/enroll")
def enroll(body: EnrollBody):
    img = to_bgr(base64.b64decode(body.image_base64))
    if img is None:
        return JSONResponse({"success": False, "result": "图片解码失败"})
    emb = biggest_face_embedding(img)
    if emb is None:
        return JSONResponse({"success": False, "result": "画面里没有检测到人脸"})
    DB.setdefault(body.name, []).append(emb)
    save_db()
    return {"success": True, "name": body.name, "people": len(DB)}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=PORT)
