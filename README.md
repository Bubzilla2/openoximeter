# OpenOximeter - 100% vibe coded Because i'm lame and don't what to learn python rn

A local-only desktop app for the **Innovo iP900BP-B** Bluetooth fingertip pulse oximeter.
No account, no cloud: it talks to the oximeter over Bluetooth LE and keeps everything in a
SQLite file on your computer. 

* **Live view**: SpO2, pulse, respiratory rate and perfusion index, a scrolling pulse
  waveform, and a 10-minute trend chart.
* **History**: every recording is saved as a session with notes; click one to see its charts
  and min/avg/max.
* **Export**: CSV (selected sessions or everything) and a one-page PDF report with charts.

> Not a medical device. It is a hobby tool for a consumer oximeter. Don't use it to make
> medical decisions.

## Status

The Bluetooth packet format was reverse-engineered from the device (see
[docs/PROTOCOL.md](docs/PROTOCOL.md)) and verified against the vendor app's recording. The
parser, history database and CSV/PDF export have automated tests. **The GUI and the live
Bluetooth link have not been run on real hardware yet**, so expect rough edges and please
open issues.

## Run from source

Python 3.9+ (3.12 recommended), Windows 10/11 with a Bluetooth LE adapter:

```
pip install -e .
openoximeter            # or: python run_openoximeter.py
```

1. Close the Beyond Oximeter app and disconnect the oximeter from your phone. It allows
   only one connection at a time.
2. Click **Start recording**, then put a finger in the oximeter to wake it. It connects
   automatically. If the oximeter turns itself off, the app reconnects when you put your
   finger back in.
3. Click **Stop recording**. The session appears under **History**.

Data lives in `%APPDATA%\OpenOximeter\history.db` (Windows),
`~/Library/Application Support/OpenOximeter` (macOS) or `~/.local/share/OpenOximeter` (Linux).

## Windows build

GitHub Actions builds `OpenOximeter-windows.zip` on every push (see the **Actions** tab ->
latest run -> Artifacts); tag a release with `git tag v0.1.0 && git push --tags` to attach it
to a GitHub release. Unsigned, so Windows SmartScreen may warn.

## Tests

```
pip install pytest matplotlib
python -m pytest
```

## License

MIT
