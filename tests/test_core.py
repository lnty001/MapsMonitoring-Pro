import numpy as np
import pytest

from mapsmon import change, classify, indices as ix, mine, sprawl, workflows as wf
from mapsmon.demo import make_demo
from mapsmon.raster import Scene


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    d = make_demo(str(tmp_path_factory.mktemp("demo")), n=160)
    d["scenes_obj"] = [Scene.open(p, year=y, label=str(y)) for p, y in zip(d["scenes"], d["years"])]
    return d


def test_index_formulas():
    b = {"nir": np.array([0.4]), "red": np.array([0.1]), "swir1": np.array([0.2]), "green": np.array([0.1]),
         "blue": np.array([0.05]), "swir2": np.array([0.1])}
    assert ix.compute("NDVI", b)[0] == pytest.approx(0.6)
    assert ix.compute("NDBI", b)[0] == pytest.approx(-1 / 3)
    assert ix.compute("IOR", b)[0] == pytest.approx(2.0)
    assert ix.compute("SAVI", b)[0] == pytest.approx(1.5 * 0.3 / 1.0)
    # every index runs on a full band set and returns finite numbers
    full = {k: np.random.default_rng(0).uniform(0.02, 0.5, (8, 8)) for k in
            ["blue", "green", "red", "rededge", "nir", "swir1", "swir2", "tir"]}
    for spec in ix.list_indices():
        out = spec.compute(full)
        assert out.shape == (8, 8) and np.isfinite(out).any(), spec.key


def test_zero_division_is_nan():
    z = np.zeros(3)
    assert np.isnan(ix.compute("NDVI", {"nir": z, "red": z})).all()


def test_preset_autodetect(demo):
    s = demo["scenes_obj"][0]
    assert s.bands["swir1"] == 9 and s.scale == pytest.approx(1e-4)
    assert "IBI" in {x.key for x in s.available_indices()}


def test_rules_classification_accuracy(demo):
    b = demo["scenes_obj"][0].read_bands()
    cm = classify.rule_classify(b)
    assert (cm == demo["truth"][0]).mean() > 0.95


def test_random_forest(demo, tmp_path):
    res = wf.run_lulc(demo["scenes_obj"], str(tmp_path), method="random_forest", training_geojson=demo["training"])
    assert (res["maps"][0] == demo["truth"][0]).mean() > 0.95


def test_sprawl_metrics():
    a = np.zeros((50, 50), bool)
    a[20:30, 20:30] = True
    b = a.copy()
    b[18:32, 18:32] = True       # edge expansion
    b[2:5, 2:5] = True           # leapfrog
    typ, areas = sprawl.growth_typology(a, b, 100.0)
    assert areas["outlying_ha"] == pytest.approx(9 * 100 / 1e4)
    assert areas["edge_expansion_ha"] > 0
    assert sprawl.annual_growth_rate(100, 121, 2) == pytest.approx(10.0)
    r = sprawl.lcrpgr(100, 200, 1000, 1000 * np.e ** 0.0001, 1)
    assert r["LCR"] == pytest.approx(np.log(2))
    lm = sprawl.landscape_metrics(b, 100.0)
    assert lm["patches"] == 2


def test_change_matrix():
    a = np.array([[1, 2], [4, 4]], "uint8")
    b = np.array([[1, 4], [4, 6]], "uint8")
    tm = change.transition_matrix(a, b, 1e4)
    assert tm["Dense vegetation"]["Built-up / urban"] == 1.0
    assert change.gain_loss(a, b, 4, 1e4)["net_ha"] == 0.0


def test_mine_workflow_and_report(demo, tmp_path):
    sc = demo["scenes_obj"]
    res = wf.run_mine_monitoring(sc, demo["years"], str(tmp_path / "mine"), lease_geojson=demo["lease"])
    p = res["mine"]["periods"][0]
    assert p["new_disturbance_ha"] > 0
    ur = wf.run_urban_sprawl(sc, demo["years"], str(tmp_path / "urban"), population=[1e4, 1.3e4])
    assert ur["sprawl"]["periods"][0]["change_ha"] > 0
    out = wf.build_report(ur["sections"] + res["sections"], str(tmp_path / "rep"), "Test")
    assert open(out["html"], encoding="utf-8").read().count("<img") >= 5
    assert (tmp_path / "rep" / "report.pdf").stat().st_size > 10000


def test_blockwise_index(demo, tmp_path):
    import rasterio
    s = demo["scenes_obj"][1]
    p = s.index_to_file("NDVI", str(tmp_path / "ndvi.tif"), block=64)
    with rasterio.open(p) as ds:
        a = ds.read(1)
    assert np.allclose(a, s.compute_index("NDVI"), equal_nan=True)


def test_drone_rgb(tmp_path):
    import rasterio
    from rasterio.transform import from_origin
    rgb = np.zeros((4, 40, 40), "uint8")
    rgb[:, :, :20] = np.array([60, 140, 50, 255])[:, None, None]   # vegetation
    rgb[:, :, 20:] = np.array([170, 140, 110, 255])[:, None, None]  # bare
    rgb[3, :2, :] = 0  # transparent margin
    p = str(tmp_path / "ortho.tif")
    with rasterio.open(p, "w", driver="GTiff", width=40, height=40, count=4, dtype="uint8",
                       crs="EPSG:32735", transform=from_origin(0, 0, 0.05, 0.05)) as ds:
        ds.write(rgb)
    s = Scene.open(p)
    assert s.preset == "DRONE_RGB"
    b = s.read_bands()
    assert np.isnan(b["red"][0, 0])
    exg = ix.compute("ExGR", b)
    assert np.nanmean(exg[5:, :20]) > 0 > np.nanmean(exg[5:, 20:])
    fp = mine.mine_footprint(b, min_patch_px=1)
    assert fp[5:, 20:].all() and not fp[5:, :20].any()
