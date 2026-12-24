"""Line-scan view: real-space images that are one probe position wide (a series, or a 1-D scan) are drawn as a line
plot of the signal against position instead of a 1-pixel strip.

The image axes are hidden, not removed, while the plot is shown, so code that draws on them (ROI annotations, scale
bars, vector fields) keeps working and the image comes back as soon as the dataset is 2-D again. The diffraction pattern
shown is chosen with the point ROI: clicking the plot (or changing Frame X / Frame Y) selects the position, and a
vertical cursor marks it.
"""
from __future__ import annotations

import numpy as np

__all__ = ["isLineScan", "showLineScan", "hideLineScan", "selectPosition", "updateLineCursors", "connectLineScan"]

_LINE = "#4fc3f7"
_CURSOR = "#ffb300"
_TEXT = "#d0d0d0"


def isLineScan(image) -> bool:
    """True for a 2-D image with one row or one column and more than one position."""
    shape = np.shape(image)
    return len(shape) == 2 and min(shape) == 1 and max(shape) > 1


def _along_x(fig) -> bool:
    return np.shape(fig.Image)[0] == 1           # one row: position runs along x (Frame X)


def _ensureAxes(fig):
    ax = getattr(fig, "lineAx", None)
    if ax is None:
        ax = fig.fig.add_axes([0.12, 0.14, 0.84, 0.78])
        ax.set_facecolor("black")
        for side in ax.spines.values():
            side.set_color(_TEXT)
        ax.tick_params(colors=_TEXT, labelsize=8)
        (fig.lineArtist,) = ax.plot([], [], color=_LINE, lw=1.2)
        fig.lineCursor = ax.axvline(0, color=_CURSOR, lw=1.0)
        fig.lineDirection = ax.annotate(
            "", xy=(1, 0), xytext=(0.92, 0), xycoords="axes fraction",
            arrowprops=dict(arrowstyle="-|>", color=_TEXT, lw=1, shrinkA=0, shrinkB=0),
        )
        fig.lineAx = ax
    return ax


def _position(self, fig) -> int:
    return int(self.FrameX.value() if _along_x(fig) else self.FrameY.value())


def showLineScan(self, id) -> None:
    """Draw ``self.Fig[id].Image`` (one row or column) as a line plot."""
    fig = self.Fig[id]
    values = np.asarray(fig.Image, dtype=float).ravel()
    n = values.size
    ax = _ensureAxes(fig)
    fig.ax.set_visible(False)
    ax.set_visible(True)
    fig.lineArtist.set_data(np.arange(n), values)          # NaN (not yet acquired) leaves a gap, never a zero
    ax.set_xlim(-0.5, n - 0.5)
    finite = values[np.isfinite(values)]
    lo, hi = (float(finite.min()), float(finite.max())) if finite.size else (0.0, 1.0)
    pad = 0.05 * (hi - lo) if hi > lo else max(abs(hi), 1.0) * 0.05
    ax.set_ylim(lo - pad, hi + pad)
    ax.set_xlabel("Frame" if _along_x(fig) else "Position (y)", color=_TEXT, fontsize=9)
    ax.set_ylabel(fig.windowTitle(), color=_TEXT, fontsize=9)
    i = min(max(_position(self, fig), 0), n - 1)
    fig.lineCursor.set_xdata([i, i])
    if id == self.SettingsWindow.DispImage.currentData():
        from .plotting import updateDispImgStats
        updateDispImgStats(self, id, lo, hi, lo, hi, hi - lo)
    fig.canvas.draw_idle()


def hideLineScan(fig) -> None:
    ax = getattr(fig, "lineAx", None)
    if ax is not None and ax.get_visible():
        ax.set_visible(False)
        fig.ax.set_visible(True)


def selectPosition(self, i: int, along_x: bool = True) -> None:
    """Show the diffraction pattern at position *i*: point ROI, then Frame X (or Frame Y) set to *i*."""
    if self.RealROIShape.currentData() != "point":
        self.RealROIShape.setCurrentIndex(self.RealROIShape.findData("point"))
    (self.FrameX if along_x else self.FrameY).setValue(int(i))


def _lineFigs(self):
    for fig in self.Fig.values():
        if getattr(fig, "space", None) == "Real" and getattr(fig, "lineAx", None) is not None and fig.lineAx.get_visible():
            yield fig


def updateLineCursors(self) -> None:
    for fig in _lineFigs(self):
        if np.ndim(fig.Image) < 2:          # emptied for the next dataset
            continue
        n = np.size(fig.Image)
        i = min(max(_position(self, fig), 0), n - 1)
        fig.lineCursor.set_xdata([i, i])
        fig.canvas.draw_idle()


def _onPress(self, fig, event) -> None:
    ax = getattr(fig, "lineAx", None)
    if ax is None or not ax.get_visible() or event.inaxes is not ax or event.xdata is None:
        return
    n = np.size(fig.Image)
    selectPosition(self, int(min(max(round(event.xdata), 0), n - 1)), along_x=_along_x(fig))


def connectLineScan(self) -> None:
    """Clicks on line plots pick the position; Frame X / Frame Y move the cursors. Called once from ``slotsSignals``."""
    for fig in self.Fig.values():
        if getattr(fig, "space", None) == "Real" and getattr(fig, "type", None) != "Mask":
            fig.canvas.mpl_connect("button_press_event", lambda e, f=fig: _onPress(self, f, e))
    self.FrameX.valueChanged.connect(lambda *_: updateLineCursors(self))
    self.FrameY.valueChanged.connect(lambda *_: updateLineCursors(self))
