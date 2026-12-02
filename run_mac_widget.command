#!/bin/zsh
cd "$(dirname "$0")"

export PYTHONIOENCODING=utf-8
export LANG=en_US.UTF-8
export LC_ALL=en_US.UTF-8


if [ ! -d "venv" ]; then
  python3 -m venv venv
fi

source venv/bin/activate
python - <<'PY' || python -m pip install -r requirements.txt
import google.genai
import pyaudio
PY
python app.py
