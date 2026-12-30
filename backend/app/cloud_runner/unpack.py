"""Trusted unpacker for sanitized JSON-only text source."""
import json
import re
from pathlib import Path

root = Path("/tmp/devrely/source")
files = json.loads(Path("/tmp/devrely/source.json").read_text())
assert isinstance(files, dict) and 0 < len(files) <= 50
for name, code in files.items():
    parts = name.split("/")
    assert all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}", x) and x not in ("node_modules", "__pycache__", "venv") for x in parts)
    assert isinstance(code, str)
    target = root.joinpath(*parts)
    target.parent.mkdir(exist_ok=True, parents=True)
    target.write_text(code, encoding="utf-8")
