"""Google Earth Engine link for big / long-period / regional jobs.

The heavy lifting (cloud masking, multi-year compositing, classification over large areas,
regional statistics) runs on Google's servers. Small results come back as GeoTIFF / numbers
for local maps and reports; large rasters are exported to Google Drive or a Cloud asset.

Requires a (free for non-commercial / research) Earth Engine-enabled Google Cloud project.
"""
from __future__ import annotations

import json
import os
from typing import Dict, Iterable, List, Optional, Sequence

from . import indices as ix

DW_CLASSES = ["water", "trees", "grass", "flooded_vegetation", "crops", "shrub_and_scrub", "built", "bare",
              "snow_and_ice"]
DW_PALETTE = ["419bdf", "397d49", "88b053", "7a87c6", "e49635", "dfc35a", "c4281b", "a59b8f", "b39fe1"]

_ee = None


def ee():
    global _ee
    if _ee is None:
        import ee as _e  # lazy: the desktop app works without Earth Engine installed/authenticated
        _ee = _e
    return _ee


# ------------------------------------------------------------------------------------------ auth
def initialize(project: str, service_account_json: Optional[str] = None, force_auth: bool = False) -> str:
    """Authenticate (browser sign-in, cached afterwards) and initialise Earth Engine."""
    e = ee()
    if service_account_json:
        with open(service_account_json, "r", encoding="utf-8") as f:
            email = json.load(f)["client_email"]
        creds = e.ServiceAccountCredentials(email, service_account_json)
        e.Initialize(creds, project=project)
    else:
        try:
            if force_auth:
                raise RuntimeError
            e.Initialize(project=project)
        except Exception:
            e.Authenticate(auth_mode="localhost", force=force_auth)
            e.Initialize(project=project)
    return e.String("Earth Engine connected").getInfo()


# ------------------------------------------------------------------------------------------ AOI
def aoi_from_geojson(path_or_dict) -> "object":
    e = ee()
    gj = path_or_dict
    if isinstance(path_or_dict, str):
        with open(path_or_dict, "r", encoding="utf-8") as f:
            gj = json.load(f)
    if gj.get("type") == "FeatureCollection":
        return e.FeatureCollection(gj).geometry().dissolve(maxError=1)
    if gj.get("type") == "Feature":
        return e.Geometry(gj["geometry"])
    return e.Geometry(gj)


def aoi_from_bbox(xmin: float, ymin: float, xmax: float, ymax: float):
    return ee().Geometry.Rectangle([xmin, ymin, xmax, ymax])


# ------------------------------------------------------------------------------------------ collections
S2_BANDS = {"B2": "blue", "B3": "green", "B4": "red", "B5": "rededge", "B6": "rededge2", "B7": "rededge3",
            "B8": "nir", "B8A": "nir2", "B11": "swir1", "B12": "swir2"}
L89_BANDS = {"SR_B2": "blue", "SR_B3": "green", "SR_B4": "red", "SR_B5": "nir", "SR_B6": "swir1",
             "SR_B7": "swir2", "ST_B10": "tir"}
L57_BANDS = {"SR_B1": "blue", "SR_B2": "green", "SR_B3": "red", "SR_B4": "nir", "SR_B5": "swir1",
             "SR_B7": "swir2", "ST_B6": "tir"}


def sentinel2(aoi, start: str, end: str, cloud_clear: float = 0.6):
    """Sentinel-2 SR harmonised, cloud-masked with Cloud Score+ (cs_cdf >= cloud_clear), reflectance 0-1."""
    e = ee()
    cs = e.ImageCollection("GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED")
    col = (e.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filterBounds(aoi).filterDate(start, end)
           .linkCollection(cs, ["cs_cdf"]))

    def prep(img):
        m = img.select("cs_cdf").gte(cloud_clear)
        return (img.select(list(S2_BANDS)).divide(10000).rename(list(S2_BANDS.values()))
                .updateMask(m).copyProperties(img, ["system:time_start"]))

    return col.map(prep)


def landsat(aoi, start: str, end: str):
    """Landsat 5/7/8/9 Collection 2 L2 merged, QA-masked, generic band names, reflectance 0-1, tir in Kelvin."""
    e = ee()

    def prep(bandmap):
        def _f(img):
            qa = img.select("QA_PIXEL")
            mask = qa.bitwiseAnd(0b11111).eq(0)  # fill, dilated cloud, cirrus, cloud, shadow
            opt = img.select([b for b in bandmap if b.startswith("SR_")]).multiply(2.75e-05).add(-0.2)
            th = img.select([b for b in bandmap if b.startswith("ST_")]).multiply(0.00341802).add(149.0)
            out = opt.addBands(th).rename(list(bandmap.values()))
            return out.updateMask(mask).copyProperties(img, ["system:time_start"])
        return _f

    def get(cid, bm):
        return e.ImageCollection(cid).filterBounds(aoi).filterDate(start, end).map(prep(bm))

    return (get("LANDSAT/LC09/C02/T1_L2", L89_BANDS).merge(get("LANDSAT/LC08/C02/T1_L2", L89_BANDS))
            .merge(get("LANDSAT/LE07/C02/T1_L2", L57_BANDS)).merge(get("LANDSAT/LT05/C02/T1_L2", L57_BANDS)))


def collection(sensor: str, aoi, start: str, end: str):
    return sentinel2(aoi, start, end) if sensor.lower().startswith("s") else landsat(aoi, start, end)


def composite(sensor: str, aoi, start: str, end: str):
    return collection(sensor, aoi, start, end).median().clip(aoi)


def add_indices(img, keys: Iterable[str]):
    """Server-side version of the local index library (same formulas)."""
    e = ee()
    names = img.bandNames()
    out = img
    for k in keys:
        spec = ix.INDICES[k]
        bmap = {b: img.select(b) for b in spec.bands}
        out = out.addBands(img.expression(spec.ee_expression, bmap).rename(k).toFloat())
    return out


def supported_indices(sensor: str) -> List[str]:
    bands = set((S2_BANDS if sensor.lower().startswith("s") else L89_BANDS).values())
    return [i.key for i in ix.available_indices(bands)]


# ------------------------------------------------------------------------------------------ analyses
def index_time_series(aoi, sensor: str, index: str, years: Sequence[int], months=(1, 12),
                      scale: int = 30) -> List[Dict]:
    """Annual (or seasonal) median of an index averaged over the AOI."""
    e = ee()
    rows = []
    for y in years:
        start = f"{y}-{months[0]:02d}-01"
        end_m = months[1] + 1
        end = f"{y + 1}-01-01" if end_m > 12 else f"{y}-{end_m:02d}-01"
        img = add_indices(composite(sensor, aoi, start, end), [index]).select(index)
        stats = img.reduceRegion(e.Reducer.mean().combine(e.Reducer.percentile([10, 90]), sharedInputs=True),
                                 aoi, scale, maxPixels=1e13, bestEffort=True).getInfo()
        rows.append({"year": y, **{k.replace(f"{index}_", ""): v for k, v in stats.items()}})
    return rows


def dynamic_world(aoi, start: str, end: str):
    """Google Dynamic World 10 m LULC (mode label over the period)."""
    e = ee()
    return (e.ImageCollection("GOOGLE/DYNAMICWORLD/V1").filterBounds(aoi).filterDate(start, end)
            .select("label").mode().clip(aoi))


def class_area_ha(classimg, aoi, scale: int = 10, names: Sequence[str] = DW_CLASSES) -> Dict[str, float]:
    e = ee()
    area = e.Image.pixelArea().divide(1e4).addBands(classimg.rename("cls"))
    res = area.reduceRegion(e.Reducer.sum().group(groupField=1, groupName="cls"), aoi, scale,
                            maxPixels=1e13, bestEffort=True).getInfo()
    out = {n: 0.0 for n in names}
    for g in res.get("groups", []):
        c = int(g["cls"])
        if 0 <= c < len(names):
            out[names[c]] = g["sum"]
    return out


def lulc_change_dynamic_world(aoi, year1: int, year2: int, scale: int = 10) -> Dict:
    """Two-date LULC change from Dynamic World, including a from-to transition matrix (ha)."""
    e = ee()
    a = dynamic_world(aoi, f"{year1}-01-01", f"{year1 + 1}-01-01")
    b = dynamic_world(aoi, f"{year2}-01-01", f"{year2 + 1}-01-01")
    trans = a.multiply(10).add(b).rename("t")
    res = e.Image.pixelArea().divide(1e4).addBands(trans).reduceRegion(
        e.Reducer.sum().group(groupField=1, groupName="t"), aoi, scale, maxPixels=1e13, bestEffort=True).getInfo()
    matrix = {f: {t: 0.0 for t in DW_CLASSES} for f in DW_CLASSES}
    for g in res.get("groups", []):
        f, t = divmod(int(g["t"]), 10)
        if f < len(DW_CLASSES) and t < len(DW_CLASSES):
            matrix[DW_CLASSES[f]][DW_CLASSES[t]] = g["sum"]
    return {"year1": year1, "year2": year2, "area_ha_1": class_area_ha(a, aoi, scale),
            "area_ha_2": class_area_ha(b, aoi, scale), "transition_ha": matrix,
            "image1": a, "image2": b}


def ghsl_built_series(aoi, epochs: Sequence[int] = (1975, 1990, 2000, 2010, 2020, 2025)) -> List[Dict]:
    """Long-term urban growth from JRC GHSL P2023A built-up surface (100 m, 1975-2030 in 5-yr steps)."""
    e = ee()
    rows = []
    for y in epochs:
        img = e.Image(f"JRC/GHSL/P2023A/GHS_BUILT_S/{y}").select("built_surface")
        v = img.reduceRegion(e.Reducer.sum(), aoi, 100, maxPixels=1e13, bestEffort=True).getInfo()
        rows.append({"year": y, "built_up_ha": (v.get("built_surface") or 0) / 1e4})
    return rows


def builtup_mask_index(aoi, sensor: str, start: str, end: str, ndbi_t: float = 0.0, ndvi_t: float = 0.2,
                       mndwi_t: float = 0.0):
    """Index-rule built-up mask (NDBI>t, NDVI<t, not water) for any year since 1984 (Landsat) / 2017 (S2)."""
    img = add_indices(composite(sensor, aoi, start, end), ["NDBI", "NDVI", "MNDWI"])
    return (img.select("NDBI").gt(ndbi_t).And(img.select("NDVI").lt(ndvi_t))
            .And(img.select("MNDWI").lt(mndwi_t)).rename("built").selfMask())


def mine_mask_index(aoi, sensor: str, start: str, end: str, bsi_t: float = 0.1, ndvi_t: float = 0.2):
    img = add_indices(composite(sensor, aoi, start, end), ["BSI", "NDVI"])
    return img.select("BSI").gt(bsi_t).And(img.select("NDVI").lt(ndvi_t)).rename("disturbed").selfMask()


def mask_area_series(aoi, sensor: str, years: Sequence[int], kind: str = "urban", scale: int = 30,
                     **thresholds) -> List[Dict]:
    """Annual built-up (urban sprawl) or disturbed-land (mine sprawl) area, computed on Earth Engine."""
    e = ee()
    rows = []
    for y in years:
        fn = builtup_mask_index if kind == "urban" else mine_mask_index
        m = fn(aoi, sensor, f"{y}-01-01", f"{y + 1}-01-01", **thresholds)
        v = e.Image.pixelArea().divide(1e4).updateMask(m).reduceRegion(
            e.Reducer.sum(), aoi, scale, maxPixels=1e13, bestEffort=True).getInfo()
        rows.append({"year": y, "area_ha": v.get("area") or 0.0})
    return rows


def random_forest(aoi, sensor: str, start: str, end: str, training_geojson: str, class_property: str = "class",
                  index_keys: Sequence[str] = ("NDVI", "NDBI", "MNDWI", "BSI"), n_trees: int = 200,
                  scale: int = 10) -> Dict:
    """Supervised RF classification on Earth Engine with a 70/30 accuracy assessment."""
    e = ee()
    with open(training_geojson, "r", encoding="utf-8") as f:
        fc = e.FeatureCollection(json.load(f))
    img = add_indices(composite(sensor, aoi, start, end), index_keys)
    samples = img.sampleRegions(collection=fc, properties=[class_property], scale=scale, tileScale=4).randomColumn()
    train = samples.filter(e.Filter.lt("random", 0.7))
    test = samples.filter(e.Filter.gte("random", 0.7))
    clf = e.Classifier.smileRandomForest(n_trees).train(train, class_property, img.bandNames())
    classified = img.classify(clf).rename("class")
    cm = test.classify(clf).errorMatrix(class_property, "classification")
    return {"image": classified, "overall_accuracy": cm.accuracy().getInfo(), "kappa": cm.kappa().getInfo(),
            "confusion_matrix": cm.getInfo()}


# ------------------------------------------------------------------------------------------ outputs
def download_geotiff(img, aoi, path: str, scale: int = 30, crs: str = "EPSG:4326") -> str:
    """Direct download for small results (Earth Engine limit ~48 MB per request). Use export_drive for more."""
    import urllib.request
    url = img.getDownloadURL({"region": aoi, "scale": scale, "crs": crs, "format": "GEO_TIFF"})
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    urllib.request.urlretrieve(url, path)
    return path


def thumbnail_png(img, aoi, path: str, vis: Dict, dimensions: int = 1024) -> str:
    import urllib.request
    url = img.getThumbURL({"region": aoi, "dimensions": dimensions, "format": "png", **vis})
    urllib.request.urlretrieve(url, path)
    return path


def export_drive(img, aoi, description: str, folder: str = "MapsMonitoringPro", scale: int = 10,
                 crs: str = "EPSG:4326"):
    e = ee()
    task = e.batch.Export.image.toDrive(image=img, description=description, folder=folder, region=aoi,
                                        scale=scale, crs=crs, maxPixels=1e13, fileFormat="GeoTIFF")
    task.start()
    return task


def task_status(task) -> Dict:
    return task.status()


def code_editor_script(index_keys: Sequence[str], sensor: str = "S2") -> str:
    """JavaScript snippet the user can paste into code.earthengine.google.com to reproduce an index map."""
    lines = ["// Generated by MapsMonitoring Pro", "var aoi = geometry; // draw or import your AOI",
             "var s2 = ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED').filterBounds(aoi)",
             "  .filterDate('2024-01-01', '2025-01-01')",
             "  .linkCollection(ee.ImageCollection('GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED'), ['cs_cdf'])",
             "  .map(function(i){return i.updateMask(i.select('cs_cdf').gte(0.6))",
             "    .select(['B2','B3','B4','B5','B8','B11','B12']).divide(10000)",
             "    .rename(['blue','green','red','rededge','nir','swir1','swir2']);});",
             "var img = s2.median().clip(aoi);"]
    for k in index_keys:
        spec = ix.INDICES[k]
        expr = spec.ee_expression.replace("**", "**")
        bm = ", ".join(f"'{b}': img.select('{b}')" for b in spec.bands)
        lines.append(f"var {k} = img.expression('{expr}', {{{bm}}}).rename('{k}');")
        lines.append(f"Map.addLayer({k}, {{min: {spec.vmin}, max: {spec.vmax}, "
                     f"palette: ['d7191c','fdae61','ffffbf','a6d96a','1a9641']}}, '{k}');")
    lines.append("Map.centerObject(aoi);")
    return "\n".join(lines)
