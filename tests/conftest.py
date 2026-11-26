"""Tests of the VoNR Emulator lab: the Python code of py/ and of scripts/ (pytest, run by make check)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "py"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
