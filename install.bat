@echo off
setlocal
where py >nul 2>nul
if errorlevel 1 (
  echo Python 3.10+ is missing. Install it from python.org and enable Add Python to PATH.
  exit /b 1
)
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 (
  echo Python 3.10+ is required.
  exit /b 1
)
set "SERVER_URL=%~1"
set "BASE_URL=%~2"
set "REPO_BASE=https://raw.githubusercontent.com/Sudohack-777/friends-chat/main"
if "%BASE_URL%"=="" set "BASE_URL=%REPO_BASE%"
set "APP_DIR=%USERPROFILE%\.friends-chat"
if not exist "%APP_DIR%" mkdir "%APP_DIR%"

if exist "%~dp0client.py" (
  copy /Y "%~dp0client.py" "%APP_DIR%\client.py" >nul
) else (
  curl.exe -fsSL "%BASE_URL%/client.py" -o "%APP_DIR%\client.py"
  if errorlevel 1 exit /b 1
)

if not exist "%APP_DIR%\.venv\Scripts\python.exe" py -3 -m venv "%APP_DIR%\.venv"
if errorlevel 1 exit /b 1
"%APP_DIR%\.venv\Scripts\python.exe" -m pip install "websockets>=12,<16" "textual>=0.60,<2" "rich>=13,<15" "bcrypt>=4,<6"
if errorlevel 1 exit /b 1
if not "%SERVER_URL%"=="" (
  "%APP_DIR%\.venv\Scripts\python.exe" "%APP_DIR%\client.py" --server "%SERVER_URL%"
) else (
  "%APP_DIR%\.venv\Scripts\python.exe" "%APP_DIR%\client.py"
)
