"""Tests of the 5G-roaming lab: the Python code of lab/shared/py and of scripts/ (pytest, run by make check)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lab", "shared", "py"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
