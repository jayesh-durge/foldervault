"""Windowless launcher for Windows File Explorer context menu."""
import os
import sys

base = os.path.dirname(os.path.abspath(__file__))
if base not in sys.path:
    sys.path.insert(0, base)

from foldervault.app import main

if __name__ == '__main__':
    main()
