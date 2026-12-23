"""
Real-Space ROI callbacks for Quant4D.

Handles all interactions with the real-space ROI controls:
  - RealROIShape dropdown  (full / point / ellipse / rectangle / poly / file)
  - FrameX / FrameY spinboxes  (probe position for point-ROI)
  - UpdateImages button  (force diffraction-pattern recalculation)
  - Live ROI move signals  (from InteractiveEllipse / Rectangle / Polygon / Point)

Porting notes
-------------
Replaced MATLAB-only constructs:
  drawpolygon(ax,...)  → matplotlib.widgets.PolygonSelector (async callback)
  createMask(roi,img)  → _roi_to_mask(roi, shape, typ)
  centroid(polyshape(pos))   → np.mean(roi.vertices, axis=0)
  True(shape)/False(shape)   → np.ones/np.zeros(..., bool)
  gather(reshape(...))       → (mask_flat @ self.Data / n_sum).reshape(...)
  structfun / setExSrc       → explicit Python loops with getattr/setattr
  addlistener(roi, ...)      → roi.updateXxx.connect(lambda ...)
  ancestor(roi,'figure')     → roi.axis.figure
"""

from __future__ import annotations

import numpy as np
from matplotlib.backend_bases import MouseButton
from matplotlib.widgets import PolygonSelector
import PyQt5.QtWidgets as qtw
import PyQt5.QtGui as qtg
import PyQt5.QtCore as qtc

from .import_io import importMask
from .plotting import plotAllPatterns, plotImage, toUpdateImage
from .utils import notifDLG
from .window_manager import enableWindows
from ..annotationsClasses.interactiveRectangle import InteractiveRectangle
from ..annotationsClasses.interactivePolygon import InteractivePolygon
from ..annotationsClasses.interactiveEllipse import InteractiveEllipse
from ..annotationsClasses.interactivePoint import InteractivePoint
from .signals import all_signals_blocked, signals_blocked  # noqa: E402
from . import compute  # noqa: E402
from .layout import diffraction_shape  # noqa: E402


# ---------------------------------------------------------------------------
# Mask helper
# ---------------------------------------------------------------------------

def _roi_to_mask(roi, shape, typ: str) -> np.ndarray:
    """
    Rasterise *roi* onto a boolean grid of *shape* = (ny, nx).

    Coordinates are in data-space (pixels of the real-space image), where
    x = column index and y = row index, matching matplotlib's default for
    imshow with origin='upper'.
    """
    if typ == 'ellipse':        # InteractiveEllipse
        return compute.ellipse_mask(shape, roi.center, roi.semiaxes, roi.rotation)
    if typ == 'rectangle':      # InteractiveRectangle
        return compute.rectangle_mask(shape, roi.center, roi.size, roi.rotation)
    if typ == 'poly':           # InteractivePolygon
        return compute.polygon_mask(shape, roi.vertices)

    # Fallback — should not be reached for well-typed calls
    return np.ones((int(shape[0]), int(shape[1])), bool)


# ---------------------------------------------------------------------------
# Main callback dispatcher
# ---------------------------------------------------------------------------

def realSpaceROICallbacks(self):
    """
    Dispatcher connected to every Real-Space ROI-related UI signal.

    Qt ``sender()`` determines which widget fired; inner functions
    ``drawRealROI`` and ``moveRealROI`` do the actual work.
    """
    if self.blockAllSignals:
        return

    sender = self.sender()

    # ======================================================================
    # Inner functions
    # ======================================================================

    def drawRealROI(typ: str):
        """
        Remove any existing ROIs and draw fresh ones of the requested *typ*
        on every visible real-space image panel.
        """
        # Remove all existing ROIs
        roi_dict = getattr(self.A, 'RealROI', {})
        for img_id, roi in roi_dict.items():
            self.Fig[img_id].selectedRealROI = None
            if roi is not None:
                try:
                    roi.remove()
                except Exception:
                    pass
        self.A.RealROI = {}

        # Also clean up any pending selector from an interrupted polygon draw
        if hasattr(self.A, '_tmp_selector') and self.A._tmp_selector is not None:
            try:
                self.A._tmp_selector.disconnect_events()
            except Exception:
                pass
            self.A._tmp_selector = None

        c = qtg.QColor(255, 127, 127)                       # salmon red
        c_mpl = (c.redF(), c.greenF(), c.blueF())           # (R, G, B) floats

        # --- Polygon: interactive drawing is asynchronous ----------------
        if typ == 'poly':
            img_names = [self.SettingsWindow.DispImage.itemText(ii)
                         for ii in range(self.SettingsWindow.DispImage.count())]
            rs_mask = (
                (self.G.Img.space == 'Real') &
                (self.G.Img.type != 'Mask') &
                self.G.Img.name.isin(img_names)
            )

            names = list(self.G.Img.name[rs_mask])
            if len(names) == 1:         # only one real-space image shown: nothing to choose
                sel = names[0]
            else:
                message = (
                    "Select a Real-space Image to draw a polygon ROI.\n\n"
                    "Click to place vertices; click the first vertex to close the\n"
                    "polygon. Press <Esc> to cancel drawing."
                )
                sel = notifDLG(self, self, 'list', message,
                               'Draw Polygon ROI', self.G.Img.name[rs_mask])

            if sel is None:
                # not blocked: the full ROI must actually be applied, not just shown in the combo
                self.RealROIShape.setCurrentIndex(self.RealROIShape.findData('full'))
                return

            # Bring the selected image to front for drawing
            id_sel = self.G.Img[self.G.Img.name.isin([sel])].id.item()
            ax_sel = self.Fig[id_sel].ax
            self.Fig[id_sel].show()
            self.Fig[id_sel].activateWindow()

            enableWindows(self, False)

            def _poly_done(vertices):
                """The polygon was closed (or drawing cancelled with an empty list)."""
                if _done[0]:
                    return
                _done[0] = True
                try:
                    ax_sel.figure.canvas.mpl_disconnect(_esc_cid[0])
                except Exception:
                    pass
                selector = getattr(self.A, '_tmp_selector', None)
                if selector is not None:
                    # The selector's own outline and vertex handles must go too: left on the axes
                    # they stayed behind as a second, uneditable copy of the polygon.
                    try:
                        selector.disconnect_events()
                        for art in selector.artists:
                            art.remove()
                    except Exception:
                        pass
                    self.A._tmp_selector = None
                    ax_sel.figure.canvas.draw_idle()

                enableWindows(self, True)

                if not vertices or len(vertices) < 3:
                    # cancelled: apply the full ROI (with signals blocked the previous ROI's mask stayed)
                    self.RealROIShape.setCurrentIndex(self.RealROIShape.findData('full'))
                    return

                poly_verts = np.array(vertices, dtype=float)
                real_ids = self.G.Img[
                    (self.G.Img.space == 'Real') &
                    (self.G.Img.type != 'Mask')
                ].id

                for img_id in real_ids:
                    roi = InteractivePolygon(
                        self.Fig[img_id].ax,
                        vertices=poly_verts,
                        color=c_mpl,
                    )
                    roi.connect()
                    roi.updatePoly.connect(
                        lambda *, _roi=roi: moveRealROI(roi_src=_roi)
                    )
                    roi.rightClick.connect(lambda event, _roi=roi: showROIMenu(self, _roi, event))
                    self.A.RealROI[img_id] = roi
                    selectRealROI(self, img_id, roi)

                moveRealROI()

            def _on_esc(event):
                if event.key == 'escape':
                    _poly_done([])   # empty → revert to 'full'

            def _on_select(vertices):
                # PolygonSelector calls this from inside its own release handler (and again on every
                # later release): finish once, after that handler has returned.
                qtc.QTimer.singleShot(0, lambda v=list(vertices): _poly_done(v))

            _done = [False]
            _esc_cid = [ax_sel.figure.canvas.mpl_connect(
                'key_press_event', _on_esc
            )]
            # matplotlib's stub types onselect as (x, y); PolygonSelector actually passes the vertex list
            self.A._tmp_selector = PolygonSelector(
                ax_sel, _on_select,  # pyright: ignore[reportArgumentType]
                props=dict(color=c_mpl, linewidth=1.5),
            )
            return   # remainder handled asynchronously in _poly_done

        # --- All other shapes: draw synchronously -----------------------
        # Default sizes are fractions of the real-space (scan) extent
        rg = np.array([self.D.NFrX, self.D.NFrY], dtype=float)
        p = np.array([self.FrameX.value(), self.FrameY.value()], dtype=float)

        real_ids = self.G.Img[
            (self.G.Img.space == 'Real') &
            (self.G.Img.type != 'Mask')
        ].id

        for img_id in real_ids:
            ax = self.Fig[img_id].ax

            if typ == 'full':
                xl, xr = sorted(ax.get_xlim())
                yl, yr = sorted(ax.get_ylim())
                roi = InteractiveRectangle(
                    ax,
                    center=np.array([(xl + xr) / 2.0, (yl + yr) / 2.0]),
                    size=np.array([xr - xl, yr - yl]),
                    color=c_mpl, interactions='none',
                )
                roi.patch.set_alpha(0.0)
                roi.handles.set_visible(False)

            elif typ == 'point':
                pt_artist = ax.scatter(
                    p[0], p[1],
                    color=c_mpl, s=50, zorder=5,     # not animated: ordinary redraws must draw it
                )
                roi = InteractivePoint(pt_artist)
                roi.snapToPixels = True             # a point picks one frame: it sits on whole pixels
                roi.bounds = ((0, self.D.NFrX - 1), (0, self.D.NFrY - 1))     # ... and on the scan

            elif typ == 'ellipse':
                roi = InteractiveEllipse(
                    ax,
                    center=p.copy(),
                    semiaxes=float(np.min(0.1 * rg)) * np.array([1.0, 1.0]),   # MATLAB: 0.1 of the scan; a circle, free to be stretched
                    color=c_mpl,
                )

            elif typ == 'rectangle':
                roi = InteractiveRectangle(
                    ax,
                    center=p.copy(),
                    size=0.2 * rg,
                    color=c_mpl, interactions='all',
                )

            elif typ == 'file':
                xl, xr = sorted(ax.get_xlim())
                yl, yr = sorted(ax.get_ylim())
                roi = InteractiveRectangle(
                    ax,
                    center=np.array([(xl + xr) / 2.0, (yl + yr) / 2.0]),
                    size=np.array([xr - xl, yr - yl]),
                    color=c_mpl, interactions='none',
                )
                roi.patch.set_alpha(0.0)
                roi.handles.set_visible(False)

            else:
                continue

            roi.connect()

            # Wire the roi's update signal back to moveRealROI.
            # Using default-argument capture so each lambda closes over
            # its own roi object, not the loop variable.
            signal = getattr(roi, 'updateRect', None) or getattr(roi, 'updateEllipse', None) \
                or getattr(roi, 'positionChanged', None)
            if signal is not None:
                signal.connect(lambda *, _roi=roi: moveRealROI(roi_src=_roi))

            if typ in ('point', 'ellipse', 'rectangle'):
                roi.rightClick.connect(lambda event, _roi=roi: showROIMenu(self, _roi, event))

            self.A.RealROI[img_id] = roi
            if typ in ('point', 'ellipse', 'rectangle'):
                selectRealROI(self, img_id, roi)

        moveRealROI()
        if typ in ('point', 'ellipse', 'rectangle'):
            focusRealROI(self)

    # ----------------------------------------------------------------------

    def moveRealROI(from_spinbox: str | None = None,
                    roi_src=None):
        """
        Recalculate the diffraction pattern for the current real-space ROI.

        Parameters
        ----------
        from_spinbox : ``'x'`` | ``'y'`` | ``None``
            Set when the call originated from FrameX or FrameY spinboxes.
        roi_src : ROI object | None
            The annotation object that triggered this update, or ``None``
            when called from other contexts.
        """
        roi_dict = getattr(self.A, 'RealROI', {})
        if roi_src is not None and not any(roi_src is v for v in roi_dict.values()):
            return          # a replaced ROI (e.g. after switching shape) is not the current one

        # Pick the primary ROI to read geometry from
        roi = roi_dict.get('Real') or next(
            (v for v in roi_dict.values() if v is not None), None
        )

        x = self.FrameX.value()
        y = self.FrameY.value()

        if from_spinbox == 'x':
            x = max(0, self.FrameX.value())
        elif from_spinbox == 'y':
            y = max(0, self.FrameY.value())
        elif roi_src is not None:
            roi = roi_src
            typ = self.RealROIShape.currentData()
            try:
                if typ in ('rectangle', 'full', 'file'):
                    x, y = float(roi.center[0]), float(roi.center[1])
                elif typ == 'point':
                    x, y = float(roi.position[0]), float(roi.position[1])
                elif typ == 'ellipse':
                    x, y = float(roi.center[0]), float(roi.center[1])
                elif typ == 'poly':
                    cx, cy = np.mean(roi.vertices, axis=0)
                    x, y = float(cx), float(cy)
            except (AttributeError, TypeError):
                pass   # keep current x, y

        x, y = int(round(x)), int(round(y))

        # --- For point ROI: move the annotation when spinbox drives it ---
        if from_spinbox in ('x', 'y') and self.RealROIShape.currentData() == 'point':
            for r in roi_dict.values():
                if r is not None and hasattr(r, 'position'):
                    try:
                        r.position = np.array([x, y], dtype=float)
                        r.redraw()
                    except Exception:
                        pass

        # --- Update UI spinboxes (block to avoid re-entrant signals) ----
        with all_signals_blocked(self):
            self.FrameX.setValue(x)
            self.FrameY.setValue(y)

        # --- Sync ROI geometry across all real-space panels --------------
        if roi is not None:
            for img_id, other_roi in roi_dict.items():
                if other_roi is None or other_roi is roi:
                    continue
                moved = False
                for prop in ('center', 'size', 'semiaxes', 'rotation', 'vertices', 'position'):
                    if hasattr(roi, prop) and hasattr(other_roi, prop):
                        try:
                            setattr(other_roi, prop,
                                    getattr(roi, prop).copy()
                                    if hasattr(getattr(roi, prop), 'copy')
                                    else getattr(roi, prop))
                            moved = True
                        except Exception:
                            pass
                # one repaint of the copy, and only if its window is shown: a hidden window repaints when it
                # is shown, and a repaint of every window on every move made a drag crawl
                if moved and self.Fig[img_id].canvas.isVisible():
                    other_roi.redraw()

        # --- Build the real-space mask -----------------------------------
        ny, nx = self.D.NFrY, self.D.NFrX
        typ = self.RealROIShape.currentData()

        if typ == 'full':
            mask_real = np.ones((ny, nx), bool)

        elif typ == 'point':
            mask_real = np.zeros((ny, nx), bool)
            # Probe coordinates are 0-based (x = column, y = row), same as the display
            yi = max(0, min(y, ny - 1))
            xi = max(0, min(x, nx - 1))
            mask_real[yi, xi] = True

        elif typ == 'file':
            mask_real = np.asarray(self.Mask.RealROIFile, float)   # grey levels weight the frames

        elif roi is not None:
            mask_real = _roi_to_mask(roi, (ny, nx), typ)

        else:
            mask_real = np.ones((ny, nx), bool)   # fallback

        # --- Optionally invert -------------------------------------------
        mask_real = mask_real.astype(float)
        if self.RealROIInvert.isChecked():
            mask_real = mask_real.max() - mask_real

        self.Fig.RealMask.Image = mask_real

        # --- Diffraction pattern of the selected frames (Pattern dropdown: sum, mean, max, …) ----
        # on the compute thread: a fast drag skips to the latest region; drawn when it is done
        def show(pattern):
            self.Fig.Diffraction.Image = pattern
            plotImage(self, "Diffraction")

        self.computeThread.submit("pattern", patternJob(self, mask_real), show)
        plotAllPatterns(self, skip=("Diffraction",))       # the pattern is drawn by show()

        from .realspace_roi_edit import refresh as _refreshNumbers  # noqa: E402
        _refreshNumbers(self)                       # the ROI's numbers in the row and the flap

    # ======================================================================
    # Dispatch to inner functions based on UI sender
    # ======================================================================

    # -- Force diffraction update from the current ROI --------------------
    if sender is self.UpdateImages:
        roi_dict = getattr(self.A, 'RealROI', {})
        if not roi_dict or all(v is None for v in roi_dict.values()):
            # No ROI drawn yet — trigger shape selection to draw one
            self.RealROIShape.currentIndexChanged.emit(
                self.RealROIShape.currentIndex()
            )
        else:
            moveRealROI()

    # -- Shape dropdown changed -------------------------------------------
    elif sender is self.RealROIShape:
        val = self.RealROIShape.currentData()

        if val == 'file':
            self.Mask.RealROIFile = importMask(self, 'Real')
            if self.Mask.RealROIFile is None:
                val = 'full'
                with signals_blocked(self.RealROIShape):
                    self.RealROIShape.setCurrentIndex(
                        self.RealROIShape.findData('full')
                    )

        # Enable / disable point-only panel widgets
        is_point = (val == 'point')
        for w in (self.FrameX, self.FrameY,
                  self.FrameXLabel, self.FrameYLabel, self.FrameLabel):
            w.setEnabled(is_point)

        self.RealROIInvert.setEnabled(val != 'full')
        with signals_blocked(self.RealROIInvert):
            self.RealROIInvert.setChecked(
                self.RealROIInvert.isChecked() and self.RealROIInvert.isEnabled()
            )
        # a single frame has no std; an inverted point is every frame but one
        setPatternModesFor(self, is_point and not self.RealROIInvert.isChecked())

        drawRealROI(val)
        from .realspace_roi_edit import refresh as _refreshNumbers  # noqa: E402
        _refreshNumbers(self)                       # fields of the new shape (a polygon still being drawn: none yet)

    # -- Probe-position spinboxes ----------------------------------------
    elif sender is self.FrameX:
        moveRealROI(from_spinbox='x')

    elif sender is self.FrameY:
        moveRealROI(from_spinbox='y')

    # -- Any other sender (e.g. the ROI invert checkbox) -----------------
    else:
        if sender is self.RealROIInvert:
            setPatternModesFor(self, self.RealROIShape.currentData() == 'point'
                               and not self.RealROIInvert.isChecked())
        moveRealROI()


DEFAULT_COMBINE = "mean"


def connectPatternCombine(self) -> None:
    """Add the "Pattern" dropdown (how a region's diffraction patterns are combined: sum, mean,
    max, min, std, sqrt, ln, log10 — MATLAB Quant4D's diffraction dropdown) to the diffraction
    window's toolbar; called once from ``slotsSignals``.  Default: mean (Bryan, 2026-11-18;
    MATLAB's default is sum)."""
    combo = qtw.QComboBox()
    combo.setObjectName("DiffractionCombine")
    for mode in compute.COMBINE_MODES:
        combo.addItem(mode, mode)
    combo.setCurrentIndex(combo.findData(DEFAULT_COMBINE))
    combo.setToolTip("Pattern: how the diffraction patterns of the real-space ROI are combined "
                     "(sum, mean, max, min, std). NOTE: max, min and std can be "
                     "significantly slower when interacting with a real-space ROI!")
    # first in the diffraction window's toolbar: navigation buttons overflow before it does, and the
    # readout only takes the width left over, so the dropdown stays visible (it once went behind ">>")
    self.Fig.Diffraction.toolbar.addControl(combo)
    self.Fig.Diffraction.toolbar.controlsOnly()        # no navigation buttons or readout (feedback 2026-12-22)
    self.DiffractionCombine = combo
    combo.currentIndexChanged.connect(lambda *_: realSpaceROICallbacks(self))


def roiMenu(self, roi, event=None):
    """The right-click menu of a real-space ROI: **Delete ROI** (back to Full Image) for every shape and,
    for an ellipse or rectangle, **Fix aspect ratio** (keeps the current width:height, as holding Shift)
    and **Fix circle** / **Fix square** (makes the sides equal and keeps them so).  Both apply to the ROI
    on every real-space window.
    """
    from ..annotationsClasses.interactiveEllipse import InteractiveEllipse
    from ..annotationsClasses.interactiveRectangle import InteractiveRectangle
    from ..annotationsClasses.interactivePolygon import InteractivePolygon
    menu = qtw.QMenu()
    if isinstance(roi, InteractivePolygon) and event is not None:
        polys = [r for r in self.A.RealROI.values() if isinstance(r, InteractivePolygon)]
        vertex, edge = roi.vertex_at(event), roi.edge_at(event)

        def edit(change):
            for r in polys:
                change(r)
            roi.updatePoly.emit()                # moves the ROI's weights; the copies follow the vertices

        if vertex is not None:
            action = menu.addAction("Delete Vertex")
            assert action is not None
            action.setEnabled(len(roi.vertices) > 3)
            action.triggered.connect(lambda *_, i=vertex: edit(lambda r: r.removeVertex(i)))
            menu.addSeparator()
        elif edge is not None:
            action = menu.addAction("Add Vertex")
            assert action is not None
            action.triggered.connect(lambda *_, e=edge: edit(lambda r: r.insertVertex(e[0], e[1])))
            menu.addSeparator()
    if isinstance(roi, (InteractiveEllipse, InteractiveRectangle)):
        rois = [r for r in self.A.RealROI.values() if type(r) is type(roi)]
        equal_name = "Fix Circle" if isinstance(roi, InteractiveEllipse) else "Fix Square"
        sides = roi.semiaxes if isinstance(roi, InteractiveEllipse) else roi.size
        is_equal = bool(np.isclose(sides[0], sides[1]))
        aspect = menu.addAction("Fix Aspect Ratio")
        equal = menu.addAction(equal_name)
        assert aspect is not None and equal is not None
        aspect.setCheckable(True)
        aspect.setChecked(roi.keep_aspect and not is_equal)
        equal.setCheckable(True)
        equal.setChecked(roi.keep_aspect and is_equal)

        def set_aspect(on):
            for r in rois:
                r.keep_aspect = bool(on)

        def set_equal(on):
            set_aspect(on)
            if on:
                roi.equalise()               # its update signal moves the copies on the other windows

        aspect.toggled.connect(set_aspect)
        equal.toggled.connect(set_equal)
        menu.addSeparator()
    delete = menu.addAction("Delete ROI")
    assert delete is not None
    delete.setToolTip("Remove this ROI from every real-space window (ROI shape: Full Image)")
    delete.triggered.connect(lambda *_: deleteRealROI(self))
    return menu


def selectRealROI(self, img_id, roi) -> None:
    """Make *roi* the one the arrow keys move in window *img_id*.  Delete still waits for a press on
    it (a stray key must not remove an ROI just chosen)."""
    from ..annotationsClasses._keys import set_key_target
    set_key_target(self.Fig[img_id].canvas, roi)


def focusRealROI(self) -> None:
    """Bring the real-space window with the new ROI forward (the one chosen in Settings > Display, if
    it is a real-space image, else the first one shown), so the arrow keys move the ROI at once
    (feedback 2026-12-23)."""
    rois = getattr(self.A, "RealROI", {})
    shown = [i for i in rois if self.Fig[i].isVisible()]
    if not shown:
        return
    chosen = self.SettingsWindow.DispImage.currentData()
    target = self.Fig[chosen if chosen in shown else shown[0]]
    target.raise_()
    target.activateWindow()
    target.canvas.setFocus(qtc.Qt.FocusReason.OtherFocusReason)


def deleteRealROI(self) -> None:
    """Remove the real-space ROI: the ROI shape returns to Full Image (which redraws every window)."""
    combo = self.RealROIShape
    combo.setCurrentIndex(combo.findData("full"))


def connectROIDelete(self) -> None:
    """Track the ROI interacted with on each image canvas for its Delete key."""
    def clear(event, fig):
        if event.button == MouseButton.LEFT:
            fig.selectedRealROI = None

    def select(event, fig):
        # Connected before the ROI itself, so its release handler has not reset dragging yet.
        roi = getattr(self.A, "RealROI", {}).get(fig.id)
        if event.button == MouseButton.LEFT and roi is not None and roi.dragging:
            fig.selectedRealROI = roi

    def delete(fig):
        roi = getattr(self.A, "RealROI", {}).get(fig.id)
        if roi is None or not fig.ax.get_visible() or not (roi.dragging or roi is fig.selectedRealROI):
            return False
        deleteRealROI(self)
        return True

    for fig in self.Fig.values():
        if fig.space == "Real" and fig.type != "Mask":
            fig.selectedRealROI = None
            fig.canvas.mpl_connect("button_press_event", lambda event, f=fig: clear(event, f))
            fig.canvas.mpl_connect("button_release_event", lambda event, f=fig: select(event, f))
            fig.deleteSelectedROI = lambda f=fig: delete(f)


def _onROI(roi, event) -> bool:
    """Whether *event* is on *roi*: inside its outline or on one of its handles (a point ROI has already
    checked this itself)."""
    if hasattr(roi, "edge_at") and (roi.vertex_at(event) is not None or roi.edge_at(event) is not None):
        return True                 # a polygon: on a vertex or on its outline (the outline alone has no fill to hit)
    for artist in (getattr(roi, "patch", None), getattr(roi, "handles", None)):
        if artist is not None and artist.get_visible() and artist.contains(event)[0]:
            return True
    return not hasattr(roi, "patch")


def showROIMenu(self, roi, event) -> None:
    """Pop up :func:`roiMenu` at the cursor for a right click on the ROI."""
    if getattr(event, "inaxes", None) is not getattr(roi, "axis", event.inaxes) or not _onROI(roi, event):
        return
    self._roiMenu = roiMenu(self, roi, event)          # keep a reference while it is shown
    self._roiMenu.popup(qtg.QCursor.pos())


def patternJob(self, weights):
    """A calculation (no arguments, safe on the compute thread) of the diffraction image for
    real-space *weights*, combined as the "Pattern" dropdown says now."""
    mode = self.DiffractionCombine.currentData() if hasattr(self, "DiffractionCombine") else DEFAULT_COMBINE
    data, device, shape = self.Data, self.D.GPU, diffraction_shape(self.D)
    w = np.array(weights, dtype=float, copy=True).ravel()
    if w.size == data.shape[0] and w.all() and (w == 1).all():
        # the whole scan (Alignment mode, the "full" ROI): computed once per dataset and mode
        def whole():
            img = compute.cached("full_pattern", data, mode,
                                 lambda: compute.combine_frames(data, np.ones(data.shape[0]), mode, device))
            return np.array(img, copy=True).reshape(shape)
        return whole
    return lambda: compute.combine_frames(data, w, mode, device).reshape(shape)


def diffractionPattern(self, weights):
    """The diffraction image for real-space *weights*, combined as the "Pattern" dropdown says (now)."""
    job = patternJob(self, weights)
    mode = self.DiffractionCombine.currentData() if hasattr(self, "DiffractionCombine") else DEFAULT_COMBINE
    if mode not in ("max", "std"):
        return job()
    # per-pixel max/std read every selected frame: show that the app is busy meanwhile
    qtw.QApplication.setOverrideCursor(qtc.Qt.CursorShape.WaitCursor)
    try:
        return job()
    finally:
        qtw.QApplication.restoreOverrideCursor()


SINGLE_FRAME_OFF = ("mean", "max", "min", "std")   # over one frame: the frame itself, or zeros (std)
SINGLE_FRAME_MODE = "sum"                       # the unmodified frame


def setPatternModesFor(self, single_frame: bool) -> None:
    """A point ROI (one frame): mean, max and min would only repeat the frame and std is all zeros, so they
    are greyed out and the pattern shows the frame itself (sum; sqrt, ln and log10 of it stay).  The
    choice made before is restored when the ROI covers several frames again."""
    combo = getattr(self, "DiffractionCombine", None)
    if combo is None:
        return
    for mode in SINGLE_FRAME_OFF:
        item = combo.model().item(combo.findData(mode))
        if item is None:
            continue
        item.setEnabled(not single_frame)
        item.setToolTip("Not available for a point ROI (a single frame: use sum)" if single_frame else "")
    with signals_blocked(combo):
        if single_frame and combo.currentData() in SINGLE_FRAME_OFF:
            self._patternBeforePoint = combo.currentData()
            combo.setCurrentIndex(combo.findData(SINGLE_FRAME_MODE))
        elif not single_frame and getattr(self, "_patternBeforePoint", None):
            if combo.currentData() == SINGLE_FRAME_MODE:        # not changed by the user meanwhile
                combo.setCurrentIndex(combo.findData(self._patternBeforePoint))
            self._patternBeforePoint = None
