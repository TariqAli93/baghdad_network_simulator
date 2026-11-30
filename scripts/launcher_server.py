"""Child process for the graphical launcher.

Keep the existing Studio lifecycle and signal handlers. The private stdin channel
allows the owning GUI to request graceful shutdown without killing worker processes.
EOF (GUI closed) deliberately leaves the server running.
"""
from __future__ import annotations

import signal
import sys
import threading

from bns_studio.__main__ import main


def control():
    for line in sys.stdin:
        if line.strip() == "STOP":
            signal.raise_signal(signal.SIGINT)
            return


if __name__ == "__main__":
    threading.Thread(target=control, daemon=True).start()
    raise SystemExit(main(sys.argv[1:]))
