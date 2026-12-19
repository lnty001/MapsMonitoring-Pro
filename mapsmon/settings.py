"""Tiny JSON settings store. Portable mode: if a file named 'portable.txt' sits next to the
executable, settings live beside the app (USB stick friendly); otherwise in the user profile."""
from __future__ import annotations

import json
import os
import sys


def _path() -> str:
    exe_dir = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    if os.path.exists(os.path.join(exe_dir, "portable.txt")):
        return os.path.join(exe_dir, "settings.json")
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "MapsMonitoringPro", "settings.json")


def load_settings() -> dict:
    try:
        with open(_path(), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_settings(values: dict) -> None:
    s = load_settings()
    s.update(values)
    p = _path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=2)
