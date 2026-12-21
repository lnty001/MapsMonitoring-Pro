"""Band stacking: turn raw Sentinel-2 / Landsat downloads into one multiband GeoTIFF.

Satellite products arrive as one file per band (Sentinel-2 ``T35JPM_20240115T081229_B04_10m.jp2``,
Landsat ``LC09_L2SP_170078_20240110_..._SR_B4.TIF``), often still inside the ``.zip`` / ``.SAFE`` /
``.tar`` they were downloaded as. The analysis tools need one image per date with every band on the
same grid, so this module:

1. finds the band files (in folders, ``.SAFE`` folders, ``.zip`` and ``.tar`` archives, or loose files),
2. works out the sensor, date, tile and processing baseline from the file names / metadata,
3. resamples every band onto one grid (Sentinel-2: 10 m by default, 20 m bands bilinear-upsampled),
4. optionally clips to a study area and masks clouds (Sentinel-2 SCL / Landsat QA_PIXEL),
5. writes a tiled, compressed GeoTIFF block by block (works for full tiles without filling memory),
   in the band order of the matching sensor preset, with scale/offset stored as tags so
   :meth:`mapsmon.raster.Scene.open` applies the right preset automatically.
"""
from __future__ import annotations

import json
import math
import os
import re
import tarfile
import zipfile
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window

Log = Callable[[str], None]


def _noop(msg: str) -> None:  # pragma: no cover
    pass


RASTER_EXT = (".jp2", ".tif", ".tiff")

# --------------------------------------------------------------------------------------------- band tables
# Sentinel-2 band -> generic band name (B1, B9, B10 are atmospheric bands, not used for land cover)
S2_GENERIC = {"B2": "blue", "B3": "green", "B4": "red", "B5": "rededge", "B6": "rededge2", "B7": "rededge3",
              "B8": "nir", "B8A": "nir2", "B11": "swir1", "B12": "swir2"}
S2_ORDER = ["B2", "B3", "B4", "B5", "B6", "B7", "B8", "B8A", "B11", "B12"]  # = preset S2_L2A_10
S2_NATIVE_RES = {"B2": 10, "B3": 10, "B4": 10, "B8": 10, "B5": 20, "B6": 20, "B7": 20, "B8A": 20, "B11": 20,
                 "B12": 20, "B1": 60, "B9": 60, "B10": 60}

L89_GENERIC = {"SR_B1": "coastal", "SR_B2": "blue", "SR_B3": "green", "SR_B4": "red", "SR_B5": "nir",
               "SR_B6": "swir1", "SR_B7": "swir2"}
L89_ORDER = ["SR_B1", "SR_B2", "SR_B3", "SR_B4", "SR_B5", "SR_B6", "SR_B7"]  # = preset L89_C2L2
L57_GENERIC = {"SR_B1": "blue", "SR_B2": "green", "SR_B3": "red", "SR_B4": "nir", "SR_B5": "swir1",
               "SR_B7": "swir2"}
L57_ORDER = ["SR_B1", "SR_B2", "SR_B3", "SR_B4", "SR_B5", "SR_B7"]  # = preset L57_C2L2

SENSORS = {
    "S2": ("Sentinel-2 (MSI)", S2_ORDER, S2_GENERIC, "S2_L2A_10"),
    "L89": ("Landsat 8/9 Collection 2 Level-2", L89_ORDER, L89_GENERIC, "L89_C2L2"),
    "L57": ("Landsat 4/5/7 Collection 2 Level-2", L57_ORDER, L57_GENERIC, "L57_C2L2"),
}

# Sentinel-2 scene classification (SCL): 0 no data, 1 saturated, 3 cloud shadow, 8/9 cloud, 10 cirrus
S2_SCL_BAD = (0, 1, 3, 8, 9, 10)
# Landsat QA_PIXEL bits: 0 fill, 1 dilated cloud, 2 cirrus, 3 cloud, 4 cloud shadow
L_QA_BAD_BITS = (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3) | (1 << 4)

_S2_BAND_RE = re.compile(r"(?:^|[_\-.\s(])B(0?[1-9]|1[0-2]|8A)(?:_(10|20|60)m)?(?=[_\-.\s)]|$)", re.I)
_L_BAND_RE = re.compile(r"_(SR_B[1-7]|ST_B(?:6|10)|QA_PIXEL|B(?:[1-9]|1[01]))(?=\.)", re.I)
_L_PREFIX_RE = re.compile(r"\b(L[COTEM])0?([4-9])_(L[12]\w{2})_(\d{6})_(\d{8})_", re.I)
_S2_HINT_RE = re.compile(r"(S2[ABC]_MSI|MSIL[12][AC]|Sentinel-?2|_T\d{2}[A-Z]{3}_|^T\d{2}[A-Z]{3}_)", re.I)
_DATE_RE = re.compile(r"(?<!\d)(20\d{2}|19\d{2})-?(0[1-9]|1[0-2])-?([0-2]\d|3[01])(?!\d)")
_TILE_RE = re.compile(r"(?:^|_)(T\d{2}[A-Z]{3})(?:_|$)")
_BASELINE_RE = re.compile(r"_N(\d{4})_")


@dataclass
class BandFile:
    path: str           # GDAL path (can be /vsizip/... or /vsitar/...)
    band: str           # e.g. "B8A", "SR_B5", "SCL", "QA_PIXEL"
    res: Optional[float] = None  # from the file name (S2 _10m/_20m/_60m), else read from the file


@dataclass
class StackPlan:
    sensor: str                         # "S2" | "L89" | "L57"
    bands: Dict[str, BandFile]          # band name -> chosen file (finest resolution)
    mask: Optional[BandFile] = None     # SCL or QA_PIXEL
    date: Optional[str] = None          # YYYY-MM-DD
    tile: Optional[str] = None          # S2 tile (T35JPM) or Landsat path/row (170078)
    level: str = ""                     # "L2A", "L1C", "L2SP" ...
    scale: float = 1e-4
    offset: float = 0.0
    notes: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)

    @property
    def order(self) -> List[str]:
        return [b for b in SENSORS[self.sensor][1] if b in self.bands]

    @property
    def missing(self) -> List[str]:
        return [b for b in SENSORS[self.sensor][1] if b not in self.bands]

    @property
    def preset(self) -> str:
        return SENSORS[self.sensor][3] if not self.missing else "CUSTOM"

    @property
    def generic_bands(self) -> Dict[str, int]:
        g = SENSORS[self.sensor][2]
        return {g[b]: i for i, b in enumerate(self.order, 1)}

    @property
    def year(self) -> Optional[int]:
        return int(self.date[:4]) if self.date else None

    def default_name(self) -> str:
        parts = [{"S2": "S2", "L89": "Landsat89", "L57": "Landsat57"}[self.sensor]]
        if self.date:
            parts.append(self.date.replace("-", ""))
        if self.tile:
            parts.append(self.tile)
        return "_".join(parts) + "_stack.tif"

    def summary(self) -> str:
        name = SENSORS[self.sensor][0]
        lines = [f"Sensor: {name}{' ' + self.level if self.level else ''}",
                 f"Date: {self.date or 'unknown'}   Tile / path-row: {self.tile or 'unknown'}",
                 "Bands found: " + ", ".join(f"{b} ({SENSORS[self.sensor][2][b]})" for b in self.order)]
        if self.missing:
            lines.append("Missing: " + ", ".join(self.missing) + "  (stack still works; fewer indices available)")
        lines.append(f"Cloud mask layer: {self.mask.band if self.mask else 'not found'}")
        lines.append(f"Reflectance = DN x {self.scale:g} + {self.offset:g}")
        lines += self.notes
        return "\n".join(lines)


# --------------------------------------------------------------------------------------------- discovery
def _list_archive(path: str) -> List[str]:
    p = os.path.abspath(path).replace("\\", "/")
    low = p.lower()
    if low.endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            return [f"/vsizip/{p}/{n}" for n in z.namelist() if not n.endswith("/")]
    if low.endswith((".tar", ".tar.gz", ".tgz")):
        with tarfile.open(path) as t:  # GDAL's /vsitar/ also reads .tar.gz
            return [f"/vsitar/{p}/{m.name}" for m in t.getmembers() if m.isfile()]
    return []


def collect_files(inputs: Iterable[str]) -> List[str]:
    """Expand folders / .SAFE folders / archives / metadata files into a flat list of candidate files."""
    out: List[str] = []
    for p in inputs:
        if not p:
            continue
        if os.path.isdir(p):
            for root, _dirs, files in os.walk(p):
                for f in files:
                    full = os.path.join(root, f)
                    if f.lower().endswith((".zip", ".tar", ".tar.gz", ".tgz")):
                        out += _list_archive(full)
                    else:
                        out.append(full)
        elif p.lower().endswith((".zip", ".tar", ".tar.gz", ".tgz")) and os.path.isfile(p):
            out += _list_archive(p)
        elif p.lower().endswith((".xml", ".txt")) and os.path.isfile(p):
            # MTD_MSIL2A.xml / Landsat *_MTL.txt picked: use everything next to it
            out += collect_files([os.path.dirname(os.path.abspath(p))])
        else:
            out.append(p)
    seen, uniq = set(), []
    for p in out:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq


def _base(p: str) -> str:
    return p.replace("\\", "/").rsplit("/", 1)[-1]


def identify(path: str) -> Optional[Tuple[str, str, Optional[float]]]:
    """Return (family, band, res) for a band file name, family 'S2' or 'L', else None."""
    name = _base(path)
    stem, ext = os.path.splitext(name)
    if ext.lower() not in RASTER_EXT:
        return None
    m = _L_BAND_RE.search(name)
    if m and _L_PREFIX_RE.search(name):
        return "L", m.group(1).upper(), None
    if re.search(r"(?:^|_)SCL(?:_(?:20|60)m)?$", stem, re.I):
        r = re.search(r"_(20|60)m$", stem)
        return "S2", "SCL", float(r.group(1)) if r else None
    if re.search(r"(?:^|_)(TCI|AOT|WVP|PVI)(?:_\d+m)?$", stem, re.I):
        return None
    m = _S2_BAND_RE.search(stem)
    if m:
        num = m.group(1).upper().lstrip("0") or "0"
        band = "B8A" if num == "8A" else f"B{num}"
        fam = "S2" if _S2_HINT_RE.search(path.replace("\\", "/")) else "S2?"
        return fam, band, float(m.group(2)) if m.group(2) else None
    return None


def _file_res(path: str) -> Optional[float]:
    try:
        with rasterio.open(path) as ds:
            return abs(ds.transform.a) if ds.crs is not None and not ds.crs.is_geographic else None
    except Exception:
        return None


def plan_stack(inputs: Iterable[str], sensor: str = "auto", log: Log = _noop) -> StackPlan:
    """Inspect the inputs and decide which file feeds which band of the stack."""
    files = collect_files(inputs)
    if not files:
        raise ValueError("No files found. Pick the band files, the downloaded .zip/.tar, or the .SAFE folder.")
    s2: Dict[str, List[BandFile]] = {}
    lan: Dict[str, List[BandFile]] = {}
    s2_hint = False
    landsat_id = None
    meta_text = ""
    skipped = []
    for f in files:
        b = _base(f)
        if re.match(r"MTD_MSIL[12][AC]\.xml$", b, re.I) and not f.startswith("/vsi"):
            try:
                with open(f, "r", encoding="utf-8", errors="ignore") as fh:
                    meta_text = fh.read(400_000)
            except OSError:
                pass
        ident = identify(f)
        if ident is None:
            if b.lower().endswith(RASTER_EXT):
                skipped.append(b)
            continue
        fam, band, res = ident
        if fam.startswith("S2"):
            s2_hint |= fam == "S2"
            s2.setdefault(band, []).append(BandFile(f, band, res))
        else:
            mm = _L_PREFIX_RE.search(b)
            landsat_id = landsat_id or mm
            lan.setdefault(band, []).append(BandFile(f, band, res))

    if sensor == "auto":
        if lan and (not s2 or not s2_hint):
            sensor = "L89" if landsat_id and landsat_id.group(2) in ("8", "9") else "L57"
        elif s2:
            sensor = "S2"
        else:
            raise ValueError("No Sentinel-2 or Landsat band files recognised. Expected names like "
                             "'T35JPM_20240115T081229_B04_10m.jp2' or 'LC09_L2SP_..._SR_B4.TIF'.")
    plan = StackPlan(sensor=sensor, bands={}, skipped=skipped)

    if sensor == "S2":
        src = s2
        if not src and lan:  # user forced S2 on landsat names - refuse clearly
            raise ValueError("These look like Landsat files; choose a Landsat sensor.")
        for band, cands in src.items():
            for c in cands:
                if c.res is None:
                    c.res = _file_res(c.path)
            cands.sort(key=lambda c: c.res if c.res is not None else 999)
        for band in S2_ORDER:
            if band in src:
                plan.bands[band] = src[band][0]
        if "SCL" in src:
            plan.mask = src["SCL"][0]
        ignored = sorted(set(src) - set(S2_ORDER) - {"SCL"})
        if ignored:
            plan.notes.append("Not stacked (atmospheric bands): " + ", ".join(ignored))
        ref = next(iter(plan.bands.values()), None)
        names = " ".join(_base(c.path) for c in [ref] if c) + " " + " ".join(files[:50])
        d = _DATE_RE.search(_base(ref.path)) if ref else None
        d = d or _DATE_RE.search(names)
        if d:
            plan.date = f"{d.group(1)}-{d.group(2)}-{d.group(3)}"
        t = _TILE_RE.search(_base(ref.path)) if ref else None
        if not t:
            t = re.search(r"_(T\d{2}[A-Z]{3})_", names)
        plan.tile = t.group(1) if t else None
        lvl = re.search(r"MSI(L[12][AC])", names)
        plan.level = lvl.group(1) if lvl else ("L2A" if plan.mask or re.search(r"_[12]0m\.", names) else "")
        _s2_scaling(plan, names, meta_text)
    else:
        src = lan
        if not src:
            raise ValueError("No Landsat band files recognised (expected names like 'LC09_L2SP_..._SR_B4.TIF').")
        order = SENSORS[sensor][1]
        for band in order:
            if band in src:
                plan.bands[band] = src[band][0]
        if "QA_PIXEL" in src:
            plan.mask = src["QA_PIXEL"][0]
        if not plan.bands:
            l1 = sorted(b for b in src if re.fullmatch(r"B\d+", b))
            if l1:
                raise ValueError("These are Landsat Level-1 files (B1..B11 digital numbers). Download the "
                                 "Collection 2 Level-2 product (file names with SR_B1..SR_B7) instead: it is "
                                 "atmospherically corrected surface reflectance.")
            raise ValueError("No surface reflectance bands (SR_B*) found for this Landsat sensor.")
        if landsat_id:
            plan.date = f"{landsat_id.group(5)[:4]}-{landsat_id.group(5)[4:6]}-{landsat_id.group(5)[6:]}"
            plan.tile = landsat_id.group(4)
            plan.level = landsat_id.group(3).upper()
        plan.scale, plan.offset = 2.75e-5, -0.2
        if any(b.startswith("ST_") for b in src):
            plan.notes.append("Thermal band (ST_B*) not stacked: it uses a different scale (Kelvin).")
        wrong = sorted(set(b for b in src if b.startswith("SR_")) - set(order))
        if wrong:
            plan.notes.append("Ignored bands that do not belong to this sensor: " + ", ".join(wrong))
    if not plan.bands:
        raise ValueError("No usable bands found.")
    if not {"red", "green"} <= set(plan.generic_bands):
        raise ValueError("At least the green and red bands are needed. Found: " + ", ".join(plan.order))
    if skipped:
        log(f"Skipped {len(skipped)} file(s) that are not reflectance bands (e.g. {skipped[0]}).")
    return plan


def _s2_scaling(plan: StackPlan, names: str, meta_text: str) -> None:
    """Sentinel-2 processing baseline 04.00+ (25 Jan 2022 onwards, and all reprocessed data)
    stores reflectance as (DN - 1000) / 10000."""
    plan.scale = 1e-4
    m = re.search(r"<BOA_ADD_OFFSET[^>]*>\s*(-?\d+)", meta_text) or \
        re.search(r"<RADIO_ADD_OFFSET[^>]*>\s*(-?\d+)", meta_text)
    if m:
        plan.offset = int(m.group(1)) * 1e-4
        plan.notes.append(f"Offset {plan.offset:g} read from the product metadata.")
        return
    b = _BASELINE_RE.search(names)
    if b:
        base = int(b.group(1))
        plan.offset = -0.1 if base >= 400 else 0.0
        plan.notes.append(f"Processing baseline N{base:04d}: offset {plan.offset:g}.")
        return
    if plan.date and plan.date >= "2022-01-25":
        plan.offset = -0.1
        plan.notes.append("Processing baseline unknown; image is after 25 Jan 2022 so offset -0.1 is assumed "
                          "(change it under Band mapping if needed).")
    else:
        plan.notes.append("Processing baseline unknown; offset 0 assumed. If the product was reprocessed "
                          "(baseline 05.xx) set offset -0.1 under Band mapping.")


# --------------------------------------------------------------------------------------------- AOI
def _aoi_bounds(geojson: str, dst_crs) -> Tuple[float, float, float, float]:
    from rasterio.warp import transform_bounds
    with open(geojson, "r", encoding="utf-8") as f:
        gj = json.load(f)
    feats = gj["features"] if gj.get("type") == "FeatureCollection" else \
        [gj if gj.get("type") == "Feature" else {"geometry": gj}]
    xs, ys = [], []

    def walk(c):
        if isinstance(c, (list, tuple)) and c and isinstance(c[0], (int, float)):
            xs.append(c[0])
            ys.append(c[1])
        elif isinstance(c, (list, tuple)):
            for x in c:
                walk(x)
    for ft in feats:
        walk((ft.get("geometry") or {}).get("coordinates", []))
    if not xs:
        raise ValueError("The study area GeoJSON has no coordinates.")
    return transform_bounds("EPSG:4326", dst_crs, min(xs), min(ys), max(xs), max(ys), densify_pts=21)


# --------------------------------------------------------------------------------------------- writing
def build_stack(plan: StackPlan, out_path: str, resolution: Optional[float] = None,
                aoi_geojson: Optional[str] = None, mask_clouds: bool = False, buffer_m: float = 200.0,
                block: int = 1024, log: Log = _noop,
                progress: Optional[Callable[[float], None]] = None) -> str:
    """Write the multiband GeoTIFF described by ``plan``. Returns ``out_path``."""
    order = plan.order
    if plan.sensor == "S2":
        ref_band = next((b for b in ("B2", "B3", "B4", "B8") if b in plan.bands), order[0])
    else:
        ref_band = order[0]
    with rasterio.open(plan.bands[ref_band].path) as ref:
        crs = ref.crs
        if crs is None:
            raise ValueError(f"{_base(plan.bands[ref_band].path)} has no coordinate system.")
        src_res = abs(ref.transform.a)
        res = float(resolution) if resolution else src_res
        left, bottom, right, top = ref.bounds
        dtype_in = ref.dtypes[0]
    if aoi_geojson:
        a = _aoi_bounds(aoi_geojson, crs)
        a = (a[0] - buffer_m, a[1] - buffer_m, a[2] + buffer_m, a[3] + buffer_m)
        left2, bottom2, right2, top2 = max(left, a[0]), max(bottom, a[1]), min(right, a[2]), min(top, a[3])
        if left2 >= right2 or bottom2 >= top2:
            raise ValueError("The study area does not overlap this image. Check the GeoJSON (it must be in "
                             "longitude/latitude, EPSG:4326) and that you downloaded the right tile.")
        # snap to the source pixel grid so nothing is shifted
        left = left + math.floor((left2 - left) / res) * res
        top = top - math.floor((top - top2) / res) * res
        right, bottom = right2, bottom2
    width = max(int(math.ceil((right - left) / res - 1e-9)), 1)
    height = max(int(math.ceil((top - bottom) / res - 1e-9)), 1)
    transform = rasterio.transform.from_origin(left, top, res, res)
    is_float = dtype_in.startswith("float")
    dtype = "float32" if is_float else "uint16"
    nodata = float("nan") if is_float else 0
    scale, offset = (1.0, 0.0) if is_float else (plan.scale, plan.offset)
    log(f"Stacking {len(order)} bands -> {width} x {height} px at {res:g} m"
        f"{' (clipped to study area)' if aoi_geojson else ''}")
    prof = dict(driver="GTiff", width=width, height=height, count=len(order), dtype=dtype, crs=crs,
                transform=transform, nodata=nodata, tiled=True, blockxsize=512, blockysize=512,
                compress="deflate", predictor=3 if is_float else 2, BIGTIFF="IF_SAFER", interleave="band")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    srcs, vrts = [], []

    def warped(path, resampling, vrt_nodata):
        ds = rasterio.open(path)
        srcs.append(ds)
        kw = dict(crs=crs, transform=transform, width=width, height=height, resampling=resampling)
        if ds.nodata is None and vrt_nodata is not None:
            kw.update(src_nodata=vrt_nodata, nodata=vrt_nodata)
        v = WarpedVRT(ds, **kw)
        vrts.append(v)
        return v

    try:
        band_vrts = []
        for b in order:
            bf = plan.bands[b]
            with rasterio.open(bf.path) as ds:
                r = abs(ds.transform.a)
            rs = Resampling.average if r < res - 1e-6 else (Resampling.bilinear if r > res + 1e-6
                                                             else Resampling.nearest)
            band_vrts.append(warped(bf.path, rs, None if is_float else 0))
        mask_vrt = None
        if mask_clouds:
            if plan.mask is None:
                log("No cloud mask layer (SCL / QA_PIXEL) found - clouds are not masked.")
            else:
                mask_vrt = warped(plan.mask.path, Resampling.nearest, None)
        nrows = math.ceil(height / block)
        ncols = math.ceil(width / block)
        total, done, masked_px = nrows * ncols, 0, 0
        with rasterio.open(out_path, "w", **prof) as dst:
            for r in range(nrows):
                for c in range(ncols):
                    win = Window(c * block, r * block, min(block, width - c * block), min(block, height - r * block))
                    bad = None
                    if mask_vrt is not None:
                        m = mask_vrt.read(1, window=win)
                        bad = np.isin(m, S2_SCL_BAD) if plan.sensor == "S2" else (m & L_QA_BAD_BITS) != 0
                        masked_px += int(bad.sum())
                    for i, v in enumerate(band_vrts, 1):
                        arr = v.read(1, window=win)
                        if arr.dtype != np.dtype(dtype):
                            arr = arr.astype(dtype)
                        if bad is not None:
                            arr[bad] = nodata
                        dst.write(arr, i, window=win)
                    done += 1
                    if progress:
                        progress(done / total)
                if nrows > 4 and (r + 1) % max(nrows // 4, 1) == 0:
                    log(f"  {int(100 * (r + 1) / nrows)}% written")
            for i, b in enumerate(order, 1):
                dst.set_band_description(i, b)
            dst.update_tags(MAPSMON_SENSOR=plan.sensor, MAPSMON_PRESET=plan.preset if not is_float else "CUSTOM",
                            MAPSMON_BANDS=json.dumps(plan.generic_bands), MAPSMON_SCALE=repr(scale),
                            MAPSMON_OFFSET=repr(offset), MAPSMON_DATE=plan.date or "",
                            MAPSMON_TILE=plan.tile or "", MAPSMON_SOURCE_BANDS=",".join(order))
        if mask_vrt is not None:
            log(f"Cloud / shadow pixels masked: {100 * masked_px / max(width * height, 1):.1f}%")
    finally:
        for v in vrts:
            v.close()
        for s in srcs:
            s.close()
    log(f"Stack written: {out_path}")
    return out_path


def stack_bands(inputs: Sequence[str], out_path: Optional[str] = None, outdir: str = ".", sensor: str = "auto",
                resolution: Optional[float] = None, aoi_geojson: Optional[str] = None, mask_clouds: bool = False,
                log: Log = _noop) -> dict:
    """Plan + build in one call (used by the GUI worker and the CLI)."""
    plan = plan_stack(inputs, sensor, log)
    log(plan.summary())
    out = out_path or os.path.join(outdir, plan.default_name())
    build_stack(plan, out, resolution=resolution, aoi_geojson=aoi_geojson, mask_clouds=mask_clouds, log=log)
    return {"path": out, "plan": plan, "year": plan.year,
            "label": os.path.splitext(os.path.basename(out))[0].replace("_stack", "")}


def looks_like_raw_bands(paths: Sequence[str]) -> bool:
    """True if the user picked raw per-band files / archives / .SAFE folders that need stacking first."""
    for p in paths:
        low = p.lower()
        if low.endswith((".zip", ".tar", ".tar.gz", ".tgz", ".xml")) or low.rstrip("/\\").endswith(".safe"):
            return True
        if identify(p) is not None:
            try:
                with rasterio.open(p) as ds:
                    if ds.count == 1:
                        return True
            except Exception:
                return True
    return False
