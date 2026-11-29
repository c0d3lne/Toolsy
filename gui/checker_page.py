from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QTableWidget, QTableWidgetItem, QHeaderView, QFrame,
    QProgressBar,
)
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QColor
import threading

from toolsy_core.validator import validate_gamertags, ValidationStatus
from toolsy_core.profile_lookup import lookup_profile, ProfileLookupError
from toolsy_core.profile_lookup import seconds_until_next_lookup, mark_lookup_request
from toolsy_core.secret_store import get_api_key


class _LookupSignals(QObject):
    progress = Signal(int, int, int)
    waiting = Signal(int, int)
    result = Signal(int, int, str, str)
    finished = Signal(int)


class _ProfileLookupWorker(QRunnable):
    def __init__(self, targets, api_key, stop_event, generation):
        super().__init__()
        self.targets = targets
        self.api_key = api_key
        self.stop_event = stop_event
        self.generation = generation
        self.signals = _LookupSignals()

    def run(self):
        for index, (row, gamertag) in enumerate(self.targets, 1):
            if self.stop_event.is_set():
                break
            remaining = seconds_until_next_lookup()
            while remaining > 0:
                self.signals.waiting.emit(self.generation, int(remaining + 0.99))
                if self.stop_event.wait(min(remaining, 1.0)):
                    break
                remaining = seconds_until_next_lookup()
            if self.stop_event.is_set():
                break
            try:
                mark_lookup_request()
                result = lookup_profile(gamertag, self.api_key)
                self.signals.result.emit(
                    self.generation, row, result.status.value, result.note
                )
            except (ProfileLookupError, OSError) as error:
                self.signals.result.emit(self.generation, row, "ERROR", str(error))
                break
            self.signals.progress.emit(self.generation, index, len(self.targets))
        self.signals.finished.emit(self.generation)


class NameCheckerPage(QWidget):
    def __init__(self):
        super().__init__()
        self.gamertags = []
        self.results = []
        self.results_updated_callback = None
        self.lookup_worker = None
        self.lookup_stop_event = None
        self._lookup_generation = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 25, 30, 30)
        layout.setSpacing(18)

        title = QLabel("Name Checker")
        title.setObjectName("pageTitle")
        subtitle = QLabel(
            "Check formatting locally, then optionally look for an exact public Xbox profile."
        )
        subtitle.setObjectName("pageSubtitle")
        layout.addWidget(title)
        layout.addWidget(subtitle)

        stats_layout = QHBoxLayout()
        stats_layout.setSpacing(12)
        self.total_label = QLabel("TOTAL NAMES: 0")
        self.valid_label = QLabel("VALID: 0")
        self.invalid_label = QLabel("INVALID: 0")
        for label in (self.total_label, self.valid_label, self.invalid_label):
            label.setObjectName("sectionTitle")
            card = QFrame()
            card.setObjectName("statCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(18, 18, 18, 18)
            card_layout.addWidget(label)
            stats_layout.addWidget(card)
        layout.addLayout(stats_layout)

        controls = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search gamertags...")
        self.search_input.textChanged.connect(self.filter_results)
        self.check_button = QPushButton("CHECK FORMATS")
        self.check_button.setObjectName("accentButton")
        self.check_button.clicked.connect(self.check_names)
        self.profile_button = QPushButton("CHECK PUBLIC PROFILES")
        self.profile_button.setToolTip(
            "Uses OpenXBL profile search. No result is reported as available."
        )
        self.profile_button.clicked.connect(self.check_profiles)
        self.cancel_lookup_button = QPushButton("CANCEL LOOKUP")
        self.cancel_lookup_button.setEnabled(False)
        self.cancel_lookup_button.clicked.connect(self.cancel_profile_lookup)
        controls.addWidget(self.search_input)
        controls.addWidget(self.check_button)
        controls.addWidget(self.profile_button)
        controls.addWidget(self.cancel_lookup_button)
        layout.addLayout(controls)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["GAMERTAG", "FORMAT", "PUBLIC PROFILE", "REASON / NOTES"]
        )
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.table)

        self.status_label = QLabel("Import names before checking them.")
        self.status_label.setObjectName("mutedText")
        layout.addWidget(self.status_label)
        self.lookup_progress = QProgressBar()
        self.lookup_progress.setRange(0, 100)
        self.lookup_progress.setValue(0)
        self.lookup_progress.hide()
        layout.addWidget(self.lookup_progress)

    def set_gamertags(self, gamertags):
        self._lookup_generation += 1
        if self.lookup_stop_event:
            self.lookup_stop_event.set()
        self.lookup_progress.hide()
        self.lookup_progress.setValue(0)
        self.gamertags = list(gamertags)
        self.results = []
        self._set_busy(False)
        self.table.setRowCount(0)
        self.total_label.setText(f"TOTAL NAMES: {len(self.gamertags)}")
        self.valid_label.setText("VALID: 0")
        self.invalid_label.setText("INVALID: 0")
        self.status_label.setText(f"{len(self.gamertags)} names ready to check.")

    def check_names(self):
        if not self.gamertags:
            self.status_label.setText("No names imported. Visit Import first.")
            return

        self.results = validate_gamertags(self.gamertags)
        records = []
        valid_count = 0
        invalid_count = 0
        self.table.setRowCount(len(self.results))

        for row, result in enumerate(self.results):
            if result.status == ValidationStatus.VALID:
                status_text = "VALID"
                valid_count += 1
            else:
                status_text = "INVALID"
                invalid_count += 1

            reason = result.reason or result.note or "No issues found."
            records.append({
                "gamertag": result.gamertag,
                "status": status_text,
                "reason": reason,
                "profile_status": "NOT CHECKED",
            })

            self.table.setItem(row, 0, QTableWidgetItem(result.gamertag))
            self._set_status_cell(row, 1, status_text)
            self.table.setItem(row, 2, QTableWidgetItem("NOT CHECKED"))
            self.table.setItem(row, 3, QTableWidgetItem(reason))

        self.valid_label.setText(f"VALID: {valid_count}")
        self.invalid_label.setText(f"INVALID: {invalid_count}")
        self.total_label.setText(f"TOTAL NAMES: {len(self.results)}")
        self.status_label.setText(
            f"Checked formatting for {len(self.results)} names. Profile lookup is separate."
        )

        if self.results_updated_callback:
            self.results_updated_callback(records)

        self.filter_results(self.search_input.text())

    def _set_status_cell(self, table_row, column, text):
        item = QTableWidgetItem(text)
        color = {
            "VALID": "#62C98A",
            "TAKEN": "#E46B6B",
            "INVALID": "#E46B6B",
            "UNKNOWN": "#E6B85C",
            "ERROR": "#E6B85C",
            "NOT LOOKED UP": "#A3B0C0",
            "NOT CHECKED": "#A3B0C0",
        }.get(text, "#A3B0C0")
        item.setForeground(QColor(color))
        self.table.setItem(table_row, column, item)

    def check_profiles(self):
        if not self.gamertags:
            self.status_label.setText("Import names before checking profiles.")
            return
        try:
            api_key = get_api_key()
        except OSError as error:
            self.status_label.setText(f"Secure key storage unavailable: {error}")
            return
        if not api_key:
            self.status_label.setText(
                "Add an OpenXBL API key in Settings > Checker to look up public profiles."
            )
            return
        if not self.results:
            self.check_names()
        targets = [
            (row, result.gamertag)
            for row, result in enumerate(self.results)
            if result.status == ValidationStatus.VALID
        ]
        for row, result in enumerate(self.results):
            if result.status == ValidationStatus.INVALID:
                self._set_status_cell(row, 2, "NOT LOOKED UP")
                self.table.setItem(
                    row, 3,
                    QTableWidgetItem("Invalid format; no profile request was sent."),
                )
            else:
                self._set_status_cell(row, 2, "NOT CHECKED")
                self.table.setItem(
                    row, 3,
                    QTableWidgetItem("Waiting for public profile lookup."),
                )
        if not targets:
            self.status_label.setText("No format-valid names to look up.")
            return

        self._set_busy(True)
        self.lookup_progress.setRange(0, len(targets))
        self.lookup_progress.setValue(0)
        self.lookup_progress.show()
        self.status_label.setText(
            f"Starting {len(targets)} profile lookups. Requests are spaced to stay within "
            "the provider's 150-per-hour free limit."
        )
        self.lookup_stop_event = threading.Event()
        self._lookup_generation += 1
        generation = self._lookup_generation
        worker = _ProfileLookupWorker(
            targets, api_key, self.lookup_stop_event, generation
        )
        worker.signals.result.connect(self._profile_result)
        worker.signals.progress.connect(self._profile_progress)
        worker.signals.waiting.connect(self._profile_waiting)
        worker.signals.finished.connect(self._profile_lookup_finished)
        self.lookup_worker = worker
        QThreadPool.globalInstance().start(worker)

    def _set_busy(self, busy):
        self.profile_button.setEnabled(not busy)
        self.check_button.setEnabled(not busy)
        self.cancel_lookup_button.setEnabled(busy)

    def cancel_profile_lookup(self):
        if self.lookup_stop_event:
            self.lookup_stop_event.set()
            self.status_label.setText("Cancelling profile lookup after the current request...")

    def _profile_result(self, generation, row, status, note):
        if generation != self._lookup_generation:
            return
        self._set_status_cell(row, 2, status)
        self.table.setItem(row, 3, QTableWidgetItem(note))

    def _profile_progress(self, generation, current, total):
        if generation != self._lookup_generation:
            return
        self.lookup_progress.setValue(current)
        self.status_label.setText(f"Looked up {current} of {total} public profiles.")

    def _profile_waiting(self, generation, seconds):
        if generation != self._lookup_generation:
            return
        self.status_label.setText(
            f"Rate limit pacing: next profile request in {seconds} seconds."
        )

    def _profile_lookup_finished(self, generation):
        if generation != self._lookup_generation:
            return
        cancelled = bool(self.lookup_stop_event and self.lookup_stop_event.is_set())
        has_error = any(
            self.table.item(row, 2)
            and self.table.item(row, 2).text() == "ERROR"
            for row in range(self.table.rowCount())
        )
        self._set_busy(False)
        self.lookup_worker = None
        self.lookup_stop_event = None
        self.lookup_progress.hide()
        if cancelled:
            message = "Lookup cancelled. Unchecked rows remain NOT CHECKED."
        elif has_error:
            message = "Lookup stopped after an error. Unchecked rows remain NOT CHECKED."
        else:
            message = (
                "Profile lookup finished. TAKEN means an exact public profile was found; "
                "UNKNOWN does not mean available."
            )
        self.status_label.setText(message)

    def filter_results(self, search_text):
        search_text = search_text.casefold()
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            self.table.setRowHidden(
                row,
                not item or search_text not in item.text().casefold()
            )
