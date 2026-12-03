# app/settings/app_paths.py
from pathlib import Path


def assets_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "assets"


def toolbar_layout_file() -> Path:
    return assets_dir() / "toolbar.json"


def shortcuts_file() -> Path:
    return assets_dir() / "shortcuts.json"