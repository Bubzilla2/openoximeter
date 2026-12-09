from openoximeter.protocol import Vitals, parse

# Real packets captured from an iP900BP-B (see docs/PROTOCOL.md)
WITH_FINGER = bytes.fromhex("3E-61-00-6C-00-0E-20-00-00-00-00-18-F0".replace("-", ""))
NO_FINGER = bytes.fromhex("3E-00-00-00-00-00-00-00-20-08-00-00-00".replace("-", ""))


def test_vitals_with_finger():
    kind, v = parse(WITH_FINGER)
    assert kind == "vitals"
    assert v == Vitals(finger=True, spo2=97, pulse=108, resp_rate=14, pi_percent=2.4)


def test_no_finger():
    kind, v = parse(NO_FINGER)
    assert kind == "vitals" and v.finger is False and v.spo2 is None


def test_wave():
    assert parse(bytes([0x01, 0xFE])) == ("wave", 254)


def test_unknown_packets_ignored():
    assert parse(b"") is None
    assert parse(bytes([0x02, 0x00])) is None
    assert parse(bytes([0x3E, 0x01])) is None
