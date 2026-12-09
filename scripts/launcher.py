"""Desktop entry point: start the local server and open the app in the browser.

Used by the Windows build (ShaadiLens.exe). Also works from source:
    py -3.11 scripts/launcher.py
"""
import os
import socket
import sys
import threading
import time
import webbrowser

HOST, PORT = "127.0.0.1", 8471
URL = f"http://{HOST}:{PORT}"

if getattr(sys, "frozen", False):
    # Program Files is read-only: keep weddings in the user's own app data folder.
    os.environ.setdefault("SHAADILENS_DATA",
                          os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "ShaadiLens", "data"))
else:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def already_running() -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex((HOST, PORT)) == 0


def open_when_ready():
    for _ in range(100):
        if already_running():
            webbrowser.open(URL)
            return
        time.sleep(0.1)


def main():
    if already_running():
        # second double-click: the app is up already, just show it
        webbrowser.open(URL)
        return
    import uvicorn
    from app.main import app
    threading.Thread(target=open_when_ready, daemon=True).start()
    print(f"ShaadiLens is running at {URL}. Close this window to stop it.")
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
