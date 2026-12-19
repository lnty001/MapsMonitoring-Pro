"""Modern visual theme: deep-navy sidebar, clean light workspace, teal accent."""
from __future__ import annotations

PALETTE = {
    "sidebar": "#0b1324",
    "sidebar_hover": "#16213a",
    "sidebar_active": "#1c2b4a",
    "sidebar_text": "#94a3b8",
    "bg": "#f1f5f9",
    "card": "#ffffff",
    "border": "#e2e8f0",
    "text": "#0f172a",
    "muted": "#64748b",
    "accent": "#0d9488",
    "accent_2": "#0ea5e9",
    "accent_dark": "#0f766e",
    "accent_soft": "#ccfbf1",
    "danger": "#e11d48",
}

QSS = """
* {{ font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", "Roboto", sans-serif; font-size: 10pt; color: {text}; }}
QMainWindow, QWidget#workspace {{ background: {bg}; }}
QToolTip {{ background: {sidebar}; color: #f8fafc; border: none; padding: 6px 8px; border-radius: 6px; }}

/* ---------- sidebar ---------- */
QFrame#sidebar {{ background: {sidebar}; border: none; }}
QLabel#brand {{ color: #f8fafc; font-size: 15pt; font-weight: 700; padding: 0 0 0 4px; }}
QLabel#brandSub {{ color: {sidebar_text}; font-size: 8.5pt; padding: 0 0 0 4px; }}
QLabel#navSection {{ color: #475569; font-size: 8pt; font-weight: 700; letter-spacing: 1px; padding: 14px 0 4px 18px; }}
QListWidget#nav {{ background: transparent; border: none; outline: 0; }}
QListWidget#nav::item {{ color: {sidebar_text}; padding: 11px 14px; margin: 2px 10px; border-radius: 10px; }}
QListWidget#nav::item:hover {{ background: {sidebar_hover}; color: #e2e8f0; }}
QListWidget#nav::item:selected {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {accent}, stop:1 {accent_2});
                                  color: #ffffff; font-weight: 600; }}
QLabel#sideFoot {{ color: #475569; font-size: 8pt; padding: 10px 18px; }}

/* ---------- headers & cards ---------- */
QLabel#pageTitle {{ font-size: 19pt; font-weight: 700; color: {text}; }}
QLabel#pageSub {{ color: {muted}; font-size: 10pt; }}
QFrame#card {{ background: {card}; border: 1px solid {border}; border-radius: 14px; }}
QLabel#cardTitle {{ font-size: 11pt; font-weight: 650; color: {text}; }}
QLabel#hint {{ color: {muted}; }}
QLabel#chip {{ background: {accent_soft}; color: {accent_dark}; border-radius: 10px; padding: 3px 10px; font-weight: 600; font-size: 8.5pt; }}
QLabel#chipOff {{ background: #fee2e2; color: #b91c1c; border-radius: 10px; padding: 3px 10px; font-weight: 600; font-size: 8.5pt; }}
QGroupBox {{ background: {card}; border: 1px solid {border}; border-radius: 14px; margin-top: 18px; padding: 18px 14px 12px 14px; font-weight: 650; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 14px; top: 2px; padding: 0 4px; color: {text}; }}

/* ---------- inputs ---------- */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit {{
  background: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px; padding: 6px 9px; selection-background-color: {accent}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border: 2px solid {accent}; padding: 5px 8px; }}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{ border-color: #94a3b8; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url(@ASSETS@/chevron.png); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: #ffffff; border: 1px solid {border}; border-radius: 8px; selection-background-color: {accent_soft}; selection-color: {text}; padding: 4px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 18px; border: none; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid #94a3b8; background: #fff; }}
QCheckBox::indicator:checked {{ background: {accent}; border-color: {accent}; image: url(@ASSETS@/check.png); }}
QListWidget#results::indicator, QTreeWidget::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid #94a3b8; background: #fff; }}
QListWidget#results::indicator:checked, QTreeWidget::indicator:checked {{ background: {accent}; border-color: {accent}; image: url(@ASSETS@/check.png); }}
QTreeWidget::indicator:indeterminate {{ background: {accent_soft}; border-color: {accent}; }}

/* ---------- buttons ---------- */
QPushButton {{ background: #ffffff; border: 1px solid #cbd5e1; border-radius: 9px; padding: 8px 16px; font-weight: 600; color: #1e293b; }}
QPushButton:hover {{ background: #f8fafc; border-color: {accent}; color: {accent_dark}; }}
QPushButton:pressed {{ background: {accent_soft}; }}
QPushButton#primary {{ border: none; color: #ffffff; padding: 11px 22px; font-size: 10.5pt;
  background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {accent}, stop:1 {accent_2}); }}
QPushButton#primary:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {accent_dark}, stop:1 #0284c7); color: #ffffff; }}
QPushButton#primary:disabled {{ background: #94a3b8; }}
QPushButton#ghost {{ background: transparent; border: none; color: {accent_dark}; padding: 6px 10px; }}
QPushButton#ghost:hover {{ background: {accent_soft}; }}
QPushButton#icon {{ padding: 6px; min-width: 30px; }}

/* ---------- tables, trees, lists ---------- */
QTableWidget, QTreeWidget, QListWidget#results {{ background: #ffffff; border: 1px solid {border}; border-radius: 12px;
  gridline-color: #f1f5f9; alternate-background-color: #f8fafc; selection-background-color: {accent_soft}; selection-color: {text}; }}
QTreeWidget::item, QListWidget#results::item {{ padding: 5px 4px; }}
QTreeWidget::item:hover, QTableWidget::item:hover {{ background: #f1f5f9; }}
QHeaderView::section {{ background: #f8fafc; color: {muted}; border: none; border-bottom: 1px solid {border};
  padding: 8px 6px; font-weight: 700; font-size: 8.5pt; text-transform: uppercase; }}
QTableCornerButton::section {{ background: #f8fafc; border: none; }}

/* ---------- console ---------- */
QPlainTextEdit#console {{ background: {sidebar}; color: #a7f3d0; border: none; border-radius: 12px; padding: 10px;
  font-family: "Cascadia Code", "Consolas", "DejaVu Sans Mono", monospace; font-size: 9pt; }}

/* ---------- misc ---------- */
QSplitter::handle {{ background: transparent; width: 6px; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #cbd5e1; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #94a3b8; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #cbd5e1; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QMenuBar {{ background: {card}; border-bottom: 1px solid {border}; padding: 2px 6px; }}
QMenuBar::item {{ padding: 6px 10px; border-radius: 6px; }}
QMenuBar::item:selected {{ background: {accent_soft}; }}
QMenu {{ background: #ffffff; border: 1px solid {border}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {accent_soft}; color: {text}; }}
QToolBar {{ background: {card}; border: none; spacing: 2px; }}
QToolButton {{ border-radius: 6px; padding: 4px; }}
QToolButton:hover {{ background: {accent_soft}; }}
QStatusBar {{ background: {card}; border-top: 1px solid {border}; color: {muted}; }}
QProgressBar {{ background: #e2e8f0; border: none; border-radius: 4px; height: 6px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ border-radius: 4px; background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {accent}, stop:1 {accent_2}); }}
QDialog, QMessageBox {{ background: {card}; }}
""".format(**PALETTE)


def apply(app) -> None:
    from PySide6.QtGui import QFont
    app.setStyle("Fusion")
    f = QFont("Segoe UI", 10)
    app.setFont(f)
    import os
    assets = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "assets")).replace("\\", "/")
    app.setStyleSheet(QSS.replace("@ASSETS@", assets))
