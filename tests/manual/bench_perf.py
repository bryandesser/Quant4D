"""Time and memory benchmark of Quant4D's data-heavy operations (Phase 0 of the performance plan).

Run from the repo root after ``pip install -e .``:

    python tests/manual/bench_perf.py                          # 96x96 scan of 128x128 float32 patterns, CPU
    python tests/manual/bench_perf.py --scan 256 --dtype uint16  # Medipix-like integer data
    python tests/manual/bench_perf.py --device cuda:0          # also the GPU path
    python tests/manual/bench_perf.py --dtype uint16 --device cuda:0 --resident float32   # integers as float32 on the GPU
    python tests/manual/bench_perf.py --json before.json       # save the results ...
    python tests/manual/bench_perf.py --compare before.json    # ... and compare a later run with them

Every operation is timed (best of ``--repeats``) and its peak *extra* memory is measured with
``tracemalloc``: the largest amount NumPy allocated on top of what existed before the call, i.e.
the temporary copies a user with little RAM pays for.  GPU memory is not included.

The operations are those the app runs on the whole dataset: import (reading a raw file into
memory), the annular ring cube, centre of mass, segmented DPC, a virtual aperture, real-space ROI
patterns, the full PACBED, the total-intensity image, zeroing NaNs and the automatic scan-rotation
fit; ``com_scan_step`` is one step of a scan-direction drag and ``com_lazy`` the centre of mass of
a lazily loaded (memory-mapped) file.  Names are kept stable between versions so that ``--compare`` lines them up.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import tempfile
import time
import tracemalloc
from typing import Callable

import numpy as np

from quant4d.callbacks import compute
from quant4d.callbacks.io.export import Region
from quant4d.callbacks.io.raw import open_frames, read_frames


# ---------------------------------------------------------------------------
# Measuring
# ---------------------------------------------------------------------------
def _sync(device) -> None:
    if device is None:
        return
    try:
        import torch
        if torch.cuda.is_available() and str(device).startswith("cuda"):
            torch.cuda.synchronize()
    except ImportError:
        pass


def measure(fn: Callable[[], object], repeats: int, device=None) -> tuple[float, float]:
    """Best time over *repeats* calls (s) and peak extra NumPy memory of one call (MiB)."""
    best = float("inf")
    for _ in range(repeats):
        _sync(device)
        start = time.perf_counter()
        out = fn()
        _sync(device)
        best = min(best, time.perf_counter() - start)
        del out
    tracemalloc.start()
    base = tracemalloc.get_traced_memory()[0]
    out = fn()
    peak = tracemalloc.get_traced_memory()[1] - base
    tracemalloc.stop()
    del out
    return best, peak / 1024 ** 2


# ---------------------------------------------------------------------------
# The operations, as the app runs them
# ---------------------------------------------------------------------------
def operations(data: np.ndarray, scan: int, det: int, device, raw_path: str, raw_dtype):
    """``{name: callable}`` of everything to measure on *data* (``(scan*scan, det*det)``)."""
    shape = (det, det)
    center = ((det - 1) / 2, (det - 1) / 2)
    k = compute.radial_index(shape, center, 1.0)
    ann = compute.annular_mask(k, 0, det // 4)
    seg_w = compute.segment_weights(ann, center, 0, det // 4, 4, 1, 0.0)
    aperture = compute.circle_mask(shape, (center[0] + det / 6, center[1]), det / 16) \
        if hasattr(compute, "circle_mask") else ann

    n = data.shape[0]
    point = np.zeros(n)
    point[n // 2] = 1
    rect = np.zeros((scan, scan))
    rect[: scan // 3, : scan // 3] = 1                      # ~11% of the frames, under the 25% shortcut
    rect = rect.ravel()
    full = np.ones(n)

    # deflection field for the scan-rotation fit: a rotated gradient field plus noise
    yy, xx = np.mgrid[0:scan, 0:scan].astype(float)
    phi = np.sin(xx / 7) * np.cos(yy / 5)
    gy, gx = np.gradient(phi)
    fx, fy = compute.rotate_field(gx, gy, 23.0)

    def nan_zero():
        work = data.copy() if data.dtype.kind == "f" else data.astype(np.float32)
        work[::97, ::31] = np.nan
        start = time.perf_counter()
        zero_nonfinite(work)
        return time.perf_counter() - start

    ops = {
        "import_raw": lambda: read_frames(open_frames(raw_path, 0, n, det * det, raw_dtype), (scan, scan), (det, det)),
        "ring_cube": lambda: compute.ring_integrals(data, k, device),
        "com": lambda: compute.center_of_mass(data, ann, center, device),
        "dpc": lambda: compute.segmented_dpc(data, seg_w, device),
        "virtual_aperture": lambda: compute.masked_sum(data, aperture, device),
        "roi_point": lambda: compute.roi_pattern(data, point, device),
        "roi_rect_mean": lambda: compute.combine_frames(data, rect, "mean", device),
        "roi_rect_max": lambda: compute.combine_frames(data, rect, "max", device),
        "roi_rect_std": lambda: compute.combine_frames(data, rect, "std", device),
        "roi_full_mean": lambda: compute.combine_frames(data, full, "mean", device),
        "com_scan_step": lambda: com_scan_step(data, ann, center, device),
        "com_radius_step": lambda: com_radius_step(data, k, center, device),
        "com_lazy": lambda: compute.center_of_mass(open_frames(raw_path, 0, n, det * det, raw_dtype), ann, center),
        "pacbed_alignment": lambda: pacbed(data, device),
        "total_intensity": lambda: total_intensity(data, device),
        "scan_rotation_fit": lambda: compute.scan_rotation_by_curl(fx, fy),
        "nan_zero": nan_zero,
    }
    return ops


# The app-level expressions that later phases replace.  Each falls back to what the app did
# before the change, so a run on an older checkout measures the old behaviour.
def pacbed(data, device):
    """Full PACBED for beam finding (alignment._beamCandidates)."""
    fn = getattr(compute, "frame_sum", None)
    if fn is not None:
        return fn(data, device)
    return np.nansum(data, axis=0)


def com_scan_step(data, mask, center, device):
    """One step of a scan-direction drag in CoM mode: the field, turned into the scan frame."""
    def field():
        return compute.center_of_mass(data, mask, center, device)
    fn = getattr(compute, "cached", None)
    fx, fy = fn("bench_field", data, None, field) if fn is not None else field()
    return compute.rotate_field(fx, fy, 12.0)


def com_radius_step(data, k, center, device):
    """One step of a CoM radius drag: from the per-ring moments once they are kept (after the first
    CoM image), else a pass over the dataset."""
    ri, ro = 0, int(k.max()) // 2
    if not hasattr(compute, "com_from_rings"):
        return compute.center_of_mass(data, compute.annular_mask(k, ri, ro), center, device)
    rings = compute.cached("bench_rings", data, None, lambda: compute.ring_integrals(data, k, device))
    mx, my = compute.cached("bench_moments", data, None, lambda: compute.ring_moments(data, k, center, device))
    return compute.com_from_rings(rings, mx, my, ri, ro)


def total_intensity(data, device):
    """Total-intensity image (Alignment mode's real-space image)."""
    fn = getattr(compute, "pixel_sum", None)
    if fn is not None:
        return fn(data, device)
    return data.sum(axis=1)


def zero_nonfinite(data):
    """Set NaN/Inf to 0 in place (Settings > Data Info > Set NaNs to 0)."""
    fn = getattr(compute, "zero_nonfinite", None)
    if fn is not None:
        return fn(data)
    data[np.ma.masked_invalid(data).mask] = 0
    return None


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scan", type=int, default=96, help="scan size in frames per side (default 96)")
    ap.add_argument("--det", type=int, default=128, help="detector size in pixels per side (default 128)")
    ap.add_argument("--dtype", default="float32", help="dataset dtype in the file, e.g. uint16 (default float32)")
    ap.add_argument("--device", default=None, help='torch device, e.g. "cuda:0" (default: CPU only)')
    ap.add_argument("--repeats", type=int, default=3, help="timed calls per operation (default 3)")
    ap.add_argument("--resident", choices=("auto", "native", "float32"), default="auto",
                    help="how 8/16-bit integer data are held on the GPU (default auto: float32 when it fits)")
    ap.add_argument("--only", nargs="*", help="run only these operations")
    ap.add_argument("--json", help="write the results to this JSON file")
    ap.add_argument("--compare", help="JSON file of an earlier run to compare with")
    args = ap.parse_args()

    n_frames, n_pixels = args.scan ** 2, args.det ** 2
    rng = np.random.default_rng(0)
    file_dtype = np.dtype(args.dtype)
    on_disk = rng.random((n_frames, n_pixels), dtype=np.float32)
    if file_dtype.kind != "f":
        on_disk = (on_disk * 4000).astype(file_dtype)
    else:
        on_disk = on_disk.astype(file_dtype, copy=False)

    from quant4d.callbacks.compute import backend
    backend.RESIDENT_NATIVE_INTEGERS = {"auto": "auto", "native": True, "float32": False}[args.resident]
    dev = compute.resolve_device(args.device) if args.device else None
    if args.device and dev is None:
        print(f'device "{args.device}" is not available (torch missing or no CUDA): CPU only')

    with tempfile.TemporaryDirectory() as tmp:
        raw_path = os.path.join(tmp, "bench.raw")
        on_disk.tofile(raw_path)
        # the dataset as the app holds it after import
        data = read_frames(open_frames(raw_path, 0, n_frames, n_pixels, file_dtype), (args.scan, args.scan),
                           (args.det, args.det))
        del on_disk
        print(f"dataset: {args.scan}x{args.scan} scan of {args.det}x{args.det} patterns; file {file_dtype}, "
              f"in memory {data.dtype}, {data.nbytes / 1024 ** 3:.2f} GiB; device: {dev or 'CPU'}")

        results = {}
        for name, fn in operations(data, args.scan, args.det, dev, raw_path, file_dtype).items():
            if args.only and name not in args.only:
                continue
            if name == "nan_zero":                       # times only the zeroing, not the copy made for it
                times = [fn() for _ in range(args.repeats)]
                t = min(times)
                work = data.copy() if data.dtype.kind == "f" else data.astype(np.float32)
                work[::97, ::31] = np.nan
                tracemalloc.start()
                base = tracemalloc.get_traced_memory()[0]
                zero_nonfinite(work)
                mem = (tracemalloc.get_traced_memory()[1] - base) / 1024 ** 2
                tracemalloc.stop()
                del work
            else:
                if dev is not None:
                    fn()                                 # upload the dataset first (not timed)
                t, mem = measure(fn, args.repeats, dev)
            results[name] = {"seconds": t, "extra_MiB": mem}

        compute.release_device_data()

    meta = {"scan": args.scan, "det": args.det, "dtype": str(file_dtype), "device": str(dev or "cpu"),
            "resident": args.resident,
            "dataset_MiB": data.nbytes / 1024 ** 2, "python": platform.python_version(),
            "numpy": np.__version__, "machine": platform.node()}
    old = None
    if args.compare:
        with open(args.compare) as fh:
            old = json.load(fh)["results"]

    print(f"\n{'operation':<20}{'time (s)':>10}{'extra MiB':>11}" + ("   vs before (time, MiB)" if old else ""))
    for name, r in results.items():
        line = f"{name:<20}{r['seconds']:>10.3f}{r['extra_MiB']:>11.1f}"
        if old and name in old:
            o = old[name]
            ratio = o["seconds"] / r["seconds"] if r["seconds"] > 0 else float("inf")
            line += f"   {o['seconds']:.3f} -> {r['seconds']:.3f} ({ratio:.1f}x), " \
                    f"{o['extra_MiB']:.0f} -> {r['extra_MiB']:.0f}"
        print(line)

    if args.json:
        with open(args.json, "w") as fh:
            json.dump({"meta": meta, "results": results}, fh, indent=2)
        print(f"\nsaved {args.json}")


if __name__ == "__main__":
    main()
