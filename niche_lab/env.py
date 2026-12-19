"""Minimal .env loader (no dependencies).

Reads KEY=VALUE lines from a local, git-ignored .env file into os.environ.
Variables already set in the environment always win, so CI secrets and
shell exports are never overridden.
"""

import os
from pathlib import Path


def load_env(path=".env"):
    path = Path(path)
    if not path.is_file():
        return []
    loaded = []
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not key.replace("_", "").isalnum() or key[0].isdigit():
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if value and key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded
