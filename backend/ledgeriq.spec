# PyInstaller build for the backend.
#
# Produces a single directory containing a self-contained backend executable,
# which the Electron installer then bundles. A one-file build was rejected: it
# unpacks to a temporary directory on every launch, which on a machine with
# aggressive endpoint protection costs several seconds each time and
# occasionally trips a heuristic scanner. A firm's IT department is not going
# to whitelist something that behaves like that.
#
#     pyinstaller ledgeriq.spec --noconfirm

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH)

# The reference data is read at runtime from disk, so it has to travel with the
# executable rather than be frozen into the archive.
datas = [
    (str(ROOT / "data"), "data"),
    # PuLP ships the CBC solver as a binary inside its own package and locates
    # it by relative path at solve time. Without this the application starts,
    # accepts a reconciliation, and fails at the moment the solver is invoked.
    *collect_data_files("pulp", include_py_files=False),
]

hiddenimports = [
    # Uvicorn and SQLAlchemy resolve these by name at runtime, so the analyser
    # cannot see them.
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    "sqlalchemy.dialects.sqlite",
    # PuLP ships the CBC binary and locates it relative to its package.
    "pulp.apis.coin_api",
    *collect_submodules("scipy._lib"),
]

# The vision extras are deliberately excluded from the default build. torch and
# its CUDA libraries add roughly two gigabytes to an installer that most
# customers do not need, and a firm that wants on-device scanning installs the
# extras separately.
excludes = [
    "torch",
    "transformers",
    "sentence_transformers",
    "accelerate",
    "bitsandbytes",
    "matplotlib",
    "tkinter",
    "IPython",
    "pytest",
    "notebook",
]


a = Analysis(
    ["launcher.py"],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ledgeriq-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    # UPX is off. It saves perhaps 20% and is a reliable way to be flagged by
    # endpoint protection, which costs far more in support than the megabytes
    # are worth.
    upx=False,
    console=True,
)

COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="ledgeriq-backend",
)
