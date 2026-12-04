
from pathlib import Path
import subprocess
import time
import urllib.request
import webview


ROOT = Path(__file__).parent
URL = "http://127.0.0.1:5173"

server = None


def wait_server(timeout=30):
    start = time.time()

    while time.time() - start < timeout:
        try:
            urllib.request.urlopen(URL, timeout=1)
            return True
        except Exception:
            time.sleep(0.3)

    return False


def main():
    global server

    server = subprocess.Popen(
        [
            "npm",
            "run",
            "dev",
            "--",
            "--host", "127.0.0.1",
            "--port", "5173",
            "--strictPort",
        ],
        cwd=ROOT,
        shell=True,
    )

    try:
        if not wait_server():
            raise RuntimeError("Vite server başlatılamadı.")

        webview.create_window(
            "CAD4 - SceneCanvas",
            URL,
            width=1280,
            height=800,
            min_size=(800, 600),
        )

        webview.start()

    finally:
        if server and server.poll() is None:
            server.terminate()
            server.wait(timeout=5)


if __name__ == "__main__":
    main()
