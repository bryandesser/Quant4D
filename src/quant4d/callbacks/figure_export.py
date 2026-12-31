"""Publication export: overlays on saved images, the analysis in the file, and figure panels.

Save window > Save Images, **As-displayed, annotated** (the window's figure, with what is drawn on
it: detectors, ROIs, tools) can add, for the time of the save:

* the **scale bar** (whatever Settings > Windows says for the window),
* the **colour wheel** in a corner of a CoM phase image,
* a **detector inset**: the diffraction mask that made a real-space image,
* a **label** from a template, e.g. ``{mode} {inner}-{outer} {unit}, {voltage} kV`` (see
  :func:`labelFields` for the fields; an unknown field is left as it is),

and is written as PNG, SVG or PDF (the overlays stay vectors in SVG and PDF).

Every saved PNG carries the analysis state (:mod:`callbacks.state`) in a ``Quant4D`` text chunk,
and every raw TIFF in its ImageDescription tag, so an image records how it was made.

**Save Figure Panel** tiles the selected images into one figure: a chosen number of columns, a/b/c
labels and the image names, and one scale bar for the panel when all the images have the same scale
(else one each).  The panel description (:func:`panelSpec`) is the same in MATLAB Quant4D.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import string
from contextlib import contextmanager
from typing import Any, Optional

import numpy as np
from matplotlib.figure import Figure
from matplotlib.patheffects import withStroke
from PyQt5 import QtCore as qtc
from PyQt5 import QtWidgets as qtw

__all__ = ["labelFields", "formatLabel", "stateText", "overlays", "savePanel", "panelSpec",
           "PANEL_DEFAULT", "DEFAULT_TEMPLATE", "connectFigureExport", "pngMetadata", "PHASE_IDS"]

DEFAULT_TEMPLATE = "{image}: {mode}"
PHASE_IDS = ("CoMPh", "CoMPhMag")                      # images coloured by direction: colour wheel
PANEL_DEFAULT: dict[str, Any] = dict(ids=[], columns=3, labels=True, titles=True, dpi=300)


def _settings():
    from ..gui.theme import settings
    return settings()


# ---------------------------------------------------------------------------
# Label and metadata
# ---------------------------------------------------------------------------
class _Keep(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def labelFields(self, id: str) -> dict:
    """The fields of a label template for image *id*.

    ``image`` (window name), ``id``, ``mode`` (detector mode), ``inner``/``outer`` (annular radii, in
    ``unit``), ``unit``, ``voltage`` (kV), ``scan_step`` and ``scan_units``, ``mrad_per_px``,
    ``file`` (dataset file name), ``date`` (today)."""
    from .scan_step import _text
    fig = self.Fig[id]
    D = self.D
    out = dict(image=getattr(fig, "name", id) if fig is not None else id, id=id,
               mode=self.DetrMode.currentText(), date=_dt.date.today().isoformat())
    try:
        out.update(inner=f"{self.AnnRi_NF.value():g}", outer=f"{self.AnnRo_NF.value():g}",
                   unit=self.SettingsWindow.DCUnit.currentData() or "")
    except Exception:
        pass
    if D is not None:
        out["voltage"] = f"{float(getattr(D, 'kV', 0) or 0):g}"
        step, units = getattr(D, "scanStep", None), getattr(D, "scanUnits", None)
        if step is not None:
            out["scan_step"] = f"{float(step):g}"
        if units:
            out["scan_units"] = _text(units)
        path = getattr(D, "FilePath", None) or getattr(D, "file_path", None)
        if path:
            out["file"] = os.path.basename(str(path))
    try:
        out["mrad_per_px"] = f"{float(self.mradPx.value()):g}"
    except Exception:
        pass
    return out


class _LabelFormatter(string.Formatter):
    """Refuses a width or precision over 999: with enough memory Python would build the text,
    100 GB of it for ``{image:99999999999}``."""

    def format_field(self, value, format_spec):
        if re.search(r"\d{4}", format_spec):
            raise ValueError("width or precision too large")
        return super().format_field(value, format_spec)


def formatLabel(template: str, fields: dict) -> str:
    """*template* with its ``{fields}`` filled in; unknown fields stay as written."""
    try:
        return _LabelFormatter().vformat(template, (), _Keep(fields))
    except (ValueError, LookupError, AttributeError, TypeError, OverflowError, MemoryError):
        # a stray "{" or "}", {image.x}, an absurd width: the template as it is
        return template


def stateText(self) -> str:
    """The analysis state as JSON text, for an image's metadata ("" without a dataset)."""
    from .state import capture, dumps
    if self.D is None or self.Data is None:
        return ""
    try:
        return dumps(capture(self, ("calibration", "mode", "annular", "virtual", "roi", "display")))
    except Exception:
        return ""


def pngMetadata(self, id: str) -> dict:
    from .. import __version__
    meta = {"Software": f"Quant4D {__version__}", "Title": str(getattr(self.Fig[id], "name", id))}
    text = stateText(self)
    if text:
        meta["Quant4D"] = text
    return meta


# ---------------------------------------------------------------------------
# Overlays on an image window's figure, for the time of a save
# ---------------------------------------------------------------------------
def _wheelRGB(self) -> np.ndarray:
    from .io.export import rgb_as_displayed
    if self.ImageAx.ColorWheel is not None:
        return rgb_as_displayed(self.ImageAx.ColorWheel, background=(0, 0, 0))
    r = 128
    y, x = np.mgrid[1 - r:r + 1, 1 - r:r + 1]
    from matplotlib import colormaps
    a = np.mod(np.arctan2(y, x), 2 * np.pi) / (2 * np.pi)
    rgb = colormaps["hsv"](a)[..., :3]
    rgb[(x ** 2 + y ** 2) >= r ** 2] = 0
    return (rgb * 255).astype(np.uint8)


def _maskRGB(self) -> Optional[np.ndarray]:
    fig = self.Fig.DiffractionMask if "DiffractionMask" in self.Fig else None
    image = getattr(fig, "Image", None) if fig is not None else None
    if image is None:
        return None
    m = np.asarray(image, float)
    if m.ndim != 2 or not np.isfinite(m).any():
        return None
    lo, hi = np.nanmin(m), np.nanmax(m)
    g = np.zeros_like(m) if hi <= lo else (m - lo) / (hi - lo)
    return (np.repeat(np.nan_to_num(g)[..., None], 3, axis=2) * 255).astype(np.uint8)


@contextmanager
def overlays(self, id: str, *, scale_bar: bool = False, wheel: bool = False, inset: bool = False,
             label: str = ""):
    """Add the chosen overlays to image window *id*'s figure; they are removed again on exit."""
    from .scale_bar import ensureScaleBar
    fig = self.Fig[id]
    added: list = []
    bar = getattr(fig, "scaleBar", None)
    bar_was = bar.get_visible() if bar is not None else None
    try:
        if scale_bar:
            bar = ensureScaleBar(self, id)
            if bar is not None:
                bar.set_visible(True)
        if wheel and id in PHASE_IDS:
            ax = fig.fig.add_axes((0.02, 0.02, 0.18, 0.18))
            ax.imshow(_wheelRGB(self), interpolation="nearest")
            ax.set_axis_off()
            added.append(ax)
        if inset and fig.space == "Real" and id != "RealMask":
            rgb = _maskRGB(self)
            if rgb is not None:
                ax = fig.fig.add_axes((0.78, 0.78, 0.2, 0.2))
                ax.imshow(rgb, interpolation="nearest")
                ax.set_xticks([])
                ax.set_yticks([])
                for side in ax.spines.values():
                    side.set_color("white")
                added.append(ax)
        if label:
            t = fig.fig.text(0.02, 0.98, label, ha="left", va="top", color="white", fontsize=10,
                             fontweight="bold", path_effects=[withStroke(linewidth=2.5, foreground="black")])
            added.append(t)
        yield fig.fig
    finally:
        for artist in added:
            artist.remove()
        if bar is not None and bar_was is not None:
            bar.set_visible(bar_was)
        elif bar is not None and not scale_bar:
            pass
        fig.canvas.draw_idle()


def saveAnnotated(self, id: str, path: str, *, dpi: int = 150, options: Optional[dict] = None) -> str:
    """Save image window *id*'s figure with the overlays in *options* (keys of :func:`overlays`
    and ``template``) to *path*; the format follows the extension (png, svg, pdf)."""
    o = dict(options or {})
    template = o.pop("template", "")
    label = formatLabel(template, labelFields(self, id)) if o.pop("label", False) and template else ""
    fmt = os.path.splitext(path)[1].lower().lstrip(".") or "png"
    with overlays(self, id, label=label, **{k: o[k] for k in ("scale_bar", "wheel", "inset") if k in o}) as f:
        kwargs: dict[str, Any] = dict(dpi=dpi, facecolor=f.get_facecolor(), format=fmt)
        if fmt == "png":
            kwargs["metadata"] = pngMetadata(self, id)
        elif fmt in ("svg", "pdf"):
            kwargs["metadata"] = {"Title": str(self.Fig[id].name)}
        f.savefig(path, **kwargs)
    return path


# ---------------------------------------------------------------------------
# Figure panels
# ---------------------------------------------------------------------------
def panelSpec(spec: Optional[dict] = None) -> dict:
    """A complete panel description: *spec* over :data:`PANEL_DEFAULT` (ids, columns, labels,
    titles, dpi).  The same keys as MATLAB Quant4D's ``savePanel``."""
    out = dict(PANEL_DEFAULT)
    out.update({k: v for k, v in (spec or {}).items() if k in PANEL_DEFAULT})
    out["columns"] = max(1, int(out["columns"]))
    out["ids"] = [str(i) for i in out["ids"]]
    return out


def _scaleOf(self, id) -> Optional[tuple[float, str]]:
    from .scale_bar import SPACES, diffractionScale, realScale
    space = SPACES.get(id)
    if space is None:
        return None
    return diffractionScale(self) if space == "Diffraction" else realScale(self)


def buildPanel(self, spec: dict) -> Figure:
    """The figure of panel *spec* (see :func:`panelSpec`): one image per tile, as displayed."""
    from .io.export import rgb_as_displayed
    from .plotting import plotImage
    from .scale_bar import ScaleBar
    spec = panelSpec(spec)
    ids = [i for i in spec["ids"] if i in self.Fig and self.Fig[i] is not None and self.Fig[i].Image is not None]
    if not ids:
        raise ValueError("None of the panel's images has been computed")
    cols = min(spec["columns"], len(ids))
    rows = int(np.ceil(len(ids) / cols))
    fig = Figure(figsize=(3.0 * cols, 3.0 * rows + (0.3 if spec["titles"] else 0)), facecolor="white")
    scales = [_scaleOf(self, i) for i in ids]
    shared = len({s for s in scales}) == 1 and scales[0] is not None
    for k, id in enumerate(ids):
        plotImage(self, id)
        src_ax = self.Fig[id].ax
        image = self.ImageAx[id]
        ax = fig.add_subplot(rows, cols, k + 1)
        ax.imshow(rgb_as_displayed(image), extent=image.get_extent(), origin=image.origin,
                  interpolation="nearest")
        ax.set_xlim(src_ax.get_xlim())
        ax.set_ylim(src_ax.get_ylim())
        ax.set_xticks([])
        ax.set_yticks([])
        if spec["titles"]:
            ax.set_title(str(self.Fig[id].name), fontsize=9)
        if spec["labels"]:
            ax.text(0.03, 0.97, f"{chr(ord('a') + k)}", transform=ax.transAxes, ha="left", va="top",
                    color="white", fontsize=12, fontweight="bold",
                    path_effects=[withStroke(linewidth=2.5, foreground="black")])
        scale = scales[k]
        if scale is not None and (not shared or k == len(ids) - 1):
            ax.add_artist(ScaleBar(lambda s=scale: s))
    fig.tight_layout()
    return fig


def savePanel(self, path: str, spec: dict) -> str:
    """Save panel *spec* to *path* (png, svg, pdf, tif) and remember it as the last panel."""
    spec = panelSpec(spec)
    fig = buildPanel(self, spec)
    fmt = os.path.splitext(path)[1].lower().lstrip(".") or "png"
    kwargs: dict[str, Any] = dict(dpi=int(spec["dpi"]), format="tiff" if fmt in ("tif", "tiff") else fmt)
    if fmt == "png":
        from .. import __version__
        kwargs["metadata"] = {"Software": f"Quant4D {__version__}", "Quant4D": stateText(self),
                              "Quant4DPanel": json.dumps(spec)}
    fig.savefig(path, **kwargs)
    _settings().setValue("export/panel", json.dumps(spec))
    return path


def lastPanel() -> dict:
    try:
        return panelSpec(json.loads(_settings().value("export/panel", "{}", type=str) or "{}"))
    except ValueError:
        return panelSpec()


# ---------------------------------------------------------------------------
# The Save window's extra controls
# ---------------------------------------------------------------------------
def exportOptions(self) -> dict:
    """The overlay choices of the Save window (see :func:`saveAnnotated`)."""
    w = self.SaveWindow
    return dict(scale_bar=w.OverlayScaleBar.isChecked(), wheel=w.OverlayWheel.isChecked(),
                inset=w.OverlayInset.isChecked(), label=w.OverlayLabel.isChecked(),
                template=w.OverlayTemplate.text())


def annotatedFormat(self) -> str:
    return self.SaveWindow.AnnotFormat.currentData() or "png"


def panelIds(self) -> list:
    """The images selected in the Save window's list, in the order they were clicked (feedback
    2026-12-23: dragging in the list to reorder was hard to use).  Images selected together (Select
    All, a session) follow in the list's order."""
    from .save_export import _item_id
    sw = self.SaveWindow
    lst = sw.SaveImgList
    selected = [_item_id(lst.item(r)) for r in range(lst.count()) if lst.item(r).isSelected()]
    order = [i for i in getattr(sw, "_panelOrder", []) if i in selected]
    order += [i for i in selected if i not in order]
    sw._panelOrder = order
    return list(order)


def panelLetter(k: int) -> str:
    """a, b, ..., z, aa, ab, ... for the k-th panel (0-based)."""
    s = ""
    k += 1
    while k:
        k, r = divmod(k - 1, 26)
        s = chr(ord("a") + r) + s
    return s


class _PanelLetterDelegate(qtw.QStyledItemDelegate):
    """Draws each selected image's panel letter at the right of its row in the Save list."""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self._app = app

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        from .save_export import _item_id
        lst = self._app.SaveWindow.SaveImgList
        item = lst.item(index.row())
        if item is None or not item.isSelected():
            return
        order = getattr(self._app.SaveWindow, "_panelOrder", [])
        id = _item_id(item)
        if id not in order:
            return
        assert painter is not None
        painter.save()
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        rect = option.rect.adjusted(0, 0, -8, 0)
        painter.drawText(rect, int(qtc.Qt.AlignmentFlag.AlignRight | qtc.Qt.AlignmentFlag.AlignVCenter),
                         f"({panelLetter(order.index(id))})")
        painter.restore()


def _panelOrderChanged(self) -> None:
    from .save_export import _item_id
    sw = self.SaveWindow
    ids = panelIds(self)
    names = {}
    lst = sw.SaveImgList
    for r in range(lst.count()):
        names[_item_id(lst.item(r))] = lst.item(r).text()
    text = ("Panel: " + ", ".join(f"({panelLetter(k)}) {names.get(i, i)}" for k, i in enumerate(ids))
            if ids else "Panel: click images in the list in the order you want them")
    sw.PanelOrderLabel.setText(text)
    sw.PanelOrderLabel.setToolTip(text + "\n(the order the images were clicked in the list)")
    lst.viewport().update()


def _panelDialog(self) -> None:
    from .save_export import _item_id, _tell
    sw = self.SaveWindow
    ids = panelIds(self)
    if not ids:
        return _tell(self, "warn", "Select the images for the panel in the list.", "Nothing Selected")
    spec = lastPanel()
    spec.update(ids=ids, columns=sw.PanelColumns.value(), dpi=sw.SaveImgAnnotDPI.value())
    # start in the format chosen for annotated images (png, svg or pdf), with its filter selected
    fmt = annotatedFormat(self)
    filters = dict(png="PNG (*.png)", pdf="PDF (*.pdf)", svg="SVG (*.svg)", tif="TIFF (*.tif)")
    start = os.path.join(sw.SaveDir.text() or os.getcwd(), sw.SaveImgPrefix.text() + f"panel.{fmt}")
    path, chosen = qtw.QFileDialog.getSaveFileName(sw, "Save Figure Panel", start, ";;".join(filters.values()),
                                                   filters.get(fmt, filters["png"]))
    if not path:
        return None
    if not os.path.splitext(path)[1]:           # no extension typed: the filter's
        ext = next((k for k, v in filters.items() if v == chosen), fmt)
        path += f".{ext}"
    try:
        savePanel(self, path, spec)
    except (ValueError, OSError, RuntimeError, MemoryError) as exc:
        return _tell(self, "warn", f"The panel could not be saved:\n{exc}", "Save Figure Panel")
    _tell(self, "none", f"Saved {os.path.basename(path)}", "Figure Panel Saved")


def connectFigureExport(self) -> None:
    """Add the overlay, format and panel controls to the Save window's Images tab; called once."""
    sw = self.SaveWindow
    s = _settings()
    box = qtw.QGroupBox("Annotated export")
    box.setObjectName("AnnotatedExportBox")
    grid = qtw.QGridLayout(box)
    sw.OverlayScaleBar = qtw.QCheckBox("Scale bar")
    sw.OverlayWheel = qtw.QCheckBox("Colour wheel (CoM phase)")
    sw.OverlayInset = qtw.QCheckBox("Detector inset (real space)")
    sw.OverlayLabel = qtw.QCheckBox("Label")
    sw.OverlayTemplate = qtw.QLineEdit()
    sw.OverlayTemplate.setPlaceholderText(DEFAULT_TEMPLATE)
    sw.OverlayTemplate.setToolTip("Fields: {image} {id} {mode} {inner} {outer} {unit} {voltage} "
                                  "{scan_step} {scan_units} {mrad_per_px} {file} {date}")
    sw.AnnotFormat = qtw.QComboBox()
    for text, data in (("PNG", "png"), ("SVG", "svg"), ("PDF", "pdf")):
        sw.AnnotFormat.addItem(text, data)
    sw.AnnotFormat.setToolTip("Format of the annotated images (SVG and PDF keep the overlays as vectors)")
    for name, key, default in (("OverlayScaleBar", "scaleBar", True), ("OverlayWheel", "wheel", True),
                               ("OverlayInset", "inset", False), ("OverlayLabel", "label", False)):
        w = getattr(sw, name)
        w.setChecked(s.value(f"export/{key}", default, type=bool))
        w.toggled.connect(lambda on, k=key: _settings().setValue(f"export/{k}", bool(on)))
    sw.OverlayTemplate.setText(s.value("export/template", DEFAULT_TEMPLATE, type=str))
    sw.OverlayTemplate.textChanged.connect(lambda t: _settings().setValue("export/template", t))
    grid.addWidget(sw.OverlayScaleBar, 0, 0)
    grid.addWidget(sw.OverlayWheel, 0, 1)
    grid.addWidget(sw.OverlayInset, 1, 0)
    grid.addWidget(sw.AnnotFormat, 1, 1)
    grid.addWidget(sw.OverlayLabel, 2, 0)
    grid.addWidget(sw.OverlayTemplate, 2, 1)

    row = qtw.QHBoxLayout()
    row.addWidget(qtw.QLabel("Panel columns"))
    sw.PanelColumns = qtw.QSpinBox()
    sw.PanelColumns.setRange(1, 12)
    sw.PanelColumns.setValue(lastPanel()["columns"])
    row.addWidget(sw.PanelColumns)
    # the panel's order, in the row (a line of its own made the window taller than small screens)
    sw.PanelOrderLabel = qtw.QLabel()
    sw.PanelOrderLabel.setSizePolicy(qtw.QSizePolicy.Policy.Ignored, qtw.QSizePolicy.Policy.Preferred)
    sw.PanelOrderLabel.setMinimumWidth(1)
    row.addWidget(sw.PanelOrderLabel, 1)
    sw.SavePanelButton = qtw.QPushButton("Save Figure Panel…")
    sw.SavePanelButton.setToolTip("Tile the selected images into one figure, labelled a, b, c, ... in the "
                                  "order they were clicked in the list")
    # a figure panel takes the images in the order they are clicked: each shows its letter in the list
    lst = sw.SaveImgList
    lst.setItemDelegate(_PanelLetterDelegate(self, lst))
    lst.setToolTip("The images to save.  A figure panel takes them in the order you click them: each "
                   "shows its panel letter; click one off and on again to move it to the end.")
    sw.SavePanelButton.clicked.connect(lambda *_: _panelDialog(self))
    row.addWidget(sw.SavePanelButton)
    grid.addLayout(row, 3, 0, 1, 2)
    sw._panelOrder = []
    lst.itemSelectionChanged.connect(lambda: _panelOrderChanged(self))
    _panelOrderChanged(self)

    layout = sw.SaveImgTab.layout()
    layout.addWidget(box, layout.rowCount(), 0, 1, layout.columnCount())
    _enable(self)
    sw.SaveImgPNG.toggled.connect(lambda *_: _enable(self))
    sw.SaveImgPNGAnnot.toggled.connect(lambda *_: _enable(self))


def _enable(self) -> None:
    sw = self.SaveWindow
    on = sw.SaveImgPNG.isChecked() and sw.SaveImgPNGAnnot.isChecked()
    for w in (sw.OverlayScaleBar, sw.OverlayWheel, sw.OverlayInset, sw.OverlayLabel, sw.OverlayTemplate,
              sw.AnnotFormat):
        w.setEnabled(on)
