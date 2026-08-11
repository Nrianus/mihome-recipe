#!/usr/bin/env python3
"""Create the single Python environment used by every bundled workflow."""

from __future__ import annotations

import argparse
import subprocess
import sys
import venv
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parent.parent
VENV_DIR = SKILL_DIR / ".venv"
REQUIREMENTS = Path(__file__).resolve().parent / "requirements.txt"


def venv_python() -> Path:
    if sys.platform == "win32":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--recreate", action="store_true")
    args = parser.parse_args()

    if args.recreate and VENV_DIR.exists():
        raise SystemExit(
            f"Refusing to remove existing environment automatically: {VENV_DIR}. "
            "Delete it explicitly before recreating."
        )

    python = venv_python()
    if not python.exists():
        venv.EnvBuilder(with_pip=True).create(VENV_DIR)

    subprocess.run(
        [str(python), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(REQUIREMENTS)],
        check=True,
    )
    print(python)


if __name__ == "__main__":
    main()
