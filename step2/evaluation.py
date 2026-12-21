"""Use the project ROI by default. PIV_ROI=old reproduces the original benchmark."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "code"))
from piv_results import EVALUATION_ROI

ROI = {"old": (1800, 1300, 3304, 3900), "new": EVALUATION_ROI}[os.getenv("PIV_ROI", "new")]
