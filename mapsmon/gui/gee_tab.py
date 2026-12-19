"""Earth Engine tab: run big regional / long-period jobs on Google's servers, bring results back."""
from __future__ import annotations

import json
import os

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox,
    QVBoxLayout, QWidget,
)

from .. import indices as ix, report as rp
from ..settings import load_settings, save_settings

JOBS = [
    ("Index time series (annual median over AOI)", "ts"),
    ("Urban sprawl series (built-up area per year, index rules)", "urban"),
    ("Mine sprawl series (disturbed area per year)", "mine"),
    ("LULC change with Google Dynamic World (10 m, 2015+)", "dw"),
    ("Long-term built-up 1975-2025 (JRC GHSL, 100 m)", "ghsl"),
    ("Random Forest classification on Earth Engine (needs training GeoJSON)", "rf"),
    ("Download composite + indices as GeoTIFF (small AOI)", "download"),
    ("Export composite + indices to Google Drive (large AOI)", "drive"),
]


class GeeTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        st = load_settings()
        lay = QVBoxLayout(self)
        lay.addWidget(main._hint(
            "Use Google Earth Engine for big jobs: large regions, many years, full Landsat archive (1984+) or "
            "Sentinel-2 (2017+).\nYou need a Google Cloud project registered for Earth Engine "
            "(free for research / non-commercial: code.earthengine.google.com/register)."))
        g = QGroupBox("Connection")
        f = QFormLayout(g)
        self.project = QLineEdit(st.get("ee_project", ""))
        self.project.setPlaceholderText("your-cloud-project-id")
        f.addRow("Cloud project ID", self.project)
        self.sa = QLineEdit(st.get("ee_service_account", ""))
        self.sa.setPlaceholderText("optional service-account key .json (for unattended use)")
        f.addRow("Service account key", self.main._file_row(self.sa, "Key", "JSON (*.json)"))
        r = QHBoxLayout()
        b = QPushButton("Connect / sign in")
        b.clicked.connect(self.connect)
        r.addWidget(b)
        self.status = QLabel("Not connected")
        r.addWidget(self.status, 1)
        f.addRow(r)
        lay.addWidget(g)

        g = QGroupBox("Job")
        f = QFormLayout(g)
        self.aoi = QLineEdit()
        self.aoi.setPlaceholderText("GeoJSON polygon (WGS84) or bbox: xmin, ymin, xmax, ymax")
        f.addRow("Area of interest", self.main._file_row(self.aoi, "AOI"))
        self.sensor = QComboBox()
        self.sensor.addItem("Sentinel-2 (10 m, 2017+)", "S2")
        self.sensor.addItem("Landsat 5/7/8/9 (30 m, 1984+)", "L")
        f.addRow("Sensor", self.sensor)
        yr = QHBoxLayout()
        self.y1 = QSpinBox()
        self.y1.setRange(1975, 2030)
        self.y1.setValue(2018)
        self.y2 = QSpinBox()
        self.y2.setRange(1975, 2030)
        self.y2.setValue(2024)
        self.step = QSpinBox()
        self.step.setRange(1, 10)
        self.step.setValue(1)
        for lab, wdg in [("from", self.y1), ("to", self.y2), ("step", self.step)]:
            yr.addWidget(QLabel(lab))
            yr.addWidget(wdg)
        f.addRow("Years", yr)
        self.job = QComboBox()
        for t, k in JOBS:
            self.job.addItem(t, k)
        f.addRow("Analysis", self.job)
        self.index = QComboBox()
        self.index.addItems([s.key for s in ix.list_indices() if s.category != "Drone RGB"])
        f.addRow("Index (time series)", self.index)
        self.scale = QSpinBox()
        self.scale.setRange(10, 1000)
        self.scale.setValue(30)
        f.addRow("Scale (m)", self.scale)
        r = QHBoxLayout()
        b = QPushButton("Run on Earth Engine")
        b.setObjectName("primary")
        b.clicked.connect(self.run)
        r.addWidget(b)
        b = QPushButton("Copy Code Editor script")
        b.clicked.connect(self.copy_script)
        r.addWidget(b)
        f.addRow(r)
        lay.addWidget(g)
        lay.addStretch()

    # --------------------------------------------------------------------------------------------
    def connect(self):
        from .. import gee
        proj = self.project.text().strip()
        if not proj:
            QMessageBox.warning(self, "Earth Engine", "Enter your Google Cloud project ID.")
            return
        save_settings({"ee_project": proj, "ee_service_account": self.sa.text().strip()})

        def job(log):
            log("Connecting to Earth Engine (a browser window may open for sign-in)...")
            return gee.initialize(proj, self.sa.text().strip() or None)

        def done(msg):
            self.main.ee_ready = True
            self.status.setText(msg)
            self.main._update_chips()

        self.main._run(job, on_done=done)

    def _aoi(self):
        from .. import gee
        t = self.aoi.text().strip()
        if os.path.exists(t):
            return gee.aoi_from_geojson(t)
        parts = [float(x) for x in t.replace(";", ",").split(",") if x.strip()]
        if len(parts) == 4:
            return gee.aoi_from_bbox(*parts)
        raise ValueError("Give a GeoJSON file or a bbox 'xmin, ymin, xmax, ymax' in degrees.")

    def run(self):
        if not self.main.ee_ready:
            QMessageBox.warning(self, "Earth Engine", "Connect first.")
            return
        from .. import gee
        kind = self.job.currentData()
        sensor = self.sensor.currentData()
        years = list(range(self.y1.value(), self.y2.value() + 1, self.step.value()))
        scale = self.scale.value()
        outdir = os.path.join(self.main.outdir, "earth_engine")
        os.makedirs(outdir, exist_ok=True)
        idx = self.index.currentText()
        train = self.main.train_edit.text().strip()

        def job(log):
            aoi = self._aoi()
            sname = "Sentinel-2" if sensor == "S2" else "Landsat"
            if kind == "ts":
                log(f"{idx} annual medians {years[0]}-{years[-1]}...")
                rows = gee.index_time_series(aoi, sensor, idx, years, scale=scale)
                sec = rp.Section(f"{idx} time series (Earth Engine, {sname})",
                                 f"Annual cloud-free median of {ix.INDICES[idx].name} averaged over the AOI.")
                sec.tables.append((f"{idx} per year", rows))
                sec.figures.append(rp.line_chart(rows, "year", [k for k in rows[0] if k != "year"],
                                                 f"{idx} trend", idx))
                return [sec]
            if kind in ("urban", "mine"):
                log(f"{kind} area per year {years[0]}-{years[-1]}...")
                rows = gee.mask_area_series(aoi, sensor, years, kind, scale=scale)
                from ..sprawl import annual_growth_rate
                for a, b in zip(rows, rows[1:]):
                    b["annual_growth_%"] = annual_growth_rate(a["area_ha"], b["area_ha"], b["year"] - a["year"])
                title = "Urban sprawl" if kind == "urban" else "Mine sprawl"
                sec = rp.Section(f"{title} series (Earth Engine, {sname})",
                                 "Built-up = NDBI>0, NDVI<0.2, MNDWI<0." if kind == "urban"
                                 else "Disturbed land = BSI>0.1 and NDVI<0.2.")
                sec.tables.append(("Area per year (ha)", rows))
                sec.figures.append(rp.bar_chart(rows, "year", ["area_ha"], f"{title} - area per year",
                                                colors=["#d7191c" if kind == "urban" else "#7b3294"]))
                return [sec]
            if kind == "dw":
                log(f"Dynamic World {years[0]} vs {years[-1]}...")
                r = gee.lulc_change_dynamic_world(aoi, years[0], years[-1], scale=max(scale, 10))
                sec = rp.Section("LULC change (Google Dynamic World)",
                                 f"Mode of Dynamic World labels for {years[0]} and {years[-1]}.")
                rows = [{"class": c, f"{years[0]} ha": r["area_ha_1"][c], f"{years[-1]} ha": r["area_ha_2"][c],
                         "change ha": r["area_ha_2"][c] - r["area_ha_1"][c]} for c in gee.DW_CLASSES]
                sec.tables.append(("Area per class", rows))
                sec.figures.append(rp.transition_heatmap(r["transition_ha"],
                                                         f"Dynamic World transitions {years[0]}-{years[-1]} (ha)"))
                for y, img in ((years[0], r["image1"]), (years[-1], r["image2"])):
                    p = os.path.join(outdir, f"dynamic_world_{y}.png")
                    try:
                        gee.thumbnail_png(img, aoi, p, {"min": 0, "max": 8, "palette": gee.DW_PALETTE})
                        log(f"Map saved: {p}")
                    except Exception as e:  # thumbnails are a convenience
                        log(f"Thumbnail failed: {e}")
                return [sec]
            if kind == "ghsl":
                eps = [y for y in range(1975, 2031, 5) if years[0] <= y <= years[-1]] or [1975, 2000, 2020]
                rows = gee.ghsl_built_series(aoi, eps)
                sec = rp.Section("Long-term built-up growth (JRC GHSL P2023A)",
                                 "Built-up surface from the Global Human Settlement Layer, 5-year epochs.")
                sec.tables.append(("Built-up surface (ha)", rows))
                sec.figures.append(rp.line_chart(rows, "year", ["built_up_ha"], "Built-up surface", "ha"))
                return [sec]
            if kind == "rf":
                if not train:
                    raise ValueError("Set a training GeoJSON in the LULC tab.")
                r = gee.random_forest(aoi, sensor, f"{years[-1]}-01-01", f"{years[-1] + 1}-01-01", train,
                                      scale=scale)
                p = os.path.join(outdir, f"rf_lulc_{years[-1]}.tif")
                try:
                    gee.download_geotiff(r["image"].toByte(), aoi, p, scale=scale)
                    log(f"Classified map: {p}")
                except Exception as e:
                    log(f"Too large to download directly ({e}); exporting to Drive instead.")
                    gee.export_drive(r["image"].toByte(), aoi, f"rf_lulc_{years[-1]}", scale=scale)
                sec = rp.Section("Random Forest LULC (Earth Engine)",
                                 f"Overall accuracy {r['overall_accuracy']:.3f}, kappa {r['kappa']:.3f}.")
                sec.tables.append(("Accuracy", [{"overall_accuracy": r["overall_accuracy"], "kappa": r["kappa"]}]))
                return [sec]
            if kind in ("download", "drive"):
                keys = gee.supported_indices(sensor)
                keys = [k for k in ("NDVI", "NDBI", "MNDWI", "BSI", "IOR", "CMR", "FMR", "IBI", "SAVI") if k in keys]
                img = gee.add_indices(gee.composite(sensor, aoi, f"{years[-1]}-01-01", f"{years[-1] + 1}-01-01"),
                                      keys).toFloat()
                name = f"{sensor}_composite_{years[-1]}"
                if kind == "download":
                    p = gee.download_geotiff(img, aoi, os.path.join(outdir, name + ".tif"), scale=scale)
                    log(f"Downloaded {p} - add it in the Data tab (preset: custom, bands as named).")
                else:
                    t = gee.export_drive(img, aoi, name, scale=scale)
                    log(f"Export started (task {t.id}). Check progress at code.earthengine.google.com/tasks.")
                return []
            raise ValueError(kind)

        self.main._run(job, on_done=lambda secs: secs and self.main._add_sections(secs))

    def copy_script(self):
        from .. import gee
        keys = [self.index.currentText()]
        QGuiApplication.clipboard().setText(gee.code_editor_script(keys))
        self.main.log("Earth Engine Code Editor script copied to clipboard.")
