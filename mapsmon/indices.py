"""Spectral index library.

Every index is defined once, with:
  * the generic band names it needs (blue, green, red, rededge, nir, swir1, swir2, tir),
  * a numpy implementation (used locally on drone / satellite rasters),
  * an Earth Engine expression (used by :mod:`mapsmon.gee` for big jobs),
  * a category, description, reference and display range / colour map.

Band values are expected as surface reflectance in the 0-1 range (sensor presets in
:mod:`mapsmon.sensors` take care of scaling). Drone RGB indices also work on raw DN
because they are ratios of the visible bands.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Mapping, Optional

import numpy as np

CATEGORIES = [
    "Vegetation",
    "Water",
    "Urban / built-up",
    "Bare soil",
    "Mining / geology",
    "Burn / disturbance",
    "Drone RGB",
]


def _nd(a, b):
    """Normalised difference (a-b)/(a+b) with safe division."""
    a = np.asarray(a, dtype="float32")
    b = np.asarray(b, dtype="float32")
    den = a + b
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(den != 0, (a - b) / den, np.nan)
    return out.astype("float32")


def _ratio(a, b):
    a = np.asarray(a, dtype="float32")
    b = np.asarray(b, dtype="float32")
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(b != 0, a / b, np.nan)
    return out.astype("float32")


def _div(num, den):
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(den != 0, num / den, np.nan)
    return out.astype("float32")


@dataclass(frozen=True)
class SpectralIndex:
    key: str
    name: str
    category: str
    bands: tuple
    func: Callable[..., np.ndarray]
    ee_expression: str
    description: str
    reference: str = ""
    vmin: float = -1.0
    vmax: float = 1.0
    cmap: str = "RdYlGn"
    params: Mapping[str, float] = field(default_factory=dict)

    def compute(self, bands: Mapping[str, np.ndarray]) -> np.ndarray:
        missing = [b for b in self.bands if b not in bands or bands[b] is None]
        if missing:
            raise KeyError(f"{self.key} needs bands {missing}")
        args = {b: np.asarray(bands[b], dtype="float32") for b in self.bands}
        out = self.func(**args)
        return np.asarray(out, dtype="float32")


def _rgb_norm(red, green, blue):
    s = red + green + blue
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.where(s != 0, red / s, np.nan)
        g = np.where(s != 0, green / s, np.nan)
        b = np.where(s != 0, blue / s, np.nan)
    return r, g, b


def _exg(red, green, blue):
    r, g, b = _rgb_norm(red, green, blue)
    return 2 * g - r - b


def _exgr(red, green, blue):
    r, g, b = _rgb_norm(red, green, blue)
    return (2 * g - r - b) - (1.4 * r - g)


_INDEX_LIST: List[SpectralIndex] = [
    # ---------------- Vegetation ----------------
    SpectralIndex("NDVI", "Normalized Difference Vegetation Index", "Vegetation",
                  ("nir", "red"), lambda nir, red: _nd(nir, red),
                  "(nir - red) / (nir + red)",
                  "Vegetation vigour / green cover. >0.3 usually vegetated.",
                  "Rouse et al. 1974"),
    SpectralIndex("SAVI", "Soil Adjusted Vegetation Index", "Vegetation",
                  ("nir", "red"),
                  lambda nir, red: _div(1.5 * (nir - red), nir + red + 0.5),
                  "1.5 * (nir - red) / (nir + red + 0.5)",
                  "NDVI corrected for soil brightness (L=0.5); good for sparse cover and mine rehab.",
                  "Huete 1988"),
    SpectralIndex("MSAVI", "Modified Soil Adjusted Vegetation Index", "Vegetation",
                  ("nir", "red"),
                  lambda nir, red: (2 * nir + 1 - np.sqrt(np.clip((2 * nir + 1) ** 2 - 8 * (nir - red), 0, None))) / 2,
                  "(2 * nir + 1 - sqrt((2 * nir + 1) ** 2 - 8 * (nir - red))) / 2",
                  "Self-adjusting soil line; robust on bare mine land.", "Qi et al. 1994"),
    SpectralIndex("EVI", "Enhanced Vegetation Index", "Vegetation",
                  ("nir", "red", "blue"),
                  lambda nir, red, blue: _div(2.5 * (nir - red), nir + 6 * red - 7.5 * blue + 1),
                  "2.5 * (nir - red) / (nir + 6 * red - 7.5 * blue + 1)",
                  "Less saturation over dense canopy, reduced atmospheric noise.", "Huete et al. 2002"),
    SpectralIndex("GNDVI", "Green NDVI", "Vegetation", ("nir", "green"),
                  lambda nir, green: _nd(nir, green), "(nir - green) / (nir + green)",
                  "Chlorophyll-sensitive NDVI variant.", "Gitelson et al. 1996"),
    SpectralIndex("NDRE", "Normalized Difference Red Edge", "Vegetation", ("nir", "rededge"),
                  lambda nir, rededge: _nd(nir, rededge), "(nir - rededge) / (nir + rededge)",
                  "Vegetation stress; needs a red-edge band (Sentinel-2, multispectral drones).",
                  "Barnes et al. 2000"),
    SpectralIndex("NDMI", "Normalized Difference Moisture Index", "Vegetation", ("nir", "swir1"),
                  lambda nir, swir1: _nd(nir, swir1), "(nir - swir1) / (nir + swir1)",
                  "Vegetation water content; drought / dust stress near mines.", "Gao 1996"),
    # ---------------- Water ----------------
    SpectralIndex("NDWI", "Normalized Difference Water Index", "Water", ("green", "nir"),
                  lambda green, nir: _nd(green, nir), "(green - nir) / (green + nir)",
                  "Open water >0.", "McFeeters 1996", cmap="RdBu"),
    SpectralIndex("MNDWI", "Modified NDWI", "Water", ("green", "swir1"),
                  lambda green, swir1: _nd(green, swir1), "(green - swir1) / (green + swir1)",
                  "Open water, suppresses built-up noise; pit lakes and tailings ponds.", "Xu 2006", cmap="RdBu"),
    SpectralIndex("AWEInsh", "Automated Water Extraction Index (no shadow)", "Water",
                  ("green", "nir", "swir1", "swir2"),
                  lambda green, nir, swir1, swir2: 4 * (green - swir1) - (0.25 * nir + 2.75 * swir2),
                  "4 * (green - swir1) - (0.25 * nir + 2.75 * swir2)",
                  "Water extraction in urban areas.", "Feyisa et al. 2014", vmin=-2, vmax=2, cmap="RdBu"),
    SpectralIndex("NDTI", "Normalized Difference Turbidity Index", "Water", ("red", "green"),
                  lambda red, green: _nd(red, green), "(red - green) / (red + green)",
                  "Water turbidity; sediment / mine runoff in rivers and ponds (use on water pixels).",
                  "Lacaux et al. 2007", cmap="YlOrBr"),
    # ---------------- Urban ----------------
    SpectralIndex("NDBI", "Normalized Difference Built-up Index", "Urban / built-up", ("swir1", "nir"),
                  lambda swir1, nir: _nd(swir1, nir), "(swir1 - nir) / (swir1 + nir)",
                  "Built-up / impervious surfaces >0.", "Zha et al. 2003", cmap="RdYlBu_r"),
    SpectralIndex("UI", "Urban Index", "Urban / built-up", ("swir2", "nir"),
                  lambda swir2, nir: _nd(swir2, nir), "(swir2 - nir) / (swir2 + nir)",
                  "Urban density.", "Kawamura et al. 1996", cmap="RdYlBu_r"),
    SpectralIndex("BU", "Built-up Index (NDBI - NDVI)", "Urban / built-up", ("swir1", "nir", "red"),
                  lambda swir1, nir, red: _nd(swir1, nir) - _nd(nir, red),
                  "(swir1 - nir) / (swir1 + nir) - (nir - red) / (nir + red)",
                  "Binary built-up separation (>0 built-up).", "He et al. 2010", vmin=-2, vmax=2, cmap="RdYlBu_r"),
    SpectralIndex("IBI", "Index-based Built-up Index", "Urban / built-up", ("swir1", "nir", "red", "green"),
                  lambda swir1, nir, red, green: _ibi(swir1, nir, red, green),
                  "(2 * swir1 / (swir1 + nir) - (nir / (nir + red) + green / (green + swir1))) / "
                  "(2 * swir1 / (swir1 + nir) + (nir / (nir + red) + green / (green + swir1)))",
                  "Combines NDBI, SAVI-like and MNDWI terms; strong built-up contrast.", "Xu 2008", cmap="RdYlBu_r"),
    SpectralIndex("NBAI", "Normalized Built-up Area Index", "Urban / built-up", ("swir2", "swir1", "green"),
                  lambda swir2, swir1, green: _nd(swir2, _ratio(swir1, green)),
                  "(swir2 - swir1 / green) / (swir2 + swir1 / green)",
                  "Built-up extraction.", "Waqar et al. 2012", cmap="RdYlBu_r"),
    SpectralIndex("BAEI", "Built-up Area Extraction Index", "Urban / built-up", ("red", "green", "swir1"),
                  lambda red, green, swir1: _div(red + 0.3, green + swir1),
                  "(red + 0.3) / (green + swir1)",
                  "Built-up extraction; low values = built-up.", "Bouzekri et al. 2015", vmin=0, vmax=3, cmap="RdYlBu"),
    SpectralIndex("EBBI", "Enhanced Built-up and Bareness Index", "Urban / built-up", ("swir1", "nir", "tir"),
                  lambda swir1, nir, tir: _div(swir1 - nir, 10 * np.sqrt(np.clip(swir1 + tir, 0, None))),
                  "(swir1 - nir) / (10 * sqrt(swir1 + tir))",
                  "Built-up and bare land; needs a thermal band in brightness temperature (Landsat).",
                  "As-syakur et al. 2012", vmin=-0.2, vmax=0.2, cmap="RdYlBu_r"),
    # ---------------- Bare soil ----------------
    SpectralIndex("BSI", "Bare Soil Index", "Bare soil", ("swir1", "red", "nir", "blue"),
                  lambda swir1, red, nir, blue: _nd(swir1 + red, nir + blue),
                  "((swir1 + red) - (nir + blue)) / ((swir1 + red) + (nir + blue))",
                  "Exposed soil; mine pits, haul roads, dumps, construction sites.", "Rikimaru et al. 2002",
                  cmap="YlOrBr"),
    SpectralIndex("DBSI", "Dry Bare-Soil Index", "Bare soil", ("swir1", "green", "nir", "red"),
                  lambda swir1, green, nir, red: _nd(swir1, green) - _nd(nir, red),
                  "(swir1 - green) / (swir1 + green) - (nir - red) / (nir + red)",
                  "Dry bare soil in arid areas.", "Rasul et al. 2018", vmin=-2, vmax=2, cmap="YlOrBr"),
    # ---------------- Mining / geology ----------------
    SpectralIndex("IOR", "Iron Oxide Ratio", "Mining / geology", ("red", "blue"),
                  lambda red, blue: _ratio(red, blue), "red / blue",
                  "Iron oxides / gossans / oxidised waste dumps and tailings.", "Segal 1982",
                  vmin=0.5, vmax=4, cmap="inferno"),
    SpectralIndex("FMR", "Ferrous Minerals Ratio", "Mining / geology", ("swir1", "nir"),
                  lambda swir1, nir: _ratio(swir1, nir), "swir1 / nir",
                  "Ferrous (Fe2+) bearing minerals.", "Segal 1982", vmin=0.5, vmax=3, cmap="inferno"),
    SpectralIndex("CMR", "Clay Minerals (Hydroxyl) Ratio", "Mining / geology", ("swir1", "swir2"),
                  lambda swir1, swir2: _ratio(swir1, swir2), "swir1 / swir2",
                  "Clay / hydroxyl alteration minerals, tailings.", "Drury 1987", vmin=0.8, vmax=2, cmap="inferno"),
    SpectralIndex("FII", "Ferric Iron Index", "Mining / geology", ("swir2", "nir", "green", "red"),
                  lambda swir2, nir, green, red: _ratio(swir2, nir) + _ratio(green, red),
                  "swir2 / nir + green / red",
                  "Ferric iron (Fe3+) composite ratio.", "van der Meer et al. 2014", vmin=0.5, vmax=3, cmap="inferno"),
    SpectralIndex("NDII_MINE", "Normalized Difference Iron Index", "Mining / geology", ("red", "blue"),
                  lambda red, blue: _nd(red, blue), "(red - blue) / (red + blue)",
                  "Normalised iron-oxide contrast (bounded version of IOR).", "", vmin=-0.5, vmax=0.8, cmap="inferno"),
    # ---------------- Burn / disturbance ----------------
    SpectralIndex("NBR", "Normalized Burn Ratio", "Burn / disturbance", ("nir", "swir2"),
                  lambda nir, swir2: _nd(nir, swir2), "(nir - swir2) / (nir + swir2)",
                  "Burnt / cleared land; difference (dNBR) shows disturbance.", "Key & Benson 2006"),
    SpectralIndex("NBR2", "Normalized Burn Ratio 2", "Burn / disturbance", ("swir1", "swir2"),
                  lambda swir1, swir2: _nd(swir1, swir2), "(swir1 - swir2) / (swir1 + swir2)",
                  "Post-disturbance recovery; also sensitive to hydroxyl minerals.", "Storey et al. 2016"),
    # ---------------- Drone RGB ----------------
    SpectralIndex("VARI", "Visible Atmospherically Resistant Index", "Drone RGB", ("green", "red", "blue"),
                  lambda green, red, blue: _div(green - red, green + red - blue),
                  "(green - red) / (green + red - blue)",
                  "Green cover from RGB cameras.", "Gitelson et al. 2002"),
    SpectralIndex("ExG", "Excess Green", "Drone RGB", ("red", "green", "blue"), _exg,
                  "2 * green / (red + green + blue) - red / (red + green + blue) - blue / (red + green + blue)",
                  "Vegetation vs soil from RGB (chromatic coordinates).", "Woebbecke et al. 1995",
                  vmin=-0.5, vmax=0.8),
    SpectralIndex("ExGR", "Excess Green minus Excess Red", "Drone RGB", ("red", "green", "blue"), _exgr,
                  "(2 * green - red - blue) / (red + green + blue) - (1.4 * red - green) / (red + green + blue)",
                  "Vegetation segmentation; >0 vegetation.", "Meyer & Neto 2008", vmin=-1, vmax=1),
    SpectralIndex("GLI", "Green Leaf Index", "Drone RGB", ("red", "green", "blue"),
                  lambda red, green, blue: _div(2 * green - red - blue, 2 * green + red + blue),
                  "(2 * green - red - blue) / (2 * green + red + blue)",
                  "Leaf / green cover from RGB.", "Louhaichi et al. 2001"),
    SpectralIndex("NGRDI", "Normalized Green-Red Difference Index", "Drone RGB", ("green", "red"),
                  lambda green, red: _nd(green, red), "(green - red) / (green + red)",
                  "Vegetation vs bare ground from RGB.", "Tucker 1979"),
    SpectralIndex("RGBVI", "RGB Vegetation Index", "Drone RGB", ("red", "green", "blue"),
                  lambda red, green, blue: _div(green ** 2 - red * blue, green ** 2 + red * blue),
                  "(green ** 2 - red * blue) / (green ** 2 + red * blue)",
                  "Biomass proxy from RGB.", "Bendig et al. 2015"),
    SpectralIndex("TGI", "Triangular Greenness Index", "Drone RGB", ("red", "green", "blue"),
                  lambda red, green, blue: green - 0.39 * red - 0.61 * blue,
                  "green - 0.39 * red - 0.61 * blue",
                  "Chlorophyll proxy for RGB (normalised form).", "Hunt et al. 2013", vmin=-0.1, vmax=0.2),
]


def _ibi(swir1, nir, red, green):
    a = 2 * _ratio(swir1, swir1 + nir)
    b = _ratio(nir, nir + red) + _ratio(green, green + swir1)
    return _nd(a, b)


INDICES: Dict[str, SpectralIndex] = {ix.key: ix for ix in _INDEX_LIST}


def list_indices(category: Optional[str] = None) -> List[SpectralIndex]:
    return [ix for ix in _INDEX_LIST if category is None or ix.category == category]


def available_indices(band_names: Iterable[str]) -> List[SpectralIndex]:
    """Indices that can be computed with the given generic band names."""
    have = set(band_names)
    return [ix for ix in _INDEX_LIST if set(ix.bands) <= have]


def compute(key: str, bands: Mapping[str, np.ndarray]) -> np.ndarray:
    return INDICES[key].compute(bands)


def compute_many(keys: Iterable[str], bands: Mapping[str, np.ndarray]) -> Dict[str, np.ndarray]:
    return {k: compute(k, bands) for k in keys}
