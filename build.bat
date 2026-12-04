@echo off
setlocal enabledelayedexpansion

echo Limpiando builds anteriores...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo Instalando dependencias...
pip install -r requirements.txt
pip install pyinstaller

for /f "delims=" %%v in ('python -c "from src.version import APP_VERSION; print(APP_VERSION)"') do set APP_VERSION=%%v
echo Version detectada: %APP_VERSION%

echo Construyendo aplicacion con PyInstaller (--onedir)...
python -m PyInstaller --noconsole --onedir --name "arbitraje" --add-data "logos;logos" --add-data "app_icon.ico;." --collect-all customtkinter --icon="app_icon.ico" arbitraje.py
if errorlevel 1 (
    echo Error al compilar con PyInstaller.
    pause
    exit /b 1
)

set ISCC=""
if exist "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" set ISCC="C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if exist "C:\Program Files\Inno Setup 6\ISCC.exe" set ISCC="C:\Program Files\Inno Setup 6\ISCC.exe"

if %ISCC%=="" (
    echo.
    echo [AVISO] Inno Setup 6 no encontrado en este equipo.
    echo Se genero la carpeta dist\arbitraje\, pero no el instalador .exe.
    echo Instala Inno Setup 6 o publica un tag v%APP_VERSION% en GitHub para generar el instalador en CI.
    pause
    exit /b 0
)

echo Construyendo instalador con Inno Setup...
%ISCC% /DMyAppVersion=%APP_VERSION% installer\arbitraje.iss
if errorlevel 1 (
    echo Error al generar el instalador con Inno Setup.
    pause
    exit /b 1
)

echo Generando checksum SHA-256...
powershell -NoProfile -Command ^
  "$f = Get-Item 'dist\installer\MonitorDeArbitraje-Setup-%APP_VERSION%.exe'; " ^
  "$h = (Get-FileHash $f.FullName -Algorithm SHA256).Hash.ToLower(); " ^
  "Set-Content -Path 'dist\installer\SHA256SUMS.txt' -Value ($h + '  ' + $f.Name) -Encoding Ascii"

echo.
echo Compilacion terminada. Instalador y SHA256SUMS.txt disponibles en dist\installer\
pause
