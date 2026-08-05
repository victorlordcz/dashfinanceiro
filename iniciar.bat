@echo off
REM Duplo-clique neste arquivo para abrir o app no navegador.
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Ambiente virtual nao encontrado. Rode primeiro o instalar.bat.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -m streamlit run app.py
pause
