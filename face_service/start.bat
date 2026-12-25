@echo off
cd /d "%~dp0"
title 人脸识别服务 8001
color 0B

rem ================= 1. 选 python =================
set "PY=python"

rem ================= 2. 8001 是否已在跑 =================
netstat -ano | findstr /i "LISTENING" | findstr ":8001" >nul
if %errorlevel%==0 goto ALREADY

rem ================= 3. 启动服务 =================
echo ============================================================
echo   人脸识别服务启动中（模型加载约 2 秒，请勿关窗口）
echo.
echo   人脸库管理（网页端）: http://localhost:8001/admin
echo   设备传上来的图    : http://localhost:8001/uploads
echo   设备调用接口      : http://本机局域网IP:8001/recognize
echo.
echo   服务窗口不要关；要停就按 Ctrl+C
echo ============================================================
echo.

start "" /min "%~dp0open_admin.bat"
"%PY%" face_server.py
if errorlevel 1 goto FAILED
goto END

:ALREADY
echo.
echo [提示] 8001 端口已经在监听，说明服务本来就在跑，
echo        不需要再启动一次。已帮你打开网页端。
start "" http://localhost:8001/admin
goto END

:FAILED
echo.
echo [启动失败] 上面就是原因，常见三种：
echo   1) 缺依赖: pip install -r requirements.txt
echo   2) 模型缺失: 确认 %USERPROFILE%\.insightface\models\buffalo_l 存在
echo   3) 8001 被别的程序占了: netstat -ano ^| findstr :8001
echo.

:END
echo.
echo 按任意键关闭本窗口...
pause >nul
