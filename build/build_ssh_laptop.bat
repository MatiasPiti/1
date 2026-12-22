@echo off
REM OtterSSH.exe: deja el SSH de soporte andando en la laptop del duenio y lo prueba
REM (apps\ssh_laptop\main.py, que corre scripts\ssh_soporte.ps1).
REM
REM Va aparte de build_all.bat: no se instala, se corre una vez desde un pendrive, con la llave
REM publica de Matias (otter_soporte.pub) al lado. --onefile para que en el pendrive sea un solo
REM archivo, y --uac-admin porque todo lo que hace pide administrador.
REM Lleva adentro ssh_soporte.ps1 y otter_remoto.ps1 (instala la llave: el mismo codigo que ya
REM anduvo en el local). Lo compila el job exe-ssh-laptop del CI, que despues lo corre de verdad.

setlocal
cd /d "%~dp0\.."
set "PY=python"
if exist venv\Scripts\python.exe set "PY=venv\Scripts\python.exe"

%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --uac-admin ^
    --name OtterSSH --icon apps\assets\logo_otter.ico ^
    --add-data "apps\assets;apps\assets" ^
    --add-data "scripts\ssh_soporte.ps1;scripts" ^
    --add-data "scripts\otter_remoto.ps1;scripts" ^
    --paths . ^
    --hidden-import pos_core.diagnostico_conexion ^
    --hidden-import pos_core.arranque ^
    --hidden-import pos_core.paths ^
    --exclude-module matplotlib --exclude-module numpy --exclude-module pandas ^
    --exclude-module openpyxl --exclude-module pdfplumber --exclude-module pdfminer ^
    --exclude-module fastapi --exclude-module uvicorn --exclude-module starlette ^
    --exclude-module pydantic --exclude-module PIL --exclude-module zeep ^
    apps\ssh_laptop\main.py
if errorlevel 1 exit /b 1
if not exist dist\OtterSSH.exe exit /b 1
echo OtterSSH.exe listo en dist\
endlocal
