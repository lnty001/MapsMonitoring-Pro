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
from matplotlib.colors import ListedColormap  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from .classify import CLASSES  # noqa: E402

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.titlesize": 11,
                     "axes.titleweight": "bold", "figure.dpi": 110})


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
    ax.imshow(base, cmap="Greys_r", extent=_extent(profile), alpha=0.6)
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
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    return fig


def line_chart(rows: List[dict], x_key: str, y_keys: Sequence[str], title: str, ylabel: str = ""):
    fig, ax = plt.subplots(figsize=(8, 4))
    for k in y_keys:
        ax.plot([r[x_key] for r in rows], [r.get(k) for r in rows], marker="o", label=k)
    ax.set_title(title)
    ax.set_ylabel(ylabel)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7)
    fig.tight_layout()
    return fig


def transition_heatmap(matrix: Mapping[str, Mapping[str, float]], title: str = "Land-cover transitions (ha)"):
    rows = list(matrix)
    cols = list(next(iter(matrix.values())))
    data = np.array([[matrix[r][c] for c in cols] for r in rows])
    fig, ax = plt.subplots(figsize=(7, 5.5))
    im = ax.imshow(data, cmap="YlOrRd")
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
                        color="white" if data[i, j] > data.max() * 0.6 else "black")
    fig.colorbar(im, ax=ax, shrink=0.8)
    ax.set_title(title)
    fig.tight_layout()
    return fig


def fig_to_png(fig, path: Optional[str] = None, dpi: int = 200) -> bytes:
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
                cap = fig.axes[0].get_title() if fig.axes else ""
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
                    if f.axes:
                        f.axes[0].set_title(f"Figure {fig_no}. {f.axes[0].get_title()}")
                    pdf.savefig(f)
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
 :root{--ink:#1d2733;--muted:#5b6b7b;--accent:#1f6f8b;--line:#dde3e8;}
 body{font-family:"Segoe UI",Roboto,Arial,sans-serif;color:var(--ink);margin:0;background:#f4f6f8}
 .page{max-width:1000px;margin:0 auto;background:#fff;padding:48px 56px;box-shadow:0 0 24px #0001}
 header{border-bottom:4px solid var(--accent);padding-bottom:18px;margin-bottom:28px;display:flex;gap:20px;align-items:center}
 header img{height:64px} h1{margin:0;font-size:28px} .sub{color:var(--muted);margin-top:4px}
 .meta{color:var(--muted);font-size:13px;margin-top:8px}
 h2{color:var(--accent);border-bottom:1px solid var(--line);padding-bottom:6px;margin-top:40px}
 p{line-height:1.6;white-space:pre-wrap}
 figure{margin:22px 0;text-align:center} figure img{max-width:100%;border:1px solid var(--line)}
 figcaption{font-size:13px;color:var(--muted);margin-top:6px}
 table{border-collapse:collapse;width:100%;font-size:12.5px;margin:8px 0 22px}
 th{background:var(--accent);color:#fff;padding:6px 8px;text-align:left}
 td{padding:5px 8px;border-bottom:1px solid var(--line)} tr:nth-child(even) td{background:#f7f9fa}
 caption{caption-side:top;text-align:left;font-weight:600;padding-bottom:6px}
 footer{margin-top:48px;color:var(--muted);font-size:12px;border-top:1px solid var(--line);padding-top:10px}
 @media print{body{background:#fff}.page{box-shadow:none;padding:0} h2{page-break-before:auto} figure,table{page-break-inside:avoid}}
</style></head><body><div class="page">
<header>{% if logo %}<img src="data:image/png;base64,{{ logo }}">{% endif %}
<div><h1>{{ r.title }}</h1>{% if r.subtitle %}<div class="sub">{{ r.subtitle }}</div>{% endif %}
<div class="meta">{{ r.author }}{% if r.organisation %} &middot; {{ r.organisation }}{% endif %} &middot; {{ date }}</div></div></header>
<nav><strong>Contents</strong><ol>{% for s in secs %}<li><a href="#s{{ loop.index }}">{{ s.title }}</a></li>{% endfor %}</ol></nav>
{% for s in secs %}<section id="s{{ loop.index }}"><h2>{{ loop.index }}. {{ s.title }}</h2>
{% if s.text %}<p>{{ s.text }}</p>{% endif %}
{% for t in s.tabs %}<table><caption>{{ t.caption }}</caption><tr>{% for c in t.cols %}<th>{{ c }}</th>{% endfor %}</tr>
{% for row in t.rows %}<tr>{% for v in row %}<td>{{ v }}</td>{% endfor %}</tr>{% endfor %}</table>{% endfor %}
{% for i in s.imgs %}<figure><img src="data:image/png;base64,{{ i.b64 }}"><figcaption>{{ i.caption }}</figcaption></figure>{% endfor %}
</section>{% endfor %}
<footer>Generated by MapsMonitoring Pro on {{ date }}. Index formulas and methods are listed in the app's documentation.</footer>
</div></body></html>"""
