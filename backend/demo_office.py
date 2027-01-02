"""One double-click demo: starts the server with its own demo database and opens /launch already unlocked.

Nothing here touches the real brokers' data. The demo key changes every time; shops opened earlier are kept.
"""
import os
import secrets
import socket
import threading
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent


def free_port() -> int:
    for port in range(8000, 8020):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)):
                return port
    raise SystemExit("Ports 8000 to 8019 are all busy. Close another server and try again.")


if __name__ == "__main__":
    os.chdir(HERE)
    (HERE / "data").mkdir(exist_ok=True)
    key, port = secrets.token_urlsafe(24), free_port()
    os.environ.update(ADMIN_API_KEY=key, DB_PATH=str(HERE / "data" / "demo_office.db"), CHECKPOINT_DB=str(HERE / "data" / "demo_checkpoints.db"),
                      ROUTINES_ENABLED="0", CAMPAIGNS_ENABLED="0")
    import uvicorn
    print(f"\n  Opening http://localhost:{port}/launch in your browser.\n  Keep this window open during the demo. Close it to stop.\n")
    threading.Timer(4, webbrowser.open, [f"http://localhost:{port}/launch#k={key}"]).start()
    uvicorn.run("app_whatsapp.server:app", host="0.0.0.0", port=port, log_level="warning")
