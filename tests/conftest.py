"""
pytest conftest.py — Ensures project root is on sys.path so that
acmg.*, database.*, fetchers.* imports work from the tests/ directory.
"""
import sys
import os

# Insert project root at the front of sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
