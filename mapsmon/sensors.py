"""Sensor presets: which raster band (1-based) holds which generic band, plus scaling.

Presets assume the usual band order of a stacked GeoTIFF. Every preset can be
overridden in the GUI (Data tab -> band mapping) or by passing a custom dict.
Reflectance = DN * scale + offset.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional


@dataclass
class SensorPreset:
    key: str
    name: str
    bands: Dict[str, int]
    scale: float = 1.0
    offset: float = 0.0
    platform: str = "satellite"  # satellite | drone
    notes: str = ""
    extra: Dict[str, float] = field(default_factory=dict)


PRESETS: Dict[str, SensorPreset] = {p.key: p for p in [
    SensorPreset("S2_L2A_10", "Sentinel-2 L2A (B2,B3,B4,B5,B6,B7,B8,B8A,B11,B12 stack)",
                 {"blue": 1, "green": 2, "red": 3, "rededge": 4, "rededge2": 5, "rededge3": 6,
                  "nir": 7, "nir2": 8, "swir1": 9, "swir2": 10},
                 scale=1e-4, offset=0.0,
                 notes="Processing baseline >=04.00 (after Jan 2022) adds a -1000 DN offset: set offset=-0.1."),
    SensorPreset("S2_L2A_FULL", "Sentinel-2 L2A (all 12 bands B1..B12, no B10)",
                 {"coastal": 1, "blue": 2, "green": 3, "red": 4, "rededge": 5, "rededge2": 6, "rededge3": 7,
                  "nir": 8, "nir2": 9, "wv": 10, "swir1": 11, "swir2": 12}, scale=1e-4),
    SensorPreset("L89_C2L2", "Landsat 8/9 Collection 2 Level-2 (SR_B1..SR_B7)",
                 {"coastal": 1, "blue": 2, "green": 3, "red": 4, "nir": 5, "swir1": 6, "swir2": 7},
                 scale=2.75e-5, offset=-0.2,
                 notes="Add ST_B10 as band 8 and map 'tir' to use thermal indices (EBBI)."),
    SensorPreset("L57_C2L2", "Landsat 5/7 Collection 2 Level-2 (SR_B1,B2,B3,B4,B5,B7)",
                 {"blue": 1, "green": 2, "red": 3, "nir": 4, "swir1": 5, "swir2": 6},
                 scale=2.75e-5, offset=-0.2),
    SensorPreset("PLANET_4B", "PlanetScope 4-band SR", {"blue": 1, "green": 2, "red": 3, "nir": 4}, scale=1e-4),
    SensorPreset("PLANET_8B", "PlanetScope SuperDove 8-band SR",
                 {"coastal": 1, "blue": 2, "green_i": 3, "green": 4, "yellow": 5, "red": 6, "rededge": 7, "nir": 8},
                 scale=1e-4),
    SensorPreset("DRONE_RGB", "Drone RGB orthomosaic (R,G,B[,A])", {"red": 1, "green": 2, "blue": 3},
                 scale=1 / 255.0, platform="drone",
                 notes="Only RGB indices (VARI, ExG, GLI ...) are available. 16-bit data: scale=1/65535."),
    SensorPreset("DJI_P4M", "DJI P4 Multispectral / Mavic 3M (G,R,RE,NIR)",
                 {"green": 1, "red": 2, "rededge": 3, "nir": 4}, scale=1.0, platform="drone",
                 notes="Reflectance maps from DJI Terra / Pix4D are already 0-1."),
    SensorPreset("MICASENSE", "MicaSense RedEdge / Altum (B,G,R,NIR,RE)",
                 {"blue": 1, "green": 2, "red": 3, "nir": 4, "rededge": 5}, scale=1.0, platform="drone"),
    SensorPreset("CUSTOM", "Custom (set the band mapping yourself)", {}, scale=1.0),
]}

GENERIC_BANDS = ["coastal", "blue", "green", "red", "rededge", "nir", "swir1", "swir2", "tir"]


def get_preset(key: str) -> SensorPreset:
    return PRESETS[key]


def guess_preset(band_count: int, dtype: str) -> Optional[str]:
    """Best-effort guess from band count and data type (user should confirm)."""
    if band_count in (3, 4) and dtype == "uint8":
        return "DRONE_RGB"
    if band_count == 10:
        return "S2_L2A_10"
    if band_count == 12:
        return "S2_L2A_FULL"
    if band_count in (7, 8) and dtype in ("uint16", "int16"):
        return "L89_C2L2"
    if band_count == 6:
        return "L57_C2L2"
    if band_count == 4:
        return "PLANET_4B"
    if band_count == 5:
        return "MICASENSE"
    return None
