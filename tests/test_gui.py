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


def test_report_figures_distinct_after_viewing(tmp_path):
    """Viewing figures in the GUI must not make every report figure the last-viewed one."""
    import hashlib
    from PySide6.QtWidgets import QApplication
    from mapsmon import report as rp, workflows as wf
    from mapsmon.gui.main_window import MainWindow
    app = QApplication.instance() or QApplication([])
    w = MainWindow()
    w._load_demo()
    res = wf.run_mine_monitoring(w.scenes, w._years(), str(tmp_path / "m"), lease_geojson=w.lease_edit.text())
    w._add_sections(res["sections"])
    for i in range(w.fig_combo.count()):
        w._show_figure(i)
    w._restore_sizes()
    figs = res["sections"][0].figures
    hashes = {hashlib.md5(rp.fig_to_png(f, dpi=40)).hexdigest() for f in figs}
    assert len(hashes) == len(figs)
    r = rp.Report(sections=res["sections"])
    r.to_pdf(str(tmp_path / "a.pdf"))
    r.to_pdf(str(tmp_path / "b.pdf"))
    assert not rp.fig_title(figs[0]).startswith("Figure")
    w.close()
