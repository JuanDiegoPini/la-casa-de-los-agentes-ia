"""Cargar .env local sin instalar python-dotenv."""
from pathlib import Path
import os

ROOT=Path(__file__).resolve().parents[1]
def load_env():
    path=ROOT/".env"
    if not path.exists():return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line=line.strip()
        if not line or line.startswith("#") or "=" not in line:continue
        key,value=line.split("=",1)
        key=key.strip();value=value.strip().strip("\"").strip("'")
        if key and key not in os.environ:os.environ[key]=value
