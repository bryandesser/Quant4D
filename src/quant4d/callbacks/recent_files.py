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

from PyQt5 import QtWidgets as qtw

from .signals import signals_blocked

__all__ = ["MAX_RECENT", "recentFiles", "noteImported", "clearRecent", "rememberedImport",
           "applyImportSettings", "openRecent", "connectRecentMenu"]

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


def applyImportSettings(self, imp: dict) -> None:
    """Fill the Import window with remembered settings *imp* (the ``import`` part of a state)."""
    from .import_io import importBoxInput
    from .scan_step import setImportStep
    iw = self.ImportWindow
    if not imp:
        return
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
    if imp.get("memory"):
        i = iw.ImpMemType.findText(str(imp["memory"]))
        if i >= 0:
            iw.ImpMemType.setCurrentIndex(i)
    if imp.get("kV"):
        iw.ImpAccVolt.setValue(float(imp["kV"]))
    if imp.get("scan_units"):
        setImportStep(self, float(imp.get("scan_step") or 1.0), imp["scan_units"])
    for box, part, names, step_key in ((iw.ImpPxPart, imp.get("detector_part"), ("IPxX1", "IPxY1", "INPxX", "INPxY"), "binning"),
                                       (iw.ImpFrPart, imp.get("scan_part"), ("IFrX1", "IFrY1", "INFrX", "INFrY"), "sampling")):
        box.setChecked(bool(part))
        if part:
            for name, val in zip(names, list(part["start"]) + list(part["size"])):
                getattr(iw, name).setValue(int(val))
            (iw.IPxD if step_key == "binning" else iw.IFrD).setValue(int(part.get(step_key) or 1))
    importBoxInput(self, None)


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
