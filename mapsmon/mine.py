"""Mine environment monitoring: footprint, expansion, rehabilitation, impact zones and water quality."""
from __future__ import annotations

from typing import Dict, List, Mapping, Optional, Sequence

import numpy as np
from scipy import ndimage

from . import indices as ix
from .sprawl import landscape_metrics, annual_growth_rate


def mine_footprint(bands: Mapping[str, np.ndarray], bsi_min: float = 0.1, ndvi_max: float = 0.2,
                   ior_min: Optional[float] = 1.4, lease_mask: Optional[np.ndarray] = None,
                   min_patch_px: int = 20, water_as_mine: bool = True) -> np.ndarray:
    """Disturbed-land mask (pits, dumps, tailings, haul roads, pit lakes).

    Rule: low vegetation AND (bare soil OR iron-oxide rich) [+ pit-lake water inside the lease].
    Small speckles below ``min_patch_px`` are removed. Drone RGB data falls back to ExGR/VARI.
    """
    have = set(k for k, v in bands.items() if v is not None)

    def has(k):
        return set(ix.INDICES[k].bands) <= have

    if has("NDVI"):
        lowveg = ix.compute("NDVI", bands) < ndvi_max
    else:
        lowveg = ix.compute("ExGR", bands) < 0
    disturbed = lowveg.copy()
    if has("BSI"):
        disturbed &= ix.compute("BSI", bands) > bsi_min
        if ior_min is not None and has("IOR"):
            disturbed |= lowveg & (ix.compute("IOR", bands) > ior_min)
    elif has("IOR") and ior_min is not None:
        disturbed &= ix.compute("IOR", bands) > ior_min * 0.8
    if lease_mask is not None:
        lease = lease_mask.astype(bool)
        disturbed &= lease
        if water_as_mine and has("MNDWI"):
            disturbed |= lease & (ix.compute("MNDWI", bands) > 0)
    if min_patch_px > 1:
        lab, n = ndimage.label(disturbed)
        if n:
            sizes = np.bincount(lab.reshape(-1))
            keep = sizes >= min_patch_px
            keep[0] = False
            disturbed = keep[lab]
    return disturbed


def footprint_change(masks: Sequence[np.ndarray], years: Sequence[float], pixel_area_m2: float,
                     ndvi_after: Optional[Sequence[np.ndarray]] = None, rehab_ndvi: float = 0.3) -> Dict:
    """Mine sprawl across dates: footprint, expansion, rehabilitation (disturbed -> revegetated)."""
    dates, periods = [], []
    for m, y in zip(masks, years):
        dates.append({"year": y, "disturbed_ha": float(m.sum() * pixel_area_m2 / 1e4),
                      **landscape_metrics(m, pixel_area_m2)})
    for i in range(1, len(masks)):
        a, b = masks[i - 1].astype(bool), masks[i].astype(bool)
        dt = float(years[i]) - float(years[i - 1])
        new = b & ~a
        recovered = a & ~b
        row = {"period": f"{years[i - 1]}-{years[i]}",
               "new_disturbance_ha": float(new.sum() * pixel_area_m2 / 1e4),
               "no_longer_disturbed_ha": float(recovered.sum() * pixel_area_m2 / 1e4),
               "net_change_ha": float((b.sum() - a.sum()) * pixel_area_m2 / 1e4),
               "annual_growth_%": annual_growth_rate(dates[i - 1]["disturbed_ha"], dates[i]["disturbed_ha"], dt),
               "expansion_rate_ha_per_yr": float((b.sum() - a.sum()) * pixel_area_m2 / 1e4 / dt) if dt else float("nan")}
        if ndvi_after is not None:
            nd = ndvi_after[i]
            reveg = recovered & (nd > rehab_ndvi)
            row["rehabilitated_ha"] = float(reveg.sum() * pixel_area_m2 / 1e4)
        periods.append(row)
    return {"dates": dates, "periods": periods}


def impact_rings(footprint: np.ndarray, values: np.ndarray, pixel_size_m: float,
                 ring_edges_m: Sequence[float] = (0, 250, 500, 1000, 2000, 5000)) -> List[dict]:
    """Statistics of an index (e.g. NDVI, NDMI, dust proxies) in distance rings outside the mine.

    A gradient of NDVI rising away from the mine edge is a classic dust / degradation impact signal.
    """
    dist = ndimage.distance_transform_edt(~footprint.astype(bool)) * pixel_size_m
    rows = []
    for lo, hi in zip(ring_edges_m[:-1], ring_edges_m[1:]):
        sel = (dist > lo) & (dist <= hi) & np.isfinite(values)
        v = values[sel]
        rows.append({"ring_m": f"{int(lo)}-{int(hi)}", "mean": float(v.mean()) if v.size else float("nan"),
                     "median": float(np.median(v)) if v.size else float("nan"),
                     "std": float(v.std()) if v.size else float("nan"), "pixels": int(v.size)})
    inside = values[footprint.astype(bool) & np.isfinite(values)]
    rows.insert(0, {"ring_m": "inside footprint", "mean": float(inside.mean()) if inside.size else float("nan"),
                    "median": float(np.median(inside)) if inside.size else float("nan"),
                    "std": float(inside.std()) if inside.size else float("nan"), "pixels": int(inside.size)})
    return rows


def water_quality(bands: Mapping[str, np.ndarray], water_threshold: float = 0.0):
    """Pit lakes / tailings ponds / rivers: water area and turbidity / iron-oxide proxies on water pixels."""
    have = set(k for k, v in bands.items() if v is not None)
    wkey = "MNDWI" if set(ix.INDICES["MNDWI"].bands) <= have else "NDWI"
    water = ix.compute(wkey, bands) > water_threshold
    out = {"water_index": wkey, "water_pixels": int(water.sum())}
    if water.any():
        out["NDTI_mean"] = float(np.nanmean(ix.compute("NDTI", bands)[water]))
        if "blue" in have:
            out["IOR_mean"] = float(np.nanmean(ix.compute("IOR", bands)[water]))
    return out, water
