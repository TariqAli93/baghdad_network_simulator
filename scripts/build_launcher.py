"""Build only the GUI bootstrap (Windows x64); the simulator remains separate."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    if os.name != "nt" or sys.maxsize <= 2**32:
        print("Build this Windows x64 launcher on Windows x64.", file=sys.stderr)
        return 1
    output = ROOT / "dist" / "native-launcher"
    (output / "_build").mkdir(parents=True, exist_ok=True)
    # OneDir includes Tcl/Tk and CustomTkinter theme/font assets without requiring
    # the user to have Python installed. Do not freeze scientific dependencies.
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--windowed",
               "--noupx", "--name", "Baghdad Network Simulator", "--collect-data", "customtkinter",
               "--distpath", str(output), "--workpath", str(output / "_build"),
               "--specpath", str(output / "_build"), str(ROOT / "scripts" / "launcher_gui.py")]
    code = subprocess.call(command, cwd=ROOT)
    if code == 0:
        print(f"Copy the complete folder {output / 'Baghdad Network Simulator'} into the project root.")
        print("Keep its _internal directory alongside the EXE.")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
