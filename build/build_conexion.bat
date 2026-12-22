@echo off
REM OtterConexion.exe: revisa por que el Duenio Remoto no conecta y arregla lo que se pueda
REM desde la laptop del duenio (apps\conexion\main.py).
REM
REM Va aparte de build_all.bat a proposito: no se instala en ningun lado ni va al pendrive. Es
REM UN archivo que el duenio baja del Release de GitHub (tag conexion-v*) justo cuando no tiene
REM conexion con el local, asi que no puede depender de Tailscale, del SSH ni del Actualizador.
REM Por eso --onefile (un solo archivo para bajar) y --uac-admin (arrancar el servicio de
REM Tailscale pide administrador: sin eso revisaria pero no podria arreglar).
REM Lo compila el job exe-conexion del CI, que despues corre su --autoprueba.

setlocal
cd /d "%~dp0\.."
set "PY=python"
if exist venv\Scripts\python.exe set "PY=venv\Scripts\python.exe"

%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --uac-admin ^
    --name OtterConexion --icon apps\assets\logo_otter.ico ^
    --add-data "apps\assets;apps\assets" --paths . ^
    --hidden-import pos_core.diagnostico_conexion ^
    --hidden-import pos_core.servicio_windows ^
    --hidden-import pos_core.config ^
    --hidden-import pos_core.paths ^
    --hidden-import pos_core.arranque ^
    --hidden-import requests ^
    --exclude-module matplotlib --exclude-module numpy --exclude-module pandas ^
    --exclude-module openpyxl --exclude-module pdfplumber --exclude-module pdfminer ^
    --exclude-module fastapi --exclude-module uvicorn --exclude-module starlette ^
    --exclude-module pydantic --exclude-module PIL --exclude-module zeep ^
    apps\conexion\main.py
if errorlevel 1 exit /b 1
if not exist dist\OtterConexion.exe exit /b 1
echo OtterConexion.exe listo en dist\
endlocal
