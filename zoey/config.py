"""Settings, and small JSON files for everything Zoey remembers."""

import json
import os
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"  # Personal, so it is kept out of Git.

BRAIN_MODEL = "qwen3:4b"
SPEECH_MODEL = "small.en"
KEEP_LOADED = "30m"  # How long Ollama keeps the model in memory between requests.
PORT = 8765


class Store:
    """A small JSON file that is safe to use from several threads."""

    def __init__(self, name, default):
        self.name = name
        self.default = default
        self.lock = threading.RLock()

    @property
    def path(self):
        return DATA / f"{self.name}.json"

    def load(self):
        with self.lock:
            try:
                return json.loads(self.path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return self.default()
            except json.JSONDecodeError:
                # Keep the damaged file so nothing is lost, and start fresh.
                self.path.replace(self.path.with_suffix(".damaged.json"))
                return self.default()

    def save(self, value):
        with self.lock:
            DATA.mkdir(exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(
                json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            os.replace(temporary, self.path)

    def update(self, change):
        """Load, let `change` edit the value in place, save, and return its result."""
        with self.lock:
            value = self.load()
            result = change(value)
            self.save(value)
            return result
