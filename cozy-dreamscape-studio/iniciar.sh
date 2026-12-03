#!/usr/bin/env bash
# Cozy Dreamscape Studio — inicia a interface local (duplo clique ou ./iniciar.sh)
cd "$(dirname "$0")" || exit 1
command -v python3 >/dev/null || { echo "Python 3 não encontrado. Instale em python.org."; exit 1; }
command -v ffmpeg  >/dev/null || { echo "FFmpeg não encontrado. Instale (ex.: brew install ffmpeg / sudo apt install ffmpeg)."; exit 1; }
python3 -c "import numpy" 2>/dev/null || { echo "Falta o pacote numpy. Rode:  python3 -m pip install numpy   (nada é instalado sem você pedir)"; exit 1; }
exec python3 cli.py ui "$@"
