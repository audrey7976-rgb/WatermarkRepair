@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 此脚本会在本机已有 Python 环境时打包 EXE。
echo 如果你不想安装 Python，请按 使用说明-免Python版.md 使用 GitHub 云端构建。
py -m pip install --upgrade pip
py -m pip install -r requirements.txt pyinstaller
py -m PyInstaller --noconfirm --clean --onefile --windowed --name WatermarkRepair --collect-all imageio_ffmpeg main.py
if errorlevel 1 (
  echo 打包失败。
  pause
  exit /b 1
)
echo.
echo EXE 已生成：dist\WatermarkRepair.exe
pause
