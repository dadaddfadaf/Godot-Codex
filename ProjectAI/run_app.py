import sys
import threading
import tkinter as tk
from pathlib import Path
import webview
from tkinter import filedialog

# Ensure the local project folder exists
PROJECT_ROOT = Path(__file__).parent

# Import the FastAPI app from main.py
sys.path.append(str(PROJECT_ROOT))
from main import app

class ApiBridge:
    def select_folder(self) -> str:
        """Open a native folder picker and return the selected directory."""
        root = tk.Tk()
        root.withdraw()
        folder = filedialog.askdirectory(initialdir=PROJECT_ROOT)
        root.destroy()
        return folder or ""


def start_fastapi():
    """Run the FastAPI server in a background thread."""
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="error")

if __name__ == "__main__":
    # Start FastAPI in a daemon thread so it stops when the main process exits
    api_thread = threading.Thread(target=start_fastapi, daemon=True)
    api_thread.start()

    # Create a PyWebView window that points at the FastAPI UI
    webview.create_window(
        "Godot Codex",
        url="http://127.0.0.1:8000",
        js_api=ApiBridge(),
        width=1200,
        height=800,
        resizable=True,
        fullscreen=False,
        min_size=(800, 600),
    )
    webview.start()
