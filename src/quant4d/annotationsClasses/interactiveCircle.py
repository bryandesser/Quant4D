from matplotlib.backend_tools import Cursors
from matplotlib.backend_bases import MouseButton
from matplotlib.backend_bases import MouseEvent
from PyQt5 import QtCore as qtc
from PyQt5 import QtWidgets as qtw
from PyQt5 import QtGui as qtg
from typing import Any

import weakref

import numpy as np

from ._keys import set_key_target


def _hover_state(canvas) -> dict:
    """{id(circle): cursor or None} of the circles on *canvas*, for the shared hover cursor."""
    state = getattr(canvas, "_circleHover", None)
    if state is None:
        state = {}
        canvas._circleHover = state
    return state


def _circles_on(canvas) -> "weakref.WeakSet":
    """The circles listening to *canvas*: a press on one's body gives way to another's handle."""
    circles = getattr(canvas, "_interactiveCircles", None)
    if circles is None:
        circles = weakref.WeakSet()
        canvas._interactiveCircles = circles
    return circles


class InteractiveCircle(qtc.QObject):
    """
    Generate one or more circles with which the user can interact

    center:         (x,y) point pair defining the center of the circle(s)
    radius:         (n,) float/int defining the radius of any/all circle(s) in axis units
    axis:           matplotlib.axes._subplots.AxesSubplot (i.e. self.Fig[id].ax)
    color:          matplotlib color specs (https://matplotlib.org/stable/tutorials/colors/colors.html)
    interactions:   'all'           radius and center can be changed (default)
                    'resize'        only radius can be changed, center is locked
                    'translate'     only center can be changed, radius is locked
                    'none'          no user modifications allowed
    """
    updateCircle = qtc.pyqtSignal()
    rightClick = qtc.pyqtSignal(MouseEvent)

    lock = None  # only one InteractiveCircle can be interactived with at a time

    def __init__(self, axis, center=None, radius=None, color: Any = 'r', interactions='all'):
        super().__init__()

        # set defaults for center and radius if none are provided

        # properties
        self.x = np.cos(2 * np.pi * np.arange(0.0, 1.01, 0.01))     # keep basic circle on hand for convenience
        self.y = np.sin(2 * np.pi * np.arange(0.0, 1.01, 0.01))     #
        # force conversion to array; accepts tuple or list input
        self.center = np.array(center)
        # force conversion to array; accepts scalar, tuple, or list input
        self.radius = np.array([radius]).flatten()
        self.transform = None                                       # defines the current user interaction
        self.selectedPoint = None                                   # reference to the selected point
        self.press = None                                           # passes along artist information between on_press and on_motion
        self.color = color                                          # annotation color
        self.interactions = interactions                            # allowed interactions, defined above
        # Artists that move with this annotation (e.g. symmetry copies, DPC segment lines): a callable
        # returning them.  While dragged they are blitted with it; left in the background taken at
        # the press, they would stay at their old place until the drag ends.
        self.companions: Any = None

        # plot circle(s) based on provided radius/radii
        self.circ = axis.plot(self.x[:, None] * self.radius[None, :] + self.center[0],
                              self.y[:, None] * self.radius[None, :] + self.center[1], color=color)

        # plot point at each radius, if more than one present
        self.point = axis.scatter(self.center[0] + self.radius, self.center[1].repeat(self.radius.size), color=color)
        # direction of each point from the centre (unit vectors); kept for a point at radius 0, which
        # has no direction of its own (dividing by its distance made it NaN, and it vanished)
        self._dirs = np.tile([1.0, 0.0], (self.radius.size, 1))

        # hide any intermediate points, only keeping first and last visible
        sz = np.zeros_like(self.radius)
        _default_sz = float(self.point.get_sizes()[0])  # get_sizes() returns ndarray; extract scalar
        sz[0] = sz[-1] = _default_sz
        self.point.set_sizes(sz)

        # points are only needed for resizing
        if interactions in ["none", "translate"]:
            self.point.set_visible(False)

        # shortcuts
        self.canvas = self.circ[0].figure.canvas
        self.axis = self.circ[0].axes

        # Ordinary artists, drawn by every redraw; they are animated (blitted) only while dragged.
        # (Created animated, they were invisible until first clicked once nothing blitted them.)
        self.background = None                  # taken when a drag starts
        self.canvas.draw_idle()

    def containsArtist(self, event):
        """
        this funciton decides whether or not the current mouseevent
        includes any artists (circles or points),

        input:      event -> matplotlib.backend_bases.MouseEvent

        events are connected through InteractiveCircle.connect():
                        - button_press_event
                        - button_release_event
                        - motion_notify_event

        return:     (containsPoint,contains) -> (bool,bool), where:
                        - containsPoint is True if the curosr has selected
                            or hovered over any points
                        - contains is True if the cursor has selected
                            or hovered over any circles or points, including
                            within the circle with the largest radius
        """
        containsCirc = []
        for iCirc in self.circ:
            c, _ = iCirc.contains(event)
            containsCirc.append(c)

        # is a circle included?
        if (True in containsCirc):
            containsCirc = True
        else:
            containsCirc = False

        # is a point included? if more than one and no current selectedPoint, select the last one in the list
        containsPoint, attrd = self.point.contains(event)
        if (containsPoint) and (self.selectedPoint is None):
            self.selectedPoint = attrd["ind"][-1]

        if event.name == "motion_notify_event" and InteractiveCircle.lock is None:
            self.selectedPoint = None

        # are any artists included in the click?
        contains = containsCirc or containsPoint

        # check if press is within the radius of the outer circle (i.e. not ON the circle);
        # outside the axes (e.g. a drag released beyond the image) there are no data coordinates
        inside_axes = event.xdata is not None and event.ydata is not None
        if inside_axes and (np.linalg.norm(np.array([event.xdata, event.ydata], float) - self.center) <= self.radius[-1]) \
                and (self.interactions in ["all", "translate"]):
            contains = True

        return containsPoint, contains

    @property
    def shown(self) -> bool:
        """A hidden annotation (circles not visible, e.g. a disabled custom mask) takes no mouse
        input and keeps its handle hidden (the handle used to reappear on the next mouse move)."""
        return bool(self.circ) and self.circ[0].get_visible()

    def disconnect(self):
        """Stop listening to the mouse.  A removed annotation that kept its handlers went on reacting
        to every hover/click on the canvas (drawing artists no longer in a figure, emitting moves)."""
        canvas = self.canvas
        for name in ('cidpress', 'cidrelease', 'cidmotion', 'ciddraw'):
            cid = getattr(self, name, None)
            if cid is not None and canvas is not None:
                canvas.mpl_disconnect(cid)
            setattr(self, name, None)
        if canvas is not None:
            _circles_on(canvas).discard(self)
        if InteractiveCircle.lock is self:
            InteractiveCircle.lock = None

    def remove(self):
        ''' remove all circle(s) and points(s) from axes, and stop listening to the mouse '''
        if self.canvas is not None:
            _hover_state(self.canvas).pop(id(self), None)
        self.disconnect()
        for circ in self.circ:
            circ.remove()
        self.point.remove()

    def _dragArtists(self):
        comp = [a for a in self._companionArtists() if a.get_visible() and a.axes is self.axis]
        return comp + list(self.circ) + ([self.point] if self.point.get_visible() else [])

    def _on_full_draw(self, event):
        """A full redraw while dragging (the image under the annotation changed: a new mask opacity, a
        new pattern): take the new background, or every motion would blit the one saved at the press
        and the old image would flicker back; and paint the animated artists back on top."""
        if not self.dragging or self.axis is None:
            return
        self.background = self.canvas.copy_from_bbox(self.axis.bbox)
        for art in self._dragArtists():
            self.axis.draw_artist(art)

    def connect(self):
        ''' connect to all the MouseEvents we need '''
        self.cidpress = self.canvas.mpl_connect('button_press_event', self.on_press)
        self.cidrelease = self.canvas.mpl_connect('button_release_event', self.on_release)
        self.cidmotion = self.canvas.mpl_connect('motion_notify_event', self.on_motion)
        self.ciddraw = self.canvas.mpl_connect('draw_event', self._on_full_draw)
        _circles_on(self.canvas).add(self)

    def _handleUnder(self, event) -> bool:
        """Whether this circle's resize handle is under *event* (without selecting it)."""
        if self.interactions not in ("all", "resize") or not self.shown or not self.point.get_visible():
            return False
        return bool(self.point.contains(event)[0])

    def _otherHandleUnder(self, event) -> bool:
        """Whether another circle's resize handle is under *event*: a press on this one's body then
        belongs to that handle (a grid's basis apertures overlap one another's handles)."""
        return any(c is not self and c.axis is self.axis and c._handleUnder(event)
                   for c in list(_circles_on(self.canvas)))

    def pointVisibility(self):
        # in case self.interactions is changed programmatically, monitor point visibility
        if (self.interactions in ["all", "resize"]) and (not self.point.get_visible()) and self.shown:
            self.point.set_visible(True)
        elif (self.interactions in ["none", "translate"]) and (self.point.get_visible()):
            self.point.set_visible(False)
            self.restoreBackground()

    def on_press(self, event):
        """
        user pressed mouse button
        event -> matplotlib.backend_bases.MouseEvent of type 'button_press_event'
        """

        # allow for context menu popups
        if event.button == MouseButton.RIGHT:
            self.rightClick.emit(event)
            return

        # monitor point visibility
        self.pointVisibility()

        # exit if no interactions allowed, hidden, press is not in the axes, or another circle is being interacted with
        if self.interactions == "none" or not self.shown:
            return
        if event.inaxes != self.axis:
            return
        if InteractiveCircle.lock is not None:
            return
        from .interactivePoint import InteractivePoint    # a point on top took the press
        if InteractivePoint.lock is not None:                               # (e.g. a custom mask's axis)
            return

        # update center and radii (get_xydata, not the cached _xy: that is only refreshed when the
        # line is drawn, so right after a programmatic move it still held the old circle and the
        # annotation "stayed" at its old place for hover/clicks until the next redraw)
        self.center = np.mean(self.circ[0].get_xydata()[:-1], axis=0)
        for ii in range(len(self.circ)):
            self.radius[ii] = np.mean(np.linalg.norm(self.circ[ii].get_xydata() - self.center, axis=1))

        # check that mouse press contains the outer circle
        containsPoint, contains = self.containsArtist(event)

        # if the click is not on or in the artist, exit now
        if not contains:
            # reset selected point to None
            self.selectedPoint = None
            return
        if not containsPoint and self._otherHandleUnder(event):     # another circle's handle wins
            self.selectedPoint = None
            return

        # check if the user has clicked on/near the point
        if (self.interactions in ["all", "resize"]) and (
                containsPoint):  # only change to the HAND pointer if resizing is allowed
            self.transform = 'resize'
            self.canvas.set_cursor(Cursors.HAND)

        elif self.interactions in ["all", "translate"]:  # only translation allowed
            self.transform = 'translate'
            self.canvas.set_cursor(Cursors.MOVE)

        else:  # no interactions allowed
            self.canvas.set_cursor(Cursors.POINTER)
            self.transform = None

        # save info to the self.press
        self.press = [circ.get_xydata().copy() for circ in self.circ], self.point.get_offsets(), (event.xdata, event.ydata)

        # block any other InteractiveCircle interactions
        InteractiveCircle.lock = self
        set_key_target(self.canvas, self)     # the arrow keys move it now

        # draw everything but the artists and store the pixel buffer
        for circ in self.circ:
            circ.set_animated(True)
        self.point.set_animated(self.point.get_visible())
        for art in self._companionArtists():
            art.set_animated(True)
        self.background = None
        self.canvas.draw()                  # → _on_full_draw: the background, artists on top
        if self.background is None:         # (no draw_event: a canvas that only paints)
            self.background = self.canvas.copy_from_bbox(self.axis.bbox)

        # now redraw the circle(s), point(s) and companions, and blit just that area
        self.restoreBackground()

    def on_motion(self, event):
        """
        user moving mouse, either dragging after a press, or just hovering
        event -> matplotlib.backend_bases.MouseEvent of type 'motion_notify_event'
        """

        # monitor point visibility
        self.pointVisibility()

        # exit if no interactions allowed (or hidden), press is not in the axes
        if self.interactions == "none" or not self.shown:
            return
        if event.inaxes != self.axis:
            return

        # are any artists under the mouse?
        containsPoint, contains = self.containsArtist(event)

        # check if the user has clicked on/near the point or the circle.  Every circle on the canvas
        # sees every move, so what each one finds is kept per canvas and the cursor follows them all:
        # a circle not under the mouse must not undo the hand another one shows (a grid's apertures)
        if (contains) and (self.interactions in ["all", "resize"]) and (containsPoint):
            cursor = Cursors.HAND
        elif (contains) and (self.interactions in ["all", "translate"]):
            cursor = Cursors.MOVE
        else:
            cursor = None
        hover = _hover_state(self.canvas)
        was_hovering = any(c is not None for c in hover.values())
        hover[id(self)] = cursor
        shown = [c for c in hover.values() if c is not None]
        if shown:
            self.canvas.set_cursor(Cursors.HAND if Cursors.HAND in shown else shown[0])
        elif was_hovering:                  # the last circle under the mouse was left
            self.canvas.set_cursor(Cursors.POINTER)

        # if no press event has happened, quit now
        if InteractiveCircle.lock is not self:
            return

        # get artist info from the initial mouse press event
        if self.press is None:
            return
        circData, ptData, (xpress, ypress) = self.press

        # get mouse movement vector from event and press location
        dx = event.xdata - xpress
        dy = event.ydata - ypress

        # if the user is attempting a translation and that is allowed, update circle(s) and point(s) locations
        if (self.transform == 'translate') and (self.interactions in ["all", "translate"]):

            # move circle(s) by (dx,dy)
            for ii in range(len(self.circ)):
                self.circ[ii].set_xdata(circData[ii][:, 0] + dx)
                self.circ[ii].set_ydata(circData[ii][:, 1] + dy)

            # move point(s) by (dx,dy)
            self.point.set_offsets(ptData + (dx, dy))

            # update center by (dx,dy)
            self.center = np.mean(self.circ[0].get_xydata()[:-1], axis=0)

        # if the user is attempting a resize and that is allowed, update point(s) locations and circle(s) radius
        elif (self.transform == 'resize') and (self.interactions in ["all", "resize"]) and (self.selectedPoint is not None):

            # only update location of the selected point
            ptDelta = np.zeros(shape=self.point.get_offsets().shape)
            ptDelta[self.selectedPoint, :] += (dx, dy)

            # update radius
            self.radius = np.linalg.norm(ptData + ptDelta - self.center, axis=1)

            # if more than 2 circles are included, the intermediate circle radii should be
            # automatically scaled between the inner/outermost circles
            self.radius = np.linspace(self.radius[0], self.radius[-1], self.radius.size)

            # move point on axes
            # self.point.set_offsets(ptData+ptDelta) #TODO
            # keep points in the same relative position on the circle, only scale radius
            vec = self._directions(ptData + ptDelta - self.center)
            self.point.set_offsets(vec * self.radius[:, None] + self.center)

            # update corresponding circle radius
            for ii in range(len(self.circ)):
                self.circ[ii].set_xdata(self.x * self.radius[ii] + self.center[0])
                self.circ[ii].set_ydata(self.y * self.radius[ii] + self.center[1])

        # restore pixels that were behind any moved artists
        self.restoreBackground()

        # emit pyqtSignal to main program so these updates can be reflected in the UI components and images
        self.updateCircle.emit()

    def on_release(self, event):
        """
        user released mouse button
        event -> matplotlib.backend_bases.MouseEvent of type 'button_release_event'
        """

        # exit if no interactions allowed or another circle is being interacted with
        if self.interactions == "none":
            return
        if InteractiveCircle.lock is not self:
            return

        # reset interaction parameters
        self.press = None
        self.selectedPoint = None
        self.transform = None
        InteractiveCircle.lock = None

        # update cursor
        _, contains = self.containsArtist(event)
        if not contains:
            self.canvas.set_cursor(Cursors.POINTER)

        # turn off the rect animation property and reset the background
        self.point.set_animated(False)
        for circ in self.circ:
            circ.set_animated(False)
        for art in self._companionArtists():
            art.set_animated(False)

        # redraw the full figure
        self.canvas.draw()

        # reorder circles and points if user drags inner beyond outer, or vice versa
        if not (np.diff(self.radius) > 0).all():
            sortIdx = np.argsort(self.radius)
            self.circ = [self.circ[idx] for idx in sortIdx]
            self.point.set_offsets(self.point.get_offsets()[sortIdx, :])
            self.radius = self.radius[sortIdx]
            if getattr(self, "_dirs", None) is not None and len(self._dirs) == len(sortIdx):
                self._dirs = self._dirs[sortIdx]

        # the drag is over: a final update (the Reduced calculation policy waits for this one)
        self.updateCircle.emit()

    def nudge(self, dx: float, dy: float) -> bool:
        """Move by (dx, dy) data units (the arrow keys), as a drag would; not a ring that can only be
        resized (the annular detector: its centre is the beam's)."""
        if self.interactions not in ('all', 'translate') or not self.shown:
            return False
        self.center = np.asarray(self.center, float) + (dx, dy)
        self.point.set_offsets(np.asarray(self.point.get_offsets(), float) + (dx, dy))
        for ii in range(len(self.circ)):
            self.circ[ii].set_xdata(np.asarray(self.circ[ii].get_xdata(), float) + dx)
            self.circ[ii].set_ydata(np.asarray(self.circ[ii].get_ydata(), float) + dy)
        self.canvas.draw_idle()
        self.updateCircle.emit()
        return True

    @property
    def dragging(self) -> bool:
        """True while the user is dragging this annotation."""
        return self.press is not None

    def redraw(self):
        """ in the case where center/radius are updated externally, redraw all point(s) and circle(s) """

        # keep points in the same relative position on the circle, only scale radius
        vec = self._directions(self.point.get_offsets()
                               - np.mean([circ.get_xydata()[:-1] for circ in self.circ], axis=1))
        self.point.set_offsets(vec * self.radius[:, None] + self.center)

        # update circle data with new radius information
        for ii in range(len(self.circ)):
            self.circ[ii].set_xdata(self.radius[ii] * self.x + self.center[0])
            self.circ[ii].set_ydata(self.radius[ii] * self.y + self.center[1])

        # reblit
        self.restoreBackground()

    def _directions(self, vec) -> np.ndarray:
        """Unit vectors along *vec* (one per point).  A point (practically) at the centre keeps its
        last direction (right, at first): its own is undefined, or only rounding noise."""
        vec = np.asarray(vec, dtype=float)
        dirs = getattr(self, "_dirs", None)
        if dirs is None or dirs.shape != vec.shape:
            dirs = np.tile([1.0, 0.0], (vec.shape[0], 1))
        norm = np.linalg.norm(vec, axis=1)
        ok = np.isfinite(norm) & (norm > 1e-6)
        dirs = dirs.copy()
        dirs[ok] = vec[ok] / norm[ok, None]
        self._dirs = dirs
        return dirs

    def restoreBackground(self):
        """ this function is used to restore background for blitting """
        # Outside a drag the saved background is stale (the image may have changed since it was
        # taken, e.g. brightness/contrast), so blitting it would paint the old image back: redraw.
        if not self.dragging:
            self.canvas.draw_idle()
            return

        # monitor point visibility
        self.pointVisibility()

        # restore the background region
        self.canvas.restore_region(self.background)

        # redraw just the annotation and the artists moving with it
        for art in self._companionArtists():
            if art.get_visible() and art.axes is self.axis:
                self.axis.draw_artist(art)
        for circ in self.circ:
            self.axis.draw_artist(circ)
        if self.point.get_visible():
            self.axis.draw_artist(self.point)

        # blit just the redrawn area
        self.canvas.blit(self.axis.bbox)

    def _companionArtists(self):
        try:
            return [a for a in (self.companions() if self.companions is not None else []) if a is not None]
        except (AttributeError, TypeError):
            return []

    def updateBackground(self):
        """Redraw the canvas (kept for compatibility; the background is taken when a drag starts)."""
        self.canvas.draw_idle()
