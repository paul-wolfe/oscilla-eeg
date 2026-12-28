# PyInstaller build recipe for Oscilla EEG.  Run build_exe.bat (Windows) instead of calling this directly.
# -*- mode: python ; coding: utf-8 -*-
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

datas = [("oscilla_eeg/assets", "assets")]
binaries = []
hidden = []

# LSL native library (liblsl) ships inside mne_lsl
datas += collect_data_files("mne_lsl")
binaries += collect_dynamic_libs("mne_lsl")
hidden += collect_submodules("mne_lsl")

# mne (pulled in by mne_lsl) loads submodules lazily via .pyi stubs, which PyInstaller
# cannot follow. Import the app once here and bundle exactly the mne modules it uses.
import subprocess
_probe = subprocess.run(
    [sys.executable, "-c",
     "import sys, oscilla_eeg.hub, oscilla_eeg.simulator, OpenMuse.stream, OpenMuse.muse;"
     "print('\\n'.join(k for k in sys.modules if k == 'mne' or k.startswith('mne.')))"],
    capture_output=True, text=True, check=True, cwd=SPECPATH)
hidden += [m for m in _probe.stdout.split() if m]
datas += collect_data_files("mne", includes=["**/*.pyi", "**/*.json", "**/*.jinja", "html_templates/**/*"])

# OpenMuse and its Bluetooth stack
hidden += collect_submodules("OpenMuse")
hidden += collect_submodules("bleak")
if sys.platform == "win32":
    hidden += collect_submodules("winrt")

# vispy is imported by OpenMuse/__init__ (its viewer); bundle its shaders/fonts
datas += collect_data_files("vispy")
hidden += ["vispy.app.backends._pyqt5", "vispy.glsl"]

hidden += ["oscilla_eeg.workers", "oscilla_eeg.simulator", "scipy.signal"]

a = Analysis(
    ["Oscilla_EEG.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "PySide2", "PySide6", "PyQt6", "IPython", "jupyter", "notebook", "pytest",
              "cv2", "sklearn", "skimage", "imageio", "imageio_ffmpeg", "matplotlib", "nibabel",
              "pyvista", "torch", "numba", "h5py", "mne.viz", "mne.report"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Oscilla EEG",
    console=False,          # no black terminal window
    icon="oscilla_eeg/assets/icon.ico",
    upx=False,              # UPX triggers antivirus false positives
)
coll = COLLECT(exe, a.binaries, a.datas, name="Oscilla EEG", upx=False)
