#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ]; then
  echo "[首次运行] 创建虚拟环境..."
  python3 -m venv .venv
  .venv/bin/pip install -q "numpy<2"
  .venv/bin/pip install -r requirements.txt
fi

echo "启动人脸识别服务: http://0.0.0.0:8001  (Ctrl+C 停止)"
exec .venv/bin/python face_server.py
