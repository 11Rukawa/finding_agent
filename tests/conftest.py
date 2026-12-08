"""Pytest configuration for offline and end-to-end tests."""

from __future__ import annotations

import os
import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

# Allow importing finding_agent.agent in offline test environments without a .env file.
os.environ.setdefault("OPENAI_API_KEY", "test-placeholder-key")
