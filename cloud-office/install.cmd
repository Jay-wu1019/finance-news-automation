@echo off
setlocal
if not exist "%~dp0deploy.py" (
  echo Please unzip the whole folder first, then run install.cmd again.
  if not defined OFFICE_NO_PAUSE pause
  exit /b 1
)
set "PY="
call :find
if defined PY goto run
echo Installing Python...
winget install -e --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements
call :find
if defined PY goto run
echo Python was not found. Install it from https://www.python.org/downloads/ and run this file again.
if not defined OFFICE_NO_PAUSE pause
exit /b 1

:run
"%PY%" -X utf8 "%~dp0deploy.py" %*
set "CODE=%ERRORLEVEL%"
if not defined OFFICE_NO_PAUSE pause
exit /b %CODE%

:find
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*" "%ProgramFiles%\Python3*") do call :try "%%D\python.exe"
if defined PY exit /b
for /f "delims=" %%P in ('where python.exe 2^>nul') do call :try "%%P"
exit /b

:try
if defined PY exit /b
if not exist "%~1" exit /b
"%~1" -c "import sys, sqlite3; sys.exit(sys.version_info < (3, 9))" >nul 2>nul && set "PY=%~1"
exit /b
