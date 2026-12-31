@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0\.."

set "NEED_PAUSE=0"
set "RAW_CMD=%cmdcmdline:"=%"
echo %RAW_CMD% | find /i "/c" >nul
if not errorlevel 1 set "NEED_PAUSE=1"
if "%NO_PAUSE%"=="1" set "NEED_PAUSE=0"

set "PY_CMD="
if exist "backend\.venv\Scripts\python.exe" (
  "backend\.venv\Scripts\python.exe" --version >nul 2>&1
  if not errorlevel 1 set PY_CMD="backend\.venv\Scripts\python.exe"
)

if not defined PY_CMD (
  py -3 --version >nul 2>&1
  if not errorlevel 1 set "PY_CMD=py -3"
)

if not defined PY_CMD (
  python --version >nul 2>&1
  if not errorlevel 1 set "PY_CMD=python"
)

if not defined PY_CMD (
  echo [ERROR] 未检测到可用的 Python 3 环境，请先安装 Python 3.9+ 或初始化 backend\.venv。
  set "EXIT_CODE=1"
  goto :finish
)

set "PACK_ARGS=%*"
if "%~1"=="" (
  set "PACK_ARGS=--rebuild"
  echo [INFO] 默认启用 --rebuild，正在重新编译前端与 JS SDK 并打包群晖部署包...
) else (
  echo [INFO] 正在使用参数 [%PACK_ARGS%] 打包群晖部署包...
)

call %PY_CMD% scripts\pack-synology.py %PACK_ARGS%
if errorlevel 1 (
  echo.
  echo [ERROR] 打包失败，请检查上方错误信息。
  set "EXIT_CODE=1"
  goto :finish
)

echo.
echo [DONE] 群晖部署压缩包已生成至 dist\ 目录。
set "EXIT_CODE=0"

:finish
if "%NEED_PAUSE%"=="1" (
  echo.
  pause
)
endlocal & exit /b %EXIT_CODE%
