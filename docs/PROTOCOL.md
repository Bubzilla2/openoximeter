# iP900BP-B Bluetooth protocol (reverse-engineered)

Decoded from nRF Connect logs of an Innovo iP900BP-B (BLE name `iP900BPB`, manufacturer
string `ChoiceMMed`, firmware 1.0.1) and checked against the vendor Beyond Oximeter app's
recording of the same session. **Not from vendor documentation.** Other firmware may differ.

* No pairing/bonding and no command write is needed. Enable notifications on
  `0000fff1-0000-1000-8000-00805f9b34fb` and the device streams.
* The oximeter allows one connection at a time and powers itself off a few seconds after the
  finger is removed.

| Packet | Rate | Meaning |
|---|---|---|
| `01 XX` (2 bytes) | ~24 /s | Plethysmograph sample, XX = 0..254 |
| `3E ...` (13 bytes) | ~1 /s | Vitals, see below |

Vitals packet, 0-indexed bytes:

| Byte | Meaning | Check against vendor app |
|---|---|---|
| 0 | `3E` header | |
| 1 | SpO2 % | matched (96-98) |
| 3 | Pulse bpm | matched max (118) |
| 5 | Respiratory rate /min | matched (11-21) |
| 11 | Perfusion index x10 (24 = 2.4 %) | matched (2.1-2.8 vs 2.1-2.9) |
| 6 | `20` while a finger is in | unexplained, likely a status flag |
| 8, 9 | `20 08` when no finger | no-finger flag |
| 12 | `F0` constant | unexplained |

Bytes 2, 4, 7 and 10 were always zero in the captures. Other GATT services seen
(not needed): Device Information, Battery, `00000001-0000-6465-6d6d-65636c6f6843`
(vendor), `0xFF00` (vendor).
