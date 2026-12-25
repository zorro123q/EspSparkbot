"""
enroll.py — 命令行注册人脸（不需要先启动服务）

用法:
  python enroll.py 张三 photo.jpg              # 注册单张
  python enroll.py 张三 a.jpg b.jpg            # 同一个人多张
  python enroll.py --dir photos/               # 扫描目录，文件名=人名
  python enroll.py --list                      # 查看已注册
  python enroll.py --remove 张三               # 删除某人
"""
import os
import sys
import json

import cv2
import numpy as np
from insightface.app import FaceAnalysis

DB_PATH = os.getenv("DB_PATH", "face_db.json")
PHOTOS_DIR = os.getenv("PHOTOS_DIR", "photos")

print("loading InsightFace buffalo_l ...")
# 与 face_server.py 保持一致，用 320（设备图是 240x240 小图）
face_app = FaceAnalysis(name="buffalo_l", providers=["CPUExecutionProvider"])
face_app.prepare(ctx_id=0, det_size=(320, 320))
print("model ready")


def load():
    if not os.path.exists(DB_PATH):
        return {}
    with open(DB_PATH, encoding="utf-8") as f:
        data = json.load(f)
    return {k: [np.asarray(v, dtype=np.float32) for v in vs] for k, vs in data.items()}


def save(db):
    with open(DB_PATH, "w", encoding="utf-8") as f:
        json.dump({k: [v.tolist() for v in vs] for k, vs in db.items()},
                  f, ensure_ascii=False)
    print(f"已保存 {len(db)} 人 -> {DB_PATH}")


def imread_unicode(path):
    """Windows 下 cv2.imread 不支持中文路径"""
    try:
        with open(path, "rb") as f:
            return cv2.imdecode(np.frombuffer(f.read(), np.uint8), cv2.IMREAD_COLOR)
    except OSError:
        return None


def extract(path):
    img = imread_unicode(path)
    if img is None:
        print(f"  [跳过] 读不了 {path}")
        return None
    faces = face_app.get(img)
    if not faces:
        print(f"  [跳过] {path} 没检测到人脸")
        return None
    faces.sort(key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]),
               reverse=True)
    return faces[0].normed_embedding


def cmd_list(db):
    if not db:
        print("人脸库是空的")
        return
    print(f"已注册 {len(db)} 人:")
    for name, vecs in db.items():
        print(f"  {name}  ({len(vecs)} 张特征)")


def cmd_remove(db, name):
    if name in db:
        del db[name]
        save(db)
        print(f"已删除 {name}")
    else:
        print(f"{name} 不在库里")


def cmd_dir(db, d):
    if not os.path.isdir(d):
        print(f"目录不存在: {d}")
        return
    n = 0
    for fn in sorted(os.listdir(d)):
        if not fn.lower().endswith((".jpg", ".jpeg", ".png", ".bmp", ".webp")):
            continue
        name = os.path.splitext(fn)[0]
        emb = extract(os.path.join(d, fn))
        if emb is not None:
            # 覆盖式：先清掉该人的旧特征，避免反复执行导致特征重复累积
            db.pop(name, None)
            db[name] = [emb]
            n += 1
            print(f"  [注册] {name}")
    save(db)
    print(f"本次注册 {n} 张")


def cmd_person(db, name, paths):
    added = 0
    for p in paths:
        emb = extract(p)
        if emb is not None:
            db.setdefault(name, []).append(emb)
            added += 1
            print(f"  [注册] {name} <- {p}")
    if added:
        save(db)
    else:
        print("没有可注册的图片")


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return

    db = load()

    if args[0] == "--list":
        cmd_list(db)
    elif args[0] == "--remove":
        if len(args) < 2:
            print("用法: python enroll.py --remove 张三")
            return
        cmd_remove(db, args[1])
    elif args[0] == "--dir":
        cmd_dir(db, args[1] if len(args) > 1 else PHOTOS_DIR)
    elif len(args) >= 2:
        cmd_person(db, args[0], args[1:])
    else:
        print("参数不对，python enroll.py --help 看用法")


if __name__ == "__main__":
    main()
