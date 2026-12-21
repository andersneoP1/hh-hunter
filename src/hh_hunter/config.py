import os
from pathlib import Path

MODEL = "qwen3.5:9b-q4_K_M"
OLLAMA = "http://127.0.0.1:11434"


def local_root() -> Path:
    return Path(os.getenv("LOCALAPPDATA", Path.home() / ".local" / "share")) / "HHHunter"


def prepare(root: Path) -> Path:
    for folder in ("data", "logs", "exports", "backups"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    return root
