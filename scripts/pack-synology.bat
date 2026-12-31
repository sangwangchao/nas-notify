@echo off
setlocal
cd /d "%~dp0\.."

set "PY_BIN=python"
if exist "backend\.venv\Scripts\python.exe" (
  set "PY_BIN=backend\.venv\Scripts\python.exe"
)

"%PY_BIN%" scripts\pack-synology.py %*
if errorlevel 1 (
  echo [ERROR] 打包失败，请检查上方错误信息。
  exit /b 1
)
echo [DONE] 群晖部署压缩包已生成至 dist\ 目录。
endlocal
