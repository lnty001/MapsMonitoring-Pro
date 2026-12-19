import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def test_gui_starts_and_runs_demo(qtbot=None):
    from PySide6.QtWidgets import QApplication
    from mapsmon.gui.main_window import MainWindow
    app = QApplication.instance() or QApplication([])
    w = MainWindow()
    w._load_demo()
    assert len(w.scenes) == 2
    assert w.tabs.count() == 7
    from mapsmon import workflows as wf
    res = wf.run_mine_monitoring(w.scenes, w._years(), w.outdir + "_test", lease_geojson=w.lease_edit.text())
    w._add_sections(res["sections"])
    assert w.fig_combo.count() > 0
    w._show_figure(0)
    w.close()
