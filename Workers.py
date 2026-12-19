from PyQt5.QtCore import QObject, QThread, pyqtSignal
from Processing import load_pointers, write_pointers, reset_files, export_files
from SongImport import resolve_source, ImportCancelled
import time

class ResetWorker(QObject):
    progress_changed = pyqtSignal(int, str)
    finished = pyqtSignal()
    error = pyqtSignal(Exception)

    def __init__(self, settings):
        super().__init__()
        self.settings = settings

    def run(self):
        def update_progress(val, string):
            self.progress_changed.emit(val, string)
        
        try:
            reset_files(self.settings, update_progress)
        except Exception as e:
            self.error.emit(e)
        time.sleep(.5)
        self.finished.emit()

class WriteWorker(QObject):
    progress_changed = pyqtSignal(int, str)
    finished = pyqtSignal()
    error = pyqtSignal(Exception)

    def __init__(self, settings, soundtrack, pointers):
        super().__init__()
        self.settings = settings
        self.soundtrack = soundtrack
        self.pointers = pointers

    def run(self):
        def update_progress(val, string):
            self.progress_changed.emit(val, string)

        try:
            write_pointers(self.settings, self.soundtrack, self.pointers, update_progress)
        except Exception as e:
            self.error.emit(e)
        time.sleep(.5)
        self.finished.emit()

class LoadWorker(QObject):
    progress_changed = pyqtSignal(int, str)
    finished = pyqtSignal()
    error = pyqtSignal(Exception)

    def __init__(self, settings, filename):
        super().__init__()
        self.settings = settings
        self.filename = filename

    def run(self):
        def update_progress(val, string):
            self.progress_changed.emit(val, string)

        try:
            load_pointers(self.settings, self.filename, update_progress)
        except Exception as e:
            self.error.emit(e)
        time.sleep(.5)
        self.finished.emit()

class ExportWorker(QObject):
    progress_changed = pyqtSignal(int, str)
    finished = pyqtSignal()
    error = pyqtSignal(Exception)

    def __init__(self, settings, filename, export_path):
        super().__init__()
        self.settings = settings
        self.filename = filename
        self.export_path = export_path
    
    def run(self):
        def update_progress(val, string):
            self.progress_changed.emit(val, string)

        try:
            # export logic
            export_files(self.settings, self.filename, self.export_path, update_progress)
        except Exception as e:
            self.error.emit(e)
        time.sleep(.5)
        self.finished.emit()


class ImportWorker(QObject):
    progress_changed = pyqtSignal(int, str)
    completed = pyqtSignal(object)
    failed = pyqtSignal(Exception)
    cancelled = pyqtSignal()
    finished = pyqtSignal()

    def __init__(self, source):
        super().__init__()
        self.source = source

    def run(self):
        def update_progress(val, string):
            self.progress_changed.emit(val, string)

        def is_cancelled():
            thread = QThread.currentThread()
            return thread is not None and thread.isInterruptionRequested()

        result = None
        try:
            result = resolve_source(self.source, progress_callback=update_progress, is_cancelled=is_cancelled)
        except ImportCancelled:
            self.cancelled.emit()
        except Exception as e:
            self.failed.emit(e)
        else:
            if is_cancelled():
                self.cancelled.emit()
            else:
                self.completed.emit(result)
        time.sleep(.2)
        self.finished.emit()