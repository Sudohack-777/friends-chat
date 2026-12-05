@echo off
setlocal
set "SERVER_URL=%~1"
set "BASE_URL=%~2"
set "REPO_API=https://api.github.com/repos/Sudohack-777/friends-chat/contents"
set "APP_DIR=%USERPROFILE%\.friends-chat"
if not exist "%APP_DIR%" mkdir "%APP_DIR%"

set "PYTHON_CMD="
if exist "%APP_DIR%\.venv\Scripts\python.exe" (
  "%APP_DIR%\.venv\Scripts\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
  if not errorlevel 1 set "PYTHON_CMD=EXISTING_VENV"
  if errorlevel 1 (
    echo Existing Friends Chat Python environment is too old or damaged.
    echo Repair it by removing "%APP_DIR%\.venv" and running this installer again.
    exit /b 1
  )
)
if defined PYTHON_CMD goto python_ready

where py >nul 2>nul
if not errorlevel 1 (
  py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
  if not errorlevel 1 set "PYTHON_CMD=py"
)
if defined PYTHON_CMD goto python_ready

where python >nul 2>nul
if not errorlevel 1 (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
  if not errorlevel 1 set "PYTHON_CMD=python"
)
if defined PYTHON_CMD goto python_ready

echo Python 3.10+ was not found. Installing the free Python install manager with WinGet...
where winget >nul 2>nul
if errorlevel 1 (
  echo WinGet is unavailable. Install Python from https://www.python.org/downloads/windows/ and run this installer again.
  exit /b 1
)
winget install 9NQ7512CXL7T -e --accept-package-agreements --accept-source-agreements --disable-interactivity
if errorlevel 1 (
  echo Python could not be installed automatically. Install it from https://www.python.org/downloads/windows/ and retry.
  exit /b 1
)
where pymanager >nul 2>nul
if errorlevel 1 (
  echo Python was installed. Close PowerShell, open it again, and rerun this installer.
  exit /b 1
)
pymanager install 3.14
if errorlevel 1 exit /b 1
set "PYTHON_CMD=pymanager"

:python_ready
if not exist "%APP_DIR%\.venv\Scripts\python.exe" (
  if "%PYTHON_CMD%"=="py" (
    py -3 -m venv "%APP_DIR%\.venv"
  ) else if "%PYTHON_CMD%"=="pymanager" (
    pymanager exec 3.14 -m venv "%APP_DIR%\.venv"
  ) else if "%PYTHON_CMD%"=="python" (
    python -m venv "%APP_DIR%\.venv"
  ) else (
    echo Could not choose a Python interpreter.
    exit /b 1
  )
)
if errorlevel 1 exit /b 1

if exist "%~dp0client.py" (
  copy /Y "%~dp0client.py" "%APP_DIR%\client.py" >nul
) else (
  if not "%BASE_URL%"=="" (
    curl.exe -fsSL "%BASE_URL%/client.py" -o "%APP_DIR%\client.py"
  ) else (
    curl.exe -fsSL -H "Accept: application/vnd.github.raw+json" -H "X-GitHub-Api-Version: 2022-11-28" -H "User-Agent: FriendsChat/1.0" -H "Cache-Control: no-cache" "%REPO_API%/client.py?ref=main" -o "%APP_DIR%\client.py"
  )
  if errorlevel 1 exit /b 1
)

"%APP_DIR%\.venv\Scripts\python.exe" -m pip install --no-cache-dir "websockets>=12,<16" "textual>=0.60,<2" "rich>=13,<15" "bcrypt>=4,<6" "telethon>=1.45,<2"
if errorlevel 1 exit /b 1
(
  echo @echo off
  echo "%APP_DIR%\.venv\Scripts\python.exe" "%APP_DIR%\client.py" %%*
) > "%APP_DIR%\friends-chat.cmd"
if errorlevel 1 exit /b 1
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; try { $dir = Join-Path $env:USERPROFILE '.friends-chat'; $path = [Environment]::GetEnvironmentVariable('Path','User'); $entries = @($path -split ';' | Where-Object { $_ }); if (-not ($entries | Where-Object { [Environment]::ExpandEnvironmentVariables($_).TrimEnd('\') -ieq $dir.TrimEnd('\') })) { [Environment]::SetEnvironmentVariable('Path', (($entries + $dir) -join ';'), 'User') }; exit 0 } catch { exit 1 }"
if errorlevel 1 (
  echo Could not add Friends Chat to PATH automatically.
  echo You can still start it with: "%APP_DIR%\friends-chat.cmd"
) else (
  echo Quick command created. Reopen PowerShell and type: friends-chat
)
if not "%SERVER_URL%"=="" (
  "%APP_DIR%\.venv\Scripts\python.exe" "%APP_DIR%\client.py" --server "%SERVER_URL%"
) else (
  "%APP_DIR%\.venv\Scripts\python.exe" "%APP_DIR%\client.py"
)
