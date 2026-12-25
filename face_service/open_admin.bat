@echo off
rem 等 8001 端口开始监听后再打开浏览器，最多等 30 秒
set n=0
:WAIT
set /a n+=1
netstat -ano | findstr /i "LISTENING" | findstr ":8001" >nul
if %errorlevel%==0 goto OPEN
if %n% GEQ 30 goto GIVEUP
ping -n 2 127.0.0.1 >nul
goto WAIT

:OPEN
start "" http://localhost:8001/admin
exit /b

:GIVEUP
exit /b
