@echo off
rem Prueft, warum DX Expedition nicht startet, und legt einen Startbericht auf den Desktop
setlocal
cd /d "%~dp0"
title DX Expedition - Startpruefung
if not exist "%~dp0dxm_start.py" (
  echo.
  echo  Die Datei dxm_start.py fehlt neben dieser Datei.
  echo  Bitte die ZIP-Datei erst vollstaendig entpacken und dann hier noch einmal starten.
  echo.
  pause
  exit /b 1
)
set "PY="
py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY (
  python --version >nul 2>nul && set "PY=python"
)
if not defined PY (
  for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
    if exist "%%D\python.exe" set "PY="%%D\python.exe""
  )
)
if not defined PY (
  for /d %%D in ("%ProgramFiles%\Python3*") do (
    if exist "%%D\python.exe" set "PY="%%D\python.exe""
  )
)
if not defined PY (
  echo.
  echo  Auf diesem Rechner ist kein Python zu finden. Bitte zuerst Installieren.bat starten.
  echo.
  pause
  exit /b 1
)
%PY% "%~dp0dxm_start.py"
echo.
pause
