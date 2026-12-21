"""Raster input/output for satellite scenes and drone orthomosaics (GeoTIFF, JP2, IMG, VRT...)."""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, Optional

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import Window

from . import indices as ix
from .sensors import PRESETS, SensorPreset, guess_preset


@dataclass
class Scene:
    """One dated image (satellite scene or drone flight) with its band mapping."""
    path: str
    label: str = ""
    year: Optional[float] = None
    preset: str = "CUSTOM"
    bands: Dict[str, int] = field(default_factory=dict)
    scale: float = 1.0
    offset: float = 0.0
    nodata: Optional[float] = None

    @classmethod
    def open(cls, path: str, preset: Optional[str] = None, year: Optional[float] = None,
             label: str = "") -> "Scene":
        with rasterio.open(path) as ds:
            nodata = ds.nodata
            named = bands_from_descriptions(ds.descriptions)
            key = preset or guess_preset(ds.count, ds.dtypes[0]) or "CUSTOM"
            is_float = ds.dtypes[0].startswith("float")
            tags = ds.tags()
        p: SensorPreset = PRESETS[key]
        bands = dict(p.bands)
        scale, offset = p.scale, p.offset
        if preset is None and tags.get("MAPSMON_BANDS"):
            # stacks written by mapsmon.stack carry their own band mapping and scaling
            import json
            try:
                bands = {k: int(v) for k, v in json.loads(tags["MAPSMON_BANDS"]).items()}
                scale = float(tags.get("MAPSMON_SCALE", scale))
                offset = float(tags.get("MAPSMON_OFFSET", offset))
                key = tags.get("MAPSMON_PRESET") if tags.get("MAPSMON_PRESET") in PRESETS else "CUSTOM"
                if year is None and tags.get("MAPSMON_DATE"):
                    year = int(tags["MAPSMON_DATE"][:4])
                named = {}
            except (ValueError, TypeError):
                pass
        if named and preset is None:
            bands = named
            scale, offset = (1.0, 0.0) if is_float else (p.scale, p.offset)
        return cls(path=path, label=label or os.path.splitext(os.path.basename(path))[0], year=year,
                   preset=key, bands=bands, scale=scale, offset=offset, nodata=nodata)

    # ------------------------------------------------------------------ info
    def info(self) -> dict:
        with rasterio.open(self.path) as ds:
            return {
                "width": ds.width, "height": ds.height, "count": ds.count, "dtype": ds.dtypes[0],
                "crs": str(ds.crs) if ds.crs else None, "res": ds.res, "bounds": tuple(ds.bounds),
                "nodata": ds.nodata, "descriptions": ds.descriptions,
            }

    def pixel_area_m2(self) -> float:
        with rasterio.open(self.path) as ds:
            return pixel_area_m2(ds.crs, ds.transform, ds.bounds)

    # ------------------------------------------------------------------ reading
    def read_bands(self, names: Optional[Iterable[str]] = None, factor: int = 1,
                   window: Optional[Window] = None) -> Dict[str, np.ndarray]:
        """Read generic bands as scaled float32 reflectance. ``factor`` > 1 downsamples."""
        names = list(names) if names is not None else list(self.bands)
        out = {}
        with rasterio.open(self.path) as ds:
            shape = None
            if factor > 1:
                h = (window.height if window else ds.height) // factor
                w = (window.width if window else ds.width) // factor
                shape = (max(h, 1), max(w, 1))
            mask = None
            for n in names:
                if n not in self.bands:
                    continue
                b = self.bands[n]
                arr = ds.read(b, window=window, out_shape=shape,
                              resampling=Resampling.average if factor > 1 else Resampling.nearest)
                arr = arr.astype("float32")
                m = np.zeros(arr.shape, bool)
                if self.nodata is not None:
                    m |= arr == self.nodata
                if mask is None:
                    mask = m
                else:
                    mask |= m
                out[n] = arr * self.scale + self.offset
            # alpha band of drone orthomosaics
            if ds.count >= 4 and self.preset == "DRONE_RGB":
                a = ds.read(4, window=window, out_shape=shape)
                mask = (a == 0) if mask is None else (mask | (a == 0))
            if mask is not None:
                for n in out:
                    out[n][mask] = np.nan
        return out

    def profile(self, factor: int = 1) -> dict:
        with rasterio.open(self.path) as ds:
            prof = ds.profile.copy()
            if factor > 1:
                prof.update(width=max(ds.width // factor, 1), height=max(ds.height // factor, 1),
                            transform=ds.transform * ds.transform.scale(ds.width / max(ds.width // factor, 1),
                                                                         ds.height / max(ds.height // factor, 1)))
        return prof

    def compute_index(self, key: str, factor: int = 1) -> np.ndarray:
        spec = ix.INDICES[key]
        return spec.compute(self.read_bands(spec.bands, factor=factor))

    def available_indices(self):
        return ix.available_indices(self.bands)

    def index_to_file(self, key: str, out_path: str, block: int = 2048,
                      progress: Optional[Callable[[float], None]] = None) -> str:
        """Block-wise computation so very large drone orthomosaics do not fill memory."""
        spec = ix.INDICES[key]
        with rasterio.open(self.path) as ds:
            prof = ds.profile.copy()
            prof.update(count=1, dtype="float32", nodata=np.nan, compress="deflate", predictor=3,
                        tiled=True, blockxsize=256, blockysize=256, BIGTIFF="IF_SAFER")
            prof.pop("photometric", None)
            nrows = math.ceil(ds.height / block)
            ncols = math.ceil(ds.width / block)
            total = nrows * ncols
            with rasterio.open(out_path, "w", **prof) as dst:
                dst.set_band_description(1, key)
                done = 0
                for r in range(nrows):
                    for c in range(ncols):
                        win = Window(c * block, r * block, min(block, ds.width - c * block),
                                     min(block, ds.height - r * block))
                        bands = self.read_bands(spec.bands, window=win)
                        dst.write(spec.compute(bands), 1, window=win)
                        done += 1
                        if progress:
                            progress(done / total)
        return out_path


_S2_NAMES = {"B2": "blue", "B3": "green", "B4": "red", "B5": "rededge", "B8": "nir", "B11": "swir1",
             "B12": "swir2", "SR_B2": "blue", "SR_B3": "green", "SR_B4": "red", "SR_B5": "nir", "SR_B6": "swir1",
             "SR_B7": "swir2"}


def bands_from_descriptions(descriptions) -> Dict[str, int]:
    """Map generic bands from band descriptions (e.g. GeoTIFFs exported by the Earth Engine tab)."""
    from .sensors import GENERIC_BANDS
    out: Dict[str, int] = {}
    for i, d in enumerate(descriptions or (), 1):
        if not d:
            continue
        k = d.strip()
        if k.lower() in GENERIC_BANDS and k.lower() not in out:
            out[k.lower()] = i
        elif k.upper() in _S2_NAMES and _S2_NAMES[k.upper()] not in out:
            out[_S2_NAMES[k.upper()]] = i
    return out if {"red", "green"} <= set(out) else {}


def pixel_area_m2(crs, transform, bounds=None) -> float:
    """Area of one pixel in m2. Geographic CRS are approximated at the scene centre latitude."""
    w = abs(transform.a)
    h = abs(transform.e)
    if crs is not None and crs.is_geographic:
        lat = 0.0
        if bounds is not None:
            lat = (bounds[1] + bounds[3]) / 2
        m_per_deg_lat = 111_320.0
        m_per_deg_lon = 111_320.0 * math.cos(math.radians(lat))
        return w * m_per_deg_lon * h * m_per_deg_lat
    unit = 1.0
    try:
        if crs is not None and crs.linear_units_factor:
            unit = crs.linear_units_factor[1]
    except Exception:  # pragma: no cover - CRS without linear units
        unit = 1.0
    return w * h * unit * unit


def write_raster(path: str, array: np.ndarray, profile: dict, nodata=None, dtype=None,
                 descriptions: Optional[Iterable[str]] = None, colormap: Optional[dict] = None) -> str:
    arr = np.asarray(array)
    if arr.ndim == 2:
        arr = arr[None]
    dtype = dtype or arr.dtype.name
    prof = profile.copy()
    prof.update(driver="GTiff", count=arr.shape[0], dtype=dtype, compress="deflate",
                height=arr.shape[1], width=arr.shape[2])
    prof.pop("photometric", None)
    prof.pop("blockxsize", None)
    prof.pop("blockysize", None)
    prof.pop("tiled", None)
    if nodata is not None:
        prof["nodata"] = nodata
    elif np.issubdtype(np.dtype(dtype), np.floating):
        prof["nodata"] = np.nan
    else:
        prof["nodata"] = 0
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(arr.astype(dtype))
        if descriptions:
            for i, d in enumerate(descriptions, 1):
                dst.set_band_description(i, d)
        if colormap and arr.shape[0] == 1 and dtype == "uint8":
            dst.write_colormap(1, colormap)
    return path


def read_single(path: str, band: int = 1, factor: int = 1):
    with rasterio.open(path) as ds:
        shape = None
        if factor > 1:
            shape = (max(ds.height // factor, 1), max(ds.width // factor, 1))
        arr = ds.read(band, out_shape=shape, resampling=Resampling.nearest).astype("float32")
        if ds.nodata is not None and not np.isnan(ds.nodata):
            arr[arr == ds.nodata] = np.nan
        prof = ds.profile.copy()
        area = pixel_area_m2(ds.crs, ds.transform, ds.bounds) * (factor ** 2)
    return arr, prof, area


def align_to(src_path: str, ref_profile: dict, band: int = 1,
             resampling: Resampling = Resampling.nearest) -> np.ndarray:
    """Reproject / resample a raster onto the grid of a reference profile (for multi-date work)."""
    from rasterio.warp import reproject
    dst = np.full((ref_profile["height"], ref_profile["width"]), np.nan, dtype="float32")
    with rasterio.open(src_path) as ds:
        reproject(source=rasterio.band(ds, band), destination=dst,
                  src_transform=ds.transform, src_crs=ds.crs, src_nodata=ds.nodata,
                  dst_transform=ref_profile["transform"], dst_crs=ref_profile["crs"], dst_nodata=np.nan,
                  resampling=resampling)
    return dst


def align_scene_bands(scene: Scene, ref_profile: dict, names: Iterable[str]) -> Dict[str, np.ndarray]:
    """Read a scene's bands resampled onto a reference grid (different sensors/dates)."""
    out = {}
    for n in names:
        if n not in scene.bands:
            continue
        arr = align_to(scene.path, ref_profile, scene.bands[n], Resampling.bilinear)
        if scene.nodata is not None:
            pass  # nodata already mapped to NaN by reproject
        out[n] = arr * scene.scale + scene.offset
    return out
