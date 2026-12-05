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
set "REPO_API=https://api.github.com/repos/Sudohack-777/friends-chat/contents"
set "APP_DIR=%USERPROFILE%\.friends-chat"
if not exist "%APP_DIR%" mkdir "%APP_DIR%"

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

if not exist "%APP_DIR%\.venv\Scripts\python.exe" py -3 -m venv "%APP_DIR%\.venv"
if errorlevel 1 exit /b 1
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
