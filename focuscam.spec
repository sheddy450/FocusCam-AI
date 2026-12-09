# PyInstaller spec for FocusCam AI.  Build with:  python -m PyInstaller --noconfirm --clean focuscam.spec
# One-folder build (not one-file): starts faster, and is far less likely to be flagged by
# antivirus / Application Control than a self-extracting single exe.
import os
from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = [], [], []
for pkg in ("mediapipe", "pyvirtualcam"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

# Ship the face model so the installed app needs no download on first launch.
model = os.path.join("models", "face_landmarker.task")
if os.path.exists(model):
    datas.append((model, "models"))
else:
    print("WARNING: models/face_landmarker.task not found; the app will download it on first run.")

icon = "focuscam.ico" if os.path.exists("focuscam.ico") else None

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports + ["app", "engine"],
    # NOTE: do not exclude matplotlib; mediapipe imports it at load time.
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
    console=False,          # set True temporarily to see error output when debugging
    icon=icon,
)
coll = COLLECT(exe, a.binaries, a.datas, name="FocusCamAI")
