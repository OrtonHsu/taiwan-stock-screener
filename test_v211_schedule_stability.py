"""Offline regression checks for the early idempotence guard."""
from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import MagicMock
import v21_paper_tracker as tracker

def test_already_recorded_avoids_heavy_reads(monkeypatch):
    conn = MagicMock()
    cur = conn.cursor.return_value.__enter__.return_value
    cur.fetchone.return_value = (1,)
    heavy = MagicMock(side_effect=AssertionError("unexpected quote scan"))
    monkeypatch.setattr(tracker, "read_quotes", heavy)
    result = tracker.process(conn, write=True, now=datetime(2026,12,4,18,tzinfo=ZoneInfo("Asia/Taipei")))
    assert result["already_recorded"]
    heavy.assert_not_called()
    assert "pg_advisory_xact_lock" in cur.execute.call_args_list[0].args[0]

def test_missing_record_still_checks_quotes(monkeypatch):
    import pytest
    conn = MagicMock()
    cur = conn.cursor.return_value.__enter__.return_value
    cur.fetchone.return_value = None
    heavy = MagicMock(side_effect=RuntimeError("incomplete quotes"))
    monkeypatch.setattr(tracker, "read_quotes", heavy)
    with pytest.raises(RuntimeError, match="incomplete quotes"):
        tracker.process(conn, write=True, now=datetime(2026,12,4,18,tzinfo=ZoneInfo("Asia/Taipei")))
    heavy.assert_called_once()
