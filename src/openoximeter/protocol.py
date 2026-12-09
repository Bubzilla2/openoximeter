"""Packet decoding for the Innovo iP900BP-B (Choice MMed) pulse oximeter.

Decoded from nRF Connect logs and checked against the vendor app's own recording.
It is NOT from vendor documentation, so other firmware versions may differ.

Notifications arrive on characteristic ``0000fff1-0000-1000-8000-00805f9b34fb``:

* 2 bytes ``01 XX``: plethysmograph waveform sample, XX = 0..254, ~24 per second.
* 13 bytes ``3E ...``: about once per second. Byte 1 = SpO2 %, byte 3 = pulse (bpm),
  byte 5 = respiratory rate (breaths/min), byte 11 = perfusion index in tenths of
  a percent. When no finger is in the sensor the reading bytes are all zero.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple, Union

DATA_UUID = "0000fff1-0000-1000-8000-00805f9b34fb"
DEVICE_NAME_PREFIX = "iP900BP"


@dataclass(frozen=True)
class Vitals:
    finger: bool
    spo2: Optional[int] = None
    pulse: Optional[int] = None
    resp_rate: Optional[int] = None
    pi_percent: Optional[float] = None


Parsed = Union[Tuple[str, int], Tuple[str, Vitals]]


def parse(data: bytes) -> Optional[Parsed]:
    """Return ("wave", sample) or ("vitals", Vitals), or None for unknown packets."""
    data = bytes(data)
    if len(data) == 2 and data[0] == 0x01:
        return "wave", data[1]
    if len(data) == 13 and data[0] == 0x3E:
        if data[1] == 0:  # no finger
            return "vitals", Vitals(finger=False)
        return "vitals", Vitals(
            finger=True,
            spo2=data[1],
            pulse=data[3],
            resp_rate=data[5],
            pi_percent=data[11] / 10.0,
        )
    return None
