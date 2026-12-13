"""Backward-compatible entry point for the modular Azure reports package."""

from azure_reports.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
