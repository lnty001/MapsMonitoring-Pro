import json
import os
import zipfile

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from mapsmon import stack as stk, workflows as wf
from mapsmon.raster import Scene

CRS = "EPSG:32735"
X0, Y0 = 500000.0, 7000000.0


def _write(path, arr, res, dtype="uint16", driver="GTiff"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with rasterio.open(path, "w", driver=driver, width=arr.shape[1], height=arr.shape[0], count=1, dtype=dtype,
                       crs=CRS, transform=from_origin(X0, Y0, res, res)) as ds:
        ds.write(arr.astype(dtype), 1)


def _s2_safe(root, n10=60):
    """Mimic an unzipped Sentinel-2 L2A .SAFE: R10m (B2,B3,B4,B8), R20m (B2-B7,B8A,B11,B12,SCL), R60m."""
    prod = "S2A_MSIL2A_20240115T081229_N0510_R078_T35JPM_20240115T112233.SAFE"
    img = os.path.join(root, prod, "GRANULE", "L2A_T35JPM_A044000_20240115T082000", "IMG_DATA")
    pre = "T35JPM_20240115T081229"
    n20, n60 = n10 // 2, n10 // 6
    for i, b in enumerate(["B02", "B03", "B04", "B08"]):
        _write(os.path.join(img, "R10m", f"{pre}_{b}_10m.jp2"), np.full((n10, n10), 1000 * (i + 2)), 10)
    for i, b in enumerate(["B02", "B03", "B04", "B05", "B06", "B07", "B8A", "B11", "B12"]):
        _write(os.path.join(img, "R20m", f"{pre}_{b}_20m.jp2"), np.full((n20, n20), 100 * (i + 1) + 5000), 20)
    scl = np.full((n20, n20), 4, "uint8")
    scl[:5, :5] = 9  # cloud in the top-left corner
    _write(os.path.join(img, "R20m", f"{pre}_SCL_20m.jp2"), scl, 20, "uint8")
    _write(os.path.join(img, "R20m", f"{pre}_TCI_20m.jp2"), np.zeros((n20, n20)), 20, "uint8")
    for b in ["B01", "B09"]:
        _write(os.path.join(img, "R60m", f"{pre}_{b}_60m.jp2"), np.full((n60, n60), 300), 60)
    return os.path.join(root, prod)


def test_sentinel2_safe_zip(tmp_path):
    safe = _s2_safe(str(tmp_path / "src"))
    zpath = str(tmp_path / (os.path.basename(safe)[:-5] + ".zip"))
    with zipfile.ZipFile(zpath, "w") as z:
        for r, _d, fs in os.walk(safe):
            for f in fs:
                full = os.path.join(r, f)
                z.write(full, os.path.relpath(full, os.path.dirname(safe)))
    plan = stk.plan_stack([zpath])
    assert plan.sensor == "S2" and plan.order == stk.S2_ORDER and not plan.missing
    assert plan.date == "2024-01-15" and plan.tile == "T35JPM" and plan.offset == pytest.approx(-0.1)
    assert plan.bands["B2"].res == 10 and plan.bands["B5"].res == 20 and plan.mask.band == "SCL"
    res = stk.stack_bands([zpath], outdir=str(tmp_path / "out"), mask_clouds=True)
    with rasterio.open(res["path"]) as ds:
        assert ds.count == 10 and ds.res == (10.0, 10.0) and ds.width == 60
        assert ds.descriptions[0] == "B2" and ds.descriptions[-1] == "B12"
        assert ds.read(1)[30, 30] == 2000          # 10 m blue kept, not the 20 m copy
        assert ds.read(4)[30, 30] == 5400          # 20 m B05 resampled onto 10 m grid
        assert ds.read(1)[0, 0] == 0               # cloud masked to nodata
    s = Scene.open(res["path"])
    assert s.preset == "S2_L2A_10" and s.offset == pytest.approx(-0.1) and s.year == 2024
    assert s.bands["swir1"] == 9 and s.bands["nir"] == 7
    b = s.read_bands(["blue"])
    assert b["blue"][30, 30] == pytest.approx(2000 * 1e-4 - 0.1)
    assert np.isnan(b["blue"][0, 0])


def test_sentinel2_folder_clip_and_20m(tmp_path):
    safe = _s2_safe(str(tmp_path / "src"), n10=120)
    # study area: centre ~ 300 m square, in lon/lat
    from rasterio.warp import transform
    xs, ys = transform(CRS, "EPSG:4326", [X0 + 450, X0 + 750], [Y0 - 750, Y0 - 450])
    aoi = tmp_path / "aoi.geojson"
    aoi.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {},
        "geometry": {"type": "Polygon", "coordinates": [[[xs[0], ys[0]], [xs[1], ys[0]], [xs[1], ys[1]],
                                                         [xs[0], ys[1]], [xs[0], ys[0]]]]}}]}))
    res = stk.stack_bands([safe], outdir=str(tmp_path / "out"), aoi_geojson=str(aoi), resolution=20)
    with rasterio.open(res["path"]) as ds:
        assert ds.res == (20.0, 20.0)
        assert ds.width < 40 and ds.height < 40   # clipped (full tile would be 60 x 60 at 20 m)
        assert ds.read(1).min() > 0


def test_landsat_l2_loose_files(tmp_path):
    pre = "LC09_L2SP_170078_20240110_20240111_02_T1"
    d = tmp_path / "ls"
    for i in range(1, 8):
        _write(str(d / f"{pre}_SR_B{i}.TIF"), np.full((20, 20), 8000 + i * 1000), 30)
    _write(str(d / f"{pre}_ST_B10.TIF"), np.full((20, 20), 40000), 30)
    qa = np.full((20, 20), 21824, "uint16")  # clear
    qa[0, 0] = 1 << 3  # cloud
    _write(str(d / f"{pre}_QA_PIXEL.TIF"), qa, 30)
    files = sorted(str(p) for p in d.iterdir())
    assert stk.looks_like_raw_bands(files)
    plan = stk.plan_stack(files)
    assert plan.sensor == "L89" and plan.preset == "L89_C2L2" and plan.date == "2024-01-10"
    assert plan.scale == pytest.approx(2.75e-5) and plan.offset == pytest.approx(-0.2)
    res = stk.stack_bands(files, outdir=str(tmp_path / "out"), mask_clouds=True)
    s = Scene.open(res["path"])
    assert s.preset == "L89_C2L2" and s.bands["nir"] == 5 and s.year == 2024
    with rasterio.open(res["path"]) as ds:
        assert ds.count == 7 and ds.read(5)[5, 5] == 13000 and ds.read(5)[0, 0] == 0


def test_landsat_level1_explained(tmp_path):
    pre = "LC08_L1TP_170078_20240110_20240111_02_T1"
    files = []
    for i in range(1, 5):
        p = str(tmp_path / f"{pre}_B{i}.TIF")
        _write(p, np.full((5, 5), 100), 30)
        files.append(p)
    with pytest.raises(ValueError, match="Level-2"):
        stk.plan_stack(files)


def test_auto_downsampling_for_huge_images(tmp_path):
    p = str(tmp_path / "big.tif")
    _write(p, np.zeros((400, 400)), 1)
    s = Scene.open(p)
    assert wf.safe_factor(s, 1, max_pixels=10_000) == 4
    assert wf.safe_factor(s, 8, max_pixels=10_000) == 8
    assert wf.safe_factor(s, 1) == 1
