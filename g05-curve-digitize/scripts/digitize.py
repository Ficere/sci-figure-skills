#!/usr/bin/env python3
"""digitize.py (shim) - same CLI as the package-root ../digitize.py.

Lets callers use either  python3 <skill>/digitize.py ...  or
python3 <skill>/scripts/digitize.py ...  with identical behaviour.
"""
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENTRY = ROOT / "digitize.py"
sys.argv[0] = str(ENTRY)
runpy.run_path(str(ENTRY), run_name="__main__")
