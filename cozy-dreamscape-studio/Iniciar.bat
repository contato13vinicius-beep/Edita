@echo off
cd /d "%~dp0"
where python >nul 2>nul || (echo Python 3 nao encontrado. Instale em python.org e marque "Add to PATH". & pause & exit /b 1)
where ffmpeg >nul 2>nul || (echo FFmpeg nao encontrado. Instale (ex.: winget install ffmpeg) e reabra. & pause & exit /b 1)
python -c "import numpy" 2>nul || (echo Falta o pacote numpy. Rode: python -m pip install numpy & pause & exit /b 1)
python cli.py ui
pause
