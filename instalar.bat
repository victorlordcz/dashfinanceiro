@echo off
REM Roda uma unica vez para preparar o ambiente (cria a venv e instala tudo).
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo Python nao encontrado no PATH. Instale o Python 3.10+ antes de continuar.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Criando ambiente virtual...
    python -m venv .venv
)

echo Instalando dependencias...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt

echo.
echo Pronto! Agora use o iniciar.bat sempre que quiser abrir o app.
pause
