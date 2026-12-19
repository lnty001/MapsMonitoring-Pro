"""Command line: `mapsmon` with no arguments opens the desktop app.

Examples
  mapsmon gui
  mapsmon list-indices
  mapsmon indices scene.tif --preset S2_L2A_10 --indices NDVI NDBI BSI IOR -o out
  mapsmon urban 2015.tif 2024.tif --years 2015 2024 --population 120000 165000 -o out --report
  mapsmon mine 2018.tif 2024.tif --years 2018 2024 --lease lease.geojson -o out --report
  mapsmon lulc 2018.tif 2024.tif --method random_forest --training train.geojson -o out --report
  mapsmon demo -o demo_out
"""
from __future__ import annotations

import argparse
import os
import sys

from . import APP_NAME, __version__


def _scenes(args):
    from .raster import Scene
    years = args.years or [None] * len(args.images)
    out = []
    for p, y in zip(args.images, years):
        if y is not None and float(y).is_integer():
            y = int(y)
        s = Scene.open(p, preset=args.preset, year=y, label=str(y) if y is not None else "")
        if args.scale is not None:
            s.scale = args.scale
        if args.offset is not None:
            s.offset = args.offset
        out.append(s)
    return out


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] == "gui":
        from .gui.main_window import main as gui
        return gui()
    ap = argparse.ArgumentParser(prog="mapsmon", description=f"{APP_NAME} {__version__}")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list-indices")
    sub.add_parser("list-presets")

    def common(p, multi=True):
        p.add_argument("images", nargs="+" if multi else 1)
        p.add_argument("--preset", default=None, help="sensor preset key (see list-presets)")
        p.add_argument("--years", nargs="+", type=float)
        p.add_argument("--scale", type=float)
        p.add_argument("--offset", type=float)
        p.add_argument("--factor", type=int, default=1, help="downsampling factor for analysis")
        p.add_argument("-o", "--out", default="mapsmon_output")
        p.add_argument("--report", action="store_true", help="also write HTML + PDF report")
        p.add_argument("--title", default="Land Use / Land Cover Monitoring Report")

    p = sub.add_parser("indices")
    common(p, multi=False)
    p.add_argument("--indices", nargs="+", default=["NDVI", "NDBI", "MNDWI", "BSI"])
    p = sub.add_parser("lulc")
    common(p)
    p.add_argument("--method", default="rules", choices=["rules", "random_forest", "kmeans"])
    p.add_argument("--training")
    p.add_argument("--aoi")
    p = sub.add_parser("urban")
    common(p)
    p.add_argument("--population", nargs="+", type=float)
    p.add_argument("--method", default="rules", choices=["rules", "random_forest", "kmeans"])
    p.add_argument("--aoi")
    p = sub.add_parser("mine")
    common(p)
    p.add_argument("--lease")
    p.add_argument("--bsi", type=float, default=0.1)
    p.add_argument("--ndvi-max", type=float, default=0.2)
    p = sub.add_parser("demo")
    p.add_argument("-o", "--out", default="mapsmon_demo")
    a = ap.parse_args(argv)

    from . import indices as ix, workflows as wf
    log = print
    if a.cmd == "list-indices":
        for s in ix.list_indices():
            print(f"{s.key:10s} {s.category:20s} {s.ee_expression}")
        return 0
    if a.cmd == "list-presets":
        from .sensors import PRESETS
        for k, p in PRESETS.items():
            print(f"{k:12s} {p.name}")
        return 0
    if a.cmd == "demo":
        from .demo import make_demo
        from .raster import Scene
        d = make_demo(os.path.join(a.out, "data"))
        sc = [Scene.open(p, preset="S2_L2A_10", year=y, label=str(y)) for p, y in zip(d["scenes"], d["years"])]
        lu = wf.run_lulc(sc, os.path.join(a.out, "lulc"), log=log)
        ur = wf.run_urban_sprawl(sc, d["years"], os.path.join(a.out, "urban"), lulc=lu, population=[50000, 72000],
                                 log=log)
        mn = wf.run_mine_monitoring(sc, d["years"], os.path.join(a.out, "mine"), lease_geojson=d["lease"], log=log)
        res = wf.build_report(ur["sections"] + mn["sections"], os.path.join(a.out, "report"),
                              "Demo: urban and mine sprawl 2018-2024", "Synthetic data")
        print("Report:", res["html"])
        return 0

    scenes = _scenes(a)
    secs = []
    if a.cmd == "indices":
        secs.append(wf.run_indices(scenes[0], a.indices, os.path.join(a.out, "indices"), factor=a.factor, log=log))
    elif a.cmd == "lulc":
        secs += wf.run_lulc(scenes, os.path.join(a.out, "lulc"), method=a.method, factor=a.factor,
                            training_geojson=a.training, aoi_geojson=a.aoi, log=log)["sections"]
    elif a.cmd == "urban":
        if not a.years:
            ap.error("--years is required for urban sprawl")
        secs += wf.run_urban_sprawl(scenes, a.years, os.path.join(a.out, "urban"), factor=a.factor,
                                    population=a.population, method=a.method, aoi_geojson=a.aoi, log=log)["sections"]
    elif a.cmd == "mine":
        if not a.years:
            ap.error("--years is required for mine monitoring")
        secs += wf.run_mine_monitoring(scenes, a.years, os.path.join(a.out, "mine"), factor=a.factor,
                                       lease_geojson=a.lease, bsi_min=a.bsi, ndvi_max=a.ndvi_max, log=log)["sections"]
    for s in secs:
        for t, rows in s.tables:
            print(f"\n== {t}")
            for r in (rows if isinstance(rows, list) else [rows]):
                print(r)
    if a.report:
        res = wf.build_report(secs, os.path.join(a.out, "report"), a.title)
        print("\nReport:", res["html"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
