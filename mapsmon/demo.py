"""Synthetic demo data: two Sentinel-2-like dates with a growing town and an expanding open-pit mine.

Lets new users (and the test-suite) try every workflow without downloading imagery.
"""
from __future__ import annotations

import json
import os
from typing import List

import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import transform_geom

# typical surface reflectance spectra (B2,B3,B4,B5,B6,B7,B8,B8A,B11,B12)
SPECTRA = {
    "water": [0.06, 0.07, 0.05, 0.04, 0.03, 0.03, 0.02, 0.02, 0.01, 0.01],
    "forest": [0.03, 0.06, 0.03, 0.10, 0.28, 0.33, 0.36, 0.37, 0.17, 0.08],
    "grass": [0.05, 0.08, 0.09, 0.13, 0.18, 0.19, 0.20, 0.21, 0.24, 0.15],
    "urban": [0.12, 0.13, 0.14, 0.15, 0.17, 0.18, 0.18, 0.18, 0.22, 0.21],
    "bare": [0.07, 0.10, 0.14, 0.17, 0.20, 0.21, 0.22, 0.23, 0.32, 0.25],
    "mine": [0.07, 0.10, 0.19, 0.22, 0.24, 0.25, 0.25, 0.26, 0.36, 0.28],
}
CLASS_OF = {"water": 1, "forest": 2, "grass": 3, "urban": 4, "bare": 5, "mine": 6}


def _scene_classes(n: int, year_step: int, rng) -> np.ndarray:
    rr, cc = np.indices((n, n))
    lc = np.full((n, n), "grass", dtype=object)
    lc[(rr - n * 0.2) ** 2 + (cc - n * 0.8) ** 2 < (n * 0.22) ** 2] = "forest"
    lc[(rr > n * 0.85)] = "water"
    lc[(np.abs(cc - n * 0.5 - 6 * np.sin(rr / 9)) < 2) & (rr < n * 0.85)] = "water"  # river
    r_city = n * (0.12 + 0.06 * year_step)
    city = (rr - n * 0.35) ** 2 + (cc - n * 0.3) ** 2 < r_city ** 2
    lc[city] = "urban"
    if year_step:  # leapfrog settlement
        lc[(rr - n * 0.62) ** 2 + (cc - n * 0.18) ** 2 < (n * 0.04) ** 2] = "urban"
    r_mine = n * (0.08 + 0.05 * year_step)
    pit = (rr - n * 0.6) ** 2 + (cc - n * 0.72) ** 2 < r_mine ** 2
    lc[pit] = "mine"
    lc[(rr - n * 0.6) ** 2 + (cc - n * 0.72) ** 2 < (n * 0.025) ** 2] = "water"  # pit lake
    lc[(rr > n * 0.45) & (rr < n * 0.47) & (cc > n * 0.72) & (cc < n * 0.95)] = "bare"  # haul road
    return lc


def make_demo(folder: str, n: int = 300, years=(2018, 2024), seed: int = 1) -> dict:
    os.makedirs(folder, exist_ok=True)
    rng = np.random.default_rng(seed)
    transform = from_origin(500000, 7100000, 10, 10)  # 10 m pixels, UTM 35S
    crs = "EPSG:32735"
    paths: List[str] = []
    truths = []
    for step, y in enumerate(years):
        lc = _scene_classes(n, step, rng)
        stack = np.zeros((10, n, n), "float32")
        truth = np.zeros((n, n), "uint8")
        for name, spec in SPECTRA.items():
            m = lc == name
            truth[m] = CLASS_OF[name]
            for b in range(10):
                stack[b][m] = spec[b]
        stack *= rng.normal(1.0, 0.04, stack.shape).astype("float32")
        dn = np.clip(stack * 10000, 1, 10000).astype("uint16")
        p = os.path.join(folder, f"S2_demo_{y}.tif")
        with rasterio.open(p, "w", driver="GTiff", width=n, height=n, count=10, dtype="uint16", crs=crs,
                           transform=transform, nodata=0, compress="deflate") as ds:
            ds.write(dn)
            for i, d in enumerate(["B2", "B3", "B4", "B5", "B6", "B7", "B8", "B8A", "B11", "B12"], 1):
                ds.set_band_description(i, d)
        paths.append(p)
        truths.append(truth)
    # mine lease polygon (WGS84 GeoJSON)
    x0, y0 = transform * (n * 0.45, n * 0.35)
    x1, y1 = transform * (n * 0.99, n * 0.85)
    poly = {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}
    poly = transform_geom(crs, "EPSG:4326", poly)
    lease = os.path.join(folder, "mine_lease.geojson")
    with open(lease, "w") as f:
        json.dump({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": "Lease"},
                                                              "geometry": poly}]}, f)
    # training points for Random Forest (from the first date's truth)
    feats = []
    t = truths[0]
    for c in range(1, 7):
        rows, cols = np.nonzero(t == c)
        if rows.size == 0:
            continue
        pick = rng.choice(rows.size, min(40, rows.size), replace=False)
        for i in pick:
            x, yv = transform * (cols[i] + 0.5, rows[i] + 0.5)
            g = transform_geom(crs, "EPSG:4326", {"type": "Point", "coordinates": [x, yv]})
            feats.append({"type": "Feature", "properties": {"class": c}, "geometry": g})
    training = os.path.join(folder, "training_points.geojson")
    with open(training, "w") as f:
        json.dump({"type": "FeatureCollection", "features": feats}, f)
    return {"scenes": paths, "years": list(years), "lease": lease, "training": training, "truth": truths}
