"""
The demo page for Streamlit Community Cloud, which runs this file from the repository root.
On a laptop, use: uv run tdd demo
"""

import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))  # works whether or not the cloud installs the package
runpy.run_path(str(ROOT / "src" / "trade_defence_desk" / "demo_app.py"), run_name="__main__")
