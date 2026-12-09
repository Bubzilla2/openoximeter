import csv

import pytest

from openoximeter.db import Database
from openoximeter.export import export_csv, export_pdf, summarize
from openoximeter.protocol import Vitals


@pytest.fixture
def db_with_session():
    db = Database(":memory:")
    sid = db.start_session("iP900BPB", "AA:BB", ts=1000.0)
    for i, (s, p) in enumerate([(96, 100), (97, 110), (98, 120)]):
        db.add_vitals(sid, 1000.0 + i, Vitals(True, s, p, 12 + i, 2.0 + i / 10))
    db.add_vitals(sid, 1003.0, Vitals(False))  # no finger: not stored
    db.add_wave(sid, [(1000.0, 5), (1000.04, 9)])
    db.end_session(sid, 1003.0)
    db.commit()
    return db, sid


def test_history_roundtrip(db_with_session):
    db, sid = db_with_session
    s = db.get_session(sid)
    assert s.n_samples == 3 and s.duration == 3.0
    assert len(db.get_vitals(sid)) == 3
    assert len(db.get_wave(sid)) == 2


def test_summary(db_with_session):
    db, sid = db_with_session
    st = summarize(db.get_vitals(sid))
    assert st["spo2"] == {"min": 96, "avg": 97, "max": 98}
    assert st["pulse"]["max"] == 120


def test_csv(db_with_session, tmp_path):
    db, sid = db_with_session
    out = tmp_path / "x.csv"
    assert export_csv(db, [sid], out) == 3
    rows = list(csv.DictReader(open(out, encoding="utf-8")))
    assert rows[0]["spo2_percent"] == "96" and rows[2]["pulse_bpm"] == "120"
    assert rows[1]["elapsed_s"] == "1.0"


def test_pdf(db_with_session, tmp_path):
    db, sid = db_with_session
    out = tmp_path / "r.pdf"
    export_pdf(db, sid, out)
    assert out.read_bytes()[:5] == b"%PDF-"


def test_delete_cascades(db_with_session):
    db, sid = db_with_session
    db.delete_session(sid)
    assert db.get_vitals(sid) == [] and db.get_wave(sid) == []


def test_orphan_session_closed(tmp_path):
    path = tmp_path / "h.db"
    db = Database(path)
    sid = db.start_session(ts=10.0)
    db.add_vitals(sid, 15.0, Vitals(True, 97, 70, 14, 3.0))
    db.commit()
    db.conn.close()  # simulate a crash: session never ended
    db2 = Database(path)
    assert db2.get_session(sid).end_ts == 15.0
