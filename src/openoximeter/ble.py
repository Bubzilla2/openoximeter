"""Bluetooth LE worker thread (bleak) that talks to the oximeter and emits Qt signals.

Runs its own asyncio loop in a QThread so the UI never blocks. After the oximeter
powers itself off (it does a few seconds after the finger leaves) the worker keeps
scanning and reconnects when you put a finger back in, until you press Stop.
"""
from __future__ import annotations

import asyncio
import time
from typing import Optional

from PySide6.QtCore import QThread, Signal

from .protocol import DATA_UUID, DEVICE_NAME_PREFIX, parse


class BleThread(QThread):
    status = Signal(str)            # human-readable state
    connected = Signal(str, str)    # name, address
    link_lost = Signal()            # device disconnected (will keep searching)
    vitals = Signal(float, object)  # timestamp, protocol.Vitals
    wave = Signal(float, int)       # timestamp, sample
    failed = Signal(str)            # fatal error; thread exits

    def __init__(self, address: Optional[str] = None, parent=None):
        super().__init__(parent)
        self._address = address
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._stop_evt: Optional[asyncio.Event] = None

    def stop(self) -> None:
        loop, evt = self._loop, self._stop_evt
        if loop is not None and evt is not None:
            loop.call_soon_threadsafe(evt.set)

    def run(self) -> None:
        try:
            asyncio.run(self._main())
        except Exception as exc:  # noqa: BLE001 - surface anything to the UI
            self.failed.emit(f"{type(exc).__name__}: {exc}")

    async def _main(self) -> None:
        from bleak import BleakClient, BleakScanner

        self._loop = asyncio.get_running_loop()
        self._stop_evt = asyncio.Event()

        def match(dev, adv) -> bool:
            if self._address:
                return dev.address.upper() == self._address.upper()
            name = dev.name or getattr(adv, "local_name", None) or ""
            return name.startswith(DEVICE_NAME_PREFIX)

        while not self._stop_evt.is_set():
            self.status.emit("Searching for the oximeter... put a finger in it to wake it up")
            dev = await BleakScanner.find_device_by_filter(match, timeout=5.0)
            if dev is None:
                continue
            lost = asyncio.Event()
            try:
                async with BleakClient(dev, disconnected_callback=lambda _c: lost.set()) as client:
                    self.connected.emit(dev.name or "iP900BPB", dev.address)
                    self.status.emit("Connected")
                    await client.start_notify(DATA_UUID, self._on_data)
                    waiters = [asyncio.ensure_future(self._stop_evt.wait()),
                               asyncio.ensure_future(lost.wait())]
                    await asyncio.wait(waiters, return_when=asyncio.FIRST_COMPLETED)
                    for w in waiters:
                        w.cancel()
            except Exception as exc:  # noqa: BLE001 - connection hiccups are expected
                self.status.emit(f"Connection problem ({type(exc).__name__}); retrying")
                await asyncio.sleep(1.0)
            if not self._stop_evt.is_set():
                self.link_lost.emit()

    def _on_data(self, _char, data: bytearray) -> None:
        parsed = parse(bytes(data))
        if parsed is None:
            return
        kind, value = parsed
        now = time.time()
        if kind == "wave":
            self.wave.emit(now, value)
        else:
            self.vitals.emit(now, value)
