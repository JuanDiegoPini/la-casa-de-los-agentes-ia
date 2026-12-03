#!/bin/sh
cd "$(dirname "$0")" || exit 1
if [ ! -f .env ]; then
  cp .env.example .env
  echo 'Abre .env y configura GEMINI_API_KEY y DEEPSEEK_API_KEY.'
  exit 1
fi
python3 app.py
