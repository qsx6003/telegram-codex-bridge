#!/usr/bin/env python3
"""Thin entrypoint for Telegram Codex Remote Console."""

import sys

from remote_console.app import main


if __name__ == "__main__":
    sys.exit(main())
