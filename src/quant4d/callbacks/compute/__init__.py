"""Pure computation for Quant4D.

Nothing in this package touches Qt, matplotlib or the application object:
every function takes NumPy arrays (and plain numbers) and returns NumPy
arrays, so each can be tested without constructing the GUI.

Conventions (see :mod:`callbacks.layout`)
-----------------------------------------
* ``data`` is the flat ``(frame, pixel)`` dataset, ``frame = ry*NFrX + rx`` and
  ``pixel = py*NPxX + px``.
* Diffraction-space images and masks are ``(NPxY, NPxX)``; their ``ravel()``
  lines up with the pixel axis of ``data``.
* Points such as the beam centre are ``(x, y)`` in 0-based pixel coordinates.
* ``device`` is a CUDA device (``"cuda:0"``, an index, or ``None`` for CPU).
  Results always come back as NumPy arrays.  On a GPU the dataset is uploaded
  once and kept there (see :mod:`callbacks.compute.backend`); call
  :func:`release_device_data` after changing it in place or unloading it.
"""
from .backend import (
    bin_groups, data_generation, device_data_info, frame_sum, pixel_sum, project, project_frames, project_groups,
    release_device_data, resolve_device, sum_frame_groups, transpose_patterns, zero_nonfinite,
)
from .cache import cached, clear_cache
from .annular import (
    annular_mask, com_from_rings, masked_sum, radial_index, ring_integrals, ring_matrix, ring_moments,
    ring_moments_bytes,
)
from .beam import (
    BEAM_MODELS, BeamFit, BeamPath, beam_surface, fit_beam, follow_annulus, follow_center_of_mass, follow_dpc,
    follow_masked_sum, follow_project, follow_ring_count, follow_ring_integrals, follow_ring_moments, shift_mask, smooth_edges,
)
from .com import (
    BACKGROUNDS, HALF_TURN_SKEWNESS, center_of_mass, curl, divergence, fourier_bandpass, fourier_divergence, fourier_radius,
    integrate_field, magnitude_phase, resolve_half_turn, rotate_field, scan_rotation_by_curl, subtract_background,
    weighted_mean_position,
)
from .disk_fit import DiskFit, fit_disk
from .lattice_fit import LatticeFit, fit_lattice
from .dpc import sector_centroid_radius, segment_weights, segmented_dpc
from .fft import fft_axes, fft_display, roi_crop, roi_fft
from .masks import (
    circle_mask, circles_mask, ellipse_mask, polygon_mask, rectangle_mask,
)
from .profile import (
    enforce_min_length, line_profile, profile_table, profile_text, sample_count, save_profile, snap_angle,
)
from .roi import COMBINE_MODES, combine_frames, roi_pattern
from .measure import STAT_NAMES, measure_line, rect_mask, region_stats, stats_text

__all__ = [
    "data_generation", "device_data_info", "frame_sum", "pixel_sum", "project", "project_frames",
    "release_device_data", "resolve_device", "transpose_patterns", "zero_nonfinite", "cached", "clear_cache",
    "project_groups", "bin_groups", "sum_frame_groups",
    "BEAM_MODELS", "BeamFit", "BeamPath", "beam_surface", "fit_beam", "follow_annulus", "follow_center_of_mass",
    "follow_dpc", "follow_masked_sum", "follow_project", "follow_ring_count", "follow_ring_integrals",
    "follow_ring_moments", "shift_mask", "smooth_edges",
    "annular_mask", "masked_sum", "radial_index", "ring_integrals", "ring_matrix",
    "ring_moments", "ring_moments_bytes", "com_from_rings",
    "center_of_mass", "curl", "divergence", "fourier_divergence", "integrate_field", "magnitude_phase", "rotate_field",
    "scan_rotation_by_curl", "resolve_half_turn", "subtract_background", "BACKGROUNDS", "HALF_TURN_SKEWNESS", "fourier_bandpass", "fourier_radius",
    "weighted_mean_position",
    "DiskFit", "fit_disk", "LatticeFit", "fit_lattice",
    "sector_centroid_radius", "segment_weights", "segmented_dpc",
    "circle_mask", "circles_mask", "ellipse_mask", "polygon_mask", "rectangle_mask",
    "roi_pattern", "combine_frames", "COMBINE_MODES",
    "enforce_min_length", "line_profile", "profile_table", "profile_text", "sample_count", "save_profile",
    "snap_angle", "fft_axes", "fft_display", "roi_crop", "roi_fft",
    "measure_line", "rect_mask", "region_stats", "stats_text", "STAT_NAMES",
]
