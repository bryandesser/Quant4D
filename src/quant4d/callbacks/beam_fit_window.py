"""The Details window of **Fit beam position** (Alignment mode): what was measured, and how to fit.

Two pairs of maps over the scan, one value per block of probe positions, in detector pixels: the
measured position of the transmitted beam (x and y, relative to its mean), and what is left of it
when the fitted surface is taken off.  Blocks where no beam was found are blank; those left out of the
fit are crossed.  A line scan is drawn as lines, with the fit.  A trustworthy fit leaves residuals
without a pattern, much smaller than the movement.

The window shows the last fit, also one that was not good enough to use.
"""
from __future__ import annotations

from typing import Any, Optional

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from PyQt5 import QtWidgets as qtw

from . import beam_fit, compute
from .signals import signals_blocked, slot

__all__ = ["BeamFitWindow", "showBeamFitWindow"]

_TEXT, _BLANK = "#d0d0d0", "#3a3a3a"
_MODELS = (("Plane", "plane"), ("Parabola", "parabola"))


class BeamFitWindow(qtw.QWidget):
    """The maps and the settings of the fit."""

    def __init__(self, app):
        super().__init__(None, qtc.Qt.WindowType.Window)
        from .shortcuts import closeOnCtrlW
        self.app = app
        self._drawn: Any = None
        self.setObjectName("BeamFitWindow")
        self.setWindowTitle("Beam Position")
        self.setWindowIcon(app.windowIcon())
        closeOnCtrlW(self)
        esc = qtw.QShortcut(qtg.QKeySequence(qtc.Qt.Key.Key_Escape), self)
        esc.setContext(qtc.Qt.ShortcutContext.WindowShortcut)
        esc.activated.connect(slot(self.close))
        layout = qtw.QVBoxLayout(self)
        self.fig = Figure(figsize=(6.2, 5.2), layout="constrained")
        self.fig.set_facecolor("black")
        self.canvas = FigureCanvas(self.fig)
        layout.addWidget(self.canvas, 1)

        self.quality = qtw.QLabel()
        self.quality.setObjectName("BeamFitQuality")
        self.quality.setWordWrap(True)
        self.quality.setTextInteractionFlags(qtc.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.quality)

        row = qtw.QHBoxLayout()
        self.model, self.region = qtw.QComboBox(), qtw.QComboBox()
        for text, key in _MODELS:
            self.model.addItem(text, key)
        self.model.setToolTip("The surface fitted to the beam's position over the scan")
        self.region.addItem("Whole scan", "scan")
        self.region.addItem("Real-space ROI", "roi")
        self.region.setToolTip("Fit only the probe positions in the current real-space ROI, e.g. an area in vacuum, and "
                               "extend the surface over the scan.\nOnly vacuum can tell descan from a long-range field of "
                               "the specimen.  The area should span at least a quarter of\nthe scan in both directions.  "
                               "It is taken when Fit is pressed: moving the ROI afterwards changes nothing.")
        self.block = qtw.QSpinBox()
        self.block.setRange(0, 1)
        self.block.setSpecialValueText("Auto")
        self.block.setToolTip("Probe positions summed along each side of a block before the beam is measured (0: Auto, as "
                              "few as the signal allows).\nLarger blocks for weaker signals, smaller ones to see more detail")
        for text, widget in (("Surface", self.model), ("Block", self.block), ("Area", self.region)):
            label = qtw.QLabel(text)
            label.setBuddy(widget)
            row.addWidget(label)
            row.addWidget(widget)
        row.addStretch(1)
        self.fitButton = qtw.QPushButton("Fit")
        self.fitButton.setToolTip("Fit with these settings; the detectors follow the beam if the fit is good enough")
        row.addWidget(self.fitButton)
        self.pngButton, self.npyButton = qtw.QPushButton("PNG..."), qtw.QPushButton("NPY...")
        self.pngButton.setToolTip("Save the maps as a picture")
        self.npyButton.setToolTip("Save the fitted beam position (x, y) of every probe position, (rows, columns, 2), "
                                  "in detector pixels")
        row.addWidget(self.pngButton)
        row.addWidget(self.npyButton)
        layout.addLayout(row)
        self.fitButton.clicked.connect(slot(self.fit))
        self.pngButton.clicked.connect(slot(self.save, "png"))
        self.npyButton.clicked.connect(slot(self.save, "npy"))
        self.resize(660, 620)
        self.showSettings()
        self.refresh()

    # ------------------------------------------------------------------ settings
    def showSettings(self) -> None:
        """The controls show the settings of the last fit."""
        settings = self.app.P.BeamFitSettings or beam_fit.Settings()
        with signals_blocked(self.model, self.block, self.region):
            if self.app.D is not None:
                self.block.setMaximum(max(int(self.app.D.NFrX), int(self.app.D.NFrY)))
            self.model.setCurrentIndex(self.model.findData(settings.model))
            self.block.setValue(settings.block)
            self.region.setCurrentIndex(self.region.findData("scan" if settings.region is None else "roi"))

    def fit(self) -> None:
        if self.app.Data is None:
            return
        region = None
        if self.region.currentData() == "roi":
            region = beam_fit.roiRegion(self.app)
            if region is None:
                self.quality.setText("Draw a real-space ROI first (Real-space controls in the main window), or choose "
                                     "Whole scan.")
                return
        beam_fit.fitBeamPosition(self.app, beam_fit.Settings(self.model.currentData(), int(self.block.value()), region))

    # ------------------------------------------------------------------ showing the fit
    def refresh(self) -> None:
        """The last fit, or how far the one being made is."""
        app = self.app
        self.fitButton.setEnabled(app.Data is not None and app._beamFitRequest is None)
        fit = app.P.BeamFitLast
        self.pngButton.setEnabled(fit is not None and fit.measured is not None)
        self.npyButton.setEnabled(fit is not None and fit.coef is not None)
        self.quality.setText(self.describe(fit))
        if fit is not self._drawn or fit is None:
            self._drawn = fit
            self.draw(fit)
            self.showSettings()

    def describe(self, fit: Optional[compute.BeamFit]) -> str:
        app = self.app
        if app._beamFitRequest is not None:
            return beam_fit.note(app)[0]
        if fit is None:
            return "Press Fit to measure the transmitted beam over the scan."
        used = beam_fit.following(app)
        lines = [f"{fit.message}.  " + ("The detectors follow the beam." if used is not None and used.fit is fit
                                         else "The detectors do not follow the beam.")]
        if fit.block[0]:
            settings = app.P.BeamFitSettings or beam_fit.Settings()
            parts = [f"Blocks of {fit.block[1]} × {fit.block[0]} probe positions", f"{100 * fit.used_fraction:.0f} % used"]
            if fit.bad_pixels:
                parts.append(f"{fit.bad_pixels} bad detector pixels left out")
            if settings.region is not None:
                parts.append(f"area: {100 * settings.region.mean():.0f} % of the scan")
            lines.append(", ".join(parts) + ".")
        if fit.curved:
            lines.append("A parabola fits significantly better than the plane.")
        return "\n".join(lines)

    def draw(self, fit: Optional[compute.BeamFit]) -> None:
        self.fig.clear()
        if fit is None or fit.measured is None:
            text = ("Not measured yet" if fit is None else
                    "The maps are not kept in a session: press Fit to measure again" if fit.coef is not None else fit.message)
            self.fig.text(0.5, 0.5, text, color=_TEXT, ha="center", va="center")
        elif 1 in fit.measured.shape[:2]:
            self._drawLines(fit)
        else:
            self._drawMaps(fit)
        self.canvas.draw_idle()

    def _axes(self, *args, **kwargs):
        axes = self.fig.subplots(*args, squeeze=False, **kwargs)
        for ax in axes.ravel():
            ax.set_facecolor(_BLANK)
            ax.tick_params(colors=_TEXT, labelsize=8)
            for side in ax.spines.values():
                side.set_color(_TEXT)
            for item in (ax.title, ax.xaxis.label, ax.yaxis.label):
                item.set_color(_TEXT)
                item.set_fontsize(9)
        return axes

    def _drawMaps(self, fit) -> None:
        ny, nx = fit.scan
        axes = self._axes(2, 2, sharex=True, sharey=True)
        left_out = np.isfinite(fit.measured[..., 0]) & ~fit.used if fit.used is not None else None
        x, y = (0.5 * (e[1:] + e[:-1]) - 0.5 for e in (fit.edges_x, fit.edges_y))
        for row, what in enumerate(("Measured", "Residual")):
            values = self._values(fit)[row]
            shown = values if values is not None else np.full(fit.measured.shape, np.nan)
            if row and fit.used is not None:
                shown = np.where(fit.used[..., None], shown, np.nan)
            top = np.nanmax(np.abs(shown)) if np.isfinite(shown).any() else 1.0
            for k, name in enumerate("xy"):
                ax = axes[row, k]
                mesh = ax.pcolormesh(fit.edges_x - 0.5, fit.edges_y - 0.5, np.ma.masked_invalid(shown[..., k]),
                                     cmap="RdBu_r", vmin=-top, vmax=top)
                ax.set_title(f"{what} {name} (px)", fontsize=9)
                if left_out is not None and left_out.any():
                    j, i = np.nonzero(left_out)
                    ax.plot(x[i], y[j], "x", color="#ffd400", ms=4, mew=1)
                ax.set_aspect("equal")
                ax.set_xlim(-0.5, nx - 0.5)
                ax.set_ylim(ny - 0.5, -0.5)
            bar = self.fig.colorbar(mesh, ax=list(axes[row]), shrink=0.9, pad=0.02)
            bar.ax.tick_params(colors=_TEXT, labelsize=8)
            bar.outline.set_edgecolor(_TEXT)
        for ax in axes[1]:
            ax.set_xlabel("Scan X")
        for ax in axes[:, 0]:
            ax.set_ylabel("Scan Y")

    def _drawLines(self, fit) -> None:
        """A line scan: position along the line, with the fit, and the residual below."""
        along_x = fit.measured.shape[1] >= fit.measured.shape[0]
        edges = fit.edges_x if along_x else fit.edges_y
        at = 0.5 * (edges[1:] + edges[:-1]) - 0.5
        measured, residual = self._values(fit)
        measured, residual = measured.reshape(-1, 2), None if residual is None else residual.reshape(-1, 2)
        axes = self._axes(2, 1, sharex=True)[:, 0]
        for k, (name, colour) in enumerate((("x", "#4fc3f7"), ("y", "#ffb74d"))):
            axes[0].plot(at, measured[:, k], "o", color=colour, ms=4, label=f"{name}")
            if fit.coef is not None:
                line = (fit.surface() - fit.center).mean(axis=0 if along_x else 1)[:, k]
                axes[0].plot(np.arange(line.size), line, color=colour, lw=1.2, label=f"{name}, fit")
            if residual is not None:
                axes[1].plot(at, np.where(fit.used.ravel(), residual[:, k], np.nan), "o", color=colour, ms=4)
        axes[1].axhline(0, color=_TEXT, lw=0.8)
        axes[0].set_title("Measured, from the mean (px)", fontsize=9)
        axes[1].set_title("Residual (px)", fontsize=9)
        axes[1].set_xlabel("Scan X" if along_x else "Scan Y")
        self.fig.legend(*axes[0].get_legend_handles_labels(), loc="outside lower center", fontsize=8, facecolor="black",
                        labelcolor=_TEXT, edgecolor="black", ncols=4)

    @staticmethod
    def _values(fit) -> tuple:
        """Measured positions from the mean one, and the residuals."""
        mean = fit.center if fit.coef is not None else np.nanmean(fit.measured.reshape(-1, 2), axis=0) \
            if np.isfinite(fit.measured).any() else 0.0
        return fit.measured - mean, fit.residual

    # ------------------------------------------------------------------ export
    def save(self, kind: str = "png", path: Any = None) -> Optional[str]:
        """Save the maps (``png``) or the fitted position of every probe position (``npy``).  Without
        *path* the file dialog asks; returns the path or None."""
        fit = self.app.P.BeamFitLast
        if fit is None or (kind == "npy" and fit.coef is None):
            return None
        if path is None:
            import os
            start = os.path.join(self.app.SaveWindow.SaveDir.text() or os.getcwd(), f"beam_position.{kind}")
            flt = "NumPy array (*.npy)" if kind == "npy" else "PNG image (*.png)"
            path, _ = qtw.QFileDialog.getSaveFileName(self, "Save Beam Position", start, flt)
            if not path:
                return None
        path = str(path)
        if not path.lower().endswith("." + kind):
            path += "." + kind
        if kind == "npy":
            np.save(path, fit.surface())
        else:
            self.fig.savefig(path, facecolor=self.fig.get_facecolor(), dpi=150)
        return path


def showBeamFitWindow(self) -> BeamFitWindow:
    """Show the Details window (made when first asked for), beside the main window's place."""
    window = self.beamFitWindow
    if window is None:
        window = self.beamFitWindow = BeamFitWindow(self)
    window._hiddenWithAll = False
    window.showSettings()
    window.show()
    window.raise_()
    window.activateWindow()
    return window
