"""Compatibility entry point for the original northern foundation build."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from on_mentalhealth.northern import legacy_main

if __name__ == "__main__":
    legacy_main(ROOT)
