@echo off
rem DX Expedition ohne Konsolenfenster starten
cd /d "%~dp0"
if not exist "DX Expedition.pyw" (
  echo Die Programmdateien fehlen. Bitte die ZIP-Datei erst vollstaendig entpacken und dann dort starten.
  pause
  exit /b 1
)
pyw -3 --version >nul 2>nul && (start "" pyw -3 "DX Expedition.pyw" & exit /b)
pythonw --version >nul 2>nul && (start "" pythonw "DX Expedition.pyw" & exit /b)
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
  if exist "%%D\pythonw.exe" (start "" "%%D\pythonw.exe" "DX Expedition.pyw" & exit /b)
)
python --version >nul 2>nul && (start "" python "DX Expedition.pyw" & exit /b)
echo Python wurde nicht gefunden. Bitte zuerst Installieren.bat starten.
pause
