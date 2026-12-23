"""Build a relocatable Windows folder. Ship only files from this isolated build."""

import hashlib
import importlib.metadata as meta
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
DIST = ROOT / "dist"
APP = DIST / "HH-Hunter"


def artwork():
    from PySide6.QtWidgets import QApplication

    from hh_hunter.ui.style import graphic

    app = QApplication.instance() or QApplication([])
    path = ROOT / "build" / "hunter.ico"
    path.parent.mkdir(exist_ok=True)
    if not graphic("logo", "", 128).save(str(path), "ICO"):
        raise RuntimeError("ICO export failed")
    return app


def licenses():
    folder = APP / "licenses"
    shutil.copytree(ROOT / "licenses", folder, dirs_exist_ok=True)
    shutil.copy(ROOT / "LICENSE", APP)
    for document in ("README.md", "CHANGELOG.md", "DEVELOPMENT_STATUS.md", "SECURITY.md"):
        shutil.copy(ROOT / document, APP)
    pictures = APP / "docs" / "screenshots"
    pictures.mkdir(parents=True, exist_ok=True)
    for name in ("home", "search", "queue", "statistics", "model", "assessment"):
        shutil.copy(ROOT / "docs" / "screenshots" / (name + ".png"), pictures)
    for name in (
        "INSTALLATION",
        "USER_GUIDE",
        "HH_API_SETUP",
        "OLLAMA_SETUP",
        "TROUBLESHOOTING",
        "ARCHITECTURE",
    ):
        file = ROOT / "docs" / (name + ".md")
        if file.exists():
            (APP / "docs").mkdir(exist_ok=True)
            shutil.copy(file, APP / "docs")
    shutil.copy(Path(sys.base_prefix) / "LICENSE.txt", folder / "PYTHON.txt")
    lines = [f"Python {sys.version.split()[0]}"]
    for name in (
        "PySide6-Essentials",
        "shiboken6",
        "pydantic",
        "pydantic-core",
        "annotated-types",
        "typing-extensions",
        "typing-inspection",
        "httpx",
        "api-anything",
        "httpcore",
        "h11",
        "anyio",
        "certifi",
        "idna",
        "regex",
        "openpyxl",
        "et_xmlfile",
        "pypdf",
        "python-docx",
        "lxml",
        "pyinstaller",
    ):
        dist = meta.distribution(name)
        lines.append(f"{name} {dist.version}  https://pypi.org/project/{name}/{dist.version}/")
        for f in dist.files or []:
            if (
                ".dist-info" in str(f)
                and any(t in f.name.lower() for t in ("licen", "copying", "notice", "authors"))
                and "commercial" not in f.name.lower()
            ):
                target = folder / name / Path(*f.parts[1:])
                target.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(dist.locate_file(f), target)
    (folder / "packages.txt").write_text("\n".join(lines), encoding="utf-8")


def build():
    if sys.platform != "win32" or sys.maxsize < 2**32:
        raise RuntimeError("Use Windows x64")
    from hh_hunter import __version__

    os.chdir(ROOT)
    qt = artwork()
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "HH-Hunter.spec"],
        check=True,
    )
    licenses()
    exe = APP / "HH-Hunter.exe"
    if not exe.is_file():
        raise FileNotFoundError(exe)
    env = {**os.environ, "QT_QPA_PLATFORM": "windows"}
    for key in ("PYTHONPATH", "PYTHONHOME", "QT_PLUGIN_PATH"):
        env.pop(key, None)
    subprocess.run([str(exe), "--smoke"], cwd=APP, env=env, check=True, timeout=60)
    archive = DIST / f"HH-Hunter-{__version__}-windows-x64.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(APP.rglob("*")):
            if f.is_file():
                if f.suffix.lower() in {".sqlite", ".db", ".log", ".env"} or f.name == "auth.bin":
                    raise RuntimeError("Private file in output")
                z.write(f, f.relative_to(DIST))
    with zipfile.ZipFile(archive) as z:
        if z.testzip() is not None:
            raise RuntimeError("Corrupt archive")
    lines = []
    for f in (archive, exe):
        with f.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        lines.append(digest + "  " + f.relative_to(DIST).as_posix())
    (DIST / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
    print("\n".join(lines))
    qt.quit()


if __name__ == "__main__":
    build()
