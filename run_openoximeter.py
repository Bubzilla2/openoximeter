"""Entry point used by PyInstaller and `python run_openoximeter.py`."""
import sys

from openoximeter.app import main

if __name__ == "__main__":
    sys.exit(main())
