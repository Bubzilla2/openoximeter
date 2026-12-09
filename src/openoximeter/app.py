"""OpenOximeter main window: live view, history, CSV/PDF export."""
from __future__ import annotations

import sys
import time
from collections import deque
from datetime import datetime
from typing import Deque, List, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QFileDialog,
                               QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton,
                               QSplitter, QTableWidget, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget)

from . import __version__
from .ble import BleThread
from .db import Database
from .export import export_csv, export_pdf, summarize
from .paths import default_db_path
from .plots import TrendPlots, WavePlot
from .protocol import Vitals

LIVE_WINDOW_S = 10 * 60   # live trend shows the last 10 minutes
WAVE_POINTS = 24 * 8      # about 8 seconds of waveform
NO_DATA_S = 5.0           # show "no data" if nothing arrives for this long


def _fmt_time(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def _fmt_dur(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


class Readout(QWidget):
    def __init__(self, title: str, unit: str, color: str):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        t = QLabel(title)
        t.setAlignment(Qt.AlignCenter)
        self.value = QLabel("--")
        self.value.setAlignment(Qt.AlignCenter)
        f = QFont()
        f.setPointSize(36)
        f.setBold(True)
        self.value.setFont(f)
        self.value.setStyleSheet(f"color: {color};")
        u = QLabel(unit)
        u.setAlignment(Qt.AlignCenter)
        for w in (t, self.value, u):
            lay.addWidget(w)

    def set(self, v) -> None:
        self.value.setText("--" if v is None else (f"{v:.1f}" if isinstance(v, float) else str(v)))


class LiveTab(QWidget):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.thread: Optional[BleThread] = None
        self.session_id: Optional[int] = None
        self.session_start = 0.0
        self.last_data = 0.0
        self.times: Deque[float] = deque()
        self.series = [deque() for _ in range(4)]
        self.wave: Deque[int] = deque(maxlen=WAVE_POINTS)
        self.wave_buf: List[tuple] = []
        self.device = ("", "")

        root = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.btn = QPushButton("Start recording")
        self.btn.clicked.connect(self.toggle)
        self.save_wave = QCheckBox("Also save the pulse waveform (larger database)")
        self.status = QLabel("Idle")
        bar.addWidget(self.btn)
        bar.addWidget(self.save_wave)
        bar.addStretch(1)
        bar.addWidget(self.status)
        root.addLayout(bar)

        row = QHBoxLayout()
        self.r_spo2 = Readout("SpO2", "%", "#1f77b4")
        self.r_pulse = Readout("Pulse", "bpm", "#d62728")
        self.r_rr = Readout("Resp. rate", "per min", "#2ca02c")
        self.r_pi = Readout("Perfusion index", "%", "#9467bd")
        for r in (self.r_spo2, self.r_pulse, self.r_rr, self.r_pi):
            row.addWidget(r)
        root.addLayout(row)

        self.wave_plot = WavePlot()
        self.trends = TrendPlots()
        root.addWidget(self.wave_plot)
        root.addWidget(self.trends, 1)

        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh)

    @property
    def recording(self) -> bool:
        return self.thread is not None

    # --- control ---------------------------------------------------------
    def toggle(self) -> None:
        if self.recording:
            self.stop()
        else:
            self.start()

    def start(self) -> None:
        self.times.clear()
        for s in self.series:
            s.clear()
        self.wave.clear()
        self.session_start = time.time()
        self.session_id = self.db.start_session(ts=self.session_start)
        self.thread = BleThread(parent=self)
        self.thread.status.connect(self.status.setText)
        self.thread.connected.connect(self.on_connected)
        self.thread.link_lost.connect(lambda: self.status.setText("Oximeter disconnected; waiting..."))
        self.thread.vitals.connect(self.on_vitals)
        self.thread.wave.connect(self.on_wave)
        self.thread.failed.connect(self.on_failed)
        self.thread.start()
        self.btn.setText("Stop recording")
        self.save_wave.setEnabled(False)
        self.timer.start()

    def stop(self) -> None:
        if self.thread is None:
            return
        self.status.setText("Stopping...")
        self.thread.stop()
        self.thread.wait(5000)
        self.thread = None
        self.timer.stop()
        self._flush_wave()
        if self.session_id is not None:
            self.db.end_session(self.session_id)
            self.db.commit()
            sess = self.db.get_session(self.session_id)
            if sess is not None and sess.n_samples == 0:
                self.db.delete_session(self.session_id)  # nothing recorded: don't clutter history
        self.session_id = None
        self.btn.setText("Start recording")
        self.save_wave.setEnabled(True)
        self.status.setText("Saved to history")
        for r in (self.r_spo2, self.r_pulse, self.r_rr, self.r_pi):
            r.set(None)
        self.window().history.reload()

    # --- slots -----------------------------------------------------------
    def on_connected(self, name: str, address: str) -> None:
        self.device = (name, address)
        if self.session_id is not None:
            self.db.conn.execute("UPDATE sessions SET device_name=?, device_address=? WHERE id=?",
                                 (name, address, self.session_id))

    def on_failed(self, msg: str) -> None:
        QMessageBox.warning(self, "Bluetooth error", msg)
        self.stop()

    def on_vitals(self, ts: float, v: Vitals) -> None:
        self.last_data = ts
        if not v.finger:
            for r in (self.r_spo2, self.r_pulse, self.r_rr, self.r_pi):
                r.set(None)
            self.status.setText("Connected, no finger detected")
            return
        self.status.setText("Recording")
        self.r_spo2.set(v.spo2)
        self.r_pulse.set(v.pulse)
        self.r_rr.set(v.resp_rate)
        self.r_pi.set(v.pi_percent)
        self.times.append(ts)
        for dq, val in zip(self.series, (v.spo2, v.pulse, v.resp_rate, v.pi_percent)):
            dq.append(val)
        while self.times and ts - self.times[0] > LIVE_WINDOW_S:
            self.times.popleft()
            for dq in self.series:
                dq.popleft()
        if self.session_id is not None:
            self.db.add_vitals(self.session_id, ts, v)

    def on_wave(self, ts: float, value: int) -> None:
        self.wave.append(value)
        if self.save_wave.isChecked():
            self.wave_buf.append((ts, value))

    def _flush_wave(self) -> None:
        if self.session_id is not None and self.wave_buf:
            self.db.add_wave(self.session_id, self.wave_buf)
        self.wave_buf = []

    def refresh(self) -> None:
        self._flush_wave()
        self.db.commit()
        self.wave_plot.set_samples(self.wave)
        if self.times:
            t0 = self.times[-1]
            self.trends.set_data([(t - t0) / 60.0 for t in self.times], *self.series)
        if self.recording and self.last_data and time.time() - self.last_data > NO_DATA_S:
            self.status.setText("Waiting for data (put a finger in the oximeter)")


class HistoryTab(QWidget):
    COLS = ["ID", "Start", "Duration", "Readings", "Avg SpO2", "Avg pulse", "Notes"]

    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self.show_selected)
        self.table.itemChanged.connect(self.on_item_changed)

        self.trends = TrendPlots()
        self.summary = QLabel("Select a session to see its charts.")

        b_csv = QPushButton("Export selected CSV")
        b_all = QPushButton("Export all CSV")
        b_pdf = QPushButton("Export PDF report")
        b_del = QPushButton("Delete selected")
        b_csv.clicked.connect(self.export_selected_csv)
        b_all.clicked.connect(self.export_all_csv)
        b_pdf.clicked.connect(self.export_pdf_report)
        b_del.clicked.connect(self.delete_selected)
        bar = QHBoxLayout()
        for b in (b_csv, b_all, b_pdf, b_del):
            bar.addWidget(b)
        bar.addStretch(1)

        top = QWidget()
        tl = QVBoxLayout(top)
        tl.addLayout(bar)
        tl.addWidget(self.table)
        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        bl.addWidget(self.summary)
        bl.addWidget(self.trends, 1)
        split = QSplitter(Qt.Vertical)
        split.addWidget(top)
        split.addWidget(bottom)
        split.setSizes([260, 500])
        lay = QVBoxLayout(self)
        lay.addWidget(split)
        self.sessions = []
        self.reload()

    def selected_ids(self) -> List[int]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [self.sessions[r].id for r in rows if r < len(self.sessions)]

    def reload(self) -> None:
        self.table.blockSignals(True)
        self.sessions = self.db.list_sessions()
        self.table.setRowCount(len(self.sessions))
        for r, s in enumerate(self.sessions):
            st = summarize(self.db.get_vitals(s.id)) if s.n_samples else {}
            avg = lambda k: (f"{st[k]['avg']:.0f}" if st.get(k) else "-")  # noqa: E731
            vals = [str(s.id), _fmt_time(s.start_ts), _fmt_dur(s.duration), str(s.n_samples),
                    avg("spo2"), avg("pulse"), s.notes]
            for c, text in enumerate(vals):
                item = QTableWidgetItem(text)
                if c != len(vals) - 1:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.table.setItem(r, c, item)
        self.table.blockSignals(False)

    def on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() == len(self.COLS) - 1 and item.row() < len(self.sessions):
            self.db.set_notes(self.sessions[item.row()].id, item.text())

    def show_selected(self) -> None:
        ids = self.selected_ids()
        if len(ids) != 1:
            self.trends.clear()
            self.summary.setText("Select one session to see its charts.")
            return
        s = self.db.get_session(ids[0])
        rows = self.db.get_vitals(ids[0])
        if not rows:
            self.trends.clear()
            self.summary.setText("No readings in this session (no finger was detected).")
            return
        self.trends.set_data([(r[0] - s.start_ts) / 60.0 for r in rows],
                             *([r[i] for r in rows] for i in (1, 2, 3, 4)))
        st = summarize(rows)
        self.summary.setText(
            "   ".join(f"{lbl}: {st[k]['min']:.0f} / {st[k]['avg']:.1f} / {st[k]['max']:.0f}"
                        for k, lbl in (("spo2", "SpO2"), ("pulse", "Pulse"), ("resp_rate", "RR"))
                        if st[k]) + "   (min / avg / max)")

    # --- export / delete ---------------------------------------------------
    def export_selected_csv(self) -> None:
        ids = self.selected_ids()
        if not ids:
            QMessageBox.information(self, "Export", "Select one or more sessions first.")
            return
        self._csv(ids)

    def export_all_csv(self) -> None:
        self._csv([s.id for s in self.sessions])

    def _csv(self, ids: List[int]) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", "oximeter_history.csv",
                                              "CSV files (*.csv)")
        if path:
            n = export_csv(self.db, ids, path)
            QMessageBox.information(self, "Export", f"Wrote {n} readings to {path}")

    def export_pdf_report(self) -> None:
        ids = self.selected_ids()
        if len(ids) != 1:
            QMessageBox.information(self, "Export", "Select exactly one session for a PDF report.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export PDF", f"oximeter_session_{ids[0]}.pdf",
                                              "PDF files (*.pdf)")
        if path:
            export_pdf(self.db, ids[0], path)
            QMessageBox.information(self, "Export", f"Saved {path}")

    def delete_selected(self) -> None:
        ids = self.selected_ids()
        if not ids:
            return
        if QMessageBox.question(self, "Delete", f"Permanently delete {len(ids)} session(s)?"
                                ) == QMessageBox.Yes:
            for i in ids:
                self.db.delete_session(i)
            self.reload()
            self.trends.clear()


class MainWindow(QMainWindow):
    def __init__(self, db: Database):
        super().__init__()
        self.setWindowTitle(f"OpenOximeter {__version__}")
        self.resize(1000, 800)
        self.db = db
        tabs = QTabWidget()
        self.live = LiveTab(db)
        self.history = HistoryTab(db)
        tabs.addTab(self.live, "Live")
        tabs.addTab(self.history, "History")
        self.setCentralWidget(tabs)
        self.statusBar().showMessage(
            "Local only: no account, no cloud. Not a medical device. "
            "Disconnect the oximeter from your phone first.")

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.live.recording:
            self.live.stop()
        self.db.close()
        event.accept()


def main() -> int:
    app = QApplication(sys.argv)
    db = Database(default_db_path())
    win = MainWindow(db)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
