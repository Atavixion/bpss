from PyQt5.QtCore import QEvent, QObject
from PyQt5.QtGui import QClipboard, QKeySequence
from PyQt5.QtWidgets import QApplication, QLineEdit


def _single_line_text(text):
    if not text:
        return ""
    return " ".join(text.splitlines())


def clipboard_text():
    app = QApplication.instance()
    if app is None:
        return ""
    clipboard = app.clipboard()
    if clipboard is None:
        return ""
    for mode in (QClipboard.Clipboard, QClipboard.Selection):
        try:
            text = clipboard.text(mode)
        except Exception:
            text = ""
        if text:
            return _single_line_text(text)
    return ""


def paste_into_line_edit(line_edit):
    if not line_edit.isEnabled() or line_edit.isReadOnly():
        return False
    text = clipboard_text()
    if not text:
        return False
    line_edit.insert(text)
    return True


class ClipboardPasteFilter(QObject):
    def eventFilter(self, obj, event):
        if (
            event.type() == QEvent.KeyPress
            and isinstance(obj, QLineEdit)
            and event.matches(QKeySequence.Paste)
        ):
            if paste_into_line_edit(obj):
                return True
        return super().eventFilter(obj, event)


def ensure_clipboard_ready():
    app = QApplication.instance()
    if app is not None:
        app.clipboard()
    return app


def install_clipboard_paste_filter():
    app = ensure_clipboard_ready()
    if app is None:
        return None
    existing = getattr(app, "_bpss_clipboard_paste_filter", None)
    if existing is None:
        existing = ClipboardPasteFilter(app)
        app.installEventFilter(existing)
        app._bpss_clipboard_paste_filter = existing
    return existing
