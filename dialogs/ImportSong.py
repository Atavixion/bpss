import os

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from Helpers import resource_path
from SongImport import METADATA_FIELDS, missing_metadata_fields, normalize_metadata
from Clipboard import install_clipboard_paste_filter


class ImportSongDialog(QDialog):
    def __init__(self, target_label="", start_dir="", parent=None):
        super().__init__(parent)
        install_clipboard_paste_filter()
        self.start_dir = start_dir or ""
        self.setWindowTitle("Replace Song")
        self.setWindowIcon(QIcon(resource_path("media/bpss.png")))
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.setMinimumWidth(520)

        layout = QVBoxLayout()

        target_text = f" for {target_label}" if target_label else ""
        prompt = QLabel(f"Choose a local audio file or paste a YouTube / YouTube Music link{target_text}:")
        prompt.setWordWrap(True)
        layout.addWidget(prompt)

        input_layout = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("File path or https://music.youtube.com/...")
        self.input.textChanged.connect(self._update_accept_button)
        self.input.returnPressed.connect(self.accept_input)
        input_layout.addWidget(self.input, 1)

        browse_button = QPushButton("Browse...")
        browse_button.clicked.connect(self.browse)
        input_layout.addWidget(browse_button)
        layout.addLayout(input_layout)

        hint = QLabel("Supported local files: .wav, .mp3 (MPGA), and .aiff.")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Continue")
        self.buttons.accepted.connect(self.accept_input)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.setLayout(layout)
        self._update_accept_button()

    def showEvent(self, event):
        super().showEvent(event)
        self.input.setFocus()
        self.input.selectAll()

    def _update_accept_button(self):
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(bool(self.input.text().strip()))

    def browse(self):
        start_path = self.input.text().strip()
        if start_path and not os.path.isdir(start_path):
            start_path = os.path.dirname(start_path)
        if not start_path or not os.path.isdir(start_path):
            start_path = self.start_dir
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Audio File",
            start_path,
            "Audio Files (*.wav *.mp3 *.aiff)",
        )
        if file_path:
            self.input.setText(file_path)

    def accept_input(self):
        if not self.input.text().strip():
            QMessageBox.warning(self, "Missing Input", "Enter a file path or a YouTube/YouTube Music link.")
            return
        self.accept()

    def value(self):
        return self.input.text().strip()


class SongMetadataDialog(QDialog):
    LABELS = {
        "title": "Title",
        "album": "Album",
        "artist": "Artist",
    }

    def __init__(self, metadata, source_path="", parent=None):
        super().__init__(parent)
        install_clipboard_paste_filter()
        self.setWindowTitle("Review Song Metadata")
        self.setWindowIcon(QIcon(resource_path("media/bpss.png")))
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.setMinimumWidth(460)

        layout = QVBoxLayout()
        intro = QLabel("Review the extracted metadata before replacing the selected song. Missing fields are required.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        if source_path:
            source_label = QLabel(f"Source: {source_path}")
            source_label.setWordWrap(True)
            source_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            layout.addWidget(source_label)

        normalized = normalize_metadata(metadata)
        self.inputs = {}
        self.labels = {}
        for field in METADATA_FIELDS:
            label = QLabel()
            line_edit = QLineEdit(normalized.get(field, ""))
            line_edit.setPlaceholderText(f"Enter {self.LABELS[field].lower()}")
            line_edit.textChanged.connect(self._update_state)
            layout.addWidget(label)
            layout.addWidget(line_edit)
            self.labels[field] = label
            self.inputs[field] = line_edit

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Replace Song")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.setLayout(layout)
        self._update_state()

    def showEvent(self, event):
        super().showEvent(event)
        for field in METADATA_FIELDS:
            if not self.inputs[field].text().strip():
                self.inputs[field].setFocus()
                self.inputs[field].selectAll()
                return
        self.inputs[METADATA_FIELDS[0]].setFocus()

    def metadata(self):
        return normalize_metadata({field: self.inputs[field].text() for field in METADATA_FIELDS})

    def _update_state(self):
        data = self.metadata()
        missing = missing_metadata_fields(data)
        for field in METADATA_FIELDS:
            is_missing = field in missing
            label = self.labels[field]
            line_edit = self.inputs[field]
            label.setText(f"{self.LABELS[field]}{' (missing)' if is_missing else ''}:")
            if is_missing:
                label.setStyleSheet("color: #b00020; font-weight: bold;")
                line_edit.setStyleSheet("border: 1px solid #b00020; background-color: #fff4f4;")
            else:
                label.setStyleSheet("")
                line_edit.setStyleSheet("")

        if missing:
            names = ", ".join(self.LABELS[field] for field in missing)
            self.status_label.setText(f"Please fill in: {names}.")
            self.status_label.setStyleSheet("color: #b00020;")
        else:
            self.status_label.setText("All required metadata is filled in.")
            self.status_label.setStyleSheet("")
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(not missing)

    def accept(self):
        normalized = self.metadata()
        if missing_metadata_fields(normalized):
            self._update_state()
            return
        for field in METADATA_FIELDS:
            if self.inputs[field].text() != normalized[field]:
                self.inputs[field].setText(normalized[field])
        super().accept()
