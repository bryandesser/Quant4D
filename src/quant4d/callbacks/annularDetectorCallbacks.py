from .axis_direction import axisDirectionCallbacks
from .plotting import plotImage, toUpdateImage
from .utils import isDiffToPrev, refreshCanvas
from .window_manager import enableWindows
from ..annotationsClasses.interactiveAnnulus import InteractiveAnnulus
from ..annotationsClasses.interactivePoint import InteractivePoint
import numpy as np
from PyQt5 import QtCore as qtc
from PyQt5 import QtWidgets as qtw
from .layout import diffraction_shape, real_shape
from .beam_fit import backgroundChosen, beamKey, beamPath, ringsNeeded  # noqa: E402
from .signals import all_signals_blocked, signals_blocked  # noqa: E402
from . import compute  # noqa: E402
from .compute.backend import _TORCH_AVAILABLE  # noqa: E402,F401  (monkeypatched by tests)


# ---------------------------------------------------------------------------
# Thin object-based wrappers around callbacks.compute, kept for the GPU tests
# and for code that still calls them with an app-like object
# ---------------------------------------------------------------------------


def integrateAnnular(obj, mask):
    """Sum the intensity within *mask* for every probe position.

    ``obj.D.Data`` is the ``(N_pos, N_pix)`` dataset and ``obj.D.GPU`` the CUDA
    device (or *None* for CPU).  Returns an array of shape ``(N_pos,)``.
    See :func:`callbacks.compute.masked_sum`.
    """
    return compute.masked_sum(obj.D.Data, mask, getattr(obj.D, "GPU", None))


def calcCoM(obj, mask, cx, cy):
    """Intensity-weighted centre of mass within *mask* for every probe position.

    *cx*, *cy* are the X and Y coordinate grids of the diffraction pixels.
    Returns ``(com_x, com_y)``, each of shape ``(N_pos,)``.
    See :func:`callbacks.compute.weighted_mean_position`.
    """
    return compute.weighted_mean_position(obj.D.Data, mask, cx, cy, getattr(obj.D, "GPU", None))


_SENDER = object()


def annularDetectorCallbacks(self, source=_SENDER):
    """Annular/CoM/DPC detector callbacks, dispatched on *source* (default ``self.sender()``).

    ``source="units"``: the coordinate unit or the diffraction scale changed; the radius fields
    are shown again in the current unit (callable outside a slot).
    """

    def limitAnnUI():
        """Update annular detector UI limits/labels when coordinate options change."""
        with signals_blocked(self.AnnRi_NF, self.AnnRo_NF):
            self.AnnRi_NF.setSuffix(" " + self.SettingsWindow.DCUnit.currentData())
            self.AnnRo_NF.setSuffix(" " + self.SettingsWindow.DCUnit.currentData())
            # radii are whole rings (annWidth pixels each): the range is RMax rings and one step is one
            # ring, in the display unit.  (The range left out annWidth and was overwritten in pixels
            # on import, and a quarter-pixel step rounded back to the same ring, so the arrows
            # barely moved and then stuck.)
            ring = self.D.annWidth * self.DfPxR
            for box in (self.AnnRi_NF, self.AnnRo_NF):
                box.setRange(0, self.P.NRings * ring)
                box.setSingleStep(ring)
            ri, ro = self.AnnRi.value()             # and the values in the (possibly new) unit
            self.AnnRi_NF.setValue(ri * ring)
            self.AnnRo_NF.setValue(ro * ring)

    def enableAnnUI():
        """Enable/disable UI elements based on current detector mode."""
        dmod = self.DetrMode.currentData()

        # Segmented panel only active in DPC mode
        self.dpcControls.setEnabled(dmod == "DPCMod")

        # The scan-direction panel is available in CoM/DPC modes.  The unlock
        # button sits inside that panel, so the panel itself must stay enabled
        # for the button to be clickable; only the controls it guards follow
        # its checked state.
        in_com = dmod in ["CoMMod", "DPCMod"]
        unlocked = in_com and self.ScanDirUnlock.isChecked()
        self.comControls.setEnabled(in_com)
        self.ScanDirUnlock.setEnabled(in_com)
        self.AutoCurl.setEnabled(in_com)
        self.ScanDir180.setEnabled(in_com)
        for ctrl in (self.ScanDir, self.ScanDir_NF, self.ScanDirYFlip):
            ctrl.setEnabled(unlocked)

        # Highlight scan direction panel if not yet aligned
        from ..gui.theme import set_state
        needs_alignment = (dmod in ["CoMMod", "DPCMod"]) and (not self.P.ScanDirInit)
        set_state(self.comControls, "attention" if needs_alignment else None)

    # ------------------------------------------------------------------
    # drawSegDetr — segmented-detector annotations on the diffraction pattern
    # ------------------------------------------------------------------
    def drawSegDetr():
        """
        Draw (or move) the segmented detector overlay on the diffraction pattern.

          self.A.SegDetrL  : list of Line2D — one per segment divider
          self.A.SegDetrL0 : Line2D — the thicker reference divider at DetRot
          self.A.SegDetrCir: list of Line2D — the NRung-1 interior circles
          self.A.SegDetrP0 : InteractivePoint — rotation handle midway along the reference line

        Existing artists are updated in place (the handle may be the one being dragged: replacing it
        would end the drag); only a change of the number of segments/rungs makes new lines.
        """
        ax = self.Fig.Diffraction.ax
        ri_idx, ro_idx = self.AnnRi.value()
        ri_px = ri_idx * self.D.annWidth
        ro_px = ro_idx * self.D.annWidth
        nseg = int(self.NSeg.value())
        nrung = int(self.NRung.value())
        dr = self.DetRot.value()          # degrees
        b0 = np.asarray(self.B0, float)   # (x, y) beam centre in pixels

        seg_angles = np.radians(np.linspace(dr, dr + 360.0, nseg + 1)[:-1])
        rung_radii = np.linspace(ri_px, ro_px, nrung + 1)[1:-1] if nrung > 1 else np.array([])
        theta = np.linspace(0, 2 * np.pi, 361)

        def spoke(a):
            return ([b0[0] + ri_px * np.cos(a), b0[0] + ro_px * np.cos(a)],
                    [b0[1] + ri_px * np.sin(a), b0[1] + ro_px * np.sin(a)])

        if len(self.A.SegDetrL or []) != nseg or len(self.A.SegDetrCir or []) != len(rung_radii) \
                or self.A.SegDetrL0 is None:
            removeSegDetr(self, keep_handle=True)
            self.A.SegDetrL = [ax.plot([], [], color='w', linewidth=1.5, zorder=5, solid_capstyle='round')[0]
                               for _ in range(nseg)]
            self.A.SegDetrL0, = ax.plot([], [], color='w', linewidth=3.0, zorder=5, solid_capstyle='round')
            self.A.SegDetrCir = [ax.plot([], [], color='w', linewidth=1.0, zorder=5)[0] for _ in rung_radii]
        for line, a in zip(self.A.SegDetrL, seg_angles):
            line.set_data(*spoke(a))
        self.A.SegDetrL0.set_data(*spoke(np.radians(dr)))
        for circ, r in zip(self.A.SegDetrCir, rung_radii):
            circ.set_data(b0[0] + r * np.cos(theta), b0[1] + r * np.sin(theta))

        # the rotation handle sits midway along the 0-degree divider, off the outer ring's handle, so it
        # turns the detector without resizing it (it used to sit on the outer radius, where a drag could grab either)
        tip = b0 + 0.5 * (ri_px + ro_px) * np.array([np.cos(np.radians(dr)), np.sin(np.radians(dr))])
        if self.A.SegDetrP0 is None:
            pt_artist = ax.scatter(tip[0], tip[1], color='w', s=60, zorder=6, animated=False)
            self.A.SegDetrP0 = InteractivePoint(pt_artist)
            self.A.SegDetrP0.connect()
            # dragging the handle turns the detector; the dividers and rings follow it while dragged
            self.A.SegDetrP0.companions = lambda: segArtists(self, handle=False)
            self.A.SegDetrP0.positionChanged.connect(lambda: moveAnnDetr())
        elif not self.A.SegDetrP0.dragging:
            self.A.SegDetrP0.point.set_offsets([tip])
        if self.A.adf is not None:
            self.A.adf.companions = lambda: segArtists(self) if self.DetrMode.currentData() == "DPCMod" else []

        refreshCanvas(self.Fig.Diffraction.canvas, self.A.adf, self.A.SegDetrP0)

    # ------------------------------------------------------------------
    # drawScanDir — scan-direction arrows on the diffraction pattern
    # ------------------------------------------------------------------
    def drawScanDir():
        """
        Draw (or move) the scan X/Y direction arrows used to align the scan direction.

        Two arrows from the beam centre along the scan X and Y axes, each labelled and with a drag
        handle at its tip.  Dragging the X handle sets ScanDir; dragging the Y handle sets
        ScanDir from its angle less 90° (or plus, with Y flipped).  Updated in place: replacing a
        handle while it is dragged would end the drag, and the labels were added anew on every
        change, piling up on the pattern.
        """
        ax = self.Fig.Diffraction.ax
        sd = self.ScanDir.value()      # scan rotation in degrees
        syf = 1 - 2 * self.ScanDirYFlip.isChecked()   # Y flip: +1 or -1
        b0 = np.asarray(self.B0, float)
        arrow_len = max(20.0, 0.25 * self.P.RMax)
        tips = {"X": b0 + arrow_len * np.array([np.cos(np.radians(sd)), np.sin(np.radians(sd))]),
                "Y": b0 + arrow_len * np.array([np.cos(np.radians(sd + 90.0 * syf)),
                                                 np.sin(np.radians(sd + 90.0 * syf))])}
        colours = {"X": '#FF8C00', "Y": '#00BFFF'}

        for k in ("X", "Y"):
            tip, colour = tips[k], colours[k]
            line = getattr(self.A, f"ScanDir{k}line")
            if line is None:
                line, = ax.plot([], [], color=colour, linewidth=2.0, zorder=7, solid_capstyle='round')
                setattr(self.A, f"ScanDir{k}line", line)
            line.set_data([b0[0], tip[0]], [b0[1], tip[1]])
            label = getattr(self.A, f"ScanDir{k}text")
            if label is None:
                label = ax.text(0, 0, k, color=colour, fontsize=8, fontweight='bold', zorder=8,
                                ha='center', va='center')
                setattr(self.A, f"ScanDir{k}text", label)
            label.set_position(tuple(b0 + 1.15 * (tip - b0)))       # just beyond the handle
            handle = getattr(self.A, f"ScanDir{k}circ")
            if handle is None:
                pt = ax.scatter(tip[0], tip[1], color=colour, s=50, zorder=9, animated=False)
                handle = InteractivePoint(pt)
                handle.connect()
                handle.companions = lambda: scanArtists(self)
                handle.positionChanged.connect(lambda: moveAnnDetr())
                setattr(self.A, f"ScanDir{k}circ", handle)
            elif not handle.dragging:
                handle.point.set_offsets([tip])

        refreshCanvas(self.Fig.Diffraction.canvas, self.A.ScanDirXcirc, self.A.ScanDirYcirc)

    # ------------------------------------------------------------------
    # moveAnnDetr — live-update detectors when parameters change
    # ------------------------------------------------------------------
    def moveAnnDetr():

        def moveAnnR():
            """Update annular/round detector radii."""
            innerRadius, outerRadius = self.AnnRi.value()
            scale = self.DfPxR
            # which radius gives way when the two meet: the one being moved
            inner_moved = outerRadius == round(float(self.A.adf.radius[-1]) / self.D.annWidth)

            match self.sender():
                case self.A.adf:
                    # nearest ring: the radii come back from the drawn handles as e.g. 2.9999 rings,
                    # which truncating turned into ring 2, so every drag of the outer ring used to
                    # move the inner one in by a ring, down to 0
                    rings = np.rint(np.nan_to_num(self.A.adf.radius / self.D.annWidth))
                    innerRadius, outerRadius = (int(r) for r in rings)
                    inner_moved = self.A.adf.selectedPoint == 0
                case self.AnnRi_NF:
                    inner_moved = True
                    innerRadius = round(
                        self.AnnRi_NF.value() / self.D.annWidth / scale
                    )
                case self.AnnRo_NF:
                    inner_moved = False
                    outerRadius = round(
                        self.AnnRo_NF.value() / self.D.annWidth / scale
                    )

            innerRadius, outerRadius = ringPair(innerRadius, outerRadius, self.P.NRings, inner_moved)

            # Block signals to avoid update loops
            with signals_blocked(self.AnnRi, self.AnnRi_NF, self.AnnRo_NF):
                self.AnnRi.setValue((innerRadius, outerRadius))
                self.AnnRi_NF.setValue(innerRadius * self.D.annWidth * scale)
                self.AnnRo_NF.setValue(outerRadius * self.D.annWidth * scale)

            # The circles are drawn at the detector's edges.  While dragged they follow the mouse
            # instead (the detector is the nearest whole rings), unless the two met: one ring stays
            if self.sender() is not self.A.adf or not self.A.adf.dragging \
                    or rings.min() == rings.max():
                drawnRadii(innerRadius, outerRadius)

            # Refresh real-space image
            if self.Fig.Real.Image is None:
                from .dataset_cache import totalIntensity  # noqa: E402
                self.Fig.Real.Image = totalIntensity(self)
                plotImage(self, 'Real')
            # otherwise the image follows in moveAnnDetr, when the calculation policy allows
            # (this used to update it unconditionally and show it without brightness/contrast)

            # the DPC segments span the annulus: they follow its radii
            if self.DetrMode.currentData() == "DPCMod":
                drawSegDetr()

        def moveSeg():
            """
            Update segmented detector geometry.

            If the sender is SegDetrP0 (the drag handle), derive the new
            DetRot from the handle's position, update the UI, then redraw.
            Otherwise just redraw with the current UI values.
            """
            # If drag handle moved → compute new rotation from point position
            if (self.A.SegDetrP0 is not None
                    and self.sender() is self.A.SegDetrP0):
                xy = self.A.SegDetrP0.position  # (x, y) in data coords
                b0 = self.B0
                new_rot = float(
                    np.degrees(np.arctan2(xy[1] - b0[1], xy[0] - b0[0]))
                ) % 360.0

                with signals_blocked(self.DetRot, self.DetRot_NF):
                    self.DetRot.setValue(int(round(new_rot)))
                    self.DetRot_NF.setValue(new_rot)

            # Redraw all SegDetr annotations with updated parameters
            drawSegDetr()

        def moveScan():
            """
            Live-update scan direction from drag handle or UI spinner.

            If the sender is ScanDirXcirc: derive new ScanDir from the angle
            of that handle relative to B0.
            If the sender is ScanDirYcirc: derive ScanDir = angle - 90° (corrected
            for the Y-flip setting, since the Y arrow is always perpendicular to X).
            Then redraw both arrows with the updated ScanDir value.
            """
            b0 = self.B0
            syf = 1 - 2 * self.ScanDirYFlip.isChecked()

            if (self.A.ScanDirXcirc is not None
                    and self.sender() is self.A.ScanDirXcirc):
                # X handle moved: its angle is the new ScanDir
                xy = self.A.ScanDirXcirc.position
                new_sd = float(
                    np.degrees(np.arctan2(xy[1] - b0[1], xy[0] - b0[0]))
                ) % 360.0
                with signals_blocked(self.ScanDir, self.ScanDir_NF):
                    self.ScanDir.setValue(int(round(new_sd)))
                    self.ScanDir_NF.setValue(new_sd)

            elif (self.A.ScanDirYcirc is not None
                  and self.sender() is self.A.ScanDirYcirc):
                # Y handle moved: its angle is ScanDir + 90*syf → subtract to get ScanDir
                xy = self.A.ScanDirYcirc.position
                y_ang = float(
                    np.degrees(np.arctan2(xy[1] - b0[1], xy[0] - b0[0]))
                )
                new_sd = (y_ang - 90.0 * syf) % 360.0
                with signals_blocked(self.ScanDir, self.ScanDir_NF):
                    self.ScanDir.setValue(int(round(new_sd)))
                    self.ScanDir_NF.setValue(new_sd)

            # Redraw scan direction arrows with updated angle
            drawScanDir()

        # --- dispatch ---
        dmod = self.DetrMode.currentData()
        ri, ro = self.AnnRi.value()
        dr = self.DetRot.value()
        sd = self.ScanDir.value()
        syf = 1 - 2 * self.ScanDirYFlip.isChecked()

        match self.sender():
            case self.A.adf | self.AnnRi | self.AnnRi_NF | self.AnnRo_NF:
                moveAnnR()
            case (self.DetRot | self.DetRot_NF | self.NRung | self.NSeg
                  | self.A.SegDetrCir | self.A.SegDetrL
                  | self.A.SegDetrL0 | self.A.SegDetrP0):
                moveSeg()
            case (self.ScanDirUnlock | self.ScanDirYFlip
                  | self.ScanDir | self.ScanDir_NF
                  | self.A.ScanDirXline | self.A.ScanDirYline
                  | self.A.ScanDirXcirc | self.A.ScanDirYcirc):
                moveScan()
            case self.DetrMode | self.UpdateImages:
                moveAnnR()
                if self.ScanDirUnlock.isChecked():
                    moveScan()

        # --- image updates ---
        # the radii as they are now: moveAnnR has just applied a typed or clicked value (reading them
        # before the dispatch left every radius-box edit one step behind: the image of the previous
        # radius, which made the outer radius look inclusive of one more ring than MATLAB)
        ri, ro = self.AnnRi.value()
        dr, sd = self.DetRot.value(), self.ScanDir.value()     # (the same for the rotation and scan direction)
        syf = 1 - 2 * self.ScanDirYFlip.isChecked()
        if toUpdateImage(self):
            # Recompute BF/DF only if annular radii changed
            if isDiffToPrev(self, 'AnnR', [ri, ro]):
                # 2D distance matrix is recalculated in integrateAnnular;
                # here just recompute the real-space image from cached adfImages
                mask_ann = compute.annular_mask(self.A.k, ri, ro)
                self.Fig.DiffractionMask.Image = mask_ann.astype(self.D.DataType)
                self.Fig.Real.Image = self.adfImages[:, :, ri:ro].sum(axis=2)

            # CoM or DPC computation
            if dmod in ["CoMMod", "DPCMod"]:
                # everything the CoM/DPC images depend on, including the mode itself
                if isDiffToPrev(self, 'CoM_P', [dmod, ri, ro, sd, syf, dr,
                                                self.NSeg.value(), self.NRung.value()]):
                    if dmod == "CoMMod":
                        calcCoM(ri, ro, sd, syf)
                    else:                        # DPCMod
                        calcDPC(ri, ro, dr, sd, syf)

            plotAllPatterns()

    # ------------------------------------------------------------------
    # drawAnnDetr — initialise the annular detector annotations
    # ------------------------------------------------------------------
    def drawAnnDetr():
        """Initialise the annular detector InteractiveAnnulus annotation."""
        c = self.B0
        r1 = self.AnnRi.value()[0] * self.D.annWidth
        r2 = self.AnnRi.value()[1] * self.D.annWidth

        if self.A.adf is None:
            self.A.adf = InteractiveAnnulus(self.Fig.Diffraction.ax, c, r1, r2, color='r')
            self.A.adf.connect()
            self.A.adf.updateCircle.connect(lambda: moveAnnDetr())

    def drawnRadii(ri, ro):
        """Put the drawn circles at the edges of the detector of rings ri .. ro - 1."""
        self.A.adf.center = np.array(self.B0, float)
        self.A.adf.radius = np.array([ri, ro], float).clip(np.finfo(np.single).eps) * self.D.annWidth
        self.A.adf.redraw()

    # ------------------------------------------------------------------
    # integrateAnnular — build the adfImages cube
    # ------------------------------------------------------------------
    def integrateAnnular():
        """
        Build self.adfImages: (NFrY, NFrX, n_rings) cube of annular integrals.
        Only rerun when something it depends on changed: the dataset (or its values), the
        transmitted-beam centre, the beam-position fit or the ring width (Annular Integration Step).
        Returns whether it was.
        """
        syncRings(self)
        shape_r, shape_d = real_shape(self.D), diffraction_shape(self.D)
        key = (id(self.Data), compute.data_generation(), shape_r, shape_d,
               tuple(np.asarray(self.B0, float).ravel()), float(self.D.annWidth), beamKey(self))
        if getattr(self, "adfKey", None) == key and self.A.k is not None:
            return False
        # ring number of every pixel, (NPxY, NPxX), and the integral of
        # every ring for every probe position (the rings about the beam's position there, with a fit)
        self.A.k = compute.radial_index(shape_d, self.B0, self.D.annWidth)
        path = beamPath(self)
        if path is None:
            cube = compute.ring_integrals(self.Data, self.A.k, self.D.GPU)
        else:
            cube = compute.follow_ring_integrals(self.Data, shape_d, self.B0, self.D.annWidth, path, self.D.GPU)
        self.adfImages = cube.reshape(*shape_r, -1)
        self.adfKey = key
        self.Prev.AnnR = self.Prev.CoM_P = None         # images from the old rings are stale
        limitAnnUI()
        if self.A.adf is not None:              # the rings drawn on the pattern
            drawnRadii(*self.AnnRi.value())
        return True

    # ------------------------------------------------------------------
    # calcCoM — intensity-weighted centre-of-mass calculation (CoMMod)
    # ------------------------------------------------------------------
    def submitField(key, field, sd, syf, now):
        """Compute the detector-frame deflection *field* (cached per detector) on the compute thread,
        or here if *now*; then turn it into the scan frame and show the images derived from it."""
        later = {"plot": False}

        def show(f):
            fx, fy = compute.rotate_field(f[0], f[1] * syf, sd)     # into the scan frame
            setDeflectionImages(fx, fy)
            if later["plot"]:                       # arrived after this update's redraw: draw them now
                plotCoMImages()

        data, params = self.Data, key

        def run():
            return compute.cached("deflection_field", data, params, field)

        if now:
            show(run())
        else:
            def forget():                       # not shown: compute it again on the next update
                self.Prev.CoM_P = None
            later["plot"] = not self.computeThread.submit("deflection", run, show, forget)

    def calcCoM(ri, ro, sd, syf, now=False):
        """
        Compute CoM X/Y deflection images and derived iCoM/dCoM.

        Parameters
        ----------
        ri, ro : int
            Inner and outer annular radii (in units of annWidth): rings ri .. ro - 1.
        sd : float
            Scan-direction rotation angle in degrees.
        syf : int
            Y-flip factor: +1 (no flip) or -1 (flipped).
        """
        mask = compute.annular_mask(self.A.k, ri, ro)

        # The field in the detector frame depends only on the data and the detector; the scan
        # direction and Y flip are applied afterwards, so changing them (a scan-direction drag,
        # the second pass of Auto) does not read the dataset again.
        data, b0, device = self.Data, np.asarray(self.B0, float).copy(), self.D.GPU
        moments = ringMoments(b0)
        if moments is not None:
            # from the per-ring moments: no pass over the dataset, so done here and now
            self.computeThread.cancel("deflection")      # an older field must not replace this one
            fx, fy = compute.com_from_rings(self.adfImages.reshape(data.shape[0], -1), *moments, ri, ro)
            fx, fy = compute.rotate_field(fx, fy * syf, sd)
            setDeflectionImages(fx, fy)
            return
        path = beamPath(self)
        detector = None if path is None else _annulus(ri, ro)

        def field():
            if path is None:
                return compute.center_of_mass(data, mask, b0, device)
            return compute.follow_center_of_mass(data, detector, b0, path, device)

        submitField(("CoM", int(ri), int(ro), tuple(b0.ravel()), float(self.D.annWidth), beamKey(self)),
                    field, sd, syf, now)
        requestRingMoments(b0)

    def _annulus(ri, ro):
        """The detector of rings ri .. ro - 1 as a function of the beam centre (for the compute thread)."""
        return compute.follow_annulus(diffraction_shape(self.D), float(self.D.annWidth), int(ri), int(ro),
                                      self.adfImages.shape[-1])

    def _momentsKey(b0):
        return (id(self.Data), compute.data_generation(), tuple(np.asarray(b0, float).ravel()),
                float(self.D.annWidth), self.A.k.shape, beamKey(self))

    def ringMoments(b0):
        """``(mx, my)`` for the current dataset, beam centre and ring width, if they have been computed."""
        held = self.A.comMoments
        if held is None or held[0] != _momentsKey(b0) or getattr(self, "adfImages", None) is None:
            return None
        return held[1], held[2]

    def requestRingMoments(b0):
        """Compute the per-ring moments on the compute thread (after the CoM image), if they fit in
        RING_MOMENTS_RAM_FRACTION of the free memory; then changing the CoM radii is immediate."""
        if self.computeThread.isPending("com_moments") or self.A.k is None:
            return
        import psutil
        path, n_rings = beamPath(self), self.adfImages.shape[-1]
        need = compute.ring_moments_bytes(self.Data.shape[0], np.array(n_rings - 1))
        if need > RING_MOMENTS_RAM_FRACTION * psutil.virtual_memory().available:
            return
        key, data, k, device = _momentsKey(b0), self.Data, self.A.k.copy(), self.D.GPU
        width = float(self.D.annWidth)

        def moments():
            if path is None:
                return compute.ring_moments(data, k, b0, device)
            return compute.follow_ring_moments(data, k.shape, b0, width, path, device)

        def keep(result):
            self.A.comMoments = (key, *result)

        self.A.comMoments = None                         # free the old ones first
        self.computeThread.submit("com_moments", moments, keep)

    def setDeflectionImages(fx, fy):
        """Store a per-frame deflection field and every image derived from it."""
        shape = real_shape(self.D)
        self.Fig.CoMX.Image = np.asarray(fx).reshape(shape)
        self.Fig.CoMY.Image = np.asarray(fy).reshape(shape)
        self.Fig.CoMMag.Image, self.Fig.CoMPh.Image = compute.magnitude_phase(
            self.Fig.CoMX.Image, self.Fig.CoMY.Image)
        # phase shaded by magnitude: the phase image, its opacity set from CoMMag in plotImage
        self.Fig.CoMPhMag.Image = self.Fig.CoMPh.Image.copy()
        integratedImages(self)      # iCoM and dCoM, with the bandpass filter (Settings > Windows)

    # ------------------------------------------------------------------
    # calcDPC — segment-integral DPC calculation (DPCMod)
    # ------------------------------------------------------------------
    def calcDPC(ri, ro, dr, sd, syf, now=False):
        """
        Compute DPC X/Y deflection images from segmented-detector integrals.

        The annulus is divided into NRung rings and NSeg wedges (first wedge at
        rotation dr).  Each segment's integrated intensity is assigned to the
        segment's nominal centre of mass, giving a coarse-grained centre of mass
        in pixels (see compute.segment_weights).  The field is then taken into
        the scan frame exactly as for CoM.

        Results are stored in the same Fig.CoMX / CoMY / CoMMag / CoMPh slots so
        the existing plotAllPatterns() and display pipeline work without changes.

        Parameters
        ----------
        ri, ro : int
            Annular radii (in units of annWidth): rings ri .. ro - 1, the pixels CoM uses.
        dr : float
            Detector rotation angle in degrees.
        sd : float
            Scan-direction rotation angle in degrees.
        syf : int
            Y-flip factor: +1 (no flip) or -1 (flipped).
        """
        ann_mask = compute.annular_mask(self.A.k, ri, ro)

        n_seg, n_rung = int(self.NSeg.value()), int(self.NRung.value())
        data, b0, device, width = self.Data, np.asarray(self.B0, float).copy(), self.D.GPU, float(self.D.annWidth)

        path = beamPath(self)

        def field():
            if path is not None:
                return compute.follow_dpc(data, ann_mask, b0, ri * width, ro * width, n_seg, n_rung, dr, path, device)
            weights = compute.segment_weights(ann_mask, b0, ri * width, ro * width, n_seg, n_rung, dr)
            return compute.segmented_dpc(data, weights, device)

        # detector-frame field, kept while only the scan direction / Y flip change (as in calcCoM)
        submitField(("DPC", int(ri), int(ro), tuple(b0.ravel()), width, float(dr), n_seg, n_rung, beamKey(self)),
                    field, sd, syf, now)

    # ------------------------------------------------------------------
    # autoCurl — scan direction from the curl of the deflection field (MATLAB's AutoCurl)
    # ------------------------------------------------------------------
    def autoCurl():
        """Set the scan direction and Y flip that make the CoM/DPC field curl-free, recompute the
        images and close the scan-direction alignment (as MATLAB Quant4D's "Auto" button).  Of the two
        directions 180° apart, the one with iCoM bright at the atoms (compute.resolve_half_turn)."""
        from .utils import notifDLG
        from .window_manager import busyIndicator
        dmod = self.DetrMode.currentData()
        if dmod not in ("CoMMod", "DPCMod"):
            return
        if min(real_shape(self.D)) < 3:         # a line scan has no curl: set the direction by hand
            self.ScanDirNote.setText("Auto needs at least 3 × 3 positions")
            return
        ri, ro = self.AnnRi.value()
        dr, sd = self.DetRot.value(), float(self.ScanDir.value())
        syf = 1 - 2 * self.ScanDirYFlip.isChecked()

        def compute_field(sd, syf):
            if dmod == "CoMMod":
                calcCoM(ri, ro, sd, syf, now=True)
            else:
                calcDPC(ri, ro, dr, sd, syf, now=True)
            # remember what the images now show (the next update need not recompute them)
            isDiffToPrev(self, 'CoM_P', [dmod, ri, ro, sd, syf, dr, self.NSeg.value(), self.NRung.value()])

        # a field still being computed must not replace the fitted one
        if self.computeThread.isPending("beam_fit"):
            self.computeThread.cancel("deflection")         # (waiting would stop the beam-position fit)
        else:
            self.computeThread.waitIdle()
        qtw.QApplication.setOverrideCursor(qtc.Qt.CursorShape.WaitCursor)
        try:
            with busyIndicator(self):
                if self.Fig.CoMX.Image is None or isDiffToPrev(
                        self, 'CoM_P', [dmod, ri, ro, sd, syf, dr, self.NSeg.value(), self.NRung.value()]):
                    compute_field(sd, syf)
                if self.Fig.CoMX.Image is None:
                    return
                # back to the detector frame: undo the current rotation and Y flip
                u, v = compute.rotate_field(self.Fig.CoMX.Image, self.Fig.CoMY.Image, -sd)
                try:
                    # descan turns the fitted angle, so its plane is always taken off for the fit
                    angle, flip, _ = compute.scan_rotation_by_curl(
                        u, v * syf, prefer_deg=sd, prefer_flip=bool(self.ScanDirYFlip.isChecked()),
                        background="plane")
                    angle, skewness = compute.resolve_half_turn(u, v * syf, angle, flip, prefer_deg=sd,
                                                                background="plane")
                except ValueError as exc:
                    notifDLG(self, self, "warn", f"The scan direction could not be estimated: {exc}\n"
                                                 "Try changing the detector and repeating.",
                             "Automatic Curl Minimization Failed")
                    return
                with signals_blocked(self.ScanDir, self.ScanDir_NF, self.ScanDirYFlip):
                    self.ScanDir.setValue(angle)
                    self.ScanDir_NF.setValue(angle)
                    self.ScanDirYFlip.setChecked(flip)
                compute_field(angle, 1 - 2 * flip)
                self.ScanDirNote.setText(NOTE_ASSUMED if abs(skewness) > compute.HALF_TURN_SKEWNESS
                                         else NOTE_AMBIGUOUS)
        finally:
            qtw.QApplication.restoreOverrideCursor()

        # the alignment is done: lock the scan direction again
        self.P.ScanDirInit = 1
        if self.ScanDirUnlock.isChecked():
            with signals_blocked(self.ScanDirUnlock):
                self.ScanDirUnlock.setChecked(False)
            from .startup import unlockScanDir
            unlockScanDir(self)
        removeScanDir(self)
        enableAnnUI()
        plotAllPatterns()
        axisDirectionCallbacks(self, ("Diffraction",))

    def addHalfTurn():
        """Turn the scan direction by 180° (the choice Auto cannot make for certain) and update the images."""
        from .state import _sender as sent_by
        angle = (float(self.ScanDir_NF.value()) + 180.0) % 360.0
        with signals_blocked(self.ScanDir, self.ScanDir_NF):
            self.ScanDir.setValue(angle)
            self.ScanDir_NF.setValue(angle)
        self.P.ScanDirInit = 1
        self.ScanDirNote.setText("180° added")
        enableAnnUI()
        with sent_by(self, self.UpdateImages):      # a click asks for it, as Auto does: whatever the policy
            moveAnnDetr()
        axisDirectionCallbacks(self, ("Diffraction",))

    # ------------------------------------------------------------------
    # plotAllPatterns — refresh visible image windows
    # ------------------------------------------------------------------
    def plotAllPatterns():
        """Refresh the primary, mask, and (if in CoM/DPC mode) CoM images.  CoM images still being
        computed are drawn when they arrive (plotCoMImages), not twice."""
        ids = [
            iID
            for iType, iID in zip(self.G.ImgType, self.G.ImgID)
            if iType in ["Primary", "Mask"]
        ]
        for id in ids:
            if self.Fig[id].isVisible():
                plotImage(self, id)
        if not self.computeThread.isPending("deflection"):
            plotCoMImages()

    def plotCoMImages():
        if self.DetrMode.currentData() not in ["CoMMod", "DPCMod"]:
            return
        for iType, iID in zip(self.G.ImgType, self.G.ImgID):
            if iID != "ColorWheel" and iType == "CoM" and self.Fig[iID].isVisible():
                plotImage(self, iID)

    # ------------------------------------------------------------------
    # Main dispatch
    # ------------------------------------------------------------------
    if self.blockAllSignals:
        return

    b0 = self.B0
    dmod = self.DetrMode.currentData()

    match self.sender() if source is _SENDER else source:
        case "units" | self.SettingsWindow.DCSys | self.SettingsWindow.DCPos | self.SettingsWindow.DCUnit:
            limitAnnUI()
            # a new scale brings a new ring width: integrate again and show the detector as it is now
            # (while a session is applied, once at the end)
            if not getattr(self, "_applyingState", False) and integrateAnnular() and self.A.adf is not None:
                from .state import _sender as sent_by
                with sent_by(self, self.AnnRi):         # (also called outside a slot)
                    moveAnnDetr()
        case self.DetrMode:
            limitAnnUI()
            self.ScanDirUnlock.setChecked(False)
            enableAnnUI()
            integrateAnnular()
            # the previous mode (Virtual/Custom/...) may have replaced the real-space image, so the
            # "radii unchanged" shortcut must not skip recomputing it on entering this mode
            self.Prev.AnnR = None
            if dmod in ("CoMMod", "DPCMod") and not self.P.CoMRadiusInit:
                # first CoM/DPC visit with this dataset: the detector starts at the centre (inner radius 0)
                self.P.CoMRadiusInit = True
                with signals_blocked(self.AnnRi):
                    self.AnnRi.setValue((0, self.AnnRi.value()[1]))
                limitAnnUI()
            drawAnnDetr()
            if dmod == "DPCMod":
                drawSegDetr()
            moveAnnDetr()
            if dmod in ("CoMMod", "DPCMod") and not self.P.ScanDirInit:
                autoCurl()          # first CoM/DPC visit with this dataset: align the scan direction
            enableWindows(self, True)
        case (self.AnnRi | self.AnnRi_NF | self.AnnRo_NF
              | self.DetRot | self.DetRot_NF | self.NSeg | self.NRung
              | self.ScanDir | self.ScanDir_NF | self.ScanDirYFlip
              | self.UpdateImages):
            integrateAnnular()          # the dataset may have changed since (byte order, NaNs set to 0)
            moveAnnDetr()
            if self.sender() in (self.ScanDir, self.ScanDir_NF, self.ScanDirYFlip):
                self.ScanDirNote.setText(NOTE_AUTO)                # no longer what Auto chose
                axisDirectionCallbacks(self, ("Diffraction",))     # scan-direction arrows
        case self.AutoCurl:
            autoCurl()
        case self.ScanDir180:
            addHalfTurn()
        case self.AnnStep:      # new ring width: integrate again, the detector keeps its size
            integrateAnnular()
            if dmod == "DPCMod":
                drawSegDetr()
            moveAnnDetr()
        case self.ScanDirUnlock:
            self.P.ScanDirInit = 1
            enableAnnUI()
            removeScanDir(self)
            if self.ScanDirUnlock.isChecked():
                drawScanDir()
            axisDirectionCallbacks(self, ("Diffraction",))     # scan arrows hide while aligning


# ------------------------------------------------------------------
# Module-level helpers
# ------------------------------------------------------------------


#: What the scanning-direction panel says: before Auto, and about the 180° it chose.
NOTE_AUTO = "Auto assumes a thin, atomically resolved specimen"
NOTE_ASSUMED = "180° chosen for bright atoms in iCoM"
NOTE_AMBIGUOUS = "180° ambiguous: nearest direction kept"


def ringPair(ri: int, ro: int, n_rings: int, inner_moved: bool = False) -> tuple:
    """Detector radii as whole rings, in order, within ``0 .. n_rings`` and at least one ring apart;
    if they meet, the outer one gives way (the inner one if *inner_moved*)."""
    ri, ro = sorted((min(max(int(ri), 0), n_rings), min(max(int(ro), 0), n_rings)))
    if ri == ro:
        if (inner_moved and ri > 0) or ro == n_rings:
            ri -= 1
        else:
            ro += 1
    return ri, ro


def ringCount(self) -> int:
    """Rings of ``D.annWidth`` pixels about the beam centre that reach every pixel of the pattern (from
    each of the beam's positions, with a beam-position fit)."""
    if beamPath(self) is not None:
        return ringsNeeded(self)
    ny, nx = diffraction_shape(self.D)
    b0 = np.asarray(self.B0, float)
    corners = np.array([(x, y) for x in (0, nx - 1) for y in (0, ny - 1)], float)
    return int(np.hypot(*(corners - b0).T).max() / float(self.D.annWidth)) + 1


def syncRings(self) -> None:
    """The radii are counted in rings of ``D.annWidth`` pixels: when the ring width or the beam centre
    changed, set the number of rings and keep the detector's radii in pixels (a detector out to the
    last ring stays that).

    ``P.AnnRings`` keeps the radii as they were asked for, so rounding them to rings, or the pattern's
    edge, does not add up over many small changes (a scale edit, a dragged beam)."""
    width = float(self.D.annWidth)
    n = ringCount(self)
    value = tuple(int(v) for v in self.AnnRi.value())
    if self.P.AnnRings is not None:
        shown, counted, rings, asked = self.P.AnnRings
    else:
        counted = float(self.Prev.annWidth or width)        # the ring width the radii are counted in
        shown, rings, asked = (None, None), self.P.NRings or self.AnnRi.maximum(), (0.0, 0.0)
    # those changed since, by the user or a session
    asked = (asked[0] if value[0] == shown[0] else value[0] * counted,
             asked[1] if value[1] == shown[1] else
             np.inf if value[1] >= min(rings, self.AnnRi.maximum()) else value[1] * counted)
    if (counted, rings) != (width, n) or self.AnnRi.maximum() != n:
        value = ringPair(int(min(round(asked[0] / width), n)), int(round(min(asked[1] / width, n))), n)
        with all_signals_blocked(self):
            self.AnnRi.setRange(0, n)
            self.AnnRi.setValue(value)
    self.P.AnnRings = value, width, n, asked
    self.P.NRings, self.Prev.annWidth = n, width


def addScanDirControls(self) -> None:
    """The **+180°** button beside Auto and the line below that says how Auto chose between the two
    directions 180° apart (not in the .ui file); called once, before the pages are sized."""
    grid = self.comControls.layout()
    flip = self.ScanDirYFlip
    grid.removeWidget(flip)
    btn = qtw.QPushButton("+180°")
    btn.setObjectName("ScanDir180")
    btn.setEnabled(False)
    btn.setMinimumHeight(self.AutoCurl.minimumHeight())
    btn.setSizePolicy(self.AutoCurl.sizePolicy())
    for b in (self.AutoCurl, btn):              # little wider than their text: the slider needs the room
        b.setFixedWidth(b.fontMetrics().horizontalAdvance(b.text()) + 20)
    btn.setToolTip("Add 180° to the scan direction: inverts the contrast of iCoM and dCoM.\n"
                   "Use it when Auto chose the wrong one of the two directions the curl cannot tell apart")
    grid.addWidget(btn, 0, 5)
    grid.addWidget(flip, 0, 6)
    note = qtw.QLabel(NOTE_AUTO)
    note.setObjectName("ScanDirNote")
    note.setSizePolicy(qtw.QSizePolicy.Policy.Ignored, qtw.QSizePolicy.Policy.Preferred)   # never widens the window
    note.setAlignment(qtc.Qt.AlignmentFlag.AlignCenter)
    tip = ("Auto finds the direction that leaves the CoM/DPC field without curl, which fits an angle and the "
           "same angle + 180° equally well.\nOf the two it takes the one that makes iCoM bright at the atoms. This "
           "assumes a thin, atomically resolved specimen;\nif the contrast does not decide (ambiguous), the direction "
           "nearest the current one is kept. +180° changes it to the other.")
    note.setToolTip(tip)
    self.AutoCurl.setToolTip(self.AutoCurl.toolTip() + ".\n" + tip)
    grid.addWidget(note, 1, 0, 1, 7)
    self.ScanDir180, self.ScanDirNote = btn, note
    btn.clicked.connect(lambda: annularDetectorCallbacks(self))


#: Largest share of the free memory the per-ring CoM moments may use (frames x rings x 2 floats).
RING_MOMENTS_RAM_FRACTION = 0.10


def segArtists(self, handle=True) -> list:
    """The segmented-detector artists (dividers, reference divider, rung circles[, handle])."""
    arts = list(self.A.SegDetrL or []) + [self.A.SegDetrL0] + list(self.A.SegDetrCir or [])
    if handle and self.A.SegDetrP0 is not None:
        arts.append(self.A.SegDetrP0.point)
    return [a for a in arts if a is not None]


def scanArtists(self) -> list:
    """The scan-direction arrows, labels and both handles (each handle blits the others)."""
    arts = [self.A.ScanDirXline, self.A.ScanDirYline, self.A.ScanDirXtext, self.A.ScanDirYtext]
    arts += [h.point for h in (self.A.ScanDirXcirc, self.A.ScanDirYcirc) if h is not None]
    return [a for a in arts if a is not None]


def _removeArtist(art) -> None:
    try:
        art.remove()
    except (ValueError, AttributeError, NotImplementedError):
        pass


def removeSegDetr(self, keep_handle=False) -> None:
    """Remove the segmented-detector overlay (and its rotation handle unless *keep_handle*)."""
    for line in list(self.A.SegDetrL or []) + list(self.A.SegDetrCir or []) + [self.A.SegDetrL0]:
        if line is not None:
            _removeArtist(line)
    self.A.SegDetrL = self.A.SegDetrCir = self.A.SegDetrL0 = None
    if not keep_handle and self.A.SegDetrP0 is not None:
        self.A.SegDetrP0.remove()
        self.A.SegDetrP0 = None


def removeScanDir(self) -> None:
    """Remove the scan-direction arrows, their labels and handles."""
    for k in ("X", "Y"):
        for kind in ("line", "text"):
            art = getattr(self.A, f"ScanDir{k}{kind}")
            if art is not None:
                _removeArtist(art)
                setattr(self.A, f"ScanDir{k}{kind}", None)
        handle = getattr(self.A, f"ScanDir{k}circ")
        if handle is not None:
            handle.remove()
            setattr(self.A, f"ScanDir{k}circ", None)


ROUND_STEPS_MRAD = (0.01, 0.02, 0.025, 0.05, 0.1, 0.2, 0.25, 0.5, 1.0, 2.0, 2.5, 5.0, 10.0)


def fitRingStep(width_px: float, radius_px: float, mrad_per_px: float = 0.0) -> float:
    """The annular ring width (pixels) for one asked for, made to divide the transmitted beam's
    radius so a ring edge falls on the beam's edge and an annulus can be set to α exactly
    (feedback 2026-12-22).  With a calibration, a round step in mrad (0.1, 0.25, 0.5, 1, 2, ...)
    that divides α is used, the one nearest the step asked for, within a factor of 4 (feedback
    2026-12-23: α = 12 mrad on 7.37 px gave 12/7 = 1.714 because the shown scale is rounded, so α
    was 11.9998; now 2); otherwise radius / n for the whole number n nearest radius / width_px.  Unchanged while there
    is no beam radius."""
    width_px, radius_px, mrad_per_px = float(width_px), float(radius_px), float(mrad_per_px)
    if radius_px <= 0 or width_px <= 0:
        return width_px
    if mrad_per_px > 0:
        alpha, asked = radius_px * mrad_per_px, width_px * mrad_per_px
        # α from the rounded scale is a little off (11.9998 for 12): α as entered, to 0.01 mrad
        # (the scale is shown to 4 decimals: α is off by up to radius × 0.00005)
        if abs(alpha - round(alpha, 2)) <= radius_px * 5e-5 + 1e-9:
            alpha = round(alpha, 2)
        fits = [s for s in ROUND_STEPS_MRAD
                if 0.25 <= s / asked <= 4.0 and alpha / s >= 1
                and abs(alpha / s - round(alpha / s)) < 1e-6 * alpha / s]
        if fits:
            best = min(fits, key=lambda s: (abs(np.log(s / asked)), -s))
            return radius_px / round(alpha / best)      # a whole number of rings in the radius
    return radius_px / max(1, int(round(radius_px / width_px)))


def fitRingWidth(self, width_px: float) -> float:
    """:func:`fitRingStep` for this window's beam radius and calibration."""
    return fitRingStep(width_px, float(self.TBR.value()), float(self.mradPx.value()))


def annStepChanged(self) -> None:
    """Annular Integration Step (mrad) edited: the ring width in pixels, fitted to the beam
    (:func:`fitRingWidth`); in Annular/CoM/DPC modes the annular images are integrated again (in
    Alignment mode that happens on leaving it)."""
    if self.blockAllSignals or self.Data is None:
        return
    mrad_per_px = float(self.mradPx.value())
    if mrad_per_px <= 0:
        return
    self.D.annWidth = fitRingWidth(self, float(self.AnnStep.value()) / mrad_per_px)
    syncRings(self)                 # in every mode: a session saved now counts the radii in these rings
    shown = self.D.annWidth * mrad_per_px
    if abs(shown - float(self.AnnStep.value())) > 0.5 * 10 ** -self.AnnStep.decimals():
        with signals_blocked(self.AnnStep):
            self.AnnStep.setValue(shown)            # the step that fits, as it is used
    if self.DetrMode.currentData() in ("AnnMod", "CoMMod", "DPCMod"):
        annularDetectorCallbacks(self)


# ------------------------------------------------------------------
# iCoM / dCoM bandpass filter (Settings > Windows)
# ------------------------------------------------------------------
# iCoM/dCoM bandpass filter.  The limits are kept in pixels of the scan's Fourier transform along x,
# i.e. cycles per scan width (``compute.fourier_radius``: the same spatial frequency in every
# direction, also on a non-square scan), in ``P.Bandpass``; the spin boxes show them in the unit
# chosen beside them.  1/Å and mrad need a calibrated scan step (mrad also the accelerating voltage:
# θ = λk); a radius r px is ``r / (NFrX · step)`` 1/Å.
BANDPASS_UNITS = (("px", "px"), ("1/Å", "invA"), ("mrad", "mrad"))
_ANGSTROM = {"pm": 0.01, "A": 1.0, "nm": 10.0, "um": 1e4}


def bandpassScale(self, unit=None) -> "float | None":
    """Display units per Fourier pixel for *unit* (default: the one chosen), or None if not available."""
    unit = unit or (self.SettingsWindow.BandpassUnits.currentData() or "px")
    if unit == "px":
        return 1.0
    d = self.D
    if d is None or d.ScanUnits not in _ANGSTROM or d.ScanStep <= 0:
        return None
    per_A = 1.0 / (d.NFrX * d.ScanStep * _ANGSTROM[d.ScanUnits])        # 1/Å per Fourier pixel
    if unit == "invA":
        return per_A
    from .io.emd import mrad_per_inverse_angstrom  # noqa: E402
    return per_A * mrad_per_inverse_angstrom(d.kV) if d.kV and d.kV > 0 else None


def bandpassLimits(self) -> tuple:
    """(low, high) of the iCoM/dCoM bandpass filter, pixels of the scan's Fourier transform."""
    stored = getattr(self.P, "Bandpass", None)
    if stored is not None:
        lo, hi = stored
    else:                                               # before a dataset sets them
        sw = self.SettingsWindow
        f = bandpassScale(self) or 1.0
        lo, hi = sw.BandpassFilterLow.value() / f, sw.BandpassFilterHigh.value() / f
    return min(lo, hi), max(lo, hi)


def integratedImages(self) -> None:
    """iCoM and dCoM (iDPC/dDPC) from the CoM X/Y images, bandpass-filtered as set.  The background
    chosen (descan) is taken off for iCoM only: CoM X/Y stay as measured, and dCoM is hardly affected."""
    fx, fy = self.Fig.CoMX.Image, self.Fig.CoMY.Image
    if fx is None or fy is None:
        return
    lo, hi = bandpassLimits(self)
    background = self.SettingsWindow.ICoMBackground.currentData()
    self.Fig.iCoM.Image = compute.fourier_bandpass(compute.integrate_field(fx, fy, background), lo, hi,
                                                   boundary="mirror")
    # the Fourier divergence of the scan taken as periodic (feedback 2026-12-22): mirrored like iCoM
    # it was further off at the edges, where the component across them would jump from f to -f
    self.Fig.dCoM.Image = compute.fourier_bandpass(compute.fourier_divergence(fx, fy), lo, hi)


def _bandpassMax(self) -> float:
    """The corner of the scan's Fourier transform, cycles per scan width (as MATLAB's bandpass_max)."""
    from .layout import real_shape
    ny, nx = real_shape(self.D)
    return float(max(1.0, np.ceil(np.hypot(nx / 2, nx / 2))))       # half a cycle per pixel along x and y


def showBandpass(self) -> None:
    """Show the stored limits on the slider (px) and spin boxes (chosen unit); grey out the units
    that need a calibration that is not there (falling back to px)."""
    sw = self.SettingsWindow
    if self.D is None:
        return
    combo = sw.BandpassUnits
    with signals_blocked(combo):
        for i in range(combo.count()):
            item = combo.model().item(i)
            ok = bandpassScale(self, combo.itemData(i)) is not None
            item.setEnabled(ok)
            item.setToolTip("" if ok else "Needs a calibrated scan step (Settings > Windows > Real-space)"
                            + (" and an accelerating voltage" if combo.itemData(i) == "mrad" else ""))
        if bandpassScale(self) is None:
            combo.setCurrentIndex(combo.findData("px"))
    f = bandpassScale(self) or 1.0
    kmax = _bandpassMax(self)
    lo, hi = bandpassLimits(self)
    px = combo.currentData() == "px"
    with signals_blocked(sw.BandpassFilter, sw.BandpassFilterLow, sw.BandpassFilterHigh):
        sw.BandpassFilter.setRange(0, int(kmax))
        sw.BandpassFilter.setValue((int(round(lo)), int(round(hi))))
        for w, v in ((sw.BandpassFilterLow, lo), (sw.BandpassFilterHigh, hi)):
            w.setDecimals(0 if px else 4)
            w.setSingleStep(1.0 if px else max(f, 10.0 ** -4))
            w.setRange(0, kmax * f)
            w.setValue(v * f)


def resetBandpass(self) -> None:
    """New dataset: the filter keeps every spatial frequency of the scan (0 .. the corner of its FFT)."""
    self.P.Bandpass = (0.0, _bandpassMax(self))
    showBandpass(self)


def bandpassCallbacks(self, source=None) -> None:
    """Range slider, spin boxes and units kept in step; iCoM/dCoM recomputed from the stored CoM images."""
    from .plotting import plotImage
    sw = self.SettingsWindow
    if self.D is None:
        return
    source = source if source is not None else self.sender()
    before = bandpassLimits(self)
    if source is sw.BandpassFilter:
        self.P.Bandpass = tuple(float(v) for v in sw.BandpassFilter.value())
    elif source in (sw.BandpassFilterLow, sw.BandpassFilterHigh):
        f = bandpassScale(self) or 1.0
        lo, hi = sw.BandpassFilterLow.value() / f, sw.BandpassFilterHigh.value() / f
        self.P.Bandpass = (min(lo, hi), max(lo, hi))
    showBandpass(self)                       # (units: only the display changes)
    if bandpassLimits(self) == before:
        return
    if self.DetrMode.currentData() in ("CoMMod", "DPCMod") and self.Fig.CoMX.Image is not None:
        integratedImages(self)
        for id in ("iCoM", "dCoM"):
            if self.Fig[id].isVisible():
                plotImage(self, id)


ICOM_BACKGROUNDS = (("Plane (descan)", "plane"), ("Mean", "mean"), ("None", "none"))


def addBackgroundChoice(self) -> None:
    """The iCoM background list below the bandpass filter (not in the .ui file)."""
    sw = self.SettingsWindow
    label, combo = qtw.QLabel("iCoM background"), qtw.QComboBox()
    label.setObjectName("ICoMBackgroundLabel")
    combo.setObjectName("ICoMBackground")
    label.setBuddy(combo)
    for text, background in ICOM_BACKGROUNDS:
        combo.addItem(text, background)
    combo.setToolTip("Subtracted from CoM X and Y before they are integrated to iCoM (iDPC); the CoM images and dCoM "
                     "are not changed.\nPlane: the ramp that descan and an offset beam centre add. Mean: the offset only.\n"
                     "Switched to Mean while a beam-position fit is in use (Alignment mode), and back when it is turned off")
    grid = sw.BandpassFilterBox.layout()
    grid.addWidget(label, 2, 0)
    grid.addWidget(combo, 2, 1, 1, 2)
    sw.ICoMBackgroundLabel, sw.ICoMBackground = label, combo
    combo.currentIndexChanged.connect(lambda *_: iCoMBackgroundChanged(self))


def iCoMBackgroundChanged(self) -> None:
    from .plotting import plotImage
    backgroundChosen(self)              # by the user: turning the beam-position fit off keeps it
    if self.D is None or self.DetrMode.currentData() not in ("CoMMod", "DPCMod") or self.Fig.CoMX.Image is None:
        return
    integratedImages(self)
    if self.Fig.iCoM.isVisible():
        plotImage(self, "iCoM")


def connectBandpass(self) -> None:
    sw = self.SettingsWindow
    addBackgroundChoice(self)
    with signals_blocked(sw.BandpassUnits):
        sw.BandpassUnits.clear()
        for text, unit in BANDPASS_UNITS:
            sw.BandpassUnits.addItem(text, unit)
    sw.BandpassFilter.valueChanged.connect(lambda *_: bandpassCallbacks(self))
    sw.BandpassFilterLow.valueChanged.connect(lambda *_: bandpassCallbacks(self))
    sw.BandpassFilterHigh.valueChanged.connect(lambda *_: bandpassCallbacks(self))
    sw.BandpassUnits.currentIndexChanged.connect(lambda *_: bandpassCallbacks(self))
