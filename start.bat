@echo off
cd /d "%~dp0"
echo.
echo === Zeiterfassung wird gestartet ===
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo FEHLER: Python nicht gefunden. Bitte Python installieren.
    pause
    exit /b
)

pip install flask werkzeug jinja2 itsdangerous click blinker markupsafe reportlab --quiet 2>nul

python app.py
pause
