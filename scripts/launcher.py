"""Desktop entry point: start the local server and show the app in its own window.

Used by the Windows build (ShaadiLens.exe). Also works from source:
    py -3.11 scripts/launcher.py
"""
import os
import socket
import sys
import threading
import time

HOST, PORT = "127.0.0.1", 8471
URL = f"http://{HOST}:{PORT}"

if getattr(sys, "frozen", False):
    # Program Files is read-only: keep weddings in the user's own app data folder.
    os.environ.setdefault("SHAADILENS_DATA",
                          os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "ShaadiLens", "data"))
else:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if sys.stdout is None or sys.stderr is None:
    # A windowed exe has no console; uvicorn's logging needs somewhere to write.
    _log_dir = os.environ.get("SHAADILENS_DATA") or os.path.expanduser("~")
    os.makedirs(_log_dir, exist_ok=True)
    sys.stdout = sys.stderr = open(os.path.join(_log_dir, "shaadilens.log"), "a", encoding="utf-8", buffering=1)


def already_running() -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex((HOST, PORT)) == 0


def wait_until_up(seconds: float = 20) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if already_running():
            return True
        time.sleep(0.1)
    return False


def bring_back_open_window() -> bool:
    """Ask the ShaadiLens that is already running to show its window. True if it answered."""
    import urllib.request
    try:
        urllib.request.urlopen(urllib.request.Request(URL + "/__show", method="POST"), timeout=3)
        return True
    except Exception:
        return False


def show_window(app):
    import webview
    webview.settings["ALLOW_DOWNLOADS"] = True  # album PDF, ZIPs and backups save through a Save dialog
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True  # GitHub links open in the normal browser
    window = webview.create_window("ShaadiLens", URL, width=1360, height=880, min_size=(960, 640))

    def bring_to_front():
        window.restore()
        window.show()
        window.on_top = True  # Windows only lets a window jump to the front this way
        window.on_top = False

    # Only reachable from this PC: the server listens on 127.0.0.1.
    app.add_api_route("/__show", lambda: bring_to_front() or {"ok": True}, methods=["POST"], include_in_schema=False)
    webview.start(private_mode=False)  # keep the app's settings (theme, etc.) between runs


def main():
    if already_running():
        # Second double-click: show the window that is already open, and stop here.
        if bring_back_open_window():
            return
        raise SystemExit("Something else is using port 8471. Close it, then open ShaadiLens again.")
    import uvicorn
    from app.main import app
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT, log_level="warning"))
    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()
    if not wait_until_up():
        raise SystemExit("ShaadiLens could not start its local server on port 8471.")
    show_window(app)
    server.should_exit = True
    server_thread.join(timeout=10)
    # Leftover background threads kept the process alive after the window closed; the server
    # has stopped and SQLite commits are atomic, so a hard exit loses nothing.
    os._exit(0)


if __name__ == "__main__":
    main()
