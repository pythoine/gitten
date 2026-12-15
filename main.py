#!/usr/bin/env python3
"""gitten launcher."""
from __future__ import annotations
import sys

if "--version" in sys.argv[1:]:
    from gitten import APP_NAME, APP_VERSION
    print(f"{APP_NAME} {APP_VERSION}")
    raise SystemExit(0)

from gitten.app import main

if __name__ == "__main__":
    raise SystemExit(main())
