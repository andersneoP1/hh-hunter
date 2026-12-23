"""Pinned API Anything runtime for website reads and interactive login."""

import os
import shutil
import subprocess
from pathlib import Path

from .transport import Access

VERSION = "0.8.0"


def command(home):
    node = shutil.which("node")
    npx = shutil.which("npx")
    if not node or not npx:
        raise Access("API Anything · Установите Node.js 22.13+ и перезапустите HH Hunter")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    runtime = home / "runtime"
    entry = runtime / "node_modules" / "api-anything" / "dist" / "cli.js"
    cli = Path(npx).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
    npm = [node, str(cli)] if cli.is_file() else [shutil.which("npm") or "npm"]
    try:
        version = subprocess.run(
            [node, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
            creationflags=flags,
        ).stdout
        parts = tuple(map(int, version.strip().lstrip("v").split(".")))
        if parts < (22, 13, 0):
            raise Access("API Anything · Требуется Node.js 22.13 или новее")
        if not entry.is_file():
            runtime.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                npm
                + [
                    "install",
                    "--prefix",
                    str(runtime),
                    "--no-audit",
                    "--no-fund",
                    "--ignore-scripts",
                    f"api-anything@{VERSION}",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=60,
                check=True,
                creationflags=flags,
            )
    except (OSError, ValueError, subprocess.SubprocessError):
        raise Access(
            "API Anything · Не удалось установить runtime. Проверьте Node.js, npm и сеть"
        ) from None
    # Direct node process: closing the client also stops the server on Windows.
    return [node, str(entry)]


def runtime_options(data=None, *, writes=False):
    from ..config import local_root

    home = (Path(data) if data else local_root() / "data") / "api-anything"
    from .website_spec import install_recipes

    argv = command(home)
    env = {"API_ANYTHING_HOME": str(home), "API_ANYTHING_LOCAL_ONLY": "1"}
    install_recipes(argv, {**os.environ, **env})
    return dict(
        command=argv,
        sites=["hh"],
        no_learn=True,
        allow_writes=writes,
        startup_timeout=60,
        env=env,
    )
