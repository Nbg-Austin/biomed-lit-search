@echo off
chcp 65001 >nul
cd /d %~dp0
where python >nul 2>nul
if errorlevel 1 (
  echo [错误] 没找到 Python，请先安装 Python 3.8+：https://www.python.org/downloads/
  echo 安装时记得勾选 Add Python to PATH，装完再双击本文件。
  pause
  exit /b 1
)
echo 正在启动生物医药文献检索，浏览器将自动打开 http://127.0.0.1:8765
echo 关闭本窗口即停止服务。
start "" http://127.0.0.1:8765
python app.py
pause
