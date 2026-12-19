"""Paths shared by source builds, tests and maintenance commands."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
PLUGINS = ROOT / "plugins"
CONFIG = ROOT / "config"
