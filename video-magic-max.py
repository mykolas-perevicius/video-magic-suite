#!/usr/bin/env python3
"""Compatibility entry point for the max profile."""
import runpy
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.argv.insert(1, "--max")
    runpy.run_path(str(Path(__file__).with_name("video-magic.py")), run_name="__main__")
