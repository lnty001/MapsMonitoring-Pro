# PyInstaller spec - builds a portable one-folder Windows app: dist/MapsMonitoringPro/MapsMonitoringPro.exe
# Build:  pyinstaller packaging/mapsmon.spec --noconfirm
import os
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
datas, binaries, hidden = [], [], []
for pkg in ("rasterio", "pyproj", "ee", "sklearn", "scipy"):
    try:
        d, b, h = collect_all(pkg)
        datas += d; binaries += b; hidden += h
    except Exception:
        pass
hidden += collect_submodules("mapsmon")
hidden += ["rasterio.sample", "rasterio.vrt", "rasterio._features", "rasterio.warp", "rasterio.features",
           "sklearn.ensemble._forest", "sklearn.cluster._kmeans", "matplotlib.backends.backend_qtagg",
           "matplotlib.backends.backend_pdf", "jinja2"]
datas += [(os.path.join(ROOT, "mapsmon", "assets"), "mapsmon/assets")]

a = Analysis([os.path.join(ROOT, "packaging", "launcher.py")], pathex=[ROOT], binaries=binaries, datas=datas,
             hiddenimports=hidden, excludes=["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
                                             "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml",
                                             "tkinter", "IPython", "pytest"],
             noarchive=False)
# googleapiclient ships ~100 MB of offline API discovery documents; Earth Engine fetches its own at runtime.
a.datas = [d for d in a.datas if "discovery_cache" not in d[0].replace("\\", "/")]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MapsMonitoringPro", console=False,
          icon=os.path.join(ROOT, "packaging", "icon.ico"), upx=False)
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="mapsmon-cli", console=True,
          icon=os.path.join(ROOT, "packaging", "icon.ico"), upx=False)
coll = COLLECT(exe, cli, a.binaries, a.datas, name="MapsMonitoringPro", upx=False)
