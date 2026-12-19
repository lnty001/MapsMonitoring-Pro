"""Multi-date change detection: class areas, transition matrices, index differencing."""
from __future__ import annotations

from typing import Dict, List, Mapping, Optional, Sequence

import numpy as np

from .classify import CLASSES


def class_areas(classmap: np.ndarray, pixel_area_m2: float,
                classes: Mapping[int, tuple] = CLASSES) -> Dict[str, float]:
    """Area per class in hectares."""
    counts = np.bincount(classmap.reshape(-1).astype(int), minlength=max(classes) + 1)
    return {classes[k][0]: float(counts[k] * pixel_area_m2 / 1e4) for k in classes}


def area_table(classmaps: Sequence[np.ndarray], labels: Sequence[str], pixel_area_m2: float,
               classes: Mapping[int, tuple] = CLASSES) -> List[dict]:
    rows = []
    for cm, lab in zip(classmaps, labels):
        a = class_areas(cm, pixel_area_m2, classes)
        tot = sum(a.values()) or 1.0
        rows.append({"label": lab, **{k: round(v, 3) for k, v in a.items()},
                     **{f"{k} %": round(100 * v / tot, 2) for k, v in a.items()}})
    return rows


def transition_matrix(before: np.ndarray, after: np.ndarray, pixel_area_m2: float,
                      classes: Mapping[int, tuple] = CLASSES) -> Dict[str, Dict[str, float]]:
    """From-to matrix in hectares (rows = before, columns = after)."""
    n = max(classes) + 1
    valid = (before > 0) & (after > 0)
    code = before[valid].astype(int) * n + after[valid].astype(int)
    counts = np.bincount(code, minlength=n * n).reshape(n, n)
    return {classes[i][0]: {classes[j][0]: float(counts[i, j] * pixel_area_m2 / 1e4) for j in classes}
            for i in classes}


def change_map(before: np.ndarray, after: np.ndarray, n: int = 10) -> np.ndarray:
    """Encode transitions as before*10 + after (e.g. 24 = vegetation -> built-up). 0 = no change / nodata."""
    out = before.astype("int16") * n + after.astype("int16")
    out[(before == after) | (before == 0) | (after == 0)] = 0
    return out


def gain_loss(before: np.ndarray, after: np.ndarray, cls: int, pixel_area_m2: float) -> dict:
    b = before == cls
    a = after == cls
    valid = (before > 0) & (after > 0)
    gain = valid & a & ~b
    loss = valid & b & ~a
    return {"gain_ha": float(gain.sum() * pixel_area_m2 / 1e4),
            "loss_ha": float(loss.sum() * pixel_area_m2 / 1e4),
            "net_ha": float((gain.sum() - loss.sum()) * pixel_area_m2 / 1e4),
            "persist_ha": float((valid & a & b).sum() * pixel_area_m2 / 1e4)}


def index_difference(before: np.ndarray, after: np.ndarray, threshold: Optional[float] = None,
                     k_sigma: float = 1.5) -> dict:
    """dIndex = after - before. Threshold defaults to mean +/- k*std (classic image differencing)."""
    d = after.astype("float32") - before.astype("float32")
    fin = np.isfinite(d)
    mu = float(np.nanmean(d)) if fin.any() else 0.0
    sd = float(np.nanstd(d)) if fin.any() else 0.0
    thr = threshold if threshold is not None else k_sigma * sd
    inc = fin & (d > mu + thr if threshold is None else d > thr)
    dec = fin & (d < mu - thr if threshold is None else d < -thr)
    cls = np.zeros(d.shape, "uint8")
    cls[fin] = 2
    cls[dec] = 1
    cls[inc] = 3
    return {"diff": d, "classes": cls, "mean": mu, "std": sd, "threshold": float(thr),
            "decrease_px": int(dec.sum()), "increase_px": int(inc.sum())}


def time_series_stats(arrays: Sequence[np.ndarray], labels: Sequence[str],
                      mask: Optional[np.ndarray] = None) -> List[dict]:
    rows = []
    for a, lab in zip(arrays, labels):
        v = a[mask] if mask is not None else a
        v = v[np.isfinite(v)]
        rows.append({"label": lab, "mean": float(v.mean()) if v.size else float("nan"),
                     "median": float(np.median(v)) if v.size else float("nan"),
                     "p10": float(np.percentile(v, 10)) if v.size else float("nan"),
                     "p90": float(np.percentile(v, 90)) if v.size else float("nan"),
                     "n": int(v.size)})
    return rows
