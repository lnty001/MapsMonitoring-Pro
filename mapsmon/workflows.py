"""One-call workflows used by the GUI and the command line.

Each workflow writes GeoTIFFs into an output folder and returns report sections
(maps, charts and tables) ready for :class:`mapsmon.report.Report`.
"""
from __future__ import annotations

import json
import math
import os
from typing import Callable, Dict, List, Optional, Sequence

import numpy as np

from . import change, classify, indices as ix, mine, report, sprawl
from .raster import Scene, align_scene_bands, write_raster, pixel_area_m2

Log = Callable[[str], None]


def _noop(msg: str) -> None:  # pragma: no cover
    pass


ALL_BANDS = ["coastal", "blue", "green", "red", "rededge", "nir", "swir1", "swir2", "tir"]


# Largest working grid (pixels per band) analysed in memory. A full Sentinel-2 tile at 10 m is 120 Mpx per
# band; read as float32 for 9 bands x 2 dates that is ~9 GB and the app runs out of memory. Above this
# limit the downsampling factor is raised automatically (GeoTIFF index files stay full resolution).
MAX_WORK_PIXELS = 16_000_000


def safe_factor(scene: Scene, factor: int = 1, log: Log = _noop, max_pixels: int = MAX_WORK_PIXELS) -> int:
    """Smallest factor >= ``factor`` that keeps the working grid under ``max_pixels``."""
    factor = max(int(factor or 1), 1)
    info = scene.info()
    w, h = info["width"], info["height"]
    need = max(math.ceil(math.sqrt(w * h / max_pixels)), 1)
    if need > factor:
        log(f"{scene.label} is {w:,} x {h:,} px - too large to analyse at full resolution in memory. "
            f"Using downsampling {need} ({w // need:,} x {h // need:,} px). Clip to your study area "
            "(Stack bands > Clip) to keep full detail.")
        return need
    return factor


def load_stack(scenes: Sequence[Scene], factor: int = 1, log: Log = _noop):
    """Read every scene onto the grid of the first one (handles different sensors, dates, resolutions)."""
    ref = scenes[0]
    factor = safe_factor(ref, factor, log)
    prof = ref.profile(factor)
    stack = [ref.read_bands(ALL_BANDS, factor=factor)]
    log(f"Reference grid: {prof['width']} x {prof['height']} px from {ref.label}")
    for s in scenes[1:]:
        log(f"Aligning {s.label} to reference grid...")
        stack.append(align_scene_bands(s, prof, ALL_BANDS))
    area = pixel_area_m2(prof.get("crs"), prof["transform"],
                         (prof["transform"].c, prof["transform"].f + prof["transform"].e * prof["height"],
                          prof["transform"].c + prof["transform"].a * prof["width"], prof["transform"].f))
    return stack, prof, area


def _aoi_mask(geojson: Optional[str], prof: dict) -> Optional[np.ndarray]:
    if not geojson:
        return None
    from rasterio.features import geometry_mask
    from rasterio.warp import transform_geom
    with open(geojson, "r", encoding="utf-8") as f:
        gj = json.load(f)
    feats = gj["features"] if gj.get("type") == "FeatureCollection" else [gj if gj.get("type") == "Feature"
                                                                          else {"geometry": gj}]
    geoms = []
    for ft in feats:
        g = ft["geometry"]
        if prof.get("crs") is not None:
            g = transform_geom("EPSG:4326", prof["crs"], g)
        geoms.append(g)
    return geometry_mask(geoms, out_shape=(prof["height"], prof["width"]), transform=prof["transform"],
                         invert=True)


# --------------------------------------------------------------------------------------------- indices
def run_indices(scene: Scene, keys: Sequence[str], outdir: str, factor: int = 1, full_res_files: bool = True,
                log: Log = _noop) -> report.Section:
    os.makedirs(outdir, exist_ok=True)
    sec = report.Section("Spectral indices", f"Indices computed for {scene.label} ({scene.preset}).")
    factor = safe_factor(scene, factor, log)
    bands = scene.read_bands(ALL_BANDS, factor=factor)
    prof = scene.profile(factor)
    rows = []
    if {"red", "green", "blue"} <= set(bands):
        sec.figures.append(report.rgb_preview(bands, f"{scene.label} - true colour", prof))
    for k in keys:
        spec = ix.INDICES[k]
        if not set(spec.bands) <= set(bands):
            log(f"Skipping {k}: needs {spec.bands}")
            continue
        log(f"Computing {k}...")
        arr = spec.compute(bands)
        out = os.path.join(outdir, f"{scene.label}_{k}.tif")
        if full_res_files and factor > 1:
            scene.index_to_file(k, out)
        else:
            write_raster(out, arr, prof, dtype="float32", descriptions=[k])
        v = arr[np.isfinite(arr)]
        rows.append({"index": k, "name": spec.name, "category": spec.category,
                     "mean": float(v.mean()) if v.size else float("nan"),
                     "min": float(v.min()) if v.size else float("nan"),
                     "max": float(v.max()) if v.size else float("nan"), "file": os.path.basename(out)})
        sec.figures.append(report.index_map(arr, f"{scene.label} - {k}", prof, spec.cmap, spec.vmin, spec.vmax,
                                            spec.name))
    sec.tables.append(("Index statistics", rows))
    sec.tables.append(("Index formulas", [{"index": k, "formula": ix.INDICES[k].ee_expression,
                                           "reference": ix.INDICES[k].reference} for k in keys
                                          if k in ix.INDICES]))
    return sec


# --------------------------------------------------------------------------------------------- LULC
def run_lulc(scenes: Sequence[Scene], outdir: str, method: str = "rules", factor: int = 1,
             training_geojson: Optional[str] = None, class_field: str = "class", smooth: int = 3,
             aoi_geojson: Optional[str] = None, log: Log = _noop):
    """Classify every date, then compute areas, transitions and change maps."""
    os.makedirs(outdir, exist_ok=True)
    stack, prof, px_area = load_stack(scenes, factor, log)
    aoi = _aoi_mask(aoi_geojson, prof)
    labels = [s.label for s in scenes]
    maps, sections = [], []
    acc_rows = []
    for s, bands in zip(scenes, stack):
        log(f"Classifying {s.label} ({method})...")
        if method == "rules":
            cm = classify.rule_classify(bands)
        elif method == "kmeans":
            cm = classify.kmeans_classify(classify.build_features(bands))
        elif method == "random_forest":
            if not training_geojson:
                raise ValueError("Random Forest needs a training GeoJSON with a class field.")
            feats = classify.build_features(bands)
            lab = classify.rasterize_training(training_geojson, prof, class_field)
            cm, acc = classify.random_forest_classify(feats, lab)
            acc_rows.append({"date": s.label, "overall_accuracy": acc["overall_accuracy"], "kappa": acc["kappa"],
                             "n_train": acc["n_train"], "n_test": acc["n_test"]})
        else:
            raise ValueError(method)
        if smooth and smooth > 1:
            cm = classify.majority_filter(cm, smooth)
        if aoi is not None:
            cm[~aoi] = 0
        maps.append(cm)
        write_raster(os.path.join(outdir, f"{s.label}_LULC.tif"), cm, prof, dtype="uint8",
                     colormap=classify.class_colormap())
    sec = report.Section("Land use / land cover",
                         f"Classification method: {method}. Classes follow the MapsMonitoring Pro scheme "
                         "(water, dense vegetation, sparse vegetation, built-up, bare soil, mine/quarry).")
    for cm, lab in zip(maps, labels):
        sec.figures.append(report.class_map(cm, f"LULC {lab}", prof))
    areas = change.area_table(maps, labels, px_area)
    sec.tables.append(("Area per class (ha and %)", areas))
    if acc_rows:
        sec.tables.append(("Classification accuracy (30% hold-out)", acc_rows))
    names = [v[0] for v in classify.CLASSES.values()]
    sec.figures.append(report.bar_chart(areas, "label", names, "Area per class",
                                        colors=[v[1] for v in classify.CLASSES.values()]))
    sections.append(sec)
    if len(maps) > 1:
        ch = report.Section("Change detection", f"Changes between {labels[0]} and {labels[-1]}.")
        tm = change.transition_matrix(maps[0], maps[-1], px_area)
        ch.figures.append(report.transition_heatmap(tm, f"Transitions {labels[0]} to {labels[-1]} (ha)"))
        ch.tables.append(("Transition matrix (ha), rows = from, columns = to",
                          [{"from \\ to": k, **{kk: round(vv, 2) for kk, vv in v.items()}} for k, v in tm.items()]))
        gl = [{"class": classify.CLASSES[c][0], **change.gain_loss(maps[0], maps[-1], c, px_area)}
              for c in classify.CLASSES]
        ch.tables.append(("Gains and losses (ha)", gl))
        cmap = change.change_map(maps[0], maps[-1])
        write_raster(os.path.join(outdir, f"change_{labels[0]}_{labels[-1]}.tif"), cmap, prof, dtype="int16")
        sections.append(ch)
    return {"maps": maps, "profile": prof, "pixel_area_m2": px_area, "sections": sections, "stack": stack}


# --------------------------------------------------------------------------------------------- urban
def run_urban_sprawl(scenes: Sequence[Scene], years: Sequence[float], outdir: str, factor: int = 1,
                     population: Optional[Sequence[float]] = None, method: str = "rules",
                     lulc: Optional[dict] = None, centre_xy: Optional[tuple] = None,
                     aoi_geojson: Optional[str] = None, log: Log = _noop) -> dict:
    os.makedirs(outdir, exist_ok=True)
    res = lulc or run_lulc(scenes, outdir, method=method, factor=factor, aoi_geojson=aoi_geojson, log=log)
    prof, px_area = res["profile"], res["pixel_area_m2"]
    masks = [m == 4 for m in res["maps"]]
    centre = None
    if centre_xy:
        inv = ~prof["transform"]
        c, r = inv * centre_xy
        centre = (int(r), int(c))
    log("Computing sprawl metrics...")
    rep = sprawl.sprawl_report(masks, years, px_area, population, centre)
    sec = report.Section(
        "Urban sprawl assessment",
        "Built-up land extracted per date and compared. UEII = urban expansion intensity index (Liu et al. 2002); "
        "Shannon entropy close to 1 indicates dispersed growth (sprawl); growth type uses the Landscape "
        "Expansion Index (infill / edge-expansion / outlying leapfrog).")
    sec.tables.append(("Built-up land per date", rep["dates"]))
    sec.tables.append(("Growth per period", rep["periods"]))
    pal = report.URBAN_STEPS
    base = ix.compute("NDVI", res["stack"][-1]) if "nir" in res["stack"][-1] else np.zeros(masks[0].shape)
    layers = []
    for i in range(len(masks)):
        layers.append(masks[i] if i == 0 else masks[i] & ~np.logical_or.reduce(masks[:i]))
    sec.figures.append(report.overlay_map(base, layers, [f"Built-up {y}" if i == 0 else f"New by {y}"
                                                         for i, y in enumerate(years)],
                                          pal[:len(masks)] if len(masks) <= 5 else pal, "Urban expansion", prof))
    if len(masks) > 1:
        typ, _ = sprawl.growth_typology(masks[-2], masks[-1], px_area)
        write_raster(os.path.join(outdir, "urban_growth_type.tif"), typ, prof, dtype="uint8")
        tmap = {1: ("Infill", "#4daf4a"), 2: ("Edge-expansion", "#ff7f00"), 3: ("Outlying / leapfrog", "#e41a1c")}
        sec.figures.append(report.class_map(typ, f"Growth type {years[-2]}-{years[-1]}", prof, tmap))
    sec.figures.append(report.bar_chart(rep["dates"], "year", ["built_up_ha"], "Built-up area", colors=["#f97316"]))
    res["sprawl"] = rep
    res["sections"] = res["sections"] + [sec]
    return res


# --------------------------------------------------------------------------------------------- mine
def run_mine_monitoring(scenes: Sequence[Scene], years: Sequence[float], outdir: str, factor: int = 1,
                        lease_geojson: Optional[str] = None, bsi_min: float = 0.1, ndvi_max: float = 0.2,
                        log: Log = _noop) -> dict:
    os.makedirs(outdir, exist_ok=True)
    stack, prof, px_area = load_stack(scenes, factor, log)
    lease = _aoi_mask(lease_geojson, prof)
    feet, ndvis = [], []
    for s, b in zip(scenes, stack):
        log(f"Mapping disturbed land for {s.label}...")
        fp = mine.mine_footprint(b, bsi_min=bsi_min, ndvi_max=ndvi_max, lease_mask=lease)
        feet.append(fp)
        ndvis.append(ix.compute("NDVI", b) if "nir" in b else ix.compute("ExGR", b))
        write_raster(os.path.join(outdir, f"{s.label}_mine_footprint.tif"), fp.astype("uint8"), prof, dtype="uint8")
    rep = mine.footprint_change(feet, years, px_area, ndvis)
    sec = report.Section(
        "Mine environment monitoring",
        "Disturbed land = low vegetation with bare-soil (BSI) or iron-oxide (red/blue) signal, plus pit-lake water "
        "inside the lease. Impact rings summarise vegetation condition with distance from the disturbed edge.")
    sec.tables.append(("Disturbed area per date", rep["dates"]))
    sec.tables.append(("Mine expansion and rehabilitation per period", rep["periods"]))
    layers = [feet[i] if i == 0 else feet[i] & ~np.logical_or.reduce(feet[:i]) for i in range(len(feet))]
    pal = report.MINE_STEPS
    sec.figures.append(report.overlay_map(ndvis[-1], layers,
                                          [f"Disturbed {y}" if i == 0 else f"New by {y}" for i, y in enumerate(years)],
                                          pal[:len(feet)] if len(feet) <= 5 else pal, "Mine footprint expansion", prof))
    px = math.sqrt(px_area)
    rings = mine.impact_rings(feet[-1], ndvis[-1], px)
    sec.tables.append((f"Vegetation (NDVI) by distance from the mine, {years[-1]}", rings))
    sec.figures.append(report.bar_chart([r for r in rings], "ring_m", ["mean"], "NDVI with distance from mine",
                                        ylabel="Mean NDVI", colors=["#0d9488"]))
    wq, water = mine.water_quality(stack[-1])
    if wq.get("water_pixels"):
        wq["water_ha"] = wq["water_pixels"] * px_area / 1e4
        sec.tables.append(("Water bodies (pit lakes / ponds / rivers) - turbidity proxies", [wq]))
    # mine indices maps for the latest date
    for k in ("BSI", "IOR", "CMR", "FMR"):
        if set(ix.INDICES[k].bands) <= set(stack[-1]):
            spec = ix.INDICES[k]
            sec.figures.append(report.index_map(spec.compute(stack[-1]), f"{k} {years[-1]}", prof, spec.cmap,
                                                spec.vmin, spec.vmax, spec.name))
    sec.figures.append(report.bar_chart(rep["dates"], "year", ["disturbed_ha"], "Disturbed (mined) area",
                                        colors=["#8b5cf6"]))
    return {"footprints": feet, "profile": prof, "pixel_area_m2": px_area, "mine": rep, "sections": [sec]}


def build_report(sections: List[report.Section], outdir: str, title: str, subtitle: str = "", author: str = "",
                 organisation: str = "", pdf: bool = True, logo: Optional[str] = None) -> Dict[str, str]:
    os.makedirs(outdir, exist_ok=True)
    r = report.Report(title=title, subtitle=subtitle, author=author, organisation=organisation, sections=sections,
                      logo_path=logo)
    out = {"html": r.to_html(os.path.join(outdir, "report.html"))}
    if pdf:
        out["pdf"] = r.to_pdf(os.path.join(outdir, "report.pdf"))
    out["tables"] = r.save_tables(os.path.join(outdir, "tables"))
    return out
