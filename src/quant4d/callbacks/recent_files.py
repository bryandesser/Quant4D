"""File > Open Recent, and the import settings remembered for each file.

Every successful import records the file and how it was imported (axis ordering, offset, header and
footer, data type, byte order, sizes, partial import, voltage and scan step; the ``dataset`` part of
:func:`callbacks.state.capture`).  The last :data:`MAX_RECENT` files are listed under
File > Open Recent; opening one, or picking the same file again in the Import window, fills the
Import window with the settings used last time, as long as the file has the same size and
modification time (otherwise it is another file of the same name and its own detection is kept).

The list is kept in Quant4D's settings file (``gui.theme.settings``), key ``recent/files``.
"""
from __future__ import annotations

import json
import os

import numpy as np
from PyQt5 import QtWidgets as qtw

from .signals import all_signals_blocked, signals_blocked

__all__ = ["MAX_RECENT", "recentFiles", "noteImported", "clearRecent", "rememberedImport",
           "applyImportSettings", "sameDataset", "importDifferences", "openRecent", "connectRecentMenu"]

MAX_RECENT = 10
_KEY = "recent/files"


def _settings():
    from ..gui.theme import settings
    return settings()


def recentFiles() -> list[dict]:
    """The remembered files, newest first: ``[{"path", "size_bytes", "mtime", "import"}, ...]``."""
    raw = _settings().value(_KEY, "[]")
    try:
        entries = json.loads(raw if isinstance(raw, str) else "[]")
    except (TypeError, ValueError):
        return []
    return [e for e in entries if isinstance(e, dict) and e.get("path")]


def _save(entries: list[dict]) -> None:
    s = _settings()
    s.setValue(_KEY, json.dumps(entries[:MAX_RECENT]))
    s.sync()


def noteImported(self) -> None:
    """Put the dataset just imported first in the list, with its import settings."""
    from .state import capture_dataset, _encode
    ds = capture_dataset(self)
    if not ds or not ds.get("path"):
        return
    entry = _encode(ds)                     # plain JSON (the "import" key as written in sessions)
    path = os.path.normcase(os.path.abspath(ds["path"]))
    entries = [e for e in recentFiles() if os.path.normcase(os.path.abspath(e["path"])) != path]
    _save([entry] + entries)
    _refreshMenu(self)


def clearRecent(self=None) -> None:
    _save([])
    if self is not None:
        _refreshMenu(self)


def rememberedImport(path: str) -> dict | None:
    """The import settings last used for *path*, if it is the same file (size and time unchanged)."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = os.path.normcase(os.path.abspath(path))
    for e in recentFiles():
        if os.path.normcase(os.path.abspath(e["path"])) != key:
            continue
        if e.get("size_bytes") != st.st_size:
            return None
        if e.get("mtime") is not None and abs(float(e["mtime"]) - st.st_mtime) > 1e-3:
            return None
        return e.get("import")
    return None


def _setData(combo, value) -> None:
    if value is None:
        return
    i = combo.findData(value)
    if i < 0:
        i = combo.findText(str(value))
    if i >= 0:
        combo.setCurrentIndex(i)


def sameDataset(recorded: dict, path: str) -> bool:
    """Whether *path* is the dataset *recorded* in a session, unchanged (possibly in another folder)."""
    try:
        st = os.stat(path)
    except OSError:
        return False
    name = str(recorded.get("path") or "").replace("\\", "/").rsplit("/", 1)[-1]
    if name.casefold() != os.path.basename(path).casefold() or recorded.get("size_bytes") != st.st_size:
        return False
    # (MATLAB records whole seconds)
    return recorded.get("mtime") is None or abs(float(recorded["mtime"]) - st.st_mtime) < 1.0


#: The file types whose own header says how they are stored
_SELF_DESCRIBING = ("dm", "hdf5", "mrc", "medipix", "empad")


def _findSubImage(self, name) -> int:
    """The index in the Import window's list of the image/dataset *name* of another file, or -1.  A DM
    file's images are listed as ``name 256x256x64x64``: with other sizes, the largest one of that name and
    of as many dimensions."""
    box = self.ImportWindow.ImpSubImg
    name = str(name or "")
    i = box.findText(name) if name else -1
    if i >= 0 or not name or self.T.fileKind != "dm":
        return i

    def parts(text):
        title, _, dims = text.rpartition(" ")
        return title, [int(n) for n in dims.split("x") if n.isdigit()]
    title, dims = parts(name)
    same = [(int(np.prod(d)), -k, k) for k in range(box.count()) for t, d in [parts(box.itemText(k))]
            if t == title and len(d) == len(dims)]
    return max(same)[-1] if same else -1


def _isOtherRaw(self, imp: dict) -> bool:
    """Whether a .raw file taken for EMPAD is a file of the layout *imp* instead.

    An EMPAD file has no header: it is known only by its size, which files of other detectors can
    have too (e.g. 128 x 128 x uint16 with an even number of frames).  It is one of those if *imp* is not
    an EMPAD layout itself and gives exactly the size of this file."""
    from .io.empad import EMPAD_PIXELS
    det, scan, dtype = imp.get("detector"), imp.get("scan"), imp.get("data_type")
    if not det or not scan or dtype not in self.ByteSize:
        return False
    if dtype == "f4" and tuple(int(n) for n in det) == (EMPAD_PIXELS, EMPAD_PIXELS):
        return False
    frame = int(det[0]) * int(det[1]) * int(self.ByteSize[dtype])
    frame += int(imp.get("frame_header") or 0) + int(imp.get("frame_footer") or 0)
    return int(imp.get("offset") or 0) + int(scan[0]) * int(scan[1]) * frame == int(self.T.FileSize)


def _readHeader(self, imp: dict) -> bool:
    """Set the Import window from the header of the file in it, read in the axis order and with the
    sub-image of *imp*; False for a file without a header.

    The voltage and scan step of *imp* fill in for those the header does not have.  Where the file
    gives only its number of frames, the scan size of *imp* is used if it has as many."""
    from .import_io import importFileType
    from .io.axis_order import DISK_AXES, canonical_dims, disk_shape
    from .scan_step import setImportStep
    iw = self.ImportWindow
    if self.T.fileKind not in _SELF_DESCRIBING or (self.T.fileKind == "empad" and _isOtherRaw(self, imp)):
        return False
    i = _findSubImage(self, imp.get("sub_image"))
    with all_signals_blocked(self):
        _setData(iw.ImpAxisOrder, imp.get("axis_order"))
        if i >= 0:
            iw.ImpSubImg.setCurrentIndex(i)
        if imp.get("kV"):
            iw.ImpAccVolt.setValue(float(imp["kV"]))
        setImportStep(self, float(imp.get("scan_step") or 1.0), imp.get("scan_units") or "pixels")
    importFileType(self, iw.ImpSubImg if i >= 0 else None, new_file=True)
    boxes = (iw.DNFrY, iw.DNFrX, iw.DNPxY, iw.DNPxX)            # as the usual axis order has them on disk
    disk = tuple(box.value() for box in boxes)
    if self.T.fileKind in ("mrc", "medipix") and disk[2] * disk[3] <= 1:
        return False                                            # not such a file after all: no header

    order = iw.ImpAxisOrder.currentData() or "kr"
    if self.T.fileKind == "hdf5" and not self.importScanGuessed:
        return True                                             # sizes already in this order
    if self.T.fileKind == "hdf5":
        order = "kr"                                            # a stack of frames has no other
    if self.importScanGuessed and order in DISK_AXES and imp.get("detector") and imp.get("scan"):
        want = disk_shape(order, tuple(imp["scan"]), tuple(imp["detector"]))
        if want[0] * want[1] == disk[0] * disk[1]:
            disk = want[:2] + disk[2:]
    for box, n in zip(boxes, canonical_dims(disk, order)):
        box.setValue(int(n))
    if order.startswith("rk") and imp.get("scan_units"):        # the header's dimensions 3 and 4 are not the scan
        setImportStep(self, float(imp.get("scan_step") or 1.0), imp["scan_units"])
    return True


def importDifferences(self, imp: dict) -> str:
    """How the file in the Import window differs from *imp* (voltage, scan step, sizes), or ''."""
    from .scan_step import importStep
    iw = self.ImportWindow
    step, units = importStep(self)
    found = []

    def compare(what, here, there):
        if there is not None and here != there:
            found.append(f"{what} {here} (session: {there})")

    if imp.get("sub_image") and iw.ImpSubImg.count() and self.T.fileKind in ("dm", "hdf5") \
            and iw.ImpSubImg.currentIndex() != _findSubImage(self, imp["sub_image"]):
        found.append(f"no image '{imp['sub_image']}' as in the session: '{iw.ImpSubImg.currentText()}' was used")
    if imp.get("kV"):
        compare("accelerating voltage", f"{iw.ImpAccVolt.value():g} kV", f"{float(imp['kV']):g} kV")
    if imp.get("scan_units"):
        compare("scan step", f"{step:.4g} {units}", f"{float(imp.get('scan_step') or 1):.4g} {imp['scan_units']}")
    for what, key, x, y in (("detector", "detector", iw.DNPxX, iw.DNPxY), ("scan", "scan", iw.DNFrX, iw.DNFrY)):
        if imp.get(key):
            compare(what, f"{x.value()} x {y.value()}", "{} x {}".format(*(int(n) for n in imp[key])))
    return "this file has " + ", ".join(found) if found else ""


def applyImportSettings(self, imp: dict, own: bool = True) -> bool:
    """Fill the Import window with remembered settings *imp* (the ``import`` part of a state).

    *own*: *imp* was recorded for this very file, and everything is restored.  Otherwise (a session
    used on another file) a file with a header keeps what the header says (offset, data type, byte
    order, frame header, sizes, voltage and scan step), and only the user's choices are taken: axis
    order, sub-image, partial import, memory type.  Returns whether the file's header was used."""
    from .import_io import importBoxInput
    from .scan_step import setImportStep
    iw = self.ImportWindow
    if not imp:
        return False
    if not own and _readHeader(self, imp):
        _setPart(self, imp)
        importBoxInput(self, None)
        return True
    _setData(iw.ImpAxisOrder, imp.get("axis_order"))
    if imp.get("sub_image"):
        i = iw.ImpSubImg.findText(str(imp["sub_image"]))
        if i >= 0:
            iw.ImpSubImg.setCurrentIndex(i)
    _setData(iw.ImpDataType, imp.get("data_type"))
    _setData(iw.ImpByteOrder, imp.get("byte_order"))
    for name, key in (("DataOffset", "offset"), ("FrHead", "frame_header"), ("FrFoot", "frame_footer")):
        if imp.get(key) is not None:
            getattr(iw, name).setValue(int(imp[key]))
    det, scan = imp.get("detector") or (None, None), imp.get("scan") or (None, None)
    for name, val in (("DNPxX", det[0]), ("DNPxY", det[1]), ("DNFrX", scan[0]), ("DNFrY", scan[1])):
        if val:
            getattr(iw, name).setValue(int(val))
    if imp.get("kV"):
        iw.ImpAccVolt.setValue(float(imp["kV"]))
    if imp.get("scan_units"):
        setImportStep(self, float(imp.get("scan_step") or 1.0), imp["scan_units"])
    _setPart(self, imp)
    importBoxInput(self, None)
    return False


def _setPart(self, imp: dict) -> None:
    """The memory type and the partial import of *imp*."""
    iw = self.ImportWindow
    if imp.get("memory"):
        i = iw.ImpMemType.findText(str(imp["memory"]))
        if i >= 0:
            iw.ImpMemType.setCurrentIndex(i)
    for box, part, names, step_key in ((iw.ImpPxPart, imp.get("detector_part"), ("IPxX1", "IPxY1", "INPxX", "INPxY"), "binning"),
                                       (iw.ImpFrPart, imp.get("scan_part"), ("IFrX1", "IFrY1", "INFrX", "INFrY"), "sampling")):
        box.setChecked(bool(part))
        if part:
            for name, val in zip(names, list(part["start"]) + list(part["size"])):
                getattr(iw, name).setValue(int(val))
            (iw.IPxD if step_key == "binning" else iw.IFrD).setValue(int(part.get(step_key) or 1))


def openRecent(self, path: str) -> bool:
    """Open *path* in the Import window with the settings it was imported with last time."""
    from .import_io import importSelectFile
    if not os.path.isfile(path):
        from .utils import notifDLG
        notifDLG(self, self, "warn", f"The file no longer exists:\n{path}", "File Not Found")
        _refreshMenu(self)
        return False
    iw = self.ImportWindow
    if not iw.isVisible():
        self.ShowImportWdw.trigger()
    importSelectFile(self, path=path)            # fills in the remembered settings (see afterFileSelected)
    iw.raise_()
    iw.activateWindow()
    return True


def afterFileSelected(self) -> None:
    """Called once a file is chosen in the Import window: its remembered settings, if any."""
    path = self.ImportWindow.ImpFilePath.text()
    imp = rememberedImport(path)
    if imp:
        applyImportSettings(self, imp)
        self.ImportWindow.ImpNotes.append("Settings from the last import of this file were filled in.")


def _refreshMenu(self) -> None:
    menu = getattr(self, "menuOpenRecent", None)
    if menu is None:
        return
    menu.clear()
    entries = recentFiles()
    for e in entries:
        path = e["path"]
        action = menu.addAction(os.path.basename(path) or path)
        action.setToolTip(path)
        action.setStatusTip(path)
        action.setEnabled(os.path.isfile(path))
        action.triggered.connect(lambda _=False, p=path: openRecent(self, p))
    if not entries:
        none = menu.addAction("No Recent Files")
        none.setEnabled(False)
    menu.addSeparator()
    clear = menu.addAction("Clear Recent")
    clear.setEnabled(bool(entries))
    clear.triggered.connect(lambda *_: clearRecent(self))


def connectRecentMenu(self) -> None:
    """Add File > Open Recent under Import Data; called once from ``slotsSignals``."""
    menu = qtw.QMenu("Open Recent", self.menuFile)
    menu.setObjectName("menuOpenRecent")
    menu.setToolTipsVisible(True)
    self.menuOpenRecent = menu
    actions = self.menuFile.actions()
    after = actions.index(self.ShowImportWdw) + 1 if self.ShowImportWdw in actions else 0
    before = actions[after] if after < len(actions) else None
    if before is not None:
        self.menuFile.insertMenu(before, menu)
    else:
        self.menuFile.addMenu(menu)
    menu.aboutToShow.connect(lambda: _refreshMenu(self))
    with signals_blocked(menu):
        _refreshMenu(self)
