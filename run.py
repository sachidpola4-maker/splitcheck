"""Start SplitCheck:  python run.py

Listens on your whole wifi network (not just this computer) so phones can
reach it when they scan a QR code. Open the "On your phone" address below on
the laptop too; QR codes point at whatever address the page was opened with.
"""

import socket

import uvicorn

from app.main import create_app


def lan_address() -> str:
    """This computer's address on the local network, e.g. 192.168.1.23."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))   # no data is sent; this just picks a route
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


if __name__ == "__main__":
    print(f"\n  On this computer:  http://127.0.0.1:8000")
    print(f"  On your phone:     http://{lan_address()}:8000   (same wifi)\n")
    uvicorn.run(create_app(), host="0.0.0.0", port=8000, log_level="warning")
