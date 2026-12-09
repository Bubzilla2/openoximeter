"""pyqtgraph widgets for trends and the live waveform."""
from __future__ import annotations

from typing import List, Optional, Sequence

import pyqtgraph as pg
from PySide6.QtWidgets import QVBoxLayout, QWidget

pg.setConfigOptions(antialias=True, background="w", foreground="k")

SERIES = [
    ("SpO2 (%)", "#1f77b4", (85, 100.5)),
    ("Pulse (bpm)", "#d62728", None),
    ("Resp. rate (/min)", "#2ca02c", None),
    ("Perfusion index (%)", "#9467bd", None),
]


class TrendPlots(QWidget):
    """Four stacked time-series plots sharing the x axis (minutes)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.glw = pg.GraphicsLayoutWidget()
        layout.addWidget(self.glw)
        self.plots: List[pg.PlotItem] = []
        self.curves = []
        for i, (label, color, yrange) in enumerate(SERIES):
            p = self.glw.addPlot(row=i, col=0)
            p.setLabel("left", label)
            p.showGrid(x=True, y=True, alpha=0.3)
            if yrange:
                p.setYRange(*yrange)
            if i:
                p.setXLink(self.plots[0])
            if i < len(SERIES) - 1:
                p.hideAxis("bottom")
            else:
                p.setLabel("bottom", "minutes")
            self.curves.append(p.plot(pen=pg.mkPen(color, width=2)))
            self.plots.append(p)

    def set_data(self, minutes: Sequence[float], spo2, pulse, rr, pi) -> None:
        for curve, ys in zip(self.curves, (spo2, pulse, rr, pi)):
            curve.setData(list(minutes), list(ys))

    def clear(self) -> None:
        for c in self.curves:
            c.setData([], [])


class WavePlot(pg.PlotWidget):
    """Scrolling plethysmograph (pulse wave)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMaximumHeight(140)
        self.hideAxis("bottom")
        self.setMouseEnabled(False, False)
        self.setYRange(0, 255)
        self.setLabel("left", "Pleth")
        self.curve = self.plot(pen=pg.mkPen("#d62728", width=2))

    def set_samples(self, samples: Sequence[int]) -> None:
        self.curve.setData(list(samples))
