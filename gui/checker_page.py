import json
import time
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QTableWidget, QTableWidgetItem, QHeaderView, QFrame,
    QSpinBox,
)

from toolsy_core.validator import validate_gamertags, ValidationStatus
from toolsy_core.availability import check_availability, AvailabilityResult


PROJECT_PATH = Path(__file__).resolve().parent.parent
SETTINGS_FILE = PROJECT_PATH / "data" / "settings.json"

DEFAULT_BATCH_SIZE = 5
DEFAULT_PAUSE_SECONDS = 10
MAX_BATCH_SIZE = 25
MAX_PAUSE_SECONDS = 120

COLORS = {
    "AVAILABLE": "#62C98A",
    "TAKEN": "#E46B6B",
    "UNKNOWN": "#AAAAAA",
    "INVALID": "#E46B6B",
    "CHECKING": "#C8A96B",
}


def _read_settings():
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def load_check_settings():
    data = _read_settings()
    try:
        batch = int(data.get("checker_batch_size", DEFAULT_BATCH_SIZE))
    except (TypeError, ValueError):
        batch = DEFAULT_BATCH_SIZE
    try:
        pause = int(data.get("checker_batch_pause", DEFAULT_PAUSE_SECONDS))
    except (TypeError, ValueError):
        pause = DEFAULT_PAUSE_SECONDS
    batch = max(1, min(MAX_BATCH_SIZE, batch))
    pause = max(1, min(MAX_PAUSE_SECONDS, pause))
    return batch, pause


def save_check_settings(batch, pause):
    data = _read_settings()  # keep every other saved setting
    data["checker_batch_size"] = batch
    data["checker_batch_pause"] = pause
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = SETTINGS_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(SETTINGS_FILE)


class AvailabilityWorker(QThread):
    """Runs online checks in the background so the window does not freeze."""

    progress = Signal(int, int)
    finished_checks = Signal(list)

    def __init__(self, names, batch_size, pause_seconds):
        super().__init__()
        self.names = list(names)
        self.batch_size = batch_size
        self.pause_seconds = pause_seconds

    def run(self):
        results = []
        total = len(self.names)
        for start in range(0, total, self.batch_size):
            batch = self.names[start:start + self.batch_size]
            for name in batch:
                results.append(check_availability(name))
                self.progress.emit(len(results), total)
            if start + self.batch_size < total:
                time.sleep(self.pause_seconds)
        self.finished_checks.emit(results)


class NameCheckerPage(QWidget):
    def __init__(self):
        super().__init__()
        self.gamertags = []
        self.results = []
        self.availability = {}
        self.pending_rows = []
        self.worker = None
        self.results_updated_callback = None

        batch, pause = load_check_settings()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 25, 30, 30)
        layout.setSpacing(18)

        title = QLabel("Name Checker")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Check gamertag formatting, then check availability online.")
        subtitle.setObjectName("pageSubtitle")
        layout.addWidget(title)
        layout.addWidget(subtitle)

        stats_layout = QHBoxLayout()
        stats_layout.setSpacing(12)
        self.total_label = QLabel("TOTAL NAMES: 0")
        self.valid_label = QLabel("VALID FORMAT: 0")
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

        # Online check settings
        settings_panel = QFrame()
        settings_panel.setObjectName("panel")
        settings_layout = QVBoxLayout(settings_panel)
        settings_layout.setContentsMargins(18, 14, 18, 14)
        settings_layout.setSpacing(8)

        row = QHBoxLayout()
        row.addWidget(QLabel("Names per batch:"))
        self.batch_spin = QSpinBox()
        self.batch_spin.setRange(1, MAX_BATCH_SIZE)
        self.batch_spin.setValue(batch)
        row.addWidget(self.batch_spin)
        row.addSpacing(20)
        row.addWidget(QLabel("Pause between batches (seconds):"))
        self.pause_spin = QSpinBox()
        self.pause_spin.setRange(1, MAX_PAUSE_SECONDS)
        self.pause_spin.setValue(pause)
        row.addWidget(self.pause_spin)
        row.addStretch()
        settings_layout.addLayout(row)

        hint = QLabel(
            f"Recommended: {DEFAULT_BATCH_SIZE} per batch, {DEFAULT_PAUSE_SECONDS} seconds pause. "
            "Higher speed means more chance of being blocked by the sites."
        )
        hint.setObjectName("mutedText")
        hint.setWordWrap(True)
        settings_layout.addWidget(hint)
        layout.addWidget(settings_panel)

        self.batch_spin.valueChanged.connect(self.save_settings)
        self.pause_spin.valueChanged.connect(self.save_settings)

        controls = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search gamertags...")
        self.search_input.textChanged.connect(self.filter_results)
        self.check_button = QPushButton("CHECK ALL NAMES")
        self.check_button.clicked.connect(self.check_names)
        controls.addWidget(self.search_input)
        controls.addWidget(self.check_button)
        layout.addLayout(controls)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["GAMERTAG", "STATUS", "REASON / NOTES"])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.table)

        self.status_label = QLabel("Import names before checking them.")
        self.status_label.setObjectName("mutedText")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

    def save_settings(self, *_):
        save_check_settings(self.batch_spin.value(), self.pause_spin.value())

    def set_gamertags(self, gamertags):
        self.gamertags = list(gamertags)
        self.results = []
        self.table.setRowCount(0)
        self.total_label.setText(f"TOTAL NAMES: {len(self.gamertags)}")
        self.valid_label.setText("VALID FORMAT: 0")
        self.invalid_label.setText("INVALID: 0")
        self.status_label.setText(f"{len(self.gamertags)} names ready to check.")

    def _set_status_cell(self, row, text):
        item = QTableWidgetItem(text)
        key = text if text in COLORS else "CHECKING"
        item.setForeground(QColor(COLORS[key]))
        self.table.setItem(row, 1, item)

    def check_names(self):
        if self.worker and self.worker.isRunning():
            self.status_label.setText("Still checking. Please wait.")
            return
        if not self.gamertags:
            self.status_label.setText("No names imported. Visit Import first.")
            return

        self.results = list(validate_gamertags(self.gamertags))
        self.availability = {}
        self.table.setRowCount(len(self.results))

        valid_rows = []
        invalid_count = 0
        for row, result in enumerate(self.results):
            self.table.setItem(row, 0, QTableWidgetItem(result.gamertag))
            if result.status == ValidationStatus.VALID:
                valid_rows.append(row)
                self._set_status_cell(row, "CHECKING...")
                reason = result.note or "Format OK. Checking online..."
            else:
                invalid_count += 1
                self._set_status_cell(row, "INVALID")
                reason = result.reason or "Invalid format. Not checked online."
            self.table.setItem(row, 2, QTableWidgetItem(reason))

        self.total_label.setText(f"TOTAL NAMES: {len(self.results)}")
        self.valid_label.setText(f"VALID FORMAT: {len(valid_rows)}")
        self.invalid_label.setText(f"INVALID: {invalid_count}")
        self.filter_results(self.search_input.text())

        if not valid_rows:
            self.status_label.setText("No names passed the format check, so none were checked online.")
            self._publish_records()
            return

        self.pending_rows = valid_rows
        names = [self.results[row].gamertag for row in valid_rows]
        batch, pause = self.batch_spin.value(), self.pause_spin.value()

        self.check_button.setEnabled(False)
        self.worker = AvailabilityWorker(names, batch, pause)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_checks.connect(self._on_finished)
        self.worker.start()

    def _on_progress(self, done, total):
        self.status_label.setText(
            f"Checking online: {done} of {total}. Pauses between batches keep the sites happy."
        )

    def _on_finished(self, checks):
        counts = {"AVAILABLE": 0, "TAKEN": 0, "UNKNOWN": 0}
        for row, check in zip(self.pending_rows, checks):
            self.availability[row] = check
            status_text = check.availability_status.value
            counts[status_text] += 1
            self._set_status_cell(row, status_text)
            self.table.setItem(row, 2, QTableWidgetItem(check.reason))

        self.check_button.setEnabled(True)
        self.status_label.setText(
            f"Done. Available: {counts['AVAILABLE']}  |  Taken: {counts['TAKEN']}  |  "
            f"Unknown: {counts['UNKNOWN']}. Online results are not official Xbox results."
        )
        self._publish_records()

    def _publish_records(self):
        records = []
        for row, result in enumerate(self.results):
            check = self.availability.get(row)
            records.append({
                "gamertag": result.gamertag,
                "status": "VALID" if result.status == ValidationStatus.VALID else "INVALID",
                "availability_status": check.availability_status.value if check else "NOT_CHECKED",
                "reason": (check.reason if check else (result.reason or result.note or "Format OK.")),
            })
        if self.results_updated_callback:
            self.results_updated_callback(records)
        self.filter_results(self.search_input.text())

    def filter_results(self, search_text):
        search_text = search_text.casefold()
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            self.table.setRowHidden(
                row,
                not item or search_text not in item.text().casefold()
            )