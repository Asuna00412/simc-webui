@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
title SimC Forge - WoW 12.1.7 Local Raidbots WebUI

cd /d "%~dp0"

set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
if not defined SIMC_WEBUI_HOST set "SIMC_WEBUI_HOST=0.0.0.0"
if not defined SIMC_WEBUI_PORT set "SIMC_WEBUI_PORT=8765"

echo ============================================================
echo   SimC Forge - WoW 12.1.7 一键启动脚本 (Windows 10/11)
echo ============================================================
echo.

REM ---- 1. 检测 Python 3.10+ ----
set "PY_CMD="

where py >nul 2>&1
if %errorlevel%==0 (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if !errorlevel!==0 (
        set "PY_CMD=py -3"
        goto :found_python
    )
)

where python >nul 2>&1
if %errorlevel%==0 (
    python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if !errorlevel!==0 (
        set "PY_CMD=python"
        goto :found_python
    )
)

echo [错误] 未检测到 Python 3.10 或更高版本！
echo.
echo 请前往官网下载安装 Python 3.11 / 3.12 (Windows 64-bit):
echo   https://www.python.org/downloads/windows/
echo.
echo 安装时请务必勾选底部的 "Add python.exe to PATH"！
echo 安装完成后，重新双击本脚本即可。
echo.
pause
exit /b 1

:found_python
for /f "delims=" %%V in ('%PY_CMD% --version 2^>^&1') do set "PY_VER=%%V"
echo [1/4] 已检测到 Python: %PY_VER%

REM ---- 2. 创建项目内 .venv 并安装依赖 ----
if not exist ".venv\Scripts\python.exe" (
    echo [2/4] 首次运行，正在创建虚拟环境 .venv ...
    %PY_CMD% -m venv .venv
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败，请检查当前目录写入权限或重新安装 Python。
        pause
        exit /b 1
    )
)

set "VENV_PY=.venv\Scripts\python.exe"

if /i "%~1"=="--reinstall" goto :install_deps

"%VENV_PY%" -c "import fastapi, uvicorn, pydantic, httpx" >nul 2>&1
if %errorlevel%==0 (
    echo [2/4] Python 虚拟环境与依赖已就绪。
    goto :deps_ready
)

:install_deps
echo [2/4] 正在安装 Python 依赖 (requirements.txt) ...
"%VENV_PY%" -m pip install -r requirements.txt
if %errorlevel%==0 goto :deps_ready

echo [提示] 官方 PyPI 下载失败，正在切换清华大学开源镜像重试 ...
"%VENV_PY%" -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn
if %errorlevel%==0 goto :deps_ready

echo [提示] 清华镜像失败，正在切换阿里云镜像重试 ...
"%VENV_PY%" -m pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com
if %errorlevel%==0 goto :deps_ready

echo [错误] 依赖安装失败，请检查网络连接或代理设置后重试。
pause
exit /b 1

:deps_ready
if not exist "sims" mkdir "sims"
if not exist "data\runs" mkdir "data\runs"
if not exist "logs" mkdir "logs"

REM ---- 3. 检测 simc.exe ----
set "SIMC_FOUND="

if defined SIMC_BIN (
    if exist "%SIMC_BIN%" set "SIMC_FOUND=%SIMC_BIN%"
)
if not defined SIMC_FOUND if exist "%~dp0simc\simc.exe" set "SIMC_FOUND=%~dp0simc\simc.exe"
if not defined SIMC_FOUND (
    for /d %%D in ("%~dp0simc\*") do (
        if not defined SIMC_FOUND if exist "%%~fD\simc.exe" set "SIMC_FOUND=%%~fD\simc.exe"
    )
)
if not defined SIMC_FOUND if exist "%USERPROFILE%\simc\simc.exe" set "SIMC_FOUND=%USERPROFILE%\simc\simc.exe"
if not defined SIMC_FOUND if exist "C:\simc\simc.exe" set "SIMC_FOUND=C:\simc\simc.exe"
if not defined SIMC_FOUND if exist "C:\Program Files\SimulationCraft\simc.exe" set "SIMC_FOUND=C:\Program Files\SimulationCraft\simc.exe"
if not defined SIMC_FOUND if exist "C:\Program Files (x86)\SimulationCraft\simc.exe" set "SIMC_FOUND=C:\Program Files (x86)\SimulationCraft\simc.exe"
if not defined SIMC_FOUND (
    for /f "delims=" %%W in ('where simc.exe 2^>nul') do (
        if not defined SIMC_FOUND set "SIMC_FOUND=%%W"
    )
)

if defined SIMC_FOUND (
    echo [3/4] 已检测到 SimulationCraft 引擎: !SIMC_FOUND!
) else (
    echo [3/4] [提醒] 尚未检测到 simc.exe，WebUI 仍会正常启动以便查看界面与获取引擎：
    echo       方式 A: 启动后点击网页右上角「引擎管理」按钮一键下载 WoW 12.1.7 Nightly
    echo       方式 B: 手动从 http://downloads.simulationcraft.org/nightly/ 下载 win64 构建，
    echo               解压至本目录 .\simc\ 下 ^(确保 .\simc\simc.exe 及同目录 DLL 存在^)
    echo       详细图文步骤请参阅同目录 WINDOWS_DEPLOY.md
)

echo.
echo [4/4] 正在启动 SimC Forge WebUI ...
echo       本机访问: http://127.0.0.1:%SIMC_WEBUI_PORT%
echo       局域网监听: %SIMC_WEBUI_HOST%:%SIMC_WEBUI_PORT%
echo       按 Ctrl+C 可停止服务；关闭此窗口也会停止服务。
echo ============================================================
echo.

REM 延迟 2 秒后自动打开默认浏览器
start "" /min cmd /c timeout /t 2 /nobreak ^>nul ^& start http://127.0.0.1:%SIMC_WEBUI_PORT%

"%VENV_PY%" -m uvicorn backend.main:app --host %SIMC_WEBUI_HOST% --port %SIMC_WEBUI_PORT% --log-level info
set "EXIT_CODE=%errorlevel%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [错误] 服务异常退出 ^(退出码: %EXIT_CODE%^)。
    echo       如提示端口 %SIMC_WEBUI_PORT% 被占用，可先执行 set SIMC_WEBUI_PORT=8766 再运行。
    pause
)
exit /b %EXIT_CODE%
