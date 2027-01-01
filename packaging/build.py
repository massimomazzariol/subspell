"""Build the app that needs no setup: a folder with an exe, and an installer.

usage: .venv\\Scripts\\python.exe packaging\\build.py [folder]   "folder" leaves the installer out.
Result: dist/Subspell and dist/Subspell-<version>.msi. The models are not inside, the app downloads them.
"""
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from engine import DLL, HASHES, LIVE, RUNTIME, SECOND, SECOND_HASHES, verify  # noqa: E402
from live_subtitles import APP_NAME, DISPLAY_NAME, PUBLISHER, REPOSITORY, __version__  # noqa: E402
from parakeet import studio  # noqa: E402

HERE, DIST, WORK = ROOT / "packaging", ROOT / "dist", ROOT / ".cache/pyinstaller"
APP = DIST / DISPLAY_NAME
# WiX 5 is the last version without a maintenance fee.
COMPILER = Path(os.environ.get("WIX", ROOT / ".cache/wix/wix.exe"))
# What parakeet.dll and transcribe.dll need and a fresh Windows does not have.
REDIST_FILES = ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll", "vcomp140.dll")
UNUSED = ("ctranslate2", "sentencepiece", "numpy", "yaml", "tkinter", "unittest")
# Parts of Qt that PyInstaller adds and this app never loads: pictures from files, web encryption, drawing without a graphics card.
UNUSED_QT = ("opengl32sw.dll", "Qt6Svg.dll", "translations", "plugins/generic", "plugins/iconengines", "plugins/imageformats", "plugins/networkinformation",
             "plugins/tls", "plugins/platforms/qdirect2d.dll", "plugins/platforms/qminimal.dll", "plugins/platforms/qoffscreen.dll")
INSTALLER_ID = "7E0B6C52-3B0D-4E0E-9C57-5D2B8E6A41F3"  # never change it: Windows tells by it that a new version replaces the old one
ICON_SIZES = (16, 20, 24, 32, 48, 64, 128, 256)
CARGO = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo"))


def icon(path):
    """The tray icon in several sizes, as PNG images in one ico file."""
    from PySide6.QtCore import QBuffer
    from PySide6.QtGui import QGuiApplication

    from live_subtitles.tray import paint_icon
    qt = QGuiApplication.instance() or QGuiApplication([])
    images = []
    for size in ICON_SIZES:
        buffer = QBuffer()
        buffer.open(QBuffer.OpenModeFlag.WriteOnly)
        paint_icon("live", size).save(buffer, "PNG")
        images.append(bytes(buffer.data()))
    del qt
    offset, head = 6 + 16 * len(images), struct.pack("<HHH", 0, 1, len(images))
    for size, data in zip(ICON_SIZES, images):
        head += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    path.write_bytes(head + b"".join(images))


def redist():
    """The newest copy of each Microsoft library from the installed Visual Studio."""
    folder = studio() / "VC/Redist/MSVC"
    for name in REDIST_FILES:
        found = [p for p in folder.glob(f"*/x64/*/{name}") if "debug" not in str(p).lower()]
        if not found:
            raise FileNotFoundError(f"{name} in {folder}")
        yield max(found, key=lambda p: [int(n) for n in p.parents[2].name.split(".") if n.isdigit()])


def licenses(to):
    """The full texts that MIT, Apache, LGPL and Python ask for when an app is passed on."""
    to.mkdir()
    texts = {p.name: p for p in (HERE / "licenses").iterdir()}
    texts |= {"Live Subtitles by Nymbo.txt": ROOT / "desktop/live_subtitles/LICENSE",
              "Python.txt": Path(sys.base_prefix) / "LICENSE.txt", "truststore.txt": next(Path(sys.prefix).glob("Lib/site-packages/truststore-*/licenses/LICENSE")),
              "Sample voices.txt": ROOT / "desktop/sample-license.txt",
              "TinyASR.txt": ROOT / "vendor/tinyasr/LICENSE", "Subspell.txt": ROOT / "LICENSE", "Subspell, credits.md": ROOT / "NOTICE.md"}
    crates = subprocess.run(["cargo", "tree", "--locked", "-p", "ls-live", "-e", "normal", "--prefix", "none", "-f", "{p}|{l}"],
                            cwd=ROOT, check=True, capture_output=True, text=True).stdout
    for line in sorted(set(crates.replace(" (*)", "").splitlines())):
        name, _, terms = line.partition("|")
        crate, version = name.split()[:2]
        if crate.startswith("ls-") or crate == "tinyasr":  # ours, and the copy in vendor
            continue
        found = [p for p in CARGO.glob(f"registry/src/*/{crate}-{version.lstrip('v')}/LICENSE*") if "APACHE" not in p.name.upper()]
        if found:
            texts[f"Rust {crate}.txt"] = found[0]
        else:  # the Apache text is in packaging/licenses
            (to / f"Rust {crate}.txt").write_text(f"{crate} {version}, {terms}\nhttps://crates.io/crates/{crate}\n", encoding="utf-8")
    for name, source in texts.items():
        shutil.copyfile(source, to / name)


def folder():
    # Without this the exe carries the paths of this computer, with the name of the user. The separator allows spaces in them.
    clean = "\x1f".join(f"--remap-path-prefix={path}={name}" for path, name in ((Path.home(), "home"), (CARGO, "cargo"), (ROOT, "src")))
    subprocess.run(["cargo", "build", "--locked", "--release", "-p", "ls-live"], cwd=ROOT, check=True,
                   env=os.environ | {"CARGO_ENCODED_RUSTFLAGS": clean})
    WORK.mkdir(parents=True, exist_ok=True)
    icon(WORK / "app.ico")
    data = [f"--add-data={ROOT / 'desktop' / name}{os.pathsep}." for name in ("sample.wav", "sample-license.txt")]
    # Only the libraries of this Python and of Windows: another OpenSSL on the PATH was packed once, and the app did not start.
    path = os.pathsep.join([str(Path(sys.base_prefix) / "DLLs"), sys.base_prefix, str(Path(os.environ["SystemRoot"]) / "System32")])
    subprocess.run([sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", "--windowed", "--log-level=WARN", f"--name={DISPLAY_NAME}",
                    f"--icon={WORK / 'app.ico'}", f"--distpath={DIST}", f"--workpath={WORK}", f"--specpath={WORK}", *data,
                    *(f"--exclude-module={name}" for name in UNUSED), str(ROOT / "desktop/main.py")],
                   cwd=ROOT, check=True, env=os.environ | {"PATH": path})
    for part in UNUSED_QT:
        path = APP / "_internal/PySide6" / part
        shutil.rmtree(path) if path.is_dir() else path.unlink()
    runtime = APP / "runtime"
    (runtime / SECOND.name).mkdir(parents=True)
    # Only the files the app checks, and only if they are the tested ones.
    for path, sha in {DLL: HASHES[DLL], **SECOND_HASHES}.items():
        if path.is_relative_to(RUNTIME):
            verify(path, sha)
            shutil.copy2(path, runtime / path.relative_to(RUNTIME))
    for source in (LIVE, *redist()):
        shutil.copy2(source, runtime)
    licenses(APP / "licenses")


def installer():
    values = dict(Name=DISPLAY_NAME, Version=__version__.partition("-")[0], Data=APP_NAME, Source=APP, Icon=WORK / "app.ico",
                  Id=INSTALLER_ID, Publisher=PUBLISHER, Url=REPOSITORY)
    subprocess.run([str(COMPILER), "build", str(HERE / "installer.wxs"), "-arch", "x64", "-pdbtype", "none", "-intermediatefolder", str(WORK),
                    *(arg for key, value in values.items() for arg in ("-d", f"{key}={value}")),
                    "-o", str(DIST / f"{DISPLAY_NAME}-{__version__}.msi")], check=True)


if __name__ == "__main__":
    folder()
    if sys.argv[1:] != ["folder"]:
        installer()
    for path in DIST.iterdir():
        size = sum(p.stat().st_size for p in path.rglob("*") if p.is_file()) if path.is_dir() else path.stat().st_size
        print(f"{path}  {size / 1e6:.0f} MB")
