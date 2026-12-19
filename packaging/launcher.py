"""Entry point for the frozen Windows build (PyInstaller)."""
import multiprocessing
import os
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()  # scikit-learn / joblib workers in a frozen app
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        # make GDAL / PROJ data bundled with rasterio discoverable
        for sub, var in (("rasterio/gdal_data", "GDAL_DATA"), ("rasterio/proj_data", "PROJ_DATA")):
            p = os.path.join(base, *sub.split("/"))
            if os.path.isdir(p):
                os.environ.setdefault(var, p)
                if var == "PROJ_DATA":
                    os.environ.setdefault("PROJ_LIB", p)
    from mapsmon.cli import main
    sys.exit(main())
