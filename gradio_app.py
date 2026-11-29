"""Run: python gradio_app.py — then open http://127.0.0.1:7860."""
import os
from pathlib import Path
from dotenv import load_dotenv
from allied_ui.storage import Store
from allied_ui.server import create_app, mount_classic

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
API_URL = os.getenv("AT_API_URL", "http://127.0.0.1:8000/at_data/answer")
DEMO = os.getenv("ALLIED_UI_DEMO") == "1"

if DEMO:
    # Explicit visual preview only. Production never falls back to SQLite.
    store = Store(sqlite_path=str(ROOT / ".allied-preview.sqlite3"))
else:
    store = Store(dsn=os.getenv("AT_DB_DSN"))

app = create_app(store, API_URL, demo=DEMO)
if not DEMO:
    app = mount_classic(app, API_URL)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.getenv("UI_HOST", "127.0.0.1"),
        port=7860,
    )
