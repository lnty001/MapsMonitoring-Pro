"""Maps, charts and report production (self-contained HTML + PDF + CSV/JSON tables)."""
from __future__ import annotations

import base64
import csv
import datetime as _dt
import io
import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Optional, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, ListedColormap  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from .classify import CLASSES  # noqa: E402

from cycler import cycler  # noqa: E402

INK, MUTED, GRID = "#0f172a", "#64748b", "#e2e8f0"
SERIES = ["#0d9488", "#0ea5e9", "#f97316", "#8b5cf6", "#e11d48", "#84cc16", "#eab308", "#64748b"]
URBAN_STEPS = ["#fdba74", "#f97316", "#dc2626", "#991b1b", "#450a0a"]
MINE_STEPS = ["#c4b5fd", "#8b5cf6", "#6d28d9", "#4c1d95", "#2e1065"]
BASEMAP = LinearSegmentedColormap.from_list("basemap", ["#f8fafc", "#cbd5e1", "#64748b"])
plt.rcParams.update({
    "font.family": ["Segoe UI", "Inter", "DejaVu Sans"], "font.size": 9, "figure.dpi": 110,
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlecolor": INK, "axes.titlelocation": "left",
    "axes.titlepad": 12, "axes.labelcolor": "#334155", "axes.edgecolor": "#cbd5e1", "axes.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": False, "axes.prop_cycle": cycler(color=SERIES),
    "grid.color": GRID, "grid.linewidth": 0.8, "xtick.color": MUTED, "ytick.color": MUTED,
    "xtick.labelsize": 8, "ytick.labelsize": 8, "legend.frameon": True, "legend.framealpha": 0.92,
    "legend.edgecolor": GRID, "legend.fancybox": True, "figure.facecolor": "white", "savefig.facecolor": "white",
})


# ------------------------------------------------------------------------------------------ figures
def _extent(profile: Optional[dict]):
    if not profile:
        return None
    t = profile["transform"]
    return (t.c, t.c + t.a * profile["width"], t.f + t.e * profile["height"], t.f)


def _decorate(ax, profile, title):
    ax.set_title(title)
    if profile and profile.get("crs") is not None:
        ax.set_xlabel(str(profile["crs"]))
        ax.ticklabel_format(useOffset=False, style="plain")
        ax.tick_params(labelsize=7)
        # north arrow
        ax.annotate("N", xy=(0.96, 0.95), xytext=(0.96, 0.83), xycoords="axes fraction",
                    ha="center", va="center", fontsize=10, fontweight="bold",
                    arrowprops=dict(arrowstyle="-|>", color="black", lw=1.5))
        _scalebar(ax, profile)
    else:
        ax.set_axis_off()


def _scalebar(ax, profile):
    crs = profile.get("crs")
    if crs is None or crs.is_geographic:
        return
    x0, x1 = ax.get_xlim()
    width = abs(x1 - x0)
    target = width / 5
    mag = 10 ** np.floor(np.log10(target))
    length = max(m * mag for m in (1, 2, 5) if m * mag <= target)
    y0, y1 = ax.get_ylim()
    xs = x0 + width * 0.05
    ys = y0 + (y1 - y0) * 0.05
    ax.plot([xs, xs + length], [ys, ys], color="black", lw=3, solid_capstyle="butt")
    ax.plot([xs, xs + length], [ys, ys], color="white", lw=1.2, solid_capstyle="butt")
    label = f"{length / 1000:g} km" if length >= 1000 else f"{length:g} m"
    ax.text(xs + length / 2, ys + (y1 - y0) * 0.015, label, ha="center", va="bottom", fontsize=8,
            bbox=dict(facecolor="white", alpha=0.7, edgecolor="none", pad=1))


def index_map(arr: np.ndarray, title: str, profile: Optional[dict] = None, cmap: str = "RdYlGn",
              vmin: Optional[float] = None, vmax: Optional[float] = None, label: str = ""):
    fig, ax = plt.subplots(figsize=(7, 6))
    if vmin is None:
        vmin, vmax = np.nanpercentile(arr, [2, 98]) if np.isfinite(arr).any() else (0, 1)
    im = ax.imshow(arr, cmap=cmap, vmin=vmin, vmax=vmax, extent=_extent(profile), interpolation="nearest")
    cb = fig.colorbar(im, ax=ax, shrink=0.8)
    cb.set_label(label or title)
    _decorate(ax, profile, title)
    fig.tight_layout()
    return fig


def class_map(classmap: np.ndarray, title: str, profile: Optional[dict] = None,
              classes: Mapping[int, tuple] = CLASSES):
    keys = sorted(classes)
    lut = np.zeros(max(keys) + 1, dtype=int)
    for i, k in enumerate(keys, 1):
        lut[k] = i
    cmap = ListedColormap(["#ffffff"] + [classes[k][1] for k in keys])
    fig, ax = plt.subplots(figsize=(7, 6))
    safe = np.where((classmap > 0) & (classmap <= max(keys)), classmap, 0).astype(int)
    ax.imshow(np.ma.masked_equal(lut[safe], 0), cmap=cmap, vmin=-0.5, vmax=len(keys) + 0.5,
              extent=_extent(profile), interpolation="nearest")
    present = set(np.unique(classmap).tolist())
    handles = [Patch(color=classes[k][1], label=classes[k][0]) for k in keys if k in present]
    ax.legend(handles=handles, loc="lower right", fontsize=7, framealpha=0.85)
    _decorate(ax, profile, title)
    fig.tight_layout()
    return fig


def rgb_preview(bands: Mapping[str, np.ndarray], title: str = "True colour", profile: Optional[dict] = None,
                stretch=(2, 98)):
    rgb = np.dstack([bands["red"], bands["green"], bands["blue"]]).astype("float32")
    lo, hi = np.nanpercentile(rgb, stretch)
    rgb = np.clip((rgb - lo) / (hi - lo + 1e-9), 0, 1)
    rgb[~np.isfinite(rgb)] = 1
    fig, ax = plt.subplots(figsize=(7, 6))
    ax.imshow(rgb, extent=_extent(profile))
    _decorate(ax, profile, title)
    fig.tight_layout()
    return fig


def overlay_map(base: np.ndarray, masks: Sequence[np.ndarray], labels: Sequence[str], colors: Sequence[str],
                title: str, profile: Optional[dict] = None):
    """Grey base (e.g. NDVI) with coloured expansion layers for each date (sprawl map)."""
    fig, ax = plt.subplots(figsize=(7, 6))
    lo, hi = (np.nanpercentile(base, [2, 98]) if np.isfinite(base).any() else (0, 1))
    ax.imshow(base, cmap=BASEMAP, vmin=lo, vmax=hi, extent=_extent(profile), alpha=0.9)
    handles = []
    for m, lab, col in zip(masks, labels, colors):
        ax.imshow(np.where(m, 1, np.nan), cmap=ListedColormap([col]), extent=_extent(profile),
                  interpolation="nearest", vmin=0, vmax=1)
        handles.append(Patch(color=col, label=lab))
    ax.legend(handles=handles, loc="lower right", fontsize=7, framealpha=0.85)
    _decorate(ax, profile, title)
    fig.tight_layout()
    return fig


def bar_chart(rows: List[dict], label_key: str, value_keys: Sequence[str], title: str, ylabel: str = "Area (ha)",
              colors: Optional[Sequence[str]] = None):
    fig, ax = plt.subplots(figsize=(8, 4))
    n = len(value_keys)
    x = np.arange(len(rows))
    w = 0.8 / max(n, 1)
    for i, k in enumerate(value_keys):
        ax.bar(x + i * w - 0.4 + w / 2, [r.get(k, 0) or 0 for r in rows], w, label=k,
               color=(colors[i] if colors and i < len(colors) else None))
    ax.set_xticks(x)
    ax.set_xticklabels([str(r[label_key]) for r in rows])
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend(fontsize=7, ncol=min(n, 4))
    ax.grid(axis="y")
    ax.set_axisbelow(True)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    if n == 1:
        ax.get_legend().remove()
        for c in ax.containers:
            ax.bar_label(c, fmt="%.1f", padding=3, fontsize=8, color=INK)
    fig.tight_layout()
    return fig


def line_chart(rows: List[dict], x_key: str, y_keys: Sequence[str], title: str, ylabel: str = ""):
    fig, ax = plt.subplots(figsize=(8, 4))
    for k in y_keys:
        ax.plot([r[x_key] for r in rows], [r.get(k) for r in rows], marker="o", label=k, lw=2.2, ms=5,
                markerfacecolor="white", markeredgewidth=1.8)
    ax.set_title(title)
    ax.set_ylabel(ylabel)
    ax.grid(axis="y")
    ax.legend(fontsize=7)
    fig.tight_layout()
    return fig


def transition_heatmap(matrix: Mapping[str, Mapping[str, float]], title: str = "Land-cover transitions (ha)"):
    rows = list(matrix)
    cols = list(next(iter(matrix.values())))
    data = np.array([[matrix[r][c] for c in cols] for r in rows])
    fig, ax = plt.subplots(figsize=(7, 5.5))
    im = ax.imshow(data, cmap=LinearSegmentedColormap.from_list("tm", ["#f8fafc", "#5eead4", "#0d9488", "#134e4a"]))
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels(cols, rotation=40, ha="right", fontsize=7)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels(rows, fontsize=7)
    ax.set_xlabel("To (later date)")
    ax.set_ylabel("From (earlier date)")
    for i in range(len(rows)):
        for j in range(len(cols)):
            if data[i, j] > 0:
                ax.text(j, i, f"{data[i, j]:.0f}", ha="center", va="center", fontsize=6,
                        color="white" if data[i, j] > data.max() * 0.45 else INK)
    fig.colorbar(im, ax=ax, shrink=0.8)
    ax.set_title(title)
    fig.tight_layout()
    return fig


def fig_title(fig) -> str:
    if not fig.axes:
        return ""
    ax = fig.axes[0]
    return ax.get_title("left") or ax.get_title() or ax.get_title("right")


def fig_title_from(titles: dict) -> str:
    return titles.get("left") or titles.get("center") or titles.get("right") or ""


def _own_canvas(fig):
    """The GUI shows every figure on one shared canvas; give a figure its own canvas before saving it,
    otherwise savefig renders whichever figure is currently on screen."""
    if getattr(fig.canvas, "figure", fig) is not fig:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        FigureCanvasAgg(fig)
    return fig


def fig_to_png(fig, path: Optional[str] = None, dpi: int = 200) -> bytes:
    _own_canvas(fig)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight")
    data = buf.getvalue()
    if path:
        with open(path, "wb") as f:
            f.write(data)
    return data


# ------------------------------------------------------------------------------------------ report model
@dataclass
class Section:
    title: str
    text: str = ""
    figures: List = field(default_factory=list)        # matplotlib figures
    tables: List[tuple] = field(default_factory=list)  # (caption, rows: List[dict])


@dataclass
class Report:
    title: str = "Land Use / Land Cover Monitoring Report"
    subtitle: str = ""
    author: str = ""
    organisation: str = ""
    sections: List[Section] = field(default_factory=list)
    logo_path: Optional[str] = None

    def add(self, section: Section) -> Section:
        self.sections.append(section)
        return section

    # -------------------------------------------------------------------------- HTML
    def to_html(self, path: str) -> str:
        from jinja2 import Template
        secs = []
        fig_no = 0
        tab_no = 0
        for s in self.sections:
            imgs = []
            for fig in s.figures:
                fig_no += 1
                b64 = base64.b64encode(fig_to_png(fig, dpi=150)).decode()
                cap = fig_title(fig)
                imgs.append({"b64": b64, "caption": f"Figure {fig_no}. {cap}"})
            tabs = []
            for cap, rows in s.tables:
                tab_no += 1
                rows = rows if isinstance(rows, list) else [rows]
                cols = list(dict.fromkeys(k for r in rows for k in r))
                tabs.append({"caption": f"Table {tab_no}. {cap}", "cols": cols,
                             "rows": [[_fmt(r.get(c)) for c in cols] for r in rows]})
            secs.append({"title": s.title, "text": s.text, "imgs": imgs, "tabs": tabs})
        logo = None
        if self.logo_path and os.path.exists(self.logo_path):
            with open(self.logo_path, "rb") as f:
                logo = base64.b64encode(f.read()).decode()
        html = Template(_HTML).render(r=self, secs=secs, logo=logo,
                                      date=_dt.date.today().strftime("%d %B %Y"))
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        return path

    # -------------------------------------------------------------------------- PDF
    def to_pdf(self, path: str) -> str:
        """A4 PDF built with matplotlib only (no external PDF engine needed - fully portable)."""
        from matplotlib.backends.backend_pdf import PdfPages
        import textwrap
        A4 = (8.27, 11.69)
        with PdfPages(path) as pdf:
            fig = plt.figure(figsize=A4)
            fig.text(0.5, 0.62, self.title, ha="center", fontsize=22, fontweight="bold", wrap=True)
            if self.subtitle:
                fig.text(0.5, 0.56, self.subtitle, ha="center", fontsize=13, color="#444")
            fig.text(0.5, 0.45, "\n".join(x for x in [self.author, self.organisation,
                                                      _dt.date.today().strftime("%d %B %Y")] if x),
                     ha="center", fontsize=11)
            fig.text(0.5, 0.05, "Produced with MapsMonitoring Pro", ha="center", fontsize=8, color="#888")
            pdf.savefig(fig)
            plt.close(fig)
            fig_no = tab_no = 0
            for s in self.sections:
                fig = plt.figure(figsize=A4)
                fig.text(0.08, 0.93, s.title, fontsize=16, fontweight="bold")
                wrapped = "\n".join(textwrap.fill(p, 95) for p in (s.text or "").split("\n"))
                fig.text(0.08, 0.90, wrapped, fontsize=9.5, va="top")
                y = 0.88 - 0.016 * (wrapped.count("\n") + 1)
                for cap, rows in s.tables:
                    tab_no += 1
                    rows = rows if isinstance(rows, list) else [rows]
                    cols = list(dict.fromkeys(k for r in rows for k in r))[:9]
                    h = 0.03 * (len(rows) + 1)
                    if y - h < 0.08:
                        pdf.savefig(fig)
                        plt.close(fig)
                        fig = plt.figure(figsize=A4)
                        y = 0.92
                    fig.text(0.08, y, f"Table {tab_no}. {cap}", fontsize=9, fontweight="bold")
                    ax = fig.add_axes([0.08, y - h - 0.01, 0.84, h])
                    ax.set_axis_off()
                    t = ax.table(cellText=[[_fmt(r.get(c)) for c in cols] for r in rows], colLabels=cols,
                                 loc="upper center", cellLoc="center")
                    t.auto_set_font_size(False)
                    t.set_fontsize(6.5)
                    y -= h + 0.05
                pdf.savefig(fig)
                plt.close(fig)
                for f in s.figures:
                    fig_no += 1
                    _own_canvas(f)
                    saved = None
                    if f.axes:
                        ax0 = f.axes[0]
                        saved = {loc: ax0.get_title(loc) for loc in ("left", "center", "right")}
                        for loc in saved:
                            ax0.set_title("", loc=loc)
                        ax0.set_title(f"Figure {fig_no}. {fig_title_from(saved)}")
                    pdf.savefig(f)
                    if saved is not None:  # restore so a second report does not stack "Figure N." prefixes
                        for loc, t in saved.items():
                            ax0.set_title(t, loc=loc)
        return path

    def save_tables(self, folder: str) -> List[str]:
        os.makedirs(folder, exist_ok=True)
        paths = []
        n = 0
        for s in self.sections:
            for cap, rows in s.tables:
                n += 1
                rows = rows if isinstance(rows, list) else [rows]
                cols = list(dict.fromkeys(k for r in rows for k in r))
                p = os.path.join(folder, f"table_{n:02d}.csv")
                with open(p, "w", newline="", encoding="utf-8") as f:
                    w = csv.DictWriter(f, fieldnames=cols)
                    w.writeheader()
                    for r in rows:
                        w.writerow({c: r.get(c) for c in cols})
                paths.append(p)
        return paths


def _fmt(v):
    if isinstance(v, float):
        if not np.isfinite(v):
            return "-"
        return f"{v:,.3f}" if abs(v) < 100 else f"{v:,.1f}"
    if isinstance(v, (dict, list)):
        return json.dumps(v)[:60]
    return "" if v is None else str(v)


_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{{ r.title }}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 :root{--ink:#0f172a;--muted:#64748b;--accent:#0d9488;--accent2:#0ea5e9;--line:#e2e8f0;--bg:#f1f5f9}
 *{box-sizing:border-box}
 body{font-family:"Segoe UI",Inter,Roboto,Arial,sans-serif;color:var(--ink);margin:0;background:var(--bg)}
 .page{max-width:1040px;margin:32px auto;background:#fff;border-radius:18px;overflow:hidden;box-shadow:0 10px 40px #0f172a14}
 header{background:linear-gradient(120deg,#0b1324 0%,#134e4a 55%,#0d9488 100%);color:#fff;padding:44px 56px 38px;display:flex;gap:22px;align-items:center}
 header img{height:68px;border-radius:12px;background:#fff;padding:6px}
 h1{margin:0;font-size:30px;letter-spacing:-.3px} .sub{color:#ccfbf1;margin-top:6px;font-size:16px}
 .meta{color:#99f6e4;font-size:13px;margin-top:12px}
 main{padding:34px 56px 20px}
 nav{background:#f8fafc;border:1px solid var(--line);border-radius:14px;padding:16px 22px;margin-bottom:10px}
 nav ol{margin:8px 0 0;padding-left:20px;columns:2} nav a{color:var(--accent);text-decoration:none} nav a:hover{text-decoration:underline}
 h2{font-size:21px;margin:44px 0 12px;padding-left:14px;border-left:5px solid var(--accent)}
 p{line-height:1.65;white-space:pre-wrap;color:#334155}
 figure{margin:22px 0;padding:14px;border:1px solid var(--line);border-radius:14px;text-align:center;background:#fff}
 figure img{max-width:100%;border-radius:8px}
 figcaption{font-size:13px;color:var(--muted);margin-top:8px}
 .tbl{overflow-x:auto;border:1px solid var(--line);border-radius:14px;margin:10px 0 24px}
 table{border-collapse:collapse;width:100%;font-size:12.5px}
 th{background:#f8fafc;color:var(--muted);text-transform:uppercase;font-size:11px;letter-spacing:.4px;padding:10px;text-align:left;border-bottom:1px solid var(--line)}
 td{padding:8px 10px;border-bottom:1px solid #f1f5f9;font-variant-numeric:tabular-nums} tr:last-child td{border-bottom:none} tr:hover td{background:#f0fdfa}
 .cap{font-weight:650;margin:22px 0 6px;font-size:14px}
 footer{margin:30px 56px 34px;color:var(--muted);font-size:12px;border-top:1px solid var(--line);padding-top:14px}
 @media print{body{background:#fff}.page{box-shadow:none;margin:0;border-radius:0} figure,.tbl{page-break-inside:avoid}}
</style></head><body><div class="page">
<header>{% if logo %}<img src="data:image/png;base64,{{ logo }}">{% endif %}
<div><h1>{{ r.title }}</h1>{% if r.subtitle %}<div class="sub">{{ r.subtitle }}</div>{% endif %}
<div class="meta">{{ [r.author, r.organisation, date] | select | join(" &middot; ") }}</div></div></header>
<main><nav><strong>Contents</strong><ol>{% for s in secs %}<li><a href="#s{{ loop.index }}">{{ s.title }}</a></li>{% endfor %}</ol></nav>
{% for s in secs %}<section id="s{{ loop.index }}"><h2>{{ loop.index }}. {{ s.title }}</h2>
{% if s.text %}<p>{{ s.text }}</p>{% endif %}
{% for t in s.tabs %}<div class="cap">{{ t.caption }}</div><div class="tbl"><table><tr>{% for c in t.cols %}<th>{{ c }}</th>{% endfor %}</tr>
{% for row in t.rows %}<tr>{% for v in row %}<td>{{ v }}</td>{% endfor %}</tr>{% endfor %}</table></div>{% endfor %}
{% for i in s.imgs %}<figure><img src="data:image/png;base64,{{ i.b64 }}"><figcaption>{{ i.caption }}</figcaption></figure>{% endfor %}
</section>{% endfor %}</main>
<footer>Generated by MapsMonitoring Pro on {{ date }}. Index formulas and methods are listed in the app's documentation.</footer>
</div></body></html>"""
