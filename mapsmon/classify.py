"""Land-use / land-cover classification: index rules, unsupervised K-means, supervised Random Forest."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

from . import indices as ix

# Standard class scheme used across the app (0 = no data)
CLASSES: Dict[int, Tuple[str, str]] = {
    1: ("Water", "#0ea5e9"),
    2: ("Dense vegetation", "#15803d"),
    3: ("Sparse vegetation / grass", "#a3e635"),
    4: ("Built-up / urban", "#ef4444"),
    5: ("Bare soil", "#fbbf24"),
    6: ("Mine / quarry / tailings", "#7c3aed"),
}


def class_colormap(classes: Mapping[int, Tuple[str, str]] = CLASSES) -> Dict[int, Tuple[int, int, int, int]]:
    cmap = {0: (0, 0, 0, 0)}
    for k, (_, hexc) in classes.items():
        h = hexc.lstrip("#")
        cmap[k] = (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)
    return cmap


@dataclass
class RuleThresholds:
    water_mndwi: float = 0.0
    water_ndwi: float = 0.0
    dense_veg_ndvi: float = 0.5
    veg_ndvi: float = 0.25
    builtup_ndbi: float = 0.0
    builtup_bu: float = -0.1
    builtup_bsi_max: float = 0.15
    bare_bsi: float = 0.05
    mine_ior: float = 2.2
    mine_bsi: float = 0.15


def rule_classify(bands: Mapping[str, np.ndarray], t: RuleThresholds = RuleThresholds(),
                  mine_mask: Optional[np.ndarray] = None) -> np.ndarray:
    """Transparent index-threshold classifier. Works with whatever bands exist.

    With SWIR (Sentinel-2 / Landsat): water via MNDWI, vegetation via NDVI, built-up via NDBI/BU,
    bare soil via BSI, mine via BSI + iron-oxide ratio (or a supplied mine-lease mask).
    With only RGB(+NIR) (drone): water/vegetation/bare split with the RGB indices.
    """
    have = set(k for k, v in bands.items() if v is not None)
    shape = next(iter(bands.values())).shape
    out = np.zeros(shape, dtype="uint8")
    valid = np.ones(shape, bool)
    for v in bands.values():
        valid &= np.isfinite(v)

    def idx(k):
        return ix.compute(k, bands) if set(ix.INDICES[k].bands) <= have else None

    ndvi = idx("NDVI")
    if ndvi is None:
        ndvi = idx("ExGR")
        veg_t, dense_t = 0.0, 0.2
    else:
        veg_t, dense_t = t.veg_ndvi, t.dense_veg_ndvi
    mndwi = idx("MNDWI")
    ndwi = idx("NDWI")
    ndbi = idx("NDBI")
    bu = idx("BU")
    bsi = idx("BSI")
    ior = idx("IOR")

    # start with bare soil, then overwrite in priority order
    out[valid] = 5
    if ndbi is not None:
        built = (ndbi > t.builtup_ndbi) & (bu > t.builtup_bu) if bu is not None else ndbi > t.builtup_ndbi
        if bsi is not None:  # very bright bare soil also has high NDBI; keep it out of built-up
            built &= bsi < t.builtup_bsi_max
        out[valid & built] = 4
    if bsi is not None:
        bare = bsi > t.bare_bsi
        out[valid & bare & (out != 4)] = 5
        mine = (bsi > t.mine_bsi) & ((ior > t.mine_ior) if ior is not None else True)
        if mine_mask is not None:
            mine = mine & mine_mask.astype(bool) | (mine_mask.astype(bool) & (bsi > t.bare_bsi))
        out[valid & mine] = 6
    elif mine_mask is not None:
        out[valid & mine_mask.astype(bool) & (out == 5)] = 6
    if ndvi is not None:
        out[valid & (ndvi > veg_t)] = 3
        out[valid & (ndvi > dense_t)] = 2
    w = mndwi if mndwi is not None else ndwi
    if w is not None:
        thr = t.water_mndwi if mndwi is not None else t.water_ndwi
        out[valid & (w > thr)] = 1
    return out


def _stack(features: Mapping[str, np.ndarray]) -> Tuple[np.ndarray, np.ndarray, List[str]]:
    names = list(features)
    arr = np.stack([features[n] for n in names], axis=-1).astype("float32")
    flat = arr.reshape(-1, arr.shape[-1])
    valid = np.all(np.isfinite(flat), axis=1)
    return flat, valid, names


def build_features(bands: Mapping[str, np.ndarray], extra_indices: Sequence[str] = ("NDVI", "NDBI", "MNDWI", "BSI")
                   ) -> Dict[str, np.ndarray]:
    feats = {k: v for k, v in bands.items() if v is not None}
    for k in extra_indices:
        if k in ix.INDICES and set(ix.INDICES[k].bands) <= set(feats):
            feats[k] = ix.compute(k, bands)
    return feats


def kmeans_classify(features: Mapping[str, np.ndarray], n_classes: int = 6, sample: int = 200_000,
                    seed: int = 0) -> np.ndarray:
    """Unsupervised clustering. Returns cluster ids 1..n (0 = nodata); user labels clusters afterwards."""
    from sklearn.cluster import MiniBatchKMeans
    flat, valid, _ = _stack(features)
    shape = next(iter(features.values())).shape
    rng = np.random.default_rng(seed)
    idx = np.flatnonzero(valid)
    if idx.size == 0:
        return np.zeros(shape, "uint8")
    fit_idx = rng.choice(idx, size=min(sample, idx.size), replace=False)
    mu = flat[fit_idx].mean(0)
    sd = flat[fit_idx].std(0) + 1e-9
    km = MiniBatchKMeans(n_clusters=n_classes, random_state=seed, n_init=3, batch_size=4096)
    km.fit((flat[fit_idx] - mu) / sd)
    out = np.zeros(flat.shape[0], "uint8")
    out[valid] = km.predict((flat[valid] - mu) / sd) + 1
    return out.reshape(shape)


def rasterize_training(geojson_path: str, profile: dict, class_field: str = "class") -> np.ndarray:
    """Burn training polygons/points (GeoJSON, any CRS declared or EPSG:4326) onto the raster grid."""
    from rasterio.features import rasterize
    from rasterio.warp import transform_geom
    with open(geojson_path, "r", encoding="utf-8") as f:
        gj = json.load(f)
    src_crs = "EPSG:4326"
    crs_name = (gj.get("crs") or {}).get("properties", {}).get("name")
    if crs_name:
        src_crs = crs_name.replace("urn:ogc:def:crs:", "").replace("::", ":")
        if src_crs.upper() in ("OGC:1.3:CRS84", "OGC:CRS84"):
            src_crs = "EPSG:4326"
    shapes = []
    for feat in gj.get("features", []):
        val = feat.get("properties", {}).get(class_field)
        if val is None:
            continue
        geom = feat["geometry"]
        if profile.get("crs") is not None and str(profile["crs"]) != src_crs:
            geom = transform_geom(src_crs, profile["crs"], geom)
        shapes.append((geom, int(val)))
    return rasterize(shapes, out_shape=(profile["height"], profile["width"]), transform=profile["transform"],
                     fill=0, dtype="uint8", all_touched=True)


def random_forest_classify(features: Mapping[str, np.ndarray], labels: np.ndarray, n_trees: int = 200,
                           max_samples_per_class: int = 20_000, seed: int = 0
                           ) -> Tuple[np.ndarray, dict]:
    """Supervised Random Forest. ``labels`` is a raster of class ids (0 = unlabelled).

    Returns the class map and an accuracy report (hold-out 30 %: overall accuracy, kappa,
    confusion matrix, per-class producer/user accuracy, feature importance).
    """
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import cohen_kappa_score, confusion_matrix
    from sklearn.model_selection import train_test_split

    flat, valid, names = _stack(features)
    shape = next(iter(features.values())).shape
    y = labels.reshape(-1)
    lab = valid & (y > 0)
    rng = np.random.default_rng(seed)
    sel = []
    for c in np.unique(y[lab]):
        ids = np.flatnonzero(lab & (y == c))
        if ids.size > max_samples_per_class:
            ids = rng.choice(ids, max_samples_per_class, replace=False)
        sel.append(ids)
    if not sel:
        raise ValueError("No training pixels overlap the image.")
    sel = np.concatenate(sel)
    X, Y = flat[sel], y[sel]
    strat = Y if np.min(np.bincount(Y)[np.unique(Y)]) >= 2 else None
    Xtr, Xte, Ytr, Yte = train_test_split(X, Y, test_size=0.3, random_state=seed, stratify=strat)
    rf = RandomForestClassifier(n_estimators=n_trees, n_jobs=-1, random_state=seed, oob_score=False)
    rf.fit(Xtr, Ytr)
    pred = rf.predict(Xte)
    classes = sorted(np.unique(Y).tolist())
    cm = confusion_matrix(Yte, pred, labels=classes)
    with np.errstate(divide="ignore", invalid="ignore"):
        producer = np.diag(cm) / cm.sum(1)
        user = np.diag(cm) / cm.sum(0)
    report = {
        "overall_accuracy": float(np.trace(cm) / cm.sum()) if cm.sum() else float("nan"),
        "kappa": float(cohen_kappa_score(Yte, pred)),
        "classes": classes,
        "confusion_matrix": cm.tolist(),
        "producer_accuracy": {int(c): float(v) for c, v in zip(classes, producer)},
        "user_accuracy": {int(c): float(v) for c, v in zip(classes, user)},
        "feature_importance": dict(sorted(zip(names, rf.feature_importances_.round(4).tolist()),
                                          key=lambda kv: -kv[1])),
        "n_train": int(len(Ytr)), "n_test": int(len(Yte)),
    }
    out = np.zeros(flat.shape[0], "uint8")
    vi = np.flatnonzero(valid)
    for s in range(0, vi.size, 1_000_000):  # chunked predict keeps memory flat on big rasters
        part = vi[s:s + 1_000_000]
        out[part] = rf.predict(flat[part])
    return out.reshape(shape), report


def majority_filter(classmap: np.ndarray, size: int = 3) -> np.ndarray:
    """Remove salt-and-pepper noise (moving-window mode filter, fast per-class counting)."""
    from scipy import ndimage
    if size <= 1:
        return classmap
    classes = [c for c in np.unique(classmap) if c > 0]
    if not classes:
        return classmap
    counts = np.stack([ndimage.uniform_filter((classmap == c).astype("float32"), size=size, mode="nearest")
                       for c in classes])
    out = np.asarray(classes, dtype=classmap.dtype)[counts.argmax(0)]
    out[classmap == 0] = 0
    return out
