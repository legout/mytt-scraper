"""Tests for the statistics module (no live network)."""

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from mytt_scraper.statistics import parse_ttr_summary


def test_parse_real_payload():
    payload = {"data": {"maxTtr": 1712, "maxTtrDate": "30.11.2024", "qttrDate": "11.08.2026"}}
    s = parse_ttr_summary(payload)
    assert s.max_ttr == 1712
    assert s.max_ttr_date == datetime(2024, 11, 30)
    assert s.qttr_date == datetime(2026, 8, 11)


def test_parse_missing_fields():
    s = parse_ttr_summary({"data": {}})
    assert s.max_ttr is None
    assert s.max_ttr_date is None
    assert s.qttr_date is None
    s = parse_ttr_summary({})
    assert s.max_ttr is None
