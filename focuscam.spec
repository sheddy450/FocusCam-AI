# PyInstaller spec for FocusCam AI.
# Build from the repository root with:
#   python -m PyInstaller --noconfirm --clean focuscam.spec
#
# Keep this as a one-folder build. MediaPipe/OpenCV include native libraries and
# model assets; one-folder packaging is easier to diagnose and more reliable.

import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ROOT = Path.cwd()
datas, binaries, hiddenimports = [], [], []

# collect_all is important for packages that load modules/resources dynamically.
# Do not add matplotlib to excludes: MediaPipe or optional runtime paths may import it.
for package in ("mediapipe", "pyvirtualcam", "matplotlib"):
    package_datas, package_binaries, package_hiddenimports = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hiddenimports

# OpenCV's wheel ships native video-I/O plugins alongside the Python package.
# PyInstaller's hook normally handles these; collect_all makes the intent explicit.
cv_datas, cv_binaries, cv_hiddenimports = collect_all("cv2")
datas += cv_datas
binaries += cv_binaries
hiddenimports += cv_hiddenimports

# The model is bundled so a clean installation does not need internet access
# on first launch. build.bat downloads it and validates its size before this spec.
model = ROOT / "models" / "face_landmarker.task"
if not model.is_file() or model.stat().st_size < 1_000_000:
    raise SystemExit(
        "ERROR: models/face_landmarker.task is missing or incomplete. "
        "Run build.bat to download and validate the MediaPipe model."
    )
datas.append((str(model), "models"))

icon_path = ROOT / "focuscam.ico"
icon = str(icon_path) if icon_path.is_file() else None

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports + [
        "app",
        "engine",
        "mediapipe.tasks.python",
        "mediapipe.tasks.python.vision",
    ],
    excludes=["tkinter", "pytest", "IPython"],
    noarchive=False,
)

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FocusCamAI",
    console=False,  # Set True temporarily to diagnose startup failures.
    icon=icon,
)
COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="FocusCamAI",
)
