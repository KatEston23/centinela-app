"""Rutas del repositorio."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config"
STRATEGIES = ROOT / "strategies"
IDEAS = ROOT / "ideas"
LAB = ROOT / "lab"
OUT = ROOT / "out"  # local, nunca se versiona
CACHE = OUT / "cache"
