"""Images computed from the whole dataset, kept until the dataset changes (see compute.cache).

The total-intensity image and the patterns of the whole scan depend only on the
data, yet were recomputed (one pass over every byte) each time Alignment mode
updated or the real-space ROI went back to the whole image.
"""
from __future__ import annotations

import numpy as np

from . import compute
from .layout import dfrn_shape, real_shape

__all__ = ["totalIntensity", "fullPacbed", "fullPattern"]


def totalIntensity(self) -> np.ndarray:
    """Sum of each frame's pixels, as a real-space image ``(NFrY, NFrX)`` (a copy, safe to modify)."""
    img = compute.cached("total_intensity", self.Data, None,
                         lambda: compute.pixel_sum(self.Data, self.D.GPU))
    return np.array(img, copy=True).reshape(real_shape(self.D))


def fullPacbed(self) -> np.ndarray:
    """Sum of all frames ignoring NaN/Inf, as a float64 ``(NPxY, NPxX)`` pattern (for beam finding)."""
    img = compute.cached("full_pacbed", self.Data, None,
                         lambda: compute.frame_sum(self.Data, self.D.GPU))
    return np.asarray(img, dtype=np.float64).reshape(dfrn_shape(self.D))


def fullPattern(self, mode: str) -> np.ndarray:
    """The pattern of every frame combined by *mode* (compute.COMBINE_MODES), flat ``(n_pixels,)``, a copy."""
    n = self.Data.shape[0]
    img = compute.cached("full_pattern", self.Data, mode,
                         lambda: compute.combine_frames(self.Data, np.ones(n), mode, self.D.GPU))
    return np.array(img, copy=True)
