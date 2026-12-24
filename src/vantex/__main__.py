"""Allow running the VANTEX CLI with ``python -m vantex``."""

from vantex.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
