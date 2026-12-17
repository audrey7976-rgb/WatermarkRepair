@echo off
chcp 65001 >nul
title 安装图片视频修复工具
echo 正在检查 Python...
py --version
if errorlevel 1 (
  echo 未检测到 Python。请先从 https://www.python.org/downloads/windows/ 安装 Python 3.11 或更新版本，并勾选 Add Python to PATH。
  pause
  exit /b 1
)
echo 正在安装依赖，请稍候...
py -m pip install --upgrade pip
py -m pip install -r requirements.txt
if errorlevel 1 (
  echo 安装失败，请检查网络或 Python 环境。
  pause
  exit /b 1
)
echo 安装完成！
pause
