"""MapsMonitoring Pro desktop interface (PySide6)."""
from __future__ import annotations

import os
import sys
import tempfile
import traceback
from typing import List, Optional


from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from PySide6.QtCore import QObject, QThread, Qt, QUrl, Signal  # noqa: E402
from PySide6.QtGui import QAction, QDesktopServices, QIcon  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QSplitter,
    QTableWidget, QTableWidgetItem, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .. import APP_NAME, __version__, indices as ix, report as rp, workflows as wf  # noqa: E402
from ..raster import Scene  # noqa: E402
from ..sensors import GENERIC_BANDS, PRESETS  # noqa: E402


# ----------------------------------------------------------------------------------------------- worker
class Worker(QObject):
    finished = Signal(object)
    failed = Signal(str)
    log = Signal(str)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs

    def run(self):
        try:
            self.finished.emit(self.fn(*self.args, log=self.log.emit, **self.kwargs))
        except Exception as e:  # pragma: no cover - surfaced in the GUI
            self.failed.emit(f"{e}\n\n{traceback.format_exc()}")


# ----------------------------------------------------------------------------------------------- dialogs
class BandMapDialog(QDialog):
    def __init__(self, scene: Scene, band_count: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Band mapping - {scene.label}")
        self.scene = scene
        lay = QFormLayout(self)
        self.combos = {}
        for g in GENERIC_BANDS:
            cb = QComboBox()
            cb.addItem("(none)", 0)
            for i in range(1, band_count + 1):
                cb.addItem(f"Band {i}", i)
            cb.setCurrentIndex(scene.bands.get(g, 0))
            self.combos[g] = cb
            lay.addRow(g, cb)
        self.scale = QLineEdit(repr(scene.scale))
        self.offset = QLineEdit(repr(scene.offset))
        lay.addRow("Scale (reflectance = DN*scale+offset)", self.scale)
        lay.addRow("Offset", self.offset)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)

    def apply(self):
        self.scene.bands = {g: cb.currentData() for g, cb in self.combos.items() if cb.currentData()}
        txt = self.scale.text().strip()
        if "/" in txt:  # allows 1/255 or 1/65535
            a, b = txt.split("/", 1)
            self.scene.scale = float(a) / float(b)
        else:
            self.scene.scale = float(txt)
        self.scene.offset = float(self.offset.text())


# ----------------------------------------------------------------------------------------------- main
class MainWindow(QMainWindow):
    COLS = ["Label", "Year", "Sensor preset", "File"]

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1500, 920)
        self.scenes: List[Scene] = []
        self.sections: List[rp.Section] = []
        self.last_lulc = None
        self.ee_ready = False
        self._threads = []
        self.outdir = os.path.join(os.path.expanduser("~"), "MapsMonitoringPro_output")

        split = QSplitter(Qt.Horizontal)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._tab_data(), "1  Data")
        self.tabs.addTab(self._tab_indices(), "2  Indices")
        self.tabs.addTab(self._tab_lulc(), "3  LULC && change")
        self.tabs.addTab(self._tab_urban(), "4  Urban sprawl")
        self.tabs.addTab(self._tab_mine(), "5  Mine monitoring")
        self.tabs.addTab(self._tab_gee(), "6  Earth Engine")
        self.tabs.addTab(self._tab_report(), "7  Report")
        split.addWidget(self.tabs)

        right = QWidget()
        rl = QVBoxLayout(right)
        top = QHBoxLayout()
        top.addWidget(QLabel("Map / chart:"))
        self.fig_combo = QComboBox()
        self.fig_combo.currentIndexChanged.connect(self._show_figure)
        top.addWidget(self.fig_combo, 1)
        b = QPushButton("Save PNG...")
        b.clicked.connect(self._save_png)
        top.addWidget(b)
        rl.addLayout(top)
        self.canvas = FigureCanvasQTAgg(Figure(figsize=(7, 6)))
        rl.addWidget(NavigationToolbar2QT(self.canvas, self))
        rl.addWidget(self.canvas, 4)
        self.logbox = QPlainTextEdit()
        self.logbox.setReadOnly(True)
        rl.addWidget(self.logbox, 1)
        split.addWidget(right)
        split.setSizes([620, 880])
        self.setCentralWidget(split)
        self._figs = []
        self._menu()
        self.log(f"Welcome to {APP_NAME}. Add imagery in tab 1 (or Help > Load demo data), then run a workflow.")

    # ------------------------------------------------------------------------------------------- helpers
    def _menu(self):
        m = self.menuBar().addMenu("&File")
        a = QAction("Set output folder...", self)
        a.triggered.connect(self._pick_outdir)
        m.addAction(a)
        a = QAction("Open output folder", self)
        a.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.outdir)))
        m.addAction(a)
        m.addSeparator()
        a = QAction("Quit", self)
        a.triggered.connect(self.close)
        m.addAction(a)
        h = self.menuBar().addMenu("&Help")
        a = QAction("Load demo data", self)
        a.triggered.connect(self._load_demo)
        h.addAction(a)
        a = QAction("Index reference", self)
        a.triggered.connect(self._index_help)
        h.addAction(a)
        a = QAction("About", self)
        a.triggered.connect(lambda: QMessageBox.about(
            self, APP_NAME, f"{APP_NAME} {__version__}\nLULC, urban sprawl and mine environment monitoring "
            "for drone and satellite imagery, with a Google Earth Engine link for big jobs."))
        h.addAction(a)

    def log(self, msg: str):
        self.logbox.appendPlainText(msg)

    def _run(self, fn, *args, on_done=None, **kwargs):
        th = QThread(self)
        w = Worker(fn, *args, **kwargs)
        w.moveToThread(th)
        th.started.connect(w.run)
        w.log.connect(self.log)

        def done(res):
            th.quit()
            QApplication.restoreOverrideCursor()
            if on_done:
                on_done(res)
            self.log("Done.")

        def fail(msg):
            th.quit()
            QApplication.restoreOverrideCursor()
            self.log("ERROR: " + msg.splitlines()[0])
            QMessageBox.critical(self, "Error", msg[:3000])

        w.finished.connect(done)
        w.failed.connect(fail)
        th.finished.connect(lambda: self._threads.remove((th, w)) if (th, w) in self._threads else None)
        self._threads.append((th, w))
        QApplication.setOverrideCursor(Qt.BusyCursor)
        th.start()

    def _add_sections(self, sections):
        for s in sections:
            self.sections.append(s)
            for f in s.figures:
                self._figs.append(f)
                self.fig_combo.addItem(f.axes[0].get_title() if f.axes else f"Figure {len(self._figs)}")
            it = QListWidgetItem(f"{s.title}  ({len(s.figures)} figures, {len(s.tables)} tables)")
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked)
            self.section_list.addItem(it)
        if self._figs:
            self.fig_combo.setCurrentIndex(len(self._figs) - len(sections[-1].figures) if sections[-1].figures
                                           else len(self._figs) - 1)

    def _show_figure(self, i):
        if i < 0 or i >= len(self._figs):
            return
        src = self._figs[i]
        self.canvas.figure = src
        src.set_canvas(self.canvas)
        self.canvas.draw_idle()
        self.canvas.resize(self.canvas.size())

    def _save_png(self):
        i = self.fig_combo.currentIndex()
        if i < 0:
            return
        p, _ = QFileDialog.getSaveFileName(self, "Save figure", self.outdir, "PNG (*.png)")
        if p:
            self._figs[i].savefig(p, dpi=300, bbox_inches="tight")

    def _pick_outdir(self):
        d = QFileDialog.getExistingDirectory(self, "Output folder", self.outdir)
        if d:
            self.outdir = d
            self.out_edit.setText(d)

    def _need(self, n=1) -> bool:
        if len(self.scenes) < n:
            QMessageBox.warning(self, APP_NAME, f"Add at least {n} image(s) in the Data tab first.")
            return False
        return True

    def _file_row(self, edit: QLineEdit, caption: str, filt: str = "GeoJSON (*.geojson *.json)"):
        row = QHBoxLayout()
        row.addWidget(edit, 1)
        b = QPushButton("...")
        b.setFixedWidth(32)
        b.clicked.connect(lambda: edit.setText(QFileDialog.getOpenFileName(self, caption, "", filt)[0] or edit.text()))
        row.addWidget(b)
        return row

    def _years(self):
        return [s.year if s.year is not None else i for i, s in enumerate(self.scenes)]

    # ------------------------------------------------------------------------------------------- tab 1
    def _tab_data(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("<b>Images</b> - satellite scenes (Sentinel-2, Landsat, Planet...) or drone "
                             "orthomosaics (RGB or multispectral). Add one per date, oldest first."))
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.itemChanged.connect(self._table_edit)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        for txt, fn in [("Add images...", self._add_images), ("Remove", self._remove_image),
                        ("Band mapping...", self._band_map), ("Image info", self._image_info)]:
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        g = QGroupBox("Settings")
        f = QFormLayout(g)
        self.preset_combo = QComboBox()
        for k, p in PRESETS.items():
            self.preset_combo.addItem(p.name, k)
        b = QPushButton("Apply preset to selected")
        b.clicked.connect(self._apply_preset)
        pr = QHBoxLayout()
        pr.addWidget(self.preset_combo, 1)
        pr.addWidget(b)
        f.addRow("Sensor preset", pr)
        self.factor = QSpinBox()
        self.factor.setRange(1, 64)
        self.factor.setValue(1)
        self.factor.setToolTip("Analyse at 1/N resolution. Use 4-16 for large drone orthomosaics.")
        f.addRow("Analysis downsampling (1 = full res)", self.factor)
        self.out_edit = QLineEdit(self.outdir)
        self.out_edit.editingFinished.connect(lambda: setattr(self, "outdir", self.out_edit.text()))
        orow = QHBoxLayout()
        orow.addWidget(self.out_edit, 1)
        b = QPushButton("...")
        b.setFixedWidth(32)
        b.clicked.connect(self._pick_outdir)
        orow.addWidget(b)
        f.addRow("Output folder", orow)
        self.aoi_edit = QLineEdit()
        f.addRow("Study area (optional GeoJSON)", self._file_row(self.aoi_edit, "Study area"))
        lay.addWidget(g)
        b = QPushButton("Load demo data (synthetic town + open-pit mine, 2018 and 2024)")
        b.clicked.connect(self._load_demo)
        lay.addWidget(b)
        lay.addStretch()
        return w

    def _refresh_table(self):
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.scenes))
        for r, s in enumerate(self.scenes):
            vals = [s.label, "" if s.year is None else str(s.year), s.preset, s.path]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c >= 2:
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                self.table.setItem(r, c, it)
        self.table.blockSignals(False)
        self.scene_combo.clear()
        self.scene_combo.addItems([s.label for s in self.scenes])

    def _table_edit(self, item):
        s = self.scenes[item.row()]
        if item.column() == 0:
            s.label = item.text().strip() or s.label
        elif item.column() == 1:
            try:
                s.year = float(item.text()) if item.text().strip() else None
                if s.year is not None and s.year.is_integer():
                    s.year = int(s.year)
            except ValueError:
                pass
        self.scene_combo.clear()
        self.scene_combo.addItems([x.label for x in self.scenes])

    def _add_images(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Add images", "",
                                                "Rasters (*.tif *.tiff *.jp2 *.img *.vrt *.dat);;All files (*)")
        import re
        for p in paths:
            try:
                s = Scene.open(p)
                m = re.search(r"(19|20)\d{2}", os.path.basename(p))
                s.year = int(m.group(0)) if m else None
                self.scenes.append(s)
                self.log(f"Added {p} (guessed preset {s.preset} - check it)")
            except Exception as e:
                QMessageBox.warning(self, "Cannot open", f"{p}\n{e}")
        self.scenes.sort(key=lambda s: (s.year is None, s.year or 0))
        self._refresh_table()

    def _selected(self) -> Optional[int]:
        r = self.table.currentRow()
        return r if 0 <= r < len(self.scenes) else None

    def _remove_image(self):
        r = self._selected()
        if r is not None:
            self.scenes.pop(r)
            self._refresh_table()

    def _apply_preset(self):
        key = self.preset_combo.currentData()
        rows = {i.row() for i in self.table.selectedItems()} or set(range(len(self.scenes)))
        for r in rows:
            p = PRESETS[key]
            s = self.scenes[r]
            s.preset, s.bands, s.scale, s.offset = key, dict(p.bands), p.scale, p.offset
            if p.notes:
                self.log(f"{p.name}: {p.notes}")
        self._refresh_table()

    def _band_map(self):
        r = self._selected()
        if r is None:
            return
        s = self.scenes[r]
        d = BandMapDialog(s, s.info()["count"], self)
        if d.exec():
            d.apply()
            s.preset = "CUSTOM" if s.preset == "CUSTOM" else s.preset
            self.log(f"{s.label}: bands {s.bands}, scale {s.scale}, offset {s.offset}")

    def _image_info(self):
        r = self._selected()
        if r is None:
            return
        info = self.scenes[r].info()
        QMessageBox.information(self, "Image info", "\n".join(f"{k}: {v}" for k, v in info.items()))

    def _load_demo(self):
        from ..demo import make_demo
        d = make_demo(os.path.join(tempfile.gettempdir(), "mapsmon_demo"))
        self.scenes = [Scene.open(p, preset="S2_L2A_10", year=y, label=f"demo_{y}")
                       for p, y in zip(d["scenes"], d["years"])]
        self.lease_edit.setText(d["lease"])
        self.train_edit.setText(d["training"])
        self.pop_edit.setText("50000, 72000")
        self._refresh_table()
        self.log("Demo loaded: Sentinel-2-like scenes 2018 and 2024, mine lease and training points filled in.")

    # ------------------------------------------------------------------------------------------- tab 2
    def _tab_indices(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        r = QHBoxLayout()
        r.addWidget(QLabel("Image:"))
        self.scene_combo = QComboBox()
        r.addWidget(self.scene_combo, 1)
        lay.addLayout(r)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Index", "Bands", "Use"])
        self.tree.header().setSectionResizeMode(2, QHeaderView.Stretch)
        for cat in ix.CATEGORIES:
            top = QTreeWidgetItem([cat])
            top.setFlags(top.flags() | Qt.ItemIsAutoTristate | Qt.ItemIsUserCheckable)
            top.setCheckState(0, Qt.Unchecked)
            for spec in ix.list_indices(cat):
                it = QTreeWidgetItem([spec.key, ", ".join(spec.bands), spec.description])
                it.setToolTip(0, f"{spec.name}\n{spec.ee_expression}\n{spec.reference}")
                it.setToolTip(2, spec.description)
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(0, Qt.Checked if spec.key in ("NDVI", "NDBI", "MNDWI", "BSI") else Qt.Unchecked)
                top.addChild(it)
            self.tree.addTopLevelItem(top)
        self.tree.expandAll()
        self.tree.resizeColumnToContents(0)
        lay.addWidget(self.tree)
        r = QHBoxLayout()
        b = QPushButton("Select all possible for this image")
        b.clicked.connect(self._select_possible)
        r.addWidget(b)
        b = QPushButton("Compute selected indices")
        b.setStyleSheet("font-weight:bold")
        b.clicked.connect(self._run_indices)
        r.addWidget(b)
        lay.addLayout(r)
        return w

    def _checked_indices(self):
        keys = []
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for j in range(top.childCount()):
                if top.child(j).checkState(0) == Qt.Checked:
                    keys.append(top.child(j).text(0))
        return keys

    def _select_possible(self):
        i = self.scene_combo.currentIndex()
        if i < 0:
            return
        ok = {s.key for s in self.scenes[i].available_indices()}
        for a in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(a)
            for j in range(top.childCount()):
                c = top.child(j)
                c.setCheckState(0, Qt.Checked if c.text(0) in ok else Qt.Unchecked)

    def _run_indices(self):
        if not self._need():
            return
        s = self.scenes[max(self.scene_combo.currentIndex(), 0)]
        keys = [k for k in self._checked_indices() if set(ix.INDICES[k].bands) <= set(s.bands)]
        if not keys:
            QMessageBox.warning(self, APP_NAME, "None of the selected indices can be computed with this image's bands.")
            return
        out = os.path.join(self.outdir, "indices")
        self._run(wf.run_indices, s, keys, out, factor=self.factor.value(),
                  on_done=lambda sec: (self._add_sections([sec]), self.log(f"GeoTIFFs written to {out}")))

    # ------------------------------------------------------------------------------------------- tab 3
    def _tab_lulc(self):
        w = QWidget()
        f = QFormLayout(w)
        f.addRow(QLabel("Classifies every image in the Data tab and compares the first and last dates."))
        self.method = QComboBox()
        self.method.addItem("Index rules (fast, no training needed)", "rules")
        self.method.addItem("Random Forest (supervised, most accurate)", "random_forest")
        self.method.addItem("K-means clusters (unsupervised)", "kmeans")
        f.addRow("Method", self.method)
        self.train_edit = QLineEdit()
        f.addRow("Training GeoJSON (Random Forest)", self._file_row(self.train_edit, "Training data"))
        self.class_field = QLineEdit("class")
        f.addRow("Class field (1 water, 2 dense veg, 3 sparse veg, 4 built-up, 5 bare, 6 mine)", self.class_field)
        self.smooth = QSpinBox()
        self.smooth.setRange(1, 15)
        self.smooth.setSingleStep(2)
        self.smooth.setValue(3)
        f.addRow("Majority filter window (px)", self.smooth)
        b = QPushButton("Run classification and change detection")
        b.setStyleSheet("font-weight:bold")
        b.clicked.connect(self._run_lulc)
        f.addRow(b)
        return w

    def _run_lulc(self):
        if not self._need():
            return

        def done(res):
            self.last_lulc = res
            self._add_sections(res["sections"])

        self._run(wf.run_lulc, self.scenes, os.path.join(self.outdir, "lulc"), method=self.method.currentData(),
                  factor=self.factor.value(), training_geojson=self.train_edit.text() or None,
                  class_field=self.class_field.text() or "class", smooth=self.smooth.value(),
                  aoi_geojson=self.aoi_edit.text() or None, on_done=done)

    # ------------------------------------------------------------------------------------------- tab 4
    def _tab_urban(self):
        w = QWidget()
        f = QFormLayout(w)
        f.addRow(QLabel("Built-up land per date -> growth rate, UEII, Shannon entropy, landscape metrics,\n"
                        "infill / edge / leapfrog growth types and SDG 11.3.1 (if population given)."))
        self.pop_edit = QLineEdit()
        self.pop_edit.setPlaceholderText("e.g. 120000, 165000  (one per image, optional)")
        f.addRow("Population per date", self.pop_edit)
        self.centre_edit = QLineEdit()
        self.centre_edit.setPlaceholderText("x, y in the image CRS (optional, default image centre)")
        f.addRow("City centre", self.centre_edit)
        self.reuse = QCheckBox("Re-use last LULC classification if available")
        self.reuse.setChecked(True)
        f.addRow(self.reuse)
        b = QPushButton("Run urban sprawl analysis")
        b.setStyleSheet("font-weight:bold")
        b.clicked.connect(self._run_urban)
        f.addRow(b)
        return w

    def _run_urban(self):
        if not self._need(2):
            return
        pop = [float(x) for x in self.pop_edit.text().replace(";", ",").split(",") if x.strip()] or None
        centre = None
        if self.centre_edit.text().strip():
            centre = tuple(float(x) for x in self.centre_edit.text().split(",")[:2])
        lulc = self.last_lulc if self.reuse.isChecked() and self.last_lulc and \
            len(self.last_lulc["maps"]) == len(self.scenes) else None

        def done(res):
            self.last_lulc = res
            self._add_sections(res["sections"][-1:] if lulc else res["sections"])

        self._run(wf.run_urban_sprawl, self.scenes, self._years(), os.path.join(self.outdir, "urban"),
                  factor=self.factor.value(), population=pop, method=self.method.currentData(), lulc=lulc,
                  centre_xy=centre, aoi_geojson=self.aoi_edit.text() or None, on_done=done)

    # ------------------------------------------------------------------------------------------- tab 5
    def _tab_mine(self):
        w = QWidget()
        f = QFormLayout(w)
        f.addRow(QLabel("Disturbed land (pits, dumps, tailings, roads) per date -> mine expansion,\n"
                        "rehabilitation, vegetation impact rings, pit-lake turbidity and mine index maps."))
        self.lease_edit = QLineEdit()
        f.addRow("Mine lease / AOI GeoJSON (recommended)", self._file_row(self.lease_edit, "Mine lease"))
        self.bsi = QDoubleSpinBox()
        self.bsi.setRange(-1, 1)
        self.bsi.setSingleStep(0.05)
        self.bsi.setValue(0.10)
        f.addRow("Bare Soil Index threshold", self.bsi)
        self.ndvi_max = QDoubleSpinBox()
        self.ndvi_max.setRange(-1, 1)
        self.ndvi_max.setSingleStep(0.05)
        self.ndvi_max.setValue(0.20)
        f.addRow("Max NDVI for disturbed land", self.ndvi_max)
        b = QPushButton("Run mine monitoring")
        b.setStyleSheet("font-weight:bold")
        b.clicked.connect(self._run_mine)
        f.addRow(b)
        return w

    def _run_mine(self):
        if not self._need():
            return
        self._run(wf.run_mine_monitoring, self.scenes, self._years(), os.path.join(self.outdir, "mine"),
                  factor=self.factor.value(), lease_geojson=self.lease_edit.text() or None,
                  bsi_min=self.bsi.value(), ndvi_max=self.ndvi_max.value(),
                  on_done=lambda res: self._add_sections(res["sections"]))

    # ------------------------------------------------------------------------------------------- tab 6
    def _tab_gee(self):
        from .gee_tab import GeeTab
        self.gee_tab = GeeTab(self)
        return self.gee_tab

    # ------------------------------------------------------------------------------------------- tab 7
    def _tab_report(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        f = QFormLayout()
        self.r_title = QLineEdit("Land Use / Land Cover Monitoring Report")
        self.r_sub = QLineEdit()
        self.r_author = QLineEdit()
        self.r_org = QLineEdit()
        self.r_logo = QLineEdit()
        self.r_intro = QPlainTextEdit()
        self.r_intro.setPlaceholderText("Introduction / study area description / conclusions (optional)")
        self.r_intro.setMaximumHeight(110)
        f.addRow("Title", self.r_title)
        f.addRow("Subtitle / site", self.r_sub)
        f.addRow("Author", self.r_author)
        f.addRow("Organisation", self.r_org)
        f.addRow("Logo (PNG)", self._file_row(self.r_logo, "Logo", "Images (*.png *.jpg)"))
        f.addRow("Introduction", self.r_intro)
        lay.addLayout(f)
        lay.addWidget(QLabel("Results to include (tick / untick):"))
        self.section_list = QListWidget()
        lay.addWidget(self.section_list)
        r = QHBoxLayout()
        self.r_pdf = QCheckBox("Also make PDF")
        self.r_pdf.setChecked(True)
        r.addWidget(self.r_pdf)
        b = QPushButton("Clear results")
        b.clicked.connect(self._clear_sections)
        r.addWidget(b)
        b = QPushButton("Generate report")
        b.setStyleSheet("font-weight:bold")
        b.clicked.connect(self._make_report)
        r.addWidget(b)
        lay.addLayout(r)
        return w

    def _clear_sections(self):
        self.sections.clear()
        self.section_list.clear()
        self._figs.clear()
        self.fig_combo.clear()

    def _make_report(self):
        secs = [s for i, s in enumerate(self.sections) if self.section_list.item(i).checkState() == Qt.Checked]
        if not secs:
            QMessageBox.warning(self, APP_NAME, "Run at least one analysis first.")
            return
        if self.r_intro.toPlainText().strip():
            secs = [rp.Section("Introduction", self.r_intro.toPlainText().strip())] + secs
        out = os.path.join(self.outdir, "report")

        def build(log):
            log("Building report...")
            return wf.build_report(secs, out, self.r_title.text(), self.r_sub.text(), self.r_author.text(),
                                   self.r_org.text(), pdf=self.r_pdf.isChecked(), logo=self.r_logo.text() or None)

        def done(res):
            self.log(f"Report: {res['html']}")
            QDesktopServices.openUrl(QUrl.fromLocalFile(res["html"]))

        self._run(build, on_done=done)

    def _index_help(self):
        txt = "\n\n".join(f"{s.key} - {s.name} [{s.category}]\n  {s.ee_expression}\n  {s.description} "
                          f"({s.reference})" for s in ix.list_indices())
        d = QDialog(self)
        d.setWindowTitle("Index reference")
        d.resize(800, 700)
        l = QVBoxLayout(d)
        t = QPlainTextEdit(txt)
        t.setReadOnly(True)
        l.addWidget(t)
        d.exec()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    icon = os.path.join(os.path.dirname(__file__), "..", "assets", "icon.png")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    w = MainWindow()
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
