@echo off
rem Einmalig: Python (falls noetig), Qt-Bibliothek (PyQt5), numpy und onnxruntime (DeepCW) fuer DX Expedition installieren
setlocal EnableDelayedExpansion
cd /d "%~dp0"
title DX Expedition - Installation
if not exist "%~dp0dxmonitor.py" (
  echo.
  echo  Hier fehlen die Programmdateien. Bitte die ZIP-Datei erst vollstaendig in einen Ordner
  echo  entpacken und Installieren.bat dann in diesem Ordner starten.
  echo.
  pause
  exit /b 1
)
echo.
echo  DX Expedition - Installation
echo  ============================
echo.

rem ---- 1. Ein echtes Python suchen -------------------------------------------
rem  Achtung: Windows hat oft einen Platzhalter "python", der nur den Microsoft Store
rem  oeffnet ("Python wurde nicht gefunden ..."). Der zaehlt nicht.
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
if defined PY goto :python_da

rem ---- 2. Kein Python: automatisch von python.org holen und mit installieren ---
echo  Auf diesem Rechner ist noch kein Python installiert - es wird jetzt mit installiert.
echo  Python 3.12 von python.org, nur fuer diesen Benutzer, ohne Administratorrechte (ca. 27 MB).
echo.
set "PYEXE=%TEMP%\python-3.12.10-amd64.exe"
echo.
echo  Lade Python herunter ...
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest -UseBasicParsing 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile '%PYEXE%'"
if not exist "%PYEXE%" (
  echo.
  echo  Der Download hat nicht geklappt ^(Internet?^). Bitte Python selbst installieren:
  echo  https://www.python.org/downloads/  - Haken "Add python.exe to PATH" setzen.
  echo.
  pause
  exit /b 1
)
echo  Installiere Python ^(dauert ein bis zwei Minuten^) ...
"%PYEXE%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_pip=1 Include_test=0
del "%PYEXE%" >nul 2>nul
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
  set "PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe""
) else (
  echo.
  echo  Python liess sich nicht installieren. Bitte selbst installieren:
  echo  https://www.python.org/downloads/  - Haken "Add python.exe to PATH" setzen.
  echo.
  pause
  exit /b 1
)
echo  Python ist installiert.
echo.

:python_da
rem ---- 3. PyQt5 und numpy ------------------------------------------------------
echo  Python gefunden:
%PY% --version
echo.
echo  Installiere PyQt5 und numpy ...
echo.
%PY% -m pip install --user --upgrade --disable-pip-version-check PyQt5 numpy
if errorlevel 1 (
  echo.
  echo  Die Installation hat nicht geklappt. Die Startpruefung sucht jetzt die Ursache.
  %PY% "%~dp0dxm_start.py"
  echo.
  pause
  exit /b 1
)

rem ---- 3b. Zweiter CW-Decoder DeepCW: onnxruntime und die Visual C++ Laufzeit -----
echo.
echo  Installiere pyserial fuer die CW-Konsole (CW in DX Expedition) ...
%PY% -m pip install --user --upgrade --disable-pip-version-check pyserial
if errorlevel 1 (
  echo  pyserial liess sich nicht installieren - die CW-Konsole erreicht das Funkgeraet dann nur ueber FLRig oder rigctld.
)
echo.
echo  Installiere onnxruntime fuer den zweiten CW-Decoder DeepCW ...
%PY% -m pip install --user --upgrade --disable-pip-version-check onnxruntime
if errorlevel 1 (
  echo  onnxruntime liess sich nicht installieren - DX Expedition laeuft trotzdem, CW nur mit dem eigenen Decoder.
)
rem  onnxruntime braucht die Visual C++ Laufzeit ab 14.40
set "VCMINOR=0"
for /f %%V in ('powershell -NoProfile -Command "$f=Get-Item $env:SystemRoot\System32\msvcp140.dll -ErrorAction SilentlyContinue; if ($f) { $f.VersionInfo.FileVersionRaw.Minor } else { 0 }"') do set "VCMINOR=%%V"
echo  Visual C++ Laufzeit in Windows: 14.%VCMINOR%
if %VCMINOR% GEQ 40 goto :vc_da
echo  Fuer DeepCW wird eine neuere Visual C++ Laufzeit gebraucht (ab 14.40).
choice /C JN /M " Jetzt von Microsoft laden und installieren (Windows fragt nach dem Administratorrecht)"
if errorlevel 2 goto :vc_da
set "VCEXE=%TEMP%\vc_redist.x64.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest -UseBasicParsing 'https://aka.ms/vs/17/release/vc_redist.x64.exe' -OutFile '%VCEXE%'"
if exist "%VCEXE%" (
  "%VCEXE%" /install /passive /norestart
  del "%VCEXE%" >nul 2>nul
) else (
  echo  Download hat nicht geklappt - DX Expedition laeuft trotzdem, CW nur mit dem eigenen Decoder.
)
:vc_da

rem ---- 4. Sprachausgabe: Piper mit der Stimme Thorsten -------------------------
rem  Gibt es schon (eigener Ordner piper oder der vom Amateurfunk-Trainer): nichts tun.
if exist "%~dp0piper\piper.exe" goto :piper_da
if exist "%USERPROFILE%\Desktop\Amateurfunk-Trainer\piper\piper.exe" goto :piper_da
if exist "%USERPROFILE%\OneDrive\Desktop\Amateurfunk-Trainer\piper\piper.exe" goto :piper_da
echo.
echo  Lade die Sprachausgabe Piper mit der Stimme Thorsten (ca. 85 MB) ...
set "PZIP=%TEMP%\piper_windows_amd64.zip"
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol='Tls12'; $ProgressPreference='SilentlyContinue'; Invoke-WebRequest -UseBasicParsing 'https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip' -OutFile '%PZIP%'; Expand-Archive -Force '%PZIP%' '%~dp0.'; $v='https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx'; Invoke-WebRequest -UseBasicParsing $v -OutFile '%~dp0piper\de_DE-thorsten-medium.onnx'; Invoke-WebRequest -UseBasicParsing ($v + '.json') -OutFile '%~dp0piper\de_DE-thorsten-medium.onnx.json'"
del "%PZIP%" >nul 2>nul
if exist "%~dp0piper\de_DE-thorsten-medium.onnx.json" (
  echo  Piper-Stimme Thorsten ist installiert.
) else (
  echo  Die Piper-Stimme konnte nicht geladen werden - das Programm spricht dann mit der Windows-Stimme.
)
:piper_da

rem ---- 5. Verknuepfung mit eigenem Symbol auf dem Desktop -----------------------
if exist "%~dp0dxmonitor.ico" (
  powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'DX Expedition.lnk')); $s.TargetPath='%~dp0DX Expedition starten.bat'; $s.WorkingDirectory='%~dp0.'; $s.IconLocation='%~dp0dxmonitor.ico,0'; $s.WindowStyle=7; $s.Description='DX Expedition by DN9REH'; $s.Save()" && echo  Verknuepfung "DX Expedition" mit Symbol liegt auf dem Desktop.
)


rem ---- 6. Pruefen, ob das Programm wirklich startet ------------------------------
%PY% "%~dp0dxm_start.py" installation
if errorlevel 1 (
  echo.
  echo  Die Installation ist durch, aber DX Expedition startet noch nicht. Oben steht die Ursache.
  echo.
  pause
  exit /b 1
)
echo.
echo  Fertig. Ab jetzt "DX Expedition" auf dem Desktop doppelklicken.
echo.
pause
