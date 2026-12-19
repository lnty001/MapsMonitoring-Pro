"""Urban sprawl metrics.

Implements the indicators most used in urban-growth studies:
  * built-up area, absolute and annual (compound) growth rate
  * Urban Expansion Intensity Index (UEII) and Urban Expansion Speed
  * SDG 11.3.1 Land Consumption Rate / Population Growth Rate ratio (LCRPGR)
  * Shannon entropy of built-up density across concentric rings or sectors (sprawl vs compact)
  * landscape metrics: patch count, largest patch index, mean patch size, edge density, PLAND
  * growth typology of new patches with the Landscape Expansion Index (infill / edge / outlying)
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy import ndimage


def area_ha(mask: np.ndarray, pixel_area_m2: float) -> float:
    return float(np.count_nonzero(mask) * pixel_area_m2 / 1e4)


def annual_growth_rate(a1: float, a2: float, years: float) -> float:
    """Compound annual growth rate in %."""
    if a1 <= 0 or years <= 0:
        return float("nan")
    return float(((a2 / a1) ** (1 / years) - 1) * 100)


def ueii(a1: float, a2: float, total_area: float, years: float) -> float:
    """Urban Expansion Intensity Index (% per year). >1.92 very high, 1.05-1.92 high, 0.59-1.05 medium,
    0.28-0.59 slow, <0.28 very slow (Liu et al. 2002 classes)."""
    if total_area <= 0 or years <= 0:
        return float("nan")
    return float((a2 - a1) / (total_area * years) * 100)


def ueii_class(v: float) -> str:
    if not np.isfinite(v):
        return "n/a"
    for lim, name in [(0.28, "very slow"), (0.59, "slow"), (1.05, "medium"), (1.92, "high")]:
        if v < lim:
            return name
    return "very high"


def lcrpgr(a1: float, a2: float, pop1: float, pop2: float, years: float) -> Dict[str, float]:
    """SDG indicator 11.3.1 (UN-Habitat method)."""
    lcr = math.log(a2 / a1) / years if a1 > 0 and a2 > 0 else float("nan")
    pgr = math.log(pop2 / pop1) / years if pop1 > 0 and pop2 > 0 else float("nan")
    ratio = lcr / pgr if pgr and np.isfinite(pgr) else float("nan")
    return {"LCR": lcr, "PGR": pgr, "LCRPGR": ratio,
            "built_up_per_capita_m2_t1": a1 * 1e4 / pop1 if pop1 else float("nan"),
            "built_up_per_capita_m2_t2": a2 * 1e4 / pop2 if pop2 else float("nan")}


def _rings(shape: Tuple[int, int], centre: Optional[Tuple[int, int]], n: int, mode: str) -> np.ndarray:
    rr, cc = np.indices(shape)
    if centre is None:
        centre = (shape[0] / 2, shape[1] / 2)
    if mode == "sectors":
        ang = (np.degrees(np.arctan2(rr - centre[0], cc - centre[1])) + 360) % 360
        return (ang // (360 / n)).astype(int)
    d = np.hypot(rr - centre[0], cc - centre[1])
    return np.minimum((d / (d.max() + 1e-9) * n).astype(int), n - 1)


def shannon_entropy(mask: np.ndarray, n_zones: int = 8, centre: Optional[Tuple[int, int]] = None,
                    mode: str = "rings") -> Dict[str, float]:
    """Shannon entropy of built-up distribution across zones. Normalised value near 1 = dispersed (sprawl),
    near 0 = compact. ``centre`` is (row, col) of the city centre; default image centre."""
    zones = _rings(mask.shape, centre, n_zones, mode)
    counts = np.bincount(zones[mask.astype(bool)], minlength=n_zones).astype(float)
    tot = counts.sum()
    if tot == 0:
        return {"H": float("nan"), "H_norm": float("nan")}
    p = counts[counts > 0] / tot
    H = float(-(p * np.log(p)).sum())
    return {"H": H, "H_norm": H / math.log(n_zones), "zones": n_zones, "mode": mode}


def landscape_metrics(mask: np.ndarray, pixel_area_m2: float) -> Dict[str, float]:
    m = mask.astype(bool)
    lab, n = ndimage.label(m, structure=np.ones((3, 3)))
    total = m.size * pixel_area_m2
    if n == 0:
        return {"patches": 0, "PLAND_%": 0.0, "LPI_%": 0.0, "mean_patch_ha": 0.0, "edge_density_m_per_ha": 0.0,
                "patch_density_per_100ha": 0.0}
    sizes = np.bincount(lab.reshape(-1))[1:]
    px = math.sqrt(pixel_area_m2)
    edges = (np.count_nonzero(m[:, 1:] != m[:, :-1]) + np.count_nonzero(m[1:, :] != m[:-1, :])) * px
    return {
        "patches": int(n),
        "PLAND_%": float(m.sum() * pixel_area_m2 / total * 100),
        "LPI_%": float(sizes.max() * pixel_area_m2 / total * 100),
        "mean_patch_ha": float(sizes.mean() * pixel_area_m2 / 1e4),
        "edge_density_m_per_ha": float(edges / (total / 1e4)),
        "patch_density_per_100ha": float(n / (total / 1e6)),
    }


def growth_typology(before: np.ndarray, after: np.ndarray, pixel_area_m2: float, buffer_px: int = 1
                    ) -> Tuple[np.ndarray, Dict[str, float]]:
    """Classify each new built-up patch with the Landscape Expansion Index (Liu et al. 2010).

    LEI = 100 * (old built-up inside a buffer around the new patch) / (buffer area).
      LEI > 50  -> infill (1),  0 < LEI <= 50 -> edge-expansion (2),  LEI == 0 -> outlying / leapfrog (3)
    Returns a typology raster and the area (ha) of each type.
    """
    b = before.astype(bool)
    new = after.astype(bool) & ~b
    lab, n = ndimage.label(new, structure=np.ones((3, 3)))
    out = np.zeros(new.shape, "uint8")
    areas = {"infill_ha": 0.0, "edge_expansion_ha": 0.0, "outlying_ha": 0.0}
    if n == 0:
        return out, areas
    struct = ndimage.generate_binary_structure(2, 1)
    objs = ndimage.find_objects(lab)
    for i, sl in enumerate(objs, 1):
        r0 = max(sl[0].start - buffer_px - 1, 0)
        c0 = max(sl[1].start - buffer_px - 1, 0)
        win = (slice(r0, sl[0].stop + buffer_px + 1), slice(c0, sl[1].stop + buffer_px + 1))
        patch = lab[win] == i
        ring = ndimage.binary_dilation(patch, struct, iterations=buffer_px) & ~patch
        rn = ring.sum()
        lei = 100.0 * (b[win] & ring).sum() / rn if rn else 0.0
        t = 1 if lei > 50 else (2 if lei > 0 else 3)
        out[win][patch] = t
        key = ["infill_ha", "edge_expansion_ha", "outlying_ha"][t - 1]
        areas[key] += float(patch.sum() * pixel_area_m2 / 1e4)
    return out, areas


def sprawl_report(masks: Sequence[np.ndarray], years: Sequence[float], pixel_area_m2: float,
                  population: Optional[Sequence[float]] = None, centre: Optional[Tuple[int, int]] = None
                  ) -> Dict[str, object]:
    """Full sprawl assessment across 2+ dates of built-up masks."""
    total_ha = masks[0].size * pixel_area_m2 / 1e4
    per_date: List[dict] = []
    for m, y in zip(masks, years):
        per_date.append({"year": y, "built_up_ha": area_ha(m, pixel_area_m2),
                         **shannon_entropy(m, centre=centre), **landscape_metrics(m, pixel_area_m2)})
    periods: List[dict] = []
    for i in range(1, len(masks)):
        a1, a2 = per_date[i - 1]["built_up_ha"], per_date[i]["built_up_ha"]
        dt = float(years[i]) - float(years[i - 1])
        u = ueii(a1, a2, total_ha, dt)
        _, typ = growth_typology(masks[i - 1], masks[i], pixel_area_m2)
        row = {"period": f"{years[i - 1]}-{years[i]}", "years": dt, "change_ha": a2 - a1,
               "annual_growth_%": annual_growth_rate(a1, a2, dt),
               "expansion_speed_ha_per_yr": (a2 - a1) / dt if dt else float("nan"),
               "UEII_%/yr": u, "UEII_class": ueii_class(u), **typ}
        if population is not None and len(population) == len(masks):
            row.update(lcrpgr(a1, a2, population[i - 1], population[i], dt))
        periods.append(row)
    return {"study_area_ha": total_ha, "dates": per_date, "periods": periods}
